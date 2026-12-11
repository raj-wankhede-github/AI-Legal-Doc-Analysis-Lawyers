"""Firm settings: read/update, validation, audit, MFA enforcement gating, the AI budget's effect, the legal
profile (switch, default language, vision OCR switch) and installing a profile's defaults."""

from __future__ import annotations

from decimal import Decimal

import pytest
from sqlalchemy import select

from tests.factories import DEFAULT_TAXONOMY, login, make_firm, make_user, totp_code
from tests.test_admin_support import World, audit_events, error_code, make_usage, make_world
from verdictum.errors import AppError
from verdictum.legal_content.hu_taxonomy import HU_TAXONOMY
from verdictum.legal_content.in_taxonomy import IN_TAXONOMY
from verdictum.models import Firm, TaxonomyItem, Template
from verdictum.services.legal_profiles import IN_PROFILE_TEMPLATES
from verdictum.services.template_library import DEFAULT_TEMPLATES
from verdictum.services.usage import check_budget

HU_SETTINGS = {"legal_profile": "hu", "default_content_language": "hu", "ocr_vision_fallback": True}
IN_KEYS = [f"{s.kind}:{s.key}" for s in IN_TAXONOMY]
IN_NAMES = [t["name"] for t in IN_PROFILE_TEMPLATES]  # 9 general and 16 DRT starters


@pytest.fixture
def world(db, make_client) -> World:
    return make_world(db, make_client)


def _firm(world: World) -> Firm:
    world.db.expire_all()
    firm = world.db.get(Firm, world.firm.id)
    assert firm is not None
    return firm


def test_get_settings(world):
    response = world.admin_client.get("/api/admin/settings")
    assert response.status_code == 200
    assert response.json() == {
        "name": "Kovács & Társai Ügyvédi Iroda",
        "mfa_required": False,
        "monthly_ai_budget_usd": None,
        **HU_SETTINGS,
    }


def test_update_settings_and_audit(world):
    response = world.admin_client.patch(
        "/api/admin/settings",
        json={"name": "  Kovács & Társai Ügyvédi Iroda (Budapest) ", "monthly_ai_budget_usd": 250.5},
    )
    assert response.status_code == 200, response.text
    assert response.json() == {
        "name": "Kovács & Társai Ügyvédi Iroda (Budapest)",
        "mfa_required": False,
        "monthly_ai_budget_usd": 250.5,
        **HU_SETTINGS,
    }
    firm = _firm(world)
    assert firm.name == "Kovács & Társai Ügyvédi Iroda (Budapest)"
    assert Decimal(firm.monthly_ai_budget_usd) == Decimal("250.50")
    (event,) = audit_events(world.db, "settings.updated")
    assert event.target_type == "firm" and event.target_id == str(world.firm.id)
    assert event.details == {
        "changes": {
            "name": {
                "from": "Kovács & Társai Ügyvédi Iroda",
                "to": "Kovács & Társai Ügyvédi Iroda (Budapest)",
            },
            "monthly_ai_budget_usd": {"from": None, "to": "250.50"},
        }
    }
    # GET reflects the change; the budget serializes as a JSON number
    assert world.admin_client.get("/api/admin/settings").json()["monthly_ai_budget_usd"] == 250.5


def test_budget_can_be_removed_with_null_and_unchanged_values_are_not_audited(world):
    client = world.admin_client
    assert client.patch("/api/admin/settings", json={"monthly_ai_budget_usd": "100.00"}).status_code == 200
    assert client.patch("/api/admin/settings", json={"monthly_ai_budget_usd": 100}).status_code == 200
    assert len(audit_events(world.db, "settings.updated")) == 1
    response = client.patch("/api/admin/settings", json={"monthly_ai_budget_usd": None})
    assert response.json()["monthly_ai_budget_usd"] is None
    assert _firm(world).monthly_ai_budget_usd is None
    # compared order-independently: two requests may share a timestamp on a coarse clock
    changes = [
        e.details["changes"]["monthly_ai_budget_usd"] for e in audit_events(world.db, "settings.updated")
    ]
    assert len(changes) == 2
    assert {"from": None, "to": "100.00"} in changes
    assert {"from": "100.00", "to": None} in changes
    # omitting the field keeps the current value
    client.patch("/api/admin/settings", json={"monthly_ai_budget_usd": 5})
    client.patch("/api/admin/settings", json={"name": "Új név"})
    assert Decimal(_firm(world).monthly_ai_budget_usd) == Decimal(5)


