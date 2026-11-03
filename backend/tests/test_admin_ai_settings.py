"""Model and effort per AI feature (``/api/admin/ai-settings``): firm administrators only, validation,
resolution (firm override, else deployment default), audit (``firm.ai_model_settings_changed``) and that no
other role or response sees the setting."""

from __future__ import annotations

import json

import pytest

from tests.test_admin_support import World, audit_events, error_code, make_world
from verdictum.ai import model_choice
from verdictum.config import Settings
from verdictum.models import Firm

FEATURES = ["analysis", "draft", "revise", "qa", "ocr"]
OPUS = "claude-opus-5-5"
SONNET = "claude-sonnet-5-5"
HAIKU = "claude-haiku-5-5"
ACTION = "firm.ai_model_settings_changed"
DEFAULT_EFFORTS = {"analysis": "high", "draft": "high", "revise": "high", "qa": "medium", "ocr": "low"}


@pytest.fixture
def world(db, make_client) -> World:
    return make_world(db, make_client)


def _firm(world: World, firm: Firm | None = None) -> Firm:
    world.db.expire_all()
    loaded = world.db.get(Firm, (firm or world.firm).id)
    assert loaded is not None
    return loaded


def _by_feature(body: dict) -> dict[str, dict]:
    return {item["feature"]: item for item in body["features"]}


def _patch(world: World, features: dict, client=None):
    return (client or world.admin_client).patch("/api/admin/ai-settings", json={"features": features})


# --------------------------------------------------------------------------- read
def test_get_lists_every_feature_with_default_override_and_effective_value(world):
    response = world.admin_client.get("/api/admin/ai-settings")
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["llm_provider"] == "demo"
    assert [item["feature"] for item in body["features"]] == FEATURES
    for item in body["features"]:
        default = {"model": OPUS, "effort": DEFAULT_EFFORTS[item["feature"]]}
        assert item == {
            "feature": item["feature"],
            "override": None,
            "default": default,
            "effective": default,
            "server_fallback": False,  # the demo provider never calls Claude
            "max_output_tokens": 32_000 if item["feature"] == "analysis" else 16_000,
        }
    # FU-10: the models' server_fallback applies the same deployment check as the features' (it was True for
    # Opus and Sonnet here before, although the demo provider never calls Claude).
    assert body["models"] == [
        {"model": OPUS, "efforts": ["low", "medium", "high", "xhigh", "max"], "server_fallback": False},
        {"model": SONNET, "efforts": ["low", "medium", "high", "xhigh", "max"], "server_fallback": False},
        {"model": HAIKU, "efforts": ["low", "medium", "high", "xhigh", "max"], "server_fallback": False},
    ]


def test_deployment_defaults_come_from_the_per_feature_settings(world, settings: Settings):
    settings.ai_model_ocr = HAIKU
    settings.ai_effort_qa = "low"
    settings.llm_provider = "anthropic"
    features = _by_feature(world.admin_client.get("/api/admin/ai-settings").json())
    assert features["ocr"]["default"] == {"model": HAIKU, "effort": "low"}
    # Anthropic: "Claude Haiku 5.5 has neither server-side fallback nor fallback credit"
    assert features["ocr"]["server_fallback"] is False
    assert features["qa"]["default"] == {"model": OPUS, "effort": "low"}
    assert features["qa"]["server_fallback"] is True


@pytest.mark.parametrize(
    ("provider", "fallbacks", "expected"),
    [
        ("anthropic", True, {OPUS: True, SONNET: True, HAIKU: False}),
        ("anthropic", False, {OPUS: False, SONNET: False, HAIKU: False}),
        ("bedrock", True, {OPUS: False, SONNET: False, HAIKU: False}),
        ("demo", True, {OPUS: False, SONNET: False, HAIKU: False}),
    ],
)
def test_models_server_fallback_follows_the_deployment_like_the_features(
    world, settings: Settings, provider, fallbacks, expected
):
    """FU-10: models[].server_fallback says whether this deployment would retry the model's refusal
    server-side: the Claude API with VERDICTUM_AI_FALLBACKS on, and a model that has the fallback."""
    settings.llm_provider = provider
    settings.ai_fallbacks = fallbacks
    body = world.admin_client.get("/api/admin/ai-settings").json()
    assert {item["model"]: item["server_fallback"] for item in body["models"]} == expected
    on_api = provider == "anthropic" and fallbacks
    for item in body["features"]:  # every feature runs on Opus 5.5 here
        assert item["server_fallback"] is on_api


