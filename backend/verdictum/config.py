"""Application configuration (environment variables prefixed ``VERDICTUM_``).

``Settings`` is the single source of configuration. ``get_settings()`` returns a cached instance; tests
install their own instance with :func:`override_settings` so code paths that call ``get_settings()`` see test
settings.

Key material: ``VERDICTUM_MASTER_KEY`` (base64, >= 32 bytes) never encrypts anything directly.
Purpose-specific 32-byte keys are derived with HKDF-SHA256 (:meth:`Settings.derived_key`). Key rotation is
supported for data encrypted at rest: the active key carries ``VERDICTUM_MASTER_KEY_ID`` (stored in every
ciphertext header) and retired keys can be listed in ``VERDICTUM_PREVIOUS_MASTER_KEYS`` as ``id:base64key``
pairs so old blobs stay readable.
"""

from __future__ import annotations

import base64
import binascii
import re
from decimal import Decimal
from email.utils import parseaddr
from functools import lru_cache
from pathlib import Path
from typing import Annotated, Literal, Self
from urllib.parse import urlsplit

from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.kdf.hkdf import HKDF
from pydantic import AliasChoices, Field, PrivateAttr, SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict

# Publicly known development key. Production refuses to start with it (see ``production_problems``).
DEV_MASTER_KEY = base64.b64encode(b"verdictum-INSECURE-development-master-key").decode("ascii")

_HKDF_SALT = b"verdictum/hkdf/v1"
_PURPOSE_RE = re.compile(r"^[a-z0-9][a-z0-9-]{0,63}$")
MIN_MASTER_KEY_BYTES = 32

Effort = Literal["low", "medium", "high", "xhigh", "max"]
# addr-spec of VERDICTUM_SMTP_FROM: one "@", no white space or angle brackets (the display name is optional).
_MAIL_ADDRESS_RE = re.compile(r"^[^@\s<>]+@[^@\s<>]+\.[^@\s<>]+$")


def decode_key(value: str) -> bytes:
    """Decode a base64 (standard or URL-safe, padding optional) key string."""
    raw = value.strip()
    if not raw:
        raise ValueError("empty key")
    padded = raw + "=" * (-len(raw) % 4)
    try:
        if "-" in raw or "_" in raw:
            return base64.urlsafe_b64decode(padded.encode("ascii"))
        return base64.b64decode(padded.encode("ascii"), validate=True)
    except (binascii.Error, UnicodeEncodeError, ValueError) as exc:
        raise ValueError("key must be base64 encoded") from exc


def _normalize_origin(value: str) -> str:
    origin = value.strip().rstrip("/")
    parts = urlsplit(origin)
    if (
        parts.scheme not in {"http", "https"}
        or not parts.netloc
        or parts.path
        or parts.query
        or parts.fragment
    ):
        raise ValueError(f"invalid origin {value!r}: expected scheme://host[:port]")
    return f"{parts.scheme}://{parts.netloc}".lower()


