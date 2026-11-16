"""The hearing diary of a case and each user's own calendar (India profile; decided 2026-11-16).

Only firms whose legal profile keeps a hearing diary (``ProfileSpec.hearing_diary``: India) have hearings; for
every other firm the API answers 404 (:func:`require_hearing_diary`), as for a feature that does not exist
there.

Authorization is decided by the API layer (``api/deps.get_case_for_user``): case members read the hearings,
editors and owners add, change and delete them. This module trusts the caller. Every query still filters on
``firm_id`` (defence in depth; on PostgreSQL Row-Level Security filters ``hearings`` as well). Mutating
functions add an audit event (``case.hearing.added``, ``case.hearing.updated``, ``case.hearing.deleted``;
details hold the day and the changed field names, never the purpose or outcome text) and leave committing to
the caller.

Days and times are the court's local ones: ``today`` is the day in the profile's timezone
(:func:`verdictum.services.templates.local_today`, Asia/Kolkata for India). A hearing from ``today`` on is
upcoming, an earlier one is past. Hearings of one day are ordered with the ones without a time first (like the
all-day events of a calendar), then by time.

Moving a hearing to another day or time clears ``reminder_queued_at`` and ``morning_reminder_queued_at``, so
the new day gets its own e-mail reminders (``services/hearing_reminders.py``).

**Each user's own calendar** (FU-50; the owner, 2026-11-16: "individual login should store in its own
calendar. if another lawyer needs same case, he/she has to add it."): a member puts a case into their calendar
(``case_members.in_calendar``, :func:`set_in_calendar`, audited ``hearing.calendar_added`` and
``hearing.calendar_removed`` with ``via``: ``user`` or ``hearing_added``), and adding a hearing puts its case
into the calendar of the member who added it. The personal views (the Calendar page, the ``.ics`` file of
upcoming hearings, the subscription link and the reminder e-mails) hold the hearings of those cases only
(:func:`calendar_hearings`); the case's own views (its Hearings tab, its next hearing in the case list and on
the case page) stay the same for every member.
"""

from __future__ import annotations

import uuid
from collections.abc import Iterable, Mapping
from datetime import date, time
from typing import Any, Literal

from sqlalchemy import Select, func, select
from sqlalchemy.orm import Session
from starlette.requests import Request

from verdictum.errors import not_found
from verdictum.languages import profile_spec
from verdictum.models import Case, CaseMember, Firm, Hearing, User
from verdictum.services import audit
from verdictum.services.templates import local_today
from verdictum.timeutils import utcnow

HEARING_FIELDS = ("hearing_date", "hearing_time", "purpose", "outcome")


# --------------------------------------------------------------------------- profile
def has_hearing_diary(firm: Firm | None) -> bool:
    """Whether the firm's legal profile keeps court details and a hearing diary (India)."""
    return firm is not None and profile_spec(firm.legal_profile).hearing_diary


def require_hearing_diary(db: Session, firm_id: uuid.UUID) -> Firm:
    """The firm, or 404 ``not_found`` when its profile has no hearing diary."""
    firm = db.get(Firm, firm_id)
    if firm is None or not has_hearing_diary(firm):
        raise not_found()
    return firm


def firm_today(firm: Firm) -> date:
    """Today in the timezone of the firm's legal profile."""
    return local_today(firm.legal_profile)


# --------------------------------------------------------------------------- reading
def sort_key(hearing: Hearing) -> tuple[date, int, time, Any]:
    """Day, then the hearings without a time, then by time (then creation, for a stable order)."""
    return (
        hearing.hearing_date,
        0 if hearing.hearing_time is None else 1,
        hearing.hearing_time or time.min,
        hearing.created_at,
    )


def case_hearings(db: Session, case: Case) -> list[Hearing]:
    """The hearings of ``case``, latest first."""
    rows = db.scalars(select(Hearing).where(Hearing.firm_id == case.firm_id, Hearing.case_id == case.id))
    return sorted(rows, key=sort_key, reverse=True)


def next_hearing(hearings: Iterable[Hearing], today: date) -> Hearing | None:
    """The first hearing from ``today`` on, or ``None``."""
    upcoming = [h for h in hearings if h.hearing_date >= today]
    return min(upcoming, key=sort_key) if upcoming else None