def test_the_output_cap_of_each_feature_is_listed(world, settings: Settings):
    """FU-4: the deployment's cap per feature (an empty per-feature setting falls back to the global one)."""
    settings.ai_max_output_tokens = 20_000
    settings.ai_max_output_tokens_analysis = 40_000
    settings.ai_max_output_tokens_qa = 8_000
    features = _by_feature(world.admin_client.get("/api/admin/ai-settings").json())
    assert {name: item["max_output_tokens"] for name, item in features.items()} == {
        "analysis": 40_000,
        "draft": 20_000,
        "revise": 20_000,
        "qa": 8_000,
        "ocr": 20_000,
    }


# --------------------------------------------------------------------------- permissions
@pytest.mark.parametrize("role", ["lawyer", "assistant"])
def test_only_firm_admins_can_read_or_change_it(world, role):
    client = world.client(getattr(world, role))
    response = client.get("/api/admin/ai-settings")
    assert response.status_code == 403 and error_code(response) == "forbidden"
    response = _patch(world, {"qa": {"model": HAIKU, "effort": "low"}}, client=client)
    assert response.status_code == 403 and error_code(response) == "forbidden"
    assert _firm(world).ai_model_settings is None
    assert audit_events(world.db, ACTION) == []


def test_needs_a_session(make_client, world):
    anonymous = make_client()
    assert anonymous.get("/api/admin/ai-settings").status_code == 401


def test_firms_are_isolated(world):
    assert _patch(world, {"qa": {"model": HAIKU, "effort": "low"}}).status_code == 200
    other = world.client(world.other_admin)
    assert _by_feature(other.get("/api/admin/ai-settings").json())["qa"]["override"] is None
    assert _firm(world, world.other_firm).ai_model_settings is None
    assert _patch(world, {"draft": {"model": SONNET, "effort": "medium"}}, client=other).status_code == 200
    assert _firm(world).ai_model_settings == {"qa": {"model": HAIKU, "effort": "low"}}
    assert audit_events(world.db, ACTION, firm=world.other_firm)[0].details["feature"] == "draft"
    assert [e.details["feature"] for e in audit_events(world.db, ACTION, firm=world.firm)] == ["qa"]


def test_nothing_reaches_non_admin_responses(world):
    """Lawyers see neither the firm's choice nor that one exists (``/api/meta``: deployment model)."""
    assert _patch(world, {"qa": {"model": HAIKU, "effort": "xhigh"}}).status_code == 200
    lawyer = world.client(world.lawyer)
    for path in ("/api/meta", "/api/auth/me", "/api/users/directory", "/api/taxonomy"):
        response = lawyer.get(path)
        assert response.status_code == 200, path
        text = json.dumps(response.json())
        assert HAIKU not in text and "ai_model_settings" not in text and "xhigh" not in text, path
    assert lawyer.get("/api/meta").json()["model"] == "demo"
    assert lawyer.get("/api/admin/settings").status_code == 403


