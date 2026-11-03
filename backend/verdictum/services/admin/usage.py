"""The AI usage report and the budget status.

Usage totals are summed as integer micro-dollars in SQL, so they are exact ``Decimal`` values on
SQLite and PostgreSQL alike.
"""

from __future__ import annotations

import uuid
from collections.abc import Iterable
from datetime import date, datetime, timedelta
from decimal import Decimal
from typing import Any

from sqlalchemy import BigInteger, ColumnElement, Date, case, cast, func, select
from sqlalchemy.orm import InstrumentedAttribute, Session

from verdictum.ai import model_choice
from verdictum.models import AIUsage, Case, Firm
from verdictum.schemas.admin import (
    CaseRef,
    UsageBudget,
    UsageByCase,
    UsageByFeature,
    UsageByPurpose,
    UsageByUser,
    UsageCall,
    UsageDay,
    UsagePeriod,
    UsageReport,
    UsageTotals,
)
from verdictum.services import usage
from verdictum.services.admin.common import day_start, invalid_period, parse_date_param, user_ref, users_by_id

MAX_PERIOD_DAYS = 366
RECENT_CALLS = 50
TOP_CASES = 100
_MICRO = 1_000_000
_MICRO_QUANTUM = Decimal("0.000001")


# =========================================================================== usage
def _cases_by_id(db: Session, firm_id: uuid.UUID, ids: Iterable[uuid.UUID | None]) -> dict[uuid.UUID, Case]:
    wanted = {i for i in ids if i is not None}
    if not wanted:
        return {}
    rows = db.scalars(select(Case).where(Case.firm_id == firm_id, Case.id.in_(sorted(wanted))))
    return {c.id: c for c in rows}


def _month_end(day: date) -> date:
    first_next = date(day.year + 1, 1, 1) if day.month == 12 else date(day.year, day.month + 1, 1)
    return first_next - timedelta(days=1)


def resolve_usage_period(raw_from: str | None, raw_to: str | None, *, today: date) -> tuple[date, date]:
    """Inclusive ``(from, to)``. Default: the current UTC month; a missing bound extends to its month edge.

    Raises 422 ``invalid_period`` for malformed dates, ``from > to`` or more than 366 days.
    """
    start = parse_date_param("from", raw_from)
    end = parse_date_param("to", raw_to)
    if start is None:
        start = end.replace(day=1) if end is not None else today.replace(day=1)
    if end is None:
        end = _month_end(start)
    if start > end:
        raise invalid_period("'from' must not be after 'to'", {"from": ["after_to"]})
    if (end - start).days + 1 > MAX_PERIOD_DAYS:
        raise invalid_period(
            f"The period may span at most {MAX_PERIOD_DAYS} days",
            {"to": ["period_too_long"]},
            max_days=MAX_PERIOD_DAYS,
        )
    return start, end


def _micro_sum() -> ColumnElement[Any]:
    """Exact cost sum in integer micro-dollars (``Numeric(12, 6)`` → integer; no float drift on SQLite)."""
    return func.coalesce(func.sum(cast(func.round(AIUsage.cost_usd * _MICRO), BigInteger)), 0)


def _usd(micro: object) -> Decimal:
    return (Decimal(int(Decimal(str(micro or 0)))) / _MICRO).quantize(_MICRO_QUANTUM)


def _utc_day(dialect: str) -> ColumnElement[Any]:
    """UTC calendar day of ``AIUsage.created_at`` (SQLite stores naive UTC text; PostgreSQL converts).

    On SQLite the day is the ``YYYY-MM-DD`` prefix of the stored text: older SQLite versions (e.g. 3.46)
    round fractional seconds inside ``date()``, so ``23:59:59.999999`` would land on the next day.
    """
    if dialect == "postgresql":
        return cast(func.timezone("UTC", AIUsage.created_at), Date)
    return func.substr(AIUsage.created_at, 1, 10)


