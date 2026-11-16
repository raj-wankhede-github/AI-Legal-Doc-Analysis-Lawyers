"""Cases and case membership API (spec §5 "Cases").

Authorization (spec §4):

* ``GET /cases``: members see their cases; firm admins see every case of the firm (``my_role`` is ``null``
  where they are not members).
* ``GET /cases/{id}``: members, plus firm admins (metadata only; this endpoint exposes no document content).
  In firms with a hearing diary (India) the case carries its court details and ``next_hearing`` (day and time
  only, also in the list); elsewhere they are ``null``.
* ``POST /cases``: firm role ``admin`` or ``lawyer``. The creator becomes the owner. ``content_language``
  defaults to the firm's default language and must be one of the legal profile's output languages.
* ``PATCH`` / ``DELETE /cases/{id}``: case owner (a firm admin who is not the owner gets 403, since the case
  is visible to them).
* Members: the case owner or a firm admin (also without membership; admins may add themselves, and that is
  audited). Any member may remove themselves. Removing or demoting the last owner → 409 ``last_owner``.
* Another firm's case, or a case without membership (non-admin) → 404 ``not_found``. A role that is too low →
  403 ``forbidden``.
"""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, Query, Request, Response
from sqlalchemy.orm import Session

from verdictum.api.deps import (
    AuthContext,
    Pagination,
    get_auth,
    get_case_for_user,
    get_db,
    get_settings,
    pagination,
    require_firm_role,
)
from verdictum.errors import forbidden, validation_failed
from verdictum.models import COURT_FIELDS, Case, CaseMember, Firm, Hearing, User
from verdictum.schemas.cases import (
    NON_NULLABLE_UPDATE_FIELDS,
    TAXONOMY_KEY_PATTERN,
    CaseCounts,
    CaseCreate,
    CaseDetail,
    CaseList,
    CaseMemberOut,
    CaseSort,
    CaseStatus,
    CaseSummary,
    CaseUpdate,
    MemberCreate,
    MemberUpdate,
    NextHearing,
    SortOrder,
)
from verdictum.schemas.common import UserRef
from verdictum.services import cases as case_service
from verdictum.services import hearings as hearing_service
from verdictum.services.storage import get_storage

router = APIRouter(tags=["cases"])


# --------------------------------------------------------------------------- presenters
def user_ref(user: User | None, user_id: uuid.UUID) -> UserRef:
    if user is None:  # users are deactivated, never deleted; keep the response well-formed regardless
        return UserRef(id=user_id, full_name="", email="")
    return UserRef(id=user.id, full_name=user.full_name, email=user.email)


def _next(hearing: Hearing | None) -> NextHearing | None:
    if hearing is None:
        return None
    return NextHearing(id=hearing.id, hearing_date=hearing.hearing_date, hearing_time=hearing.hearing_time)


def _next_hearings(db: Session, firm_id: uuid.UUID, case_ids: list[uuid.UUID]) -> dict[uuid.UUID, Hearing]:
    """The next hearing per case, only in firms with a hearing diary (no query elsewhere)."""
    firm = db.get(Firm, firm_id)
    if firm is None or not hearing_service.has_hearing_diary(firm):
        return {}
    return hearing_service.next_hearings(
        db, firm_id=firm_id, case_ids=case_ids, today=hearing_service.firm_today(firm)
    )


def _summary(
    case: Case, my_role: str | None, document_count: int, next_hearing: Hearing | None = None
) -> CaseSummary:
    return CaseSummary(
        id=case.id,
        title=case.title,
        reference_no=case.reference_no,
        case_type=case.case_type,
        procedural_stage=case.procedural_stage,
        status=case.status,
        client_name=case.client_name,
        content_language=case.content_language,
        my_role=my_role,
        document_count=document_count,
        next_hearing=_next(next_hearing),
        created_at=case.created_at,
        updated_at=case.updated_at,
    )


def build_case_detail(db: Session, case: Case, my_role: str | None) -> CaseDetail:
    counts = case_service.case_counts(db, case)
    members = case_service.case_members(db, case)
    creator = case_service.users_by_id(db, case.firm_id, [case.created_by_id]).get(case.created_by_id)
    upcoming = _next_hearings(db, case.firm_id, [case.id]).get(case.id)
    summary = _summary(case, my_role, counts["documents"], upcoming)
    return CaseDetail(
        **summary.model_dump(),
        opposing_party=case.opposing_party,
        description=case.description,
        **{name: getattr(case, name) for name in COURT_FIELDS},
        created_by=user_ref(creator, case.created_by_id),
        members=[CaseMemberOut(user=user_ref(user, user.id), role=m.role) for m, user in members],
        counts=CaseCounts(**counts),
    )


def _owned_case(db: Session, auth: AuthContext, case_id: uuid.UUID) -> tuple[Case, CaseMember]:
    """Case edit/delete: the case owner only.

    A firm admin can see every case's metadata, so for an admin without ownership this is 403 (an
    accessible case with an insufficient role), not 404.
    """
    case, member = get_case_for_user(db, auth, case_id, "owner", allow_admin_metadata=True)
    if member is None or member.role != "owner":
        raise forbidden()
    return case, member


def _manageable_case(db: Session, auth: AuthContext, case_id: uuid.UUID) -> Case:
    """Member management: the case owner, or a firm admin (with or without membership)."""
    case, _ = get_case_for_user(db, auth, case_id, "owner", allow_admin_metadata=True)
    return case


