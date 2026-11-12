"""Drafts API: permission matrix, tenant isolation, validation, optimistic concurrency, status transitions,
budget / rate limits and deletion; manual edits and the export of an India-profile (Marathi) draft."""

from __future__ import annotations

import io
import uuid
from decimal import Decimal
from typing import Any

import pytest
from docx import Document as load_docx
from sqlalchemy import delete, select

from tests.factories import login, make_case, make_document, make_firm, make_user, run_jobs
from tests.test_drafts_helpers import DraftingWorld, section, setup_drafting, setup_drafting_in
from verdictum.legal_content.in_templates import S138_NOTICE_MR
from verdictum.models import AuditEvent, Draft, DraftVersion, Job, Template
from verdictum.services import drafting

PAGES = [
    "Az Építő-Mester Kft. és a Lakóház Beruházó Zrt. között 2026. február 10-én LB-VSZ-2026/004 számon "
    "vállalkozási szerződés jött létre.\n\n"
    "Ügyfelem 2026. július 15-én kiállította az EM-2026/0147 számú végszámlát bruttó 43 116 500 Ft "
    "összegről, "
    "2026. augusztus 14-i fizetési határidővel.\n\n"
    "A Társaság a végszámla ellenértékét a fizetési határidő lejártáig nem fizette meg.",
]


@pytest.fixture
def world(db) -> DraftingWorld:
    w = setup_drafting(db, sample_case=False)
    make_document(db, w.case, w.owner, pages=PAGES, filename="level.pdf")
    return w


@pytest.fixture
def clients(world, make_client, db):
    other_firm = make_firm(db)
    other_admin = make_user(db, other_firm, role="admin")
    result = {}
    for name, user in (
        ("owner", world.owner),
        ("editor", world.editor),
        ("viewer", world.viewer),
        ("outsider", world.outsider),
        ("admin", world.admin),
        ("other_firm", other_admin),
    ):
        client = make_client()
        login(client, user)
        result[name] = client
    return result


def create_ready_draft(world: DraftingWorld, app, db, objective: str = "fizetesi_felszolitas") -> Draft:
    template = world.template(objective)
    draft = drafting.create_draft(
        db,
        firm_id=world.firm.id,
        case=world.case,
        template=template,
        user_id=world.owner.id,
        title=None,
        instructions=None,
    )
    db.commit()
    run_jobs(app)
    db.expire_all()
    stored = db.get(Draft, draft.id)
    assert stored.current_version_no == 1 and stored.generation_state == "idle"
    return stored


@pytest.fixture
def draft(world, app, db) -> Draft:
    return create_ready_draft(world, app, db)


def first_paragraph(client, draft_id, key="tenyallas") -> dict[str, Any]:
    content = client.get(f"/api/drafts/{draft_id}").json()["current"]["content"]
    return section(content, key)["paragraphs"][0]


def edit_body(base: int, key: str, pid: str, text: str, **extra: Any) -> dict[str, Any]:
    return {
        "base_version_no": base,
        "sections": [{"key": key, "paragraphs": [{"id": pid, "text": text, **extra}]}],
    }


# --------------------------------------------------------------------------- permission matrix
READ_EXPECTED = {"owner": 200, "editor": 200, "viewer": 200, "outsider": 404, "admin": 404, "other_firm": 404}
DENIED_WRITE = {"viewer": 403, "outsider": 404, "admin": 404, "other_firm": 404}


def test_read_endpoints_permission_matrix(world, draft, clients):
    for name, client in clients.items():
        expected = READ_EXPECTED[name]
        assert client.get(f"/api/cases/{world.case.id}/drafts").status_code == expected, name
        assert client.get(f"/api/drafts/{draft.id}").status_code == expected, name
        assert client.get(f"/api/drafts/{draft.id}/versions/1").status_code == expected, name
        export = client.get(f"/api/drafts/{draft.id}/versions/1/export.docx")
        assert export.status_code == {**READ_EXPECTED, "viewer": 403}[name], name
        for response in (
            client.get(f"/api/drafts/{uuid.uuid4()}"),
            client.get(f"/api/drafts/{draft.id}/versions/9"),
        ):
            assert response.status_code == 404
            assert response.json()["error"]["code"] == "not_found"


