"""Cases and case membership (the unit of access control for case content)."""

from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import CheckConstraint, ForeignKey, Index, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from verdictum.db import Base, utcnow_default

CASE_STATUSES = ("open", "closed", "archived")
CASE_ROLES = ("viewer", "editor", "owner")


class Case(Base):
    __tablename__ = "cases"
    __table_args__ = (
        CheckConstraint("status IN ('open', 'closed', 'archived')", name="status"),
        CheckConstraint("content_language IN ('hu', 'en', 'hi', 'mr')", name="content_language"),
        Index("ix_cases_firm_updated", "firm_id", "updated_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    firm_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("firms.id", ondelete="CASCADE"), index=True)
    title: Mapped[str] = mapped_column(String(300))
    reference_no: Mapped[str | None] = mapped_column(String(100), default=None)
    case_type: Mapped[str] = mapped_column(String(64))
    procedural_stage: Mapped[str] = mapped_column(String(64))
    client_name: Mapped[str | None] = mapped_column(String(300), default=None)
    opposing_party: Mapped[str | None] = mapped_column(String(300), default=None)
    description: Mapped[str | None] = mapped_column(Text, default=None)
    status: Mapped[str] = mapped_column(String(20), default="open")
    # Default language of new uploads; also the output language of analysis and Q&A in IN-profile firms.
    content_language: Mapped[str] = mapped_column(String(5), default="hu", server_default="hu")
    created_by_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"))
    created_at: Mapped[datetime] = mapped_column(default=utcnow_default)
    updated_at: Mapped[datetime] = mapped_column(default=utcnow_default, onupdate=utcnow_default)

    members: Mapped[list[CaseMember]] = relationship(
        back_populates="case", cascade="all, delete-orphan", passive_deletes=True, lazy="select"
    )


class CaseMember(Base):
    __tablename__ = "case_members"
    __table_args__ = (
        UniqueConstraint("case_id", "user_id"),
        CheckConstraint("role IN ('owner', 'editor', 'viewer')", name="role"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    firm_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("firms.id", ondelete="CASCADE"), index=True)
    case_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("cases.id", ondelete="CASCADE"), index=True)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    role: Mapped[str] = mapped_column(String(20))
    added_by_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), default=None
    )
    created_at: Mapped[datetime] = mapped_column(default=utcnow_default)

    case: Mapped[Case] = relationship(back_populates="members", lazy="select")
