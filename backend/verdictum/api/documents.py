"""Documents, pages, chunks and search API (spec §5 "Documents & search").

All content endpoints require case membership (firm admins without membership get 404 like everybody else):

* viewer: list/read documents, pages, chunks, search, download the original file (audited);
* ``GET /search`` searches the documents of every case the caller is a member of (any case role), never
  another case, for a firm admin neither;
* editor: upload (rate limited to 100/hour per user), change a document's language (same bucket: every
  change runs OCR again);
* owner: delete a document.

Uploads are parsed only AFTER authentication, CSRF, the rate limit and the case-role check. The endpoint
reads the multipart body itself, so an unauthorised client never makes the server spool a file. The optional
multipart field ``language`` is the document's content language (``hu``, ``en``, ``hi``, ``mr``; it must be a
document language of the firm's legal profile). Without it the case language (or the firm default) is used.
"""

from __future__ import annotations

import logging
import re
import unicodedata
import uuid
from typing import Any
from urllib.parse import quote

from fastapi import APIRouter, Depends, Path, Query, Request, Response
from sqlalchemy import func, select
from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool
from starlette.datastructures import UploadFile

from verdictum.api.cases import user_ref
from verdictum.api.deps import (
    AuthContext,
    get_auth,
    get_case_for_user,
    get_db,
    get_settings,
    load_case_scoped,
    rate_limit,
)
from verdictum.errors import AppError, not_found, validation_failed
from verdictum.languages import CONTENT_LANGUAGES, is_content_language
from verdictum.models import Chunk, Document, DocumentPage, User
from verdictum.schemas.documents import (
    ChunkDetail,
    DocumentDetail,
    DocumentOut,
    DocumentUpdate,
    PageChunkRef,
    PageDetail,
    PageSummary,
    SearchAllHitOut,
    SearchAllResponse,
    SearchHitCase,
    SearchHitOut,
    SearchResponse,
)
from verdictum.security.crypto import DecryptionError
from verdictum.services import audit
from verdictum.services import search as search_service
from verdictum.services.cases import users_by_id
from verdictum.services.ingestion import SUPPORTED_MIME_TYPES
from verdictum.services.ingestion.pipeline import (
    accept_upload,
    change_content_language,
    delete_blob,
    delete_document,
)
from verdictum.services.ingestion.validate import sanitize_filename
from verdictum.services.storage import BlobNotFoundError, StorageError, get_storage

logger = logging.getLogger("verdictum.api.documents")

router = APIRouter(tags=["documents"])

UPLOAD_RATE_LIMIT = 100
UPLOAD_RATE_WINDOW_S = 3600
_ASCII_FILENAME_RE = re.compile(r"[^A-Za-z0-9._ ()\[\]-]")

_UPLOAD_OPENAPI: dict[str, Any] = {
    "requestBody": {
        "required": True,
        "content": {
            "multipart/form-data": {
                "schema": {
                    "type": "object",
                    "required": ["file"],
                    "properties": {
                        "file": {"type": "string", "format": "binary"},
                        "language": {"type": "string", "enum": list(CONTENT_LANGUAGES)},
                    },
                }
            }
        },
    }
}


# --------------------------------------------------------------------------- presenters
def document_out(document: Document, uploader: User | None) -> DocumentOut:
    return DocumentOut(
        id=document.id,
        case_id=document.case_id,
        filename=document.filename,
        mime_type=document.mime_type,
        size_bytes=document.size_bytes,
        status=document.status,
        error_code=document.error_code,
        warnings=list(document.warnings or []),
        page_count=document.page_count,
        ocr_used=document.ocr_used,
        created_at=document.created_at,
        processed_at=document.processed_at,
        uploaded_by=user_ref(uploader, document.uploaded_by_id),
        content_language=document.content_language,
        detected_language=document.language if is_content_language(document.language) else None,
    )


def _documents_out(db: Session, documents: list[Document]) -> list[DocumentOut]:
    if not documents:
        return []
    users = users_by_id(db, documents[0].firm_id, (d.uploaded_by_id for d in documents))
    return [document_out(d, users.get(d.uploaded_by_id)) for d in documents]


