"""Hearing diary and calendar API (India profile; the owner's decision of 2026-11-16).

Every endpoint answers **404 not_found** in a firm whose legal profile keeps no hearing diary (Hungary), as
for a feature that does not exist there.

Authorization (spec §4, as for the other case content):

* ``GET /cases/{id}/hearings`` and the ``.ics`` file of one hearing: case members (viewer and up). The list
  also says whether the case is in the caller's own calendar (``in_my_calendar``).
* ``PUT``, ``DELETE /cases/{id}/calendar``: any member (viewer and up) adds the case to, or removes it from,
  their own calendar (FU-50; 204, idempotent, audited ``hearing.calendar_added`` and
  ``hearing.calendar_removed`` when it changes). Adding a hearing puts its case into the calendar of the
  member who added it.
* ``POST``, ``PATCH``, ``DELETE /cases/{id}/hearings[/{hearing_id}]``: case editors and owners (a viewer gets
  403).
* A firm administrator without membership gets 404, as for documents: purposes and outcomes are case content.
* ``GET /hearings`` (the calendar, ``date_from`` to ``date_to``, at most 366 days) and
  ``GET /hearings/upcoming.ics``: the hearings of the cases in the caller's own calendar
  (:func:`verdictum.services.hearings.calendar_hearings`).
* ``GET``, ``POST``, ``DELETE /hearings/feed``: the caller's own calendar subscription link (FU-48,
  :mod:`verdictum.services.hearing_feed`): whether there is one, a new one (shown once, replacing the old one;
  at most :data:`FEED_CREATE_LIMIT` per user and hour) and revoking it.
* ``GET /calendar/{token}.ics`` (public, no session, no CSRF): the subscription feed, the same events as
  ``upcoming.ics`` (the user's own calendar) for the user whose link carries the token, rate limited per IP
  (:data:`FEED_IP_LIMIT` per 15 minutes). An unknown or revoked token, a deactivated user and a firm without
  a hearing diary all answer 404, alike. The access log redacts the token (``security/middleware.py``).
* Another firm's case or hearing, or a hearing of another case → 404 ``not_found``.

The ``.ics`` downloads are audited (``hearing.calendar_downloaded``, with the number of hearings), and so are
made and revoked links (``hearing.feed_created``, ``hearing.feed_revoked``); the feed's fetches are not (a
calendar fetches every few hours), ``users.calendar_feed_used_at`` keeps the last one.
"""

from __future__ import annotations

import uuid
from datetime import date, timedelta

from fastapi import APIRouter, Depends, Query, Request, Response
from sqlalchemy.orm import Session

from verdictum.api.cases import user_ref
from verdictum.api.deps import (
    AuthContext,
    client_ip,
    enforce_rate_limit,
    get_auth,
    get_case_for_user,
    get_db,
    get_settings,
    rate_limit,
)
from verdictum.db import set_tenant
from verdictum.errors import not_found, validation_failed
from verdictum.models import Case, Firm, Hearing, User
from verdictum.schemas.cases import CaseRole
from verdictum.schemas.common import UserRef
from verdictum.schemas.hearings import (
    MAX_CALENDAR_DAYS,
    NON_NULLABLE_HEARING_FIELDS,
    CalendarCase,
    CalendarHearing,
    CalendarResponse,
    HearingCreate,
    HearingFeedCreated,
    HearingFeedStatus,
    HearingList,
    HearingOut,
    HearingUpdate,
)
from verdictum.services import audit, hearing_feed
from verdictum.services import cases as case_service
from verdictum.services import hearings as hearing_service
from verdictum.services.hearing_calendar import hearings_ics
from verdictum.timeutils import utcnow

router = APIRouter(tags=["hearings"])

ICS_MEDIA_TYPE = "text/calendar; charset=utf-8"
# New subscription links per user and hour (each one is audited and replaces the previous one).
FEED_CREATE_LIMIT = 10
FEED_CREATE_WINDOW_S = 3600
# Fetches of subscription feeds per IP: generous, as the calendar services fetch every subscriber's feed from
# a few addresses (Google Calendar, Outlook), and a fetch costs one small query.
FEED_IP_LIMIT = 120
FEED_IP_WINDOW_S = 15 * 60
# How often a subscribed calendar is asked to fetch the feed again (calendars may keep their own pace).
FEED_REFRESH = timedelta(hours=6)


