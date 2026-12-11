"""Upload acceptance and the ``document.ingest`` background job.

:func:`accept_upload` (called by ``POST /api/cases/{id}/documents``) spools and validates the upload. It
encrypts the file into storage, then adds the ``Document`` row (status ``uploaded``), the ingestion job and
the audit event in one transaction. The job exists if and only if the document row commits. If the commit
fails, the blob is removed again.

:func:`handle_ingest_job` is registered for ``document.ingest``. It is idempotent: re-processing replaces the
document's pages and chunks. Steps:

1. mark the document ``processing`` (committed, so the UI can show it);
2. decrypt the blob and re-validate it (magic bytes against the MIME type, PDF/ZIP checks);
3. extract the pages (:mod:`.extract_pdf` with OCR, or :mod:`.extract_docx`) in the document's content
   language: its Tesseract models and low-confidence threshold, its page labels, and for Hindi the danda in
   OCR text (``extract_pdf.ocr_page_text``). During long OCR runs the job's ``locked_at`` is refreshed after
   every page and during every vision OCR call (:func:`verdictum.jobs.lock_heartbeat`), so the job is not
   considered stale;
4. replace ``DocumentPage`` / ``Chunk`` rows (chunks carry the content language) and set ``ready``,
   ``page_count``, ``ocr_used``, ``warnings``, ``language`` (the detected language) and ``processed_at``.

Content language: chosen at upload (the ``language`` field; default: the case language when the firm's
profile allows it for documents, else the firm default). Ingestion never changes it. When the detected
language or the script of the text disagrees with it, the document gets ``language_mismatch``; only
:func:`change_content_language` (``PATCH /api/documents/{id}``, an explicit and audited user action)
changes it and processes the document again.

Errors:

* Permanent problems become :class:`~verdictum.jobs.JobFailure` with a code: ``pdf_encrypted``,
  ``pdf_unreadable``, ``docx_unreadable``, ``too_many_pages``, ``file_missing``, ``file_corrupted``,
  ``unsupported_file_type``, ``archive_suspicious``, ``macro_not_allowed``, …
* Storage I/O errors are retryable (``storage_unavailable``).
* When the job finally fails, :func:`mark_document_failed` sets ``status=failed`` and ``error_code``. The code
  never contains a stack trace or document text.
"""

from __future__ import annotations

import logging
import time
import uuid
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import IO, Final, Protocol

from sqlalchemy import delete, select, update
from sqlalchemy.exc import DBAPIError, OperationalError
from sqlalchemy.orm import Session
from starlette.requests import Request

from verdictum import jobs
from verdictum.ai import model_choice
from verdictum.ai.provider import AIError, LLMProvider, get_provider
from verdictum.config import Settings, get_settings
from verdictum.errors import AppError, conflict, validation_failed
from verdictum.languages import (
    LOW_CONFIDENCE_THRESHOLDS,
    SCRIPT_OF,
    VISION_LANGUAGE_HINTS,
    ContentLanguage,
    ProfileSpec,
    Script,
    is_content_language,
    profile_spec,
)
from verdictum.models import Case, Chunk, Document, DocumentPage, Firm, Job, User
from verdictum.security.crypto import DecryptionError
from verdictum.services import audit
from verdictum.services.ingestion import (
    EN_MARKERS,
    HU_MARKERS,
    INGESTION_WARNINGS,
    WARNING_DUPLICATE,
    WARNING_LANGUAGE_MISMATCH,
    WARNING_NO_TEXT,
    IngestionError,
    unique,
)
from verdictum.services.ingestion.chunking import chunk_page
from verdictum.services.ingestion.extract_docx import extract_docx
from verdictum.services.ingestion.extract_pdf import ExtractedPage, ExtractionResult, extract_pdf
from verdictum.services.ingestion.ocr import (
    DEFAULT_LANGUAGES,
    PageOcr,
    VisionFn,
    resolve_ocr_cross_check,
    resolve_ocr_languages,
)
from verdictum.services.ingestion.validate import (
    check_extension,
    detect_kind,
    inspect_docx,
    inspect_pdf,
    sanitize_filename,
    spool_upload,
    unsupported_file_type,
    validate_upload,
)
from verdictum.services.storage import BlobNotFoundError, StorageBackend, StorageError, get_storage
from verdictum.services.usage import check_budget, record_failure, record_usage
from verdictum.text.lexicon import HI_MARKERS, MR_MARKERS
from verdictum.text.scripts import WORD_RE, devanagari_share, dominant_script, script_counts
from verdictum.timeutils import utcnow

