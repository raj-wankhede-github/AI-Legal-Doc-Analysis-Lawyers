"""Templates API: CRUD, validation, permissions, tenant isolation, filtering, audit, the permanent delete of
an unused template (FU-25), and the template language and starter flag per legal profile."""

from __future__ import annotations

import copy
import uuid
from typing import Any

import pytest
from sqlalchemy import delete, select

from tests.factories import login, make_firm, make_template, make_user
from tests.test_drafts_helpers import EXTRA_TAXONOMY, setup_drafting
from verdictum.legal_content import STARTER_DISCLAIMERS
from verdictum.models import AuditEvent, Draft, TaxonomyItem, Template
from verdictum.services import taxonomy
from verdictum.services import templates as template_service

# Fields of ``TemplateOut`` that a ``PUT`` body must leave out (``TemplateIn`` forbids unknown fields).
READ_ONLY_FIELDS = ("id", "version", "updated_at", "draft_count")


def body(**overrides: Any) -> dict[str, Any]:
    data: dict[str, Any] = {
        "name": "Egyszerű felszólítás",
        "description": "Rövid fizetési felszólítás",
        "case_type": "polgari",
        "procedural_stage": "peren_kivuli",
        "objective": "fizetesi_felszolitas",
        "sections": [
            {
                "key": "fejlec",
                "title": "Fejléc",
                "kind": "fixed",
                "fixed_text": "{{firm.name}}\nÜgyszám: {{case.reference_no}}",
            },
            {
                "key": "tenyallas",
                "title": "Tényállás",
                "kind": "ai",
                "instructions": "Írd le a tényállást forrásokkal.",
                "required": True,
            },
        ],
    }
    data.update(overrides)
    return data


@pytest.fixture
def world(db):
    return setup_drafting(db, sample_case=False)


@pytest.fixture
def admin_client(world, make_client):
    client = make_client()
    login(client, world.admin)
    return client


def test_every_firm_user_lists_the_default_templates(world, make_client):
    for user in (world.admin, world.owner, world.viewer):
        client = make_client()
        login(client, user)
        response = client.get("/api/templates")
        assert response.status_code == 200, response.text
        items = response.json()
        assert len(items) == 4
        assert [t["name"] for t in items] == sorted(t["name"] for t in items)
        first = items[0]
        assert set(first) == {
            "id",
            "name",
            "description",
            "case_type",
            "procedural_stage",
            "objective",
            "language",
            "is_active",
            "is_starter",
            "version",
            "sections",
            "updated_at",
            "draft_count",
        }
        assert {(t["language"], t["is_starter"]) for t in items} == {("hu", False)}
        # Only a firm admin learns how many drafts use a template (the editor's permanent delete needs it).
        expected_count = 0 if user is world.admin else None
        assert {t["draft_count"] for t in items} == {expected_count}
        assert set(first["sections"][0]) == {"key", "title", "kind", "instructions", "fixed_text", "required"}


def test_list_requires_authentication(client, world):
    response = client.get("/api/templates")
    assert response.status_code == 401
    assert response.json()["error"]["code"] == "not_authenticated"


def test_filters_match_key_or_unrestricted_templates(world, admin_client):
    by_objective = admin_client.get("/api/templates", params={"objective": "keresetlevel"}).json()
    assert [t["objective"] for t in by_objective] == ["keresetlevel"]

    by_case_type = admin_client.get("/api/templates", params={"case_type": "munkajog"}).json()
    objectives = {t["objective"] for t in by_case_type}
    # the opinion template is restricted to munkajog; the other three are not restricted by case type
    assert objectives == {"jogi_velemeny", "fizetesi_felszolitas", "keresetlevel", "ellenkerelem"}

    by_stage = admin_client.get("/api/templates", params={"procedural_stage": "elsofoku"}).json()
    assert {t["objective"] for t in by_stage} == {"keresetlevel", "ellenkerelem"}

    combined = admin_client.get(
        "/api/templates", params={"case_type": "polgari", "procedural_stage": "peren_kivuli"}
    ).json()
    assert {t["objective"] for t in combined} == {"fizetesi_felszolitas"}

    too_long = admin_client.get("/api/templates", params={"objective": "x" * 65})
    assert too_long.status_code == 422


def test_get_template_and_cross_firm_isolation(world, admin_client, db, make_client):
    template = world.template("keresetlevel")
    response = admin_client.get(f"/api/templates/{template.id}")
    assert response.status_code == 200
    assert response.json()["name"] == template.name

    other_firm = make_firm(db)
    other_admin = make_user(db, other_firm, role="admin")
    other = make_client()
    login(other, other_admin)
    assert other.get(f"/api/templates/{template.id}").status_code == 404
    assert other.get("/api/templates").json() == []
    assert other.put(f"/api/templates/{template.id}", json=body()).status_code == 404
    assert other.delete(f"/api/templates/{template.id}").status_code == 404
    assert admin_client.get(f"/api/templates/{uuid.uuid4()}").status_code == 404


