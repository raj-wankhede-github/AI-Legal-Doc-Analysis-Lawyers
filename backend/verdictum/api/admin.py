"""Firm administration API (``/api/admin/*``): firm role ``admin`` only, scoped to the admin's firm.

Mounted by :mod:`verdictum.main` with prefix ``/api``. Every route requires an authenticated, MFA-complete
admin (router-level dependency, so a new route cannot forget it); other roles get 403 ``forbidden`` and
objects of other firms answer 404 ``not_found``. Business rules live in :mod:`verdictum.services.admin`.
"""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, Query, Request, Response
from fastapi.responses import StreamingResponse
from sqlalchemy.orm import Session

from verdictum.api.deps import (
    AuthContext,
    Pagination,
    enforce_rate_limit,
    get_db,
    get_session_factory,
    get_settings,
    pagination,
    require_firm_role,
)
from verdictum.schemas.admin import (
    AdminInvitation,
    AdminJob,
    AdminTaxonomyItem,
    AdminUser,
    AdminUserUpdate,
    AIModelSettings,
    AIModelSettingsUpdate,
    AuditEntry,
    FirmSettings,
    FirmSettingsUpdate,
    HearingReminderSettings,
    HearingReminderSettingsUpdate,
    InstalledDefaultsOut,
    InvitationCreate,
    InvitationCreated,
    JobStatus,
    TaxonomyCreate,
    TaxonomyKind,
    TaxonomyUpdate,
    UsageReport,
)
from verdictum.schemas.common import Paginated
from verdictum.services import admin as service
from verdictum.timeutils import utcnow

require_admin = require_firm_role("admin")
router = APIRouter(tags=["admin"], dependencies=[Depends(require_admin)])

_DATE_HELP = "UTC calendar day, YYYY-MM-DD (inclusive)"


# =========================================================================== users
@router.get("/admin/users", response_model=list[AdminUser])
def list_users(
    request: Request, auth: AuthContext = Depends(require_admin), db: Session = Depends(get_db)
) -> list[AdminUser]:
    """All users of the firm (active and inactive)."""
    return service.list_users(db, auth.firm_id, get_settings(request))


@router.patch("/admin/users/{user_id}", response_model=AdminUser)
def update_user(
    user_id: uuid.UUID,
    body: AdminUserUpdate,
    request: Request,
    auth: AuthContext = Depends(require_admin),
    db: Session = Depends(get_db),
) -> AdminUser:
    """Change role, active flag and/or sign-in address. 409 ``last_admin``, 409 ``cannot_modify_self``
    (self-deactivation), 409 ``email_in_use`` (the address has an account in any firm)."""
    settings = get_settings(request)
    user = service.update_user(
        db,
        auth,
        user_id,
        role=body.role,
        is_active=body.is_active,
        email=body.email,
        settings=settings,
        request=request,
    )
    return service.user_view(db, user, settings)


@router.post("/admin/users/{user_id}/reset-mfa", response_model=AdminUser)
def reset_mfa(
    user_id: uuid.UUID,
    request: Request,
    auth: AuthContext = Depends(require_admin),
    db: Session = Depends(get_db),
) -> AdminUser:
    """Remove the user's MFA enrolment and sign them out everywhere (not allowed for yourself)."""
    user = service.reset_mfa(db, auth, user_id, request=request)
    return service.user_view(db, user, get_settings(request))


@router.post("/admin/users/{user_id}/revoke-sessions", response_model=AdminUser)
def revoke_sessions(
    user_id: uuid.UUID,
    request: Request,
    auth: AuthContext = Depends(require_admin),
    db: Session = Depends(get_db),
) -> AdminUser:
    """Sign the user out everywhere (for yourself: every session except the current one)."""
    user = service.revoke_sessions(db, auth, user_id, request=request)
    return service.user_view(db, user, get_settings(request))


@router.post("/admin/users/{user_id}/unlock", response_model=AdminUser)
def unlock_user(
    user_id: uuid.UUID,
    request: Request,
    auth: AuthContext = Depends(require_admin),
    db: Session = Depends(get_db),
) -> AdminUser:
    """Lift a login lockout (``locked_until``) and reset the failed-login counter."""
    user = service.unlock_user(db, auth, user_id, request=request)
    return service.user_view(db, user, get_settings(request))


