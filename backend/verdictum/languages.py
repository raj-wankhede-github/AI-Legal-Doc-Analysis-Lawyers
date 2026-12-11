"""Language and legal-profile registry: the one place that maps a code to its behaviour.

Vocabulary (used the same way in code, API and docs):

* **legal profile** (``hu``, ``in``, ``firms.legal_profile``): the jurisdiction pack of a firm. It selects the
  allowed document and output languages, the timezone, the prompt set and the schema wording;
* **content language** (``hu``, ``en``, ``hi``, ``mr``; ``documents.content_language``,
  ``cases.content_language``, ``chunks.language``): the language of a document's text. It decides the OCR
  models, the stored page label and the search configuration;
* **output language**: the language the AI writes in, derived by :func:`output_language_for`;
* **UI locale** (``users.locale``): the interface language only. It never changes AI output.

Rows store only the codes. Everything a code means lives in the constants below, so profile behaviour cannot
be changed through the database or the API. Every value that reaches Tesseract, a prompt or SQL comes from
these constants, never from a request.
"""

from __future__ import annotations

import re
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Final, Literal, TypeGuard

ContentLanguage = Literal["hu", "en", "hi", "mr"]
CONTENT_LANGUAGES: Final[tuple[ContentLanguage, ...]] = ("hu", "en", "hi", "mr")
LegalProfile = Literal["hu", "in"]
LEGAL_PROFILES: Final[tuple[LegalProfile, ...]] = ("hu", "in")
UI_LOCALES: Final[tuple[str, ...]] = ("hu", "en", "hi", "mr")
Script = Literal["latin", "deva"]
SCRIPT_OF: Final[Mapping[ContentLanguage, Script]] = {
    "hu": "latin",
    "en": "latin",
    "hi": "deva",
    "mr": "deva",
}


@dataclass(frozen=True)
class ProfileSpec:
    """What a legal profile allows and selects (see the module docstring)."""

    code: LegalProfile
    document_languages: tuple[ContentLanguage, ...]
    output_languages: tuple[ContentLanguage, ...]
    # The firm default content language is chosen from output_languages (HU: only "hu").
    default_content_language: ContentLanguage
    timezone: str
    prompt_suffix: str
    metadata_labels: Literal["hu", "en"]
    # firms.ocr_vision_fallback of NEW firms. Existing firms were backfilled to true (today's behaviour).
    vision_fallback_default: bool
    # Court details of a case, the hearing diary, the calendar and the hearing reminders (India only, the
    # owner's decision of 2026-11-16).
    hearing_diary: bool = False


PROFILES: Final[Mapping[LegalProfile, ProfileSpec]] = {
    "hu": ProfileSpec(
        code="hu",
        document_languages=("hu", "en"),
        output_languages=("hu",),
        default_content_language="hu",
        timezone="Europe/Budapest",
        prompt_suffix="",
        metadata_labels="hu",
        vision_fallback_default=True,
    ),
    # Vision OCR is off for new Indian firms: it is charged per page and sends page images to the AI
    # provider (DPDP Act 2023). The firm admin can switch it on.
    "in": ProfileSpec(
        code="in",
        document_languages=("en", "hi", "mr"),
        output_languages=("en", "hi", "mr"),
        default_content_language="en",
        timezone="Asia/Kolkata",
        prompt_suffix="_in",
        metadata_labels="en",
        vision_fallback_default=False,
        hearing_diary=True,
    ),
}


def profile_spec(code: str | None) -> ProfileSpec:
    """The profile for ``code``; an unknown code or ``None`` gives the Hungarian profile (as before)."""
    return PROFILES[code] if is_legal_profile(code) else PROFILES["hu"]


def default_language_choices(profile: str) -> tuple[ContentLanguage, ...]:
    """Languages a firm of ``profile`` may choose as its default content language."""
    return profile_spec(profile).output_languages


def is_content_language(value: object) -> TypeGuard[ContentLanguage]:
    return isinstance(value, str) and value in CONTENT_LANGUAGES


def is_legal_profile(value: object) -> TypeGuard[LegalProfile]:
    return isinstance(value, str) and value in LEGAL_PROFILES