def test_create_template_is_admin_only_and_audited(world, admin_client, make_client, db):
    for user in (world.owner, world.viewer):
        client = make_client()
        login(client, user)
        response = client.post("/api/templates", json=body())
        assert response.status_code == 403
        assert response.json()["error"]["code"] == "forbidden"

    response = admin_client.post("/api/templates", json=body())
    assert response.status_code == 201, response.text
    created = response.json()
    assert created["version"] == 1 and created["is_active"] is True and created["language"] == "hu"
    assert created["is_starter"] is False
    assert created["sections"][1] == {
        "key": "tenyallas",
        "title": "Tényállás",
        "kind": "ai",
        "instructions": "Írd le a tényállást forrásokkal.",
        "fixed_text": "",
        "required": True,
    }
    event = db.scalar(select(AuditEvent).where(AuditEvent.action == "template.created"))
    assert event is not None and event.target_id == created["id"] and event.actor_user_id == world.admin.id
    assert event.details == {
        "version": 1,
        "sections": 2,
        "is_active": True,
        "language": "hu",
        "is_starter": False,
    }


def test_template_writes_require_csrf(world, admin_client):
    admin_client.auto_csrf = False
    response = admin_client.post("/api/templates", json=body())
    assert response.status_code == 403
    assert response.json()["error"]["code"] == "csrf_failed"


def _sections(*items: dict[str, Any]) -> list[dict[str, Any]]:
    return list(items)


AI = {"key": "tenyallas", "title": "Tényállás", "kind": "ai", "instructions": "Utasítás"}


@pytest.mark.parametrize(
    ("override", "field"),
    [
        ({"sections": [dict(AI, key="Bad-Key")]}, "sections.0.key"),
        ({"sections": [dict(AI, key="a")]}, "sections.0.key"),
        ({"sections": [dict(AI, key="a" * 41)]}, "sections.0.key"),
        ({"sections": [dict(AI, key="kulcs\n")]}, "sections.0.key"),
        ({"sections": []}, "sections"),
        ({"sections": [dict(AI, key=f"s_{i:02d}") for i in range(21)]}, "sections"),
        ({"sections": [dict(AI, instructions="x" * 4001)]}, "sections.0.instructions"),
        (
            {"sections": [{"key": "fix", "title": "F", "kind": "fixed", "fixed_text": "x" * 8001}]},
            "sections.0.fixed_text",
        ),
        ({"sections": [dict(AI, kind="html")]}, "sections.0.kind"),
        ({"sections": [dict(AI, title="   ")]}, "sections.0.title"),
        ({"name": ""}, "name"),
        ({"name": "x" * 201}, "name"),
        ({"language": "en"}, "language"),
        ({"language": "mr"}, "language"),
        ({"language": "de"}, "language"),
        ({"is_starter": "sometimes"}, "is_starter"),
        ({"unexpected": True}, "unexpected"),
        ({"sections": [dict(AI, evaluate="{{7*7}}")]}, "sections.0.evaluate"),
    ],
)
def test_schema_validation(world, admin_client, override, field):
    response = admin_client.post("/api/templates", json=body(**override))
    assert response.status_code == 422, response.text
    error = response.json()["error"]
    assert error["code"] == "validation_error"
    assert field in error["details"]["fields"]


def test_twenty_sections_with_maximum_lengths_are_accepted(world, admin_client):
    sections = [dict(AI, key=f"s_{i:02d}", instructions="é" * 4000) for i in range(19)]
    sections.append({"key": "zaras", "title": "Záradék", "kind": "fixed", "fixed_text": "ő" * 8000})
    response = admin_client.post("/api/templates", json=body(sections=sections))
    assert response.status_code == 201, response.text
    assert len(response.json()["sections"]) == 20


def test_duplicate_section_keys_are_rejected(world, admin_client):
    response = admin_client.post("/api/templates", json=body(sections=[AI, dict(AI, title="Másik")]))
    assert response.status_code == 422
    error = response.json()["error"]
    assert error["code"] == "duplicate_section_key"
    assert error["details"]["fields"] == {"sections.1.key": ["duplicate_section_key"]}
    assert error["details"]["key"] == "tenyallas"


def test_kind_specific_text_is_required(world, admin_client):
    response = admin_client.post(
        "/api/templates",
        json=body(
            sections=[
                {"key": "fejlec", "title": "Fejléc", "kind": "fixed", "instructions": "x"},
                {"key": "tenyek", "title": "Tények", "kind": "ai", "fixed_text": "x"},
            ]
        ),
    )
    assert response.status_code == 422
    fields = response.json()["error"]["details"]["fields"]
    assert fields == {
        "sections.0.fixed_text": ["required_for_fixed_section"],
        "sections.1.instructions": ["required_for_ai_section"],
    }