logger = logging.getLogger("verdictum.ingestion")

INGEST_JOB_KIND = "document.ingest"
HEARTBEAT_INTERVAL_S = 60.0
# A document's language can be changed (and the document processed again) only in these states.
REPROCESSABLE_STATUSES: Final[tuple[str, ...]] = ("ready", "failed")


class ProviderFactory(Protocol):
    """Builds the vision OCR provider (:func:`verdictum.ai.provider.get_provider` outside tests)."""

    def __call__(self, settings: Settings, *, model: str | None = None) -> LLMProvider: ...


# Language detection (D10): the first pages, each cut to a prefix, are enough and keep it cheap.
DETECTION_MAX_PAGES = 20
DETECTION_MAX_CHARS = 20_000
DETECTION_MIN_MARKERS = 5  # fewer function-word hits: no detected language
DEVANAGARI_DETECTION_SHARE = 0.5  # at least this share of Devanagari letters: Hindi or Marathi
# Hindi versus Marathi share one script: a mismatch warning needs strong evidence.
HI_MR_MISMATCH_MIN_MARKERS = 10
HI_MR_MISMATCH_RATIO = 2.0
# A cross-script mismatch is not raised while the chosen language's own script still makes up this share
# of the letters: bilingual Indian forms (the Marathi/English bank memo) are legitimately either language.
MIXED_SCRIPT_MIN_SHARE = 0.2


# --------------------------------------------------------------------------- upload
def delete_blob(storage: StorageBackend, firm_id: uuid.UUID, storage_key: str) -> None:
    """Best-effort blob removal (logged, never raised): used after DB rows are gone or never committed."""
    try:
        storage.delete(firm_id, storage_key)
    except (StorageError, OSError):
        logger.error("blob deletion failed", extra={"firm_id": str(firm_id), "storage_key": storage_key})


def _firm_profile(db: Session, firm_id: uuid.UUID) -> tuple[Firm | None, ProfileSpec]:
    firm = db.get(Firm, firm_id)
    return firm, profile_spec(firm.legal_profile if firm is not None else None)


def _invalid_language(field: str) -> AppError:
    return validation_failed({field: ["invalid_language"]})


def upload_language(db: Session, case: Case, content_language: str | None) -> ContentLanguage:
    """The content language of a new document of ``case``.

    ``content_language`` (the upload field ``language``) must be a document language of the firm's profile,
    else 422 ``invalid_language``. Without it: the case language when the profile allows it for documents,
    else the firm default (else the profile default).
    """
    firm, spec = _firm_profile(db, case.firm_id)
    if content_language is not None:
        if not is_content_language(content_language) or content_language not in spec.document_languages:
            raise _invalid_language("language")
        return content_language
    candidates = (case.content_language, firm.default_content_language if firm is not None else None)
    for candidate in candidates:
        if is_content_language(candidate) and candidate in spec.document_languages:
            return candidate
    return spec.default_content_language


