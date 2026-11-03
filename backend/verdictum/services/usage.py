"""AI usage accounting and the per-firm monthly AI budget.

* :func:`record_usage` writes one ``AIUsage`` row per provider call — successful or not — with the cost
  computed by :mod:`verdictum.ai.pricing`. Like ``audit.record`` it only adds to the caller's session (the
  caller commits, so the usage row is atomic with the result it belongs to). A call made through the Message
  Batches API (draft generation in batch mode, FU-8) is flagged ``batch`` and costs half.
* :func:`check_budget` is called before starting AI work; it raises 402 ``ai_budget_exceeded`` once the firm's
  month-to-date spend reaches ``Firm.monthly_ai_budget_usd`` (``None`` = unlimited, ``0`` = AI disabled).
  :func:`budget_exceeded` is the same check as a boolean (``ai_available`` of ``/api/auth/me`` is its
  negation), and :func:`over_budget` is the rule itself, also used by the admin usage report.

Budget months are calendar months in UTC. The check is a soft limit: requests already admitted when the budget
is reached still complete (and are recorded).

Budget alerts (follow-up FU-2): after a charged usage row, :func:`record_usage` checks whether the firm's
spend in that UTC month has reached 90% or 100% of a budget above 0 (``BUDGET_ALERT_THRESHOLDS``). The first
row that does so creates a ``FirmBudgetAlert`` with ``INSERT … ON CONFLICT DO NOTHING``; only that request
writes the audit entry ``firm.ai_budget_threshold_reached`` and queues the e-mail job ``budget_alert.email``
(``services/budget_alerts.py``), all in the caller's transaction. A lock on the firm row (``FOR NO KEY
UPDATE``, held until the caller commits) makes concurrent requests add up the spend one after the other, so
the last of them sees the others' costs. The check runs in a savepoint: if it fails, it is logged and rolled
back, and the usage row and the caller's work stay as they are. A budget changed later in the month does not
create a second alert for a threshold already recorded.
"""

from __future__ import annotations

import logging
import uuid
from datetime import UTC, date, datetime
from decimal import Decimal

from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.orm import Session

from verdictum import jobs, timeutils
from verdictum.ai.pricing import COST_QUANTUM, cost
from verdictum.ai.provider import AIError, AIRefusalError, AITruncatedError, LLMUsage
from verdictum.errors import AppError
from verdictum.models import AI_USAGE_STATUSES, BUDGET_ALERT_THRESHOLDS, AIUsage, Firm, FirmBudgetAlert
from verdictum.services import audit

AI_PURPOSES = (
    "analysis.facts",
    "analysis.issues",
    "analysis.evidence",
    "qa",
    "draft.generate",
    "draft.revise",
    "ocr.vision",
)
# The AI feature (verdictum.ai.model_choice.AI_FEATURES) whose model, effort and output cap a purpose uses.
PURPOSE_FEATURES: dict[str, str] = {
    "analysis.facts": "analysis",
    "analysis.issues": "analysis",
    "analysis.evidence": "analysis",
    "qa": "qa",
    "draft.generate": "draft",
    "draft.revise": "revise",
    "ocr.vision": "ocr",
}
_MAX_ERROR_CODE = 64
_MAX_REQUEST_ID = 200
_MAX_NAME = 100
BUDGET_ALERT_ACTION = "firm.ai_budget_threshold_reached"
BUDGET_ALERT_JOB = "budget_alert.email"
BUDGET_ALERT_JOB_ATTEMPTS = 5

logger = logging.getLogger("verdictum.services.usage")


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


def feature_of_purpose(purpose: str) -> str | None:
    """The AI feature of a usage row's ``purpose`` (``None`` for a purpose this version does not know)."""
    return PURPOSE_FEATURES.get(purpose)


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
    batch: bool = False,
) -> AIUsage:
    """Add an ``AIUsage`` row to ``db`` (flushed, not committed) and return it.

    ``usage`` is ``None`` when the call failed before the provider answered; pass ``provider``/``model`` then
    so the row still says what was attempted. ``batch`` flags a Message Batches call that has no usage (a
    request that errored or expired in its batch); with ``usage`` the row takes ``usage.batch``.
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
        batch=bool(batch or (usage.batch if usage else False)),
        created_at=timeutils.utcnow(),
    )
    db.add(row)
    db.flush()
    _note_budget_thresholds(db, row)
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
    batch: bool = False,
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
        batch=batch,
    )


def month_to_date_spend(db: Session, firm_id: uuid.UUID, *, now: datetime | None = None) -> Decimal:
    """Total ``cost_usd`` of the firm's AI usage in the UTC month of ``now`` (default: the current month)."""
    start, end = month_bounds(now)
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


