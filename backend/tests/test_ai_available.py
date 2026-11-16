"""``firm.ai_available`` of ``/api/auth/me`` (FU-1): whether the firm's AI budget allows new AI work.

The flag is a hint for every role (the case screens disable the AI buttons with it), computed with the rule of
``check_budget``; it carries no amounts, and the server-side ``402 ai_budget_exceeded`` check stays as it is.
"""

from __future__ import annotations

from collections.abc import Iterator
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any

import pytest
from sqlalchemy.orm import Session

from tests.conftest import ApiClient, FrozenClock
from tests.factories import (
    DEFAULT_PASSWORD,
    enable_mfa,
    login,
    login_with_mfa,
    make_case,
    make_firm,
    make_invitation,
    make_user,
)
from tests.test_admin_support import make_usage
from verdictum.api.auth import firm_brief
from verdictum.config import Settings
from verdictum.db import set_tenant
from verdictum.errors import AppError
from verdictum.models import Firm
from verdictum.services.usage import budget_exceeded, check_budget, over_budget

NOW = datetime(2026, 3, 2, 9, 0, 0, tzinfo=UTC)  # the ``frozen_time`` start
FIRM_KEYS = {
    "id",
    "name",
    "mfa_required",
    "legal_profile",
    "default_content_language",
    "document_languages",
    "output_languages",
    "ocr_vision_fallback",
    "ai_available",
    # The hours of the hearing reminders (FU-51; null outside the India profile): no amount.
    "hearing_reminder_times",
}
# Words that would give away an amount of the budget or the spend.
AMOUNT_WORDS = ("budget", "spend", "spent", "usd", "cost", "remaining", "amount")


def _walk_keys(value: Any) -> Iterator[str]:
    if isinstance(value, dict):
        for key, child in value.items():
            yield key
            yield from _walk_keys(child)
    elif isinstance(value, list):
        for child in value:
            yield from _walk_keys(child)


def _assert_no_amounts(me: dict[str, Any]) -> None:
    leaked = [key for key in _walk_keys(me) if any(word in key.lower() for word in AMOUNT_WORDS)]
    assert leaked == []
    assert set(me["firm"]) == FIRM_KEYS


def _spend(db: Session, firm: Firm, cost: str, *, at: datetime = NOW) -> None:
    make_usage(db, firm, created_at=at, cost=cost)


# --------------------------------------------------------------------------- the rule
@pytest.mark.parametrize(
    ("spent", "budget", "expected"),
    [
        ("0", None, False),  # no budget: unlimited
        ("1000000", None, False),
        ("0", "0", True),  # a budget of 0 switches AI off from the first request
        ("0.99", "1.00", False),
        ("1.00", "1.00", True),  # reaching the budget is enough
        ("1.01", "1.00", True),
    ],
)
def test_over_budget(spent: str, budget: str | None, expected: bool) -> None:
    assert over_budget(Decimal(spent), None if budget is None else Decimal(budget)) is expected


@pytest.mark.parametrize(
    ("budget", "spent", "expected"),
    [(None, "5.00", False), ("0", None, True), ("1.00", "0.50", False), ("1.00", "1.00", True)],
)
def test_budget_exceeded_agrees_with_check_budget(
    db: Session, frozen_time: FrozenClock, budget: str | None, spent: str | None, expected: bool
) -> None:
    firm = make_firm(db, monthly_ai_budget_usd=None if budget is None else Decimal(budget))
    if spent is not None:
        _spend(db, firm, spent)
    assert budget_exceeded(db, firm) is expected
    if expected:
        with pytest.raises(AppError) as excinfo:
            check_budget(db, firm)
        assert (excinfo.value.code, excinfo.value.status_code) == ("ai_budget_exceeded", 402)
    else:
        check_budget(db, firm)  # no exception


def test_budget_exceeded_counts_only_the_current_month_and_the_firm(
    db: Session, frozen_time: FrozenClock
) -> None:
    firm = make_firm(db, monthly_ai_budget_usd=Decimal("1.00"))
    other = make_firm(db, monthly_ai_budget_usd=Decimal("1.00"))
    _spend(db, firm, "5.00", at=datetime(2026, 2, 27, tzinfo=UTC))  # last month
    _spend(db, other, "5.00")  # another firm
    assert budget_exceeded(db, firm) is False
    _spend(db, firm, "1.00")
    assert budget_exceeded(db, firm) is True
    frozen_time.set(datetime(2026, 4, 1, tzinfo=UTC))  # a new month starts with a fresh budget
    assert budget_exceeded(db, firm) is False


def test_firm_brief_needs_the_firms_tenant(db: Session) -> None:
    """Unscoped, PostgreSQL RLS would hide the usage rows and the flag would always say available."""
    firm = make_firm(db, monthly_ai_budget_usd=Decimal("0"))
    other = make_firm(db)
    with pytest.raises(RuntimeError, match="set_tenant"):
        firm_brief(db, firm)
    set_tenant(db, other.id)
    with pytest.raises(RuntimeError, match="set_tenant"):
        firm_brief(db, firm)
    set_tenant(db, firm.id)
    assert firm_brief(db, firm).ai_available is False