@pytest.mark.parametrize("field", ["case_type", "procedural_stage", "objective"])
def test_taxonomy_keys_must_exist_in_the_firm(world, admin_client, field):
    response = admin_client.post("/api/templates", json=body(**{field: "nincs_ilyen"}))
    assert response.status_code == 422
    error = response.json()["error"]
    assert error["code"] == "invalid_template"
    assert error["details"]["fields"] == {field: ["unknown_taxonomy_key"]}


def test_inactive_or_foreign_taxonomy_keys_are_rejected(world, admin_client, db):
    item = db.scalar(
        select(TaxonomyItem).where(TaxonomyItem.firm_id == world.firm.id, TaxonomyItem.key == "munkajog")
    )
    taxonomy.update_item(db, world.firm.id, item.id, is_active=False)
    other_firm = make_firm(db, with_taxonomy=False)
    taxonomy.seed_items(db, other_firm.id, [("case_type", "csaladjog", "Családjog", "Family law")])
    db.commit()
    for key in ("munkajog", "csaladjog"):
        response = admin_client.post("/api/templates", json=body(case_type=key))
        assert response.status_code == 422
        assert response.json()["error"]["code"] == "invalid_template"


def test_unrestricted_taxonomy_is_allowed(world, admin_client):
    response = admin_client.post(
        "/api/templates", json=body(case_type=None, procedural_stage=None, objective=None)
    )
    assert response.status_code == 201
    created = response.json()
    assert (created["case_type"], created["procedural_stage"], created["objective"]) == (None, None, None)


def test_text_is_cleaned_but_placeholders_are_stored_verbatim(world, admin_client):
    sections = [
        {
            "key": "fejlec",
            "title": "  Fejléc\x00 ",
            "kind": "fixed",
            "fixed_text": "{{firm.name}}\r\n{{7*7}}\x07\r\n",
        }
    ]
    response = admin_client.post("/api/templates", json=body(name=" Név\x1b ", sections=sections))
    assert response.status_code == 201, response.text
    created = response.json()
    assert created["name"] == "Név"
    assert created["sections"][0]["title"] == "Fejléc"
    assert created["sections"][0]["fixed_text"] == "{{firm.name}}\n{{7*7}}"


def test_put_replaces_and_bumps_version(world, admin_client, make_client, db):
    created = admin_client.post("/api/templates", json=body()).json()
    replacement = body(
        name="Átdolgozott felszólítás",
        sections=[{"key": "egyetlen", "title": "Egyetlen", "kind": "ai", "instructions": "Új utasítás"}],
    )
    response = admin_client.put(f"/api/templates/{created['id']}", json=replacement)
    assert response.status_code == 200, response.text
    updated = response.json()
    assert updated["version"] == 2
    assert updated["name"] == "Átdolgozott felszólítás"
    assert [s["key"] for s in updated["sections"]] == ["egyetlen"]
    assert admin_client.put(f"/api/templates/{created['id']}", json=replacement).json()["version"] == 3

    lawyer = make_client()
    login(lawyer, world.owner)
    assert lawyer.put(f"/api/templates/{created['id']}", json=replacement).status_code == 403
    assert db.scalar(select(AuditEvent).where(AuditEvent.action == "template.updated")) is not None

    invalid = copy.deepcopy(replacement)
    invalid["sections"].append(dict(invalid["sections"][0]))
    assert admin_client.put(f"/api/templates/{created['id']}", json=invalid).status_code == 422
    assert admin_client.get(f"/api/templates/{created['id']}").json()["version"] == 3


def test_delete_soft_deactivates(world, admin_client, make_client, db):
    template = world.template("ellenkerelem")
    lawyer = make_client()
    login(lawyer, world.owner)
    assert lawyer.delete(f"/api/templates/{template.id}").status_code == 403

    assert admin_client.delete(f"/api/templates/{template.id}").status_code == 204
    db.expire_all()
    stored = db.get(Template, template.id)
    assert stored is not None and stored.is_active is False and stored.version == 1

    listed = {t["id"] for t in admin_client.get("/api/templates").json()}
    assert str(template.id) not in listed
    with_inactive = {t["id"] for t in admin_client.get("/api/templates?include_inactive=true").json()}
    assert str(template.id) in with_inactive
    # non-admins never see inactive templates in lists, but the detail stays readable (drafts reference it)
    assert str(template.id) not in {
        t["id"] for t in lawyer.get("/api/templates?include_inactive=true").json()
    }
    assert lawyer.get(f"/api/templates/{template.id}").json()["is_active"] is False

    assert admin_client.delete(f"/api/templates/{template.id}").status_code == 204  # idempotent
    events = db.scalars(
        select(AuditEvent).where(
            AuditEvent.action == "template.updated", AuditEvent.target_id == str(template.id)
        )
    ).all()
    assert len(events) == 1 and events[0].details == {"change": "deactivated", "version": 1}

    current = admin_client.get(f"/api/templates/{template.id}").json()
    payload = {k: v for k, v in current.items() if k not in READ_ONLY_FIELDS}
    payload["is_active"] = True
    reactivated = admin_client.put(f"/api/templates/{template.id}", json=payload)
    assert reactivated.status_code == 200, reactivated.text
    assert reactivated.json()["is_active"] is True and reactivated.json()["version"] == 2