# --------------------------------------------------------------------------- presenters
def hearing_out(db: Session, hearing: Hearing) -> HearingOut:
    creator = case_service.users_by_id(db, hearing.firm_id, [hearing.created_by_id]).get(
        hearing.created_by_id
    )
    return _hearing_out(hearing, creator_ref=user_ref(creator, hearing.created_by_id))


def _hearing_out(hearing: Hearing, *, creator_ref: UserRef) -> HearingOut:
    return HearingOut(
        id=hearing.id,
        case_id=hearing.case_id,
        hearing_date=hearing.hearing_date,
        hearing_time=hearing.hearing_time,
        purpose=hearing.purpose,
        outcome=hearing.outcome,
        created_by=creator_ref,
        created_at=hearing.created_at,
        updated_at=hearing.updated_at,
    )


def _calendar_item(hearing: Hearing, case: Case) -> CalendarHearing:
    return CalendarHearing(
        id=hearing.id,
        hearing_date=hearing.hearing_date,
        hearing_time=hearing.hearing_time,
        purpose=hearing.purpose,
        outcome=hearing.outcome,
        case=CalendarCase(
            id=case.id,
            title=case.title,
            reference_no=case.reference_no,
            status=case.status,
            court_name=case.court_name,
            court_case_number=case.court_case_number,
            court_hall=case.court_hall,
        ),
    )


def _ics_response(text: str, filename: str) -> Response:
    return Response(
        content=text.encode("utf-8"),
        media_type=ICS_MEDIA_TYPE,
        headers={
            "Content-Disposition": f'attachment; filename="{filename}"',
            "X-Content-Type-Options": "nosniff",
        },
    )


# --------------------------------------------------------------------------- access
def _diary_case(
    db: Session, auth: AuthContext, case_id: uuid.UUID, min_role: CaseRole = "viewer"
) -> tuple[Firm, Case]:
    """The firm (404 without a hearing diary) and the case, for a member with at least ``min_role``."""
    firm = hearing_service.require_hearing_diary(db, auth.firm_id)
    case, _member = get_case_for_user(db, auth, case_id, min_role)
    return firm, case


# --------------------------------------------------------------------------- one case
@router.get("/cases/{case_id}/hearings", response_model=HearingList)
def list_hearings(
    case_id: uuid.UUID, auth: AuthContext = Depends(get_auth), db: Session = Depends(get_db)
) -> HearingList:
    firm, case = _diary_case(db, auth, case_id)
    rows = hearing_service.case_hearings(db, case)
    today = hearing_service.firm_today(firm)
    creators = case_service.users_by_id(db, case.firm_id, [h.created_by_id for h in rows])
    upcoming = hearing_service.next_hearing(rows, today)
    return HearingList(
        items=[
            _hearing_out(h, creator_ref=user_ref(creators.get(h.created_by_id), h.created_by_id))
            for h in rows
        ],
        today=today,
        next_hearing_id=upcoming.id if upcoming else None,
        in_my_calendar=hearing_service.in_calendar(db, case, auth.user_id),
    )


@router.post("/cases/{case_id}/hearings", response_model=HearingOut, status_code=201)
def create_hearing(
    case_id: uuid.UUID,
    body: HearingCreate,
    request: Request,
    auth: AuthContext = Depends(get_auth),
    db: Session = Depends(get_db),
) -> HearingOut:
    _firm, case = _diary_case(db, auth, case_id, "editor")
    hearing = hearing_service.create_hearing(
        db, case=case, actor=auth.user, data=body.model_dump(), request=request
    )
    db.commit()
    return hearing_out(db, hearing)


@router.patch("/cases/{case_id}/hearings/{hearing_id}", response_model=HearingOut)
def update_hearing(
    case_id: uuid.UUID,
    hearing_id: uuid.UUID,
    body: HearingUpdate,
    request: Request,
    auth: AuthContext = Depends(get_auth),
    db: Session = Depends(get_db),
) -> HearingOut:
    _firm, case = _diary_case(db, auth, case_id, "editor")
    hearing = hearing_service.get_hearing(db, case, hearing_id)
    changes = {name: getattr(body, name) for name in body.model_fields_set}
    nulls = sorted(n for n, v in changes.items() if v is None and n in NON_NULLABLE_HEARING_FIELDS)
    if nulls:
        raise validation_failed({name: ["must not be null"] for name in nulls})
    hearing_service.update_hearing(
        db, case=case, hearing=hearing, actor=auth.user, changes=changes, request=request
    )
    db.commit()
    return hearing_out(db, hearing)


