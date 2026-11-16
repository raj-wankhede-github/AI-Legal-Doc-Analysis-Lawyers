"""Hearing diary and calendar API schemas (India profile; the owner's decision of 2026-11-16).

A hearing has a day (``hearing_date``, 1950 to 2999), an optional start time (``hearing_time``, ``HH:MM``;
seconds are dropped), an optional purpose (one line, at most 300 characters) and an optional outcome (at most
5,000 characters, newlines kept). Day and time are the court's local ones (the timezone of the firm's legal
profile). ``today`` in the list responses is the profile's local day, so that the interface splits upcoming
and past hearings as the server does.
"""

from __future__ import annotations

import re
import uuid
from datetime import date, datetime, time
from typing import Annotated

from pydantic import AfterValidator, BaseModel, StringConstraints

from verdictum.schemas.cases import CaseStatus, ClockTime, Day, OptionalLine
from verdictum.schemas.common import StrictRequest, UserRef

_MULTILINE_CONTROL_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")
MAX_OUTCOME_LENGTH = 5_000
# The longest range of days one calendar request may ask for (a year and a day).
MAX_CALENDAR_DAYS = 366


def _empty_to_none(value: str | None) -> str | None:
    return value or None


def _clean_multiline(value: str) -> str:
    return _MULTILINE_CONTROL_RE.sub("", value.replace("\r\n", "\n").replace("\r", "\n")).strip()


def _whole_minutes(value: time) -> time:
    """A clock time without seconds and without a timezone (the court's local time)."""
    if value.tzinfo is not None:
        raise ValueError("timezone_not_allowed")
    return value.replace(second=0, microsecond=0)


Outcome = Annotated[str, StringConstraints(max_length=MAX_OUTCOME_LENGTH), AfterValidator(_clean_multiline)]
HearingTime = Annotated[time, AfterValidator(_whole_minutes)]


# --------------------------------------------------------------------------- requests
class HearingCreate(StrictRequest):
    hearing_date: Day
    hearing_time: HearingTime | None = None
    purpose: Annotated[OptionalLine | None, AfterValidator(_empty_to_none)] = None
    outcome: Annotated[Outcome | None, AfterValidator(_empty_to_none)] = None


class HearingUpdate(StrictRequest):
    """Partial update: only fields present in the body change; ``null`` clears time, purpose or outcome."""

    hearing_date: Day | None = None
    hearing_time: HearingTime | None = None
    purpose: Annotated[OptionalLine | None, AfterValidator(_empty_to_none)] = None
    outcome: Annotated[Outcome | None, AfterValidator(_empty_to_none)] = None


# --------------------------------------------------------------------------- responses
class HearingOut(BaseModel):
    id: uuid.UUID
    case_id: uuid.UUID
    hearing_date: date
    hearing_time: ClockTime | None
    purpose: str | None
    outcome: str | None
    created_by: UserRef
    created_at: datetime
    updated_at: datetime


class HearingList(BaseModel):
    """The hearings of one case, latest day first. ``next_hearing_id``: the first one from ``today`` on.
    ``in_my_calendar``: whether the caller put the case into their own calendar (FU-50)."""

    items: list[HearingOut]
    today: date
    next_hearing_id: uuid.UUID | None
    in_my_calendar: bool


class CalendarCase(BaseModel):
    """What the calendar shows of a hearing's case."""

    id: uuid.UUID
    title: str
    reference_no: str | None
    status: CaseStatus
    court_name: str | None
    court_case_number: str | None
    court_hall: str | None


class CalendarHearing(BaseModel):
    id: uuid.UUID
    hearing_date: date
    hearing_time: ClockTime | None
    purpose: str | None
    outcome: str | None
    case: CalendarCase


class CalendarResponse(BaseModel):
    """The hearings of the cases in the caller's own calendar from ``date_from`` to ``date_to`` (both
    included), by day and time. ``calendar_cases``: how many cases the caller put into their calendar (FU-50),
    so that an empty month and an empty calendar read differently."""

    items: list[CalendarHearing]
    today: date
    date_from: date
    date_to: date
    calendar_cases: int


class HearingFeedStatus(BaseModel):
    """``GET /api/hearings/feed``: whether the caller has a calendar subscription link (never the link)."""

    active: bool
    created_at: datetime | None
    last_used_at: datetime | None


class HearingFeedCreated(BaseModel):
    """``POST /api/hearings/feed``: the new subscription link, shown this once."""

    url: str
    created_at: datetime


# ``PATCH`` fields that may not be set to ``null`` (the column is NOT NULL).
NON_NULLABLE_HEARING_FIELDS = frozenset({"hearing_date"})

__all__ = [
    "MAX_CALENDAR_DAYS",
    "MAX_OUTCOME_LENGTH",
    "NON_NULLABLE_HEARING_FIELDS",
    "CalendarCase",
    "CalendarHearing",
    "CalendarResponse",
    "HearingCreate",
    "HearingFeedCreated",
    "HearingFeedStatus",
    "HearingList",
    "HearingOut",
    "HearingUpdate",
]