def test_extra_taxonomy_fixture_matches_library(world, db):
    keys = {
        (i.kind, i.key) for i in db.scalars(select(TaxonomyItem).where(TaxonomyItem.firm_id == world.firm.id))
    }
    assert {(kind, key) for kind, key, _, _ in EXTRA_TAXONOMY} <= keys


def test_language_outside_the_hungarian_profile_reports_invalid_language(world, admin_client):
    response = admin_client.post("/api/templates", json=body(language="en"))
    assert response.status_code == 422
    assert response.json()["error"]["details"]["fields"] == {"language": ["invalid_language"]}


# --------------------------------------------------------------------------- India profile
MARATHI_SECTIONS = [
    {
        "key": "heading",
        "title": "शीर्षक",
        "kind": "fixed",
        "fixed_text": "{{firm.name}}\nसंदर्भ क्रमांक: {{case.reference_no}}\nदिनांक: {{today}}",
    },
    {
        "key": "facts",
        "title": "वस्तुस्थिती",
        "kind": "ai",
        "instructions": "State the dishonour of the cheque with verbatim sources.",
    },
]


@pytest.fixture
def india(db, make_client):
    firm = make_firm(db, name="Deshmukh & Associates", legal_profile="in")
    admin = make_user(db, firm, role="admin", full_name="Adv. Priya Deshmukh")
    client = make_client()
    login(client, admin)
    return firm, client


def _india_body(**overrides: Any) -> dict[str, Any]:
    data = body(
        name="कायदेशीर नोटीस (फर्मचा नमुना)",
        description="धनादेश अनादर – कलम 138 अंतर्गत नोटीस",
        case_type="cheque_dishonour",
        procedural_stage="pre_litigation",
        objective="legal_notice",
        sections=copy.deepcopy(MARATHI_SECTIONS),
    )
    data.update(overrides)
    return data


@pytest.mark.parametrize("language", ["en", "hi", "mr"])
def test_india_firm_creates_templates_in_its_output_languages(india, language):
    _, client = india
    response = client.post("/api/templates", json=_india_body(language=language))
    assert response.status_code == 201, response.text
    created = response.json()
    assert (created["language"], created["is_starter"]) == (language, False)
    assert created["name"] == "कायदेशीर नोटीस (फर्मचा नमुना)"
    assert created["sections"][0]["fixed_text"].startswith("{{firm.name}}\nसंदर्भ क्रमांक")


def test_india_template_without_language_gets_the_firm_default(india):
    _, client = india
    response = client.post("/api/templates", json=_india_body())
    assert response.status_code == 201, response.text
    assert response.json()["language"] == "en"


def test_india_firm_cannot_create_hungarian_templates(india, db):
    _, client = india
    response = client.post("/api/templates", json=_india_body(language="hu"))
    assert response.status_code == 422
    assert response.json()["error"]["details"]["fields"] == {"language": ["invalid_language"]}


def test_is_starter_on_create_and_put(india, db):
    _, client = india
    created = client.post("/api/templates", json=_india_body(language="mr", is_starter=True)).json()
    assert created["is_starter"] is True
    replacement = _india_body(name="कायदेशीर नोटीस (सुधारित)")
    kept = client.put(f"/api/templates/{created['id']}", json=replacement)
    assert kept.status_code == 200, kept.text
    # PUT without language or is_starter keeps both
    assert (kept.json()["language"], kept.json()["is_starter"], kept.json()["version"]) == ("mr", True, 2)
    reviewed = client.put(f"/api/templates/{created['id']}", json={**replacement, "is_starter": False})
    assert reviewed.json()["is_starter"] is False
    events = db.scalars(select(AuditEvent).where(AuditEvent.action == "template.updated")).all()
    assert sorted((e.details["language"], e.details["is_starter"]) for e in events) == [
        ("mr", False),
        ("mr", True),
    ]
    created_event = db.scalar(select(AuditEvent).where(AuditEvent.action == "template.created"))
    assert created_event is not None and created_event.details["is_starter"] is True