def _register_document(
    db: Session,
    *,
    case: Case,
    actor: User,
    document_id: uuid.UUID,
    filename: str,
    mime_type: str,
    size: int,
    digest: str,
    storage_key: str,
    warnings: list[str],
    page_count: int,
    duplicate_of: uuid.UUID | None,
    request: Request | None,
    content_language: ContentLanguage,
) -> Document:
    """Document row + ingestion job + audit event, committed together."""
    now = utcnow()
    document = Document(
        id=document_id,
        firm_id=case.firm_id,
        case_id=case.id,
        filename=filename,
        mime_type=mime_type,
        size_bytes=size,
        sha256=digest,
        storage_key=storage_key,
        status="uploaded",
        error_code=None,
        warnings=warnings,
        page_count=page_count,
        ocr_used=False,
        content_language=content_language,
        uploaded_by_id=actor.id,
        created_at=now,
    )
    db.add(document)
    jobs.enqueue(
        db,
        firm_id=case.firm_id,
        kind=INGEST_JOB_KIND,
        payload={"document_id": str(document_id)},
        case_id=case.id,
    )
    case.updated_at = now
    audit.record(
        db,
        action="document.uploaded",
        actor=actor,
        firm_id=case.firm_id,
        target_type="document",
        target_id=document_id,
        case_id=case.id,
        request=request,
        details={
            "filename": filename,
            "mime_type": mime_type,
            "size_bytes": size,
            "sha256": digest,
            "duplicate_of": str(duplicate_of) if duplicate_of is not None else None,
            "content_language": content_language,
        },
    )
    db.commit()
    return document


def accept_upload(
    db: Session,
    *,
    case: Case,
    actor: User,
    source: IO[bytes],
    raw_filename: str | None,
    settings: Settings,
    request: Request | None = None,
    storage: StorageBackend | None = None,
    content_language: str | None = None,
) -> Document:
    """Validate, encrypt and register an upload, then enqueue its ingestion. Commits.

    ``content_language`` is the document language chosen at upload (``None``: the default of
    :func:`upload_language`). Raises AppError on rejection.
    """
    filename = sanitize_filename(raw_filename)
    if not filename:
        raise unsupported_file_type("filename")
    check_extension(filename)  # cheap rejection before copying the body
    language = upload_language(db, case, content_language)
    store = storage or get_storage(settings)
    spooled = spool_upload(source, max_bytes=settings.max_upload_bytes)
    try:
        info = validate_upload(spooled.file, filename, max_pages=settings.max_pages)
        duplicate_of = db.scalar(
            select(Document.id)
            .where(
                Document.firm_id == case.firm_id,
                Document.case_id == case.id,
                Document.sha256 == spooled.sha256,
            )
            .limit(1)
        )
        document_id = uuid.uuid4()
        spooled.file.seek(0)
        storage_key = store.put(case.firm_id, document_id, spooled.file)
        size, digest = spooled.size, spooled.sha256
    finally:
        spooled.close()

    warnings = list(info.warnings)
    if duplicate_of is not None:
        warnings.append(WARNING_DUPLICATE)
    try:
        document = _register_document(
            db,
            case=case,
            actor=actor,
            document_id=document_id,
            filename=filename,
            mime_type=info.mime_type,
            size=size,
            digest=digest,
            storage_key=storage_key,
            warnings=unique(warnings),
            page_count=info.page_count or 0,
            duplicate_of=duplicate_of,
            request=request,
            content_language=language,
        )
    except BaseException:
        db.rollback()
        delete_blob(store, case.firm_id, storage_key)  # nothing references the blob any more
        raise
    logger.info(
        "document uploaded",
        extra={
            "document_id": str(document_id),
            "case_id": str(case.id),
            "size_bytes": size,
            "content_language": language,
        },
    )
    return document


def _drop_pending_ingest_jobs(db: Session, document: Document) -> int:
    """Delete the queued and failed ``document.ingest`` jobs of ``document`` (not committed).

    Returns how many were deleted. Used when a document is deleted and when its language changes.
    """
    pending = db.scalars(
        select(Job).where(
            Job.firm_id == document.firm_id,
            Job.case_id == document.case_id,
            Job.kind == INGEST_JOB_KIND,
            Job.status.in_(("queued", "failed")),
        )
    )
    dropped = 0
    for job in pending:
        if (job.payload or {}).get("document_id") == str(document.id):
            db.delete(job)
            dropped += 1
    return dropped