# =========================================================================== invitations
@router.post("/admin/invitations", response_model=InvitationCreated, status_code=201)
def create_invitation(
    body: InvitationCreate,
    request: Request,
    auth: AuthContext = Depends(require_admin),
    db: Session = Depends(get_db),
) -> InvitationCreated:
    """Invite a new user. The ``invite_url`` contains the token and is returned only in this response."""
    # Rate limit before any write in the request session (SQLite single-writer).
    enforce_rate_limit(
        request,
        f"invite-create:user:{auth.user_id}",
        service.INVITE_CREATE_LIMIT,
        service.INVITE_CREATE_WINDOW_S,
    )
    invitation, invite_url = service.create_invitation(
        db,
        auth,
        email=body.email,
        role=body.role,
        public_url=get_settings(request).public_url,
        request=request,
    )
    return InvitationCreated(
        id=invitation.id,
        email=invitation.email,
        role=body.role,
        expires_at=invitation.expires_at,
        invite_url=invite_url,
    )


@router.get("/admin/invitations", response_model=list[AdminInvitation])
def list_invitations(
    auth: AuthContext = Depends(require_admin), db: Session = Depends(get_db)
) -> list[AdminInvitation]:
    """Pending invitations (not accepted, revoked or expired); tokens are never returned."""
    return service.list_pending_invitations(db, auth.firm_id)


@router.delete("/admin/invitations/{invitation_id}", status_code=204, response_class=Response)
def revoke_invitation(
    invitation_id: uuid.UUID,
    request: Request,
    auth: AuthContext = Depends(require_admin),
    db: Session = Depends(get_db),
) -> Response:
    """Revoke an invitation (idempotent; 409 ``invitation_invalid`` once accepted)."""
    service.revoke_invitation(db, auth, invitation_id, request=request)
    return Response(status_code=204)


# =========================================================================== settings
@router.get("/admin/settings", response_model=FirmSettings)
def get_firm_settings(auth: AuthContext = Depends(require_admin)) -> FirmSettings:
    return service.firm_settings(auth.firm)


@router.patch("/admin/settings", response_model=FirmSettings)
def update_firm_settings(
    body: FirmSettingsUpdate,
    request: Request,
    auth: AuthContext = Depends(require_admin),
    db: Session = Depends(get_db),
) -> FirmSettings:
    """Partial update of ``name``, ``mfa_required``, ``monthly_ai_budget_usd`` (null = unlimited),
    ``legal_profile``, ``default_content_language`` and ``ocr_vision_fallback``.

    A profile switch installs the new profile's missing categories and starter templates and may switch the
    firm's vision OCR off (``firm.legal_profile_changed``); nothing existing is changed or deleted.
    """
    firm = service.update_settings(db, auth, body, request=request)
    return service.firm_settings(firm)


@router.post("/admin/settings/install-defaults", response_model=InstalledDefaultsOut)
def install_defaults(
    request: Request, auth: AuthContext = Depends(require_admin), db: Session = Depends(get_db)
) -> InstalledDefaultsOut:
    """Add the current legal profile's missing default categories and starter templates (idempotent)."""
    installed = service.install_defaults(db, auth, request=request)
    return InstalledDefaultsOut(
        taxonomy_keys=installed.taxonomy_keys, template_names=installed.template_names
    )


# =========================================================================== AI model settings
@router.get("/admin/ai-settings", response_model=AIModelSettings)
def get_ai_settings(request: Request, auth: AuthContext = Depends(require_admin)) -> AIModelSettings:
    """Claude model and effort per AI feature: the firm's override, the deployment default and the effective
    value, plus the models (and their effort levels) a firm may choose."""
    return service.ai_model_settings(auth.firm, get_settings(request))


@router.patch("/admin/ai-settings", response_model=AIModelSettings)
def update_ai_settings(
    body: AIModelSettingsUpdate,
    request: Request,
    auth: AuthContext = Depends(require_admin),
    db: Session = Depends(get_db),
) -> AIModelSettings:
    """Set (``{model, effort}``) or clear (``null``) the model and effort of the listed features for every
    user of the firm. 422 ``validation_error`` (``unknown_feature``, ``unknown_model``,
    ``unsupported_effort``); each changed feature is audited as ``firm.ai_model_settings_changed``.
    ``batch_drafting`` switches draft generation through the Message Batches API on or off (409
    ``ai_batch_unavailable`` where the deployment cannot use it; audited as
    ``firm.ai_batch_drafting_changed``)."""
    settings = get_settings(request)
    firm = service.update_ai_settings(db, auth, body, settings, request=request)
    return service.ai_model_settings(firm, settings)


# =========================================================================== hearing reminders
@router.get("/admin/hearing-reminders", response_model=HearingReminderSettings)
def get_hearing_reminder_settings(
    request: Request, auth: AuthContext = Depends(require_admin)
) -> HearingReminderSettings:
    """The firm's hearing reminder times (India profile; 404 elsewhere): the evening-before and the morning
    reminder, each with the firm's own hour, the deployment default and the bounds (FU-51)."""
    return service.hearing_reminder_settings(auth.firm, get_settings(request))


