"""API schemas of drafting templates (``/api/templates``, spec §5).

Request bodies reject unknown fields (:class:`StrictRequest`). Field-level limits are enforced here (422
``validation_error``); rules that need the database or the whole template (unique section keys, firm taxonomy,
kind-specific required text, the template language allowed by the firm's legal profile) are enforced by
:mod:`verdictum.services.templates`.
"""

from __future__ import annotations

import re
import uuid
from datetime import datetime
from typing import Annotated, Literal

from pydantic import AfterValidator, BaseModel, Field, StringConstraints

from verdictum.languages import ContentLanguage
from verdictum.schemas.common import APIModel, StrictRequest

SECTION_KEY_PATTERN = r"^[a-z0-9_]{2,40}$"
SECTION_KEY_RE = re.compile(SECTION_KEY_PATTERN)
MAX_SECTIONS = 20
MAX_INSTRUCTIONS = 4000
MAX_FIXED_TEXT = 8000
MAX_NAME = 200
# A copy's requested name may be longer (original plus suffix); the server cuts it to MAX_NAME.
MAX_COPY_NAME_INPUT = 2 * MAX_NAME
MAX_DESCRIPTION = 2000
MAX_SECTION_TITLE = 200
MAX_TAXONOMY_KEY = 64

# Control characters except TAB and LF; CR is normalised to LF first.
_CONTROL_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")
_LINE_CONTROL_RE = re.compile(r"[\x00-\x1f\x7f]")


def clean_multiline(value: str) -> str:
    """Normalise newlines, drop control characters (keeps TAB/LF) and trailing whitespace around the text."""
    text = value.replace("\r\n", "\n").replace("\r", "\n")
    return _CONTROL_RE.sub("", text).strip()


def clean_line(value: str) -> str:
    """Single-line text: all control characters (incl. newlines) removed, surrounding whitespace stripped."""
    return _LINE_CONTROL_RE.sub(" ", value).strip()


def _non_blank(value: str) -> str:
    if not value:
        raise ValueError("must not be blank")
    return value


SectionKey = Annotated[str, StringConstraints(pattern=SECTION_KEY_PATTERN)]
SingleLine = Annotated[str, AfterValidator(clean_line)]
MultiLine = Annotated[str, AfterValidator(clean_multiline)]
TaxonomyKey = Annotated[str, StringConstraints(min_length=1, max_length=MAX_TAXONOMY_KEY)]
SectionKind = Literal["ai", "fixed"]


class TemplateSectionIn(StrictRequest):
    key: SectionKey = Field(description="Unique within the template; lowercase letters, digits, '_' (2-40).")
    title: Annotated[SingleLine, Field(max_length=MAX_SECTION_TITLE), AfterValidator(_non_blank)]
    kind: SectionKind
    instructions: Annotated[MultiLine, Field(max_length=MAX_INSTRUCTIONS)] = ""
    fixed_text: Annotated[MultiLine, Field(max_length=MAX_FIXED_TEXT)] = ""
    required: bool = True


class TemplateIn(StrictRequest):
    """Body of ``POST /api/templates`` and ``PUT /api/templates/{id}`` (PUT replaces the whole template).

    ``language`` (the language of the drafted document) must be one of the firm profile's output languages
    when it is set or changed; ``None`` means the firm's default language on create and "keep" on PUT.
    ``is_starter`` marks a template shipped with a legal profile; ``None`` means ``false`` on create and
    "keep" on PUT.
    """

    name: Annotated[SingleLine, Field(max_length=MAX_NAME), AfterValidator(_non_blank)]
    description: Annotated[MultiLine, Field(max_length=MAX_DESCRIPTION)] | None = None
    case_type: TaxonomyKey | None = None
    procedural_stage: TaxonomyKey | None = None
    objective: TaxonomyKey | None = None
    language: ContentLanguage | None = None
    is_active: bool = True
    is_starter: bool | None = None
    sections: list[TemplateSectionIn] = Field(min_length=1, max_length=MAX_SECTIONS)


class TemplateCopyIn(StrictRequest):
    """Optional body of ``POST /api/templates/{id}/copy``: the copy's name (the interface sends the original
    name with a suffix in the user's language, such as "(copy)"). It is cut to the name limit; without it
    the copy keeps the original's name."""

    name: Annotated[SingleLine, Field(max_length=MAX_COPY_NAME_INPUT), AfterValidator(_non_blank)] | None = (
        None
    )


class TemplateSectionOut(BaseModel):
    key: str
    title: str
    kind: SectionKind
    instructions: str
    fixed_text: str
    required: bool


class TemplateOut(APIModel):
    id: uuid.UUID
    name: str
    description: str | None
    case_type: str | None
    procedural_stage: str | None
    objective: str | None
    language: str
    is_active: bool
    is_starter: bool
    version: int
    sections: list[TemplateSectionOut]
    updated_at: datetime
    # How many drafts of the firm were made from the template, for firm admins (the editor offers the
    # permanent delete at 0); ``None`` for every other role.
    draft_count: int | None = None


__all__ = [
    "MAX_FIXED_TEXT",
    "MAX_INSTRUCTIONS",
    "MAX_SECTIONS",
    "SECTION_KEY_PATTERN",
    "SECTION_KEY_RE",
    "SectionKey",
    "TemplateCopyIn",
    "TemplateIn",
    "TemplateOut",
    "TemplateSectionIn",
    "TemplateSectionOut",
    "clean_line",
    "clean_multiline",
]