def test_write_endpoints_are_denied_without_sufficient_role(world, draft, clients, db):
    paragraph = first_paragraph(clients["owner"], draft.id)
    template_id = str(world.template("keresetlevel").id)
    for name, expected in DENIED_WRITE.items():
        client = clients[name]
        calls = [
            client.post(f"/api/cases/{world.case.id}/drafts", json={"template_id": template_id}),
            client.post(f"/api/drafts/{draft.id}/revise", json={"feedback": "Javítsd."}),
            client.post(
                f"/api/drafts/{draft.id}/versions", json=edit_body(1, "tenyallas", paragraph["id"], "Új")
            ),
            client.patch(f"/api/drafts/{draft.id}", json={"title": "Új cím"}),
            client.delete(f"/api/drafts/{draft.id}"),
        ]
        for response in calls:
            assert response.status_code == expected, (name, response.request.url, response.text)
            assert response.json()["error"]["code"] == ("forbidden" if expected == 403 else "not_found")
    # editors may not delete
    response = clients["editor"].delete(f"/api/drafts/{draft.id}")
    assert response.status_code == 403
    db.expire_all()
    assert db.get(Draft, draft.id).current_version_no == 1
    assert db.scalar(select(Draft).where(Draft.id != draft.id)) is None


def test_editor_and_owner_can_create(world, clients, app, db):
    template_id = str(world.template("fizetesi_felszolitas").id)
    for name in ("editor", "owner"):
        response = clients[name].post(f"/api/cases/{world.case.id}/drafts", json={"template_id": template_id})
        assert response.status_code == 202, response.text
    assert len(clients["viewer"].get(f"/api/cases/{world.case.id}/drafts").json()) == 2
    assert run_jobs(app) == 2


# --------------------------------------------------------------------------- create validation
@pytest.mark.parametrize(
    ("payload", "field"),
    [
        ({"template_id": "nem-uuid"}, "template_id"),
        ({}, "template_id"),
        ({"title": "x" * 301}, "title"),
        ({"title": "  "}, "title"),
        ({"instructions": "x" * 4001}, "instructions"),
        ({"extra": 1}, "extra"),
    ],
)
def test_create_validation(world, clients, payload, field):
    body = {"template_id": str(world.template("keresetlevel").id), **payload}
    if payload == {}:
        body.pop("template_id")
    response = clients["editor"].post(f"/api/cases/{world.case.id}/drafts", json=body)
    assert response.status_code == 422
    assert field in response.json()["error"]["details"]["fields"]


def test_create_rejects_unknown_foreign_and_inactive_templates(world, clients, admin_other_firm_template, db):
    url = f"/api/cases/{world.case.id}/drafts"
    for template_id in (uuid.uuid4(), admin_other_firm_template):
        response = clients["editor"].post(url, json={"template_id": str(template_id)})
        assert response.status_code == 422
        assert response.json()["error"]["code"] == "invalid_template"
    template = world.template("ellenkerelem")
    assert clients["admin"].delete(f"/api/templates/{template.id}").status_code == 204
    response = clients["editor"].post(url, json={"template_id": str(template.id)})
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "template_inactive"
    assert db.scalar(select(Draft)) is None and db.scalar(select(Job)) is None


def test_create_answers_unknown_template_when_a_permanent_delete_wins(world, clients, db, monkeypatch):
    """A permanent delete of the template (FU-25) that commits after the request loaded the template: the
    foreign key ``drafts.template_id`` refuses the draft and the request answers ``422 invalid_template``, as
    for a template missing from the start, instead of a 500. The delete is stood in for by another session
    that commits it during the request; ``test_postgres_rls`` runs the real race on PostgreSQL."""
    template = world.template("ellenkerelem")  # no draft uses it
    real_check = drafting.ensure_documents_ready

    def check_then_lose_the_template(session: Any, firm_id: uuid.UUID, case_id: uuid.UUID) -> None:
        real_check(session, firm_id, case_id)
        db.execute(delete(Template).where(Template.id == template.id))
        db.commit()

    monkeypatch.setattr(drafting, "ensure_documents_ready", check_then_lose_the_template)
    url = f"/api/cases/{world.case.id}/drafts"
    response = clients["editor"].post(url, json={"template_id": str(template.id)})
    assert response.status_code == 422, response.text
    error = response.json()["error"]
    assert error["code"] == "invalid_template"
    assert error["details"] == {"fields": {"template_id": ["unknown_template"]}}
    assert db.scalar(select(Draft)) is None and db.scalar(select(Job)) is None
    assert db.scalar(select(AuditEvent).where(AuditEvent.action == "draft.created")) is None