@pytest.mark.parametrize(
    "body",
    [
        {},
        {"name": ""},
        {"name": "   "},
        {"name": "x" * 201},
        {"name": None},
        {"mfa_required": None},
        {"mfa_required": "sometimes"},
        {"monthly_ai_budget_usd": -1},
        {"monthly_ai_budget_usd": 100000.01},
        {"monthly_ai_budget_usd": 1000000},
        {"monthly_ai_budget_usd": 10.123},
        {"monthly_ai_budget_usd": "NaN"},
        {"monthly_ai_budget_usd": "Infinity"},
        {"monthly_ai_budget_usd": "lots"},
        {"monthly_ai_budget_usd": True},
        {"slug": "hijack"},
        {"id": "00000000-0000-0000-0000-000000000000"},
        {"legal_profile": None},
        {"legal_profile": "us"},
        {"legal_profile": "IN"},
        {"default_content_language": None},
        {"default_content_language": "de"},
        {"default_content_language": "en"},  # HU firms: hu only
        {"default_content_language": "mr"},
        {"legal_profile": "in", "default_content_language": "hu"},  # not allowed by the new profile
        {"ocr_vision_fallback": None},
        {"ocr_vision_fallback": "sometimes"},
    ],
)
def test_settings_validation(world, body):
    response = world.admin_client.patch("/api/admin/settings", json=body)
    assert response.status_code == 422, (body, response.text)
    assert error_code(response) == "validation_error"
    firm = _firm(world)
    assert (firm.name, firm.mfa_required, firm.monthly_ai_budget_usd) == (
        "Kovács & Társai Ügyvédi Iroda",
        False,
        None,
    )
    assert (firm.legal_profile, firm.default_content_language, firm.ocr_vision_fallback) == ("hu", "hu", True)
    assert _templates(world) == [] and audit_events(world.db, "firm.legal_profile_changed") == []


@pytest.mark.parametrize("language", ["en", "mr"])
def test_default_language_outside_the_profile_reports_invalid_language(world, language):
    response = world.admin_client.patch("/api/admin/settings", json={"default_content_language": language})
    assert response.status_code == 422
    assert response.json()["error"]["details"]["fields"] == {"default_content_language": ["invalid_language"]}


@pytest.mark.parametrize(
    ("value", "stored"), [(0, "0.00"), (100000, "100000.00"), ("0.01", "0.01"), (99.9, "99.90")]
)
def test_budget_boundaries(world, value, stored):
    response = world.admin_client.patch("/api/admin/settings", json={"monthly_ai_budget_usd": value})
    assert response.status_code == 200, response.text
    assert Decimal(_firm(world).monthly_ai_budget_usd) == Decimal(stored)
    assert response.json()["monthly_ai_budget_usd"] == float(stored)


def test_name_is_limited_to_200_characters_and_control_characters_are_removed(world):
    name = "Á" * 199 + "\x07"
    response = world.admin_client.patch("/api/admin/settings", json={"name": name})
    assert response.status_code == 200
    assert response.json()["name"] == "Á" * 199
    assert world.admin_client.patch("/api/admin/settings", json={"name": "B" * 200}).status_code == 200


def test_enabling_mfa_requirement_gates_the_admin_until_enrolment(world):
    client = world.admin_client
    response = client.patch("/api/admin/settings", json={"mfa_required": True})
    assert response.status_code == 200
    assert response.json()["mfa_required"] is True
    (event,) = audit_events(world.db, "settings.updated")
    assert event.details == {"changes": {"mfa_required": {"from": False, "to": True}}}

    # not logged out: /me works and reports the pending enrolment ...
    me = client.get("/api/auth/me")
    assert me.status_code == 200
    assert me.json()["mfa_enrollment_required"] is True
    # ... but every other endpoint (including admin) asks for enrolment first
    blocked = client.get("/api/admin/settings")
    assert blocked.status_code == 403
    assert error_code(blocked) == "mfa_enrollment_required"
    lawyer_blocked = world.client(world.lawyer).get("/api/users/directory")
    assert error_code(lawyer_blocked) == "mfa_enrollment_required"

    # enrolment through the regular account endpoints restores access
    setup = client.post("/api/auth/mfa/setup")
    assert setup.status_code == 200, setup.text
    enabled = client.post("/api/auth/mfa/enable", json={"code": totp_code(setup.json()["secret"])})
    assert enabled.status_code == 200, enabled.text
    assert client.get("/api/admin/settings").status_code == 200

    # turning the requirement off again is possible and audited
    assert client.patch("/api/admin/settings", json={"mfa_required": False}).json()["mfa_required"] is False
    assert world.client(world.lawyer).get("/api/users/directory").status_code == 200