@pytest.mark.parametrize("language", ["en", "hi", "mr"])
def test_marking_a_starter_template_reviewed_drops_its_starter_notice(india, db, language):
    """*Mark as reviewed* resends the stored template with ``is_starter: false``: the "must be reviewed by an
    advocate" notice the description starts with goes with the flag, the rest of the description stays."""
    _, client = india
    description = f"{STARTER_DISCLAIMERS[language]}\n\nधनादेश अनादर – कलम 138 अंतर्गत नोटीस"
    starter = _india_body(language=language, is_starter=True, description=description)
    created = client.post("/api/templates", json=starter).json()
    assert created["description"] == description
    edited = client.put(f"/api/templates/{created['id']}", json={**starter, "is_starter": None})
    assert edited.json()["description"] == description  # an ordinary save keeps the notice
    reviewed = client.put(f"/api/templates/{created['id']}", json={**starter, "is_starter": False})
    assert reviewed.status_code == 200, reviewed.text
    assert reviewed.json()["is_starter"] is False
    assert reviewed.json()["description"] == "धनादेश अनादर – कलम 138 अंतर्गत नोटीस"
    # Only clearing the flag drops the notice: a template that is no starter keeps what the admin writes.
    again = client.put(f"/api/templates/{created['id']}", json={**starter, "is_starter": False})
    assert again.json()["description"] == description


def test_language_filter(india, db):
    firm, client = india
    make_template(db, firm, name="Notice EN", language="en")
    make_template(db, firm, name="नोटिस HI", language="hi")
    make_template(db, firm, name="नोटीस MR", language="mr", is_starter=True)
    assert [t["name"] for t in client.get("/api/templates", params={"language": "mr"}).json()] == ["नोटीस MR"]
    assert len(client.get("/api/templates").json()) == 3
    assert client.get("/api/templates", params={"language": "hu"}).json() == []
    assert client.get("/api/templates", params={"language": "xx"}).status_code == 422


def test_stored_hungarian_language_survives_a_profile_switch(world, admin_client):
    switched = admin_client.patch("/api/admin/settings", json={"legal_profile": "in"})
    assert switched.status_code == 200, switched.text
    template = world.template("keresetlevel")
    current = admin_client.get(f"/api/templates/{template.id}").json()
    payload = {k: v for k, v in current.items() if k not in READ_ONLY_FIELDS}
    assert payload["language"] == "hu"
    # unchanged stored language: still editable
    kept = admin_client.put(f"/api/templates/{template.id}", json={**payload, "name": "Keresetlevél (régi)"})
    assert kept.status_code == 200, kept.text
    assert (kept.json()["language"], kept.json()["name"]) == ("hu", "Keresetlevél (régi)")
    # a new Hungarian template is not allowed any more; without a language it gets the new firm default
    assert admin_client.post("/api/templates", json=body(language="hu")).status_code == 422
    assert admin_client.post("/api/templates", json=body()).json()["language"] == "en"
    # moving the old template to English is allowed; moving it back to Hungarian is not
    moved = admin_client.put(f"/api/templates/{template.id}", json={**payload, "language": "en"})
    assert moved.status_code == 200 and moved.json()["language"] == "en"
    back = admin_client.put(f"/api/templates/{template.id}", json={**payload, "language": "hu"})
    assert back.status_code == 422
    assert back.json()["error"]["details"]["fields"] == {"language": ["invalid_language"]}
    # the switch installed the 25 India starter templates (9 general, 16 DRT) next to the Hungarian ones
    starters = [t for t in admin_client.get("/api/templates").json() if t["is_starter"]]
    assert len(starters) == 25 and {t["language"] for t in starters} == {"en", "hi", "mr"}


# --------------------------------------------------------------------------- permanent delete (FU-25)
def _draft_of(db, world, template: Template) -> Draft:
    """A draft of the world's case made from ``template`` (written directly, no AI job)."""
    draft = Draft(
        id=uuid.uuid4(),
        firm_id=world.firm.id,
        case_id=world.case.id,
        template_id=template.id,
        template_version=template.version,
        title="Tervezet a sablonból",
        created_by_id=world.owner.id,
    )
    db.add(draft)
    db.commit()
    return draft


def _deleted_events(db, template_id: object) -> list[AuditEvent]:
    return list(
        db.scalars(
            select(AuditEvent).where(
                AuditEvent.action == "template.deleted", AuditEvent.target_id == str(template_id)
            )
        )
    )


