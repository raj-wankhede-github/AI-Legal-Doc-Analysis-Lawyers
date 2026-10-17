"""Question answering over a case's documents with API-native citations (synchronous).

Flow of :func:`ask_question`:

1. select passages with the question as focus (``settings.ai_context_token_budget``);
2. group them per document into :class:`~verdictum.ai.provider.CitationDocument` s — passages in order, one
   citable content block each; ``title`` = file name, ``context`` = ``"Dokumentum D2, 7 szakasz"`` — and keep
   the grouping as a :class:`~verdictum.ai.context.CitationIndex`;
3. ``provider.answer_with_citations`` (effort ``settings.ai_effort_qa``) with the rendered ``qa_answer``
   prompt;
4. map every raw citation (``document_index``, ``start_block_index`` … ``end_block_index - 1``) back to chunk
   ids through that grouping; citations outside the request are dropped and logged (ids/indexes only);
5. ``has_uncited_content``: some non-blank answer block without citations contains a factual-looking sentence
   (digits, dates, amounts, or longer than 60 characters) — the UI flags such answers for review;
6. an ``AIUsage`` row (purpose ``qa``) is recorded for every provider call, also failed ones.

The caller (API) records the audit event and commits. On an AI error the usage row is committed here and an
:class:`~verdictum.errors.AppError` with the error's code is raised.
"""

from __future__ import annotations

import logging
import re
import uuid
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any, Final

from sqlalchemy import select
from sqlalchemy.orm import Session

from verdictum.ai.context import (
    CitationIndex,
    PassageSelection,
    RefEntry,
    clean_text,
    demo_context,
    format_case_metadata,
    select_passages,
)
from verdictum.ai.prompts import load_prompt
from verdictum.ai.provider import (
    AIConfigurationError,
    AIError,
    AIRefusalError,
    AIRetryableError,
    AITruncatedError,
    CitationDocument,
    CitedTextBlock,
    get_provider,
)
from verdictum.config import Settings
from verdictum.errors import AppError
from verdictum.models import Case, QAExchange, User
from verdictum.services.analysis import case_prompt_metadata
from verdictum.services.usage import record_failure, record_usage
from verdictum.timeutils import utcnow

logger = logging.getLogger("verdictum.services.qa")

PURPOSE: Final = "qa"
MAX_TITLE_CHARS: Final = 200
MAX_CITED_TEXT_CHARS: Final = 4000
MAX_CITATIONS_PER_BLOCK: Final = 20
FACTUAL_SENTENCE_CHARS: Final = 60

_SENTENCE_SPLIT_RE = re.compile(r"(?<=[.!?…])\s+|\n+")
_DIGIT_RE = re.compile(r"\d")
_DATE_OR_AMOUNT_WORD_RE = re.compile(
    r"\b(?:január|február|március|április|május|június|július|augusztus|szeptember|október|november|december"
    r"|forint\w*|ft|huf|eur|euró\w*|usd|dollár\w*)\b|[€$]",
    re.IGNORECASE,
)


# --------------------------------------------------------------------------- request building
def citation_context(document_ref: str, passage_count: int) -> str:
    return f"Dokumentum {document_ref}, {passage_count} szakasz"


def group_citation_documents(selection: PassageSelection) -> tuple[list[CitationDocument], CitationIndex]:
    """One :class:`CitationDocument` per selected document plus the index that maps citations back.

    Passage order is preserved and nothing is dropped between building the request and resolving its
    citations (``select_passages`` only returns passages with citable text).
    """
    ref_map = selection.ref_map()
    documents: list[CitationDocument] = []
    index: list[tuple[RefEntry, ...]] = []
    current: str | None = None
    texts: list[str] = []
    entries: list[RefEntry] = []
    title = ""

    def flush() -> None:
        if current is None:
            return
        documents.append(
            CitationDocument(title=title, context=citation_context(current, len(texts)), passages=list(texts))
        )
        index.append(tuple(entries))

    for passage in selection.passages:
        if passage.document_ref != current:
            flush()
            current = passage.document_ref
            title = clean_text(passage.filename).strip()[:MAX_TITLE_CHARS]
            texts, entries = [], []
        texts.append(clean_text(passage.text))
        entries.append(ref_map[passage.ref])
    flush()
    return documents, CitationIndex(documents=tuple(index))


