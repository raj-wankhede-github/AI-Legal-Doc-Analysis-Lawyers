"""AI usage accounting (``services.usage``): cost recording, month-to-date spend and the budget gate."""

from __future__ import annotations

from datetime import UTC, datetime
from decimal import Decimal

import pytest
from fastapi import FastAPI, Request
from sqlalchemy import select
from sqlalchemy.orm import Session

from tests.conftest import ApiClient, FrozenClock
from tests.factories import make_case, make_firm, make_user
from verdictum.ai.provider import (
    AIRefusalError,
    AIRetryableError,
    AITruncatedError,
    LLMUsage,
)
from verdictum.errors import AppError
from verdictum.models import AIUsage, Firm
from verdictum.services.usage import (
    check_budget,
    month_bounds,
    month_to_date_spend,
    record_failure,
    record_usage,
    status_for_error,
)


def usage(**overrides: object) -> LLMUsage:
    values: dict[str, object] = {
        "provider": "anthropic",
        "model": "claude-opus-5-5",
        "input_tokens": 1000,
        "output_tokens": 2000,
        "cache_creation_input_tokens": 10_000,
        "cache_read_input_tokens": 100_000,
        "latency_ms": 1234,
        "request_id": "req_123",
        "stop_reason": "end_turn",
    }
    values.update(overrides)
    return LLMUsage(**values)  # type: ignore[arg-type]


def record(db: Session, firm: Firm, amount_usage: LLMUsage | None = None, **kwargs: object) -> AIUsage:
    params: dict[str, object] = {
        "firm_id": firm.id,
        "user_id": None,
        "case_id": None,
        "purpose": "qa",
        "usage": amount_usage if amount_usage is not None else usage(),
        "status": "ok",
    }
    params.update(kwargs)
    return record_usage(db, **params)  # type: ignore[arg-type]


def test_record_usage_persists_tokens_and_cost(db: Session) -> None:
    firm = make_firm(db)
    user = make_user(db, firm)
    case = make_case(db, firm, user)

    row = record_usage(
        db,
        firm_id=firm.id,
        user_id=user.id,
        case_id=case.id,
        purpose="analysis.facts",
        usage=usage(),
        status="ok",
    )
    db.commit()

    stored = db.execute(select(AIUsage).where(AIUsage.id == row.id)).scalar_one()
    assert (stored.provider, stored.model, stored.purpose, stored.status) == (
        "anthropic",
        "claude-opus-5-5",
        "analysis.facts",
        "ok",
    )
    assert (stored.input_tokens, stored.output_tokens) == (1000, 2000)
    assert (stored.cache_creation_input_tokens, stored.cache_read_input_tokens) == (10_000, 100_000)
    # 1000*4 + 2000*20 + 10000*5 + 100000*0.2 = 4000 + 40000 + 50000 + 20000 = 114000 / 1e6
    assert Decimal(stored.cost_usd) == Decimal("0.114000")
    assert (stored.latency_ms, stored.request_id) == (1234, "req_123")
    assert (stored.user_id, stored.case_id, stored.firm_id) == (user.id, case.id, firm.id)


def test_record_usage_is_not_committed_by_itself(db: Session) -> None:
    firm = make_firm(db)
    record(db, firm)
    db.rollback()
    assert db.execute(select(AIUsage)).scalars().all() == []


def test_failed_call_without_usage(db: Session) -> None:
    firm = make_firm(db)
    row = record(
        db,
        firm,
        None,
        usage=None,
        status="error",
        error_code="ai_unavailable",
        provider="anthropic",
        model="m",
    )
    assert (row.provider, row.model, row.input_tokens, row.cost_usd) == ("anthropic", "m", 0, Decimal("0"))
    assert row.error_code == "ai_unavailable"
    anonymous = record(db, firm, None, usage=None, status="error")
    assert (anonymous.provider, anonymous.model) == ("unknown", "unknown")


def test_demo_usage_costs_nothing(db: Session) -> None:
    firm = make_firm(db)
    row = record(db, firm, LLMUsage.empty("demo", "demo-offline"))
    assert row.cost_usd == Decimal("0") and row.provider == "demo"


def test_invalid_purpose_or_status_rejected(db: Session) -> None:
    firm = make_firm(db)
    with pytest.raises(ValueError, match="purpose"):
        record(db, firm, purpose="chat")
    with pytest.raises(ValueError, match="status"):
        record(db, firm, status="weird")


def test_long_values_are_truncated(db: Session) -> None:
    firm = make_firm(db)
    row = record(db, firm, usage(request_id="r" * 500), status="error", error_code="e" * 100)
    db.commit()
    assert len(row.request_id or "") == 200
    assert len(row.error_code or "") == 64


@pytest.mark.parametrize(
    ("error", "status", "code"),
    [
        (AIRefusalError("x", category="cyber"), "refusal", "ai_refused"),
        (AITruncatedError("x"), "truncated", "ai_output_truncated"),
        (AIRetryableError("x"), "error", "ai_unavailable"),
        (RuntimeError("boom"), "error", "internal_error"),
    ],
)
def test_status_for_error(error: BaseException, status: str, code: str) -> None:
    assert status_for_error(error) == (status, code)