@router.delete("/cases/{case_id}/hearings/{hearing_id}", status_code=204, response_class=Response)
def delete_hearing(
    case_id: uuid.UUID,
    hearing_id: uuid.UUID,
    request: Request,
    auth: AuthContext = Depends(get_auth),
    db: Session = Depends(get_db),
) -> Response:
    _firm, case = _diary_case(db, auth, case_id, "editor")
    hearing = hearing_service.get_hearing(db, case, hearing_id)
    hearing_service.delete_hearing(db, case=case, hearing=hearing, actor=auth.user, request=request)
    db.commit()
    return Response(status_code=204)


@router.put("/cases/{case_id}/calendar", status_code=204, response_class=Response)
def add_to_calendar(
    case_id: uuid.UUID,
    request: Request,
    auth: AuthContext = Depends(get_auth),
    db: Session = Depends(get_db),
) -> Response:
    """Put the case into the caller's own calendar (any member; idempotent, audited only when it changes)."""
    _firm, case = _diary_case(db, auth, case_id)
    if hearing_service.set_in_calendar(db, case=case, actor=auth.user, value=True, request=request):
        db.commit()
    return Response(status_code=204)


@router.delete("/cases/{case_id}/calendar", status_code=204, response_class=Response)
def remove_from_calendar(
    case_id: uuid.UUID,
    request: Request,
    auth: AuthContext = Depends(get_auth),
    db: Session = Depends(get_db),
) -> Response:
    """Take the case out of the caller's own calendar (any member; idempotent, audited only when it
    changes)."""
    _firm, case = _diary_case(db, auth, case_id)
    if hearing_service.set_in_calendar(db, case=case, actor=auth.user, value=False, request=request):
        db.commit()
    return Response(status_code=204)


@router.get("/cases/{case_id}/hearings/{hearing_id}/calendar.ics", response_class=Response)
def hearing_ics(
    case_id: uuid.UUID,
    hearing_id: uuid.UUID,
    request: Request,
    auth: AuthContext = Depends(get_auth),
    db: Session = Depends(get_db),
) -> Response:
    firm, case = _diary_case(db, auth, case_id)
    hearing = hearing_service.get_hearing(db, case, hearing_id)
    text = hearings_ics(
        [(hearing, case)], firm=firm, user=auth.user, settings=get_settings(request), stamp=utcnow()
    )
    _audit_download(db, auth, request, count=1, scope="hearing", case_id=case.id, hearing_id=hearing.id)
    return _ics_response(text, f"hearing-{hearing.hearing_date.isoformat()}.ics")


# --------------------------------------------------------------------------- the caller's calendar
@router.get("/hearings", response_model=CalendarResponse)
def calendar(
    date_from: date = Query(...),
    date_to: date = Query(...),
    auth: AuthContext = Depends(get_auth),
    db: Session = Depends(get_db),
) -> CalendarResponse:
    firm = hearing_service.require_hearing_diary(db, auth.firm_id)
    if date_to < date_from:
        raise validation_failed({"date_to": ["before_date_from"]})
    if (date_to - date_from).days >= MAX_CALENDAR_DAYS:
        raise validation_failed({"date_to": ["range_too_long"]})
    pairs = hearing_service.calendar_hearings(
        db, firm_id=auth.firm_id, user_id=auth.user_id, date_from=date_from, date_to=date_to
    )
    return CalendarResponse(
        items=[_calendar_item(h, c) for h, c in pairs],
        today=hearing_service.firm_today(firm),
        date_from=date_from,
        date_to=date_to,
        calendar_cases=hearing_service.calendar_case_count(db, firm_id=auth.firm_id, user_id=auth.user_id),
    )


