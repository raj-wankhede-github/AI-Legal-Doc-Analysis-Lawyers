"""Document, page, chunk and search API schemas (spec §5 "Documents & search")."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel

from verdictum.languages import ContentLanguage
from verdictum.schemas.common import StrictRequest, UserRef

DocumentStatus = Literal["uploaded", "processing", "ready", "failed"]
PageMethod = Literal["text", "ocr", "vision", "docx"]


class DocumentOut(BaseModel):
    id: uuid.UUID
    case_id: uuid.UUID
    filename: str
    mime_type: str
    size_bytes: int
    status: DocumentStatus
    error_code: str | None
    warnings: list[str]
    page_count: int
    ocr_used: bool
    created_at: datetime
    processed_at: datetime | None
    uploaded_by: UserRef
    # Chosen at upload (OCR models, page labels, search); changed only with PATCH /api/documents/{id}.
    content_language: ContentLanguage
    # Heuristic result after extraction (None: unsure). A clear disagreement with content_language is flagged
    # with the warning language_mismatch (the UI offers "re-run OCR as …" when the profile allows it).
    detected_language: ContentLanguage | None


class DocumentUpdate(StrictRequest):
    """``PATCH /api/documents/{id}``: process the document again in another language.

    Any string is accepted here: the language is checked against the firm's legal profile, and an unknown or
    forbidden value gives 422 ``{fields: {content_language: ["invalid_language"]}}``.
    """

    content_language: str


class PageSummary(BaseModel):
    page_no: int
    label: str
    method: PageMethod
    ocr_confidence: float | None
    char_count: int


class DocumentDetail(DocumentOut):
    pages: list[PageSummary]


class PageChunkRef(BaseModel):
    id: uuid.UUID
    chunk_index: int
    char_start: int
    char_end: int
    # Only with ``?q=`` (the endpoint leaves an unset field out): the spans ``[start, end)`` of the words the
    # search matches in this passage, as offsets into the page text.
    matches: list[tuple[int, int]] | None = None


class PageDetail(BaseModel):
    page_no: int
    label: str
    method: PageMethod
    ocr_confidence: float | None
    text: str
    chunks: list[PageChunkRef]


class ChunkDetail(BaseModel):
    id: uuid.UUID
    document_id: uuid.UUID
    filename: str
    page_no: int
    label: str
    text: str
    char_start: int
    char_end: int


class SearchHitOut(BaseModel):
    chunk_id: uuid.UUID
    document_id: uuid.UUID
    filename: str
    page_no: int
    label: str
    snippet: str
    highlights: list[tuple[int, int]]
    score: float
    language: ContentLanguage


class SearchResponse(BaseModel):
    items: list[SearchHitOut]
    # Query words that were not searched because they are too common (stopwords of a language of the case's
    # documents, such as "mint" or "the"), as typed, in query order.
    ignored_words: list[str] = []


class SearchHitCase(BaseModel):
    """The case of a hit of ``GET /api/search``."""

    id: uuid.UUID
    title: str
    reference_no: str | None
    status: Literal["open", "closed", "archived"]


class SearchAllHitOut(SearchHitOut):
    case: SearchHitCase


class SearchAllResponse(BaseModel):
    """``GET /api/search``: the best hits across the caller's cases, best first (no total)."""

    items: list[SearchAllHitOut]
    # As in SearchResponse, for the languages of the documents of all the caller's cases.
    ignored_words: list[str] = []


__all__ = [
    "ChunkDetail",
    "DocumentDetail",
    "DocumentOut",
    "DocumentStatus",
    "DocumentUpdate",
    "PageChunkRef",
    "PageDetail",
    "PageMethod",
    "PageSummary",
    "SearchAllHitOut",
    "SearchAllResponse",
    "SearchHitCase",
    "SearchHitOut",
    "SearchResponse",
]