class Settings(BaseSettings):
    """Typed runtime configuration. See ``docs/deployment.md`` / ``.env.example`` for the full table."""

    # hide_input_in_errors: a validation error must never echo a secret (e.g. a malformed master key).
    model_config = SettingsConfigDict(
        env_prefix="VERDICTUM_", extra="ignore", env_file=None, hide_input_in_errors=True
    )

    env: Literal["development", "test", "production"] = "development"
    database_url: str = "sqlite:///./data/verdictum.db"
    master_key: SecretStr = SecretStr(DEV_MASTER_KEY)
    master_key_id: int = Field(default=1, ge=1, le=255)
    previous_master_keys: SecretStr | None = None
    storage_dir: Path = Path("./data/storage")
    allowed_origins: Annotated[list[str], NoDecode] = Field(
        default_factory=lambda: ["http://localhost:5173", "http://localhost:8080"]
    )
    public_url: str = "http://localhost:5173"
    cookie_secure: bool = False
    session_idle_minutes: int = Field(default=30, ge=1, le=24 * 60)
    session_absolute_hours: int = Field(default=12, ge=1, le=24 * 7)
    max_upload_mb: int = Field(default=25, ge=1, le=500)
    max_pages: int = Field(default=500, ge=1, le=10_000)
    max_json_body_bytes: int = Field(default=1_048_576, ge=1024)

    llm_provider: Literal["demo", "anthropic", "bedrock"] = "demo"
    anthropic_api_key: SecretStr | None = Field(
        default=None, validation_alias=AliasChoices("VERDICTUM_ANTHROPIC_API_KEY", "ANTHROPIC_API_KEY")
    )
    anthropic_model: str = "claude-opus-5-5"
    # Deployment default model per AI feature (verdictum.ai.model_choice); unset or empty = anthropic_model.
    # A firm administrator can override model and effort per feature (firms.ai_model_settings).
    ai_model_analysis: str | None = None
    ai_model_draft: str | None = None
    ai_model_revise: str | None = None
    ai_model_qa: str | None = None
    ai_model_ocr: str | None = None
    ai_effort_analysis: Effort = "high"
    ai_effort_draft: Effort = "high"
    ai_effort_revise: Effort = "high"
    ai_effort_qa: Effort = "medium"
    ai_effort_ocr: Effort = "low"
    # Prompt-cache lifetime of Q&A requests. "1h" keeps a case's documents cached between questions asked more
    # than 5 minutes apart (a 1-hour cache write costs 2x input instead of 1.25x); "5m" restores the API
    # default. Analysis, drafting and revision always use the 5-minute cache.
    ai_qa_cache_ttl: Literal["5m", "1h"] = "1h"
    ai_fallbacks: bool = True
    ai_context_token_budget: int = Field(default=150_000, ge=1_000)
    ai_max_output_tokens: int = Field(default=16_000, ge=256)
    # Maximum output tokens per call of one AI feature (verdictum.ai.model_choice.max_output_tokens); unset
    # or empty = ai_max_output_tokens. Analysis gets 32,000 by default (FU-4): its facts and issues steps can
    # need more than 16,000 on a large case. A value above 21,333 makes the provider stream the request.
    ai_max_output_tokens_analysis: int | None = Field(default=32_000, ge=256)
    ai_max_output_tokens_draft: int | None = Field(default=None, ge=256)
    ai_max_output_tokens_revise: int | None = Field(default=None, ge=256)
    ai_max_output_tokens_qa: int | None = Field(default=None, ge=256)
    ai_max_output_tokens_ocr: int | None = Field(default=None, ge=256)
    # Batch drafting (follow-up FU-8, verdictum.ai.batch): whether a firm administrator may let draft
    # generation use the Message Batches API (half price; results usually within an hour, at most 24 hours).
    # Off here: no new batch is submitted and the firm setting cannot be switched on; a batch already
    # submitted is still collected. Batches need the Claude API or the demo provider (never Amazon Bedrock).
    ai_batch_enabled: bool = True
    # How often a draft job that waits for its batch checks it (seconds). The job does not hold a worker or a
    # job lock while it waits.
    ai_batch_poll_seconds: int = Field(default=60, ge=5, le=3600)
    bedrock_region: str = "eu-central-1"

    ocr_engine: Literal["tesseract", "none"] = "tesseract"
    # Tesseract model allow-list (upper bound). Each document is OCR'd only with the models of its content
    # language (services.ingestion.ocr.resolve_ocr_languages), and a bare PageOcr uses the Hungarian models.
    ocr_languages: str = "hun+eng+hin+mar"
    # A second Tesseract reading of Marathi pages with the mar_best model, which corrects one letter confusion
    # of the main model (व read as ब) and nothing else (languages.OCR_CROSS_CHECKS). About one more Tesseract
    # run per scanned Marathi page. Skipped, with a warning, where mar_best is not installed.
    ocr_cross_check: bool = True
    ocr_vision_fallback: bool = False

    # Fixed rupees per US$ for the English, Hindi and Marathi interface, which show money amounts in rupees
    # (the Hungarian one keeps US$). Display only: AI costs and budgets stay stored, billed and exported in
    # US$. Default: 95.95, the last USD/INR quote found on 2026-10-28 (dated 2026-09-16) (verify). Below 100
    # a budget typed in whole rupees reads back exactly as typed (one cent < ₹1).
    usd_inr_rate: Decimal = Field(default=Decimal("95.95"), gt=0, le=1000, max_digits=8, decimal_places=4)

    # Outgoing e-mail over SMTP (services/mail.py). An empty host turns e-mail off (the default): nothing is
    # sent. Used for the AI budget alerts to a firm's administrators (services/budget_alerts.py), for the
    # e-mail to the lawyer whose batch draft is ready or failed (services/draft_emails.py) and for the hearing
    # reminders (services/hearing_reminders.py); invitation links
    # are still copied by hand. "starttls" upgrades a plain connection (port 587), "tls" connects with
    # TLS from the start (port 465), "none" sends in clear text (a relay on the same host only).
    smtp_host: str = ""
    smtp_port: int = Field(default=587, ge=1, le=65535)
    smtp_security: Literal["starttls", "tls", "none"] = "starttls"
    smtp_username: str = ""
    smtp_password: SecretStr | None = None
    smtp_from: str = ""
    smtp_timeout_seconds: float = Field(default=10.0, gt=0, le=120)

    # E-mail reminders of hearings (India profile; services/hearing_reminders.py), sent to the members of the
    # hearing's case who have it in their own calendar, when e-mail is on (smtp_host). The worker queues the
    # evening one once the local hour in the profile's timezone (Asia/Kolkata) has reached
    # hearing_reminder_hour (0-23) on the day before, and the morning one from hearing_morning_reminder_hour
    # (0-23) on the day itself (FU-51). These are the deployment defaults; a firm administrator can set the
    # firm's own hours (Admin > Settings, firms.hearing_reminder_hour and hearing_morning_reminder_hour) and
    # switch the morning one off.
    hearing_reminders_enabled: bool = True
    hearing_reminder_hour: int = Field(default=18, ge=0, le=23)
    hearing_morning_reminder_hour: int = Field(default=8, ge=0, le=23)

    # PDF export of drafts (services/pdf_export.py): LibreOffice (headless) converts the Word export to PDF.
    # The program: empty = find soffice (soffice.com on Windows) on PATH, then the default install
    # (C:\Program Files\LibreOffice\program\soffice.com on Windows, /usr/bin/soffice on Linux). Without it
    # PDF export is unavailable (503 pdf_unavailable; /api/meta reports pdf_export: false). A conversion that
    # takes longer than pdf_timeout_seconds is stopped; at most pdf_max_concurrent conversions run at once per
    # API process, and a request that waits longer than the timeout for its turn fails (503 pdf_failed).
    libreoffice_path: str = ""
    pdf_timeout_seconds: int = Field(default=60, ge=5, le=600)
    pdf_max_concurrent: int = Field(default=2, ge=1, le=16)

    worker_embedded: bool = False
    worker_poll_seconds: float = Field(default=2.0, gt=0, le=300)
    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"] = "INFO"
    rate_limit_enabled: bool = True
    # Only enable behind a reverse proxy you control (e.g. Caddy). X-Forwarded-For is client controlled
    # otherwise.
    trust_proxy_headers: bool = False
    trusted_proxy_count: int = Field(default=1, ge=1, le=10)

    _key_cache: dict[tuple[str, int], bytes] = PrivateAttr(default_factory=dict)

    # ------------------------------------------------------------------ validators
    @field_validator("allowed_origins", mode="before")
    @classmethod
    def _split_origins(cls, value: object) -> object:
        if isinstance(value, str):
            value = [item for item in value.split(",") if item.strip()]
        if isinstance(value, list | tuple):
            return [_normalize_origin(str(item)) for item in value]
        return value

    @field_validator(
        "ai_model_analysis", "ai_model_draft", "ai_model_revise", "ai_model_qa", "ai_model_ocr", mode="before"
    )
    @classmethod
    def _empty_model_is_unset(cls, value: object) -> object:
        # docker-compose passes an unset variable as "" (``${VERDICTUM_AI_MODEL_QA:-}``).
        if isinstance(value, str):
            return value.strip() or None
        return value

    @field_validator(
        "ai_max_output_tokens_analysis",
        "ai_max_output_tokens_draft",
        "ai_max_output_tokens_revise",
        "ai_max_output_tokens_qa",
        "ai_max_output_tokens_ocr",
        mode="before",
    )
    @classmethod
    def _empty_output_cap_is_unset(cls, value: object) -> object:
        # Empty means "use VERDICTUM_AI_MAX_OUTPUT_TOKENS" (``${VERDICTUM_AI_MAX_OUTPUT_TOKENS_QA:-}``).
        if isinstance(value, str):
            return value.strip() or None
        return value

    @field_validator("log_level", mode="before")
    @classmethod
    def _upper_log_level(cls, value: object) -> object:
        return value.upper() if isinstance(value, str) else value

    @field_validator("public_url")
    @classmethod
    def _strip_public_url(cls, value: str) -> str:
        return value.strip().rstrip("/")

    @field_validator("master_key")
    @classmethod
    def _validate_master_key(cls, value: SecretStr) -> SecretStr:
        decode_key(value.get_secret_value())  # raises ValueError on garbage
        return value

    @field_validator("smtp_host", "smtp_username", "smtp_from", "libreoffice_path")
    @classmethod
    def _strip_text(cls, value: str) -> str:
        return value.strip()

    @field_validator("smtp_host")
    @classmethod
    def _validate_smtp_host(cls, value: str) -> str:
        if value and (any(char.isspace() for char in value) or "/" in value):
            raise ValueError("VERDICTUM_SMTP_HOST must be a host name or IP address, without scheme or path")
        return value

    @field_validator("smtp_password", mode="before")
    @classmethod
    def _empty_password_is_unset(cls, value: object) -> object:
        # docker-compose passes an unset variable as "" (``${VERDICTUM_SMTP_PASSWORD:-}``).
        if isinstance(value, str) and not value:
            return None
        return value

    @field_validator("smtp_from")
    @classmethod
    def _validate_smtp_from(cls, value: str) -> str:
        if not value:
            return value
        _, address = parseaddr(value)
        if "\r" in value or "\n" in value or not _MAIL_ADDRESS_RE.fullmatch(address):
            raise ValueError(
                "VERDICTUM_SMTP_FROM must be an e-mail address, optionally with a name: "
                "Verdictum <noreply@example.com>"
            )
        return value

    @model_validator(mode="after")
    def _check_smtp(self) -> Self:
        if self.smtp_host and not self.smtp_from:
            raise ValueError("VERDICTUM_SMTP_FROM is required when VERDICTUM_SMTP_HOST is set")
        if bool(self.smtp_username) != (self.smtp_password is not None):
            raise ValueError("VERDICTUM_SMTP_USERNAME and VERDICTUM_SMTP_PASSWORD must be set together")
        return self

    # ------------------------------------------------------------------ derived properties
    @property
    def is_production(self) -> bool:
        return self.env == "production"

    @property
    def is_sqlite(self) -> bool:
        return self.database_url.lower().startswith("sqlite")

    @property
    def max_upload_bytes(self) -> int:
        return self.max_upload_mb * 1024 * 1024

    @property
    def mail_enabled(self) -> bool:
        """True when outgoing e-mail is configured (``VERDICTUM_SMTP_HOST`` is set)."""
        return bool(self.smtp_host)

    @property
    def uses_dev_master_key(self) -> bool:
        return self.master_key.get_secret_value().strip() == DEV_MASTER_KEY

    def master_key_bytes(self) -> bytes:
        return decode_key(self.master_key.get_secret_value())

    def master_keys(self) -> dict[int, bytes]:
        """All master keys by key id: the active key plus any retired keys (for decryption only)."""
        keys: dict[int, bytes] = {}
        if self.previous_master_keys is not None:
            for item in self.previous_master_keys.get_secret_value().split(","):
                item = item.strip()
                if not item:
                    continue
                key_id_text, sep, key_text = item.partition(":")
                if not sep or not key_id_text.strip().isdigit():
                    raise ValueError("VERDICTUM_PREVIOUS_MASTER_KEYS entries must look like 'id:base64key'")
                key_id = int(key_id_text)
                if not 1 <= key_id <= 255:
                    raise ValueError("master key ids must be between 1 and 255")
                keys[key_id] = decode_key(key_text)
        keys[self.master_key_id] = self.master_key_bytes()
        return keys

    def derived_key(self, purpose: str, key_id: int | None = None) -> bytes:
        """HKDF-SHA256 32-byte key for ``purpose`` (e.g. ``csrf``, ``file-encryption``, ``mfa-secrets``,
        ``tokens``)."""
        if not _PURPOSE_RE.fullmatch(purpose):
            raise ValueError(f"invalid key purpose {purpose!r}")
        kid = self.master_key_id if key_id is None else key_id
        cache_key = (purpose, kid)
        cached = self._key_cache.get(cache_key)
        if cached is not None:
            return cached
        masters = self.master_keys()
        if kid not in masters:
            raise KeyError(f"unknown master key id {kid}")
        derived = HKDF(
            algorithm=hashes.SHA256(),
            length=32,
            salt=_HKDF_SALT,
            info=f"verdictum:{purpose}".encode(),
        ).derive(masters[kid])
        self._key_cache[cache_key] = derived
        return derived

    def derived_keys(self, purpose: str) -> dict[int, bytes]:
        """Derived keys for ``purpose`` under every known master key id (decryption keyring)."""
        return {kid: self.derived_key(purpose, kid) for kid in self.master_keys()}

    def production_problems(self) -> list[str]:
        """Configuration problems that make the app refuse to start in production."""
        problems: list[str] = []
        try:
            key = self.master_key_bytes()
        except ValueError:
            key = b""
        if self.uses_dev_master_key:
            problems.append("VERDICTUM_MASTER_KEY is the public development key")
        if len(key) < MIN_MASTER_KEY_BYTES:
            problems.append(f"VERDICTUM_MASTER_KEY must decode to at least {MIN_MASTER_KEY_BYTES} bytes")
        try:
            self.master_keys()
        except ValueError as exc:
            problems.append(f"VERDICTUM_PREVIOUS_MASTER_KEYS is invalid: {exc}")
        if not self.cookie_secure:
            problems.append("VERDICTUM_COOKIE_SECURE must be true")
        if self.is_sqlite:
            problems.append("SQLite is not supported in production; use PostgreSQL")
        if not self.allowed_origins:
            problems.append("VERDICTUM_ALLOWED_ORIGINS must list the public origin(s)")
        insecure = [o for o in self.allowed_origins if not o.startswith("https://")]
        if insecure:
            problems.append(f"VERDICTUM_ALLOWED_ORIGINS must use https in production: {', '.join(insecure)}")
        if not self.public_url.startswith("https://"):
            problems.append("VERDICTUM_PUBLIC_URL must use https in production")
        if self.smtp_host and self.smtp_security == "none" and self.smtp_password is not None:
            problems.append("VERDICTUM_SMTP_SECURITY=none would send the SMTP password unencrypted")
        return problems


_override: Settings | None = None


@lru_cache(maxsize=1)
def _cached_settings() -> Settings:
    return Settings()


def get_settings() -> Settings:
    """Process-wide settings (cached). Honours :func:`override_settings` (tests)."""
    if _override is not None:
        return _override
    return _cached_settings()


def override_settings(settings: Settings | None) -> None:
    """Install (or with ``None`` remove) a settings instance returned by :func:`get_settings`. Tests only."""
    global _override
    _override = settings


def clear_settings_cache() -> None:
    _cached_settings.cache_clear()