# --------------------------------------------------------------------------- OCR
# Tesseract models per content language, primary model first. At most two models per document: every model
# adds recognition time to every page. "hu" is exactly the value used before content languages existed.
TESSERACT_LANGUAGES: Final[Mapping[ContentLanguage, tuple[str, ...]]] = {
    "hu": ("hun", "eng"),
    "en": ("eng",),
    "hi": ("hin", "eng"),
    "mr": ("mar", "eng"),
}
# Shown to the vision model outside any tag. "hu" keeps the Tesseract string (today's prompt, byte-identical).
VISION_LANGUAGE_HINTS: Final[Mapping[ContentLanguage, str | None]] = {
    "hu": None,
    "en": "English",
    "hi": "Hindi (Devanagari script), with some English",
    "mr": "Marathi (Devanagari script), possibly with Hindi and English",
}
# Mean Tesseract confidence below which a page counts as low confidence (and vision may re-read it). It is
# also the bar a Tesseract re-read must reach to replace a broken hi/mr text layer (extract_pdf, D10).
# Every language started at 60. hi and mr were calibrated on 2026-10-27 in the api image (Tesseract 5.3.0,
# Debian "fast" hin/mar models) on the OCR proof pages (samples/ocr-smoke): hi_clean reads at 91.8 (gate CER
# 0.0058), mr_clean at 94.2 (0.0015), the Indian demo memo (samples/in/03) at 91.9. mr_degraded reads at 92.7
# with gate CER 0.0061, within the 5 % target, so it stays above the threshold (a value between 92.7 and 94.2
# would flag the demo memo and hi_clean). On renders of hi_clean and mr_clean degraded further (75-200 DPI,
# skew, blur, grain, JPEG; 22 settings x 5 seeded noise draws = 220 readings) the mean confidence does not
# separate readings within the 5 % target from worse ones: they overlap between 83.4 and 88.4, and a reading
# that lost a whole line still scored 87.2 (CER 0.098). 83 misclassifies the fewest: no reading within 5 % is
# flagged, 8 of the 68 worse ones (CER 0.05 to 0.10, confidence 83.6 to 88.4) are not. Since 2026-11-03
# (OB-1) the image reads Hindi with the tessdata_best script/Devanagari model under the name hin: hi_clean
# reads at 94.2 (gate CER 0.0058). The sweep above used the Debian "fast" hin model; on a small sample with
# the Devanagari model (16 further degraded renders of hi_clean, 75-200 DPI) 83 still separated the readings:
# none within 5 % below 92.4, all 4 worse ones (CER 0.055 to 0.24) at 82.1 or below.
LOW_CONFIDENCE_THRESHOLDS: Final[Mapping[ContentLanguage, float]] = {
    "hu": 60.0,
    "en": 60.0,
    "hi": 83.0,
    "mr": 83.0,
}
# Content languages whose Tesseract page text gets each "|" read for a danda turned back into the danda
# (text.scripts.restore_ocr_danda; vision text is left as read, its prompt writes the danda and " | " between
# table cells). Hindi only: Marathi ends sentences with the full stop, so a "|" in Marathi OCR text is left as
# read; Hungarian and English OCR text is never changed.
OCR_DANDA_LANGUAGES: Final[frozenset[ContentLanguage]] = frozenset({"hi"})


@dataclass(frozen=True)
class OcrCrossCheck:
    """A second Tesseract reading of a page that corrects named letter confusions of the main model only.

    ``model`` is the installed model of the second reading; ``letters`` the (main model's letter, right
    letter) pairs that may be corrected (services.ingestion.ocr.cross_check_text). Nothing else of the second
    reading is used: the page text, its lines and its confidence stay those of the main model.
    """

    model: str
    letters: tuple[tuple[str, str], ...]


# Content languages whose Tesseract page text gets a cross-check (VERDICTUM_OCR_CROSS_CHECK). Marathi: the
# Debian "fast" mar model reads व as ब where the loop of व is filled in (ink spread of a photocopy or fax, a
# blurred 150 DPI scan); the tessdata_best mar model, installed in the image as mar_best, reads most of those
# letters right but more of the other letters wrong (character error rate 3.9 % instead of 3.0 %), so it only
# decides ब against व. Measured on 2026-12-11 on 159 hand-corrected lines of real Marathi scans (5 pages of an
# advocate's own files, not in the repository; 26 doubtful letters settled in a blind check): the fast model
# read 13 of the 152 व as ब; taking व where the best model reads व fixed 10 and changed none of the 88 real ब.
# Tesseract's Marathi word list instead (ब → व where only the व spelling is a word) turned real ब into व.
OCR_CROSS_CHECKS: Final[Mapping[ContentLanguage, OcrCrossCheck]] = {
    "mr": OcrCrossCheck(model="mar_best", letters=(("ब", "व"),)),
}


