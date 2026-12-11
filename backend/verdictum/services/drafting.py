"""Template-based drafting: generation and revision jobs, manual edits, versions and the draft lifecycle.

Background jobs (registered on import; :func:`verdictum.jobs.load_handlers` imports this module):

* ``draft.generate {draft_id, request_id}`` — walks the template's sections in order. Fixed sections are
  rendered from the template (allowlisted placeholders only); AI sections are written one call per section
  with ``DraftSectionOutput``, their sources verified server-side. Progress ``{done, total}`` and every
  ``AIUsage`` row are committed after each section, so the UI can poll and no spent tokens go unrecorded. A
  retried job resumes after the last completed section.
* ``draft.revise {draft_id, request_id}`` — regenerates only the targeted AI sections of the current version
  with the lawyer's feedback; every other section is copied verbatim. A stale ``base_version_no`` fails the
  job with ``version_conflict``.

The pending request (kind, user, base version, section keys, feedback, and from the job's first run the model
and effort it runs with, ``"ai_choice"``) lives in ``Draft.generation_progress`` under ``"request"``, next to
``done``/``total`` and the partial results (``"partial"``). The job payload only
carries ids: lawyer feedback (up to 4000 characters) would exceed the 4 KB payload limit and does not belong
in the queue. The API exposes nothing but ``done``/``total`` from that column.

Batch mode (follow-up FU-8; :mod:`verdictum.ai.batch`): when the firm's administrator has switched batch
drafting on, a new draft's request says ``"batch": true`` and every AI section of the generation job goes
through the Message Batches API at half price instead of one direct call: the job submits the section as a
batch of one request, stores the batch (``partial["batch"]``: section key, batch id, ``custom_id``, provider,
model, submission time and the passage selection's chunk ids, so the refs resolve to the same passages later)
and waits with :class:`verdictum.jobs.JobDeferred`, which puts it back to ``queued`` for
``VERDICTUM_AI_BATCH_POLL_SECONDS`` without holding a worker or a lock. Each later run checks the batch; once
it has ended, the result goes through exactly the steps of a direct answer (verification, flags, markers,
usage at half price) and the job goes on with the next section. A re-run never submits a second batch for a
section with a pending one; an expired request (24 hours) or a server error of the request is submitted again
as a retry of the job, within its attempts. A batch has no server-side refusal fallback: a section the model
declines in its batch is written once more by a direct call with the fallback, at the normal price, when the
model has the fallback on this deployment (FU-20; both usage rows are kept and the section's review note says
so); otherwise the refusal is handled like a direct one. Deleting the draft cancels a pending batch at the
job's next run. When the draft is ready or has failed, the lawyer who started it gets an e-mail
(``draft.email``, :mod:`verdictum.services.draft_emails`). Revisions always use the normal API.

Failure handling: :class:`AIRetryableError` → the job is retried with backoff (state stays ``running``);
other AI errors and permanent problems → ``generation_state = "failed"`` with ``generation_error_code``. AI
sections marked ``required: false`` tolerate refusals, truncation and unusable output: they get a single
flagged ``[[HIÁNYZÓ: …]]`` paragraph and generation continues.

Languages (design D3, D13): a Hungarian-profile firm drafts exactly as before (Hungarian prompts, notes and
markers). An India-profile firm uses the ``_in`` prompts and writes in the template's language when the
profile allows it, else in the case language (``languages.output_language_for``). Fixed sections are rendered
in the template's language. The notes the service writes into a draft follow the draft's language
(:data:`verdictum.ai.output_text.DRAFT_TEXTS`), missing-data markers with a Devanagari keyword are stored as
``[[MISSING: …]]`` (:func:`~verdictum.ai.schemas.drafting.normalize_missing_markers`), and the output
language is recorded in ``content.generation.output_language`` (only for non-Hungarian drafts; a draft
without it is Hungarian).
"""

from __future__ import annotations

import copy
import json
import logging
import re
import secrets
import uuid
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Literal, NoReturn

from sqlalchemy import delete, func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from verdictum import jobs
from verdictum.ai import batch as ai_batch
from verdictum.ai import model_choice
from verdictum.ai.context import (
    PassageSelection,
    case_metadata,
    context_note,
    demo_context,
    format_case_metadata,
    render_bundle,
    restore_selection,
    select_passages,
    selection_record,
)
from verdictum.ai.output_text import (
    DEFAULT_MARKER_NOTE,
    DRAFT_TEXTS,
    LAWYER_FLAG_NOTE,
    NOT_PROVIDED,
    NOTHING,
    DraftTexts,
    MetadataLabels,
    as_sentence,
    draft_texts,
)
from verdictum.ai.prompts import load_prompt
from verdictum.ai.provider import (
    AIBatchExpiredError,
    AIBatchPollError,
    AIConfigurationError,
    AIError,
    AIRefusalError,
    AIRetryableError,
    BatchProvider,
    LLMProvider,
    LLMUsage,
    batch_provider,
    get_provider,
)
from verdictum.ai.schemas.drafting import (
    DraftSectionOutput,
    has_missing_marker,
    missing_markers,
    normalize_missing_markers,
)
from verdictum.ai.verification import prompt_view, support_of, verify_sources
from verdictum.config import Settings, get_settings
from verdictum.errors import AppError, conflict, forbidden, validation_failed
from verdictum.languages import (
    OUTPUT_LANGUAGE_NAMES,
    ContentLanguage,
    is_content_language,
    missing_marker,
    output_language_for,
    profile_spec,
    prompt_id,
)
from verdictum.legal_content import strip_starter_disclaimer
from verdictum.models import (
    AnalysisRun,
    Case,
    Document,
    Draft,
    DraftVersion,
    Firm,
    Job,
    Template,
    User,
)
from verdictum.schemas.drafts import DraftVersionCreate
from verdictum.services import advocate_profile
from verdictum.services.analysis import taxonomy_label
from verdictum.services.templates import (
    missing_value_label,
    placeholder_values,
    render_fixed_text,
    template_sections,
    unknown_template,
)
from verdictum.services.usage import record_failure, record_usage
from verdictum.timeutils import ensure_utc, utcnow

logger = logging.getLogger("verdictum.drafting")

GENERATE_KIND = "draft.generate"
REVISE_KIND = "draft.revise"
# The e-mail job that tells the lawyer a batch draft is ready or has failed (services/draft_emails.py).
DRAFT_EMAIL_JOB = "draft.email"
DRAFT_EMAIL_JOB_ATTEMPTS = 5
# Key of the pending request that keeps the model and effort a generation/revision job started with.
AI_CHOICE_KEY = "ai_choice"
# Key of the pending generation request that says whether it runs in batch mode (FU-8); set when the draft is
# created, kept through automatic retries, resolved again on an administrator's retry like the model.
BATCH_KEY = "batch"
# Key of the partial results that holds the batch a generation job waits for.
PENDING_BATCH_KEY = "batch"
_MAX_LATENCY_MS = 2**31 - 1
MAX_PARAGRAPHS_PER_SECTION = 60
MAX_PARAGRAPH_CHARS = 20_000
MAX_REVIEW_NOTE = 1000
MAX_MISSING_ITEM = 300
MAX_MISSING_PER_SECTION = 50
MAX_MISSING_TOTAL = 200
PREVIOUS_SECTIONS_CHAR_BUDGET = 40_000
ANALYSIS_CHAR_BUDGET = 30_000
FOCUS_INSTRUCTIONS_CHARS = 1500

Support = Literal["supported", "unverified", "no_source"]
_CONTROL_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")
_INLINE_REF_RE = re.compile(r"\s*\[\s*S\d{1,6}(?:\s*[,;]\s*S\d{1,6})*\s*\]")
_BLANK_LINES_RE = re.compile(r"\n[ \t]*\n+")
_WHITESPACE_RE = re.compile(r"\s+")


def content_language_of(content: Mapping[str, Any] | None) -> str:
    """The language a stored version was written in: ``generation.output_language``, else ``hu``."""
    generation = content.get("generation") if isinstance(content, Mapping) else None
    value = generation.get("output_language") if isinstance(generation, Mapping) else None
    return value if is_content_language(value) else "hu"


# =========================================================================== content helpers
def new_paragraph_id(taken: set[str]) -> str:
    """``"p-" + 8 hex``, unique within ``taken`` (which is updated)."""
    while True:
        candidate = f"p-{secrets.token_hex(4)}"
        if candidate not in taken:
            taken.add(candidate)
            return candidate


def paragraph_ids(sections: Iterable[Mapping[str, Any]]) -> set[str]:
    return {str(p.get("id")) for s in sections for p in s.get("paragraphs", []) if isinstance(p, Mapping)}


def clean_model_text(text: str) -> str:
    """Model paragraph text → stored text: newline/control-character normalisation, no inline ``[S12]`` refs
    (sources are kept in ``sources``; refs are request-local and meaningless in the document)."""
    value = text.replace("\r\n", "\n").replace("\r", "\n")
    value = _CONTROL_RE.sub("", value)
    value = _INLINE_REF_RE.sub("", value)
    value = "\n".join(line.rstrip() for line in value.split("\n"))
    return value.strip()[:MAX_PARAGRAPH_CHARS]