def content_disposition(filename: str) -> str:
    """``attachment`` header with an ASCII fallback and an RFC 5987 UTF-8 name.

    The header is safe for any stored name: no quotes, backslashes, control characters or line breaks
    survive.
    """
    name = sanitize_filename(filename) or "document"
    ascii_name = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode("ascii")
    ascii_name = _ASCII_FILENAME_RE.sub("_", ascii_name).strip() or "document"
    return f"attachment; filename=\"{ascii_name}\"; filename*=UTF-8''{quote(name, safe='')}"


def _round_confidence(value: float | None) -> float | None:
    return round(value, 1) if value is not None else None


# --------------------------------------------------------------------------- upload
@router.post(
    "/cases/{case_id}/documents",
    response_model=DocumentOut,
    status_code=201,
    dependencies=[Depends(rate_limit("upload", UPLOAD_RATE_LIMIT, UPLOAD_RATE_WINDOW_S))],
    openapi_extra=_UPLOAD_OPENAPI,
)
async def upload_document(
    case_id: uuid.UUID,
    request: Request,
    auth: AuthContext = Depends(get_auth),
    db: Session = Depends(get_db),
) -> DocumentOut:
    """Upload a PDF or DOCX (multipart field ``file``, optional field ``language``). Returns the document with
    status ``uploaded``."""
    case, _ = await run_in_threadpool(get_case_for_user, db, auth, case_id, "editor")
    if not request.headers.get("content-type", "").lower().startswith("multipart/form-data"):
        raise validation_failed({"file": ["A multipart/form-data body with a 'file' field is required"]})
    form = await request.form(max_files=1, max_fields=10)
    try:
        upload = form.get("file")
        if not isinstance(upload, UploadFile):
            raise validation_failed({"file": ["Field required"]})
        language = form.get("language")
        if language is not None and not isinstance(language, str):
            raise validation_failed({"language": ["invalid_language"]})  # a file part, not a value
        document = await run_in_threadpool(
            accept_upload,
            db,
            case=case,
            actor=auth.user,
            source=upload.file,
            raw_filename=upload.filename,
            settings=get_settings(request),
            request=request,
            content_language=language,
        )
    finally:
        await form.close()
    return document_out(document, auth.user)


# --------------------------------------------------------------------------- read
@router.get("/cases/{case_id}/documents", response_model=list[DocumentOut])
def list_documents(
    case_id: uuid.UUID, auth: AuthContext = Depends(get_auth), db: Session = Depends(get_db)
) -> list[DocumentOut]:
    case, _ = get_case_for_user(db, auth, case_id, "viewer")
    documents = list(
        db.scalars(
            select(Document)
            .where(Document.firm_id == auth.firm_id, Document.case_id == case.id)
            .order_by(Document.created_at, Document.id)
        )
    )
    return _documents_out(db, documents)


@router.get("/documents/{document_id}", response_model=DocumentDetail)
def get_document(
    document_id: uuid.UUID, auth: AuthContext = Depends(get_auth), db: Session = Depends(get_db)
) -> DocumentDetail:
    document = load_case_scoped(db, auth, Document, document_id, "viewer")
    rows = db.execute(
        select(
            DocumentPage.page_no,
            DocumentPage.label,
            DocumentPage.method,
            DocumentPage.ocr_confidence,
            func.length(DocumentPage.text),
        )
        .where(DocumentPage.document_id == document.id, DocumentPage.firm_id == auth.firm_id)
        .order_by(DocumentPage.page_no)
    ).all()
    pages = [
        PageSummary(
            page_no=page_no,
            label=label,
            method=method,
            ocr_confidence=_round_confidence(confidence),
            char_count=int(length or 0),
        )
        for page_no, label, method, confidence, length in rows
    ]
    base = _documents_out(db, [document])[0]
    return DocumentDetail(**base.model_dump(), pages=pages)


