"""Fixed texts the AI layer writes into prompts and results, per language (design D13).

* Prompt fill-ins (:data:`NOT_PROVIDED`, :data:`NOTHING`, :data:`NO_GUIDANCE`) are written in the language of
  a profile's prompt instructions (``languages.ProfileSpec.metadata_labels``): Hungarian for the Hungarian
  profile, exactly the texts its prompts always got, and English for the India profile, whose prompt
  instructions are English whatever the output language.
* :data:`DRAFT_TEXTS` holds the notes and placeholders the drafting service itself writes into a draft, in the
  draft's output language. Missing-data markers use ``languages.missing_marker`` (``[[HIÁNYZÓ: …]]`` for
  Hungarian, ``[[MISSING: …]]`` otherwise).

The Hindi and Marathi texts are machine-written and need review by a native speaker (verify).
"""

from __future__ import annotations

import re
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Final, Literal

MetadataLabels = Literal["hu", "en"]
"""Language of the prompt instructions and their fill-ins (``ProfileSpec.metadata_labels``)."""

# --------------------------------------------------------------------------- prompt fill-ins
NOT_PROVIDED: Final[Mapping[MetadataLabels, str]] = {"hu": "(nincs megadva)", "en": "(not provided)"}
"""An empty case field or template purpose."""
NOTHING: Final[Mapping[MetadataLabels, str]] = {"hu": "(nincs)", "en": "(none)"}
"""An empty drafting input (guidance, analysis results, previous sections, section instructions)."""
NO_GUIDANCE: Final[Mapping[MetadataLabels, str]] = {
    "hu": "(nincs külön ügyvédi iránymutatás)",
    "en": "(no specific guidance from the advocate)",
}
"""Analysis without guidance from the lawyer."""

# --------------------------------------------------------------------------- texts written into drafts
DEFAULT_MARKER_NOTE: Final = "Hiányzó adatot tartalmaz."
LAWYER_FLAG_NOTE: Final = "Az ügyvéd felülvizsgálatra jelölte."


@dataclass(frozen=True)
class DraftTexts:
    """The notes and placeholders the drafting service writes into a draft, in one draft language."""

    marker_note: str  # review note of a paragraph whose only issue is a missing-data marker
    lawyer_flag_note: str  # review note when the lawyer flags a paragraph by hand
    unknown_placeholder: str  # prefix of the note listing unknown template placeholders
    missing_case_data: str  # prefix of the note listing empty case fields a fixed section needs
    full_stop: str  # the sentence end the service adds to a note: the danda in Hindi, "." otherwise
    failed_section: str  # marker description of an optional AI section that failed ({title})
    failed_note: str  # its review note ({code})
    failed_missing: str  # its missing-information line ({title})
    # review note of a section the model declined in a batch and a direct call wrote (FU-20)
    batch_retry_note: str


DRAFT_TEXTS: Final[Mapping[str, DraftTexts]] = {
    "hu": DraftTexts(
        marker_note=DEFAULT_MARKER_NOTE,
        lawyer_flag_note=LAWYER_FLAG_NOTE,
        unknown_placeholder="Ismeretlen helyőrző a sablonban: ",
        missing_case_data="Az ügy adataiból hiányzik: ",
        full_stop=".",
        failed_section="{title} – a szakaszt az MI nem tudta elkészíteni, kézi kidolgozás szükséges",
        failed_note="Az MI-generálás sikertelen ({code}); a szakaszt kézzel kell elkészíteni.",
        failed_missing="{title}: a szakasz kidolgozása",
        batch_retry_note=(
            "A kötegelt kérést a modell elutasította; a szakaszt egy közvetlen kérés írta meg, szokásos áron."
        ),
    ),
    "en": DraftTexts(
        marker_note="Contains missing information.",
        lawyer_flag_note="Flagged for review by the advocate.",
        unknown_placeholder="Unknown placeholder in the template: ",
        missing_case_data="Missing from the case data: ",
        full_stop=".",
        failed_section="{title} – the AI could not write this section; it must be drafted by hand",
        failed_note="AI generation failed ({code}); the section must be written by hand.",
        failed_missing="{title}: drafting of the section",
        batch_retry_note=(
            "The model declined this section in the batch request; a direct request wrote it, at the normal "
            "price."
        ),
    ),
    "hi": DraftTexts(
        marker_note="इसमें अनुपलब्ध जानकारी है।",
        lawyer_flag_note="अधिवक्ता ने समीक्षा के लिए चिह्नित किया।",
        unknown_placeholder="टेम्पलेट में अज्ञात प्लेसहोल्डर: ",
        missing_case_data="मामले के विवरण में अनुपलब्ध: ",
        full_stop="।",
        failed_section="{title} – यह खंड AI नहीं लिख सका; इसे हाथ से तैयार करना होगा",
        failed_note="AI निर्माण विफल रहा ({code}); यह खंड हाथ से लिखना होगा।",
        failed_missing="{title}: खंड का प्रारूपण",
        batch_retry_note="बैच अनुरोध में मॉडल ने यह खंड अस्वीकार किया; इसे सामान्य कीमत पर एक सीधे अनुरोध ने लिखा।",
    ),
    "mr": DraftTexts(
        marker_note="यात अनुपलब्ध माहिती आहे.",
        lawyer_flag_note="वकिलांनी तपासणीसाठी चिन्हांकित केले.",
        unknown_placeholder="नमुन्यात अज्ञात प्लेसहोल्डर: ",
        missing_case_data="प्रकरणाच्या तपशिलात अनुपलब्ध: ",
        full_stop=".",
        failed_section="{title} – हा विभाग AI लिहू शकले नाही; तो हाताने तयार करावा लागेल",
        failed_note="AI निर्मिती अयशस्वी ({code}); हा विभाग हाताने लिहावा लागेल.",
        failed_missing="{title}: विभागाचा मसुदा तयार करणे",
        batch_retry_note="बॅच विनंतीत मॉडेलने हा विभाग नाकारला; तो नेहमीच्या किमतीत थेट विनंतीने लिहिला.",
    ),
}
"""Per draft language (``hu``, ``en``, ``hi``, ``mr``)."""


def draft_texts(language: str) -> DraftTexts:
    """The drafting texts of ``language`` (Hungarian for an unknown code, as ``languages.missing_marker``)."""
    return DRAFT_TEXTS.get(language, DRAFT_TEXTS["hu"])


# A sentence end: full stop, question or exclamation mark, ellipsis, danda or double danda, optionally
# followed by closing quotes or brackets.
_SENTENCE_END_RE = re.compile(r"[.!?\u2026\u0964\u0965][\"'\u201d\u2019\u00bb)\]]*$")


def as_sentence(text: str, language: str) -> str:
    """``text`` ending with a sentence end: the full stop of ``language`` (:attr:`DraftTexts.full_stop`) is
    added when it has none, so notes joined one after another (a Word comment) do not run into each other.
    Idempotent; an empty text stays empty."""
    stripped = text.rstrip()
    if not stripped or _SENTENCE_END_RE.search(stripped):
        return stripped
    return stripped + draft_texts(language).full_stop


__all__ = [
    "DEFAULT_MARKER_NOTE",
    "DRAFT_TEXTS",
    "LAWYER_FLAG_NOTE",
    "NOTHING",
    "NOT_PROVIDED",
    "NO_GUIDANCE",
    "DraftTexts",
    "MetadataLabels",
    "as_sentence",
    "draft_texts",
]
