"""Question answering over a case's documents with API-native citations (synchronous).

Flow of :func:`ask_question`:

1. select passages with the question as focus, within the passage budget of the ``qa`` feature's model
   (:func:`verdictum.ai.model_choice.context_token_budget`: ``VERDICTUM_AI_CONTEXT_TOKEN_BUDGET``, at most
   80,000 tokens on Claude Haiku 5.5);
2. group them per document into :class:`~verdictum.ai.provider.CitationDocument` s — passages in order, one
   citable content block each; ``title`` = file name, ``context`` = ``"Dokumentum D2, 7 szakasz"`` (India
   profile: ``"Document D2, 7 passages"``) — and keep the grouping as a
   :class:`~verdictum.ai.context.CitationIndex`;
3. ``provider.answer_with_citations`` (model and effort of the ``qa`` feature from
   :mod:`verdictum.ai.model_choice`; prompt-cache lifetime ``settings.ai_qa_cache_ttl``, 1 hour by default;
   output cap ``model_choice.max_output_tokens(settings, "qa")``, which the provider resolves itself)
   with the rendered ``qa_answer`` prompt (India profile: ``qa_answer_in`` and ``system_legal_analyst_in``;
   the answer is written in the case language, whatever language the question is in — design D3);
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

from verdictum.ai import model_choice
from verdictum.ai.context import (
    CitationIndex,
    PassageSelection,
    RefEntry,
    clean_text,
    demo_context,
    format_case_metadata,
    select_passages,
)
from verdictum.ai.output_text import MetadataLabels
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
from verdictum.models import Case, Firm, QAExchange, User
from verdictum.services.analysis import case_prompt_metadata, language_context
from verdictum.services.usage import record_failure, record_usage
from verdictum.text.scripts import fold_match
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
# India profile (answers in English, Hindi or Marathi): the danda also ends a sentence, and the date and
# amount words are English, Hindi and Marathi month names, rupee words and lakh/crore. ``\b`` does not work
# after a Devanagari vowel sign (it is not a word character), so Devanagari words are matched from a word
# start with any inflection after them; the two short month names मई/मे must stand alone. The text is
# folded with ``fold_match`` first (nukta removed), so spellings with and without nukta both match. The
# English month May is matched apart (``_IN_MAY_RE``): written "May" and not as the sentence's first word,
# because the modal "may" is frequent in legal reasoning ("The defence may fail.").
_IN_SENTENCE_SPLIT_RE = re.compile(r"(?<=[.!?…।॥])\s+|\n+")
_IN_MAY_RE = re.compile(r"(?<=\s)May(?!\w)")
_IN_DATE_OR_AMOUNT_WORD_RE = re.compile(
    r"(?<![\w\u0900-\u0963\u0966-\u097f])(?:"
    r"(?:january|february|march|april|june|july|august|september|october|november|december"
    r"|rupees?|rs|inr|lakhs?|crores?|usd|eur)(?!\w)"
    r"|(?:मई|मे)(?![\w\u0900-\u0963\u0966-\u097f])"
    r"|जनवरी|फरवरी|मार्च|अप्रैल|जून|जुलाई|अगस्त|सितंबर|सितम्बर|अक्टूबर|नवंबर|नवम्बर|दिसंबर|दिसम्बर"
    r"|जानेवारी|फेब्रुवारी|एप्रिल|जुलै|ऑगस्ट|सप्टेंबर|ऑक्टोबर|नोव्हेंबर|डिसेंबर"
    r"|रुपय|रुपए|रुपया|रु\.|लाख|करोड|कोटी"
    r")|[₹€$]",
    re.IGNORECASE,
)


# --------------------------------------------------------------------------- request building
def citation_context(document_ref: str, passage_count: int, *, labels: MetadataLabels = "hu") -> str:
    """The ``context`` of a citation document (``labels="en"`` for the India profile)."""
    if labels == "en":
        unit = "passage" if passage_count == 1 else "passages"
        return f"Document {document_ref}, {passage_count} {unit}"
    return f"Dokumentum {document_ref}, {passage_count} szakasz"


def group_citation_documents(
    selection: PassageSelection, *, labels: MetadataLabels = "hu"
) -> tuple[list[CitationDocument], CitationIndex]:
    """One :class:`CitationDocument` per selected document plus the index that maps citations back.

    Passage order is preserved and nothing is dropped between building the request and resolving its
    citations (``select_passages`` only returns passages with citable text). ``labels`` is the language of
    the context line (:func:`citation_context`).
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
            CitationDocument(
                title=title,
                context=citation_context(current, len(texts), labels=labels),
                passages=list(texts),
            )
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
def looks_factual(text: str, *, legal_profile: str = "hu") -> bool:
    """True if ``text`` contains a sentence with digits, a date/amount word, or longer than 60 characters.

    The sentence split and the date/amount words follow ``legal_profile`` (Hungarian words for ``hu``;
    English, Hindi and Marathi words and the danda for ``in``). Any Unicode digit counts, Devanagari too.
    """
    india = legal_profile == "in"
    splitter = _IN_SENTENCE_SPLIT_RE if india else _SENTENCE_SPLIT_RE
    words = _IN_DATE_OR_AMOUNT_WORD_RE if india else _DATE_OR_AMOUNT_WORD_RE
    for sentence in splitter.split(text):
        stripped = sentence.strip()
        if not stripped:
            continue
        if (
            len(stripped) > FACTUAL_SENTENCE_CHARS
            or _DIGIT_RE.search(stripped)
            or words.search(fold_match(stripped) if india else stripped)
            or (india and _IN_MAY_RE.search(stripped))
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
    legal_profile: str = "hu",
) -> ResolvedAnswer:
    """Resolve raw citations to ``{chunk_id, document_id, filename, page_no, label, cited_text}``.

    ``legal_profile`` selects the words :func:`looks_factual` checks uncited blocks for.
    """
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
        if not citations and block.text.strip() and looks_factual(block.text, legal_profile=legal_profile):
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
    languages = language_context(db, case)
    metadata = case_prompt_metadata(db, case, language=languages.output_language)
    firm = db.get(Firm, case.firm_id)
    choice = model_choice.resolve(settings, firm.ai_model_settings if firm else None, "qa")
    budget = model_choice.context_token_budget(settings, choice.model)
    logger.info(
        "qa.context_budget",
        extra={"case_id": str(case.id), "model": choice.model, "budget_tokens": budget},
    )
    selection = select_passages(
        db,
        case.id,
        budget_tokens=budget,
        focus_terms=[question],
        firm_id=case.firm_id,
    )
    if not selection.passages:
        raise AppError("no_documents_ready", 409, "The case has no processed documents to answer from.")
    labels = languages.metadata_labels
    documents, index = group_citation_documents(selection, labels=labels)
    prompt = load_prompt(languages.prompt_id("qa_answer"))
    values: dict[str, Any] = {
        "case_metadata": format_case_metadata(metadata, labels=labels),
        "question": question,
    }
    if "output_language" in prompt.placeholders:  # qa_answer_in; the Hungarian prompt has none
        values["output_language"] = languages.output_language_name
    rendered = prompt.render(values)
    system = load_prompt(languages.prompt_id("system_legal_analyst")).text
    # Nothing is pending: end the read transaction so no connection idles in a transaction during the call.
    db.commit()

    usage_kwargs: dict[str, Any] = {
        "firm_id": case.firm_id,
        "user_id": actor.id,
        "case_id": case.id,
        "purpose": PURPOSE,
    }
    provider_name: str = settings.llm_provider
    model_name: str = choice.model
    try:
        provider = get_provider(settings, model=choice.model)
        provider_name, model_name = provider.name, provider.model
        answer = provider.answer_with_citations(
            purpose=PURPOSE,
            system=system,
            documents=documents,
            question=rendered,
            effort=choice.effort,
            demo_hint=demo_context(
                selection, case=metadata, extras={"question": question, **languages.demo_extras()}
            ),
        )
    except AIError as exc:
        record_failure(db, error=exc, provider=provider_name, model=model_name, **usage_kwargs)
        db.commit()
        logger.warning("qa.ai_failed", extra={"case_id": str(case.id), "error_code": exc.code})
        raise app_error_for(exc) from exc

    try:
        resolved = resolve_answer(
            answer.blocks, index, documents, case_id=case.id, legal_profile=languages.legal_profile
        )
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


def all_exchanges_for_case(db: Session, *, firm_id: uuid.UUID, case_id: uuid.UUID) -> Sequence[QAExchange]:
    """Every Q&A exchange of a case, oldest first (the Word export)."""
    return db.scalars(
        select(QAExchange)
        .where(QAExchange.firm_id == firm_id, QAExchange.case_id == case_id)
        .order_by(QAExchange.created_at, QAExchange.id)
    ).all()


def citation_count(answer: dict[str, Any]) -> int:
    blocks = answer.get("blocks")
    if not isinstance(blocks, list):
        return 0
    return sum(len(b.get("citations") or []) for b in blocks if isinstance(b, dict))


__all__ = [
    "PURPOSE",
    "ResolvedAnswer",
    "all_exchanges_for_case",
    "app_error_for",
    "ask_question",
    "citation_context",
    "citation_count",
    "exchanges_for_case",
    "group_citation_documents",
    "looks_factual",
    "resolve_answer",
]