def test_other_firm_settings_are_untouched(world):
    world.admin_client.patch("/api/admin/settings", json={"name": "Saját iroda", "mfa_required": True})
    world.db.expire_all()
    other = world.db.get(Firm, world.other_firm.id)
    assert other is not None
    assert (other.name, other.mfa_required) == ("Horváth Legal Kft.", False)


def test_budget_values_drive_check_budget(world, frozen_time):
    client = world.admin_client
    db = world.db
    make_usage(db, world.firm, created_at=frozen_time.now, cost="7.500000", user=world.lawyer)
    make_usage(db, world.other_firm, created_at=frozen_time.now, cost="500.000000")  # other firm: ignored

    def allowed() -> bool:
        try:
            check_budget(db, _firm(world))
        except AppError as exc:
            assert exc.code == "ai_budget_exceeded" and exc.status_code == 402
            return False
        return True

    assert allowed()  # null = unlimited
    client.patch("/api/admin/settings", json={"monthly_ai_budget_usd": 10})
    assert allowed()
    client.patch("/api/admin/settings", json={"monthly_ai_budget_usd": 7.5})
    assert not allowed()  # spent >= budget
    client.patch("/api/admin/settings", json={"monthly_ai_budget_usd": 0})
    assert not allowed()  # 0 disables AI
    client.patch("/api/admin/settings", json={"monthly_ai_budget_usd": None})
    assert allowed()

    # the usage report shows the same status
    client.patch("/api/admin/settings", json={"monthly_ai_budget_usd": 7.5})
    budget = client.get("/api/admin/usage").json()["budget"]
    assert budget == {
        "monthly_usd": 7.5,
        "spent_this_month_usd": 7.5,
        "remaining_usd": 0.0,
        "exceeded": True,
    }


# --------------------------------------------------------------------------- legal profile
def _templates(world: World, firm: Firm | None = None) -> list[Template]:
    world.db.expire_all()
    target = firm or world.firm
    return list(world.db.scalars(select(Template).where(Template.firm_id == target.id)))


def _taxonomy(world: World, firm: Firm | None = None) -> dict[tuple[str, str], TaxonomyItem]:
    world.db.expire_all()
    target = firm or world.firm
    rows = world.db.scalars(select(TaxonomyItem).where(TaxonomyItem.firm_id == target.id))
    return {(i.kind, i.key): i for i in rows}


def _india_admin_client(world: World, **firm_fields):
    """A firm of the India profile (factory taxonomy subset, vision off) with a logged-in admin."""
    firm = make_firm(world.db, name="Deshmukh & Associates", legal_profile="in", **firm_fields)
    admin = make_user(world.db, firm, role="admin", full_name="Adv. Priya Deshmukh")
    client = world.make_client()
    login(client, admin)
    return firm, client


def test_vision_switch_and_default_language_are_audited_settings(world):
    client = world.admin_client
    response = client.patch("/api/admin/settings", json={"ocr_vision_fallback": False})
    assert response.status_code == 200, response.text
    assert response.json()["ocr_vision_fallback"] is False
    assert _firm(world).ocr_vision_fallback is False
    (event,) = audit_events(world.db, "settings.updated")
    assert event.details == {"changes": {"ocr_vision_fallback": {"from": True, "to": False}}}
    # unchanged values (including the only HU default language) write nothing
    assert client.patch("/api/admin/settings", json={"ocr_vision_fallback": False}).status_code == 200
    assert client.patch("/api/admin/settings", json={"default_content_language": "hu"}).status_code == 200
    assert len(audit_events(world.db, "settings.updated")) == 1
    assert client.get("/api/admin/settings").json()["ocr_vision_fallback"] is False
    assert client.get("/api/auth/me").json()["firm"]["ocr_vision_fallback"] is False


