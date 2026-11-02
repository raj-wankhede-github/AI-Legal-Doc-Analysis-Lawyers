"""Helpers shared by the administration modules: user lookups, report dates, the ``invalid_period`` error."""

from __future__ import annotations

import re
import uuid
from collections.abc import Iterable
from datetime import UTC, date, datetime, time
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from verdictum.errors import AppError
from verdictum.models import User
from verdictum.schemas.common import UserRef

MIN_REPORT_DATE = date(2000, 1, 1)
MAX_REPORT_DATE = date(2999, 12, 31)
_DATE_RE = re.compile(r"^[0-9]{4}-[0-9]{2}-[0-9]{2}$")  # ASCII digits only


# =========================================================================== helpers
def day_start(day: date) -> datetime:
    return datetime.combine(day, time.min, tzinfo=UTC)


def user_ref(user: User | None) -> UserRef | None:
    return UserRef(id=user.id, full_name=user.full_name, email=user.email) if user is not None else None


def users_by_id(db: Session, firm_id: uuid.UUID, ids: Iterable[uuid.UUID | None]) -> dict[uuid.UUID, User]:
    wanted = {i for i in ids if i is not None}
    if not wanted:
        return {}
    rows = db.scalars(select(User).where(User.firm_id == firm_id, User.id.in_(sorted(wanted))))
    return {u.id: u for u in rows}


def rowcount(result: object) -> int:
    return int(getattr(result, "rowcount", 0) or 0)


# =========================================================================== report dates
def invalid_period(message: str, fields: dict[str, list[str]], **extra: Any) -> AppError:
    return AppError("invalid_period", 422, message, {"fields": fields, **extra})


def parse_date_param(name: str, raw: str | None) -> date | None:
    """Strict ``YYYY-MM-DD`` (UTC calendar day); empty/missing → ``None``; else 422 ``invalid_period``."""
    if raw is None or not raw.strip():
        return None
    value = raw.strip()
    if not _DATE_RE.fullmatch(value):
        raise invalid_period("Dates must use the format YYYY-MM-DD", {name: ["invalid_date"]})
    try:
        parsed = date.fromisoformat(value)
    except ValueError as exc:
        raise invalid_period("Invalid calendar date", {name: ["invalid_date"]}) from exc
    if not MIN_REPORT_DATE <= parsed <= MAX_REPORT_DATE:
        raise invalid_period("Date out of range", {name: ["out_of_range"]})
    return parsed
