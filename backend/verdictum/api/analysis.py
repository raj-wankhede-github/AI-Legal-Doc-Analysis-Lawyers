"""Guided analysis runs API (spec §5 "Analysis").

* ``POST /api/cases/{case_id}/analyses`` — editor+; rate limited (shared ``ai`` bucket, 30/h per user);
  402 ``ai_budget_exceeded`` when the firm's monthly budget is used up; 409 ``no_documents_ready`` when the
  case has no processed document text; 409 ``analysis_in_progress`` when the same step is already queued or
  running. Creates the run (``queued``) and its ``analysis.run`` job in one transaction → 202.
* ``GET /api/cases/{case_id}/analyses?step=`` — viewer+; summaries, newest first.
* ``GET /api/analyses/{analysis_id}`` — viewer+; the run with its verified result and usage.
* ``GET /api/analyses/{analysis_id}/export.docx`` — viewer+; an editable Word document of a succeeded run
  (409 ``analysis_not_succeeded`` for a queued, running or failed one); audited ``analysis.exported``.

Other firms' cases and cases without membership answer 404 (no existence oracle).
"""

from __future__ import annotations

import uuid
from collections.abc import Iterable, Mapping

from fastapi import APIRouter, Depends, Query, Request, Response
from sqlalchemy.orm import Session

from verdictum.api.deps import AuthContext, get_auth, get_case_for_user, get_db, load_case_scoped, rate_limit
from verdictum.errors import conflict
from verdictum.models import AnalysisRun, User
from verdictum.schemas.analysis import (
    AnalysisRequest,
    AnalysisRunDetail,
    AnalysisRunSummary,
    AnalysisStep,
    ContextInfo,
    UsageSummary,
)
from verdictum.schemas.common import UserRef
from verdictum.services import analysis as analysis_service
from verdictum.services import audit, docx_export, docx_export_results
from verdictum.services.usage import check_budget
from verdictum.timeutils import utcnow

router = APIRouter(tags=["analysis"])

AI_RATE_LIMIT = rate_limit("ai", 30, 3600)


def user_ref(users: Mapping[uuid.UUID, User], user_id: uuid.UUID) -> UserRef:
    user = users.get(user_id)
    if user is None:  # unreachable while the FK holds; never fail a listing over it
        return UserRef(id=user_id, full_name="", email="")
    return UserRef(id=user.id, full_name=user.full_name, email=user.email)


def _users(db: Session, auth: AuthContext, ids: Iterable[uuid.UUID]) -> dict[uuid.UUID, User]:
    return analysis_service.users_by_id(db, firm_id=auth.firm_id, user_ids=ids)


def _summary(run: AnalysisRun, users: Mapping[uuid.UUID, User]) -> AnalysisRunSummary:
    return AnalysisRunSummary(
        id=run.id,
        step=run.step,
        status=run.status,
        created_at=run.created_at,
        completed_at=run.completed_at,
        created_by=user_ref(users, run.created_by_id),
        error_code=run.error_code,
    )


def _detail(db: Session, auth: AuthContext, run: AnalysisRun) -> AnalysisRunDetail:
    users = _users(db, auth, [run.created_by_id])
    usage_row = analysis_service.usage_for(db, firm_id=auth.firm_id, usage_id=run.ai_usage_id)
    usage = (
        UsageSummary(
            input_tokens=usage_row.input_tokens
            + usage_row.cache_creation_input_tokens
            + usage_row.cache_read_input_tokens,
            output_tokens=usage_row.output_tokens,
            cost_usd=float(usage_row.cost_usd),
        )
        if usage_row is not None
        else None
    )
    context_info = (
        ContextInfo.model_validate(run.context_info) if isinstance(run.context_info, dict) else None
    )
    summary = _summary(run, users)
    return AnalysisRunDetail(
        **summary.model_dump(),
        case_id=run.case_id,
        instructions=run.instructions,
        result=run.result if isinstance(run.result, dict) else None,
        context_info=context_info,
        model=run.model,
        prompt_version=run.prompt_version,
        usage=usage,
        error_message=run.error_message,
        started_at=run.started_at,
    )