def _clip(text: str | None, limit: int) -> str | None:
    if text is None:
        return None
    value = _CONTROL_RE.sub("", text).strip()
    return value[:limit] if value else None


def _norm_key(text: str) -> str:
    return _WHITESPACE_RE.sub(" ", text).strip().casefold()


def merge_missing(*groups: Iterable[str], limit: int = MAX_MISSING_TOTAL) -> list[str]:
    """Deduplicated (case-insensitive) missing-information lines, in first-seen order."""
    result: list[str] = []
    seen: set[str] = set()
    for group in groups:
        for item in group:
            if not isinstance(item, str):
                continue
            value = _WHITESPACE_RE.sub(" ", _CONTROL_RE.sub("", item)).strip()[:MAX_MISSING_ITEM]
            key = value.casefold()
            if not value or key in seen:
                continue
            seen.add(key)
            result.append(value)
            if len(result) >= limit:
                return result
    return result


def _matches_marker(item: str, markers: Sequence[str]) -> bool:
    key = _norm_key(item)
    return any(key == m or (m and (m in key or key in m)) for m in (_norm_key(x) for x in markers))


def section_markers(section: Mapping[str, Any]) -> list[str]:
    return [m for p in section.get("paragraphs", []) for m in missing_markers(str(p.get("text", "")))]


def version_missing(sections: Sequence[Mapping[str, Any]]) -> list[str]:
    """Version-level missing information: every ``[[HIÁNYZÓ: …]]`` marker plus model-reported items."""
    groups: list[Iterable[str]] = []
    for section in sections:
        groups.append(section_markers(section))
        groups.append(section.get("missing_information") or [])
    return merge_missing(*groups)


def is_flagged(kind: str, paragraph: Mapping[str, Any]) -> bool:
    """Spec §8: flagged when ``needs_review`` or support ≠ supported (fixed paragraphs: needs_review only)."""
    if paragraph.get("needs_review"):
        return True
    return kind != "fixed" and paragraph.get("support") != "supported"


def compute_review(sections: Sequence[Mapping[str, Any]]) -> dict[str, int]:
    counts = {
        "paragraphs_total": 0,
        "supported": 0,
        "unverified": 0,
        "no_source": 0,
        "fixed": 0,
        "needs_review": 0,
        "flagged": 0,
    }
    for section in sections:
        kind = str(section.get("kind", "ai"))
        for paragraph in section.get("paragraphs", []):
            counts["paragraphs_total"] += 1
            if paragraph.get("needs_review"):
                counts["needs_review"] += 1
            if is_flagged(kind, paragraph):
                counts["flagged"] += 1
            if kind == "fixed":
                counts["fixed"] += 1
            else:
                support = paragraph.get("support")
                counts[support if support in ("supported", "unverified") else "no_source"] += 1
    return counts


def build_content(
    sections: list[dict[str, Any]],
    *,
    context: Mapping[str, Any] | None,
    generation: Mapping[str, Any] | None,
) -> dict[str, Any]:
    return {
        "sections": sections,
        "missing_information": version_missing(sections),
        "review": compute_review(sections),
        "context": dict(context) if context is not None else None,
        "generation": dict(generation) if generation is not None else None,
    }


def make_paragraph(
    pid: str,
    text: str,
    *,
    sources: list[dict[str, Any]] | None = None,
    support: Support = "no_source",
    needs_review: bool = False,
    review_note: str | None = None,
    edited: bool = False,
) -> dict[str, Any]:
    return {
        "id": pid,
        "text": text,
        "sources": sources or [],
        "support": support,
        "needs_review": needs_review,
        "review_note": review_note,
        "edited": edited,
    }


def render_fixed_section(
    spec: Mapping[str, Any], values: Mapping[str, str | None], taken: set[str], *, language: str = "hu"
) -> dict[str, Any]:
    """A fixed template section → paragraphs (support ``no_source``, not flagged unless a placeholder is
    unknown or a case field it needs is empty).

    ``language`` is the template's language: it writes the missing-value markers and the review notes. A note
    names an empty case field as its marker does (``Az ügy adataiból hiányzik: ügyszám.``), never by its
    placeholder; each note is a sentence of its own.
    """
    texts = draft_texts(language)
    paragraphs: list[dict[str, Any]] = []
    for block in _BLANK_LINES_RE.split(str(spec.get("fixed_text") or "")):
        raw = block.strip("\n")
        if not raw.strip():
            continue
        rendered = render_fixed_text(raw, values, language=language)
        text = normalize_missing_markers(rendered.text, language)
        notes: list[str] = []
        if rendered.unknown_placeholders:
            notes.append(texts.unknown_placeholder + ", ".join(rendered.unknown_placeholders))
        if rendered.missing_values:
            fields = ", ".join(missing_value_label(name, language) for name in rendered.missing_values)
            notes.append(texts.missing_case_data + fields)
        needs = bool(notes) or has_missing_marker(text)
        if needs and not notes:
            notes.append(texts.marker_note)
        paragraphs.append(
            make_paragraph(
                new_paragraph_id(taken),
                text,
                needs_review=needs,
                review_note=" ".join(as_sentence(note, language) for note in notes) if notes else None,
            )
        )
    return {
        "key": spec["key"],
        "title": spec["title"],
        "kind": "fixed",
        "paragraphs": paragraphs,
        "missing_information": [],
    }


def ai_section_from_output(
    spec: Mapping[str, Any],
    output: DraftSectionOutput,
    selection: PassageSelection,
    taken: set[str],
    *,
    keep: Sequence[Mapping[str, Any]] = (),
    language: str = "hu",
) -> dict[str, Any]:
    """Verified section dict from model output. ``keep``: paragraphs of the base version — a returned
    paragraph with identical text is kept as it was (id, sources, flags, edited). ``language`` is the
    draft's output language: markers with a Devanagari keyword become ``[[MISSING: …]]`` and the default
    review note is written in it."""
    marker_note = draft_texts(language).marker_note
    ref_map = selection.ref_map()
    chunk_texts = selection.chunk_texts()
    unchanged = {str(p.get("text")): p for p in keep}
    paragraphs: list[dict[str, Any]] = []
    for item in output.paragraphs[:MAX_PARAGRAPHS_PER_SECTION]:
        text = normalize_missing_markers(clean_model_text(item.text), language)
        if not text:
            continue
        previous = unchanged.pop(text, None)
        if previous is not None and str(previous.get("id")) not in paragraph_ids(
            [{"paragraphs": paragraphs}]
        ):
            paragraphs.append(copy.deepcopy(dict(previous)))
            continue
        verified = verify_sources([s.model_dump() for s in item.sources], ref_map, chunk_texts)
        needs = bool(item.needs_review) or has_missing_marker(text)
        note = _clip(item.review_note, MAX_REVIEW_NOTE)
        if note == DEFAULT_MARKER_NOTE:
            note = marker_note  # set by the schema validator, which writes the Hungarian note
        if needs and not note:
            note = marker_note if has_missing_marker(text) else None
        paragraphs.append(
            make_paragraph(
                new_paragraph_id(taken),
                text,
                sources=[v.to_dict() for v in verified],
                support=support_of(verified),
                needs_review=needs,
                review_note=note,
            )
        )
    reported = merge_missing(output.missing_information, limit=MAX_MISSING_PER_SECTION)
    return {
        "key": spec["key"],
        "title": spec["title"],
        "kind": "ai",
        "paragraphs": paragraphs,
        "missing_information": reported,
    }


def failed_optional_section(
    spec: Mapping[str, Any], code: str, taken: set[str], *, language: str = "hu"
) -> dict[str, Any]:
    """Placeholder for an optional AI section the model could not write (refusal, truncation, bad output),
    written in the draft's ``language``."""
    texts = draft_texts(language)
    title = str(spec.get("title") or spec.get("key"))
    text = missing_marker(language, texts.failed_section.format(title=title))
    return {
        "key": spec["key"],
        "title": spec["title"],
        "kind": "ai",
        "paragraphs": [
            make_paragraph(
                new_paragraph_id(taken),
                text,
                needs_review=True,
                review_note=texts.failed_note.format(code=code),
            )
        ],
        "missing_information": [texts.failed_missing.format(title=title)],
    }


# =========================================================================== progress / request state
def progress_counts(progress: Mapping[str, Any] | None) -> tuple[int, int]:
    """``(done, total)`` from ``Draft.generation_progress`` (tolerant of malformed values)."""
    if not isinstance(progress, Mapping):
        return 0, 0

    def as_int(value: Any) -> int:
        return value if isinstance(value, int) and not isinstance(value, bool) and value >= 0 else 0

    return as_int(progress.get("done")), as_int(progress.get("total"))


def pending_request(draft: Draft) -> dict[str, Any] | None:
    progress = draft.generation_progress
    request = progress.get("request") if isinstance(progress, Mapping) else None
    return dict(request) if isinstance(request, Mapping) else None