@router.get(
    "/documents/{document_id}/pages/{page_no}", response_model=PageDetail, response_model_exclude_unset=True
)
def get_page(
    document_id: uuid.UUID,
    page_no: int = Path(ge=1, le=1_000_000),
    q: str | None = Query(None, max_length=search_service.MAX_QUERY_LENGTH),
    auth: AuthContext = Depends(get_auth),
    db: Session = Depends(get_db),
) -> PageDetail:
    """The page text and its passages. With ``q`` (a search hit's query) every passage also carries
    ``matches``: the spans of the words the search matches in it, as offsets into the page text, computed with
    the search's own matching; without ``q`` (or a blank one) the response is unchanged. Every field but
    ``matches`` is always set, so ``response_model_exclude_unset`` leaves out only that one."""
    document = load_case_scoped(db, auth, Document, document_id, "viewer")
    page = db.scalar(
        select(DocumentPage).where(
            DocumentPage.document_id == document.id,
            DocumentPage.firm_id == auth.firm_id,
            DocumentPage.page_no == page_no,
        )
    )
    if page is None:
        raise not_found("Page not found")
    chunks = db.execute(
        select(Chunk.id, Chunk.chunk_index, Chunk.char_start, Chunk.char_end, Chunk.language)
        .where(Chunk.page_id == page.id, Chunk.firm_id == auth.firm_id)
        .order_by(Chunk.chunk_index)
    ).all()
    refs = [PageChunkRef(id=c[0], chunk_index=c[1], char_start=c[2], char_end=c[3]) for c in chunks]
    if q is not None and q.strip():
        # The spans are computed on the passage as the viewer shows it (its slice of the page text), then
        # shifted to page offsets.
        slices = [(page.text[c.char_start : c.char_end], c.language) for c in chunks]
        for ref, spans in zip(refs, search_service.match_ranges(db, slices, q), strict=True):
            ref.matches = [(start + ref.char_start, end + ref.char_start) for start, end in spans]
    return PageDetail(
        page_no=page.page_no,
        label=page.label,
        method=page.method,
        ocr_confidence=_round_confidence(page.ocr_confidence),
        text=page.text,
        chunks=refs,
    )


@router.get("/documents/{document_id}/file", response_class=Response)
def download_document(
    document_id: uuid.UUID,
    request: Request,
    auth: AuthContext = Depends(get_auth),
    db: Session = Depends(get_db),
) -> Response:
    """The original bytes as an attachment. Every download is audited."""
    document = load_case_scoped(db, auth, Document, document_id, "viewer")
    storage = get_storage(get_settings(request))
    try:
        data = storage.get(document.firm_id, document.id, document.storage_key)
    except BlobNotFoundError:
        raise not_found("The original file is not available") from None
    except DecryptionError:
        logger.error("stored document failed integrity verification", extra={"document_id": str(document.id)})
        raise AppError("internal_error", 500, "The original file could not be read") from None
    except StorageError:
        logger.error("stored document reference is invalid", extra={"document_id": str(document.id)})
        raise AppError("internal_error", 500, "The original file could not be read") from None
    audit.record(
        db,
        action="document.downloaded",
        actor=auth.user,
        firm_id=auth.firm_id,
        target_type="document",
        target_id=document.id,
        case_id=document.case_id,
        request=request,
        details={"filename": document.filename, "size_bytes": len(data)},
    )
    db.commit()
    media_type = (
        document.mime_type if document.mime_type in SUPPORTED_MIME_TYPES else "application/octet-stream"
    )
    return Response(
        content=data,
        media_type=media_type,
        headers={"Content-Disposition": content_disposition(document.filename)},
    )


@router.patch(
    "/documents/{document_id}",
    response_model=DocumentOut,
    dependencies=[Depends(rate_limit("upload", UPLOAD_RATE_LIMIT, UPLOAD_RATE_WINDOW_S))],
)
def update_document(
    document_id: uuid.UUID,
    body: DocumentUpdate,
    request: Request,
    auth: AuthContext = Depends(get_auth),
    db: Session = Depends(get_db),
) -> DocumentOut:
    """Change the document's content language: the document is processed again (OCR, labels, search).

    The stored language gives 200 without any change. 409 ``conflict`` while the document is being
    processed. Source links of existing analyses, answers and drafts keep their stored quote and page.
    """
    document = load_case_scoped(db, auth, Document, document_id, "editor")
    if change_content_language(
        db, document=document, actor=auth.user, content_language=body.content_language, request=request
    ):
        db.commit()
    return _documents_out(db, [document])[0]