@pytest.fixture
def admin_other_firm_template(db):
    other = setup_drafting(db, sample_case=False, firm_name="Horváth Legal Kft.")
    return other.template("keresetlevel").id


def test_create_requires_a_ready_document(world, clients, db):
    empty_case = make_case(db, world.firm, world.owner, members={world.editor: "editor"})
    make_document(db, empty_case, world.owner, status="processing")
    response = clients["editor"].post(
        f"/api/cases/{empty_case.id}/drafts", json={"template_id": str(world.template("keresetlevel").id)}
    )
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "no_documents_ready"


def test_create_checks_the_ai_budget(world, clients, db):
    world.firm.monthly_ai_budget_usd = Decimal("0")
    db.commit()
    response = clients["editor"].post(
        f"/api/cases/{world.case.id}/drafts", json={"template_id": str(world.template("keresetlevel").id)}
    )
    assert response.status_code == 402
    assert response.json()["error"]["code"] == "ai_budget_exceeded"
    assert db.scalar(select(Draft)) is None


def test_ai_endpoints_are_rate_limited(world, clients):
    url = f"/api/cases/{world.case.id}/drafts"
    for _ in range(30):
        assert clients["editor"].post(url, json={"template_id": str(uuid.uuid4())}).status_code == 422
    response = clients["editor"].post(url, json={"template_id": str(uuid.uuid4())})
    assert response.status_code == 429
    assert response.json()["error"]["code"] == "rate_limited"
    assert int(response.headers["Retry-After"]) > 0
    # the limit is per user
    assert clients["owner"].post(url, json={"template_id": str(uuid.uuid4())}).status_code == 422


# --------------------------------------------------------------------------- revise
@pytest.mark.parametrize(
    ("payload", "field"),
    [
        ({"feedback": ""}, "feedback"),
        ({"feedback": "   \n "}, "feedback"),
        ({"feedback": "x" * 4001}, "feedback"),
        ({"feedback": "ok", "section_keys": ["Rossz Kulcs"]}, "section_keys.0"),
        ({"feedback": "ok", "section_keys": [f"k_{i:02d}" for i in range(21)]}, "section_keys"),
        ({"feedback": "ok", "section_keys": ["nincs_ilyen"]}, "section_keys.0"),
        ({"feedback": "ok", "section_keys": ["tenyallas", "fejlec"]}, "section_keys.1"),
    ],
)
def test_revise_validation(draft, clients, payload, field):
    response = clients["editor"].post(f"/api/drafts/{draft.id}/revise", json=payload)
    assert response.status_code == 422, response.text
    assert field in response.json()["error"]["details"]["fields"]


def test_revise_conflicts(world, draft, clients, app, db):
    url = f"/api/drafts/{draft.id}/revise"
    assert clients["editor"].post(url, json={"feedback": "Első"}).status_code == 202
    response = clients["owner"].post(url, json={"feedback": "Második"})
    assert response.status_code == 409 and response.json()["error"]["code"] == "generation_in_progress"
    paragraph = first_paragraph(clients["owner"], draft.id)
    response = clients["owner"].post(
        f"/api/drafts/{draft.id}/versions",
        json=edit_body(1, "tenyallas", paragraph["id"], "Közben szerkesztve"),
    )
    assert response.status_code == 409 and response.json()["error"]["code"] == "generation_in_progress"
    run_jobs(app)
    assert clients["owner"].get(f"/api/drafts/{draft.id}").json()["current_version_no"] == 2

    # a draft whose first generation failed has nothing to revise
    failed = Draft(
        id=uuid.uuid4(),
        firm_id=world.firm.id,
        case_id=world.case.id,
        template_id=draft.template_id,
        template_version=1,
        title="Sikertelen",
        created_by_id=world.owner.id,
        generation_state="failed",
        generation_error_code="ai_refused",
    )
    db.add(failed)
    db.commit()
    response = clients["owner"].post(f"/api/drafts/{failed.id}/revise", json={"feedback": "x"})
    assert response.status_code == 409 and response.json()["error"]["code"] == "conflict"