def test_permanent_delete_of_an_unused_template(world, admin_client, db):
    created = admin_client.post("/api/templates", json=body()).json()
    assert created["draft_count"] == 0
    assert admin_client.get(f"/api/templates/{created['id']}").json()["draft_count"] == 0

    response = admin_client.delete(f"/api/templates/{created['id']}", params={"permanent": "true"})
    assert response.status_code == 204, response.text
    db.expire_all()
    assert db.get(Template, uuid.UUID(created["id"])) is None
    (event,) = _deleted_events(db, created["id"])
    assert (event.actor_user_id, event.target_type) == (world.admin.id, "template")
    assert event.details == {
        "name": "Egyszerű felszólítás",
        "language": "hu",
        "is_starter": False,
        "version": 1,
    }
    assert admin_client.get(f"/api/templates/{created['id']}").status_code == 404
    listed = admin_client.get("/api/templates?include_inactive=true").json()
    assert created["id"] not in {t["id"] for t in listed}
    # Gone for good: a second delete, permanent or not, finds nothing.
    again = admin_client.delete(f"/api/templates/{created['id']}", params={"permanent": "true"})
    assert again.status_code == 404
    assert admin_client.delete(f"/api/templates/{created['id']}").status_code == 404
    assert len(_deleted_events(db, created["id"])) == 1


def test_permanent_delete_of_an_inactive_template(world, admin_client, db):
    template = world.template("ellenkerelem")
    template_id, name = template.id, template.name
    assert admin_client.delete(f"/api/templates/{template_id}").status_code == 204  # deactivated first
    response = admin_client.delete(f"/api/templates/{template_id}", params={"permanent": True})
    assert response.status_code == 204, response.text
    db.expire_all()
    assert db.get(Template, template_id) is None
    (event,) = _deleted_events(db, template_id)
    assert event.details == {"name": name, "language": "hu", "is_starter": False, "version": 1}


def test_permanent_delete_is_refused_while_a_draft_uses_the_template(world, admin_client, make_client, db):
    template = world.template("keresetlevel")
    _draft_of(db, world, template)
    _draft_of(db, world, template)
    # An admin sees how many drafts use it, in the detail and in the list; a lawyer does not.
    assert admin_client.get(f"/api/templates/{template.id}").json()["draft_count"] == 2
    listed = {t["id"]: t["draft_count"] for t in admin_client.get("/api/templates").json()}
    assert listed[str(template.id)] == 2 and sorted(listed.values()) == [0, 0, 0, 2]
    lawyer = make_client()
    login(lawyer, world.owner)
    assert lawyer.get(f"/api/templates/{template.id}").json()["draft_count"] is None

    for _ in range(2):  # active, then inactive: refused either way
        response = admin_client.delete(f"/api/templates/{template.id}", params={"permanent": "true"})
        assert response.status_code == 409, response.text
        assert response.json()["error"]["code"] == "template_in_use"
        assert response.json()["error"]["details"] == {"draft_count": 2}
        assert admin_client.delete(f"/api/templates/{template.id}").status_code == 204  # deactivating works
    db.expire_all()
    stored = db.get(Template, template.id)
    assert stored is not None and (stored.name, stored.version) == (template.name, 1)
    assert _deleted_events(db, template.id) == []


def test_the_foreign_key_refuses_a_draft_the_count_missed(world, admin_client, db, monkeypatch):
    """A draft created between the count and the delete: the foreign key ``drafts.template_id`` refuses the
    delete, which answers ``409 template_in_use`` like the count would, and nothing is deleted or audited."""
    template = world.template("keresetlevel")
    _draft_of(db, world, template)
    real_count = template_service.template_draft_count
    calls: list[uuid.UUID] = []

    def count_missing_the_new_draft(session: Any, firm_id: uuid.UUID, template_id: uuid.UUID) -> int:
        calls.append(template_id)
        return 0 if len(calls) == 1 else real_count(session, firm_id, template_id)

    monkeypatch.setattr(template_service, "template_draft_count", count_missing_the_new_draft)
    response = admin_client.delete(f"/api/templates/{template.id}", params={"permanent": "true"})
    assert response.status_code == 409, response.text
    assert response.json()["error"]["code"] == "template_in_use"
    assert response.json()["error"]["details"] == {"draft_count": 1}
    assert calls == [template.id, template.id]
    db.expire_all()
    assert db.get(Template, template.id) is not None
    assert _deleted_events(db, template.id) == []


def test_a_permanent_delete_that_finds_no_row_answers_404(world, admin_client, db, monkeypatch):
    """Two permanent deletes of one template at the same moment: the one that commits second finds no row,
    answers ``404 not_found`` and audits nothing, so the template is deleted and audited once. The first one
    is stood in for by a delete committed in another session after the request loaded the template;
    ``test_postgres_rls`` runs the real race on PostgreSQL."""
    template = world.template("ellenkerelem")
    template_id = template.id
    real_count = template_service.template_draft_count

    def count_then_lose_the_race(session: Any, firm_id: uuid.UUID, counted_id: uuid.UUID) -> int:
        count = real_count(session, firm_id, counted_id)
        db.execute(delete(Template).where(Template.id == counted_id))
        db.commit()
        return count

    monkeypatch.setattr(template_service, "template_draft_count", count_then_lose_the_race)
    response = admin_client.delete(f"/api/templates/{template_id}", params={"permanent": "true"})
    assert response.status_code == 404, response.text
    assert response.json()["error"]["code"] == "not_found"
    db.expire_all()
    assert db.get(Template, template_id) is None
    assert _deleted_events(db, template_id) == []