# --------------------------------------------------------------------------- /api/auth/me
def test_ai_is_available_without_a_budget_and_below_it(
    client: ApiClient, db: Session, frozen_time: FrozenClock
) -> None:
    firm = make_firm(db)
    lawyer = make_user(db, firm, role="lawyer")
    _spend(db, firm, "250.00")
    body = login(client, lawyer)
    assert body["user"]["firm"]["ai_available"] is True  # no budget: unlimited

    firm.monthly_ai_budget_usd = Decimal("300.00")
    db.commit()
    assert client.get("/api/auth/me").json()["firm"]["ai_available"] is True


@pytest.mark.parametrize("role", ["lawyer", "assistant", "admin"])
def test_every_role_learns_that_the_budget_is_used_up_without_any_amount(
    make_client: Any, db: Session, frozen_time: FrozenClock, role: str
) -> None:
    firm = make_firm(db, monthly_ai_budget_usd=Decimal("1.00"))
    user = make_user(db, firm, role=role)
    _spend(db, firm, "1.00")
    client: ApiClient = make_client()

    signed_in = login(client, user)["user"]
    me = client.get("/api/auth/me").json()

    for payload in (signed_in, me):
        assert payload["firm"]["ai_available"] is False
        _assert_no_amounts(payload)


def test_flag_follows_the_budget_without_a_new_sign_in_and_the_402_stays(
    make_client: Any, db: Session, frozen_time: FrozenClock
) -> None:
    firm = make_firm(db, monthly_ai_budget_usd=Decimal("1.00"))
    admin = make_user(db, firm, role="admin")
    lawyer = make_user(db, firm, role="lawyer")
    case = make_case(db, firm, admin, members={lawyer: "editor"})
    _spend(db, firm, "1.00")
    lawyer_client: ApiClient = make_client()
    admin_client: ApiClient = make_client()
    login(lawyer_client, lawyer)
    login(admin_client, admin)
    assert lawyer_client.get("/api/auth/me").json()["firm"]["ai_available"] is False

    # The flag is only a hint: a direct API call is still refused by the server.
    question = {"question": "Mikor kötötték a szerződést?"}
    refused = lawyer_client.post(f"/api/cases/{case.id}/qa", json=question)
    assert refused.status_code == 402
    assert refused.json()["error"]["code"] == "ai_budget_exceeded"

    raised = admin_client.patch("/api/admin/settings", json={"monthly_ai_budget_usd": 5})
    assert raised.status_code == 200, raised.text
    assert lawyer_client.get("/api/auth/me").json()["firm"]["ai_available"] is True

    lowered = admin_client.patch("/api/admin/settings", json={"monthly_ai_budget_usd": 0})
    assert lowered.status_code == 200, lowered.text
    assert lawyer_client.get("/api/auth/me").json()["firm"]["ai_available"] is False

    emptied = admin_client.patch("/api/admin/settings", json={"monthly_ai_budget_usd": None})
    assert emptied.status_code == 200, emptied.text
    assert lawyer_client.get("/api/auth/me").json()["firm"]["ai_available"] is True


def test_flag_is_per_firm(make_client: Any, db: Session, frozen_time: FrozenClock) -> None:
    used_up = make_firm(db, monthly_ai_budget_usd=Decimal("1.00"))
    other = make_firm(db, monthly_ai_budget_usd=Decimal("1.00"))
    _spend(db, used_up, "1.00")
    _spend(db, other, "0.40")
    for firm, expected in ((used_up, False), (other, True)):
        client: ApiClient = make_client()
        login(client, make_user(db, firm))
        assert client.get("/api/auth/me").json()["firm"]["ai_available"] is expected


def test_flag_in_the_mfa_and_invitation_sign_ins_and_the_profile_update(
    make_client: Any, db: Session, settings: Settings, frozen_time: FrozenClock
) -> None:
    firm = make_firm(db, monthly_ai_budget_usd=Decimal("0"))
    admin = make_user(db, firm, role="admin")
    enrollment = enable_mfa(db, admin, settings)
    mfa_client: ApiClient = make_client()
    verified = login_with_mfa(mfa_client, admin, enrollment.secret)
    assert verified["user"]["firm"]["ai_available"] is False

    updated = mfa_client.patch("/api/auth/me", json={"full_name": "Dr. Új Név"})
    assert updated.status_code == 200, updated.text
    assert updated.json()["firm"]["ai_available"] is False

    _, token = make_invitation(db, firm, role="lawyer", invited_by=admin)
    invite_client: ApiClient = make_client()
    accepted = invite_client.post(
        f"/api/invitations/{token}/accept",
        json={"full_name": "Dr. Meghívott Ügyvéd", "password": DEFAULT_PASSWORD},
    )
    assert accepted.status_code == 200, accepted.text
    assert accepted.json()["user"]["firm"]["ai_available"] is False
    _assert_no_amounts(accepted.json()["user"])