def test_stale_revision_fails_with_version_conflict(draft, clients, app, db):
    assert (
        clients["editor"].post(f"/api/drafts/{draft.id}/revise", json={"feedback": "Javítsd"}).status_code
        == 202
    )
    db.expire_all()
    stored = db.get(Draft, draft.id)
    progress = dict(stored.generation_progress)
    progress["request"] = {
        **progress["request"],
        "base_version_no": 0,
    }  # someone saved a newer version meanwhile
    stored.generation_progress = progress
    db.commit()
    run_jobs(app)
    detail = clients["editor"].get(f"/api/drafts/{draft.id}").json()
    assert detail["generation_state"] == "failed"
    assert detail["generation_error_code"] == "version_conflict"
    assert detail["current_version_no"] == 1
    job = db.scalar(select(Job).where(Job.kind == "draft.revise"))
    assert job.status == "failed" and job.last_error.startswith("version_conflict")
    # the lawyer can simply ask again
    assert (
        clients["editor"].post(f"/api/drafts/{draft.id}/revise", json={"feedback": "Újra"}).status_code == 202
    )
    run_jobs(app)
    assert clients["editor"].get(f"/api/drafts/{draft.id}").json()["current_version_no"] == 2


# --------------------------------------------------------------------------- manual edit
def test_manual_edit_optimistic_concurrency(draft, clients, db):
    paragraph = first_paragraph(clients["owner"], draft.id)
    url = f"/api/drafts/{draft.id}/versions"
    first = clients["editor"].post(
        url, json=edit_body(1, "tenyallas", paragraph["id"], "Szerkesztő változata")
    )
    assert first.status_code == 201
    second = clients["owner"].post(
        url, json=edit_body(1, "tenyallas", paragraph["id"], "Tulajdonos változata")
    )
    assert second.status_code == 409
    error = second.json()["error"]
    assert error["code"] == "version_conflict" and error["details"] == {"current_version_no": 2}
    third = clients["owner"].post(
        url, json=edit_body(2, "tenyallas", paragraph["id"], "Tulajdonos változata")
    )
    assert third.status_code == 201 and third.json()["version_no"] == 3
    db.expire_all()
    assert [v.version_no for v in db.scalars(select(DraftVersion).order_by(DraftVersion.version_no))] == [
        1,
        2,
        3,
    ]
    event = db.scalar(select(AuditEvent).where(AuditEvent.action == "draft.edited"))
    assert event.details["paragraphs_changed"] == 1 and event.details["base_version_no"] == 1


def test_manual_edit_validation(draft, clients):
    owner = clients["owner"]
    paragraph = first_paragraph(owner, draft.id)
    fixed = first_paragraph(owner, draft.id, "fejlec")
    url = f"/api/drafts/{draft.id}/versions"
    cases = [
        (edit_body(1, "tenyallas", "p-00000000", "x"), 422, "unknown_paragraph"),
        (
            edit_body(1, "fejlec", paragraph["id"], "x"),
            422,
            "unknown_paragraph",
        ),  # paragraph of another section
        (edit_body(1, "nincs_ilyen", paragraph["id"], "x"), 422, "unknown_paragraph"),
        (edit_body(1, "tenyallas", paragraph["id"], "x" * 20_001), 422, "validation_error"),
        (edit_body(1, "tenyallas", "P-ABCDEF12", "x"), 422, "validation_error"),
        (edit_body(0, "tenyallas", paragraph["id"], "x"), 422, "validation_error"),
        (edit_body(1, "tenyallas", paragraph["id"], paragraph["text"]), 422, "validation_error"),  # no change
        ({"base_version_no": 1, "sections": []}, 422, "validation_error"),
        (
            {
                "base_version_no": 1,
                "sections": [
                    {"key": "tenyallas", "paragraphs": [{"id": paragraph["id"], "text": "a"}]},
                    {"key": "tenyallas", "paragraphs": [{"id": paragraph["id"], "text": "b"}]},
                ],
            },
            422,
            "validation_error",
        ),
        (edit_body(5, "tenyallas", paragraph["id"], "x"), 409, "version_conflict"),
    ]
    for body, status, code in cases:
        response = owner.post(url, json=body)
        assert response.status_code == status, (body, response.text)
        assert response.json()["error"]["code"] == code
    # 20 000 characters are fine, also in a fixed (template) paragraph
    response = owner.post(url, json=edit_body(1, "fejlec", fixed["id"], "é" * 20_000))
    assert response.status_code == 201
    edited = section(response.json()["content"], "fejlec")["paragraphs"][0]
    assert edited["edited"] is True and edited["support"] == "no_source"


