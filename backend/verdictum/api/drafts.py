"""Drafts and draft versions API (spec §5 "Drafts").

Authorization (spec §4): drafts are case content — every endpoint requires case membership (404 ``not_found``
for other firms, missing drafts and non-members; 403 ``forbidden`` for an insufficient case role).

* viewer: list, detail, versions;
* editor: create (AI), revise (AI), manual edit, rename / status ``draft`` ↔ ``in_review``, Word and PDF
  export (``mode=review``: the review copy with notice, comments and sources; ``mode=filing``: the clean court
  copy of :mod:`verdictum.services.docx_filing`);
* owner: everything above, plus finalising (or reopening a final draft) and deleting.

AI endpoints are rate limited (``ai``: 30/hour/user) and check the firm's monthly AI budget before any job is
enqueued; PDF exports are rate limited too (``pdf-export``: 60/hour/user; LibreOffice converts each one).
Mounted by ``verdictum.main`` with prefix ``/api``.
"""

from __future__ import annotations

import uuid
from collections.abc import Iterable

from fastapi import APIRouter, Depends, Path, Query, Request, Response
from sqlalchemy import select
from sqlalchemy.orm import Session

from verdictum.ai.batch import drafting_in_batch
from verdictum.api.deps import (
    AuthContext,
    CaseRole,
    get_auth,
    get_case_for_user,
    get_db,
    get_settings,
    rate_limit,
)
from verdictum.errors import conflict, not_found, validation_failed
from verdictum.models import Case, CaseMember, Draft, DraftVersion, Template, User
from verdictum.schemas.common import UserRef
from verdictum.schemas.drafts import (
    DraftCreate,
    DraftDetail,
    DraftRevise,
    DraftSummary,
    DraftUpdate,
    DraftVersionCreate,
    DraftVersionOut,
    GenerationProgress,
    TemplateRef,
    VersionInfo,
)
from verdictum.services import audit, docx_export, docx_filing, drafting, pdf_export
from verdictum.services.docx_filing import ExportMode
from verdictum.services.templates import template_sections, unknown_template
from verdictum.services.usage import check_budget
from verdictum.timeutils import utcnow

router = APIRouter(tags=["drafts"])

AI_RATE_LIMIT = Depends(rate_limit("ai", 30, 3600))
PDF_RATE_LIMIT = Depends(rate_limit("pdf-export", 60, 3600))
VersionNo = Path(ge=1, le=1_000_000)
ExportModeQuery = Query(
    "review", description="review: the review copy (notice, comments, sources); filing: the clean court copy"
)


# --------------------------------------------------------------------------- helpers
def _load_draft(
    db: Session, auth: AuthContext, draft_id: uuid.UUID, min_role: CaseRole
) -> tuple[Draft, Case, CaseMember]:
    draft = db.scalar(select(Draft).where(Draft.id == draft_id, Draft.firm_id == auth.firm_id))
    if draft is None:
        raise not_found()
    case, member = get_case_for_user(db, auth, draft.case_id, min_role=min_role)
    if member is None:  # pragma: no cover - get_case_for_user never returns None without admin metadata mode
        raise not_found()
    return draft, case, member


def _template_names(db: Session, firm_id: uuid.UUID, ids: Iterable[uuid.UUID]) -> dict[uuid.UUID, str]:
    wanted = set(ids)
    if not wanted:
        return {}
    rows = db.execute(
        select(Template.id, Template.name).where(Template.firm_id == firm_id, Template.id.in_(wanted))
    )
    return {row.id: row.name for row in rows}


def _user_refs(db: Session, firm_id: uuid.UUID, ids: Iterable[uuid.UUID]) -> dict[uuid.UUID, UserRef]:
    wanted = set(ids)
    if not wanted:
        return {}
    users = db.scalars(select(User).where(User.firm_id == firm_id, User.id.in_(wanted)))
    return {u.id: UserRef.model_validate(u) for u in users}


def _missing_user(user_id: uuid.UUID) -> UserRef:
    return UserRef(id=user_id, full_name="—", email="")


def _summary(draft: Draft, template_name: str | None) -> DraftSummary:
    done, total = drafting.progress_counts(draft.generation_progress)
    return DraftSummary(
        id=draft.id,
        case_id=draft.case_id,
        title=draft.title,
        template=TemplateRef(id=draft.template_id, name=template_name or "—"),
        status=draft.status,
        current_version_no=draft.current_version_no,
        generation_state=draft.generation_state,
        generation_progress=GenerationProgress(done=done, total=total),
        generation_error_code=draft.generation_error_code,
        generation_mode=drafting.generation_mode(draft),
        created_at=draft.created_at,
        updated_at=draft.updated_at,
    )


