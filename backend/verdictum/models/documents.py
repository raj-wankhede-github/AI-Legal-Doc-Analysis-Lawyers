"""Documents, their pages (PDF page / DOCX block) and retrieval chunks.

On PostgreSQL the Alembic migrations add four expression GIN indexes for full-text search: ``ix_chunks_fts``
on ``to_tsvector('hungarian', text)``, the partial ``ix_chunks_fts_en`` on ``to_tsvector('english', text)``
(``language = 'en'``), the partial ``ix_chunks_fts_deva`` on the folded ``simple`` vector of Hindi and Marathi
chunks, and ``ix_chunks_fts_simple`` on ``to_tsvector('simple', text)`` (the prefix arm of the Hungarian and
English search, migration 0003). They are intentionally not mapped here so the ORM stays portable to SQLite.
"""

from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from verdictum.db import Base, JSONType, utcnow_default

DOCUMENT_STATUSES = ("uploaded", "processing", "ready", "failed")
PAGE_METHODS = ("text", "ocr", "vision", "docx")


class Document(Base):
    __tablename__ = "documents"
    __table_args__ = (
        CheckConstraint("status IN ('uploaded', 'processing', 'ready', 'failed')", name="status"),
        CheckConstraint("content_language IN ('hu', 'en', 'hi', 'mr')", name="content_language"),
        Index("ix_documents_case_created", "case_id", "created_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    firm_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("firms.id", ondelete="CASCADE"), index=True)
    case_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("cases.id", ondelete="CASCADE"))
    filename: Mapped[str] = mapped_column(String(255))
    mime_type: Mapped[str] = mapped_column(String(127))
    size_bytes: Mapped[int] = mapped_column(Integer)
    sha256: Mapped[str] = mapped_column(String(64))
    storage_key: Mapped[str] = mapped_column(String(64))
    status: Mapped[str] = mapped_column(String(20), default="uploaded")
    error_code: Mapped[str | None] = mapped_column(String(64), default=None)
    warnings: Mapped[list[str]] = mapped_column(JSONType, default=list)
    page_count: Mapped[int] = mapped_column(Integer, default=0)
    ocr_used: Mapped[bool] = mapped_column(Boolean, default=False)
    # Language of the text, chosen at upload: decides the OCR models, the page labels and the search
    # configuration. Ingestion never changes it.
    content_language: Mapped[str] = mapped_column(String(5), default="hu", server_default="hu")
    # Detected language (heuristic, after extraction; None when unsure). Only used for the mismatch warning.
    language: Mapped[str | None] = mapped_column(String(10), default=None)
    uploaded_by_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"))
    created_at: Mapped[datetime] = mapped_column(default=utcnow_default)
    processed_at: Mapped[datetime | None] = mapped_column(default=None)

    pages: Mapped[list[DocumentPage]] = relationship(
        back_populates="document",
        cascade="all, delete-orphan",
        passive_deletes=True,
        order_by="DocumentPage.page_no",
        lazy="select",
    )


class DocumentPage(Base):
    __tablename__ = "document_pages"
    __table_args__ = (
        UniqueConstraint("document_id", "page_no"),
        CheckConstraint("method IN ('text', 'ocr', 'vision', 'docx')", name="method"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    firm_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("firms.id", ondelete="CASCADE"), index=True)
    document_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("documents.id", ondelete="CASCADE"), index=True)
    page_no: Mapped[int] = mapped_column(Integer)
    label: Mapped[str] = mapped_column(String(100))
    text: Mapped[str] = mapped_column(Text, default="")
    method: Mapped[str] = mapped_column(String(20))
    ocr_confidence: Mapped[float | None] = mapped_column(Float, default=None)

    document: Mapped[Document] = relationship(back_populates="pages", lazy="select")


class Chunk(Base):
    __tablename__ = "chunks"
    __table_args__ = (
        CheckConstraint("language IN ('hu', 'en', 'hi', 'mr')", name="language"),
        Index("ix_chunks_case_id", "case_id"),
        Index("ix_chunks_document_order", "document_id", "chunk_index"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    firm_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("firms.id", ondelete="CASCADE"), index=True)
    case_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("cases.id", ondelete="CASCADE"))
    document_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("documents.id", ondelete="CASCADE"))
    page_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("document_pages.id", ondelete="CASCADE"), index=True
    )
    page_no: Mapped[int] = mapped_column(Integer)
    chunk_index: Mapped[int] = mapped_column(Integer)
    text: Mapped[str] = mapped_column(Text)
    char_start: Mapped[int] = mapped_column(Integer)
    char_end: Mapped[int] = mapped_column(Integer)
    token_estimate: Mapped[int] = mapped_column(Integer, default=0)
    # Copy of the document's content_language (partial FTS indexes cannot reference documents). Chunks are
    # always recreated on ingestion, so the copy cannot drift.
    language: Mapped[str] = mapped_column(String(5), default="hu", server_default="hu")