def next_hearings(
    db: Session, *, firm_id: uuid.UUID, case_ids: Iterable[uuid.UUID], today: date
) -> dict[uuid.UUID, Hearing]:
    """The next hearing of each case in ``case_ids`` that has one."""
    ids = list(case_ids)
    if not ids:
        return {}
    rows = db.scalars(
        select(Hearing).where(
            Hearing.firm_id == firm_id, Hearing.case_id.in_(ids), Hearing.hearing_date >= today
        )
    )
    result: dict[uuid.UUID, Hearing] = {}
    for hearing in sorted(rows, key=sort_key):
        result.setdefault(hearing.case_id, hearing)
    return result


def get_hearing(db: Session, case: Case, hearing_id: uuid.UUID) -> Hearing:
    """One hearing of ``case``; 404 ``not_found`` when it is missing or belongs to another case or firm."""
    hearing = db.scalar(
        select(Hearing).where(
            Hearing.id == hearing_id, Hearing.case_id == case.id, Hearing.firm_id == case.firm_id
        )
    )
    if hearing is None:
        raise not_found("Hearing not found")
    return hearing


def calendar_case_ids(firm_id: uuid.UUID, user_id: uuid.UUID) -> Select[uuid.UUID]:
    """The ids of the cases in the calendar of ``user_id`` (a subquery): their memberships with
    ``in_calendar``."""
    return select(CaseMember.case_id).where(
        CaseMember.firm_id == firm_id, CaseMember.user_id == user_id, CaseMember.in_calendar.is_(True)
    )


def calendar_hearings(
    db: Session,
    *,
    firm_id: uuid.UUID,
    user_id: uuid.UUID,
    date_from: date,
    date_to: date | None = None,
) -> list[tuple[Hearing, Case]]:
    """The hearings of the cases in the calendar of ``user_id``, from ``date_from`` (to ``date_to``), in
    order.

    Only the cases the user is a member of and put into their calendar count (FU-50): neither the firm role
    nor membership alone, so a firm administrator's calendar, like everyone's, holds the cases they added.
    """
    conditions: list[Any] = [
        Hearing.firm_id == firm_id,
        Case.firm_id == firm_id,
        Hearing.case_id.in_(calendar_case_ids(firm_id, user_id)),
        Hearing.hearing_date >= date_from,
    ]
    if date_to is not None:
        conditions.append(Hearing.hearing_date <= date_to)
    rows = db.execute(select(Hearing, Case).join(Case, Case.id == Hearing.case_id).where(*conditions)).all()
    pairs = [(hearing, case) for hearing, case in rows]
    pairs.sort(key=lambda pair: sort_key(pair[0]))
    return pairs


def calendar_case_count(db: Session, *, firm_id: uuid.UUID, user_id: uuid.UUID) -> int:
    """How many cases (of any status) the user put into their calendar: the Calendar page's empty state."""
    count = db.scalar(
        select(func.count())
        .select_from(CaseMember)
        .where(CaseMember.firm_id == firm_id, CaseMember.user_id == user_id, CaseMember.in_calendar.is_(True))
    )
    return int(count or 0)


def _membership(db: Session, case: Case, user_id: uuid.UUID) -> CaseMember | None:
    return db.scalar(
        select(CaseMember).where(
            CaseMember.firm_id == case.firm_id, CaseMember.case_id == case.id, CaseMember.user_id == user_id
        )
    )


def in_calendar(db: Session, case: Case, user_id: uuid.UUID) -> bool:
    """Whether ``case`` is in the calendar of ``user_id`` (false for a non-member)."""
    member = _membership(db, case, user_id)
    return bool(member is not None and member.in_calendar)


# --------------------------------------------------------------------------- writing
def _audit(
    db: Session,
    action: str,
    *,
    actor: User,
    case: Case,
    hearing: Hearing,
    request: Request | None,
    details: Mapping[str, Any],
) -> None:
    audit.record(
        db,
        action=action,
        actor=actor,
        firm_id=case.firm_id,
        target_type="hearing",
        target_id=hearing.id,
        case_id=case.id,
        request=request,
        details=details,
    )


