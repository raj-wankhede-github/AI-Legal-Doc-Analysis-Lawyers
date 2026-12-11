"""Jurisdiction content packs as plain data: taxonomy seeds, starter templates and their shared wording.

The India pack lives in :mod:`verdictum.legal_content.in_taxonomy` (``IN_TAXONOMY``),
:mod:`verdictum.legal_content.in_templates` (``IN_TEMPLATES``, general practice) and
:mod:`verdictum.legal_content.in_drt_templates` (``IN_DRT_TEMPLATES``, Debts Recovery Tribunal practice),
built with the helpers of :mod:`verdictum.legal_content.in_builders`. The Hungarian templates stay in
:mod:`verdictum.services.template_library`. Installing a pack into a firm is the job of
``verdictum.services.legal_profiles``; this package holds data only and imports no service or model code.

Every statutory or case-law reference in the India pack is marked "verify": an Indian advocate must confirm it
before any non-demo use. The Hindi and Marathi wording is machine-written and needs native review.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from types import MappingProxyType
from typing import Final


@dataclass(frozen=True)
class TaxonomySeed:
    """One taxonomy item a legal profile installs.

    ``labels`` maps a language code to the label in that language: ``en``, ``hi`` and ``mr`` for the India
    profile, ``hu`` and ``en`` for the Hungarian one. It is stored read-only and left out of the hash, so a
    seed can still be used as a set member or dict key.
    """

    kind: str
    key: str
    labels: Mapping[str, str] = field(hash=False)

    def __post_init__(self) -> None:
        object.__setattr__(self, "labels", MappingProxyType(dict(self.labels)))


STARTER_DISCLAIMERS: Final[Mapping[str, str]] = MappingProxyType(
    {
        "en": (
            "Starter template – must be reviewed by an advocate before use. Statutory references as of "
            "October 2026; verify against current law and local court practice."
        ),
        "hi": (
            "प्रारंभिक टेम्पलेट – उपयोग से पहले किसी अधिवक्ता द्वारा समीक्षा अनिवार्य है। वैधानिक संदर्भ "
            "अक्टूबर 2026 के अनुसार; वर्तमान कानून और स्थानीय न्यायालय प्रथा से सत्यापित करें।"
        ),
        "mr": (
            "प्रारंभिक नमुना – वापरण्यापूर्वी वकिलांकडून तपासणी आवश्यक. वैधानिक संदर्भ ऑक्टोबर 2026 नुसार; "
            "सध्याचा कायदा व स्थानिक न्यायालयीन पद्धतीशी पडताळून पाहा."
        ),
    }
)
"""The notice every starter template description starts with, per template language (machine-written; the
Hindi and Marathi text needs native review). It never goes into a fixed section, which would print it into the
legal document: the UI and the DOCX export show it instead."""


def strip_starter_disclaimer(description: str) -> str:
    """``description`` without a leading :data:`STARTER_DISCLAIMERS` text (in any language), stripped of the
    blank line after it; any other description is returned unchanged. Drafting leaves the notice out of the
    template purpose it gives the model, and a starter template marked as reviewed drops it."""
    for disclaimer in STARTER_DISCLAIMERS.values():
        if description.startswith(disclaimer):
            return description[len(disclaimer) :].strip()
    return description


GROUNDING_RULE_IN: Final[str] = (
    "Base every fact on the case documents and cite them; where a needed fact is missing write "
    "[[MISSING: short description in the output language]]; mark uncertain statutory references "
    "'(to be verified)' in the output language; never compute interest, court fees or limitation dates the "
    "documents do not state."
)
"""The last paragraph of every AI-section instruction of an India-profile template (instructions are English
whatever the template language; the drafting prompt sets the output language)."""

__all__ = ["GROUNDING_RULE_IN", "STARTER_DISCLAIMERS", "TaxonomySeed", "strip_starter_disclaimer"]