@router.delete("/documents/{document_id}", status_code=204, response_class=Response)
def remove_document(
    document_id: uuid.UUID,
    request: Request,
    auth: AuthContext = Depends(get_auth),
    db: Session = Depends(get_db),
) -> Response:
    document = load_case_scoped(db, auth, Document, document_id, "owner")
    firm_id = document.firm_id
    storage_key = delete_document(db, document=document, actor=auth.user, request=request)
    db.commit()
    delete_blob(get_storage(get_settings(request)), firm_id, storage_key)
    return Response(status_code=204)


@router.get("/chunks/{chunk_id}", response_model=ChunkDetail)
def get_chunk(
    chunk_id: uuid.UUID, auth: AuthContext = Depends(get_auth), db: Session = Depends(get_db)
) -> ChunkDetail:
    chunk = load_case_scoped(db, auth, Chunk, chunk_id, "viewer")
    row = db.execute(
        select(Document.filename, DocumentPage.label)
        .join(DocumentPage, DocumentPage.document_id == Document.id)
        .where(
            Document.id == chunk.document_id,
            Document.firm_id == auth.firm_id,
            DocumentPage.id == chunk.page_id,
        )
    ).first()
    if row is None:
        raise not_found()
    return ChunkDetail(
        id=chunk.id,
        document_id=chunk.document_id,
        filename=row[0],
        page_no=chunk.page_no,
        label=row[1],
        text=chunk.text,
        char_start=chunk.char_start,
        char_end=chunk.char_end,
    )


@router.get("/cases/{case_id}/search", response_model=SearchResponse)
def search_case(
    case_id: uuid.UUID,
    q: str = Query(..., max_length=search_service.MAX_QUERY_LENGTH),
    limit: int = Query(search_service.DEFAULT_LIMIT, ge=1, le=search_service.MAX_LIMIT),
    auth: AuthContext = Depends(get_auth),
    db: Session = Depends(get_db),
) -> SearchResponse:
    case, _ = get_case_for_user(db, auth, case_id, "viewer")
    result = search_service.run_search(db, auth.firm_id, case.id, q, limit)
    return SearchResponse(ignored_words=result.ignored_words, items=[_hit_out(hit) for hit in result.hits])


@router.get("/search", response_model=SearchAllResponse)
def search_all_cases(
    q: str = Query(..., max_length=search_service.MAX_QUERY_LENGTH),
    limit: int = Query(search_service.DEFAULT_LIMIT, ge=1, le=search_service.MAX_LIMIT),
    auth: AuthContext = Depends(get_auth),
    db: Session = Depends(get_db),
) -> SearchAllResponse:
    """The best hits for ``q`` among the documents of every case the caller is a member of (any case role and
    status). A firm administrator's other cases stay out, as their documents do."""
    result = search_service.run_search_all(db, auth.firm_id, auth.user_id, q, limit)
    items: list[SearchAllHitOut] = []
    for hit in result.hits:
        case = result.cases[hit.case_id] if hit.case_id is not None else None
        if case is None:
            continue
        items.append(
            SearchAllHitOut(
                **_hit_out(hit).model_dump(),
                case=SearchHitCase(
                    id=case.id, title=case.title, reference_no=case.reference_no, status=case.status
                ),
            )
        )
    return SearchAllResponse(ignored_words=result.ignored_words, items=items)


def _hit_out(hit: search_service.SearchHit) -> SearchHitOut:
    return SearchHitOut(
        chunk_id=hit.chunk_id,
        document_id=hit.document_id,
        filename=hit.filename,
        page_no=hit.page_no,
        label=hit.label,
        snippet=hit.snippet,
        highlights=hit.highlights,
        score=hit.score,
        language=hit.language,
    )
