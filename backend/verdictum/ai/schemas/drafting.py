"""Output schema of draft generation and revision (one template section per call)."""

from __future__ import annotations

import re

from pydantic import Field, model_validator

from verdictum.ai.schemas.common import OutputModel, SourceRef

MISSING_MARKER_PREFIX = "[[HIÁNYZÓ:"
# ``[[HIÁNYZÓ: description]]`` — case-insensitive, tolerant of spacing ("[[ hiányzó : …]]").
MISSING_MARKER_RE = re.compile(r"\[\[\s*hiányzó\s*:(?P<what>[^\]]*)\]\]", re.IGNORECASE)


def has_missing_marker(text: str) -> bool:
    """True if ``text`` contains a ``[[HIÁNYZÓ: …]]`` placeholder."""
    return MISSING_MARKER_RE.search(text) is not None


def missing_markers(text: str) -> list[str]:
    """The descriptions inside every ``[[HIÁNYZÓ: …]]`` placeholder of ``text`` (stripped)."""
    return [m.group("what").strip() for m in MISSING_MARKER_RE.finditer(text)]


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
        # A placeholder always needs the lawyer's attention, whatever the model said.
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
