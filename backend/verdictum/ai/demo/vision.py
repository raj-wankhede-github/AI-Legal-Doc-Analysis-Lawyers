"""Simulated vision OCR of the offline demo provider (follow-up FU-30).

Ingestion calls :meth:`verdictum.ai.demo.DemoProvider.transcribe_page_image` behind exactly the gates of the
real provider (:func:`verdictum.services.ingestion.pipeline._vision_transcriber`): the deployment switch
``VERDICTUM_OCR_VISION_FALLBACK`` **and** the firm's switch (``firms.ocr_vision_fallback``), budget left, and
the same trigger (:class:`~verdictum.services.ingestion.ocr.PageOcr`: a page without a usable text layer that
Tesseract cannot read, because it is missing, switched off or has no model for the language, or reads below
the language's confidence threshold). The demo provider never looks at the image: it returns the fixed text
of the document's content language from :data:`VISION_TEXTS_FILE`, whose first line marks it as demo output
(``[DEMO]``, ``[DEMÓ]``, ``[डेमो]``), with a usage record of zero tokens. The call is therefore stored like a
real one (method ``vision``, an ``ocr.vision`` usage row) at a cost of $0, so no budget alert fires.

Sentence ends follow the language: the danda (``।``) in Hindi, the full stop in Marathi, Hungarian and
English. The texts are new demo content: the Hungarian sample fixtures and their golden snapshots do not use
them. The browser journey 50 reads the same file to compare the stored page text.
"""

from __future__ import annotations

from collections.abc import Mapping
from functools import cache
from importlib import resources
from types import MappingProxyType
from typing import Final

from pydantic import BaseModel, ConfigDict, field_validator

from verdictum.languages import CONTENT_LANGUAGES

VISION_TEXTS_PACKAGE: Final = "verdictum.ai.demo"
VISION_TEXTS_FILE: Final = "vision_texts.json"
FALLBACK_LANGUAGE: Final = "hu"
"""The text for a content language the file does not know (ingestion treats such a value as Hungarian)."""


class _VisionTexts(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    description: str
    texts: dict[str, str]

    @field_validator("texts")
    @classmethod
    def _one_text_per_content_language(cls, value: dict[str, str]) -> dict[str, str]:
        if sorted(value) != sorted(CONTENT_LANGUAGES):
            raise ValueError(
                f"expected one text for each of {sorted(CONTENT_LANGUAGES)}, got {sorted(value)}"
            )
        if not all(text.strip() for text in value.values()):
            raise ValueError("a demo vision text is empty")
        return value


@cache
def demo_vision_texts() -> Mapping[str, str]:
    """``{content language: page text}`` of :data:`VISION_TEXTS_FILE`, schema-checked (malformed: raises)."""
    raw = resources.files(VISION_TEXTS_PACKAGE).joinpath(VISION_TEXTS_FILE).read_text(encoding="utf-8")
    return MappingProxyType(dict(_VisionTexts.model_validate_json(raw).texts))


def demo_page_transcription(content_language: str) -> str:
    """The simulated vision text of a page of a ``content_language`` document (unknown code: Hungarian)."""
    texts = demo_vision_texts()
    return texts.get(content_language) or texts[FALLBACK_LANGUAGE]


__all__ = [
    "FALLBACK_LANGUAGE",
    "VISION_TEXTS_FILE",
    "VISION_TEXTS_PACKAGE",
    "demo_page_transcription",
    "demo_vision_texts",
]