def test_manual_edit_review_flags(draft, clients):
    owner = clients["owner"]
    url = f"/api/drafts/{draft.id}/versions"
    paragraph = first_paragraph(owner, draft.id)
    assert paragraph["needs_review"] is False

    response = owner.post(url, json=edit_body(1, "tenyallas", paragraph["id"], "Kelt: [[HIÁNYZÓ: dátum]]"))
    flagged = section(response.json()["content"], "tenyallas")["paragraphs"][0]
    assert flagged["needs_review"] is True and flagged["review_note"] == drafting.DEFAULT_MARKER_NOTE
    assert "dátum" in response.json()["content"]["missing_information"]

    # the lawyer cannot clear the flag while the placeholder is still there
    response = owner.post(
        url, json=edit_body(2, "tenyallas", paragraph["id"], "Kelt: [[HIÁNYZÓ: dátum]] ", needs_review=False)
    )
    assert response.status_code == 422  # trailing whitespace is trimmed → identical text, flag cannot change

    response = owner.post(url, json=edit_body(2, "tenyallas", paragraph["id"], "Kelt: 2026. október 1."))
    filled = section(response.json()["content"], "tenyallas")["paragraphs"][0]
    assert filled["needs_review"] is False and filled["review_note"] is None  # marker was the only reason
    assert "dátum" not in response.json()["content"]["missing_information"]

    response = owner.post(
        url, json=edit_body(3, "tenyallas", paragraph["id"], "Kelt: 2026. október 1.", needs_review=True)
    )
    assert response.status_code == 201
    marked = section(response.json()["content"], "tenyallas")["paragraphs"][0]
    assert marked["needs_review"] is True and marked["review_note"] == drafting.LAWYER_FLAG_NOTE

    response = owner.post(
        url, json=edit_body(4, "tenyallas", paragraph["id"], "Kelt: 2026. október 1.", needs_review=False)
    )
    cleared = section(response.json()["content"], "tenyallas")["paragraphs"][0]
    assert cleared["needs_review"] is False and cleared["review_note"] is None
    assert response.json()["content"]["review"]["needs_review"] == sum(
        1 for s in response.json()["content"]["sections"] for p in s["paragraphs"] if p["needs_review"]
    )


def test_filling_an_empty_case_field_clears_the_flag_of_the_fixed_paragraph(world, app, db, clients):
    """A fixed paragraph flagged only because a case field was empty is cleared once the lawyer replaces the
    marker (docs/workflows.md §2.9), like a paragraph flagged for an AI marker."""
    world.case.reference_no = None
    db.commit()
    draft = create_ready_draft(world, app, db)
    owner = clients["owner"]
    heading = first_paragraph(owner, draft.id, key="fejlec")
    assert "Ügyszámunk: [[HIÁNYZÓ: ügyszám]]" in heading["text"]
    assert heading["needs_review"] is True
    assert heading["review_note"] == "Az ügy adataiból hiányzik: ügyszám."  # the field, not case.reference_no

    filled = heading["text"].replace("[[HIÁNYZÓ: ügyszám]]", "KT/2026/0999")
    response = owner.post(
        f"/api/drafts/{draft.id}/versions", json=edit_body(1, "fejlec", heading["id"], filled)
    )
    assert response.status_code == 201, response.text
    paragraph = section(response.json()["content"], "fejlec")["paragraphs"][0]
    assert paragraph["text"] == filled and paragraph["edited"] is True
    assert paragraph["needs_review"] is False and paragraph["review_note"] is None