@router.patch("/admin/hearing-reminders", response_model=HearingReminderSettings)
def update_hearing_reminder_settings(
    body: HearingReminderSettingsUpdate,
    request: Request,
    auth: AuthContext = Depends(require_admin),
    db: Session = Depends(get_db),
) -> HearingReminderSettings:
    """Set ``evening_hour`` (14-22) and ``morning_hour`` (5-11), whole local hours, or ``null`` (the
    deployment default), and switch the morning reminder (``morning_enabled``). 422 ``validation_error``
    (``out_of_range``); audited as ``firm.hearing_reminders_changed``."""
    settings = get_settings(request)
    firm = service.update_hearing_reminder_settings(db, auth, body, settings, request=request)
    return service.hearing_reminder_settings(firm, settings)


# =========================================================================== usage
@router.get("/admin/usage", response_model=UsageReport)
def usage_report(
    from_: str | None = Query(None, alias="from", max_length=32, description=_DATE_HELP),
    to: str | None = Query(None, max_length=32, description=_DATE_HELP),
    auth: AuthContext = Depends(require_admin),
    db: Session = Depends(get_db),
) -> UsageReport:
    """AI usage and cost for a period (default: the current UTC month; at most 366 days)."""
    start, end = service.resolve_usage_period(from_, to, today=utcnow().date())
    return service.usage_report(db, auth.firm, start=start, end=end)


@router.get(
    "/admin/usage/export.csv",
    response_class=StreamingResponse,
    responses={200: {"content": {"text/csv": {}}, "description": "UTF-8 (BOM) CSV, oldest call first"}},
)
def export_usage(
    request: Request,
    from_: str | None = Query(None, alias="from", max_length=32, description=_DATE_HELP),
    to: str | None = Query(None, max_length=32, description=_DATE_HELP),
    auth: AuthContext = Depends(require_admin),
    db: Session = Depends(get_db),
) -> StreamingResponse:
    """Stream the period's AI calls as CSV, one row per call with its case, user, tokens and ``cost_usd`` in
    US$ (the period as in ``GET /admin/usage``; max 100 000 rows, ``X-Export-Truncated`` says if capped).

    Cells that a spreadsheet would evaluate as a formula are prefixed with ``'``. Audited as
    ``usage.exported``.
    """
    start, end = service.resolve_usage_period(from_, to, today=utcnow().date())
    enforce_rate_limit(
        request,
        f"usage-export:user:{auth.user_id}",
        service.USAGE_EXPORT_LIMIT,
        service.USAGE_EXPORT_WINDOW_S,
    )
    # Snapshot: the export contains the calls recorded up to this request.
    as_of = utcnow()
    max_rows = service.EXPORT_MAX_ROWS
    total = service.count_usage(db, auth.firm_id, start=start, end=end, until=as_of)
    service.record_usage_export(db, auth, start=start, end=end, rows=min(total, max_rows), request=request)
    filename = f"verdictum-ai-usage-{start.strftime('%Y%m%d')}-{end.strftime('%Y%m%d')}.csv"
    return StreamingResponse(
        service.iter_usage_csv(
            get_session_factory(request),
            auth.firm_id,
            start=start,
            end=end,
            until=as_of,
            max_rows=max_rows,
            batch_size=service.EXPORT_BATCH_SIZE,
        ),
        media_type="text/csv; charset=utf-8",
        headers={
            "Content-Disposition": f'attachment; filename="{filename}"',
            "X-Total-Count": str(total),
            "X-Export-Truncated": "true" if total > max_rows else "false",
        },
    )


# =========================================================================== audit log
def _audit_filters(
    action: str | None = Query(None, max_length=100, description="Action prefix, e.g. 'auth.' or 'user.'"),
    actor_id: uuid.UUID | None = Query(None),
    from_: str | None = Query(None, alias="from", max_length=32, description=_DATE_HELP),
    to: str | None = Query(None, max_length=32, description=_DATE_HELP),
) -> service.AuditFilters:
    return service.parse_audit_filters(action=action, actor_id=actor_id, raw_from=from_, raw_to=to)


@router.get("/admin/audit", response_model=Paginated[AuditEntry])
def list_audit(
    filters: service.AuditFilters = Depends(_audit_filters),
    page: Pagination = Depends(pagination),
    auth: AuthContext = Depends(require_admin),
    db: Session = Depends(get_db),
) -> Paginated[AuditEntry]:
    items, total = service.list_audit(db, auth.firm_id, filters, page)
    return Paginated[AuditEntry](items=items, total=total)