def _summary_for(db: Session, draft: Draft) -> DraftSummary:
    names = _template_names(db, draft.firm_id, [draft.template_id])
    return _summary(draft, names.get(draft.template_id))


def _version_info(version: DraftVersion, users: dict[uuid.UUID, UserRef]) -> VersionInfo:
    return VersionInfo(
        version_no=version.version_no,
        source=version.source,
        feedback=version.feedback,
        created_at=version.created_at,
        created_by=users.get(version.created_by_id) or _missing_user(version.created_by_id),
    )


def _version_out(version: DraftVersion, users: dict[uuid.UUID, UserRef]) -> DraftVersionOut:
    info = _version_info(version, users)
    return DraftVersionOut(**info.model_dump(), content=version.content or {})


def _get_version_or_404(db: Session, draft: Draft, version_no: int) -> DraftVersion:
    version = drafting.get_version(db, draft, version_no)
    if version is None:
        raise not_found()
    return version


# --------------------------------------------------------------------------- endpoints
@router.post(
    "/cases/{case_id}/drafts", response_model=DraftSummary, status_code=202, dependencies=[AI_RATE_LIMIT]
)
def create_draft(
    case_id: uuid.UUID,
    body: DraftCreate,
    request: Request,
    auth: AuthContext = Depends(get_auth),
    db: Session = Depends(get_db),
) -> DraftSummary:
    """Start generating a draft from a template (background job ``draft.generate``). With the firm's batch
    drafting on (and available in the deployment) the draft is generated through the Message Batches API
    (``generation_mode: "batch"``)."""
    case, _ = get_case_for_user(db, auth, case_id, min_role="editor")
    check_budget(db, auth.firm)
    template = db.scalar(
        select(Template).where(Template.id == body.template_id, Template.firm_id == auth.firm_id)
    )
    if template is None or not template_sections(template):
        raise unknown_template()
    if not template.is_active:
        raise conflict("template_inactive", "The template has been deactivated")
    drafting.ensure_documents_ready(db, auth.firm_id, case.id)
    batch = drafting_in_batch(get_settings(request), auth.firm.ai_batch_drafting)
    draft = drafting.create_draft(
        db,
        firm_id=auth.firm_id,
        case=case,
        template=template,
        user_id=auth.user_id,
        title=body.title,
        instructions=body.instructions,
        batch=batch,
    )
    audit.record(
        db,
        action="draft.created",
        actor=auth.user,
        firm_id=auth.firm_id,
        target_type="draft",
        target_id=draft.id,
        case_id=case.id,
        request=request,
        details={
            "template_id": str(template.id),
            "template_version": template.version,
            "has_instructions": bool(body.instructions),
            "batch": batch,
        },
    )
    db.commit()
    return _summary(draft, template.name)


@router.get("/cases/{case_id}/drafts", response_model=list[DraftSummary])
def list_drafts(
    case_id: uuid.UUID, auth: AuthContext = Depends(get_auth), db: Session = Depends(get_db)
) -> list[DraftSummary]:
    case, _ = get_case_for_user(db, auth, case_id, min_role="viewer")
    drafts = list(
        db.scalars(
            select(Draft)
            .where(Draft.firm_id == auth.firm_id, Draft.case_id == case.id)
            .order_by(Draft.created_at.desc(), Draft.id)
        )
    )
    names = _template_names(db, auth.firm_id, (d.template_id for d in drafts))
    return [_summary(d, names.get(d.template_id)) for d in drafts]


@router.get("/drafts/{draft_id}", response_model=DraftDetail)
def get_draft(
    draft_id: uuid.UUID, auth: AuthContext = Depends(get_auth), db: Session = Depends(get_db)
) -> DraftDetail:
    draft, _, _ = _load_draft(db, auth, draft_id, "viewer")
    versions = list(
        db.scalars(
            select(DraftVersion)
            .where(DraftVersion.draft_id == draft.id, DraftVersion.firm_id == auth.firm_id)
            .order_by(DraftVersion.version_no.desc())
        )
    )
    users = _user_refs(db, auth.firm_id, (v.created_by_id for v in versions))
    current = next((v for v in versions if v.version_no == draft.current_version_no), None)
    summary = _summary_for(db, draft)
    return DraftDetail(
        **summary.model_dump(),
        versions=[_version_info(v, users) for v in versions],
        current=_version_out(current, users) if current is not None else None,
    )