# --------------------------------------------------------------------------- cases
@router.get("/cases", response_model=CaseList)
def list_cases(
    status: CaseStatus | None = Query(None),
    q: str | None = Query(None, max_length=200),
    mine: bool = Query(False),
    case_type: str | None = Query(None, min_length=1, max_length=64, pattern=TAXONOMY_KEY_PATTERN),
    stage: str | None = Query(None, min_length=1, max_length=64, pattern=TAXONOMY_KEY_PATTERN),
    sort: CaseSort = Query("updated"),
    order: SortOrder | None = Query(None),
    page: Pagination = Depends(pagination),
    auth: AuthContext = Depends(get_auth),
    db: Session = Depends(get_db),
) -> CaseList:
    """``mine``: only the caller's own cases, for a firm admin too (the dashboard counts them); everybody else
    sees only their own cases anyway. ``case_type`` and ``stage`` filter by taxonomy key; ``sort`` (default
    ``updated``) and ``order`` (default: newest first for ``updated``, else ascending) order the list;
    ``sort=next_hearing`` exists only in firms with a hearing diary (else 422 ``not_available``)."""
    if sort == "next_hearing" and not hearing_service.has_hearing_diary(auth.firm):
        raise validation_failed({"sort": ["not_available"]})
    listing = case_service.list_cases(
        db,
        firm_id=auth.firm_id,
        user_id=auth.user_id,
        include_all=auth.is_admin and not mine,
        status=status,
        q=q,
        limit=page.limit,
        offset=page.offset,
        case_type=case_type,
        stage=stage,
        sort=sort,
        order=order,
    )
    upcoming = _next_hearings(db, auth.firm_id, [case.id for case in listing.cases])
    return CaseList(
        items=[
            _summary(
                case,
                listing.my_roles.get(case.id),
                listing.document_counts.get(case.id, 0),
                upcoming.get(case.id),
            )
            for case in listing.cases
        ],
        total=listing.total,
    )


@router.post("/cases", response_model=CaseDetail, status_code=201)
def create_case(
    body: CaseCreate,
    request: Request,
    auth: AuthContext = Depends(require_firm_role("admin", "lawyer")),
    db: Session = Depends(get_db),
) -> CaseDetail:
    case = case_service.create_case(db, actor=auth.user, data=body.model_dump(), request=request)
    db.commit()
    return build_case_detail(db, case, "owner")


@router.get("/cases/{case_id}", response_model=CaseDetail)
def get_case(
    case_id: uuid.UUID, auth: AuthContext = Depends(get_auth), db: Session = Depends(get_db)
) -> CaseDetail:
    case, member = get_case_for_user(db, auth, case_id, "viewer", allow_admin_metadata=True)
    return build_case_detail(db, case, member.role if member else None)


@router.patch("/cases/{case_id}", response_model=CaseDetail)
def update_case(
    case_id: uuid.UUID,
    body: CaseUpdate,
    request: Request,
    auth: AuthContext = Depends(get_auth),
    db: Session = Depends(get_db),
) -> CaseDetail:
    case, member = _owned_case(db, auth, case_id)
    changes = {name: getattr(body, name) for name in body.model_fields_set}
    nulls = sorted(
        name for name, value in changes.items() if value is None and name in NON_NULLABLE_UPDATE_FIELDS
    )
    if nulls:
        raise validation_failed({name: ["must not be null"] for name in nulls})
    case_service.update_case(db, case=case, actor=auth.user, changes=changes, request=request)
    db.commit()
    return build_case_detail(db, case, member.role)


@router.delete("/cases/{case_id}", status_code=204, response_class=Response)
def delete_case(
    case_id: uuid.UUID,
    request: Request,
    auth: AuthContext = Depends(get_auth),
    db: Session = Depends(get_db),
) -> Response:
    case, _ = _owned_case(db, auth, case_id)
    case_service.delete_case(
        db, case=case, actor=auth.user, storage=get_storage(get_settings(request)), request=request
    )
    return Response(status_code=204)


# --------------------------------------------------------------------------- members
@router.post("/cases/{case_id}/members", response_model=CaseMemberOut, status_code=201)
def add_member(
    case_id: uuid.UUID,
    body: MemberCreate,
    request: Request,
    auth: AuthContext = Depends(get_auth),
    db: Session = Depends(get_db),
) -> CaseMemberOut:
    case = _manageable_case(db, auth, case_id)
    member, user = case_service.add_member(
        db, case=case, actor=auth.user, user_id=body.user_id, role=body.role, request=request
    )
    db.commit()
    return CaseMemberOut(user=user_ref(user, user.id), role=member.role)


@router.patch("/cases/{case_id}/members/{user_id}", response_model=CaseMemberOut)
def update_member(
    case_id: uuid.UUID,
    user_id: uuid.UUID,
    body: MemberUpdate,
    request: Request,
    auth: AuthContext = Depends(get_auth),
    db: Session = Depends(get_db),
) -> CaseMemberOut:
    case = _manageable_case(db, auth, case_id)
    member, user = case_service.update_member(
        db, case=case, actor=auth.user, user_id=user_id, role=body.role, request=request
    )
    db.commit()
    return CaseMemberOut(user=user_ref(user, user.id), role=member.role)


@router.delete("/cases/{case_id}/members/{user_id}", status_code=204, response_class=Response)
def remove_member(
    case_id: uuid.UUID,
    user_id: uuid.UUID,
    request: Request,
    auth: AuthContext = Depends(get_auth),
    db: Session = Depends(get_db),
) -> Response:
    case, member = get_case_for_user(db, auth, case_id, "viewer", allow_admin_metadata=True)
    is_owner = member is not None and member.role == "owner"
    if not (auth.is_admin or is_owner or user_id == auth.user_id):
        raise forbidden()
    case_service.remove_member(db, case=case, actor=auth.user, user_id=user_id, request=request)
    db.commit()
    return Response(status_code=204)