def test_india_firm_chooses_its_default_language(world):
    firm, client = _india_admin_client(world)
    assert client.get("/api/admin/settings").json() | {"name": None} == {
        "name": None,
        "mfa_required": False,
        "monthly_ai_budget_usd": None,
        "legal_profile": "in",
        "default_content_language": "en",
        "ocr_vision_fallback": False,
    }
    response = client.patch("/api/admin/settings", json={"default_content_language": "mr"})
    assert response.status_code == 200, response.text
    assert response.json()["default_content_language"] == "mr"
    (event,) = audit_events(world.db, "settings.updated", firm=firm)
    assert event.details == {"changes": {"default_content_language": {"from": "en", "to": "mr"}}}
    rejected = client.patch("/api/admin/settings", json={"default_content_language": "hu"})
    assert rejected.status_code == 422
    assert rejected.json()["error"]["details"]["fields"] == {"default_content_language": ["invalid_language"]}
    me = client.get("/api/auth/me").json()["firm"]
    assert (me["default_content_language"], me["document_languages"], me["output_languages"]) == (
        "mr",
        ["en", "hi", "mr"],
        ["en", "hi", "mr"],
    )


def test_switch_hu_to_in_installs_defaults_and_turns_vision_off(world):
    hu_before = _taxonomy(world)
    response = world.admin_client.patch("/api/admin/settings", json={"legal_profile": "in"})
    assert response.status_code == 200, response.text
    assert response.json() | {"name": None} == {
        "name": None,
        "mfa_required": False,
        "monthly_ai_budget_usd": None,
        "legal_profile": "in",
        "default_content_language": "en",
        "ocr_vision_fallback": False,
    }
    firm = _firm(world)
    assert (firm.legal_profile, firm.default_content_language, firm.ocr_vision_fallback) == (
        "in",
        "en",
        False,
    )

    (event,) = audit_events(world.db, "firm.legal_profile_changed")
    assert (event.actor_user_id, event.target_type, event.target_id) == (world.admin.id, "firm", str(firm.id))
    assert event.details == {
        "from": "hu",
        "to": "in",
        "default_content_language": {"from": "hu", "to": "en"},
        "ocr_vision_fallback": {"from": True, "to": False},
        "taxonomy_keys": IN_KEYS,
        "template_names": IN_NAMES,
    }
    # side effects of the switch are not "settings" changes, and the switch records no install event
    assert audit_events(world.db, "settings.updated") == []
    assert audit_events(world.db, "firm.defaults_installed") == []

    # non-destructive: the Hungarian categories stay; the India ones carry Hindi and Marathi labels
    items = _taxonomy(world)
    assert len(items) == len(hu_before) + 37
    assert all(items[key].label_hu == item.label_hu for key, item in hu_before.items())
    notice = items[("objective", "legal_notice")]
    assert (notice.label_hu, notice.label_en, notice.label_hi, notice.label_mr) == (
        "Legal notice",
        "Legal notice",
        "कानूनी नोटिस",
        "कायदेशीर नोटीस",
    )
    templates = _templates(world)
    assert sorted(t.name for t in templates) == sorted(IN_NAMES)
    assert all(t.is_starter and t.created_by_id == world.admin.id for t in templates)

    # the session's view follows at once: /me and the public taxonomy
    me = world.admin_client.get("/api/auth/me").json()["firm"]
    assert (me["legal_profile"], me["document_languages"], me["ocr_vision_fallback"]) == (
        "in",
        ["en", "hi", "mr"],
        False,
    )
    public = world.admin_client.get("/api/taxonomy").json()
    cheque = next(t for t in public["case_types"] if t["key"] == "cheque_dishonour")
    assert cheque["label_mr"] == "धनादेश अनादर (एनआय कायदा कलम 138)"

    # the other firm is untouched
    other = world.db.get(Firm, world.other_firm.id)
    assert other is not None and other.legal_profile == "hu" and _templates(world, world.other_firm) == []


@pytest.mark.parametrize("vision", [True, False])
def test_switch_keeps_the_vision_switch_that_the_same_request_sets(world, vision):
    response = world.admin_client.patch(
        "/api/admin/settings", json={"legal_profile": "in", "ocr_vision_fallback": vision}
    )
    assert response.status_code == 200, response.text
    assert response.json()["ocr_vision_fallback"] is vision
    (switch,) = audit_events(world.db, "firm.legal_profile_changed")
    assert "ocr_vision_fallback" not in switch.details
    updates = audit_events(world.db, "settings.updated")
    if vision:  # requested value == stored value: nothing to record
        assert updates == []
    else:
        assert [u.details for u in updates] == [
            {"changes": {"ocr_vision_fallback": {"from": True, "to": False}}}
        ]


