"""Shared API schemas (response shapes reused across feature routers)."""

from __future__ import annotations

import re
import uuid
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict

from verdictum.languages import ContentLanguage

_LABEL = r"[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?"
_EMAIL_RE = re.compile(r"^[^@\s<>\"'(),;:\\\[\]]{1,64}@" + _LABEL + r"(?:\." + _LABEL + r")+$")
_CONTROL_RE = re.compile(r"[\x00-\x1f\x7f]")


def normalize_email(value: str) -> str:
    """Trim + lowercase + syntax check (deliberately strict; no quoted local parts, no IP literals)."""
    email = value.strip().lower()
    if len(email) > 254 or not _EMAIL_RE.fullmatch(email):
        raise ValueError("invalid_email")
    return email


def clean_text(value: str) -> str:
    """Strip surrounding whitespace and remove ASCII control characters (keeps newlines out of names)."""
    return _CONTROL_RE.sub("", value).strip()


class APIModel(BaseModel):
    """Base for response models built from ORM objects."""

    model_config = ConfigDict(from_attributes=True)


class UserRef(APIModel):
    id: uuid.UUID
    full_name: str
    email: str


class Paginated[T](BaseModel):
    items: list[T]
    total: int


class ErrorDetail(BaseModel):
    code: str
    message: str
    details: dict[str, Any] | None = None


class ErrorBody(BaseModel):
    error: ErrorDetail
    request_id: str | None = None


class TaxItem(APIModel):
    """A taxonomy item for pickers. Display chain: UI language → ``en`` → ``hu`` (``label_hu`` mirrors
    ``label_en`` for non-Hungarian profiles); ``label_hi``/``label_mr`` are optional."""

    key: str
    label_hu: str
    label_en: str
    label_hi: str | None
    label_mr: str | None


class TaxonomyGroups(BaseModel):
    case_types: list[TaxItem]
    procedural_stages: list[TaxItem]
    objectives: list[TaxItem]


class TaxonomyResponse(TaxonomyGroups):
    """Active items for pickers. ``inactive`` holds the deactivated items, only so that existing
    cases and templates that keep such a key can show its label; they are never offered."""

    inactive: TaxonomyGroups


class DirectoryUser(APIModel):
    id: uuid.UUID
    full_name: str
    email: str
    role: Literal["admin", "lawyer", "assistant"]


class MetaResponse(BaseModel):
    version: str
    llm_provider: str
    model: str
    demo_mode: bool
    ocr_engine: str
    max_upload_mb: int
    # Content languages whose scanned pages Tesseract can read in this deployment (upload hints only:
    # text-layer PDFs and DOCX files need no OCR model).
    ocr_content_languages: list[ContentLanguage]
    # Deployment-level vision fallback (VERDICTUM_OCR_VISION_FALLBACK; simulated by the demo provider since
    # FU-30); each firm has its own switch as well.
    ocr_vision_fallback: bool
    # Fixed rupees per US$ (VERDICTUM_USD_INR_RATE): the English, Hindi and Marathi interface show the
    # stored US$ amounts in rupees at this rate. API amounts and CSV exports stay in US$.
    usd_inr_rate: float
    # Whether this deployment sends e-mail (VERDICTUM_SMTP_HOST set): a lawyer is told that a batch draft
    # (FU-8) is ready by e-mail only then.
    email_enabled: bool = False
    # Whether this deployment can export drafts as PDF (LibreOffice found; VERDICTUM_LIBREOFFICE_PATH): the
    # draft editor of India-profile firms disables its PDF items otherwise.
    pdf_export: bool = False


class HealthResponse(BaseModel):
    status: Literal["ok"] = "ok"


class ReadyResponse(BaseModel):
    status: Literal["ok"] = "ok"
    db: Literal["ok"] = "ok"


class StrictRequest(BaseModel):
    """Base for request bodies: unknown fields are rejected (no mass assignment surprises)."""

    model_config = ConfigDict(extra="forbid", str_max_length=100_000)