GenerationMode = Literal["standard", "batch"]


def generation_mode(draft: Draft) -> GenerationMode:
    """``"batch"`` while the draft's pending request is a generation in batch mode (FU-8), else
    ``"standard"`` (also for an idle draft: the mode belongs to the pending work)."""
    request = pending_request(draft)
    if request is not None and request.get("kind") == "generate" and request.get(BATCH_KEY) is True:
        return "batch"
    return "standard"


def forget_pinned_choices(draft: Draft) -> None:
    """Before an administrator's retry of a failed job: drop the model, effort and batch mode the job pinned,
    so the run takes the firm's current ones (an administrator's retry is new work, OB-7). The partial results
    and a pending batch are kept, so finished sections are not written (and paid for) again."""
    progress = draft.generation_progress
    request = progress.get("request") if isinstance(progress, Mapping) else None
    if not isinstance(progress, Mapping) or not isinstance(request, Mapping):
        return
    value = copy.deepcopy(dict(progress))
    value["request"] = {k: v for k, v in request.items() if k not in (AI_CHOICE_KEY, BATCH_KEY)}
    draft.generation_progress = value


def _set_progress(
    draft: Draft,
    *,
    done: int,
    total: int,
    request: Mapping[str, Any] | None,
    partial: Mapping[str, Any] | None,
) -> None:
    value: dict[str, Any] = {"done": done, "total": total}
    if request is not None:
        value["request"] = copy.deepcopy(dict(request))
    if partial is not None:
        value["partial"] = copy.deepcopy(dict(partial))
    draft.generation_progress = value  # new object: JSON columns do not track in-place mutation


# =========================================================================== API-side operations
def ready_document_count(db: Session, firm_id: uuid.UUID, case_id: uuid.UUID) -> int:
    return int(
        db.scalar(
            select(func.count(Document.id)).where(
                Document.firm_id == firm_id, Document.case_id == case_id, Document.status == "ready"
            )
        )
        or 0
    )


def ensure_documents_ready(db: Session, firm_id: uuid.UUID, case_id: uuid.UUID) -> None:
    if ready_document_count(db, firm_id, case_id) < 1:
        raise conflict("no_documents_ready", "The case has no processed documents yet")


def _new_request(kind: str, user_id: uuid.UUID, **extra: Any) -> dict[str, Any]:
    return {"id": uuid.uuid4().hex, "kind": kind, "user_id": str(user_id), **extra}


def create_draft(
    db: Session,
    *,
    firm_id: uuid.UUID,
    case: Case,
    template: Template,
    user_id: uuid.UUID,
    title: str | None,
    instructions: str | None,
    batch: bool = False,
) -> Draft:
    """Create a draft and enqueue its generation (caller commits — the job exists iff the draft does).

    ``batch``: generate it through the Message Batches API (the firm's setting, :func:`verdictum.ai.batch.
    drafting_in_batch`). Raises ``422 invalid_template`` (:func:`~verdictum.services.templates.
    unknown_template`, after rolling the transaction back) when a permanent delete of the template committed
    after the caller loaded it, so that the foreign key ``drafts.template_id`` refuses the draft."""
    template_id = template.id
    sections = template_sections(template)
    request = _new_request("generate", user_id, **{BATCH_KEY: batch})
    now = utcnow()
    draft = Draft(
        id=uuid.uuid4(),
        firm_id=firm_id,
        case_id=case.id,
        template_id=template_id,
        template_version=template.version,
        title=(title or template.name)[:300],
        status="draft",
        current_version_no=0,
        generation_state="running",
        generation_progress={"done": 0, "total": len(sections), "request": request},
        generation_error_code=None,
        instructions=instructions or None,
        created_by_id=user_id,
        created_at=now,
        updated_at=now,
    )
    db.add(draft)
    try:
        db.flush()
    except IntegrityError:
        # The request is lost either way, so the transaction is rolled back (no savepoint: on SQLite one that
        # opens the transaction commits when it is released, which would split the draft from its job). A
        # template deleted in the meantime answers like one that was missing; any other cause is re-raised.
        db.rollback()
        exists = select(Template.id).where(Template.id == template_id, Template.firm_id == firm_id)
        if db.scalar(exists) is not None:
            raise
        raise unknown_template() from None
    jobs.enqueue(
        db,
        firm_id=firm_id,
        kind=GENERATE_KIND,
        payload={"draft_id": str(draft.id), "request_id": request["id"]},
        case_id=case.id,
    )
    return draft


def ensure_not_running(draft: Draft) -> None:
    if draft.generation_state == "running":
        raise conflict("generation_in_progress", "The draft is being generated or revised; try again later")


def ensure_not_final(draft: Draft) -> None:
    if draft.status == "final":
        raise conflict("draft_final", "The draft is final; reopen it (owner) before changing it")


def get_version(db: Session, draft: Draft, version_no: int) -> DraftVersion | None:
    return db.scalar(
        select(DraftVersion).where(
            DraftVersion.draft_id == draft.id,
            DraftVersion.firm_id == draft.firm_id,
            DraftVersion.version_no == version_no,
        )
    )


def request_revision(
    db: Session,
    *,
    draft: Draft,
    user_id: uuid.UUID,
    feedback: str,
    section_keys: Sequence[str] | None,
) -> list[str]:
    """Validate a revision request, mark the draft running and enqueue the job. Returns the target keys."""
    ensure_not_running(draft)
    ensure_not_final(draft)
    if draft.current_version_no < 1:
        raise conflict("conflict", "The draft has no version to revise yet")
    base = get_version(db, draft, draft.current_version_no)
    if base is None:
        raise conflict("conflict", "The current version of the draft is missing")
    sections = [s for s in (base.content or {}).get("sections", []) if isinstance(s, Mapping)]
    kinds = {str(s.get("key")): str(s.get("kind")) for s in sections}
    if section_keys:
        targets = list(dict.fromkeys(section_keys))
        fields: dict[str, list[str]] = {}
        for index, key in enumerate(targets):
            if key not in kinds:
                fields[f"section_keys.{index}"] = ["unknown_section"]
            elif kinds[key] != "ai":
                fields[f"section_keys.{index}"] = ["not_ai_section"]
        if fields:
            raise validation_failed(fields)
    else:
        targets = [key for key, kind in kinds.items() if kind == "ai"]
    if not targets:
        raise validation_failed({"section_keys": ["no_ai_sections"]})

    request = _new_request(
        "revise",
        user_id,
        base_version_no=draft.current_version_no,
        section_keys=targets,
        feedback=feedback,
    )
    draft.generation_state = "running"
    draft.generation_error_code = None
    _set_progress(draft, done=0, total=len(targets), request=request, partial=None)
    draft.updated_at = utcnow()
    jobs.enqueue(
        db,
        firm_id=draft.firm_id,
        kind=REVISE_KIND,
        payload={"draft_id": str(draft.id), "request_id": request["id"]},
        case_id=draft.case_id,
    )
    return targets


@dataclass
class EditResult:
    version: DraftVersion
    changed: int
    removed: int


def _apply_flags(
    paragraph: dict[str, Any],
    *,
    old_text: str,
    text_changed: bool,
    requested: bool | None,
    language: str = "hu",
) -> None:
    texts = draft_texts(language)
    old_needs = bool(paragraph.get("needs_review"))
    old_note = paragraph.get("review_note")
    text = str(paragraph.get("text", ""))
    if has_missing_marker(text):
        paragraph["needs_review"] = True
        paragraph["review_note"] = old_note or texts.marker_note
    elif requested is False:
        paragraph["needs_review"] = False
        paragraph["review_note"] = None
    elif requested is True:
        paragraph["needs_review"] = True
        paragraph["review_note"] = old_note or texts.lawyer_flag_note
    elif text_changed and old_needs and has_missing_marker(old_text) and _marker_only_note(old_note):
        # The only reason for the flag was a placeholder the lawyer has now filled in.
        paragraph["needs_review"] = False
        paragraph["review_note"] = None


def _marker_only_note(note: object) -> bool:
    """True when a review note gives no reason for the flag but missing data, which the markers show.

    That is no note, the generic marker note, or the note of a fixed paragraph that lists empty case fields
    (each of which became a marker). A note that starts with anything else (an unknown placeholder, a
    lawyer's or the model's note) keeps the flag. Notes of every draft language count: a fixed section is
    written in its template's language, which may differ from the draft's (a Hungarian template kept after a
    switch to the India profile)."""
    if note is None or note == "":
        return True
    text = str(note)
    return any(
        text == texts.marker_note or text.startswith(texts.missing_case_data)
        for texts in DRAFT_TEXTS.values()
    )