def test_switch_with_an_explicit_default_language(world):
    response = world.admin_client.patch(
        "/api/admin/settings", json={"legal_profile": "in", "default_content_language": "hi"}
    )
    assert response.status_code == 200, response.text
    assert response.json()["default_content_language"] == "hi"
    (switch,) = audit_events(world.db, "firm.legal_profile_changed")
    assert "default_content_language" not in switch.details
    (update,) = audit_events(world.db, "settings.updated")
    assert update.details == {"changes": {"default_content_language": {"from": "hu", "to": "hi"}}}


def test_switch_in_to_hu_never_turns_vision_on(world):
    firm, client = _india_admin_client(world)
    response = client.patch("/api/admin/settings", json={"legal_profile": "hu"})
    assert response.status_code == 200, response.text
    body = response.json()
    assert (body["legal_profile"], body["default_content_language"], body["ocr_vision_fallback"]) == (
        "hu",
        "hu",
        False,
    )
    (event,) = audit_events(world.db, "firm.legal_profile_changed", firm=firm)
    assert event.details is not None
    assert event.details["default_content_language"] == {"from": "en", "to": "hu"}
    assert "ocr_vision_fallback" not in event.details
    assert event.details["taxonomy_keys"] == [f"{s.kind}:{s.key}" for s in HU_TAXONOMY]
    assert event.details["template_names"] == [t["name"] for t in DEFAULT_TEMPLATES]


def test_switch_in_to_hu_keeps_vision_that_was_switched_on(world):
    firm, client = _india_admin_client(world, ocr_vision_fallback=True)
    assert (
        client.patch("/api/admin/settings", json={"legal_profile": "hu"}).json()["ocr_vision_fallback"]
        is True
    )
    (event,) = audit_events(world.db, "firm.legal_profile_changed", firm=firm)
    assert "ocr_vision_fallback" not in event.details


def test_repeated_switches_and_installs_add_nothing_twice(world):
    client = world.admin_client
    assert client.patch("/api/admin/settings", json={"legal_profile": "in"}).status_code == 200
    again = client.post("/api/admin/settings/install-defaults")
    assert again.status_code == 200, again.text
    assert again.json() == {"taxonomy_keys": [], "template_names": []}
    assert audit_events(world.db, "firm.defaults_installed") == []

    back = client.patch("/api/admin/settings", json={"legal_profile": "hu"})
    assert back.status_code == 200
    factory_keys = {(kind, key) for kind, key, _, _ in DEFAULT_TAXONOMY}
    switches = audit_events(world.db, "firm.legal_profile_changed")
    assert len(switches) == 2
    hu_switch = next(e for e in switches if e.details["to"] == "hu")
    assert hu_switch.details["taxonomy_keys"] == [
        f"{s.kind}:{s.key}" for s in HU_TAXONOMY if (s.kind, s.key) not in factory_keys
    ]
    assert len(hu_switch.details["template_names"]) == 4

    assert client.patch("/api/admin/settings", json={"legal_profile": "in"}).status_code == 200
    third = next(
        e
        for e in audit_events(world.db, "firm.legal_profile_changed")
        if e.id not in {s.id for s in switches}
    )
    assert (third.details["taxonomy_keys"], third.details["template_names"]) == ([], [])
    names = [t.name for t in _templates(world)]
    assert len(names) == len(set(names)) == 25 + 4
    assert len(_taxonomy(world)) == 14 + 37


def test_install_defaults_endpoint_and_audit(world):
    client = world.admin_client
    response = client.post("/api/admin/settings/install-defaults")
    assert response.status_code == 200, response.text
    factory_keys = {(kind, key) for kind, key, _, _ in DEFAULT_TAXONOMY}
    expected_keys = [f"{s.kind}:{s.key}" for s in HU_TAXONOMY if (s.kind, s.key) not in factory_keys]
    assert response.json() == {
        "taxonomy_keys": expected_keys,
        "template_names": [t["name"] for t in DEFAULT_TEMPLATES],
    }
    (event,) = audit_events(world.db, "firm.defaults_installed")
    assert (event.actor_user_id, event.target_type, event.target_id) == (
        world.admin.id,
        "firm",
        str(world.firm.id),
    )
    assert event.details == {
        "legal_profile": "hu",
        "taxonomy_keys": expected_keys,
        "template_names": [t["name"] for t in DEFAULT_TEMPLATES],
    }
    assert all(t.language == "hu" and not t.is_starter for t in _templates(world))
    # idempotent: nothing more, no further event
    assert client.post("/api/admin/settings/install-defaults").json() == {
        "taxonomy_keys": [],
        "template_names": [],
    }
    assert len(audit_events(world.db, "firm.defaults_installed")) == 1


