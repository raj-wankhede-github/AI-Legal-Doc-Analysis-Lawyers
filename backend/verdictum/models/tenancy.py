"""Tenancy models: firms (tenants), users and per-firm taxonomy."""

from __future__ import annotations

import uuid
from datetime import datetime
from decimal import Decimal
from typing import Any

import sqlalchemy as sa
from sqlalchemy import (
    Boolean,
    CheckConstraint,
    ForeignKey,
    Integer,
    LargeBinary,
    Numeric,
    String,
    UniqueConstraint,
)
from sqlalchemy.engine.default import DefaultExecutionContext
from sqlalchemy.orm import Mapped, mapped_column, relationship

from verdictum.db import Base, JSONType, utcnow_default
from verdictum.languages import UI_LOCALES, profile_spec

FIRM_ROLES = ("admin", "lawyer", "assistant")
LOCALES = UI_LOCALES
# The interface language of a newly created account (CLI admin, accepted invitation, demo seed). Every code
# path that creates a user passes it explicitly; ``users.locale`` deliberately has no server default.
DEFAULT_LOCALE = "en"
TAXONOMY_KINDS = ("case_type", "procedural_stage", "objective")


def _vision_fallback_default(context: DefaultExecutionContext) -> bool:
    """Default of ``firms.ocr_vision_fallback`` for a new row: the default of the row's legal profile.

    A creation path that sets ``legal_profile="in"`` but forgets the flag gets ``False`` (fails closed); one
    that sets neither gets the Hungarian default.
    """
    parameters: dict[str, Any] = context.get_current_parameters()  # type: ignore[no-untyped-call]
    return profile_spec(parameters.get("legal_profile")).vision_fallback_default


def _content_language_default(context: DefaultExecutionContext) -> str:
    """Default of ``firms.default_content_language`` for a new row: the default of the row's legal profile.

    A creation path that sets ``legal_profile="in"`` but forgets the language gets ``en``, never ``hu`` (which
    the India profile does not allow); one that sets neither gets ``hu`` as before.
    """
    parameters: dict[str, Any] = context.get_current_parameters()  # type: ignore[no-untyped-call]
    return profile_spec(parameters.get("legal_profile")).default_content_language