def _as_date(value: object) -> date:
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    return date.fromisoformat(str(value)[:10])


def usage_report(db: Session, firm: Firm, *, start: date, end: date) -> UsageReport:
    """Aggregate the firm's AI usage for the inclusive UTC day range ``[start, end]``."""
    lo, hi = day_start(start), day_start(end + timedelta(days=1))
    scope = (AIUsage.firm_id == firm.id, AIUsage.created_at >= lo, AIUsage.created_at < hi)
    runs = func.count(AIUsage.id)

    def tokens(column: InstrumentedAttribute[int]) -> ColumnElement[Any]:
        return func.coalesce(func.sum(column), 0)

    total_row = db.execute(
        select(
            _micro_sum(),
            tokens(AIUsage.input_tokens),
            tokens(AIUsage.output_tokens),
            tokens(AIUsage.cache_read_input_tokens),
            tokens(AIUsage.cache_creation_input_tokens),
            runs,
            func.coalesce(func.sum(case((AIUsage.status != "ok", 1), else_=0)), 0),
        ).where(*scope)
    ).one()
    totals = UsageTotals(
        cost_usd=_usd(total_row[0]),
        input_tokens=int(total_row[1]),
        output_tokens=int(total_row[2]),
        cache_read_input_tokens=int(total_row[3]),
        cache_creation_input_tokens=int(total_row[4]),
        runs=int(total_row[5]),
        errors=int(total_row[6]),
    )

    # by day — the day expression is computed once in a subquery so GROUP BY works on every dialect
    day_sub = (
        select(_utc_day(db.get_bind().dialect.name).label("day"), AIUsage.cost_usd, AIUsage.id)
        .where(*scope)
        .subquery()
    )
    day_rows = db.execute(
        select(
            day_sub.c.day,
            func.coalesce(func.sum(cast(func.round(day_sub.c.cost_usd * _MICRO), BigInteger)), 0),
            func.count(day_sub.c.id),
        ).group_by(day_sub.c.day)
    )
    per_day: dict[date, tuple[Decimal, int]] = {}
    for day_value, micro, count in day_rows:
        per_day[_as_date(day_value)] = (_usd(micro), int(count))
    by_day: list[UsageDay] = []
    day = start
    while day <= end:
        cost_value, count = per_day.get(day, (Decimal(0), 0))
        by_day.append(UsageDay(date=day, cost_usd=cost_value, runs=count))
        day += timedelta(days=1)

    # by user
    user_rows = list(
        db.execute(select(AIUsage.user_id, _micro_sum(), runs).where(*scope).group_by(AIUsage.user_id))
    )
    users = users_by_id(db, firm.id, (r[0] for r in user_rows))
    user_buckets: dict[uuid.UUID | None, list[int]] = {}
    for user_id, micro, count in user_rows:
        key = user_id if user_id in users else None
        bucket = user_buckets.setdefault(key, [0, 0])
        bucket[0] += int(Decimal(str(micro or 0)))
        bucket[1] += int(count)
    by_user = sorted(
        (
            UsageByUser(user=user_ref(users[k]) if k is not None else None, cost_usd=_usd(v[0]), runs=v[1])
            for k, v in user_buckets.items()
        ),
        key=lambda item: (-item.cost_usd, -item.runs, item.user.full_name.casefold() if item.user else "~"),
    )

    # by case (top N by cost)
    case_rows = list(
        db.execute(select(AIUsage.case_id, _micro_sum(), runs).where(*scope).group_by(AIUsage.case_id))
    )
    cases = _cases_by_id(db, firm.id, (r[0] for r in case_rows))
    case_buckets: dict[uuid.UUID | None, list[int]] = {}
    for case_id, micro, count in case_rows:
        key = case_id if case_id in cases else None
        bucket = case_buckets.setdefault(key, [0, 0])
        bucket[0] += int(Decimal(str(micro or 0)))
        bucket[1] += int(count)
    by_case = sorted(
        (
            UsageByCase(
                case=CaseRef(id=cases[k].id, title=cases[k].title) if k is not None else None,
                cost_usd=_usd(v[0]),
                runs=v[1],
            )
            for k, v in case_buckets.items()
        ),
        key=lambda item: (-item.cost_usd, -item.runs, item.case.title.casefold() if item.case else "~"),
    )[:TOP_CASES]

    # by purpose
    by_purpose = sorted(
        (
            UsageByPurpose(purpose=purpose, cost_usd=_usd(micro), runs=int(count))
            for purpose, micro, count in db.execute(
                select(AIUsage.purpose, _micro_sum(), runs).where(*scope).group_by(AIUsage.purpose)
            )
        ),
        key=lambda item: (-item.cost_usd, -item.runs, item.purpose),
    )

    # by AI feature: how many calls were cut off at the output cap (FU-4)
    feature_counts: dict[str, list[int]] = {}
    for purpose, count, truncated in db.execute(
        select(
            AIUsage.purpose,
            runs,
            func.coalesce(func.sum(case((AIUsage.status == "truncated", 1), else_=0)), 0),
        )
        .where(*scope)
        .group_by(AIUsage.purpose)
    ):
        feature = usage.feature_of_purpose(purpose)
        if feature is None:
            continue
        bucket = feature_counts.setdefault(feature, [0, 0])
        bucket[0] += int(count)
        bucket[1] += int(truncated)
    by_feature = [
        UsageByFeature(feature=feature, runs=feature_counts[feature][0], truncated=feature_counts[feature][1])
        for feature in model_choice.AI_FEATURES
        if feature in feature_counts
    ]

    # recent calls
    recent_rows = list(
        db.scalars(
            select(AIUsage)
            .where(*scope)
            .order_by(AIUsage.created_at.desc(), AIUsage.id.desc())
            .limit(RECENT_CALLS)
        )
    )
    recent_users = users_by_id(db, firm.id, (r.user_id for r in recent_rows))
    recent_cases = _cases_by_id(db, firm.id, (r.case_id for r in recent_rows))
    recent: list[UsageCall] = []
    for row in recent_rows:
        case_obj = recent_cases.get(row.case_id) if row.case_id else None
        recent.append(
            UsageCall(
                id=row.id,
                purpose=row.purpose,
                model=row.model,
                status=row.status,
                cost_usd=Decimal(str(row.cost_usd or 0)).quantize(_MICRO_QUANTUM),
                input_tokens=row.input_tokens,
                output_tokens=row.output_tokens,
                cache_read_input_tokens=row.cache_read_input_tokens,
                latency_ms=row.latency_ms,
                created_at=row.created_at,
                user=user_ref(recent_users.get(row.user_id)) if row.user_id else None,
                case=CaseRef(id=case_obj.id, title=case_obj.title) if case_obj else None,
                error_code=row.error_code,
                batch=bool(row.batch),
            )
        )

    return UsageReport(
        period=UsagePeriod(from_=start, to=end, days=(end - start).days + 1),
        totals=totals,
        budget=budget_status(db, firm),
        by_day=by_day,
        by_user=by_user,
        by_case=by_case,
        by_purpose=by_purpose,
        by_feature=by_feature,
        recent=recent,
    )


def budget_status(db: Session, firm: Firm) -> UsageBudget:
    """Month-to-date spend against the monthly budget; ``exceeded`` is the rule of ``usage.check_budget``."""
    spent = usage.month_to_date_spend(db, firm.id)
    raw = firm.monthly_ai_budget_usd
    if raw is None:
        return UsageBudget(monthly_usd=None, spent_this_month_usd=spent, remaining_usd=None, exceeded=False)
    budget = Decimal(raw)
    return UsageBudget(
        monthly_usd=budget,
        spent_this_month_usd=spent,
        remaining_usd=max(budget - spent, Decimal(0)),
        exceeded=usage.over_budget(spent, budget),
    )