@pytest.mark.parametrize(
    ("note", "cleared"),
    [
        (None, True),
        (drafting.DEFAULT_MARKER_NOTE, True),
        ("Az ügy adataiból hiányzik: ügyszám.", True),
        ("Az ügy adataiból hiányzik: case.reference_no", True),  # a draft written before the labelled note
        ("मामले के विवरण में अनुपलब्ध: संदर्भ संख्या।", True),  # a fixed section in another language
        ("Ismeretlen helyőrző a sablonban: {{x}}. Az ügy adataiból hiányzik: ügyszám.", False),
        (drafting.LAWYER_FLAG_NOTE, False),
        ("A teljesítés napja vitatott.", False),  # the model's own reason
    ],
)
def test_only_a_missing_data_note_is_cleared_with_its_marker(note, cleared):
    paragraph = {"text": "Ügyszámunk: KT/2026/0999", "needs_review": True, "review_note": note}
    drafting._apply_flags(
        paragraph, old_text="Ügyszámunk: [[HIÁNYZÓ: ügyszám]]", text_changed=True, requested=None
    )
    assert paragraph["needs_review"] is (not cleared)
    assert paragraph["review_note"] == (None if cleared else note)


# --------------------------------------------------------------------------- status / rename / delete
def test_status_transitions(world, draft, clients, db):
    url = f"/api/drafts/{draft.id}"
    editor, owner = clients["editor"], clients["owner"]
    response = editor.patch(url, json={"status": "in_review", "title": " Átnézésre "})
    assert response.status_code == 200
    assert response.json()["status"] == "in_review" and response.json()["title"] == "Átnézésre"

    response = editor.patch(url, json={"status": "final"})
    assert response.status_code == 403 and response.json()["error"]["code"] == "forbidden"
    assert owner.patch(url, json={"status": "final"}).json()["status"] == "final"

    paragraph = first_paragraph(owner, draft.id)
    for response in (
        owner.post(f"{url}/versions", json=edit_body(1, "tenyallas", paragraph["id"], "Végleges után")),
        owner.post(f"{url}/revise", json={"feedback": "Még egy kör"}),
    ):
        assert response.status_code == 409 and response.json()["error"]["code"] == "draft_final"
    assert editor.patch(url, json={"status": "draft"}).status_code == 403  # only owners reopen
    assert editor.patch(url, json={"status": "final"}).status_code == 200  # no change → no permission needed
    assert owner.patch(url, json={"status": "draft"}).json()["status"] == "draft"

    assert editor.patch(url, json={}).status_code == 422
    assert editor.patch(url, json={"status": "archived"}).status_code == 422
    assert editor.patch(url, json={"title": "x" * 301}).status_code == 422

    events = db.scalars(select(AuditEvent).where(AuditEvent.action == "draft.status_changed")).all()
    assert [(e.details["from"], e.details["to"]) for e in events] == [
        ("draft", "in_review"),
        ("in_review", "final"),
        ("final", "draft"),
    ]
    assert db.scalar(select(AuditEvent).where(AuditEvent.action == "draft.updated")).details == {
        "fields": ["title"]
    }


def test_status_requires_a_version(world, clients, db, draft):
    pending = Draft(
        id=uuid.uuid4(),
        firm_id=world.firm.id,
        case_id=world.case.id,
        template_id=draft.template_id,
        template_version=1,
        title="Folyamatban",
        created_by_id=world.owner.id,
        generation_state="running",
    )
    db.add(pending)
    db.commit()
    response = clients["owner"].patch(f"/api/drafts/{pending.id}", json={"status": "in_review"})
    assert response.status_code == 409 and response.json()["error"]["code"] == "invalid_status_transition"
    listed = clients["viewer"].get(f"/api/cases/{world.case.id}/drafts").json()
    assert {d["id"] for d in listed} == {str(draft.id), str(pending.id)}
    assert next(d for d in listed if d["id"] == str(pending.id))["generation_progress"] == {
        "done": 0,
        "total": 0,
    }


def test_delete_draft(world, draft, clients, app, db):
    # a queued revision of a deleted draft becomes a no-op
    assert clients["editor"].post(f"/api/drafts/{draft.id}/revise", json={"feedback": "x"}).status_code == 202
    response = clients["owner"].delete(f"/api/drafts/{draft.id}")
    assert response.status_code == 204
    assert clients["owner"].get(f"/api/drafts/{draft.id}").status_code == 404
    assert db.scalar(select(DraftVersion)) is None
    assert run_jobs(app) == 1
    assert db.scalar(select(Job).where(Job.kind == "draft.revise")).status == "succeeded"
    event = db.scalar(select(AuditEvent).where(AuditEvent.action == "draft.deleted"))
    assert event.target_id == str(draft.id) and event.case_id == world.case.id


