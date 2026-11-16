"""API schemas of the guided analysis endpoints (spec §5 "Analysis").

``AnalysisRun.result`` is the *verified* model output (spec §8): the step's output schema
(:mod:`verdictum.ai.schemas.analysis`) where every ``sources`` list holds verified sources and its owner has a
``support`` value, plus a top-level ``review`` summary. It is returned as stored (a JSON object) because its
shape depends on the step.
"""

from __future__ import annotations

import re
import uuid
from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field, field_validator

from verdictum.schemas.common import StrictRequest, UserRef

AnalysisStep = Literal["facts", "issues", "evidence"]
AnalysisStatus = Literal["queued", "running", "succeeded", "failed"]

MAX_INSTRUCTIONS_CHARS = 4000
_CONTROL_EXCEPT_NEWLINE_TAB_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")


def clean_multiline(value: str) -> str:
    """Normalise newlines, drop control characters (newline and tab are kept) and trim."""
    text = value.replace("\r\n", "\n").replace("\r", "\n")
    return _CONTROL_EXCEPT_NEWLINE_TAB_RE.sub("", text).strip()


class AnalysisRequest(StrictRequest):
    """``POST /api/cases/{case_id}/analyses``."""

    step: AnalysisStep
    instructions: str | None = Field(
        default=None,
        max_length=MAX_INSTRUCTIONS_CHARS,
        description="Optional guidance from the lawyer for this step (plain text, max 4000 characters).",
    )

    @field_validator("instructions")
    @classmethod
    def _clean_instructions(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = clean_multiline(value)
        return cleaned or None


class ContextInfo(BaseModel):
    """Which part of the case documents the AI call could include (never silently truncated)."""

    included_passages: int
    total_passages: int
    truncated: bool
    estimated_tokens: int
    # Documents left out as possible duplicates of a document still in the case (0 in runs before FU-36).
    excluded_duplicates: int = 0


class UsageSummary(BaseModel):
    """Token usage and cost of the AI call linked to a run (``cost_usd`` in USD, 6 decimal places)."""

    input_tokens: int
    output_tokens: int
    cost_usd: float


class AnalysisRunSummary(BaseModel):
    id: uuid.UUID
    step: AnalysisStep
    status: AnalysisStatus
    created_at: datetime
    completed_at: datetime | None
    created_by: UserRef
    error_code: str | None


class AnalysisRunDetail(AnalysisRunSummary):
    case_id: uuid.UUID
    instructions: str | None
    result: dict[str, Any] | None
    context_info: ContextInfo | None
    model: str | None
    prompt_version: str | None
    usage: UsageSummary | None
    error_message: str | None
    started_at: datetime | None