def delete_document(db: Session, *, document: Document, actor: User, request: Request | None = None) -> str:
    """Delete a document's rows (chunks, pages, pending ingest jobs, the document) and audit it.

    Not committed. Returns the storage key: remove the blob with :func:`delete_blob` AFTER committing.
    """
    db.execute(
        delete(Chunk)
        .where(Chunk.document_id == document.id, Chunk.firm_id == document.firm_id)
        .execution_options(synchronize_session=False)
    )
    db.execute(
        delete(DocumentPage)
        .where(DocumentPage.document_id == document.id, DocumentPage.firm_id == document.firm_id)
        .execution_options(synchronize_session=False)
    )
    _drop_pending_ingest_jobs(db, document)
    audit.record(
        db,
        action="document.deleted",
        actor=actor,
        firm_id=document.firm_id,
        target_type="document",
        target_id=document.id,
        case_id=document.case_id,
        request=request,
        details={"filename": document.filename, "sha256": document.sha256},
    )
    storage_key = document.storage_key
    db.delete(document)
    return storage_key


def _document_busy() -> AppError:
    return conflict("conflict", "The document is being processed")


def change_content_language(
    db: Session,
    *,
    document: Document,
    actor: User,
    content_language: str,
    request: Request | None = None,
) -> bool:
    """Set ``document``'s content language and process it again (``PATCH /api/documents/{id}``).

    Not committed. Returns ``False`` for the stored language (nothing is written). Otherwise one conditional
    ``UPDATE`` moves the document from ``ready``/``failed`` to ``uploaded``; when it matches no row (a
    concurrent request or the worker got there first) the result is 409 ``conflict``, so a double click
    enqueues one job. The same ``UPDATE`` drops the warnings of the previous processing run
    (``INGESTION_WARNINGS``, such as ``language_mismatch`` against the old language), which the new run sets
    again; the upload warnings ``duplicate_document`` and ``pdf_active_content`` stay. The document's queued
    and failed ingest jobs are dropped, one new ``document.ingest`` job is enqueued and the change is audited
    (``document.language_changed {from, to}``). Raises 409 while the document is uploaded or processing, and
    422 ``invalid_language`` for a language the firm's profile does not allow.
    """
    if document.status not in REPROCESSABLE_STATUSES:
        raise _document_busy()
    previous = document.content_language
    if content_language == previous:
        return False
    _, spec = _firm_profile(db, document.firm_id)
    if not is_content_language(content_language) or content_language not in spec.document_languages:
        raise _invalid_language("content_language")
    # Only the worker writes warnings, never while the document is ready or failed (the UPDATE's condition).
    upload_warnings = [w for w in (document.warnings or []) if w not in INGESTION_WARNINGS]
    result = db.execute(
        update(Document)
        .where(
            Document.id == document.id,
            Document.firm_id == document.firm_id,
            Document.status.in_(REPROCESSABLE_STATUSES),
        )
        .values(
            content_language=content_language,
            status="uploaded",
            error_code=None,
            warnings=upload_warnings,
        )
        .execution_options(synchronize_session=False)
    )
    if int(getattr(result, "rowcount", 0) or 0) == 0:
        raise _document_busy()
    _drop_pending_ingest_jobs(db, document)
    jobs.enqueue(
        db,
        firm_id=document.firm_id,
        kind=INGEST_JOB_KIND,
        payload={"document_id": str(document.id)},
        case_id=document.case_id,
    )
    audit.record(
        db,
        action="document.language_changed",
        actor=actor,
        firm_id=document.firm_id,
        target_type="document",
        target_id=document.id,
        case_id=document.case_id,
        request=request,
        details={"filename": document.filename, "from": previous, "to": content_language},
    )
    db.expire(document, ["content_language", "status", "error_code", "warnings"])
    logger.info(
        "document language changed",
        extra={"document_id": str(document.id), "previous": previous, "content_language": content_language},
    )
    return True