class Firm(Base):
    __tablename__ = "firms"
    __table_args__ = (
        CheckConstraint("legal_profile IN ('hu', 'in')", name="legal_profile"),
        CheckConstraint(
            "default_content_language IN ('hu', 'en', 'hi', 'mr')", name="default_content_language"
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    name: Mapped[str] = mapped_column(String(200))
    slug: Mapped[str] = mapped_column(String(100), unique=True)
    mfa_required: Mapped[bool] = mapped_column(Boolean, default=False)
    monthly_ai_budget_usd: Mapped[Decimal | None] = mapped_column(Numeric(10, 2), default=None)
    # Jurisdiction pack (verdictum.languages.PROFILES) and the default language of new cases. Existing rows
    # were backfilled 'hu' by the server default; new rows get their profile's default language.
    legal_profile: Mapped[str] = mapped_column(String(8), default="hu", server_default="hu")
    default_content_language: Mapped[str] = mapped_column(
        String(5), default=_content_language_default, server_default="hu"
    )
    # Per-firm vision-OCR switch (the deployment setting stays the master switch). Existing rows were
    # backfilled true by the server default; new rows get their profile's default.
    ocr_vision_fallback: Mapped[bool] = mapped_column(
        Boolean, default=_vision_fallback_default, server_default=sa.true()
    )
    # Claude model and effort per AI feature chosen by a firm administrator (verdictum.ai.model_choice):
    # {"qa": {"model": "claude-sonnet-5-5", "effort": "medium"}, ...}. A missing feature (or NULL) runs on the
    # deployment default. Validated by services/admin.update_ai_settings; replaced, never mutated in place.
    ai_model_settings: Mapped[dict[str, Any] | None] = mapped_column(JSONType, default=None)
    # Draft generation through the Message Batches API at half price (verdictum.ai.batch, migration 0006),
    # switched on by a firm administrator only. Off for existing and new firms.
    ai_batch_drafting: Mapped[bool] = mapped_column(Boolean, default=False, server_default=sa.false())
    # The hearing reminders of the India profile (services/hearing_reminders.py, migration 0011, FU-51), set
    # by a firm administrator: the local hour of the evening-before reminder and of the morning one (NULL =
    # the deployment default, VERDICTUM_HEARING_REMINDER_HOUR and VERDICTUM_HEARING_MORNING_REMINDER_HOUR; the
    # bounds are checked by services/admin/hearing_reminders.py), and whether the morning one is sent at all.
    hearing_reminder_hour: Mapped[int | None] = mapped_column(Integer, default=None)
    hearing_morning_reminder_hour: Mapped[int | None] = mapped_column(Integer, default=None)
    hearing_morning_reminders: Mapped[bool] = mapped_column(Boolean, default=True, server_default=sa.true())
    created_at: Mapped[datetime] = mapped_column(default=utcnow_default)

    def __repr__(self) -> str:
        return f"Firm(id={self.id}, slug={self.slug!r})"


class User(Base):
    __tablename__ = "users"
    __table_args__ = (
        CheckConstraint("role IN ('admin', 'lawyer', 'assistant')", name="role"),
        CheckConstraint("locale IN ('hu', 'en', 'hi', 'mr')", name="locale"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    firm_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("firms.id", ondelete="CASCADE"), index=True)
    email: Mapped[str] = mapped_column(String(254), unique=True)  # always stored lowercase
    full_name: Mapped[str] = mapped_column(String(200))
    password_hash: Mapped[str] = mapped_column(String(255))
    role: Mapped[str] = mapped_column(String(20))
    locale: Mapped[str] = mapped_column(String(5), default=DEFAULT_LOCALE)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    mfa_enabled: Mapped[bool] = mapped_column(Boolean, default=False)
    mfa_secret_enc: Mapped[bytes | None] = mapped_column(LargeBinary, default=None)
    mfa_pending_secret_enc: Mapped[bytes | None] = mapped_column(LargeBinary, default=None)
    mfa_recovery_hashes: Mapped[list[str] | None] = mapped_column(JSONType, default=None)
    mfa_last_step: Mapped[int | None] = mapped_column(Integer, default=None)
    failed_login_count: Mapped[int] = mapped_column(Integer, default=0)
    locked_until: Mapped[datetime | None] = mapped_column(default=None)
    last_login_at: Mapped[datetime | None] = mapped_column(default=None)
    password_changed_at: Mapped[datetime | None] = mapped_column(default=None)
    # The hearing reminder e-mails of the India profile (services/hearing_reminders.py): the one of the
    # evening before (migration 0008, FU-46) and the one of the morning of the day (migration 0011, FU-51),
    # each on for every account until the user switches it off on *Account security*.
    hearing_reminders: Mapped[bool] = mapped_column(Boolean, default=True, server_default=sa.true())
    hearing_reminders_morning: Mapped[bool] = mapped_column(Boolean, default=True, server_default=sa.true())
    # The private calendar subscription link of the India profile (services/hearing_feed.py, migration
    # 0009, FU-48): only the SHA-256 of its secret token is stored; NULL when the user has no link.
    calendar_feed_token_hash: Mapped[str | None] = mapped_column(String(64), unique=True, default=None)
    calendar_feed_created_at: Mapped[datetime | None] = mapped_column(default=None)
    calendar_feed_used_at: Mapped[datetime | None] = mapped_column(default=None)
    # The advocate's own details printed by the court-paper templates (``{{advocate.…}}`` placeholders;
    # services/advocate_profile.py, migration 0012): name, designation, enrolment number, phone, e-mail and
    # office address. NULL until the user fills them in on *Account*.
    advocate_profile: Mapped[dict[str, Any] | None] = mapped_column(JSONType, default=None)
    created_at: Mapped[datetime] = mapped_column(default=utcnow_default)

    firm: Mapped[Firm] = relationship(lazy="select")

    def __repr__(self) -> str:  # never include hashes/secrets
        return f"User(id={self.id}, role={self.role!r})"


class TaxonomyItem(Base):
    __tablename__ = "taxonomy_items"
    __table_args__ = (
        UniqueConstraint("firm_id", "kind", "key"),
        CheckConstraint("kind IN ('case_type', 'procedural_stage', 'objective')", name="kind"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    firm_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("firms.id", ondelete="CASCADE"), index=True)
    kind: Mapped[str] = mapped_column(String(30))
    key: Mapped[str] = mapped_column(String(64))
    # label_hu is required; for items of non-HU profiles it doubles as the fallback label (mirrors label_en).
    label_hu: Mapped[str] = mapped_column(String(200))
    label_en: Mapped[str] = mapped_column(String(200))
    label_hi: Mapped[str | None] = mapped_column(String(200), default=None)
    label_mr: Mapped[str | None] = mapped_column(String(200), default=None)
    sort_order: Mapped[int] = mapped_column(Integer, default=0)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)

    def as_dict(self) -> dict[str, Any]:
        return {
            "key": self.key,
            "label_hu": self.label_hu,
            "label_en": self.label_en,
            "label_hi": self.label_hi,
            "label_mr": self.label_mr,
        }
