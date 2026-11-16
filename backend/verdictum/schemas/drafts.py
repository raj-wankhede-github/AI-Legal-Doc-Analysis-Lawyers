"""API schemas of drafts and draft versions (spec §5 "Drafts", content shape spec §8).

``DraftVersion.content`` is returned as stored::

    {"sections": [{"key", "title", "kind": "ai"|"fixed", "paragraphs": [
        {"id": "p-<8 hex>", "text", "sources": [VerifiedSource],
         "support": "supported"|"unverified"|"no_source",
         "needs_review": bool, "review_note": str|null, "edited": bool}]}],
     "missing_information": [str],
     "review": {"paragraphs_total", "supported", "unverified", "no_source", "fixed", "needs_review",
                "flagged"},
     "context": {"included_passages", "total_passages", "truncated", "excluded_duplicates"} | null,
     "generation": {"model", "prompt_version", "template_version"} | null}

``review.supported/unverified/no_source`` count paragraphs of AI sections, ``review.fixed`` the paragraphs of
fixed (template) sections, so the four add up to ``paragraphs_total``. ``review.flagged`` is the number of
paragraphs the UI flags (spec §8): AI paragraphs with ``needs_review`` or support other than ``supported``,
and
fixed paragraphs with ``needs_review`` (e.g. an unknown placeholder or a missing case field).
"""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Annotated, Any, Literal

from pydantic import AfterValidator, BaseModel, Field, StringConstraints

from verdictum.schemas.common import APIModel, StrictRequest, UserRef
from verdictum.schemas.templates import SectionKey, clean_line, clean_multiline

MAX_FEEDBACK = 4000
MAX_INSTRUCTIONS = 4000
MAX_TITLE = 300
MAX_PARAGRAPH_TEXT = 20_000
MAX_EDIT_SECTIONS = 50
MAX_EDIT_PARAGRAPHS = 500
MAX_REVISE_SECTIONS = 20
PARAGRAPH_ID_PATTERN = r"^p-[0-9a-f]{8}$"

DraftStatus = Literal["draft", "in_review", "final"]
GenerationState = Literal["idle", "running", "failed"]
VersionSource = Literal["ai_generate", "ai_revise", "manual_edit"]


def _non_blank(value: str) -> str:
    if not value:
        raise ValueError("must not be blank")
    return value


def _paragraph_text(value: str) -> str:
    # Keep the lawyer's text as typed, apart from newline normalisation and control characters.
    return clean_multiline(value)


Title = Annotated[str, Field(max_length=MAX_TITLE), AfterValidator(clean_line), AfterValidator(_non_blank)]
ParagraphId = Annotated[str, StringConstraints(pattern=PARAGRAPH_ID_PATTERN)]


# --------------------------------------------------------------------------- requests
class DraftCreate(StrictRequest):
    template_id: uuid.UUID
    title: Title | None = None
    instructions: (
        Annotated[str, Field(max_length=MAX_INSTRUCTIONS), AfterValidator(clean_multiline)] | None
    ) = None


class DraftRevise(StrictRequest):
    feedback: Annotated[
        str, Field(max_length=MAX_FEEDBACK), AfterValidator(clean_multiline), AfterValidator(_non_blank)
    ]
    section_keys: list[SectionKey] | None = Field(default=None, max_length=MAX_REVISE_SECTIONS)


class ParagraphEdit(StrictRequest):
    id: ParagraphId
    text: Annotated[str, Field(max_length=MAX_PARAGRAPH_TEXT), AfterValidator(_paragraph_text)]
    needs_review: bool | None = Field(
        default=None,
        description=(
            "Optional: false marks the paragraph as reviewed by the lawyer (ignored while the text still "
            "contains a [[HIÁNYZÓ: …]] marker); true flags it. Omitted: flags are kept, except that a flag "
            "caused only by a removed [[HIÁNYZÓ: …]] marker is cleared."
        ),
    )


class SectionEdit(StrictRequest):
    key: SectionKey
    paragraphs: list[ParagraphEdit] = Field(max_length=MAX_EDIT_PARAGRAPHS)


class DraftVersionCreate(StrictRequest):
    """Manual edit. Listed paragraphs get the given text (empty text removes the paragraph); paragraphs not
    listed are copied unchanged. Paragraph ids must exist in the base version, in the named section."""

    base_version_no: int = Field(ge=1)
    sections: list[SectionEdit] = Field(min_length=1, max_length=MAX_EDIT_SECTIONS)


class DraftUpdate(StrictRequest):
    title: Title | None = None
    status: DraftStatus | None = None


# --------------------------------------------------------------------------- responses
class TemplateRef(BaseModel):
    id: uuid.UUID
    name: str


class GenerationProgress(BaseModel):
    done: int
    total: int


class DraftSummary(APIModel):
    id: uuid.UUID
    case_id: uuid.UUID
    title: str
    template: TemplateRef
    status: DraftStatus
    current_version_no: int
    generation_state: GenerationState
    generation_progress: GenerationProgress
    generation_error_code: str | None
    generation_mode: Literal["standard", "batch"] = Field(
        description="batch: the pending generation runs through the Message Batches API (half price, usually "
        "within an hour, at most 24 hours; an e-mail when it is done); standard otherwise, also when idle."
    )
    created_at: datetime
    updated_at: datetime


class VersionInfo(BaseModel):
    version_no: int
    source: VersionSource
    feedback: str | None
    created_at: datetime
    created_by: UserRef


class DraftVersionOut(VersionInfo):
    content: dict[str, Any]


class DraftDetail(DraftSummary):
    versions: list[VersionInfo]
    current: DraftVersionOut | None


__all__ = [
    "MAX_FEEDBACK",
    "MAX_PARAGRAPH_TEXT",
    "PARAGRAPH_ID_PATTERN",
    "DraftCreate",
    "DraftDetail",
    "DraftRevise",
    "DraftStatus",
    "DraftSummary",
    "DraftUpdate",
    "DraftVersionCreate",
    "DraftVersionOut",
    "GenerationProgress",
    "ParagraphEdit",
    "SectionEdit",
    "TemplateRef",
    "VersionInfo",
]
