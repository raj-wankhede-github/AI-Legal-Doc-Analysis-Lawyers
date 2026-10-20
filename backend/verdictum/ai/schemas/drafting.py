"""Output schema of draft generation and revision (one template section per call)."""

from __future__ import annotations

import re

from pydantic import Field, model_validator

from verdictum.ai.schemas.common import OutputModel, SourceRef
from verdictum.languages import MISSING_MARKER_KEYWORDS, is_content_language

MISSING_MARKER_PREFIX = "[[HIÁNYZÓ:"
# A missing-data placeholder: ``[[HIÁNYZÓ: description]]`` (Hungarian drafts), ``[[MISSING: description]]``
# (every other language) or a localised keyword that starts with a Devanagari letter, such as
# ``[[अनुपलब्ध: पत्ता]]`` or ``[[माहिती उपलब्ध नाही: तारीख]]`` (Hindi and Marathi drafts may translate the
# keyword the prompt asks for). Case-insensitive, tolerant of spacing ("[[ hiányzó : …]]"). Hungarian
# keywords are Latin, so Hungarian text matches exactly as before.
MISSING_MARKER_RE = re.compile(
    r"\[\[\s*(?:hiányzó|missing|[\u0900-\u097f][\u0900-\u097f\u200c\u200d ]{0,39})\s*:(?P<what>[^\]]*)\]\]",
    re.IGNORECASE,
)
# The same markers, but only those whose keyword starts with a Devanagari letter (normalised below).
_DEVANAGARI_MARKER_RE = re.compile(
    r"\[\[\s*[\u0900-\u097f][\u0900-\u097f\u200c\u200d ]{0,39}\s*:(?P<what>[^\]]*)\]\]"
)


def has_missing_marker(text: str) -> bool:
    """True if ``text`` contains a missing-data placeholder (``[[HIÁNYZÓ: …]]``, ``[[MISSING: …]]`` or a
    Devanagari keyword)."""
    return MISSING_MARKER_RE.search(text) is not None


def missing_markers(text: str) -> list[str]:
    """The descriptions inside every missing-data placeholder of ``text`` (stripped)."""
    return [m.group("what").strip() for m in MISSING_MARKER_RE.finditer(text)]


def missing_marker_prefix(language: str) -> str:
    """How a placeholder written in ``language`` starts: ``[[HIÁNYZÓ:`` for Hungarian (and unknown codes, as
    :func:`verdictum.languages.missing_marker`), ``[[MISSING:`` for every other language."""
    keyword = MISSING_MARKER_KEYWORDS[language] if is_content_language(language) else "HIÁNYZÓ"
    return f"[[{keyword}:"


def normalize_missing_markers(text: str, language: str) -> str:
    """Rewrite every placeholder with a Devanagari keyword to ``[[MISSING: <description>]]``.

    Non-Hungarian drafts are stored with one marker form, whatever keyword the model wrote, so the editor, the
    DOCX export and the missing-information list all see the same thing. Hungarian text (``language ==
    "hu"``) is returned unchanged.
    """
    if language == "hu":
        return text
    return _DEVANAGARI_MARKER_RE.sub(lambda m: f"[[MISSING: {m.group('what').strip()}]]", text)


class DraftParagraph(OutputModel):
    text: str = Field(
        description=(
            "The paragraph in formal Hungarian legal style. Where a needed fact is not in the documents, "
            "write a placeholder [[HIÁNYZÓ: short description]] instead of inventing it."
        )
    )
    sources: list[SourceRef] = Field(
        description=(
            "Passages supporting the facts stated in this paragraph, with verbatim quotes. Empty for purely "
            "legal reasoning, procedural statements or formulas."
        )
    )
    needs_review: bool = Field(
        description=(
            "True if the paragraph contains a [[HIÁNYZÓ: …]] placeholder, relies on an assumption, uncertain "
            "legal citation or conflicting documents, or states a fact without a source."
        )
    )
    review_note: str | None = Field(
        description="Short Hungarian note for the reviewing lawyer explaining what to check; null if none."
    )

    @model_validator(mode="after")
    def _flag_missing_information(self) -> DraftParagraph:
        # A placeholder always needs the lawyer's attention, whatever the model said. The note is replaced
        # by the drafting service for drafts in other languages (it does not know the language here).
        if has_missing_marker(self.text) and not self.needs_review:
            self.needs_review = True
            if not self.review_note:
                self.review_note = "Hiányzó adatot tartalmaz."
        return self


class DraftSectionOutput(OutputModel):
    """One section of a draft (generation and revision use the same shape)."""

    paragraphs: list[DraftParagraph] = Field(description="The section's paragraphs in order.")
    missing_information: list[str] = Field(
        description=(
            "Every fact the section needs that the documents do not contain (one Hungarian line each, "
            "matching the [[HIÁNYZÓ: …]] placeholders)."
        )
    )
