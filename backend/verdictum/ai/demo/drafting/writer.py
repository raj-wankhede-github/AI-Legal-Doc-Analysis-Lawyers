"""The output builder of a draft section (:class:`Writer`), shared by both profiles."""

from __future__ import annotations

from dataclasses import dataclass, field

from verdictum.ai.demo.drafting.corpus import Hit, Value
from verdictum.ai.output_text import draft_texts
from verdictum.ai.schemas.common import SourceRef
from verdictum.ai.schemas.drafting import DraftParagraph, DraftSectionOutput, missing_markers


# =========================================================================== output builder
@dataclass
class Writer:
    paragraphs: list[DraftParagraph] = field(default_factory=list)
    missing: list[str] = field(default_factory=list)
    language: str = "hu"
    """Language of the default review notes (the draft's output language)."""

    def add(
        self,
        text: str,
        *hits: Hit | None,
        needs_review: bool = False,
        note: str | None = None,
    ) -> None:
        sources: list[SourceRef] = []
        seen: set[tuple[str, str]] = set()
        for hit in hits:
            if hit is None:
                continue
            source = hit.source()
            if source is not None and (source.ref, source.quote) not in seen:
                seen.add((source.ref, source.quote))
                sources.append(source)
        markers = missing_markers(text)
        for marker in markers:
            if marker not in self.missing:
                self.missing.append(marker)
        flagged = needs_review or bool(markers)
        if flagged and note is None and self.language != "hu":
            note = draft_texts(self.language).marker_note if markers else IN_REVIEW_NOTES[self.language]
        if flagged and note is None:
            note = "Hiányzó adatot tartalmaz." if markers else "Ellenőrizendő."
        self.paragraphs.append(
            DraftParagraph(
                text=text, sources=sources, needs_review=flagged, review_note=note if flagged else None
            )
        )

    def output(self) -> DraftSectionOutput:
        return DraftSectionOutput(paragraphs=self.paragraphs, missing_information=self.missing)


def _v(value: Value | None, marker: str) -> str:
    return value.text if value is not None else f"[[HIÁNYZÓ: {marker}]]"


def _h(value: Value | None) -> Hit | None:
    return value.hit if value is not None else None


# The review note of a flagged India-profile paragraph that has no note of its own, per draft language.
IN_REVIEW_NOTES: dict[str, str] = {"en": "To be checked.", "hi": "जाँच आवश्यक।", "mr": "तपासणी आवश्यक."}