# --------------------------------------------------------------------------- answer resolution
def looks_factual(text: str) -> bool:
    """True if ``text`` contains a sentence with digits, a date/amount word, or longer than 60 characters."""
    for sentence in _SENTENCE_SPLIT_RE.split(text):
        stripped = sentence.strip()
        if not stripped:
            continue
        if (
            len(stripped) > FACTUAL_SENTENCE_CHARS
            or _DIGIT_RE.search(stripped)
            or _DATE_OR_AMOUNT_WORD_RE.search(stripped)
        ):
            return True
    return False


@dataclass(frozen=True)
class ResolvedAnswer:
    blocks: list[dict[str, Any]]
    citation_count: int
    dropped_citations: int
    has_uncited_content: bool


def resolve_answer(
    blocks: Sequence[CitedTextBlock],
    index: CitationIndex,
    documents: Sequence[CitationDocument],
    *,
    case_id: uuid.UUID | None = None,
) -> ResolvedAnswer:
    """Resolve raw citations to ``{chunk_id, document_id, filename, page_no, label, cited_text}``."""
    resolved_blocks: list[dict[str, Any]] = []
    citation_count = 0
    dropped = 0
    uncited_factual = False
    for block in blocks:
        citations: list[dict[str, Any]] = []
        seen: set[uuid.UUID] = set()
        for raw in block.citations:
            entries = index.entries_for(raw)
            if not entries:
                dropped += 1
                logger.warning(
                    "qa.citation_out_of_range",
                    extra={
                        "case_id": str(case_id) if case_id else None,
                        "document_index": raw.document_index,
                        "start_block_index": raw.start_block_index,
                        "end_block_index": raw.end_block_index,
                    },
                )
                continue
            for offset, entry in enumerate(entries):
                if entry.chunk_id in seen or len(citations) >= MAX_CITATIONS_PER_BLOCK:
                    continue
                seen.add(entry.chunk_id)
                if len(entries) == 1:
                    cited = raw.cited_text
                else:
                    # A multi-block citation covers whole passages: attribute each one its own text.
                    cited = documents[raw.document_index].passages[raw.start_block_index + offset]
                citations.append(
                    {
                        "chunk_id": str(entry.chunk_id),
                        "document_id": str(entry.document_id),
                        "filename": entry.filename,
                        "page_no": entry.page_no,
                        "label": entry.label,
                        "cited_text": cited[:MAX_CITED_TEXT_CHARS],
                    }
                )
        citation_count += len(citations)
        if not citations and block.text.strip() and looks_factual(block.text):
            uncited_factual = True
        resolved_blocks.append({"text": block.text, "citations": citations})
    return ResolvedAnswer(
        blocks=resolved_blocks,
        citation_count=citation_count,
        dropped_citations=dropped,
        has_uncited_content=uncited_factual,
    )


# --------------------------------------------------------------------------- errors
def app_error_for(exc: AIError) -> AppError:
    """The API error for a failed provider call (codes are translated by the frontend)."""
    if isinstance(exc, AIRetryableError):
        return AppError("ai_unavailable", 503, "The AI service is temporarily unavailable. Try again later.")
    if isinstance(exc, AIRefusalError):
        return AppError("ai_refused", 422, "The AI model declined to answer this question.")
    if isinstance(exc, AITruncatedError):
        return AppError("ai_output_truncated", 502, "The AI answer exceeded the maximum length.")
    if isinstance(exc, AIConfigurationError):
        return AppError("ai_misconfigured", 503, "The AI provider is not configured correctly.")
    return AppError("ai_request_failed", 502, "The AI request failed.")