# --------------------------------------------------------------------------- job helpers
def _payload_document_id(job: Job) -> uuid.UUID:
    raw = (job.payload or {}).get("document_id")
    try:
        return uuid.UUID(str(raw))
    except (TypeError, ValueError, AttributeError):
        raise jobs.JobFailure("invalid_payload", "document_id is missing or invalid") from None


def _load_document(db: Session, firm_id: uuid.UUID, document_id: uuid.UUID) -> Document | None:
    return db.scalar(select(Document).where(Document.id == document_id, Document.firm_id == firm_id))


def _load_blob(storage: StorageBackend, document: Document) -> bytes:
    try:
        return storage.get(document.firm_id, document.id, document.storage_key)
    except BlobNotFoundError:
        raise jobs.JobFailure("file_missing", "the stored file is missing") from None
    except DecryptionError:
        raise jobs.JobFailure("file_corrupted", "the stored file failed integrity verification") from None
    except StorageError:
        raise jobs.JobFailure("file_missing", "invalid storage reference") from None
    except OSError:
        raise jobs.RetryableJobError(
            "storage is temporarily unavailable", code="storage_unavailable"
        ) from None


@dataclass(frozen=True)
class LanguageEvidence:
    """Function-word hits and script statistics of a document's first pages (see :func:`detect_language`)."""

    hungarian: int
    english: int
    hindi: int
    marathi: int
    latin_share: float  # Latin letters / all letters
    devanagari_share: float  # Devanagari letters / all letters
    dominant_script: Script | None  # None below 200 Latin + Devanagari letters

    @property
    def detected(self) -> ContentLanguage | None:
        """The detected language, or ``None`` when there are fewer than 5 marker hits.

        Text with at least half Devanagari letters is Hindi or Marathi (the more frequent markers); any other
        text is Hungarian or English, exactly as before content languages existed.
        """
        if self.devanagari_share >= DEVANAGARI_DETECTION_SHARE:
            if self.hindi + self.marathi < DETECTION_MIN_MARKERS:
                return None
            return "mr" if self.marathi > self.hindi else "hi"
        if self.hungarian + self.english < DETECTION_MIN_MARKERS:
            return None
        return "hu" if self.hungarian >= self.english else "en"

    def share_of(self, script: Script) -> float:
        return self.devanagari_share if script == "deva" else self.latin_share


def language_evidence(pages: Sequence[ExtractedPage]) -> LanguageEvidence:
    """Count the detection markers and letters on the first pages of an extraction result."""
    sample = "\n".join(page.text[:DETECTION_MAX_CHARS] for page in pages[:DETECTION_MAX_PAGES])
    hungarian = english = hindi = marathi = 0
    for token in WORD_RE.findall(sample.casefold()):
        if token in HU_MARKERS:
            hungarian += 1
        elif token in EN_MARKERS:
            english += 1
        elif token in HI_MARKERS:
            hindi += 1
        elif token in MR_MARKERS:
            marathi += 1
    latin, _ = script_counts(sample)
    letters = sum(1 for ch in sample if ch.isalpha())
    return LanguageEvidence(
        hungarian=hungarian,
        english=english,
        hindi=hindi,
        marathi=marathi,
        latin_share=latin / letters if letters else 0.0,
        devanagari_share=devanagari_share(sample),
        dominant_script=dominant_script(sample),
    )


def detect_language(pages: Sequence[ExtractedPage]) -> ContentLanguage | None:
    """``hu`` / ``en`` / ``hi`` / ``mr`` from function-word counts on the first pages (``None``: unsure)."""
    return language_evidence(pages).detected