def apply_manual_edit(
    db: Session, *, draft: Draft, user_id: uuid.UUID, body: DraftVersionCreate
) -> EditResult:
    """Create a ``manual_edit`` version from the base version (optimistic concurrency). Caller commits."""
    ensure_not_running(draft)
    ensure_not_final(draft)
    if body.base_version_no != draft.current_version_no:
        raise conflict(
            "version_conflict",
            "The draft has a newer version; reload it and apply your changes again",
            {"current_version_no": draft.current_version_no},
        )
    base = get_version(db, draft, body.base_version_no)
    if base is None:
        raise conflict("version_conflict", "The base version does not exist", {"current_version_no": 0})

    content = copy.deepcopy(base.content or {})
    language = content_language_of(content)
    sections: list[dict[str, Any]] = [s for s in content.get("sections", []) if isinstance(s, dict)]
    by_key = {str(s.get("key")): s for s in sections}
    seen_ids: set[str] = set()
    changed = removed = 0
    for edit in body.sections:
        section = by_key.get(edit.key)
        if section is None:
            raise AppError(
                "unknown_paragraph", 422, "Unknown section in the base version", {"section_key": edit.key}
            )
        paragraphs = {str(p.get("id")): p for p in section.get("paragraphs", []) if isinstance(p, dict)}
        markers_before = section_markers(section)
        remove: set[str] = set()
        for item in edit.paragraphs:
            if item.id in seen_ids:
                raise validation_failed({f"sections.{edit.key}.paragraphs": ["duplicate_paragraph_id"]})
            seen_ids.add(item.id)
            paragraph = paragraphs.get(item.id)
            if paragraph is None:
                raise AppError(
                    "unknown_paragraph",
                    422,
                    "Unknown paragraph in the base version",
                    {"section_key": edit.key, "paragraph_id": item.id},
                )
            if not item.text:
                remove.add(item.id)
                removed += 1
                continue
            old_text = str(paragraph.get("text", ""))
            before = (old_text, bool(paragraph.get("needs_review")), paragraph.get("review_note"))
            text_changed = item.text != old_text
            if text_changed:
                paragraph["text"] = item.text
                paragraph["edited"] = True
            _apply_flags(
                paragraph,
                old_text=old_text,
                text_changed=text_changed,
                requested=item.needs_review,
                language=language,
            )
            after = (paragraph["text"], bool(paragraph.get("needs_review")), paragraph.get("review_note"))
            if before != after:
                changed += 1
        if remove:
            section["paragraphs"] = [
                p for p in section.get("paragraphs", []) if str(p.get("id")) not in remove
            ]
        # Model-reported gaps whose placeholder the lawyer removed are resolved.
        markers_after = section_markers(section)
        reported = [str(x) for x in section.get("missing_information") or []]
        section["missing_information"] = [
            item
            for item in reported
            if not _matches_marker(item, markers_before) or _matches_marker(item, markers_after)
        ]
    if changed == 0 and removed == 0:
        raise validation_failed({"sections": ["no_changes"]})

    new_content = build_content(
        sections, context=content.get("context"), generation=content.get("generation")
    )
    version = _store_version(
        db,
        draft,
        expected_current=body.base_version_no,
        content=new_content,
        source="manual_edit",
        feedback=None,
        usage_ids=[],
        created_by_id=user_id,
        error=conflict(
            "version_conflict",
            "The draft has a newer version; reload it and apply your changes again",
            {"current_version_no": draft.current_version_no},
        ),
    )
    return EditResult(version=version, changed=changed, removed=removed)


def _store_version(
    db: Session,
    draft: Draft,
    *,
    expected_current: int,
    content: dict[str, Any],
    source: str,
    feedback: str | None,
    usage_ids: Sequence[str],
    created_by_id: uuid.UUID,
    error: Exception,
    total: int | None = None,
) -> DraftVersion:
    """Compare-and-swap ``current_version_no`` and add the version (flushed; caller commits)."""
    db.flush()
    next_no = int(
        db.scalar(
            select(func.coalesce(func.max(DraftVersion.version_no), 0)).where(
                DraftVersion.draft_id == draft.id
            )
        )
        or 0
    )
    next_no = max(next_no, expected_current) + 1
    values: dict[str, Any] = {"current_version_no": next_no, "updated_at": utcnow()}
    if total is not None:
        values.update(
            generation_state="idle",
            generation_error_code=None,
            generation_progress={"done": total, "total": total},
        )
    result = db.execute(
        update(Draft)
        .where(
            Draft.id == draft.id,
            Draft.firm_id == draft.firm_id,
            Draft.current_version_no == expected_current,
        )
        .values(**values)
        .execution_options(synchronize_session="fetch")
    )
    if getattr(result, "rowcount", 0) != 1:
        db.rollback()
        raise error
    version = DraftVersion(
        id=uuid.uuid4(),
        firm_id=draft.firm_id,
        draft_id=draft.id,
        version_no=next_no,
        content=content,
        source=source,
        feedback=feedback,
        ai_usage_ids=[str(x) for x in usage_ids],
        created_by_id=created_by_id,
        created_at=utcnow(),
    )
    db.add(version)
    db.flush()
    return version


STATUS_ORDER = ("draft", "in_review", "final")


def change_status(draft: Draft, new_status: str, *, is_owner: bool) -> str | None:
    """Apply a status transition. Returns the previous status, or ``None`` if unchanged."""
    if new_status == draft.status:
        return None
    if new_status not in STATUS_ORDER:
        raise conflict("invalid_status_transition", "Unknown draft status")
    if (new_status == "final" or draft.status == "final") and not is_owner:
        raise forbidden("Only a case owner can finalise a draft or reopen a final draft")
    if new_status != "draft" and (draft.current_version_no < 1 or draft.generation_state == "running"):
        raise conflict(
            "invalid_status_transition",
            "A draft can only be sent to review or finalised when it has a version and is not being "
            "generated",
        )
    previous = draft.status
    draft.status = new_status
    draft.updated_at = utcnow()
    return previous


def delete_draft(db: Session, draft: Draft) -> None:
    """Delete a draft and all of its versions (a running job for it becomes a no-op)."""
    db.execute(
        delete(DraftVersion)
        .where(DraftVersion.draft_id == draft.id, DraftVersion.firm_id == draft.firm_id)
        .execution_options(synchronize_session=False)
    )
    db.delete(draft)


# =========================================================================== job engine
class _Obsolete(Exception):
    """The job no longer matches the draft's pending request (superseded or already finished)."""


def _payload_uuid(job: Job, key: str) -> uuid.UUID:
    value = job.payload.get(key) if isinstance(job.payload, Mapping) else None
    try:
        return uuid.UUID(str(value))
    except (TypeError, ValueError, AttributeError) as exc:
        raise jobs.JobFailure("invalid_payload", f"job payload has no valid {key}") from exc


def _load_draft(db: Session, job: Job) -> Draft | None:
    draft_id = _payload_uuid(job, "draft_id")
    return db.scalar(select(Draft).where(Draft.id == draft_id, Draft.firm_id == job.firm_id))


def _job_request(draft: Draft, job: Job, kind: str) -> dict[str, Any]:
    request = pending_request(draft)
    request_id = job.payload.get("request_id") if isinstance(job.payload, Mapping) else None
    if request is None or request.get("id") != request_id or request.get("kind") != kind:
        raise _Obsolete
    return request


def _taxonomy_label(
    db: Session, firm_id: uuid.UUID, kind: str, key: str | None, *, language: str = "hu"
) -> str | None:
    if not key:
        return None
    return taxonomy_label(db, firm_id, kind, key, language=language)


def _strip_sources(value: Any) -> Any:
    if isinstance(value, Mapping):
        return {k: _strip_sources(v) for k, v in value.items() if k not in ("sources", "document_ref")}
    if isinstance(value, list):
        return [_strip_sources(v) for v in value]
    return value


def _shrink(value: Any, max_items: int) -> Any:
    if isinstance(value, Mapping):
        return {k: _shrink(v, max_items) for k, v in value.items()}
    if isinstance(value, list):
        return [_shrink(v, max_items) for v in value[:max_items]]
    return value


def analysis_context(db: Session, case: Case) -> dict[str, Any]:
    """Latest succeeded analysis result per step, reduced for prompts (no ids/refs/sources; size-capped)."""
    result: dict[str, Any] = {}
    for step in ("facts", "issues", "evidence"):
        run = db.scalar(
            select(AnalysisRun)
            .where(
                AnalysisRun.firm_id == case.firm_id,
                AnalysisRun.case_id == case.id,
                AnalysisRun.step == step,
                AnalysisRun.status == "succeeded",
            )
            .order_by(AnalysisRun.created_at.desc(), AnalysisRun.id.desc())
            .limit(1)
        )
        if run is not None and isinstance(run.result, Mapping):
            result[step] = _strip_sources(prompt_view(run.result))
    for max_items in (40, 20, 10, 5, 2):
        if len(json.dumps(result, ensure_ascii=False)) <= ANALYSIS_CHAR_BUDGET:
            break
        result = _shrink(result, max_items)
    return result


def _section_text(section: Mapping[str, Any]) -> list[str]:
    return [str(p.get("text", "")) for p in section.get("paragraphs", []) if isinstance(p, Mapping)]


def _shorten(text: str, limit: int) -> str:
    return text if len(text) <= limit else text[:limit] + "…"


