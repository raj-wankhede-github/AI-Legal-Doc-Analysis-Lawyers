"""AI usage accounting and the per-firm monthly AI budget.

* :func:`record_usage` writes one ``AIUsage`` row per provider call — successful or not — with the cost
  computed by :mod:`verdictum.ai.pricing`. Like ``audit.record`` it only adds to the caller's session (the
  caller commits, so the usage row is atomic with the result it belongs to).
* :func:`check_budget` is called before starting AI work; it raises 402 ``ai_budget_exceeded`` once the firm's
  month-to-date spend reaches ``Firm.monthly_ai_budget_usd`` (``None`` = unlimited, ``0`` = AI disabled).
  :func:`budget_exceeded` is the same check as a boolean (``ai_available`` of ``/api/auth/me`` is its
  negation), and :func:`over_budget` is the rule itself, also used by the admin usage report.

Budget months are calendar months in UTC. The check is a soft limit: requests already admitted when the budget
is reached still complete (and are recorded).
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from decimal import Decimal

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from verdictum import timeutils
from verdictum.ai.pricing import COST_QUANTUM, cost
from verdictum.ai.provider import AIError, AIRefusalError, AITruncatedError, LLMUsage
from verdictum.errors import AppError
from verdictum.models import AI_USAGE_STATUSES, AIUsage, Firm

AI_PURPOSES = (
    "analysis.facts",
    "analysis.issues",
    "analysis.evidence",
    "qa",
    "draft.generate",
    "draft.revise",
    "ocr.vision",
)
_MAX_ERROR_CODE = 64
_MAX_REQUEST_ID = 200
_MAX_NAME = 100


def month_bounds(now: datetime | None = None) -> tuple[datetime, datetime]:
    """``[start, end)`` of the UTC calendar month containing ``now`` (default: the application clock)."""
    current = timeutils.ensure_utc(now or timeutils.utcnow())
    start = datetime(current.year, current.month, 1, tzinfo=UTC)
    end = (
        datetime(current.year + 1, 1, 1, tzinfo=UTC)
        if current.month == 12
        else start.replace(month=current.month + 1)
    )
    return start, end


def status_for_error(error: BaseException) -> tuple[str, str]:
    """``(AIUsage.status, error_code)`` for a failed AI call."""
    if isinstance(error, AIRefusalError):
        return "refusal", error.code
    if isinstance(error, AITruncatedError):
        return "truncated", error.code
    if isinstance(error, AIError):
        return "error", error.code
    return "error", "internal_error"


def record_usage(
    db: Session,
    *,
    firm_id: uuid.UUID,
    user_id: uuid.UUID | None,
    case_id: uuid.UUID | None,
    purpose: str,
    usage: LLMUsage | None,
    status: str,
    error_code: str | None = None,
    provider: str | None = None,
    model: str | None = None,
) -> AIUsage:
    """Add an ``AIUsage`` row to ``db`` (flushed, not committed) and return it.

    ``usage`` is ``None`` when the call failed before the provider answered; pass ``provider``/``model`` then
    so the row still says what was attempted.
    """
    if purpose not in AI_PURPOSES:
        raise ValueError(f"unknown AI usage purpose {purpose!r}")
    if status not in AI_USAGE_STATUSES:
        raise ValueError(f"unknown AI usage status {status!r}")
    row = AIUsage(
        id=uuid.uuid4(),
        firm_id=firm_id,
        user_id=user_id,
        case_id=case_id,
        purpose=purpose,
        provider=((usage.provider if usage else provider) or "unknown")[:30],
        model=((usage.model if usage else model) or "unknown")[:_MAX_NAME],
        input_tokens=usage.input_tokens if usage else 0,
        output_tokens=usage.output_tokens if usage else 0,
        cache_creation_input_tokens=usage.cache_creation_input_tokens if usage else 0,
        cache_read_input_tokens=usage.cache_read_input_tokens if usage else 0,
        cost_usd=cost(usage),
        latency_ms=usage.latency_ms if usage else 0,
        status=status,
        error_code=error_code[:_MAX_ERROR_CODE] if error_code else None,
        request_id=usage.request_id[:_MAX_REQUEST_ID] if usage and usage.request_id else None,
        created_at=timeutils.utcnow(),
    )
    db.add(row)
    db.flush()
    return row


def record_failure(
    db: Session,
    *,
    firm_id: uuid.UUID,
    user_id: uuid.UUID | None,
    case_id: uuid.UUID | None,
    purpose: str,
    error: BaseException,
    provider: str | None = None,
    model: str | None = None,
) -> AIUsage:
    """:func:`record_usage` for a failed call (status/code from ``error``, usage from ``error.usage``)."""
    status, code = status_for_error(error)
    usage = error.usage if isinstance(error, AIError) else None
    return record_usage(
        db,
        firm_id=firm_id,
        user_id=user_id,
        case_id=case_id,
        purpose=purpose,
        usage=usage,
        status=status,
        error_code=code,
        provider=provider,
        model=model,
    )


def month_to_date_spend(db: Session, firm_id: uuid.UUID) -> Decimal:
    """Total ``cost_usd`` of the firm's AI usage in the current UTC calendar month."""
    start, end = month_bounds()
    total = db.execute(
        select(func.coalesce(func.sum(AIUsage.cost_usd), 0)).where(
            AIUsage.firm_id == firm_id, AIUsage.created_at >= start, AIUsage.created_at < end
        )
    ).scalar_one()
    return Decimal(str(total)).quantize(COST_QUANTUM)


def over_budget(spent: Decimal, budget: Decimal | None) -> bool:
    """The budget rule: ``None`` is unlimited (never used up), otherwise used up once ``spent`` reaches it."""
    return budget is not None and spent >= Decimal(budget)


def budget_exceeded(db: Session, firm: Firm) -> bool:
    """True when the firm's monthly AI budget is used up, so new AI work is refused (:func:`over_budget`).

    The one check behind :func:`check_budget` (402) and ``ai_available`` of ``/api/auth/me``. On PostgreSQL
    ``db`` must be scoped to ``firm`` (``set_tenant``): an unscoped session sees no usage rows at all.
    """
    budget = firm.monthly_ai_budget_usd
    if budget is None:
        return False  # unlimited: no need to add up the month's spend
    return over_budget(month_to_date_spend(db, firm.id), budget)


def check_budget(db: Session, firm: Firm) -> None:
    """Raise 402 ``ai_budget_exceeded`` if the firm's monthly AI budget is used up (``None`` = unlimited)."""
    if budget_exceeded(db, firm):
        raise AppError(
            "ai_budget_exceeded",
            402,
            "The firm's monthly AI budget has been reached. A firm administrator can raise it.",
        )