def test_install_defaults_for_an_india_firm(world):
    firm, client = _india_admin_client(world)
    response = client.post("/api/admin/settings/install-defaults")
    assert response.status_code == 200, response.text
    body = response.json()
    assert len(body["taxonomy_keys"]) == 37 - 6 and body["template_names"] == IN_NAMES
    languages = {t.name: t.language for t in _templates(world, firm)}
    assert languages["कायदेशीर नोटीस – धनादेश अनादर (एनआय कायदा कलम 138) – मराठी"] == "mr"
    assert languages["कानूनी नोटिस – चेक अनादरण (एनआई अधिनियम धारा 138) – हिन्दी"] == "hi"


def _deactivate(world: World, kind: str, key: str) -> None:
    item = _taxonomy(world)[(kind, key)]
    response = world.admin_client.patch(f"/api/admin/taxonomy/{item.id}", json={"is_active": False})
    assert response.status_code == 200, response.text


def test_a_deactivated_category_never_blocks_install_defaults(world):
    """A firm without employment law deactivated "munkajog" before the defaults were installed: every missing
    default is installed (also the template that refers to it), and the category stays inactive."""
    _deactivate(world, "case_type", "munkajog")
    response = world.admin_client.post("/api/admin/settings/install-defaults")
    assert response.status_code == 200, response.text
    assert response.json()["template_names"] == [t["name"] for t in DEFAULT_TEMPLATES]
    assert _taxonomy(world)[("case_type", "munkajog")].is_active is False
    assert any(t.case_type == "munkajog" for t in _templates(world))


def test_a_deactivated_category_never_blocks_a_switch_back(world):
    _deactivate(world, "case_type", "munkajog")
    client = world.admin_client
    assert client.patch("/api/admin/settings", json={"legal_profile": "in"}).status_code == 200
    back = client.patch("/api/admin/settings", json={"legal_profile": "hu"})
    assert back.status_code == 200, back.text
    assert _firm(world).legal_profile == "hu"
    assert len(_templates(world)) == 25 + 4
    assert _taxonomy(world)[("case_type", "munkajog")].is_active is False


def test_a_hungarian_category_keeps_its_label_through_an_india_profile(world):
    """After hu -> in, editing the English label of a Hungarian category does not overwrite its Hungarian
    label (which the switch back needs); an India category's label_hu keeps mirroring label_en."""
    client = world.admin_client
    assert client.patch("/api/admin/settings", json={"legal_profile": "in"}).status_code == 200
    items = _taxonomy(world)
    polgari, notice = items[("case_type", "polgari")], items[("objective", "legal_notice")]
    edited = client.patch(f"/api/admin/taxonomy/{polgari.id}", json={"label_en": "Civil law (general)"})
    assert edited.status_code == 200, edited.text
    assert (edited.json()["label_hu"], edited.json()["label_en"]) == ("Polgári jog", "Civil law (general)")
    mirrored = client.patch(f"/api/admin/taxonomy/{notice.id}", json={"label_en": "Legal notice (s.138)"})
    assert (mirrored.json()["label_hu"], mirrored.json()["label_en"]) == ("Legal notice (s.138)",) * 2
    assert client.patch("/api/admin/settings", json={"legal_profile": "hu"}).status_code == 200
    assert _taxonomy(world)[("case_type", "polgari")].label_hu == "Polgári jog"


def test_categories_of_a_new_profile_follow_the_existing_ones(world):
    client = world.admin_client
    assert client.patch("/api/admin/settings", json={"legal_profile": "in"}).status_code == 200
    public = client.get("/api/taxonomy").json()
    for kind, group in (("case_type", "case_types"), ("objective", "objectives")):
        hungarian = [key for item_kind, key, _, _ in DEFAULT_TAXONOMY if item_kind == kind]
        india = [seed.key for seed in IN_TAXONOMY if seed.kind == kind]
        assert [item["key"] for item in public[group]] == hungarian + india


def test_install_defaults_is_admin_only_and_needs_csrf(world):
    for user in (world.lawyer, world.assistant):
        response = world.client(user).post("/api/admin/settings/install-defaults")
        assert response.status_code == 403
        assert error_code(response) == "forbidden"
    client = world.admin_client
    client.auto_csrf = False
    response = client.post("/api/admin/settings/install-defaults")
    assert (response.status_code, error_code(response)) == (403, "csrf_failed")
    assert _templates(world) == [] and audit_events(world.db, "firm.defaults_installed") == []