def previous_sections_view(sections: Sequence[Mapping[str, Any]]) -> list[dict[str, Any]]:
    """Already written sections for the prompt (plain text only). Over budget, the oldest sections are
    shortened first and then dropped, so the sections right before the current one stay complete."""
    items: list[dict[str, Any]] = [
        {"title": str(s.get("title", "")), "paragraphs": _section_text(s)} for s in sections
    ]

    def size() -> int:
        return len(json.dumps(items, ensure_ascii=False))

    for item in items:
        if size() <= PREVIOUS_SECTIONS_CHAR_BUDGET:
            break
        item["paragraphs"] = [_shorten(p, 400) for p in item["paragraphs"]]
    while items and size() > PREVIOUS_SECTIONS_CHAR_BUDGET:
        items.pop(0)
    return items


def template_outline(specs: Sequence[Mapping[str, Any]], current_key: str | None) -> str:
    lines = []
    for index, spec in enumerate(specs, start=1):
        kind = "fixed text from the template" if spec.get("kind") == "fixed" else "drafted by AI"
        marker = "→ " if spec.get("key") == current_key else "  "
        lines.append(f"{marker}{index}. {spec.get('title')} ({kind})")
    return "\n".join(lines)


@dataclass
class _Run:
    """Everything one generation/revision job needs."""

    db: Session
    settings: Settings
    provider: LLMProvider
    # Effort of every call of the job: the ``draft`` or ``revise`` feature's, resolved once at the start like
    # the provider's model (verdictum.ai.model_choice), so all sections of a draft use one model and effort.
    effort: str
    draft: Draft
    case: Case
    firm: Firm
    template: Template | None
    specs: list[dict[str, Any]]
    user_id: uuid.UUID
    purpose: str
    request: dict[str, Any]
    meta: dict[str, str] = field(default_factory=dict)
    base_selection: PassageSelection | None = None
    usage_ids: list[str] = field(default_factory=list)
    model: str | None = None
    # The job being run: its lock is refreshed with every committed section (FU-6) and during every AI call
    # (FU-17), so that a long draft is not re-queued as stale while it still makes progress.
    job: Job | None = None
    # Output cap and passage budget of every call (model_choice.max_output_tokens / context_token_budget).
    max_tokens: int = 16_000
    budget_tokens: int = 150_000
    # The firm's legal profile, the language the AI writes the draft in and the language fixed sections are
    # rendered in (the template's language; for Hungarian firms all three are "hu").
    legal_profile: str = "hu"
    output_language: ContentLanguage = "hu"
    fixed_language: str = "hu"
    # Batch mode (FU-8): the provider new AI sections are submitted to as batches (``None``: direct calls),
    # and how long the job waits between two checks of a batch.
    batch: BatchProvider | None = None
    poll_seconds: int = 60

    @property
    def prompt_labels(self) -> MetadataLabels:
        """Language of the prompt instructions and their fill-ins (``en`` for the India profile)."""
        return profile_spec(self.legal_profile).metadata_labels

    def prompt_id(self, base: str) -> str:
        return prompt_id(base, self.legal_profile)

    def language_values(self, prompt_placeholders: Sequence[str]) -> dict[str, Any]:
        """``$output_language`` for the profile's prompts that have it (the Hungarian ones do not)."""
        if "output_language" not in prompt_placeholders:
            return {}
        return {"output_language": OUTPUT_LANGUAGE_NAMES[self.output_language]}

    def language_extras(self) -> dict[str, Any]:
        """The language keys of every drafting :class:`DemoContext` (design Appendix C)."""
        return {"legal_profile": self.legal_profile, "output_language": self.output_language}

    def template_extras(self, name: str) -> dict[str, Any]:
        """``extras["template"]``: name, objective, language and starter flag of the draft's template."""
        template = self.template
        return {
            "name": name,
            "objective": template.objective if template is not None else None,
            "language": template.language if template is not None else self.output_language,
            "is_starter": bool(template.is_starter) if template is not None else False,
        }

    def adopt_language(self, language: object) -> None:
        """Revisions keep the language the draft was generated in while the profile still allows it."""
        if (
            is_content_language(language)
            and language != self.output_language
            and language in profile_spec(self.legal_profile).output_languages
        ):
            self.output_language = language
            self.meta = _case_meta(self.db, self.case, language)

    def selection_for(self, focus: Sequence[str]) -> PassageSelection:
        if self.base_selection is None:
            self.base_selection = select_passages(
                self.db,
                self.case.id,
                budget_tokens=self.budget_tokens,
                firm_id=self.case.firm_id,
            )
        if not self.base_selection.truncated:
            return self.base_selection  # identical bundle for every section → prompt cache hits
        return select_passages(
            self.db,
            self.case.id,
            budget_tokens=self.budget_tokens,
            focus_terms=[f for f in focus if f],
            firm_id=self.case.firm_id,
        )

    def call(
        self, *, instruction: str, selection: PassageSelection, extras: dict[str, Any]
    ) -> DraftSectionOutput:
        """One provider call; usage is recorded and committed whatever the outcome. The job's lock is kept
        fresh during the call (:func:`verdictum.jobs.lock_heartbeat`, FU-17), which can outlast the stale-lock
        window; the section before it was committed with :func:`_persist_partial`."""
        system = load_prompt(self.prompt_id("system_legal_analyst")).text
        try:
            with jobs.lock_heartbeat(self.db, self.job):
                result = self.provider.generate_structured(
                    purpose=self.purpose,
                    system=system,
                    bundle=render_bundle(selection),
                    instruction=instruction,
                    output_model=DraftSectionOutput,
                    effort=self.effort,
                    max_tokens=self.max_tokens,
                    demo_hint=demo_context(selection, case=self.meta, extras=extras),
                    legal_profile=self.legal_profile,
                )
        except AIError as exc:
            self.record_failure(exc)
            raise
        self.record_success(result.usage)
        return result.output

    def record_success(self, usage: LLMUsage) -> None:
        """The usage row of a call that answered (committed with the section it belongs to)."""
        row = record_usage(
            self.db,
            firm_id=self.case.firm_id,
            user_id=self.user_id,
            case_id=self.case.id,
            purpose=self.purpose,
            usage=usage,
            status="ok",
        )
        self.usage_ids.append(str(row.id))
        self.model = usage.model

    def record_failure(self, exc: AIError, *, batch: bool = False) -> None:
        """The usage row of a failed call (with its usage when the provider answered)."""
        row = record_failure(
            self.db,
            firm_id=self.case.firm_id,
            user_id=self.user_id,
            case_id=self.case.id,
            purpose=self.purpose,
            error=exc,
            provider=self.provider.name,
            model=self.provider.model,
            batch=batch,
        )
        self.usage_ids.append(str(row.id))


def _case_meta(db: Session, case: Case, language: str) -> dict[str, str]:
    """Case metadata for the prompts and the demo context, taxonomy labels in ``language``."""
    return case_metadata(
        case,
        case_type_label=_taxonomy_label(db, case.firm_id, "case_type", case.case_type, language=language),
        procedural_stage_label=_taxonomy_label(
            db, case.firm_id, "procedural_stage", case.procedural_stage, language=language
        ),
    )