def tesseract_languages_for(allowed: str, content_language: str) -> str | None:
    """The Tesseract ``-l`` value for ``content_language`` within the deployment allow-list ``allowed``.

    ``allowed`` is the validated ``+``-separated allow-list (``VERDICTUM_OCR_LANGUAGES``). Returns ``None``
    when the primary model is not allowed: Tesseract is then not used for the document (with only ``eng`` it
    would produce garbage for Devanagari). Otherwise the allowed models of the table, in table order. Raises
    ``ValueError`` for an unknown content language (callers pass validated codes only).
    """
    if not is_content_language(content_language):
        raise ValueError(f"unknown content language {content_language!r}")
    allowed_codes = set(allowed.split("+"))
    wanted = TESSERACT_LANGUAGES[content_language]
    if wanted[0] not in allowed_codes:
        return None
    return "+".join(code for code in wanted if code in allowed_codes)


def tesseract_cross_check_for(allowed: str, content_language: str) -> str | None:
    """The ``-l`` value of the cross-check reading of ``content_language`` (``mr``: ``mar_best+eng``).

    ``None`` when the language has no cross-check or its primary model is not in the allow-list ``allowed``
    (then Tesseract does not read the document at all). The cross-check model itself is not part of the
    allow-list: ``VERDICTUM_OCR_CROSS_CHECK`` switches it. The other models of the language are taken as in
    :func:`tesseract_languages_for`, so both readings see the same languages.
    """
    check = OCR_CROSS_CHECKS.get(content_language) if is_content_language(content_language) else None
    primary = tesseract_languages_for(allowed, content_language)
    if check is None or primary is None:
        return None
    return "+".join((check.model, *primary.split("+")[1:]))


def ocr_content_languages(allowed: str, ocr_engine: str) -> list[ContentLanguage]:
    """Content languages whose primary Tesseract model is allowed (``[]`` unless the engine is Tesseract)."""
    if ocr_engine != "tesseract":
        return []
    allowed_codes = set(allowed.split("+"))
    return [code for code in CONTENT_LANGUAGES if TESSERACT_LANGUAGES[code][0] in allowed_codes]


# --------------------------------------------------------------------------- page labels
# Stored labels of PDF pages, in the document's language, always with Latin digits (they match page_no and
# keep citations simple). DOCX block labels ("¶ a–b") do not depend on the language.
PAGE_LABEL_TEMPLATES: Final[Mapping[ContentLanguage, str]] = {
    "hu": "{n}. oldal",
    "en": "Page {n}",
    "hi": "पृष्ठ {n}",
    "mr": "पृष्ठ {n}",  # the formal term; colloquial पान (verify with a native speaker)
}
_PAGE_LABEL_RE: Final = re.compile(r"^(?:(\d{1,6})\. oldal|Page (\d{1,6})|पृष्ठ ([0-9०-९]{1,6}))$")


def page_label(language: str, page_no: int) -> str:
    """Stored label of PDF page ``page_no``; an unknown language gives the Hungarian form."""
    template = PAGE_LABEL_TEMPLATES["hu"]
    if is_content_language(language):
        template = PAGE_LABEL_TEMPLATES[language]
    return template.format(n=page_no)


def parse_page_label(label: str) -> int | None:
    """Page number of a stored PDF page label of any language (``None`` for DOCX blocks and anything else)."""
    match = _PAGE_LABEL_RE.fullmatch(label)
    if match is None:
        return None
    digits = next(group for group in match.groups() if group is not None)
    return int(digits)  # int() reads Devanagari digits too


