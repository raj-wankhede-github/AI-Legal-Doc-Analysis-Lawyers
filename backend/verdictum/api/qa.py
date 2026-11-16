"""Question answering with citations API (spec §5 "Q&A with citations").

* ``POST /api/cases/{case_id}/qa`` — editor+; synchronous (the answer is returned in the response); rate
  limited (shared ``ai`` bucket, 30/h per user); 402 ``ai_budget_exceeded``; 409 ``no_documents_ready``; AI
  failures map to ``ai_unavailable`` (503), ``ai_refused`` (422), ``ai_output_truncated`` (502),
  ``ai_misconfigured`` (503) or ``ai_request_failed`` (502). Audited as ``qa.asked`` with the question
  *length* only.
* ``GET /api/cases/{case_id}/qa`` — viewer+; exchanges, newest first.
* ``GET /api/cases/{case_id}/qa/export.docx`` — viewer+; an editable Word document of every exchange of the
  case, oldest first, in the language of the answers; audited ``qa.exported``.
"""

from __future__ import annotations

import logging
import uuid
from collections.abc import Mapping

from fastapi import APIRouter, Depends, Query, Request, Response
from pydantic import ValidationError
from sqlalchemy.orm import Session

from verdictum.api.analysis import AI_RATE_LIMIT, user_ref
from verdictum.api.deps import AuthContext, get_auth, get_case_for_user, get_db, get_settings
from verdictum.errors import conflict
from verdictum.models import QAExchange, User
from verdictum.schemas.qa import QAAnswer, QAExchangeOut, QARequest
from verdictum.services import analysis as analysis_service
from verdictum.services import audit, docx_export, docx_export_results
from verdictum.services import qa as qa_service
from verdictum.services.usage import check_budget
from verdictum.timeutils import utcnow

logger = logging.getLogger("verdictum.api.qa")

router = APIRouter(tags=["qa"])


def _answer(exchange: QAExchange) -> QAAnswer:
    try:
        return QAAnswer.model_validate(exchange.answer)
    except ValidationError:
        logger.error("qa.stored_answer_invalid", extra={"qa_id": str(exchange.id)})
        return QAAnswer(blocks=[])


def _out(exchange: QAExchange, users: Mapping[uuid.UUID, User]) -> QAExchangeOut:
    return QAExchangeOut(
        id=exchange.id,
        question=exchange.question,
        answer=_answer(exchange),
        has_uncited_content=exchange.has_uncited_content,
        created_at=exchange.created_at,
        created_by=user_ref(users, exchange.created_by_id),
        model=exchange.model,
    )


@router.post("/cases/{case_id}/qa", response_model=QAExchangeOut, dependencies=[Depends(AI_RATE_LIMIT)])
def ask(
    case_id: uuid.UUID,
    body: QARequest,
    request: Request,
    auth: AuthContext = Depends(get_auth),
    db: Session = Depends(get_db),
) -> QAExchangeOut:
    """Answer a question from the case documents, with citations."""
    case, _ = get_case_for_user(db, auth, case_id, min_role="editor")
    check_budget(db, auth.firm)
    if not analysis_service.case_has_ready_content(db, firm_id=auth.firm_id, case_id=case.id):
        raise conflict("no_documents_ready", "The case has no processed documents to answer from.")
    exchange = qa_service.ask_question(
        db, case=case, actor=auth.user, question=body.question, settings=get_settings(request)
    )
    audit.record(
        db,
        action="qa.asked",
        actor=auth.user,
        firm_id=auth.firm_id,
        target_type="qa_exchange",
        target_id=exchange.id,
        case_id=case.id,
        request=request,
        details={
            "question_length": len(body.question),
            "citations": qa_service.citation_count(exchange.answer),
            "has_uncited_content": exchange.has_uncited_content,
        },
    )
    db.commit()
    return _out(exchange, {auth.user.id: auth.user})


@router.get("/cases/{case_id}/qa", response_model=list[QAExchangeOut])
def list_questions(
    case_id: uuid.UUID,
    limit: int = Query(default=100, ge=1, le=200),
    auth: AuthContext = Depends(get_auth),
    db: Session = Depends(get_db),
) -> list[QAExchangeOut]:
    """Questions asked in the case, newest first."""
    case, _ = get_case_for_user(db, auth, case_id, min_role="viewer")
    exchanges = qa_service.exchanges_for_case(db, firm_id=auth.firm_id, case_id=case.id, limit=limit)
    users = analysis_service.users_by_id(
        db, firm_id=auth.firm_id, user_ids={exchange.created_by_id for exchange in exchanges}
    )
    return [_out(exchange, users) for exchange in exchanges]


@router.get("/cases/{case_id}/qa/export.docx")
def export_questions_docx(
    case_id: uuid.UUID,
    request: Request,
    auth: AuthContext = Depends(get_auth),
    db: Session = Depends(get_db),
) -> Response:
    """Editable Word document of the case's questions and answers, oldest first (audited ``qa.exported``)."""
    case, _ = get_case_for_user(db, auth, case_id, min_role="viewer")
    exchanges = qa_service.all_exchanges_for_case(db, firm_id=auth.firm_id, case_id=case.id)
    users = analysis_service.users_by_id(
        db, firm_id=auth.firm_id, user_ids={exchange.created_by_id for exchange in exchanges}
    )
    language = analysis_service.language_context(db, case).output_language
    data = docx_export_results.build_qa_docx(
        exchanges=exchanges,
        case=case,
        firm=auth.firm,
        askers={user_id: user.full_name for user_id, user in users.items()},
        language=language,
        document_ids=docx_export_results.case_document_ids(db, firm_id=auth.firm_id, case_id=case.id),
        exported_at=utcnow(),
    )
    audit.record(
        db,
        action="qa.exported",
        actor=auth.user,
        firm_id=auth.firm_id,
        target_type="case",
        target_id=case.id,
        case_id=case.id,
        request=request,
        details={"exchanges": len(exchanges), "format": "docx", "bytes": len(data)},
    )
    db.commit()
    return Response(
        content=data,
        media_type=docx_export.DOCX_MEDIA_TYPE,
        headers={
            "Content-Disposition": docx_export_results.qa_disposition(case.title, language),
            "X-Content-Type-Options": "nosniff",
        },
    )