def _start_run(db: Session, job: Job, kind: str, purpose: str) -> _Run | None:
    draft = _load_draft(db, job)
    if draft is None:
        logger.info("draft job skipped: draft deleted", extra={"job_id": str(job.id)})
        return None
    try:
        request = _job_request(draft, job, kind)
    except _Obsolete:
        logger.info("draft job skipped: superseded", extra={"job_id": str(job.id), "draft_id": str(draft.id)})
        return None
    case = db.scalar(select(Case).where(Case.id == draft.case_id, Case.firm_id == draft.firm_id))
    firm = db.get(Firm, draft.firm_id)
    if case is None or firm is None:
        return None
    template = db.scalar(
        select(Template).where(Template.id == draft.template_id, Template.firm_id == draft.firm_id)
    )
    try:
        user_id = uuid.UUID(str(request.get("user_id")))
    except ValueError:
        user_id = draft.created_by_id
    settings = get_settings()
    feature: model_choice.AIFeature = "revise" if purpose == REVISE_KIND else "draft"
    retried_by_admin = draft.generation_state != "running" or draft.generation_error_code is not None
    # An automatic retry (or a stale-lock re-queue) resumes with the model and effort the job started with, so
    # all sections of a draft come from one model even if an administrator changed the firm's choice in the
    # meantime. An administrator's retry of a failed job is new work: it uses the firm's current choice.
    choice = None if retried_by_admin else model_choice.pinned(settings, request.get(AI_CHOICE_KEY), feature)
    choice = choice or model_choice.resolve(settings, firm.ai_model_settings, feature)
    request[AI_CHOICE_KEY] = model_choice.as_record(choice)  # stored with the progress before the first call
    provider = get_provider(settings, model=choice.model)
    batch: BatchProvider | None = None
    if kind == "generate":
        if retried_by_admin or not isinstance(request.get(BATCH_KEY), bool):
            request[BATCH_KEY] = ai_batch.drafting_in_batch(settings, firm.ai_batch_drafting)
        if request[BATCH_KEY] is True:
            batch = batch_provider(provider) if ai_batch.unavailable_reason(settings) is None else None
            if batch is None:
                # Switched off by the deployment or not possible with this provider: the sections still to
                # be written use the normal API (a batch already submitted is still collected).
                logger.warning(
                    "draft.batch_unavailable",
                    extra={"draft_id": str(draft.id), "provider": provider.name},
                )
    budget_tokens = model_choice.context_token_budget(settings, choice.model)
    logger.info(
        "draft.context_budget",
        extra={
            "draft_id": str(draft.id),
            "case_id": str(draft.case_id),
            "kind": kind,
            "model": choice.model,
            "budget_tokens": budget_tokens,
        },
    )
    profile = profile_spec(firm.legal_profile).code
    template_language = template.language if template is not None else None
    output_language = output_language_for(
        profile, case_language=case.content_language, template_language=template_language
    )
    fixed_language: str = output_language
    if profile != "hu" and is_content_language(template_language):
        fixed_language = template_language  # e.g. a Hungarian template kept after a switch to India
    meta = _case_meta(db, case, output_language)
    if draft.generation_state != "running" or draft.generation_error_code is not None:
        draft.generation_state = "running"  # e.g. an administrator retried a failed job
        draft.generation_error_code = None
    return _Run(
        db=db,
        settings=settings,
        provider=provider,
        effort=choice.effort,
        draft=draft,
        case=case,
        firm=firm,
        template=template,
        specs=template_sections(template) if template is not None else [],
        user_id=user_id,
        purpose=purpose,
        request=request,
        meta=meta,
        legal_profile=profile,
        output_language=output_language,
        fixed_language=fixed_language,
        job=job,
        max_tokens=model_choice.max_output_tokens(settings, feature),
        budget_tokens=budget_tokens,
        batch=batch,
        poll_seconds=settings.ai_batch_poll_seconds,
    )


def _optional_failure(spec: Mapping[str, Any], exc: AIError) -> bool:
    """Whether a failed AI call of this section may become a placeholder instead of failing the job."""
    return not bool(spec.get("required", True)) and not isinstance(
        exc, AIRetryableError | AIConfigurationError
    )


def _ensure_passages(run: _Run) -> PassageSelection:
    selection = run.selection_for(())
    if selection.total == 0:
        raise jobs.JobFailure("no_documents_ready", "the case has no processed documents")
    return selection


def _template_meta(run: _Run) -> tuple[str, str]:
    template = run.template
    name = template.name if template is not None else run.draft.title
    objective = (
        _taxonomy_label(
            run.db, run.case.firm_id, "objective", template.objective, language=run.output_language
        )
        if template is not None
        else None
    )
    # The starter notice is for the advocate, not a purpose of the document.
    description = strip_starter_disclaimer(template.description or "") if template is not None else ""
    purpose = objective or ""
    if description:
        purpose = f"{purpose} – {description}" if purpose else description
    return name, purpose or NOT_PROVIDED[run.prompt_labels]


def _persist_partial(run: _Run, *, done: int, total: int, partial: dict[str, Any]) -> None:
    partial["usage_ids"] = list(run.usage_ids)
    _set_progress(run.draft, done=done, total=total, request=run.request, partial=partial)
    run.draft.updated_at = utcnow()
    if run.job is not None:
        jobs.refresh_lock(run.db, run.job, commit=False)  # committed with the section just below
    run.db.commit()


def _load_partial(run: _Run, *, fingerprint: Mapping[str, Any]) -> dict[str, Any]:
    progress = run.draft.generation_progress
    partial = progress.get("partial") if isinstance(progress, Mapping) else None
    if isinstance(partial, Mapping) and partial.get("fingerprint") == dict(fingerprint):
        restored = copy.deepcopy(dict(partial))
        run.usage_ids = [str(x) for x in restored.get("usage_ids") or []]
        restored.setdefault("sections", {})
        return restored
    return {"fingerprint": dict(fingerprint), "sections": {}, "usage_ids": []}


# =========================================================================== batch mode (FU-8)
def _remember_job_batch(run: _Run, batch_id: str | None) -> None:
    """Keep the pending batch id on the job too, so the job can cancel it once the draft is gone."""
    job = run.job
    if job is None:
        return
    payload = {k: v for k, v in (job.payload or {}).items() if k != "batch_id"}
    if batch_id is not None:
        payload["batch_id"] = batch_id
    job.payload = payload  # new object: JSON columns do not track in-place mutation


def _drop_pending_batch(run: _Run, partial: dict[str, Any]) -> None:
    partial.pop(PENDING_BATCH_KEY, None)
    _remember_job_batch(run, None)


def _wait_for_batch(run: _Run, partial: dict[str, Any], *, done: int, total: int) -> NoReturn:
    """Commit the progress and let the job wait ``poll_seconds`` without a worker or a lock."""
    _persist_partial(run, done=done, total=total, partial=partial)
    raise jobs.JobDeferred(run.poll_seconds, reason="ai_batch")


def _submitted_at(pending: Mapping[str, Any]) -> datetime | None:
    value = pending.get("submitted_at")
    try:
        return ensure_utc(datetime.fromisoformat(value)) if isinstance(value, str) else None
    except ValueError:
        return None


def _collector(run: _Run, pending: object, key: str) -> BatchProvider | None:
    """The provider that can collect ``pending`` for section ``key``: the run's provider, when it can do
    batches and is the one the batch was submitted to; ``None`` when the batch cannot be collected here."""
    if not isinstance(pending, Mapping) or pending.get("section") != key:
        return None
    if not isinstance(pending.get("batch_id"), str) or not isinstance(pending.get("custom_id"), str):
        return None
    provider = batch_provider(run.provider)
    if provider is None or pending.get("provider") != provider.name:
        return None
    return provider


def _submit_batch(
    run: _Run,
    provider: BatchProvider,
    *,
    index: int,
    key: str,
    instruction: str,
    selection: PassageSelection,
    extras: dict[str, Any],
    partial: dict[str, Any],
    done: int,
    total: int,
) -> NoReturn:
    """Submit one AI section as a batch of one request, record it as pending and wait."""
    system = load_prompt(run.prompt_id("system_legal_analyst")).text
    custom_id = ai_batch.custom_id(run.draft.id, index)
    try:
        with jobs.lock_heartbeat(run.db, run.job):
            batch_id = provider.submit_structured_batch(
                custom_id=custom_id,
                purpose=run.purpose,
                system=system,
                bundle=render_bundle(selection),
                instruction=instruction,
                output_model=DraftSectionOutput,
                effort=run.effort,
                max_tokens=run.max_tokens,
                demo_hint=demo_context(selection, case=run.meta, extras=extras),
                legal_profile=run.legal_profile,
            )
    except AIError as exc:
        run.record_failure(exc, batch=True)
        raise
    partial[PENDING_BATCH_KEY] = {
        "section": key,
        "batch_id": batch_id,
        "custom_id": custom_id,
        "provider": provider.name,
        "model": provider.model,
        "submitted_at": utcnow().isoformat(),
        "selection": selection_record(selection),
    }
    _remember_job_batch(run, batch_id)
    logger.info(
        "draft.batch_submitted",
        extra={"draft_id": str(run.draft.id), "section_index": index, "batch_id": batch_id},
    )
    _wait_for_batch(run, partial, done=done, total=total)


def _collect_batch(
    run: _Run,
    provider: BatchProvider,
    pending: Mapping[str, Any],
    *,
    partial: dict[str, Any],
    done: int,
    total: int,
) -> tuple[DraftSectionOutput, PassageSelection]:
    """Check the pending batch: wait while it runs; once it has ended, its output and the selection it was
    built from (the same refs). A failed request raises like a direct call; the pending batch is dropped
    first, so a retry of the job submits the section again."""
    batch_id, custom_id = str(pending["batch_id"]), str(pending["custom_id"])
    submitted = _submitted_at(pending)
    now = utcnow()
    overdue = submitted is None or now - submitted > ai_batch.BATCH_GIVE_UP_AFTER
    log_extra = {"draft_id": str(run.draft.id), "batch_id": batch_id}
    result = None
    try:
        with jobs.lock_heartbeat(run.db, run.job):
            if provider.batch_state(batch_id) == "ended":
                result = provider.structured_batch_result(
                    batch_id=batch_id,
                    custom_id=custom_id,
                    purpose=run.purpose,
                    output_model=DraftSectionOutput,
                    legal_profile=run.legal_profile,
                )
    except AIBatchPollError:
        if not overdue:
            logger.warning("draft.batch_check_failed", extra=log_extra)
            _wait_for_batch(run, partial, done=done, total=total)
        result = None  # could not be checked for longer than a batch can run: given up below
    except AIError as exc:
        _drop_pending_batch(run, partial)
        run.record_failure(exc, batch=True)
        logger.warning("draft.batch_failed", extra={**log_extra, "error_code": exc.code})
        raise
    if result is None:
        if not overdue:
            _wait_for_batch(run, partial, done=done, total=total)
        try:
            provider.cancel_batch(batch_id)
        except AIError:
            logger.warning("draft.batch_cancel_failed", extra=log_extra)
        _drop_pending_batch(run, partial)
        expired = AIBatchExpiredError("The batch had no result 25 hours after it was submitted")
        run.record_failure(expired, batch=True)
        logger.warning("draft.batch_given_up", extra=log_extra)
        raise expired
    _drop_pending_batch(run, partial)
    if submitted is not None:
        elapsed_ms = int((now - submitted).total_seconds() * 1000)
        result.usage.latency_ms = min(max(elapsed_ms, 0), _MAX_LATENCY_MS)
    run.record_success(result.usage)
    record = pending.get("selection")
    selection = restore_selection(
        run.db, run.case.id, record if isinstance(record, Mapping) else {}, firm_id=run.case.firm_id
    )
    logger.info("draft.batch_collected", extra=log_extra)
    return result.output, selection