def test_permanent_delete_is_for_firm_admins_of_the_same_firm(world, admin_client, make_client, db):
    template = world.template("ellenkerelem")
    for user in (world.owner, world.viewer):
        client = make_client()
        login(client, user)
        response = client.delete(f"/api/templates/{template.id}", params={"permanent": "true"})
        assert response.status_code == 403
        assert response.json()["error"]["code"] == "forbidden"

    other_firm = make_firm(db)
    other_admin = make_user(db, other_firm, role="admin")
    other = make_client()
    login(other, other_admin)
    response = other.delete(f"/api/templates/{template.id}", params={"permanent": "true"})
    unknown = other.delete(f"/api/templates/{uuid.uuid4()}", params={"permanent": "true"})
    assert response.status_code == unknown.status_code == 404
    assert response.json()["error"] == unknown.json()["error"]  # a real id answers like a guessed one
    assert other.get("/api/templates").json() == []

    admin_client.auto_csrf = False
    response = admin_client.delete(f"/api/templates/{template.id}", params={"permanent": "true"})
    assert response.status_code == 403 and response.json()["error"]["code"] == "csrf_failed"

    db.expire_all()
    stored = db.get(Template, template.id)
    assert stored is not None and stored.is_active is True
    assert _deleted_events(db, template.id) == []


def test_a_deleted_starter_template_comes_back_with_install_missing_defaults(db, make_client):
    firm = make_firm(db, name="Deshmukh & Associates", legal_profile="in")
    admin = make_user(db, firm, role="admin", full_name="Adv. Priya Deshmukh")
    client = make_client()
    login(client, admin)
    assert client.post("/api/admin/settings/install-defaults").status_code == 200
    templates = client.get("/api/templates").json()
    starter = next(t for t in templates if t["is_starter"] and t["language"] == "mr")

    response = client.delete(f"/api/templates/{starter['id']}", params={"permanent": "true"})
    assert response.status_code == 204, response.text
    (event,) = _deleted_events(db, starter["id"])
    assert event.details == {"name": starter["name"], "language": "mr", "is_starter": True, "version": 1}

    installed = client.post("/api/admin/settings/install-defaults")
    assert installed.status_code == 200, installed.text
    assert installed.json()["template_names"] == [starter["name"]]
    (back,) = [t for t in client.get("/api/templates").json() if t["name"] == starter["name"]]
    assert back["id"] != starter["id"]
    assert (back["language"], back["is_starter"], back["version"], back["sections"]) == (
        "mr",
        True,
        1,
        starter["sections"],
    )


# --------------------------------------------------------------------------- copy (FU-38)
COMPARED_FIELDS = ("description", "case_type", "procedural_stage", "objective", "language", "is_starter")


def _created_events(db, template_id: object) -> list[AuditEvent]:
    return list(
        db.scalars(
            select(AuditEvent).where(
                AuditEvent.action == "template.created", AuditEvent.target_id == str(template_id)
            )
        )
    )


def test_copy_is_an_inactive_version_one_copy_and_audited(world, admin_client, db):
    source = admin_client.get(f"/api/templates/{world.template('keresetlevel').id}").json()
    response = admin_client.post(
        f"/api/templates/{source['id']}/copy", json={"name": "Keresetlevél (másolat)"}
    )
    assert response.status_code == 201, response.text
    copied = response.json()
    assert copied["id"] != source["id"]
    assert copied["name"] == "Keresetlevél (másolat)"
    assert (copied["version"], copied["is_active"], copied["draft_count"]) == (1, False, 0)
    assert {f: copied[f] for f in COMPARED_FIELDS} == {f: source[f] for f in COMPARED_FIELDS}
    assert copied["sections"] == source["sections"]
    (event,) = _created_events(db, copied["id"])
    assert event.actor_user_id == world.admin.id
    assert event.details == {
        "version": 1,
        "sections": len(source["sections"]),
        "is_active": False,
        "language": "hu",
        "is_starter": False,
        "source_template_id": source["id"],
        "source_version": source["version"],
    }
    # an inactive copy is not offered for new drafts: only the admin's list with inactive templates has it
    assert copied["id"] not in {t["id"] for t in admin_client.get("/api/templates").json()}
    listed = admin_client.get("/api/templates", params={"include_inactive": "true"}).json()
    assert copied["id"] in {t["id"] for t in listed}


