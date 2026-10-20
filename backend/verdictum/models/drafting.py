"""Templates, drafts and immutable draft versions."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

import sqlalchemy as sa
from sqlalchemy import Boolean, CheckConstraint, ForeignKey, Index, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from verdictum.db import Base, JSONType, utcnow_default

DRAFT_STATUSES = ("draft", "in_review", "final")
GENERATION_STATES = ("idle", "running", "failed")
VERSION_SOURCES = ("ai_generate", "ai_revise", "manual_edit")


def _empty_progress() -> dict[str, int]:
    return {"done": 0, "total": 0}


class Template(Base):
    __tablename__ = "templates"
    __table_args__ = (
        CheckConstraint("language IN ('hu', 'en', 'hi', 'mr')", name="language"),
        Index("ix_templates_firm_active", "firm_id", "is_active"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    firm_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("firms.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(200))
    description: Mapped[str | None] = mapped_column(Text, default=None)
    case_type: Mapped[str | None] = mapped_column(String(64), default=None)
    procedural_stage: Mapped[str | None] = mapped_column(String(64), default=None)
    objective: Mapped[str | None] = mapped_column(String(64), default=None)
    language: Mapped[str] = mapped_column(String(5), default="hu")
    sections: Mapped[list[dict[str, Any]]] = mapped_column(JSONType, default=list)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    # A starter template shipped with a legal profile: a starting point that a lawyer must review before use.
    is_starter: Mapped[bool] = mapped_column(Boolean, default=False, server_default=sa.false())
    version: Mapped[int] = mapped_column(Integer, default=1)
    created_by_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), default=None
    )
    created_at: Mapped[datetime] = mapped_column(default=utcnow_default)
    updated_at: Mapped[datetime] = mapped_column(default=utcnow_default, onupdate=utcnow_default)


class Draft(Base):
    __tablename__ = "drafts"
    __table_args__ = (
        CheckConstraint("status IN ('draft', 'in_review', 'final')", name="status"),
        CheckConstraint("generation_state IN ('idle', 'running', 'failed')", name="generation_state"),
        Index("ix_drafts_case_created", "case_id", "created_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    firm_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("firms.id", ondelete="CASCADE"), index=True)
    case_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("cases.id", ondelete="CASCADE"))
    template_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("templates.id"))
    template_version: Mapped[int] = mapped_column(Integer)
    title: Mapped[str] = mapped_column(String(300))
    status: Mapped[str] = mapped_column(String(20), default="draft")
    current_version_no: Mapped[int] = mapped_column(Integer, default=0)
    generation_state: Mapped[str] = mapped_column(String(20), default="idle")
    generation_progress: Mapped[dict[str, Any] | None] = mapped_column(JSONType, default=_empty_progress)
    generation_error_code: Mapped[str | None] = mapped_column(String(64), default=None)
    instructions: Mapped[str | None] = mapped_column(Text, default=None)
    created_by_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"))
    created_at: Mapped[datetime] = mapped_column(default=utcnow_default)
    updated_at: Mapped[datetime] = mapped_column(default=utcnow_default, onupdate=utcnow_default)


class DraftVersion(Base):
    __tablename__ = "draft_versions"
    __table_args__ = (
        UniqueConstraint("draft_id", "version_no"),
        CheckConstraint("source IN ('ai_generate', 'ai_revise', 'manual_edit')", name="source"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    firm_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("firms.id", ondelete="CASCADE"), index=True)
    draft_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("drafts.id", ondelete="CASCADE"), index=True)
    version_no: Mapped[int] = mapped_column(Integer)
    content: Mapped[dict[str, Any]] = mapped_column(JSONType, default=dict)
    source: Mapped[str] = mapped_column(String(20))
    feedback: Mapped[str | None] = mapped_column(Text, default=None)
    ai_usage_ids: Mapped[list[str]] = mapped_column(JSONType, default=list)
    created_by_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"))
    created_at: Mapped[datetime] = mapped_column(default=utcnow_default)
