"""The hearing diary of a case and the calendar of a user's cases (India profile; decided 2026-11-16).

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

Moving a hearing to another day or time clears ``reminder_queued_at``, so the new day gets its own e-mail
reminder (``services/hearing_reminders.py``).
"""

from __future__ import annotations

import uuid
from collections.abc import Iterable, Mapping
from datetime import date, time
from typing import Any

from sqlalchemy import select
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


def member_hearings(
    db: Session,
    *,
    firm_id: uuid.UUID,
    user_id: uuid.UUID,
    date_from: date,
    date_to: date | None = None,
) -> list[tuple[Hearing, Case]]:
    """The hearings of the cases ``user_id`` is a member of, from ``date_from`` (to ``date_to``), in order.

    Membership, not the firm role, decides: a firm administrator's calendar shows the cases they are a member
    of, as their dashboard does.
    """
    member_cases = select(CaseMember.case_id).where(
        CaseMember.firm_id == firm_id, CaseMember.user_id == user_id
    )
    conditions: list[Any] = [
        Hearing.firm_id == firm_id,
        Case.firm_id == firm_id,
        Hearing.case_id.in_(member_cases),
        Hearing.hearing_date >= date_from,
    ]
    if date_to is not None:
        conditions.append(Hearing.hearing_date <= date_to)
    rows = db.execute(select(Hearing, Case).join(Case, Case.id == Hearing.case_id).where(*conditions)).all()
    pairs = [(hearing, case) for hearing, case in rows]
    pairs.sort(key=lambda pair: sort_key(pair[0]))
    return pairs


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


def create_hearing(
    db: Session, *, case: Case, actor: User, data: Mapping[str, Any], request: Request | None = None
) -> Hearing:
    """Add a hearing to ``case`` (not committed)."""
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
    "case_hearings",
    "create_hearing",
    "delete_hearing",
    "firm_today",
    "get_hearing",
    "has_hearing_diary",
    "member_hearings",
    "next_hearing",
    "next_hearings",
    "require_hearing_diary",
    "sort_key",
    "update_hearing",
]