@router.post(
    "/cases/{case_id}/analyses",
    status_code=202,
    response_model=AnalysisRunDetail,
    dependencies=[Depends(AI_RATE_LIMIT)],
)
def request_analysis(
    case_id: uuid.UUID,
    body: AnalysisRequest,
    request: Request,
    auth: AuthContext = Depends(get_auth),
    db: Session = Depends(get_db),
) -> AnalysisRunDetail:
    """Queue one analysis step for the case."""
    case, _ = get_case_for_user(db, auth, case_id, min_role="editor")
    check_budget(db, auth.firm)
    if not analysis_service.case_has_ready_content(db, firm_id=auth.firm_id, case_id=case.id):
        raise conflict("no_documents_ready", "The case has no processed documents to analyse.")
    if (
        analysis_service.find_active_run(db, firm_id=auth.firm_id, case_id=case.id, step=body.step)
        is not None
    ):
        raise conflict("analysis_in_progress", "An analysis of this step is already queued or running.")
    run = analysis_service.create_analysis_run(
        db, case=case, actor=auth.user, step=body.step, instructions=body.instructions
    )
    audit.record(
        db,
        action="analysis.requested",
        actor=auth.user,
        firm_id=auth.firm_id,
        target_type="analysis_run",
        target_id=run.id,
        case_id=case.id,
        request=request,
        details={"step": body.step, "instructions_length": len(body.instructions or "")},
    )
    db.commit()
    return _detail(db, auth, run)


@router.get("/cases/{case_id}/analyses", response_model=list[AnalysisRunSummary])
def list_analyses(
    case_id: uuid.UUID,
    step: AnalysisStep | None = Query(default=None),
    limit: int = Query(default=100, ge=1, le=200),
    auth: AuthContext = Depends(get_auth),
    db: Session = Depends(get_db),
) -> list[AnalysisRunSummary]:
    """Analysis runs of the case, newest first."""
    case, _ = get_case_for_user(db, auth, case_id, min_role="viewer")
    runs = analysis_service.runs_for_case(db, firm_id=auth.firm_id, case_id=case.id, step=step, limit=limit)
    users = _users(db, auth, {run.created_by_id for run in runs})
    return [_summary(run, users) for run in runs]


@router.get("/analyses/{analysis_id}", response_model=AnalysisRunDetail)
def get_analysis(
    analysis_id: uuid.UUID,
    auth: AuthContext = Depends(get_auth),
    db: Session = Depends(get_db),
) -> AnalysisRunDetail:
    """One analysis run with its verified result."""
    run = load_case_scoped(db, auth, AnalysisRun, analysis_id, min_role="viewer")
    return _detail(db, auth, run)


@router.get("/analyses/{analysis_id}/export.docx")
def export_analysis_docx(
    analysis_id: uuid.UUID,
    request: Request,
    auth: AuthContext = Depends(get_auth),
    db: Session = Depends(get_db),
) -> Response:
    """Editable Word document of one succeeded run, in the language of its result (audited
    ``analysis.exported``)."""
    run = load_case_scoped(db, auth, AnalysisRun, analysis_id, min_role="viewer")
    case, _ = get_case_for_user(db, auth, run.case_id, min_role="viewer")
    if run.status != "succeeded":
        raise conflict("analysis_not_succeeded", "Only a succeeded analysis run can be exported.")
    language = analysis_service.language_context(db, case).output_language
    creator = _users(db, auth, [run.created_by_id]).get(run.created_by_id)
    data = docx_export_results.build_analysis_docx(
        run=run,
        case=case,
        firm=auth.firm,
        run_by=creator.full_name if creator is not None else None,
        language=language,
        document_ids=docx_export_results.case_document_ids(db, firm_id=auth.firm_id, case_id=case.id),
        exported_at=utcnow(),
    )
    audit.record(
        db,
        action="analysis.exported",
        actor=auth.user,
        firm_id=auth.firm_id,
        target_type="analysis_run",
        target_id=run.id,
        case_id=case.id,
        request=request,
        details={"step": run.step, "format": "docx", "bytes": len(data)},
    )
    db.commit()
    return Response(
        content=data,
        media_type=docx_export.DOCX_MEDIA_TYPE,
        headers={
            "Content-Disposition": docx_export_results.analysis_disposition(case.title, run.step, language),
            "X-Content-Type-Options": "nosniff",
        },
    )
