"""Document, page, chunk and search API schemas (spec §5 "Documents & search")."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel

from verdictum.languages import ContentLanguage
from verdictum.schemas.common import UserRef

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


__all__ = [
    "ChunkDetail",
    "DocumentDetail",
    "DocumentOut",
    "DocumentStatus",
    "PageChunkRef",
    "PageDetail",
    "PageMethod",
    "PageSummary",
    "SearchHitOut",
    "SearchResponse",
]