# --------------------------------------------------------------------------- set, clear and resolve
def test_set_and_clear_per_feature(world, settings: Settings):
    response = _patch(
        world, {"qa": {"model": SONNET, "effort": "medium"}, "ocr": {"model": HAIKU, "effort": "low"}}
    )
    assert response.status_code == 200, response.text
    features = _by_feature(response.json())
    assert features["qa"]["override"] == features["qa"]["effective"] == {"model": SONNET, "effort": "medium"}
    assert features["ocr"]["effective"] == {"model": HAIKU, "effort": "low"}
    assert features["analysis"]["override"] is None
    firm = _firm(world)
    assert firm.ai_model_settings == {
        "qa": {"model": SONNET, "effort": "medium"},
        "ocr": {"model": HAIKU, "effort": "low"},
    }
    assert model_choice.resolve(settings, firm.ai_model_settings, "qa") == model_choice.AIChoice(
        SONNET, "medium"
    )
    assert model_choice.resolve(settings, firm.ai_model_settings, "draft") == model_choice.AIChoice(
        OPUS, "high"
    )

    # features not listed keep their setting; null clears one
    response = _patch(world, {"qa": None})
    features = _by_feature(response.json())
    assert features["qa"]["override"] is None and features["qa"]["effective"] == {
        "model": OPUS,
        "effort": "medium",
    }
    assert features["ocr"]["override"] == {"model": HAIKU, "effort": "low"}
    _patch(world, {"ocr": None})
    assert _firm(world).ai_model_settings is None  # nothing left: stored as NULL


def test_a_stored_entry_that_is_no_longer_allowed_falls_back_to_the_default(world, settings: Settings):
    stored = {"qa": {"model": "claude-retired-1", "effort": "low"}, "ocr": {"model": HAIKU, "effort": "max"}}
    assert model_choice.resolve(settings, stored, "qa") == model_choice.deployment_default(settings, "qa")
    assert model_choice.resolve(settings, stored, "ocr") == model_choice.AIChoice(HAIKU, "max")
    assert model_choice.resolve(settings, {"qa": "garbage"}, "qa").model == OPUS
    assert model_choice.resolve(settings, None, "revise") == model_choice.AIChoice(OPUS, "high")


# --------------------------------------------------------------------------- validation
@pytest.mark.parametrize(
    ("features", "fields"),
    [
        ({"qa": {"model": "claude-opus-4-1", "effort": "high"}}, {"features.qa.model": ["unknown_model"]}),
        (
            {"qa": {"model": "gpt-5", "effort": "extreme"}},
            {
                "features.qa.model": ["unknown_model"],
                "features.qa.effort": ["unsupported_effort"],
            },
        ),
        (
            {"draft": {"model": HAIKU, "effort": "adaptive"}},
            {"features.draft.effort": ["unsupported_effort"]},
        ),
        ({"chat": {"model": OPUS, "effort": "high"}}, {"features.chat": ["unknown_feature"]}),
        (
            {"chat": None, "qa": {"model": OPUS, "effort": "ultra"}},
            {
                "features.chat": ["unknown_feature"],
                "features.qa.effort": ["unsupported_effort"],
            },
        ),
    ],
)
def test_invalid_choices_are_rejected_with_field_codes(world, features, fields):
    response = _patch(world, {**features, "analysis": {"model": SONNET, "effort": "high"}})
    assert response.status_code == 422
    body = response.json()
    assert body["error"]["code"] == "validation_error" and body["error"]["details"] == {"fields": fields}
    assert _firm(world).ai_model_settings is None  # nothing stored, not even the valid feature
    assert audit_events(world.db, ACTION) == []


def test_an_effort_a_model_does_not_accept_is_rejected(world, monkeypatch):
    """Today every allowed model accepts every level; the pair check still guards a narrower model."""
    monkeypatch.setitem(model_choice.MODEL_EFFORTS, HAIKU, ("low", "medium", "high"))
    response = _patch(world, {"ocr": {"model": HAIKU, "effort": "max"}})
    assert response.status_code == 422
    assert response.json()["error"]["details"] == {"fields": {"features.ocr.effort": ["unsupported_effort"]}}
    assert _patch(world, {"ocr": {"model": HAIKU, "effort": "high"}}).status_code == 200


@pytest.mark.parametrize(
    "body",
    [
        {},
        {"features": {}},
        {"features": None},
        {"features": {"qa": {"model": OPUS}}},
        {"features": {"qa": {"model": OPUS, "effort": "high", "fallbacks": "default"}}},
        {"features": {"qa": {"model": None, "effort": "high"}}},
        {"features": {"qa": "claude-opus-5-5"}},
        {"features": {"qa": None}, "extra": True},
    ],
)
def test_malformed_bodies_are_rejected(world, body):
    response = world.admin_client.patch("/api/admin/ai-settings", json=body)
    assert response.status_code == 422 and error_code(response) == "validation_error"