def test_cross_firm_draft_ids_are_not_found(world, draft, clients):
    other = clients["other_firm"]
    base = f"/api/drafts/{draft.id}"
    responses = [
        other.get(base),
        other.get(f"{base}/versions/1"),
        other.get(f"{base}/versions/1/export.docx"),
        other.post(f"{base}/revise", json={"feedback": "x"}),
        other.post(f"{base}/versions", json=edit_body(1, "tenyallas", "p-00000000", "x")),
        other.patch(base, json={"title": "x"}),
        other.delete(base),
        other.get(f"/api/cases/{world.case.id}/drafts"),
        other.post(f"/api/cases/{world.case.id}/drafts", json={"template_id": str(draft.template_id)}),
    ]
    for response in responses:
        assert response.status_code == 404, response.request.url
        assert response.json()["error"]["code"] == "not_found"


# --------------------------------------------------------------------------- India profile
def test_india_manual_edit_notes_and_export_follow_the_draft_language(app, db, make_client):
    world = setup_drafting_in(db, case_language="mr")
    draft = drafting.create_draft(
        db,
        firm_id=world.firm.id,
        case=world.case,
        template=world.template(S138_NOTICE_MR["name"]),
        user_id=world.owner.id,
        title=None,
        instructions=None,
    )
    db.commit()
    run_jobs(app)
    client = make_client()
    login(client, world.owner)
    url = f"/api/drafts/{draft.id}/versions"
    detail = client.get(f"/api/drafts/{draft.id}").json()
    assert detail["current"]["content"]["generation"]["output_language"] == "mr"
    pid = section(detail["current"]["content"], "transaction")["paragraphs"][0]["id"]
    texts = drafting.DRAFT_TEXTS["mr"]

    def edit(base: int, text: str, **extra: Any) -> dict[str, Any]:
        response = client.post(url, json=edit_body(base, "transaction", pid, text, **extra))
        assert response.status_code == 201, response.text
        body: dict[str, Any] = response.json()
        return body

    cleared = section(edit(1, "धनादेश परत आला.", needs_review=False)["content"], "transaction")
    assert (
        cleared["paragraphs"][0]["needs_review"] is False and cleared["paragraphs"][0]["review_note"] is None
    )
    flagged = section(edit(2, "धनादेश १४.०८.२०२६ रोजी परत आला.", needs_review=True)["content"], "transaction")
    assert (
        flagged["paragraphs"][0]["review_note"] == texts.lawyer_flag_note == "वकिलांनी तपासणीसाठी चिन्हांकित केले."
    )
    edit(3, "धनादेश १४.०८.२०२६ रोजी परत आला.", needs_review=False)
    body = edit(4, "पत्ता: [[अनुपलब्ध: पत्ता]]")
    marked = section(body["content"], "transaction")["paragraphs"][0]
    assert marked["text"] == "पत्ता: [[अनुपलब्ध: पत्ता]]"  # the advocate's text is stored as typed
    assert marked["needs_review"] is True and marked["review_note"] == texts.marker_note
    assert "पत्ता" in body["content"]["missing_information"]
    assert body["content"]["generation"]["output_language"] == "mr"  # manual edits keep the language

    response = client.get(f"/api/drafts/{draft.id}/versions/5/export.docx")
    assert response.status_code == 200
    document = load_docx(io.BytesIO(response.content))
    texts_in_docx = [p.text for p in document.paragraphs]
    assert "स्रोत" in texts_in_docx and "अनुपलब्ध माहिती" in texts_in_docx  # Marathi export labels
    assert any(t.startswith("⚠ प्रारंभिक नमुन्यावरून तयार") for t in texts_in_docx)  # starter template notice
    assert document.core_properties.language == "mr-IN"
    # The filename follows the draft language too: a Devanagari-only title falls back to "draft", never to the
    # Hungarian "tervezet".
    db.refresh(draft)
    draft.title = "कायदेशीर नोटीस"
    db.commit()
    disposition = client.get(f"/api/drafts/{draft.id}/versions/5/export.docx").headers["content-disposition"]
    assert disposition.startswith('attachment; filename="draft_v5.docx"; filename*=UTF-8')