# --------------------------------------------------------------------------- main entry point
def ask_question(db: Session, *, case: Case, actor: User, question: str, settings: Settings) -> QAExchange:
    """Answer ``question`` from the case documents; returns the (added, not committed) ``QAExchange``."""
    metadata = case_prompt_metadata(db, case)
    selection = select_passages(
        db,
        case.id,
        budget_tokens=settings.ai_context_token_budget,
        focus_terms=[question],
        firm_id=case.firm_id,
    )
    if not selection.passages:
        raise AppError("no_documents_ready", 409, "The case has no processed documents to answer from.")
    documents, index = group_citation_documents(selection)
    prompt = load_prompt("qa_answer")
    rendered = prompt.render(case_metadata=format_case_metadata(metadata), question=question)
    system = load_prompt("system_legal_analyst").text
    # Nothing is pending: end the read transaction so no connection idles in a transaction during the call.
    db.commit()

    usage_kwargs: dict[str, Any] = {
        "firm_id": case.firm_id,
        "user_id": actor.id,
        "case_id": case.id,
        "purpose": PURPOSE,
    }
    provider_name: str = settings.llm_provider
    model_name: str = settings.anthropic_model
    try:
        provider = get_provider(settings)
        provider_name, model_name = provider.name, provider.model
        answer = provider.answer_with_citations(
            purpose=PURPOSE,
            system=system,
            documents=documents,
            question=rendered,
            effort=settings.ai_effort_qa,
            demo_hint=demo_context(selection, case=metadata, extras={"question": question}),
        )
    except AIError as exc:
        record_failure(db, error=exc, provider=provider_name, model=model_name, **usage_kwargs)
        db.commit()
        logger.warning("qa.ai_failed", extra={"case_id": str(case.id), "error_code": exc.code})
        raise app_error_for(exc) from exc

    try:
        resolved = resolve_answer(answer.blocks, index, documents, case_id=case.id)
    except Exception as exc:
        # The call was answered (and billed): keep its cost on record even though the answer is unusable.
        record_usage(db, usage=answer.usage, status="error", error_code="internal_error", **usage_kwargs)
        db.commit()
        logger.error(
            "qa.resolution_failed", extra={"case_id": str(case.id), "error_type": type(exc).__name__}
        )
        raise AppError("internal_error", 500, "The answer could not be processed.") from None
    usage_row = record_usage(db, usage=answer.usage, status="ok", **usage_kwargs)
    exchange = QAExchange(
        id=uuid.uuid4(),
        firm_id=case.firm_id,
        case_id=case.id,
        question=question,
        answer={"blocks": resolved.blocks, "context_info": selection.context_info()},
        has_uncited_content=resolved.has_uncited_content,
        model=answer.usage.model[:100],
        prompt_version=prompt.ref,
        ai_usage_id=usage_row.id,
        created_by_id=actor.id,
        created_at=utcnow(),
    )
    db.add(exchange)
    db.flush()
    logger.info(
        "qa.answered",
        extra={
            "case_id": str(case.id),
            "qa_id": str(exchange.id),
            "blocks": len(resolved.blocks),
            "citations": resolved.citation_count,
            "dropped_citations": resolved.dropped_citations,
            "has_uncited_content": resolved.has_uncited_content,
            "truncated": selection.truncated,
        },
    )
    return exchange


def exchanges_for_case(
    db: Session, *, firm_id: uuid.UUID, case_id: uuid.UUID, limit: int
) -> Sequence[QAExchange]:
    """Q&A exchanges of a case, newest first."""
    return db.scalars(
        select(QAExchange)
        .where(QAExchange.firm_id == firm_id, QAExchange.case_id == case_id)
        .order_by(QAExchange.created_at.desc(), QAExchange.id)
        .limit(limit)
    ).all()


def citation_count(answer: dict[str, Any]) -> int:
    blocks = answer.get("blocks")
    if not isinstance(blocks, list):
        return 0
    return sum(len(b.get("citations") or []) for b in blocks if isinstance(b, dict))


__all__ = [
    "PURPOSE",
    "ResolvedAnswer",
    "app_error_for",
    "ask_question",
    "citation_context",
    "citation_count",
    "exchanges_for_case",
    "group_citation_documents",
    "looks_factual",
    "resolve_answer",
]
