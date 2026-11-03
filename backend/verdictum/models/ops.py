"""Operational models: background jobs, AI usage/cost records, budget alerts and the append-only audit log."""

from __future__ import annotations

import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Any

import sqlalchemy as sa
from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Date,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    SmallInteger,
    String,
    UniqueConstraint,
    Uuid,
)
from sqlalchemy.orm import Mapped, mapped_column

from verdictum.db import Base, JSONType, utcnow_default

JOB_STATUSES = ("queued", "running", "succeeded", "failed")
AI_USAGE_STATUSES = ("ok", "error", "refusal", "truncated")
# Shares of the monthly AI budget (percent) that are recorded once per firm and UTC month.
BUDGET_ALERT_THRESHOLDS = (90, 100)
# pending: the e-mail job is queued; sent: every active administrator got it; skipped_no_smtp: e-mail is off
# (VERDICTUM_SMTP_HOST empty); skipped_no_recipients: the firm has no active administrator; superseded: the
# 100% alert of the same month exists, so the 90% e-mail is not sent; failed: the e-mail job failed for good.
BUDGET_ALERT_EMAIL_STATUSES = (
    "pending",
    "sent",
    "skipped_no_smtp",
    "skipped_no_recipients",
    "superseded",
    "failed",
)


class Job(Base):
    """A unit of background work. ``payload`` carries ids only — never document text or secrets."""

    __tablename__ = "jobs"
    __table_args__ = (
        CheckConstraint("status IN ('queued', 'running', 'succeeded', 'failed')", name="status"),
        Index("ix_jobs_status_run_after", "status", "run_after"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    firm_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("firms.id", ondelete="CASCADE"), index=True)
    kind: Mapped[str] = mapped_column(String(64))
    payload: Mapped[dict[str, Any]] = mapped_column(JSONType, default=dict)
    status: Mapped[str] = mapped_column(String(20), default="queued")
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    max_attempts: Mapped[int] = mapped_column(Integer, default=3)
    run_after: Mapped[datetime] = mapped_column(default=utcnow_default)
    locked_at: Mapped[datetime | None] = mapped_column(default=None)
    locked_by: Mapped[str | None] = mapped_column(String(100), default=None)
    last_error: Mapped[str | None] = mapped_column(String(500), default=None)
    case_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("cases.id", ondelete="SET NULL"), default=None, index=True
    )
    created_at: Mapped[datetime] = mapped_column(default=utcnow_default)
    finished_at: Mapped[datetime | None] = mapped_column(default=None)


class AIUsage(Base):
    __tablename__ = "ai_usage"
    __table_args__ = (
        CheckConstraint("status IN ('ok', 'error', 'refusal', 'truncated')", name="status"),
        Index("ix_ai_usage_firm_created", "firm_id", "created_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    firm_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("firms.id", ondelete="CASCADE"), index=True)
    user_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), default=None
    )
    case_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("cases.id", ondelete="SET NULL"), default=None
    )
    purpose: Mapped[str] = mapped_column(String(50))
    provider: Mapped[str] = mapped_column(String(30))
    model: Mapped[str] = mapped_column(String(100))
    input_tokens: Mapped[int] = mapped_column(Integer, default=0)
    output_tokens: Mapped[int] = mapped_column(Integer, default=0)
    cache_creation_input_tokens: Mapped[int] = mapped_column(Integer, default=0)
    cache_read_input_tokens: Mapped[int] = mapped_column(Integer, default=0)
    cost_usd: Mapped[Decimal] = mapped_column(Numeric(12, 6), default=Decimal("0"))
    latency_ms: Mapped[int] = mapped_column(Integer, default=0)
    status: Mapped[str] = mapped_column(String(20), default="ok")
    error_code: Mapped[str | None] = mapped_column(String(64), default=None)
    request_id: Mapped[str | None] = mapped_column(String(200), default=None)
    # The call ran through the Message Batches API (draft generation in batch mode, migration 0006): its cost
    # is half the normal price, and ``request_id`` holds the batch id.
    batch: Mapped[bool] = mapped_column(Boolean, default=False, server_default=sa.false())
    created_at: Mapped[datetime] = mapped_column(default=utcnow_default)


class FirmBudgetAlert(Base):
    """The moment a firm first reached a share of its monthly AI budget in a UTC month (migration 0005).

    Written only by ``services.usage`` with ``INSERT … ON CONFLICT DO NOTHING`` on the unique key
    ``(firm_id, month, threshold)``, so concurrent requests create one row; only the request that created it
    writes the audit entry ``firm.ai_budget_threshold_reached`` and queues the e-mail job
    (``services.budget_alerts``). ``budget_usd`` and ``spent_usd`` are the values at that moment, in US$.
    ``emailed_user_ids`` lists the administrators (ids only) the e-mail has reached, so a retried job does not
    write to them twice.
    """

    __tablename__ = "firm_budget_alerts"
    __table_args__ = (
        UniqueConstraint("firm_id", "month", "threshold"),
        CheckConstraint("threshold IN (90, 100)", name="threshold"),
        CheckConstraint(
            "email_status IN ('pending', 'sent', 'skipped_no_smtp', 'skipped_no_recipients', 'superseded', "
            "'failed')",
            name="email_status",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    firm_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("firms.id", ondelete="CASCADE"))
    month: Mapped[date] = mapped_column(Date)  # first day of the UTC month
    threshold: Mapped[int] = mapped_column(SmallInteger)
    budget_usd: Mapped[Decimal] = mapped_column(Numeric(10, 2))
    spent_usd: Mapped[Decimal] = mapped_column(Numeric(12, 6))
    email_status: Mapped[str] = mapped_column(String(30), default="pending")
    emailed_at: Mapped[datetime | None] = mapped_column(default=None)
    emailed_user_ids: Mapped[list[str] | None] = mapped_column(JSONType, default=None)
    created_at: Mapped[datetime] = mapped_column(default=utcnow_default)


class AuditEvent(Base):
    """Append-only security/audit log. Write only via ``verdictum.services.audit.record``.

    ``case_id`` deliberately has no foreign key: audit history must survive case deletion, and on PostgreSQL a
    trigger rejects UPDATE/DELETE on this table (so ``ON DELETE SET NULL`` would be impossible anyway).
    """

    __tablename__ = "audit_events"
    __table_args__ = (
        Index("ix_audit_events_firm_created", "firm_id", "created_at"),
        Index("ix_audit_events_action", "action"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    firm_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("firms.id"), default=None)
    actor_user_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"), default=None, index=True)
    action: Mapped[str] = mapped_column(String(100))
    target_type: Mapped[str | None] = mapped_column(String(50), default=None)
    target_id: Mapped[str | None] = mapped_column(String(100), default=None)
    case_id: Mapped[uuid.UUID | None] = mapped_column(Uuid(), default=None, index=True)
    ip: Mapped[str | None] = mapped_column(String(64), default=None)
    user_agent: Mapped[str | None] = mapped_column(String(300), default=None)
    details: Mapped[dict[str, Any] | None] = mapped_column(JSONType, default=None)
    created_at: Mapped[datetime] = mapped_column(default=utcnow_default)