def language_mismatch(evidence: LanguageEvidence, content_language: ContentLanguage) -> bool:
    """Does the text contradict the chosen ``content_language``? (Only a warning; nothing is switched.)

    * Another script: the dominant script (at least 200 letters) or the detected language's script is not
      the chosen language's script, unless that script still has :data:`MIXED_SCRIPT_MIN_SHARE` of the
      letters (bilingual documents).
    * Same script, Hungarian versus English: the detected language differs (today's markers).
    * Same script, Hindi versus Marathi: only with strong evidence (at least 10 marker hits, 2:1).
    """
    script = SCRIPT_OF[content_language]
    detected = evidence.detected
    other_script = (evidence.dominant_script is not None and evidence.dominant_script != script) or (
        detected is not None and SCRIPT_OF[detected] != script
    )
    if other_script:
        return evidence.share_of(script) < MIXED_SCRIPT_MIN_SHARE
    if detected is None or detected == content_language:
        return False
    if script == "latin":
        return True
    hits = {"hi": evidence.hindi, "mr": evidence.marathi}
    found, other = hits[detected], hits["mr" if detected == "hi" else "hi"]
    return found + other >= HI_MR_MISMATCH_MIN_MARKERS and found >= HI_MR_MISMATCH_RATIO * other


def _content_language(document: Document) -> ContentLanguage:
    value = document.content_language
    return value if is_content_language(value) else "hu"


def _vision_transcriber(
    db: Session,
    document: Document,
    settings: Settings,
    provider_factory: ProviderFactory,
    *,
    job: Job | None = None,
) -> VisionFn | None:
    """Vision OCR callback (records AI usage), or ``None`` when the fallback is off.

    It is on only when the deployment switch (``VERDICTUM_OCR_VISION_FALLBACK``) **and** the firm's switch
    (``firms.ocr_vision_fallback``) are on, whatever the provider: the demo provider simulates the call
    (:mod:`verdictum.ai.demo.vision`, FU-30) behind the same switches, the same budget check and the same
    trigger, and its usage row costs $0. The language hint is the Tesseract string for Hungarian documents
    (``hun+eng``, today's prompt) and a readable language name for the other languages; the provider also gets
    the content language (it picks the prompt, or the demo text). Model and effort are the firm's ``ocr``
    feature choice (:mod:`verdictum.ai.model_choice`), resolved once per document. The lock of ``job`` (the
    ingestion job, when there is one) is kept fresh during each call (:func:`verdictum.jobs.lock_heartbeat`),
    which can outlast the stale-lock window (FU-19).
    """
    if not settings.ocr_vision_fallback:
        return None
    firm = db.get(Firm, document.firm_id)
    if firm is None or not firm.ocr_vision_fallback:
        return None
    content_language = _content_language(document)
    hint = (
        VISION_LANGUAGE_HINTS[content_language]
        or resolve_ocr_languages(settings, content_language)
        or DEFAULT_LANGUAGES
    )
    choice = model_choice.resolve(settings, firm.ai_model_settings, "ocr")
    cached: list[LLMProvider] = []

    def transcribe(png: bytes) -> str | None:
        try:
            check_budget(db, firm)
        except AppError:
            logger.warning("AI budget exhausted; vision OCR skipped", extra={"document_id": str(document.id)})
            return None
        try:
            provider = cached[0] if cached else provider_factory(settings, model=choice.model)
        except AIError as exc:
            logger.warning("vision OCR provider unavailable", extra={"error_code": exc.code})
            return None
        if not cached:
            cached.append(provider)
        try:
            with jobs.lock_heartbeat(db, job):
                text, usage = provider.transcribe_page_image(
                    png_bytes=png,
                    language_hint=hint,
                    effort=choice.effort,
                    content_language=content_language,
                )
        except AIError as exc:
            record_failure(
                db,
                firm_id=document.firm_id,
                user_id=document.uploaded_by_id,
                case_id=document.case_id,
                purpose="ocr.vision",
                error=exc,
                provider=provider.name,
                model=provider.model,
            )
            db.commit()
            logger.warning(
                "vision OCR failed", extra={"document_id": str(document.id), "error_code": exc.code}
            )
            return None
        record_usage(
            db,
            firm_id=document.firm_id,
            user_id=document.uploaded_by_id,
            case_id=document.case_id,
            purpose="ocr.vision",
            usage=usage,
            status="ok",
        )
        db.commit()  # usage is billed even if a later page fails the job
        return text

    return transcribe