def test_patch_needs_csrf(world):
    client = world.admin_client
    client.auto_csrf = False
    response = _patch(world, {"qa": {"model": HAIKU, "effort": "low"}})
    assert (response.status_code, error_code(response)) == (403, "csrf_failed")
    assert _firm(world).ai_model_settings is None


# --------------------------------------------------------------------------- audit
def test_each_changed_feature_is_audited_with_previous_and_new_values(world):
    response = _patch(
        world, {"qa": {"model": SONNET, "effort": "medium"}, "draft": {"model": HAIKU, "effort": "low"}}
    )
    assert response.status_code == 200
    events = audit_events(world.db, ACTION)
    assert len(events) == 2
    assert {e.target_type for e in events} == {"firm"} and {e.target_id for e in events} == {
        str(world.firm.id)
    }
    assert {e.actor_user_id for e in events} == {world.admin.id}
    assert sorted((e.details for e in events), key=lambda d: d["feature"]) == [
        {
            "feature": "draft",
            "previous_model": OPUS,
            "previous_effort": "high",
            "previous_is_default": True,
            "new_model": HAIKU,
            "new_effort": "low",
            "new_is_default": False,
        },
        {
            "feature": "qa",
            "previous_model": OPUS,
            "previous_effort": "medium",
            "previous_is_default": True,
            "new_model": SONNET,
            "new_effort": "medium",
            "new_is_default": False,
        },
    ]

    # the same values again, and clearing a feature that has no override: no entry
    assert _patch(world, {"qa": {"model": SONNET, "effort": "medium"}, "analysis": None}).status_code == 200
    assert len(audit_events(world.db, ACTION)) == 2

    # an effort change of one feature, and a reset to the default of another
    assert _patch(world, {"qa": {"model": SONNET, "effort": "high"}, "draft": None}).status_code == 200
    new = [e.details for e in audit_events(world.db, ACTION)][2:]
    assert sorted(new, key=lambda d: d["feature"]) == [
        {
            "feature": "draft",
            "previous_model": HAIKU,
            "previous_effort": "low",
            "previous_is_default": False,
            "new_model": OPUS,
            "new_effort": "high",
            "new_is_default": True,
        },
        {
            "feature": "qa",
            "previous_model": SONNET,
            "previous_effort": "medium",
            "previous_is_default": False,
            "new_model": SONNET,
            "new_effort": "high",
            "new_is_default": False,
        },
    ]


def test_audit_entries_are_listed_and_filterable_for_admins(world):
    _patch(world, {"revise": {"model": SONNET, "effort": "xhigh"}})
    listed = world.admin_client.get("/api/admin/audit", params={"action": "firm."}).json()
    (item,) = [i for i in listed["items"] if i["action"] == ACTION]
    assert item["details"]["feature"] == "revise" and item["details"]["new_effort"] == "xhigh"


# --------------------------------------------------------------------------- batch drafting (FU-8)
BATCH_ACTION = "firm.ai_batch_drafting_changed"


def _batch(world: World, value: object, client=None):
    return (client or world.admin_client).patch("/api/admin/ai-settings", json={"batch_drafting": value})


def test_batch_drafting_is_off_by_default_and_available_with_the_demo_provider(world):
    body = world.admin_client.get("/api/admin/ai-settings").json()
    assert body["batch_drafting"] == {
        "enabled": False,
        "available": True,
        "unavailable_reason": None,
        "poll_seconds": 60,
        "email_enabled": False,
    }
    assert _firm(world).ai_batch_drafting is False


def test_an_admin_switches_batch_drafting_and_each_change_is_audited(world):
    response = _batch(world, True)
    assert response.status_code == 200, response.text
    assert response.json()["batch_drafting"]["enabled"] is True
    assert _firm(world).ai_batch_drafting is True
    assert _batch(world, True).status_code == 200  # unchanged: no second entry
    assert _batch(world, False).json()["batch_drafting"]["enabled"] is False
    events = audit_events(world.db, BATCH_ACTION)
    assert [e.details for e in events] == [{"previous": False, "new": True}, {"previous": True, "new": False}]
    assert all(e.actor_user_id == world.admin.id and e.target_type == "firm" for e in events)
    assert audit_events(world.db, ACTION) == []  # the model settings are untouched