@router.get(
    "/admin/audit/export.csv",
    response_class=StreamingResponse,
    responses={200: {"content": {"text/csv": {}}, "description": "UTF-8 (BOM) CSV, newest first"}},
)
def export_audit(
    request: Request,
    filters: service.AuditFilters = Depends(_audit_filters),
    auth: AuthContext = Depends(require_admin),
    db: Session = Depends(get_db),
) -> StreamingResponse:
    """Stream the (filtered) audit log as CSV (max 100 000 rows; ``X-Export-Truncated`` says if capped).

    Cells that a spreadsheet would evaluate as a formula are prefixed with ``'``.
    """
    enforce_rate_limit(
        request,
        f"audit-export:user:{auth.user_id}",
        service.AUDIT_EXPORT_LIMIT,
        service.AUDIT_EXPORT_WINDOW_S,
    )
    # Snapshot: the export contains the log as of this request, without its own ``audit.exported`` event.
    as_of = utcnow()
    max_rows = service.EXPORT_MAX_ROWS
    total = service.count_audit(db, auth.firm_id, filters, until=as_of)
    export_event_id = service.record_audit_export(
        db, auth, filters, rows=min(total, max_rows), request=request
    )
    filename = f"verdictum-audit-{as_of.strftime('%Y%m%d-%H%M%S')}.csv"
    return StreamingResponse(
        service.iter_audit_csv(
            get_session_factory(request),
            auth.firm_id,
            filters,
            until=as_of,
            exclude_id=export_event_id,
            max_rows=max_rows,
            batch_size=service.EXPORT_BATCH_SIZE,
        ),
        media_type="text/csv; charset=utf-8",
        headers={
            "Content-Disposition": f'attachment; filename="{filename}"',
            "X-Total-Count": str(total),
            "X-Export-Truncated": "true" if total > max_rows else "false",
        },
    )


# =========================================================================== jobs
@router.get("/admin/jobs", response_model=Paginated[AdminJob])
def list_jobs(
    status: JobStatus | None = Query(None),
    kind: str | None = Query(None, max_length=64),
    page: Pagination = Depends(pagination),
    auth: AuthContext = Depends(require_admin),
    db: Session = Depends(get_db),
) -> Paginated[AdminJob]:
    """The firm's jobs, newest first, each with its case title, subject and starting user (firm-scoped)."""
    jobs, total = service.list_jobs(db, auth.firm_id, status=status, kind=kind, page=page)
    return Paginated[AdminJob](items=service.job_views(db, auth.firm_id, jobs), total=total)


@router.post("/admin/jobs/{job_id}/retry", response_model=AdminJob, status_code=202)
def retry_job(
    job_id: uuid.UUID,
    request: Request,
    auth: AuthContext = Depends(require_admin),
    db: Session = Depends(get_db),
) -> AdminJob:
    """Re-queue a failed job (409 ``job_not_retryable`` with ``details.reason`` otherwise)."""
    job = service.retry_job(db, auth, job_id, request=request)
    return service.job_views(db, auth.firm_id, [job])[0]


# =========================================================================== taxonomy
@router.get("/admin/taxonomy", response_model=list[AdminTaxonomyItem])
def list_taxonomy(
    kind: TaxonomyKind | None = Query(None),
    auth: AuthContext = Depends(require_admin),
    db: Session = Depends(get_db),
) -> list[AdminTaxonomyItem]:
    """All taxonomy items of the firm including inactive ones, ordered by kind, sort order and key."""
    return [AdminTaxonomyItem.model_validate(i) for i in service.list_taxonomy(db, auth.firm_id, kind=kind)]


@router.post("/admin/taxonomy", response_model=AdminTaxonomyItem, status_code=201)
def create_taxonomy_item(
    body: TaxonomyCreate,
    request: Request,
    auth: AuthContext = Depends(require_admin),
    db: Session = Depends(get_db),
) -> AdminTaxonomyItem:
    """409 ``taxonomy_key_exists`` for a duplicate (firm, kind, key)."""
    return AdminTaxonomyItem.model_validate(service.create_taxonomy_item(db, auth, body, request=request))


@router.patch("/admin/taxonomy/{item_id}", response_model=AdminTaxonomyItem)
def update_taxonomy_item(
    item_id: uuid.UUID,
    body: TaxonomyUpdate,
    request: Request,
    auth: AuthContext = Depends(require_admin),
    db: Session = Depends(get_db),
) -> AdminTaxonomyItem:
    """Labels, sort order and active flag; kind and key are immutable."""
    item = service.update_taxonomy_item(db, auth, item_id, body, request=request)
    return AdminTaxonomyItem.model_validate(item)