CalendarVia = Literal["user", "hearing_added"]


def set_in_calendar(
    db: Session,
    *,
    case: Case,
    actor: User,
    value: bool,
    via: CalendarVia = "user",
    request: Request | None = None,
) -> bool:
    """Put ``case`` into the calendar of ``actor`` (``value`` true) or take it out (not committed).

    Returns whether anything changed. Only a change is audited (``hearing.calendar_added`` or
    ``hearing.calendar_removed``, target the case, details ``via``), so repeating a request is a no-op.
    ``actor`` must be a member of ``case`` (the API checks it); without a membership nothing changes.
    """
    member = _membership(db, case, actor.id)
    if member is None or bool(member.in_calendar) == value:
        return False
    member.in_calendar = value
    audit.record(
        db,
        action="hearing.calendar_added" if value else "hearing.calendar_removed",
        actor=actor,
        firm_id=case.firm_id,
        target_type="case",
        target_id=case.id,
        case_id=case.id,
        request=request,
        details={"via": via},
    )
    return True


def create_hearing(
    db: Session, *, case: Case, actor: User, data: Mapping[str, Any], request: Request | None = None
) -> Hearing:
    """Add a hearing to ``case`` and put the case into the calendar of ``actor`` (not committed)."""
    now = utcnow()
    hearing = Hearing(
        id=uuid.uuid4(),
        firm_id=case.firm_id,
        case_id=case.id,
        hearing_date=data["hearing_date"],
        hearing_time=data.get("hearing_time"),
        purpose=data.get("purpose"),
        outcome=data.get("outcome"),
        created_by_id=actor.id,
        created_at=now,
        updated_at=now,
    )
    db.add(hearing)
    case.updated_at = now
    _audit(
        db,
        "case.hearing.added",
        actor=actor,
        case=case,
        hearing=hearing,
        request=request,
        details={"hearing_date": hearing.hearing_date.isoformat()},
    )
    set_in_calendar(db, case=case, actor=actor, value=True, via="hearing_added", request=request)
    return hearing


def update_hearing(
    db: Session,
    *,
    case: Case,
    hearing: Hearing,
    actor: User,
    changes: Mapping[str, Any],
    request: Request | None = None,
) -> list[str]:
    """Apply ``changes`` (validated field values). Returns the names of the fields that changed."""
    changed = [name for name in HEARING_FIELDS if name in changes and getattr(hearing, name) != changes[name]]
    if not changed:
        return []
    old_date = hearing.hearing_date
    for name in changed:
        setattr(hearing, name, changes[name])
    if {"hearing_date", "hearing_time"} & set(changed):
        hearing.reminder_queued_at = None
        hearing.morning_reminder_queued_at = None
    now = utcnow()
    hearing.updated_at = now
    case.updated_at = now
    details: dict[str, Any] = {"fields": sorted(changed), "hearing_date": hearing.hearing_date.isoformat()}
    if "hearing_date" in changed:
        details["old_hearing_date"] = old_date.isoformat()
    _audit(
        db, "case.hearing.updated", actor=actor, case=case, hearing=hearing, request=request, details=details
    )
    return changed


def delete_hearing(
    db: Session, *, case: Case, hearing: Hearing, actor: User, request: Request | None = None
) -> None:
    """Delete one hearing (not committed)."""
    _audit(
        db,
        "case.hearing.deleted",
        actor=actor,
        case=case,
        hearing=hearing,
        request=request,
        details={"hearing_date": hearing.hearing_date.isoformat()},
    )
    db.delete(hearing)
    case.updated_at = utcnow()


__all__ = [
    "HEARING_FIELDS",
    "CalendarVia",
    "calendar_case_count",
    "calendar_case_ids",
    "calendar_hearings",
    "case_hearings",
    "create_hearing",
    "delete_hearing",
    "firm_today",
    "get_hearing",
    "has_hearing_diary",
    "in_calendar",
    "next_hearing",
    "next_hearings",
    "require_hearing_diary",
    "set_in_calendar",
    "sort_key",
    "update_hearing",
]