# --------------------------------------------------------------------------- search and output
SEARCH_PROFILE_OF: Final[Mapping[ContentLanguage, Literal["hungarian", "english", "deva"]]] = {
    "hu": "hungarian",
    "en": "english",
    "hi": "deva",
    "mr": "deva",
}
# The value of the $output_language prompt placeholder.
OUTPUT_LANGUAGE_NAMES: Final[Mapping[ContentLanguage, str]] = {
    "hu": "Hungarian",
    "en": "English",
    "hi": "Hindi (हिन्दी, Devanagari script)",
    "mr": "Marathi (मराठी, Devanagari script)",
}
UNCERTAIN_MARKERS: Final[Mapping[ContentLanguage, str]] = {
    "hu": "(ellenőrizendő)",
    "en": "(to be verified)",
    "hi": "(सत्यापन आवश्यक)",
    "mr": "(पडताळणी आवश्यक)",
}
MISSING_MARKER_KEYWORDS: Final[Mapping[ContentLanguage, str]] = {
    "hu": "HIÁNYZÓ",
    "en": "MISSING",
    "hi": "MISSING",
    "mr": "MISSING",
}
# Month names for long dates ("20 October 2026"); Latin digits are used for the day and the year.
MONTH_NAMES: Final[Mapping[ContentLanguage, tuple[str, ...]]] = {
    "hu": (
        "január", "február", "március", "április", "május", "június",
        "július", "augusztus", "szeptember", "október", "november", "december",
    ),
    "en": (
        "January", "February", "March", "April", "May", "June",
        "July", "August", "September", "October", "November", "December",
    ),
    "hi": (
        "जनवरी", "फ़रवरी", "मार्च", "अप्रैल", "मई", "जून",
        "जुलाई", "अगस्त", "सितंबर", "अक्टूबर", "नवंबर", "दिसंबर",
    ),
    "mr": (
        "जानेवारी", "फेब्रुवारी", "मार्च", "एप्रिल", "मे", "जून",
        "जुलै", "ऑगस्ट", "सप्टेंबर", "ऑक्टोबर", "नोव्हेंबर", "डिसेंबर",
    ),
}  # fmt: skip


def missing_marker(language: str, description: str) -> str:
    """``[[HIÁNYZÓ: x]]`` for Hungarian (and unknown codes), ``[[MISSING: x]]`` for the other languages."""
    keyword = MISSING_MARKER_KEYWORDS[language] if is_content_language(language) else "HIÁNYZÓ"
    return f"[[{keyword}: {description}]]"


def prompt_id(base: str, profile: str) -> str:
    """Prompt file id for ``profile``: ``analysis_facts`` (hu) or ``analysis_facts_in`` (in)."""
    return base + profile_spec(profile).prompt_suffix


def output_language_for(
    profile: str, *, case_language: str, template_language: str | None = None
) -> ContentLanguage:
    """The language the AI writes in.

    * ``hu`` profile: always ``hu`` (the HU prompts say "Answer in Hungarian");
    * ``in`` profile: drafting uses the template language when the profile allows it, else the case language;
      analysis and Q&A use the case language (pass no template language). A language the profile does not
      allow gives ``en``.
    """
    spec = profile_spec(profile)
    for candidate in (template_language, case_language):
        if is_content_language(candidate) and candidate in spec.output_languages:
            return candidate
    return "en" if "en" in spec.output_languages else spec.output_languages[0]


def pick_label(labels: Mapping[str, str | None], language: str) -> str | None:
    """First non-blank label in the chain ``language`` → ``en`` → ``hu`` (``None`` if there is none).

    ``labels`` is keyed by language code (``{"en": …}``) or in the taxonomy column form (``{"label_en": …}``).
    """
    for code in dict.fromkeys((language, "en", "hu")):
        value = labels.get(code) or labels.get(f"label_{code}")
        if value and value.strip():
            return value
    return None


__all__ = [
    "CONTENT_LANGUAGES",
    "LEGAL_PROFILES",
    "LOW_CONFIDENCE_THRESHOLDS",
    "MISSING_MARKER_KEYWORDS",
    "MONTH_NAMES",
    "OCR_CROSS_CHECKS",
    "OCR_DANDA_LANGUAGES",
    "OUTPUT_LANGUAGE_NAMES",
    "PAGE_LABEL_TEMPLATES",
    "PROFILES",
    "SCRIPT_OF",
    "SEARCH_PROFILE_OF",
    "TESSERACT_LANGUAGES",
    "UI_LOCALES",
    "UNCERTAIN_MARKERS",
    "VISION_LANGUAGE_HINTS",
    "ContentLanguage",
    "LegalProfile",
    "OcrCrossCheck",
    "ProfileSpec",
    "Script",
    "default_language_choices",
    "is_content_language",
    "is_legal_profile",
    "missing_marker",
    "ocr_content_languages",
    "output_language_for",
    "page_label",
    "parse_page_label",
    "pick_label",
    "profile_spec",
    "prompt_id",
    "tesseract_cross_check_for",
    "tesseract_languages_for",
]
