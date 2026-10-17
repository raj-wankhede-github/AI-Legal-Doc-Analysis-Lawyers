"""Firm settings: read/update, validation, audit, MFA enforcement gating and the AI budget's effect."""

from __future__ import annotations

from decimal import Decimal

import pytest

from tests.factories import totp_code
from tests.test_admin_support import World, audit_events, error_code, make_usage, make_world
from verdictum.errors import AppError
from verdictum.models import Firm
from verdictum.services.usage import check_budget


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