def _direct_fallback_available(run: _Run, model: object) -> bool:
    """Whether a direct call of ``model`` here would retry a refusal server-side on another model: the Claude
    API with ``VERDICTUM_AI_FALLBACKS`` on and a model that has the fallback (not Claude Haiku 5.5), the same
    rule as :class:`~verdictum.ai.anthropic_provider.AnthropicProvider`."""
    return (
        run.provider.name == "anthropic"
        and run.settings.ai_fallbacks
        and isinstance(model, str)
        and model_choice.supports_server_fallback(model)
    )


@dataclass
class _SectionOutput:
    output: DraftSectionOutput
    selection: PassageSelection
    # The batch request was declined and the section was written by a direct call with the fallback (FU-20).
    retried_directly: bool = False


def _section_output(
    run: _Run,
    *,
    index: int,
    key: str,
    instruction: str,
    selection: PassageSelection,
    extras: dict[str, Any],
    partial: dict[str, Any],
    done: int,
    total: int,
) -> _SectionOutput:
    """The model output of one AI section and the selection its sources are verified against: a pending batch
    is collected (or waited for), a section in batch mode is submitted, otherwise one direct call.

    A batch request has no server-side refusal fallback. When the model declines the section in its batch and
    a direct call of that model would have the fallback, the section is written once more by a direct call (at
    the normal price; the batch's refusal keeps its own usage row). Without the fallback, or when the direct
    call is refused as well, the refusal is raised as for any direct call (FU-20)."""
    pending = partial.get(PENDING_BATCH_KEY)
    if pending is not None:
        collector = _collector(run, pending, key)
        if collector is not None and isinstance(pending, Mapping):
            try:
                output, restored = _collect_batch(
                    run, collector, pending, partial=partial, done=done, total=total
                )
            except AIRefusalError:
                if not _direct_fallback_available(run, pending.get("model")):
                    raise
                logger.warning(
                    "draft.batch_refused_retried_directly",
                    extra={"draft_id": str(run.draft.id), "section_index": index},
                )
                direct = run.call(instruction=instruction, selection=selection, extras=extras)
                return _SectionOutput(direct, selection, retried_directly=True)
            return _SectionOutput(output, restored)
        logger.warning("draft.batch_dropped", extra={"draft_id": str(run.draft.id), "section_index": index})
        _drop_pending_batch(run, partial)
    if run.batch is not None:
        _submit_batch(
            run,
            run.batch,
            index=index,
            key=key,
            instruction=instruction,
            selection=selection,
            extras=extras,
            partial=partial,
            done=done,
            total=total,
        )
    return _SectionOutput(run.call(instruction=instruction, selection=selection, extras=extras), selection)


def _note_direct_retry(section: dict[str, Any], language: str) -> None:
    """Say in the section's review note that its batch request was declined and a direct call wrote it."""
    paragraphs = [p for p in section.get("paragraphs", []) if isinstance(p, dict)]
    if not paragraphs:
        return
    note = draft_texts(language).batch_retry_note
    first = paragraphs[0]
    existing = first.get("review_note")
    first["review_note"] = f"{existing} {note}" if existing else note


def _cancel_orphaned_batch(db: Session, job: Job) -> None:
    """The draft of a waiting job is gone (deleted): cancel its pending batch, best effort."""
    payload = job.payload if isinstance(job.payload, Mapping) else {}
    batch_id = payload.get("batch_id")
    if not isinstance(batch_id, str) or not batch_id:
        return
    try:
        provider = batch_provider(get_provider(get_settings()))
        if provider is not None:
            provider.cancel_batch(batch_id)
    except AIError:
        logger.warning("draft.batch_cancel_failed", extra={"job_id": str(job.id), "batch_id": batch_id})
    else:
        logger.info("draft.batch_canceled", extra={"job_id": str(job.id), "batch_id": batch_id})
    job.payload = {k: v for k, v in payload.items() if k != "batch_id"}


def _queue_batch_email(db: Session, draft: Draft, request: Mapping[str, Any] | None, outcome: str) -> None:
    """Queue the e-mail to the lawyer who started a batch draft (``ready`` or ``failed``); other drafts get
    none. In the caller's transaction, so it is sent only if the outcome is committed."""
    if request is None or request.get("kind") != "generate" or request.get(BATCH_KEY) is not True:
        return
    jobs.enqueue(
        db,
        firm_id=draft.firm_id,
        kind=DRAFT_EMAIL_JOB,
        payload={
            "draft_id": str(draft.id),
            "user_id": str(request.get("user_id") or draft.created_by_id),
            "outcome": outcome,
        },
        case_id=draft.case_id,
        max_attempts=DRAFT_EMAIL_JOB_ATTEMPTS,
    )


def run_generation(db: Session, job: Job) -> None:
    run = _start_run(db, job, "generate", "draft.generate")
    if run is None:
        _cancel_orphaned_batch(db, job)
        return
    if run.template is None or not run.specs:
        raise jobs.JobFailure("invalid_template", "the draft's template is missing or has no sections")
    draft = run.draft
    if draft.current_version_no > 0:
        # Already generated (e.g. a stale lock re-queued a finished job): just clear the request.
        _set_progress(draft, done=len(run.specs), total=len(run.specs), request=None, partial=None)
        draft.generation_state = "idle"
        return
    selection = _ensure_passages(run)
    total = len(run.specs)
    partial = _load_partial(run, fingerprint={"template_version": run.template.version})
    done_sections: dict[str, Any] = partial["sections"]
    taken = paragraph_ids(done_sections.values())
    # ``{{advocate.…}}``: the details of the user who asked for the draft (services/advocate_profile.py).
    advocate = advocate_profile.placeholder_mapping(db.get(User, run.user_id))
    values = placeholder_values(run.case, run.firm, language=run.fixed_language, advocate=advocate)
    template_name, template_purpose = _template_meta(run)
    analysis = analysis_context(db, run.case)
    prompt = load_prompt(run.prompt_id("draft_section"))
    nothing = NOTHING[run.prompt_labels]
    draft.template_version = run.template.version
    _persist_partial(run, done=len(done_sections), total=total, partial=partial)

    for index, spec in enumerate(run.specs):
        key = spec["key"]
        if key in done_sections:
            continue
        if spec["kind"] == "fixed":
            section = render_fixed_section(spec, values, taken, language=run.fixed_language)
        else:
            previous = [done_sections[s["key"]] for s in run.specs[:index] if s["key"] in done_sections]
            selection = run.selection_for([spec["title"], spec["instructions"][:FOCUS_INSTRUCTIONS_CHARS]])
            previous_view = previous_sections_view(previous)
            instruction = prompt.render(
                case_metadata=format_case_metadata(run.meta, labels=run.prompt_labels),
                template_name=template_name,
                template_objective=template_purpose,
                template_outline=template_outline(run.specs, key),
                section_title=spec["title"],
                section_instructions=spec["instructions"],
                lawyer_guidance=draft.instructions or nothing,
                analysis_results=analysis or nothing,
                previous_sections=previous_view or nothing,
                context_note=context_note(selection),
                **run.language_values(prompt.placeholders),
            )
            extras = {
                "mode": "generate",
                "template": run.template_extras(template_name),
                "section": {"key": key, "title": spec["title"], "instructions": spec["instructions"]},
                "lawyer_instructions": draft.instructions or "",
                "previous_sections": previous_view,
                "analysis": analysis,
                "firm_name": run.firm.name,
                **run.language_extras(),
            }
            try:
                result = _section_output(
                    run,
                    index=index,
                    key=key,
                    instruction=instruction,
                    selection=selection,
                    extras=extras,
                    partial=partial,
                    done=len(done_sections),
                    total=total,
                )
            except AIError as exc:
                if not _optional_failure(spec, exc):
                    _persist_partial(run, done=len(done_sections), total=total, partial=partial)
                    raise
                section = failed_optional_section(spec, exc.code, taken, language=run.output_language)
            else:
                selection = result.selection
                section = ai_section_from_output(
                    spec, result.output, selection, taken, language=run.output_language
                )
                if result.retried_directly:
                    _note_direct_retry(section, run.output_language)
            if selection.truncated:
                partial["truncated"] = True
        done_sections[key] = section
        _persist_partial(run, done=len(done_sections), total=total, partial=partial)

    base = run.base_selection or selection
    sections = [done_sections[s["key"]] for s in run.specs]
    generation: dict[str, Any] = {
        "model": run.model or run.provider.model,
        "prompt_version": prompt.ref,
        "template_version": run.template.version,
    }
    if run.output_language != "hu":
        generation["output_language"] = run.output_language  # the DOCX export reads it (design D18)
    if run.template.is_starter:
        generation["starter_template"] = True  # the export adds the "review by an advocate" notice
    content = build_content(
        sections,
        context={
            "included_passages": len(base.passages),
            "total_passages": base.total,
            "truncated": bool(base.truncated or partial.get("truncated")),
            "excluded_duplicates": base.excluded_duplicates,
        },
        generation=generation,
    )
    _store_version(
        db,
        draft,
        expected_current=0,
        content=content,
        source="ai_generate",
        feedback=None,
        usage_ids=run.usage_ids,
        created_by_id=draft.created_by_id,
        error=jobs.JobFailure("version_conflict", "the draft changed while it was being generated"),
        total=total,
    )
    _queue_batch_email(db, draft, run.request, "ready")
    db.commit()
    logger.info("draft generated", extra={"draft_id": str(draft.id), "sections": total})