def make_heartbeat(db: Session, job: Job, *, interval_s: float = HEARTBEAT_INTERVAL_S) -> Callable[[], None]:
    """Refresh ``job.locked_at`` at most every ``interval_s`` so a long OCR run is not re-queued as stale."""
    last = time.monotonic()

    def beat() -> None:
        nonlocal last
        now = time.monotonic()
        if now - last < interval_s:
            return
        last = now
        job.locked_at = utcnow()
        db.commit()

    return beat


def _revalidate(data: bytes, document: Document, settings: Settings) -> str:
    try:
        kind = detect_kind(data, document.mime_type)
        if kind == "pdf":
            page_count, _ = inspect_pdf(data)
            if page_count > settings.max_pages:
                raise jobs.JobFailure("too_many_pages", f"{page_count} pages (maximum {settings.max_pages})")
        else:
            inspect_docx(data)
    except AppError as exc:
        raise jobs.JobFailure(exc.code, "the stored file failed validation") from None
    return kind


def replace_pages(db: Session, document: Document, result: ExtractionResult) -> int:
    """Replace the document's pages and chunks with ``result`` (idempotent). Returns the chunk count.

    Every chunk gets the document's content language (``chunks.language``, used by search).
    """
    db.execute(
        delete(Chunk)
        .where(Chunk.document_id == document.id, Chunk.firm_id == document.firm_id)
        .execution_options(synchronize_session=False)
    )
    db.execute(
        delete(DocumentPage)
        .where(DocumentPage.document_id == document.id, DocumentPage.firm_id == document.firm_id)
        .execution_options(synchronize_session=False)
    )
    db.expire(document, ["pages"])
    pages: list[tuple[DocumentPage, ExtractedPage]] = []
    for extracted in result.pages:
        row = DocumentPage(
            id=uuid.uuid4(),
            firm_id=document.firm_id,
            document_id=document.id,
            page_no=extracted.page_no,
            label=extracted.label,
            text=extracted.text,
            method=extracted.method,
            ocr_confidence=extracted.ocr_confidence,
        )
        db.add(row)
        pages.append((row, extracted))
    db.flush()  # pages before chunks (chunks reference page ids)
    language = _content_language(document)
    chunk_index = 0
    for row, extracted in pages:
        for span in chunk_page(extracted.text):
            db.add(
                Chunk(
                    id=uuid.uuid4(),
                    firm_id=document.firm_id,
                    case_id=document.case_id,
                    document_id=document.id,
                    page_id=row.id,
                    page_no=row.page_no,
                    chunk_index=chunk_index,
                    text=span.text,
                    char_start=span.char_start,
                    char_end=span.char_end,
                    token_estimate=span.token_estimate,
                    language=language,
                )
            )
            chunk_index += 1
    db.flush()
    return chunk_index


