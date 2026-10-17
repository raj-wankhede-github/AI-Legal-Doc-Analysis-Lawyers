"""Upload acceptance and the ``document.ingest`` background job.

:func:`accept_upload` (called by ``POST /api/cases/{id}/documents``) spools and validates the upload. It
encrypts the file into storage, then adds the ``Document`` row (status ``uploaded``), the ingestion job and
the audit event in one transaction. The job exists if and only if the document row commits. If the commit
fails, the blob is removed again.

:func:`handle_ingest_job` is registered for ``document.ingest``. It is idempotent: re-processing replaces the
document's pages and chunks. Steps:

1. mark the document ``processing`` (committed, so the UI can show it);
2. decrypt the blob and re-validate it (magic bytes against the MIME type, PDF/ZIP checks);
3. extract the pages (:mod:`.extract_pdf` with OCR, or :mod:`.extract_docx`). During long OCR runs the job's
   ``locked_at`` is refreshed, so the job is not considered stale;
4. replace ``DocumentPage`` / ``Chunk`` rows and set ``ready``, ``page_count``, ``ocr_used``, ``warnings``,
   ``language`` and ``processed_at``.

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
import re
import time
import uuid
from collections.abc import Callable, Sequence
from typing import IO

from sqlalchemy import delete, select
from sqlalchemy.exc import DBAPIError, OperationalError
from sqlalchemy.orm import Session
from starlette.requests import Request

from verdictum import jobs
from verdictum.ai.provider import AIError, LLMProvider, get_provider
from verdictum.config import Settings, get_settings
from verdictum.errors import AppError
from verdictum.models import Case, Chunk, Document, DocumentPage, Firm, Job, User
from verdictum.security.crypto import DecryptionError
from verdictum.services import audit
from verdictum.services.ingestion import (
    INGESTION_WARNINGS,
    WARNING_DUPLICATE,
    WARNING_NO_TEXT,
    IngestionError,
    unique,
)
from verdictum.services.ingestion.chunking import chunk_page
from verdictum.services.ingestion.extract_docx import extract_docx
from verdictum.services.ingestion.extract_pdf import ExtractedPage, ExtractionResult, extract_pdf
from verdictum.services.ingestion.ocr import PageOcr, VisionFn, ocr_languages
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
from verdictum.timeutils import utcnow

logger = logging.getLogger("verdictum.ingestion")

INGEST_JOB_KIND = "document.ingest"
HEARTBEAT_INTERVAL_S = 60.0

ProviderFactory = Callable[[Settings], LLMProvider]

_WORD_RE = re.compile(r"\w+")
_HU_MARKERS = frozenset(
    {"a", "az", "és", "hogy", "nem", "egy", "szerint", "valamint", "továbbá", "által", "illetve", "amely",
     "pedig", "vagy", "részére", "kell", "napján", "felek", "számú", "alapján"}
)  # fmt: skip
_EN_MARKERS = frozenset(
    {"the", "and", "of", "to", "in", "is", "that", "for", "with", "by", "this", "shall", "be", "are", "on"}
)  # fmt: skip


# --------------------------------------------------------------------------- upload
def delete_blob(storage: StorageBackend, firm_id: uuid.UUID, storage_key: str) -> None:
    """Best-effort blob removal (logged, never raised): used after DB rows are gone or never committed."""
    try:
        storage.delete(firm_id, storage_key)
    except (StorageError, OSError):
        logger.error("blob deletion failed", extra={"firm_id": str(firm_id), "storage_key": storage_key})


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
) -> Document:
    """Validate, encrypt and register an upload, then enqueue its ingestion. Commits.

    Raises AppError on rejection.
    """
    filename = sanitize_filename(raw_filename)
    if not filename:
        raise unsupported_file_type("filename")
    check_extension(filename)  # cheap rejection before copying the body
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
        )
    except BaseException:
        db.rollback()
        delete_blob(store, case.firm_id, storage_key)  # nothing references the blob any more
        raise
    logger.info(
        "document uploaded",
        extra={"document_id": str(document_id), "case_id": str(case.id), "size_bytes": size},
    )
    return document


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
    pending = db.scalars(
        select(Job).where(
            Job.firm_id == document.firm_id,
            Job.case_id == document.case_id,
            Job.kind == INGEST_JOB_KIND,
            Job.status.in_(("queued", "failed")),
        )
    )
    for job in pending:
        if (job.payload or {}).get("document_id") == str(document.id):
            db.delete(job)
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


def detect_language(pages: Sequence[ExtractedPage]) -> str | None:
    """``"hu"`` / ``"en"`` from function-word counts on the first pages (``None``: too little text)."""
    hungarian = english = 0
    for page in pages[:20]:
        for token in _WORD_RE.findall(page.text[:20_000].casefold()):
            if token in _HU_MARKERS:
                hungarian += 1
            elif token in _EN_MARKERS:
                english += 1
    if hungarian + english < 5:
        return None
    return "hu" if hungarian >= english else "en"


def _vision_transcriber(
    db: Session, document: Document, settings: Settings, provider_factory: ProviderFactory
) -> VisionFn | None:
    """Vision OCR callback (records AI usage), or ``None`` when the fallback is disabled or in demo mode."""
    if not settings.ocr_vision_fallback or settings.llm_provider == "demo":
        return None
    languages = ocr_languages(settings)
    cached: list[LLMProvider] = []

    def transcribe(png: bytes) -> str | None:
        firm = db.get(Firm, document.firm_id)
        if firm is not None:
            try:
                check_budget(db, firm)
            except AppError:
                logger.warning(
                    "AI budget exhausted; vision OCR skipped", extra={"document_id": str(document.id)}
                )
                return None
        try:
            provider = cached[0] if cached else provider_factory(settings)
        except AIError as exc:
            logger.warning("vision OCR provider unavailable", extra={"error_code": exc.code})
            return None
        if not cached:
            cached.append(provider)
        if provider.name == "demo":
            return None
        try:
            text, usage = provider.transcribe_page_image(png_bytes=png, language_hint=languages)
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
    """Replace the document's pages and chunks with ``result`` (idempotent). Returns the chunk count."""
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
) -> Document | None:
    """Ingest one document (see module docstring). Returns ``None`` if the document no longer exists.

    Leaves the final changes flushed but not committed (the job runner commits).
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
    ocr = PageOcr(
        settings, vision=_vision_transcriber(db, document, settings, provider_factory or get_provider)
    )
    try:
        if kind == "pdf":
            result = extract_pdf(
                data,
                max_pages=settings.max_pages,
                ocr=ocr,
                progress=(lambda _page_no: heartbeat()) if heartbeat is not None else None,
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
    document.warnings = unique(warnings)
    document.page_count = len(result.pages)
    document.ocr_used = result.ocr_used
    document.language = detect_language(result.pages)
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
        )
    except DBAPIError as exc:  # OperationalError is a DBAPIError subclass
        if not (isinstance(exc, OperationalError) or exc.connection_invalidated):
            raise
        raise jobs.RetryableJobError(
            "the database is temporarily unavailable", code="database_unavailable"
        ) from None


__all__ = [
    "INGEST_JOB_KIND",
    "accept_upload",
    "delete_blob",
    "delete_document",
    "detect_language",
    "handle_ingest_job",
    "make_heartbeat",
    "mark_document_failed",
    "process_document",
    "replace_pages",
]