def test_copy_is_independent_of_its_original(world, admin_client):
    source_id = world.template("keresetlevel").id
    copied = admin_client.post(f"/api/templates/{source_id}/copy", json={"name": "Változat"}).json()
    changed = admin_client.put(
        f"/api/templates/{copied['id']}", json=body(name="Változat", is_active=True, description="Új leírás")
    )
    assert changed.status_code == 200, changed.text
    source = admin_client.get(f"/api/templates/{source_id}").json()
    assert source["description"] != "Új leírás" and source["version"] == 1
    assert [s["key"] for s in source["sections"]] != ["fejlec", "tenyallas"]
    # and the other way round: changing the original leaves the copy as it is
    second = admin_client.post(f"/api/templates/{source_id}/copy", json={"name": "Második"}).json()
    replacement = {k: v for k, v in source.items() if k not in READ_ONLY_FIELDS}
    replacement["sections"] = replacement["sections"][:1]
    assert admin_client.put(f"/api/templates/{source_id}", json=replacement).status_code == 200
    again = admin_client.get(f"/api/templates/{second['id']}").json()
    assert again["sections"] == second["sections"] and len(again["sections"]) > 1


def test_copy_name_defaults_to_the_original_and_is_cut_to_the_limit(world, admin_client):
    source = world.template("keresetlevel")
    unnamed = admin_client.post(f"/api/templates/{source.id}/copy")
    assert unnamed.status_code == 201, unnamed.text
    assert unnamed.json()["name"] == source.name
    assert admin_client.post(f"/api/templates/{source.id}/copy", json={}).json()["name"] == source.name
    long_name = "Á" * 195 + " (másolat)"
    cut = admin_client.post(f"/api/templates/{source.id}/copy", json={"name": long_name})
    assert cut.status_code == 201, cut.text
    assert cut.json()["name"] == "Á" * 195 + " (más"
    for bad in ("   ", "x" * 401, 7):
        refused = admin_client.post(f"/api/templates/{source.id}/copy", json={"name": bad})
        assert refused.status_code == 422, bad
        assert refused.json()["error"]["code"] == "validation_error"
    extra = admin_client.post(f"/api/templates/{source.id}/copy", json={"name": "X", "is_active": True})
    assert extra.status_code == 422


def test_copy_keeps_what_the_original_holds(world, admin_client, db):
    """An inactive original, and a category deactivated since, are copied as they are."""
    created = admin_client.post("/api/templates", json=body(case_type="munkajog")).json()
    assert admin_client.delete(f"/api/templates/{created['id']}").status_code == 204
    item = db.scalar(
        select(TaxonomyItem).where(TaxonomyItem.firm_id == world.firm.id, TaxonomyItem.key == "munkajog")
    )
    taxonomy.update_item(db, world.firm.id, item.id, is_active=False)
    db.commit()
    copied = admin_client.post(f"/api/templates/{created['id']}/copy", json={"name": "Régi"})
    assert copied.status_code == 201, copied.text
    assert (copied.json()["case_type"], copied.json()["is_active"]) == ("munkajog", False)
    assert copied.json()["sections"] == created["sections"]


def test_copy_of_an_india_starter_template_keeps_its_language_and_starter_flag(india, db):
    _, client = india
    created = client.post("/api/templates", json=_india_body(language="mr", is_starter=True)).json()
    copied = client.post(f"/api/templates/{created['id']}/copy", json={"name": f"{created['name']} (प्रत)"})
    assert copied.status_code == 201, copied.text
    data = copied.json()
    assert (data["language"], data["is_starter"], data["is_active"]) == ("mr", True, False)
    assert data["name"] == "कायदेशीर नोटीस (फर्मचा नमुना) (प्रत)"
    assert data["sections"] == created["sections"]


def test_copy_is_for_firm_admins_of_the_same_firm(world, admin_client, make_client, db):
    template = world.template("keresetlevel")
    before = db.query(Template).count()
    for user in (world.owner, world.viewer):
        client = make_client()
        login(client, user)
        response = client.post(f"/api/templates/{template.id}/copy", json={"name": "X"})
        assert response.status_code == 403
        assert response.json()["error"]["code"] == "forbidden"

    other_firm = make_firm(db)
    other_admin = make_user(db, other_firm, role="admin")
    other = make_client()
    login(other, other_admin)
    response = other.post(f"/api/templates/{template.id}/copy", json={"name": "X"})
    unknown = other.post(f"/api/templates/{uuid.uuid4()}/copy", json={"name": "X"})
    assert response.status_code == unknown.status_code == 404
    assert response.json()["error"] == unknown.json()["error"]

    admin_client.auto_csrf = False
    response = admin_client.post(f"/api/templates/{template.id}/copy", json={"name": "X"})
    assert response.status_code == 403 and response.json()["error"]["code"] == "csrf_failed"

    db.expire_all()
    assert db.query(Template).count() == before
    assert db.scalars(select(AuditEvent).where(AuditEvent.action == "template.created")).all() == []