def test_batch_drafting_and_models_in_one_request(world):
    response = world.admin_client.patch(
        "/api/admin/ai-settings",
        json={"features": {"draft": {"model": SONNET, "effort": "high"}}, "batch_drafting": True},
    )
    assert response.status_code == 200, response.text
    firm = _firm(world)
    assert firm.ai_batch_drafting is True and firm.ai_model_settings == {
        "draft": {"model": SONNET, "effort": "high"}
    }
    assert len(audit_events(world.db, ACTION)) == 1 and len(audit_events(world.db, BATCH_ACTION)) == 1


@pytest.mark.parametrize("role", ["lawyer", "assistant"])
def test_only_firm_admins_can_switch_batch_drafting(world, role):
    response = _batch(world, True, client=world.client(getattr(world, role)))
    assert response.status_code == 403 and error_code(response) == "forbidden"
    assert _firm(world).ai_batch_drafting is False
    assert audit_events(world.db, BATCH_ACTION) == []


def test_batch_drafting_needs_csrf_and_a_session(world, make_client):
    client = world.admin_client
    client.auto_csrf = False
    assert error_code(_batch(world, True)) == "csrf_failed"
    assert make_client().patch("/api/admin/ai-settings", json={"batch_drafting": True}).status_code in (
        401,
        403,
    )
    assert _firm(world).ai_batch_drafting is False


def test_batch_drafting_is_per_firm(world):
    assert _batch(world, True).status_code == 200
    other = world.client(world.other_admin)
    assert other.get("/api/admin/ai-settings").json()["batch_drafting"]["enabled"] is False
    assert _batch(world, False, client=other).status_code == 200  # changes the other firm only
    assert _firm(world).ai_batch_drafting is True
    assert _firm(world, world.other_firm).ai_batch_drafting is False
    assert [e.details for e in audit_events(world.db, BATCH_ACTION, firm=world.firm)] == [
        {"previous": False, "new": True}
    ]
    assert audit_events(world.db, BATCH_ACTION, firm=world.other_firm) == []  # no change there


@pytest.mark.parametrize(
    ("overrides", "reason"),
    [({"llm_provider": "bedrock"}, "bedrock"), ({"ai_batch_enabled": False}, "disabled_by_deployment")],
)
def test_batch_drafting_cannot_be_switched_on_where_the_deployment_cannot_use_it(
    world, settings: Settings, overrides, reason
):
    world.firm.ai_batch_drafting = True  # switched on before the deployment changed
    world.db.commit()
    for key, value in overrides.items():
        setattr(settings, key, value)
    body = world.admin_client.get("/api/admin/ai-settings").json()["batch_drafting"]
    assert (body["available"], body["unavailable_reason"]) == (False, reason)
    world.firm.ai_batch_drafting = False
    world.db.commit()
    response = _batch(world, True)
    assert response.status_code == 409 and error_code(response) == "ai_batch_unavailable"
    assert response.json()["error"]["details"] == {"reason": reason}
    assert _firm(world).ai_batch_drafting is False
    assert audit_events(world.db, BATCH_ACTION) == []
    assert _batch(world, False).status_code == 200  # switching off is always possible


@pytest.mark.parametrize(
    "body", [{"batch_drafting": "maybe"}, {"batch_drafting": None}, {"batch_drafting": []}, {"batch": True}]
)
def test_malformed_batch_drafting_bodies_are_rejected(world, body):
    response = world.admin_client.patch("/api/admin/ai-settings", json=body)
    assert response.status_code == 422 and error_code(response) == "validation_error"


def test_the_batch_setting_reaches_no_non_admin_response(world):
    assert _batch(world, True).status_code == 200
    lawyer = world.client(world.lawyer)
    for path in ("/api/meta", "/api/auth/me", "/api/users/directory", "/api/taxonomy"):
        assert "batch" not in json.dumps(lawyer.get(path).json()), path