@router.get("/hearings/upcoming.ics", response_class=Response)
def upcoming_ics(
    request: Request, auth: AuthContext = Depends(get_auth), db: Session = Depends(get_db)
) -> Response:
    firm = hearing_service.require_hearing_diary(db, auth.firm_id)
    pairs = hearing_service.calendar_hearings(
        db, firm_id=auth.firm_id, user_id=auth.user_id, date_from=hearing_service.firm_today(firm)
    )
    text = hearings_ics(pairs, firm=firm, user=auth.user, settings=get_settings(request), stamp=utcnow())
    _audit_download(db, auth, request, count=len(pairs), scope="upcoming", case_id=None, hearing_id=None)
    return _ics_response(text, "verdictum-hearings.ics")


def _audit_download(
    db: Session,
    auth: AuthContext,
    request: Request,
    *,
    count: int,
    scope: str,
    case_id: uuid.UUID | None,
    hearing_id: uuid.UUID | None,
) -> None:
    audit.record(
        db,
        action="hearing.calendar_downloaded",
        actor=auth.user,
        firm_id=auth.firm_id,
        target_type="hearing" if hearing_id is not None else None,
        target_id=hearing_id,
        case_id=case_id,
        request=request,
        details={"scope": scope, "hearings": count},
    )
    db.commit()


# --------------------------------------------------------------------------- the subscription link (FU-48)
def _feed_status(user: User) -> HearingFeedStatus:
    return HearingFeedStatus(
        active=hearing_feed.has_feed(user),
        created_at=user.calendar_feed_created_at,
        last_used_at=user.calendar_feed_used_at,
    )


@router.get("/hearings/feed", response_model=HearingFeedStatus)
def feed_status(auth: AuthContext = Depends(get_auth), db: Session = Depends(get_db)) -> HearingFeedStatus:
    hearing_service.require_hearing_diary(db, auth.firm_id)
    return _feed_status(auth.user)


@router.post(
    "/hearings/feed",
    response_model=HearingFeedCreated,
    status_code=201,
    dependencies=[Depends(rate_limit("hearing-feed", FEED_CREATE_LIMIT, FEED_CREATE_WINDOW_S))],
)
def create_feed(
    request: Request, auth: AuthContext = Depends(get_auth), db: Session = Depends(get_db)
) -> HearingFeedCreated:
    hearing_service.require_hearing_diary(db, auth.firm_id)
    token, created_at = hearing_feed.create_feed(db, user=auth.user, request=request)
    db.commit()
    return HearingFeedCreated(url=hearing_feed.feed_url(get_settings(request), token), created_at=created_at)


@router.delete("/hearings/feed", status_code=204, response_class=Response)
def revoke_feed(
    request: Request, auth: AuthContext = Depends(get_auth), db: Session = Depends(get_db)
) -> Response:
    """Revoke the caller's link (idempotent: without one, nothing happens and nothing is audited)."""
    hearing_service.require_hearing_diary(db, auth.firm_id)
    if hearing_feed.revoke_feed(db, user=auth.user, actor=auth.user, reason="user", request=request):
        db.commit()
    return Response(status_code=204)


@router.get("/calendar/{token}.ics", response_class=Response)
def calendar_feed(token: str, request: Request, db: Session = Depends(get_db)) -> Response:
    """The subscription feed of the user whose link carries ``token`` (module docstring)."""
    enforce_rate_limit(request, f"calendar-feed:ip:{client_ip(request)}", FEED_IP_LIMIT, FEED_IP_WINDOW_S)
    user = hearing_feed.feed_owner(db, token)
    if user is None or not user.is_active:
        raise not_found()
    firm = db.get(Firm, user.firm_id)  # ``firms`` has no RLS either
    if firm is None or not hearing_service.has_hearing_diary(firm):
        raise not_found()
    set_tenant(db, firm.id)  # the hearings and cases below are under RLS
    pairs = hearing_service.calendar_hearings(
        db, firm_id=firm.id, user_id=user.id, date_from=hearing_service.firm_today(firm)
    )
    now = utcnow()
    text = hearings_ics(
        pairs, firm=firm, user=user, settings=get_settings(request), stamp=now, refresh_interval=FEED_REFRESH
    )
    user.calendar_feed_used_at = now
    db.commit()
    return Response(
        content=text.encode("utf-8"),
        media_type=ICS_MEDIA_TYPE,
        headers={
            "Content-Disposition": 'inline; filename="verdictum-hearings.ics"',
            "Cache-Control": "private, no-store",
            "X-Content-Type-Options": "nosniff",
        },
    )
