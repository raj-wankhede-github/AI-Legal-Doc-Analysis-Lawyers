"""Cases, case membership (the unit of access control for case content) and the hearing diary of a case.

The court details of a case (``court_name`` to ``opposing_advocate``) and its hearings are used by firms of
the India legal profile only (the owner's decision of 2026-11-16, ``docs/design/indic/USER_DECISIONS.md``); in
a Hungarian firm they stay empty.
"""

from __future__ import annotations

import uuid
from datetime import date, datetime, time

import sqlalchemy as sa
from sqlalchemy import Boolean, CheckConstraint, Date, ForeignKey, Index, String, Text, Time, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from verdictum.db import Base, utcnow_default

CASE_STATUSES = ("open", "closed", "archived")
CASE_ROLES = ("viewer", "editor", "owner")
# The court details of a case: set only in firms whose legal profile keeps a hearing diary (India).
COURT_FIELDS = (
    "court_name",
    "court_case_number",
    "cnr_number",
    "judge_name",
    "court_hall",
    "filing_date",
    "opposing_advocate",
)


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
    # Court details, typed by hand (India profile; revision 0007). ``cnr_number`` is the 16-character CNR of
    # eCourts, stored in capitals without spaces or hyphens.
    court_name: Mapped[str | None] = mapped_column(String(300), default=None)
    court_case_number: Mapped[str | None] = mapped_column(String(100), default=None)
    cnr_number: Mapped[str | None] = mapped_column(String(16), default=None)
    judge_name: Mapped[str | None] = mapped_column(String(300), default=None)
    court_hall: Mapped[str | None] = mapped_column(String(100), default=None)
    filing_date: Mapped[date | None] = mapped_column(Date, default=None)
    opposing_advocate: Mapped[str | None] = mapped_column(String(300), default=None)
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
    # The member put the case into their own calendar (India profile, migration 0010, FU-50): their Calendar
    # page, upcoming-hearings ``.ics``, subscription link and hearing reminders hold its hearings. Adding a
    # hearing sets it for the member who added it; leaving the case drops it with the membership.
    in_calendar: Mapped[bool] = mapped_column(Boolean, default=False, server_default=sa.false())
    created_at: Mapped[datetime] = mapped_column(default=utcnow_default)

    case: Mapped[Case] = relationship(back_populates="members", lazy="select")


class Hearing(Base):
    """One hearing of a case: its day, optional start time, purpose and, once held, its outcome.

    ``hearing_date`` and ``hearing_time`` are the court's local day and time (the timezone of the firm's legal
    profile, Asia/Kolkata for India). ``reminder_queued_at`` is when the worker queued the e-mail reminder of
    the day before and ``morning_reminder_queued_at`` the one of the morning of the day (migration 0011,
    FU-51; ``services/hearing_reminders.py``); moving the hearing to another day or time clears both, so the
    new day gets its own reminders.
    """

    __tablename__ = "hearings"
    __table_args__ = (Index("ix_hearings_firm_date", "firm_id", "hearing_date"),)

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    firm_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("firms.id", ondelete="CASCADE"), index=True)
    case_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("cases.id", ondelete="CASCADE"), index=True)
    hearing_date: Mapped[date] = mapped_column(Date)
    hearing_time: Mapped[time | None] = mapped_column(Time, default=None)
    purpose: Mapped[str | None] = mapped_column(String(300), default=None)
    outcome: Mapped[str | None] = mapped_column(Text, default=None)
    reminder_queued_at: Mapped[datetime | None] = mapped_column(default=None)
    morning_reminder_queued_at: Mapped[datetime | None] = mapped_column(default=None)
    created_by_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"))
    created_at: Mapped[datetime] = mapped_column(default=utcnow_default)
    updated_at: Mapped[datetime] = mapped_column(default=utcnow_default, onupdate=utcnow_default)