@router.get("/drafts/{draft_id}/versions/{version_no}", response_model=DraftVersionOut)
def get_version(
    draft_id: uuid.UUID,
    version_no: int = VersionNo,
    auth: AuthContext = Depends(get_auth),
    db: Session = Depends(get_db),
) -> DraftVersionOut:
    draft, _, _ = _load_draft(db, auth, draft_id, "viewer")
    version = _get_version_or_404(db, draft, version_no)
    return _version_out(version, _user_refs(db, auth.firm_id, [version.created_by_id]))


@router.post(
    "/drafts/{draft_id}/revise", response_model=DraftSummary, status_code=202, dependencies=[AI_RATE_LIMIT]
)
def revise_draft(
    draft_id: uuid.UUID,
    body: DraftRevise,
    request: Request,
    auth: AuthContext = Depends(get_auth),
    db: Session = Depends(get_db),
) -> DraftSummary:
    """Regenerate AI sections of the current version with the lawyer's feedback (job ``draft.revise``)."""
    draft, case, _ = _load_draft(db, auth, draft_id, "editor")
    check_budget(db, auth.firm)
    drafting.ensure_not_running(draft)
    drafting.ensure_documents_ready(db, auth.firm_id, case.id)
    base_version_no = draft.current_version_no
    targets = drafting.request_revision(
        db, draft=draft, user_id=auth.user_id, feedback=body.feedback, section_keys=body.section_keys
    )
    audit.record(
        db,
        action="draft.revised",
        actor=auth.user,
        firm_id=auth.firm_id,
        target_type="draft",
        target_id=draft.id,
        case_id=case.id,
        request=request,
        details={
            "base_version_no": base_version_no,
            "section_keys": targets,
            "feedback_length": len(body.feedback),
        },
    )
    db.commit()
    return _summary_for(db, draft)


@router.post("/drafts/{draft_id}/versions", response_model=DraftVersionOut, status_code=201)
def create_version(
    draft_id: uuid.UUID,
    body: DraftVersionCreate,
    request: Request,
    auth: AuthContext = Depends(get_auth),
    db: Session = Depends(get_db),
) -> DraftVersionOut:
    """Save the lawyer's manual edits as a new version (optimistic concurrency on ``base_version_no``)."""
    draft, case, _ = _load_draft(db, auth, draft_id, "editor")
    result = drafting.apply_manual_edit(db, draft=draft, user_id=auth.user_id, body=body)
    audit.record(
        db,
        action="draft.edited",
        actor=auth.user,
        firm_id=auth.firm_id,
        target_type="draft",
        target_id=draft.id,
        case_id=case.id,
        request=request,
        details={
            "base_version_no": body.base_version_no,
            "version_no": result.version.version_no,
            "paragraphs_changed": result.changed,
            "paragraphs_removed": result.removed,
        },
    )
    db.commit()
    return _version_out(result.version, _user_refs(db, auth.firm_id, [auth.user_id]))


@router.patch("/drafts/{draft_id}", response_model=DraftSummary)
def update_draft(
    draft_id: uuid.UUID,
    body: DraftUpdate,
    request: Request,
    auth: AuthContext = Depends(get_auth),
    db: Session = Depends(get_db),
) -> DraftSummary:
    draft, case, member = _load_draft(db, auth, draft_id, "editor")
    if body.title is None and body.status is None:
        raise validation_failed({"body": ["empty_update"]})
    if body.title is not None and body.title != draft.title:
        draft.title = body.title
        draft.updated_at = utcnow()
        audit.record(
            db,
            action="draft.updated",
            actor=auth.user,
            firm_id=auth.firm_id,
            target_type="draft",
            target_id=draft.id,
            case_id=case.id,
            request=request,
            details={"fields": ["title"]},
        )
    if body.status is not None:
        previous = drafting.change_status(draft, body.status, is_owner=member.role == "owner")
        if previous is not None:
            audit.record(
                db,
                action="draft.status_changed",
                actor=auth.user,
                firm_id=auth.firm_id,
                target_type="draft",
                target_id=draft.id,
                case_id=case.id,
                request=request,
                details={"from": previous, "to": body.status, "version_no": draft.current_version_no},
            )
    db.commit()
    return _summary_for(db, draft)