# --------------------------------------------------------------------------- budget alerts (FU-2)
def thresholds_reached(spent: Decimal, budget: Decimal) -> list[int]:
    """The alert thresholds (percent of a budget above 0) that ``spent`` has reached, lowest first."""
    return [threshold for threshold in BUDGET_ALERT_THRESHOLDS if spent * 100 >= Decimal(budget) * threshold]


def claim_budget_alert(
    db: Session, *, firm_id: uuid.UUID, month: date, threshold: int, budget: Decimal, spent: Decimal
) -> uuid.UUID | None:
    """Insert the alert of ``(firm_id, month, threshold)`` unless it exists; its id if this call created it.

    One ``INSERT … ON CONFLICT DO NOTHING … RETURNING`` statement: of two transactions inserting the same key,
    the second waits for the first and gets ``None`` once the first commits (PostgreSQL), so exactly one
    caller goes on to write the audit entry and queue the e-mail.
    """
    insert = pg_insert if db.get_bind().dialect.name == "postgresql" else sqlite_insert
    statement = (
        insert(FirmBudgetAlert)
        .values(
            id=uuid.uuid4(),
            firm_id=firm_id,
            month=month,
            threshold=threshold,
            budget_usd=budget,
            spent_usd=spent,
            email_status="pending",
            created_at=timeutils.utcnow(),
        )
        .on_conflict_do_nothing(index_elements=["firm_id", "month", "threshold"])
        .returning(FirmBudgetAlert.id)
    )
    alert_id: uuid.UUID | None = db.execute(statement).scalar_one_or_none()
    return alert_id


def _note_budget_thresholds(db: Session, row: AIUsage) -> None:
    """Record the budget thresholds this usage row makes the firm reach (see the module docstring).

    Never raises: a failure is logged (without amounts) and its savepoint rolled back, so the usage row and
    the caller's work are kept and the AI request does not fail because of an alert.
    """
    if row.cost_usd <= 0:
        return  # the month's spend did not grow (demo provider, call failed before the provider answered)
    firm = db.get(Firm, row.firm_id)
    if firm is None or firm.monthly_ai_budget_usd is None or firm.monthly_ai_budget_usd <= 0:
        return  # unlimited, or AI switched off on purpose (budget 0): no alerts
    try:
        with db.begin_nested():
            _record_thresholds(db, row)
    except Exception as exc:
        # The engine hides bound parameters, so the traceback holds no amounts or ids beyond those below.
        logger.error(
            "ai_budget.threshold_check_failed",
            extra={"firm_id": str(row.firm_id), "usage_id": str(row.id), "error_type": type(exc).__name__},
            exc_info=True,
        )


def _record_thresholds(db: Session, row: AIUsage) -> None:
    # Serialise the check per firm until the caller commits: a concurrent request waits here and then adds
    # up a spend that includes this row. NO KEY UPDATE does not block the foreign-key checks of inserts that
    # point at the firm. (SQLite ignores the clause; it allows one writer at a time anyway.)
    locked = db.scalar(
        select(Firm.monthly_ai_budget_usd).where(Firm.id == row.firm_id).with_for_update(key_share=True)
    )
    if locked is None or locked <= 0:
        return
    budget = Decimal(locked)
    spent = month_to_date_spend(db, row.firm_id, now=row.created_at)
    reached = thresholds_reached(spent, budget)
    if not reached:
        return
    start, _ = month_bounds(row.created_at)
    month = date(start.year, start.month, 1)
    for threshold in reached:
        alert_id = claim_budget_alert(
            db, firm_id=row.firm_id, month=month, threshold=threshold, budget=budget, spent=spent
        )
        if alert_id is None:
            continue  # recorded before, by this or another request
        audit.record(
            db,
            action=BUDGET_ALERT_ACTION,
            actor=None,
            firm_id=row.firm_id,
            target_type="firm",
            target_id=row.firm_id,
            details={
                "threshold": threshold,
                "month": month.strftime("%Y-%m"),
                "budget_usd": str(budget.quantize(Decimal("0.01"))),
                "spent_usd": str(spent),
                "alert_id": str(alert_id),
                "usage_id": str(row.id),
            },
        )
        jobs.enqueue(
            db,
            firm_id=row.firm_id,
            kind=BUDGET_ALERT_JOB,
            payload={"alert_id": str(alert_id)},
            max_attempts=BUDGET_ALERT_JOB_ATTEMPTS,
        )
        logger.info(
            "ai_budget.threshold_reached",
            extra={"firm_id": str(row.firm_id), "alert_id": str(alert_id), "threshold": threshold},
        )