def test_record_failure_uses_the_error_usage(db: Session) -> None:
    firm = make_firm(db)
    row = record_failure(
        db,
        firm_id=firm.id,
        user_id=None,
        case_id=None,
        purpose="draft.generate",
        error=AITruncatedError("cut", usage=usage(output_tokens=16000, stop_reason="max_tokens")),
    )
    assert (row.status, row.error_code, row.output_tokens) == ("truncated", "ai_output_truncated", 16000)
    assert row.cost_usd > 0  # truncated calls are billed and therefore recorded
    bare = record_failure(
        db,
        firm_id=firm.id,
        user_id=None,
        case_id=None,
        purpose="qa",
        error=AIRetryableError(),
        provider="anthropic",
    )
    assert (bare.status, bare.provider, bare.cost_usd) == ("error", "anthropic", Decimal("0"))


# --------------------------------------------------------------------------- month-to-date spend / budget
def test_month_bounds() -> None:
    assert month_bounds(datetime(2026, 3, 15, 12, tzinfo=UTC)) == (
        datetime(2026, 3, 1, tzinfo=UTC),
        datetime(2026, 4, 1, tzinfo=UTC),
    )
    assert month_bounds(datetime(2026, 12, 31, 23, 59, tzinfo=UTC))[1] == datetime(2027, 1, 1, tzinfo=UTC)


def test_month_to_date_spend_respects_month_boundaries_and_firm(
    db: Session, frozen_time: FrozenClock
) -> None:
    firm = make_firm(db)
    other = make_firm(db)
    one_dollar = usage(
        input_tokens=250_000, output_tokens=0, cache_creation_input_tokens=0, cache_read_input_tokens=0
    )
    for moment, target in [
        (datetime(2026, 2, 28, 23, 59, 59, tzinfo=UTC), firm),  # previous month
        (datetime(2026, 3, 1, 0, 0, 0, tzinfo=UTC), firm),  # first instant of the month
        (datetime(2026, 3, 31, 23, 59, 59, tzinfo=UTC), firm),  # last second of the month
        (datetime(2026, 4, 1, 0, 0, 0, tzinfo=UTC), firm),  # next month
        (datetime(2026, 3, 10, tzinfo=UTC), other),  # other firm
    ]:
        frozen_time.set(moment)
        record(db, target, one_dollar)
    db.commit()

    frozen_time.set(datetime(2026, 3, 15, 9, 0, tzinfo=UTC))
    assert month_to_date_spend(db, firm.id) == Decimal("2.000000")
    assert month_to_date_spend(db, other.id) == Decimal("1.000000")
    frozen_time.set(datetime(2026, 4, 1, 0, 0, 1, tzinfo=UTC))
    assert month_to_date_spend(db, firm.id) == Decimal("1.000000")
    assert month_to_date_spend(db, make_firm(db).id) == Decimal("0")


def test_unlimited_budget_never_blocks(db: Session, frozen_time: FrozenClock) -> None:
    firm = make_firm(db, monthly_ai_budget_usd=None)
    record(db, firm, usage(input_tokens=10_000_000))
    db.commit()
    check_budget(db, firm)  # no exception


def test_budget_blocks_once_reached(db: Session, frozen_time: FrozenClock) -> None:
    firm = make_firm(db, monthly_ai_budget_usd=Decimal("1.00"))
    half = usage(
        input_tokens=125_000, output_tokens=0, cache_creation_input_tokens=0, cache_read_input_tokens=0
    )
    record(db, firm, half)
    db.commit()
    check_budget(db, firm)  # 0.50 of 1.00 spent

    record(db, firm, half)
    db.commit()
    with pytest.raises(AppError) as excinfo:
        check_budget(db, firm)  # exactly 1.00 spent
    assert (excinfo.value.code, excinfo.value.status_code) == ("ai_budget_exceeded", 402)

    frozen_time.set(datetime(2026, 4, 2, tzinfo=UTC))
    check_budget(db, firm)  # new month, fresh budget


def test_zero_budget_disables_ai(db: Session) -> None:
    firm = make_firm(db, monthly_ai_budget_usd=Decimal("0"))
    with pytest.raises(AppError):
        check_budget(db, firm)


def test_budget_error_uses_the_api_envelope(app: FastAPI, db: Session, make_client) -> None:  # type: ignore[no-untyped-def]
    firm = make_firm(db, monthly_ai_budget_usd=Decimal("0"))
    firm_id = firm.id

    def guarded(request: Request) -> dict[str, str]:
        session: Session = request.app.state.session_factory()
        try:
            check_budget(session, session.get(Firm, firm_id))  # type: ignore[arg-type]
        finally:
            session.close()
        return {"status": "ok"}

    app.add_api_route("/api/_test/budget", guarded, methods=["GET"])
    client: ApiClient = make_client()
    response = client.get("/api/_test/budget")
    assert response.status_code == 402
    body = response.json()
    assert body["error"]["code"] == "ai_budget_exceeded"
    assert body["request_id"]