@router.delete("/drafts/{draft_id}", status_code=204)
def delete_draft(
    draft_id: uuid.UUID,
    request: Request,
    auth: AuthContext = Depends(get_auth),
    db: Session = Depends(get_db),
) -> Response:
    draft, case, _ = _load_draft(db, auth, draft_id, "owner")
    audit.record(
        db,
        action="draft.deleted",
        actor=auth.user,
        firm_id=auth.firm_id,
        target_type="draft",
        target_id=draft.id,
        case_id=case.id,
        request=request,
        details={"versions": draft.current_version_no, "status": draft.status},
    )
    drafting.delete_draft(db, draft)
    db.commit()
    return Response(status_code=204)


def _export_docx(
    draft: Draft, version: DraftVersion, case: Case, auth: AuthContext, mode: ExportMode
) -> bytes:
    build = docx_filing.build_filing_docx if mode == "filing" else docx_export.build_docx
    return build(draft=draft, version=version, case=case, firm=auth.firm, exported_at=utcnow())


def _audit_export(
    db: Session,
    auth: AuthContext,
    request: Request,
    *,
    draft: Draft,
    case: Case,
    version: DraftVersion,
    file_format: str,
    mode: ExportMode,
    size: int,
) -> None:
    audit.record(
        db,
        action="draft.exported",
        actor=auth.user,
        firm_id=auth.firm_id,
        target_type="draft",
        target_id=draft.id,
        case_id=case.id,
        request=request,
        details={"version_no": version.version_no, "format": file_format, "mode": mode, "bytes": size},
    )


@router.get("/drafts/{draft_id}/versions/{version_no}/export.docx")
def export_docx(
    draft_id: uuid.UUID,
    request: Request,
    version_no: int = VersionNo,
    mode: ExportMode = ExportModeQuery,
    auth: AuthContext = Depends(get_auth),
    db: Session = Depends(get_db),
) -> Response:
    """Editable Word document of one version: the review copy (default) or the filing copy (audited
    ``draft.exported``)."""
    draft, case, _ = _load_draft(db, auth, draft_id, "editor")
    version = _get_version_or_404(db, draft, version_no)
    data = _export_docx(draft, version, case, auth, mode)
    _audit_export(
        db,
        auth,
        request,
        draft=draft,
        case=case,
        version=version,
        file_format="docx",
        mode=mode,
        size=len(data),
    )
    db.commit()
    return Response(
        content=data,
        media_type=docx_export.DOCX_MEDIA_TYPE,
        headers={
            "Content-Disposition": docx_filing.export_disposition(
                draft.title,
                version.version_no,
                language=docx_export.export_language(version),
                mode=mode,
                extension="docx",
            ),
            "X-Content-Type-Options": "nosniff",
        },
    )


@router.get("/drafts/{draft_id}/versions/{version_no}/export.pdf", dependencies=[PDF_RATE_LIMIT])
def export_pdf(
    draft_id: uuid.UUID,
    request: Request,
    version_no: int = VersionNo,
    mode: ExportMode = ExportModeQuery,
    auth: AuthContext = Depends(get_auth),
    db: Session = Depends(get_db),
) -> Response:
    """PDF of one version: the Word export of ``mode`` converted by LibreOffice (audited ``draft.exported``).
    503 ``pdf_unavailable`` without LibreOffice, 503 ``pdf_failed`` when the conversion fails or times out."""
    settings = get_settings(request)
    draft, case, _ = _load_draft(db, auth, draft_id, "editor")
    version = _get_version_or_404(db, draft, version_no)
    if not pdf_export.pdf_export_available(settings):
        raise pdf_export.pdf_unavailable()
    docx = _export_docx(draft, version, case, auth, mode)
    db.commit()  # ends the read transaction: no database connection is held while LibreOffice runs
    data = pdf_export.docx_to_pdf(docx, settings)  # sync route: runs in a worker thread, off the event loop
    _audit_export(
        db,
        auth,
        request,
        draft=draft,
        case=case,
        version=version,
        file_format="pdf",
        mode=mode,
        size=len(data),
    )
    db.commit()
    return Response(
        content=data,
        media_type=pdf_export.PDF_MEDIA_TYPE,
        headers={
            "Content-Disposition": docx_filing.export_disposition(
                draft.title,
                version.version_no,
                language=docx_export.export_language(version),
                mode=mode,
                extension="pdf",
            ),
            "X-Content-Type-Options": "nosniff",
        },
    )