def _current_section_view(section: Mapping[str, Any], selection: PassageSelection) -> dict[str, Any]:
    """The base section for the revise prompt: text, flags, verified sources mapped to this request's refs."""
    ref_by_chunk = {str(p.chunk_id): p.ref for p in selection.passages}
    paragraphs = []
    for paragraph in section.get("paragraphs", []):
        sources = []
        for source in paragraph.get("sources", []):
            if not isinstance(source, Mapping) or source.get("verified") is not True:
                continue
            ref = ref_by_chunk.get(str(source.get("chunk_id")))
            sources.append({"ref": ref, "quote": str(source.get("quote", ""))})
        paragraphs.append(
            {
                "text": str(paragraph.get("text", "")),
                "sources": sources,
                "needs_review": bool(paragraph.get("needs_review")),
                "review_note": paragraph.get("review_note"),
            }
        )
    return {"title": str(section.get("title", "")), "paragraphs": paragraphs}


def run_revision(db: Session, job: Job) -> None:
    run = _start_run(db, job, "revise", "draft.revise")
    if run is None:
        return
    draft = run.draft
    request = run.request
    base_no = request.get("base_version_no")
    if not isinstance(base_no, int) or draft.current_version_no != base_no:
        raise jobs.JobFailure("version_conflict", "the draft has a newer version than the revision request")
    base = get_version(db, draft, base_no)
    if base is None:
        raise jobs.JobFailure("version_conflict", "the base version no longer exists")
    feedback = str(request.get("feedback") or "")
    targets = [str(k) for k in request.get("section_keys") or []]
    base_content = copy.deepcopy(base.content or {})
    base_sections: list[dict[str, Any]] = [s for s in base_content.get("sections", []) if isinstance(s, dict)]
    run.adopt_language(content_language_of(base_content))
    selection = _ensure_passages(run)
    total = len(targets)
    partial = _load_partial(run, fingerprint={"base_version_no": base_no})
    revised: dict[str, Any] = partial["sections"]
    taken = paragraph_ids(base_sections) | paragraph_ids(revised.values())
    specs_by_key = {s["key"]: s for s in run.specs}
    outline_specs = [
        {"key": s.get("key"), "title": s.get("title"), "kind": s.get("kind")} for s in base_sections
    ]
    template_name, _ = _template_meta(run)
    prompt = load_prompt(run.prompt_id("draft_revise"))
    nothing = NOTHING[run.prompt_labels]
    _persist_partial(run, done=len(revised), total=total, partial=partial)

    for section in base_sections:
        key = str(section.get("key"))
        if key not in targets or key in revised:
            continue
        template_spec = specs_by_key.get(key, {})
        instructions = str(template_spec.get("instructions", ""))
        spec: dict[str, Any] = {
            "key": key,
            "title": str(section.get("title", key)),
            "kind": "ai",
            "instructions": instructions,
            "required": bool(template_spec.get("required", True)),
        }
        selection = run.selection_for([spec["title"], feedback, instructions[:FOCUS_INSTRUCTIONS_CHARS]])
        current = _current_section_view(section, selection)
        instruction = prompt.render(
            case_metadata=format_case_metadata(run.meta, labels=run.prompt_labels),
            template_name=template_name,
            template_outline=template_outline(outline_specs, key),
            section_title=str(spec["title"]),
            section_instructions=spec["instructions"] or nothing,
            current_section=current,
            feedback=feedback,
            context_note=context_note(selection),
            **run.language_values(prompt.placeholders),
        )
        extras = {
            "mode": "revise",
            "template": run.template_extras(template_name),
            "section": {"key": key, "title": spec["title"], "instructions": spec["instructions"]},
            "feedback": feedback,
            "current_section": current,
            "firm_name": run.firm.name,
            **run.language_extras(),
        }
        try:
            output = run.call(instruction=instruction, selection=selection, extras=extras)
        except AIError as exc:
            if not _optional_failure(spec, exc):
                _persist_partial(run, done=len(revised), total=total, partial=partial)
                raise
            new_section = failed_optional_section(spec, exc.code, taken, language=run.output_language)
        else:
            new_section = ai_section_from_output(
                spec,
                output,
                selection,
                taken,
                keep=section.get("paragraphs", []),
                language=run.output_language,
            )
        revised[key] = new_section
        _persist_partial(run, done=len(revised), total=total, partial=partial)

    sections = [revised.get(str(s.get("key")), s) for s in base_sections]
    base_context = base_content.get("context") if isinstance(base_content.get("context"), Mapping) else None
    context = {
        "included_passages": len(selection.passages),
        "total_passages": selection.total,
        "truncated": bool(selection.truncated or (base_context or {}).get("truncated")),
        "excluded_duplicates": selection.excluded_duplicates,
    }
    generation = dict(base_content.get("generation") or {})
    generation.update(model=run.model or run.provider.model, revise_prompt_version=prompt.ref)
    # The language this revision was written in (after a profile switch it can differ from the base's).
    if run.output_language != "hu":
        generation["output_language"] = run.output_language
    else:
        generation.pop("output_language", None)
    content = build_content(sections, context=context, generation=generation)
    _store_version(
        db,
        draft,
        expected_current=base_no,
        content=content,
        source="ai_revise",
        feedback=feedback or None,
        usage_ids=run.usage_ids,
        created_by_id=run.user_id,
        error=jobs.JobFailure("version_conflict", "the draft changed while it was being revised"),
        total=total,
    )
    db.commit()
    logger.info("draft revised", extra={"draft_id": str(draft.id), "sections": total})


def _mark_failed(db: Session, job: Job, exc: BaseException) -> None:
    """``on_failure`` hook (fresh session): mark the draft's generation failed, keep its pending request so an
    administrator can retry the job."""
    try:
        draft = _load_draft(db, job)
    except jobs.JobFailure:
        return
    if draft is None:
        return
    request = pending_request(draft)
    request_id = job.payload.get("request_id") if isinstance(job.payload, Mapping) else None
    if request is None or request.get("id") != request_id:
        return  # superseded by a newer request; leave the draft alone
    draft.generation_state = "failed"
    draft.generation_error_code = jobs.error_code(exc)
    draft.updated_at = utcnow()
    if job.kind == GENERATE_KIND:
        _queue_batch_email(db, draft, request, "failed")
    logger.warning(
        "draft generation failed",
        extra={"draft_id": str(draft.id), "kind": job.kind, "error_code": draft.generation_error_code},
    )


jobs.register_handler(GENERATE_KIND, on_failure=_mark_failed)(run_generation)
jobs.register_handler(REVISE_KIND, on_failure=_mark_failed)(run_revision)


__all__ = [
    "BATCH_KEY",
    "DEFAULT_MARKER_NOTE",
    "DRAFT_EMAIL_JOB",
    "DRAFT_TEXTS",
    "GENERATE_KIND",
    "LAWYER_FLAG_NOTE",
    "REVISE_KIND",
    "DraftTexts",
    "EditResult",
    "ai_section_from_output",
    "analysis_context",
    "apply_manual_edit",
    "build_content",
    "change_status",
    "clean_model_text",
    "compute_review",
    "content_language_of",
    "create_draft",
    "delete_draft",
    "draft_texts",
    "ensure_documents_ready",
    "ensure_not_final",
    "ensure_not_running",
    "forget_pinned_choices",
    "generation_mode",
    "get_version",
    "is_flagged",
    "merge_missing",
    "new_paragraph_id",
    "pending_request",
    "progress_counts",
    "ready_document_count",
    "render_fixed_section",
    "request_revision",
    "run_generation",
    "run_revision",
    "version_missing",
]