def process_document(
    db: Session,
    *,
    firm_id: uuid.UUID,
    document_id: uuid.UUID,
    settings: Settings | None = None,
    storage: StorageBackend | None = None,
    provider_factory: ProviderFactory | None = None,
    heartbeat: Callable[[], None] | None = None,
    job: Job | None = None,
) -> Document | None:
    """Ingest one document (see module docstring). Returns ``None`` if the document no longer exists.

    ``heartbeat`` is called after every PDF page; ``job`` (the ingestion job) gets its lock kept fresh during
    each vision OCR call. Leaves the final changes flushed but not committed (the job runner commits).
    """
    settings = settings or get_settings()
    document = _load_document(db, firm_id, document_id)
    if document is None:
        logger.info("document to ingest no longer exists", extra={"document_id": str(document_id)})
        return None
    document.status = "processing"
    document.error_code = None
    db.commit()

    data = _load_blob(storage or get_storage(settings), document)
    kind = _revalidate(data, document, settings)
    content_language = _content_language(document)
    ocr = PageOcr(
        settings,
        vision=_vision_transcriber(db, document, settings, provider_factory or get_provider, job=job),
        languages=resolve_ocr_languages(settings, content_language),
        threshold=LOW_CONFIDENCE_THRESHOLDS[content_language],
        cross_check=resolve_ocr_cross_check(settings, content_language),
    )
    try:
        if kind == "pdf":
            result = extract_pdf(
                data,
                max_pages=settings.max_pages,
                ocr=ocr,
                progress=(lambda _page_no: heartbeat()) if heartbeat is not None else None,
                language=content_language,
            )
        else:
            result = extract_docx(data, max_blocks=settings.max_pages)
    except IngestionError as exc:
        raise jobs.JobFailure(exc.code, str(exc)) from None
    del data

    chunk_count = replace_pages(db, document, result)
    warnings = [w for w in (document.warnings or []) if w not in INGESTION_WARNINGS]
    warnings.extend(result.warnings)
    if not any(page.text.strip() for page in result.pages):
        warnings.append(WARNING_NO_TEXT)
    evidence = language_evidence(result.pages)
    if language_mismatch(evidence, content_language):
        warnings.append(WARNING_LANGUAGE_MISMATCH)
    document.warnings = unique(warnings)
    document.page_count = len(result.pages)
    document.ocr_used = result.ocr_used
    document.language = evidence.detected
    document.status = "ready"
    document.error_code = None
    document.processed_at = utcnow()
    db.flush()
    logger.info(
        "document ingested",
        extra={
            "document_id": str(document.id),
            "pages": document.page_count,
            "chunks": chunk_count,
            "ocr_used": document.ocr_used,
            "warnings": document.warnings,
            "content_language": content_language,
            "detected_language": document.language,
        },
    )
    return document


def mark_document_failed(db: Session, job: Job, exc: BaseException) -> None:
    """``on_failure`` hook: the job failed permanently, so mark the document failed with a code."""
    try:
        document_id = _payload_document_id(job)
    except jobs.JobFailure:
        return
    document = _load_document(db, job.firm_id, document_id)
    if document is None:
        return
    document.status = "failed"
    document.error_code = jobs.error_code(exc)
    logger.warning(
        "document ingestion failed",
        extra={"document_id": str(document_id), "error_code": document.error_code},
    )


@jobs.register_handler(INGEST_JOB_KIND, on_failure=mark_document_failed)
def handle_ingest_job(db: Session, job: Job) -> None:
    """``document.ingest {document_id}`` handler.

    Transient database failures (lost connection, lock timeout) are retried with backoff instead of failing
    the document permanently.
    """
    try:
        process_document(
            db,
            firm_id=job.firm_id,
            document_id=_payload_document_id(job),
            heartbeat=make_heartbeat(db, job),
            job=job,
        )
    except DBAPIError as exc:  # OperationalError is a DBAPIError subclass
        if not (isinstance(exc, OperationalError) or exc.connection_invalidated):
            raise
        raise jobs.RetryableJobError(
            "the database is temporarily unavailable", code="database_unavailable"
        ) from None


__all__ = [
    "INGEST_JOB_KIND",
    "REPROCESSABLE_STATUSES",
    "LanguageEvidence",
    "accept_upload",
    "change_content_language",
    "delete_blob",
    "delete_document",
    "detect_language",
    "handle_ingest_job",
    "language_evidence",
    "language_mismatch",
    "make_heartbeat",
    "mark_document_failed",
    "process_document",
    "replace_pages",
    "upload_language",
]
