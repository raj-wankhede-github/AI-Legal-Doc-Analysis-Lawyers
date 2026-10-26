"""verdictum.languages: the language and legal-profile registry."""

from __future__ import annotations

import typing

import pytest

from verdictum import languages
from verdictum.languages import (
    CONTENT_LANGUAGES,
    LOW_CONFIDENCE_THRESHOLDS,
    MISSING_MARKER_KEYWORDS,
    MONTH_NAMES,
    OUTPUT_LANGUAGE_NAMES,
    PAGE_LABEL_TEMPLATES,
    PROFILES,
    SCRIPT_OF,
    SEARCH_PROFILE_OF,
    TESSERACT_LANGUAGES,
    UI_LOCALES,
    UNCERTAIN_MARKERS,
    VISION_LANGUAGE_HINTS,
    ContentLanguage,
    default_language_choices,
    is_content_language,
    missing_marker,
    ocr_content_languages,
    output_language_for,
    page_label,
    parse_page_label,
    pick_label,
    profile_spec,
    prompt_id,
    tesseract_languages_for,
)
from verdictum.models import LOCALES
from verdictum.schemas.auth import Locale
from verdictum.services.templates import HU_MONTHS


def test_every_content_language_is_complete() -> None:
    assert typing.get_args(ContentLanguage) == CONTENT_LANGUAGES == ("hu", "en", "hi", "mr")
    tables = (
        SCRIPT_OF,
        TESSERACT_LANGUAGES,
        VISION_LANGUAGE_HINTS,
        LOW_CONFIDENCE_THRESHOLDS,
        PAGE_LABEL_TEMPLATES,
        SEARCH_PROFILE_OF,
        OUTPUT_LANGUAGE_NAMES,
        UNCERTAIN_MARKERS,
        MISSING_MARKER_KEYWORDS,
        MONTH_NAMES,
    )
    for table in tables:
        assert tuple(table) == CONTENT_LANGUAGES
    for code in CONTENT_LANGUAGES:
        assert 1 <= len(TESSERACT_LANGUAGES[code]) <= 2  # never all four models for one document
        assert len(MONTH_NAMES[code]) == 12
    # Every language started at 60; hi and mr are calibrated on the OCR proof pages (languages.py).
    assert LOW_CONFIDENCE_THRESHOLDS == {"hu": 60.0, "en": 60.0, "hi": 83.0, "mr": 83.0}
    assert MONTH_NAMES["hu"] == HU_MONTHS
    assert SCRIPT_OF == {"hu": "latin", "en": "latin", "hi": "deva", "mr": "deva"}
    assert SEARCH_PROFILE_OF == {"hu": "hungarian", "en": "english", "hi": "deva", "mr": "deva"}


def test_ui_locales_match_the_api_and_the_model() -> None:
    assert UI_LOCALES == ("hu", "en", "hi", "mr")
    assert typing.get_args(Locale) == UI_LOCALES
    assert LOCALES == UI_LOCALES


def test_profiles() -> None:
    hu, india = PROFILES["hu"], PROFILES["in"]
    assert (hu.document_languages, hu.output_languages, hu.default_content_language) == (
        ("hu", "en"),
        ("hu",),
        "hu",
    )
    assert (india.document_languages, india.output_languages) == (("en", "hi", "mr"), ("en", "hi", "mr"))
    assert india.default_content_language == "en"
    assert (hu.timezone, india.timezone) == ("Europe/Budapest", "Asia/Kolkata")
    assert (hu.prompt_suffix, india.prompt_suffix) == ("", "_in")
    assert (hu.metadata_labels, india.metadata_labels) == ("hu", "en")
    # new HU firms keep today's behaviour; new IN firms start with vision OCR off (cost, DPDP Act 2023)
    assert (hu.vision_fallback_default, india.vision_fallback_default) == (True, False)
    for spec in PROFILES.values():
        assert spec.default_content_language in spec.output_languages
        assert set(spec.output_languages) <= set(spec.document_languages)


def test_profile_spec_falls_back_to_hungarian() -> None:
    assert profile_spec("in") is PROFILES["in"]
    for code in ("hu", None, "", "IN", "de", "in "):
        assert profile_spec(code) is PROFILES["hu"]


def test_default_language_choices() -> None:
    assert default_language_choices("hu") == ("hu",)  # a HU case is always hu, so en is no useful default
    assert default_language_choices("in") == ("en", "hi", "mr")


def test_is_content_language() -> None:
    assert all(is_content_language(code) for code in CONTENT_LANGUAGES)
    for value in ("de", "HU", "", None, 1, "hu ", b"hu"):
        assert not is_content_language(value)


# --------------------------------------------------------------------------- OCR
@pytest.mark.parametrize(
    ("allowed", "language", "expected"),
    [
        ("hun+eng", "hu", "hun+eng"),  # today's value
        ("hun+eng+hin+mar", "hu", "hun+eng"),
        ("hun+eng+hin+mar", "en", "eng"),
        ("hun+eng+hin+mar", "hi", "hin+eng"),
        ("hun+eng+hin+mar", "mr", "mar+eng"),
        ("hun+eng", "hi", None),  # primary model not allowed: no Tesseract for this document
        ("hun+eng", "mr", None),
        ("hun+eng", "en", "eng"),
        ("eng+hun", "hu", "hun+eng"),  # table order, not allow-list order
        ("hin", "hi", "hin"),  # secondary model missing from the allow-list
        ("mar+hin+eng", "mr", "mar+eng"),  # never more than the table asks for
        ("eng", "hu", None),
    ],
)
def test_tesseract_languages_for(allowed: str, language: str, expected: str | None) -> None:
    assert tesseract_languages_for(allowed, language) == expected


@pytest.mark.parametrize("language", ["de", "", "HU", "hun"])
def test_tesseract_languages_for_rejects_unknown_languages(language: str) -> None:
    with pytest.raises(ValueError, match="unknown content language"):
        tesseract_languages_for("hun+eng+hin+mar", language)


def test_ocr_content_languages() -> None:
    assert ocr_content_languages("hun+eng", "tesseract") == ["hu", "en"]
    assert ocr_content_languages("hun+eng+hin+mar", "tesseract") == ["hu", "en", "hi", "mr"]
    assert ocr_content_languages("eng+mar", "tesseract") == ["en", "mr"]
    assert ocr_content_languages("hun+eng+hin+mar", "none") == []


def test_vision_hints() -> None:
    assert VISION_LANGUAGE_HINTS["hu"] is None  # HU sends the Tesseract string, as today
    assert VISION_LANGUAGE_HINTS["en"] == "English"
    assert VISION_LANGUAGE_HINTS["hi"] == "Hindi (Devanagari script), with some English"
    assert VISION_LANGUAGE_HINTS["mr"] == "Marathi (Devanagari script), possibly with Hindi and English"


# --------------------------------------------------------------------------- page labels
def test_page_labels() -> None:
    assert page_label("hu", 3) == "3. oldal"  # exactly today's label
    assert page_label("en", 3) == "Page 3"
    assert page_label("hi", 3) == "पृष्ठ 3"
    assert page_label("mr", 12) == "पृष्ठ 12"
    assert page_label("xx", 3) == "3. oldal"


@pytest.mark.parametrize("language", ["hu", "en", "hi", "mr"])
@pytest.mark.parametrize("page_no", [1, 9, 10, 123, 999_999])
def test_page_label_round_trip(language: str, page_no: int) -> None:
    assert parse_page_label(page_label(language, page_no)) == page_no


@pytest.mark.parametrize(
    ("label", "expected"),
    [
        ("12. oldal", 12),  # persisted citations of existing analyses
        ("पृष्ठ १२", 12),  # Devanagari digits, defensively
        ("¶ 1–3", None),  # DOCX blocks
        ("¶ 4", None),
        ("Page", None),
        ("page 3", None),
        ("3. oldal ", None),
        ("Page 1234567", None),
        ("", None),
    ],
)
def test_parse_page_label(label: str, expected: int | None) -> None:
    assert parse_page_label(label) == expected


# --------------------------------------------------------------------------- prompts and output
def test_prompt_id() -> None:
    assert prompt_id("analysis_facts", "hu") == "analysis_facts"
    assert prompt_id("analysis_facts", "in") == "analysis_facts_in"
    assert prompt_id("system_legal_analyst", "unknown") == "system_legal_analyst"


@pytest.mark.parametrize(
    ("profile", "case_language", "template_language", "expected"),
    [
        ("hu", "hu", None, "hu"),
        ("hu", "hu", "en", "hu"),  # HU prompts answer in Hungarian, always
        ("hu", "en", None, "hu"),
        ("in", "en", None, "en"),  # analysis / Q&A: the case language
        ("in", "mr", None, "mr"),
        ("in", "hi", None, "hi"),
        ("in", "en", "mr", "mr"),  # drafting: the template language
        ("in", "mr", "hi", "hi"),
        ("in", "mr", "hu", "mr"),  # a hu template after a hu->in switch: case language
        ("in", "hu", None, "en"),  # not an output language of the profile
        ("in", "hu", "hu", "en"),
    ],
)
def test_output_language_for(
    profile: str, case_language: str, template_language: str | None, expected: str
) -> None:
    assert (
        output_language_for(profile, case_language=case_language, template_language=template_language)
        == expected
    )


def test_output_names_and_markers() -> None:
    assert OUTPUT_LANGUAGE_NAMES["mr"] == "Marathi (मराठी, Devanagari script)"
    assert OUTPUT_LANGUAGE_NAMES["hi"] == "Hindi (हिन्दी, Devanagari script)"
    assert UNCERTAIN_MARKERS == {
        "hu": "(ellenőrizendő)",
        "en": "(to be verified)",
        "hi": "(सत्यापन आवश्यक)",
        "mr": "(पडताळणी आवश्यक)",
    }
    assert missing_marker("hu", "ügyszám") == "[[HIÁNYZÓ: ügyszám]]"
    assert missing_marker("en", "postal address of the drawer") == "[[MISSING: postal address of the drawer]]"
    assert missing_marker("mr", "पत्ता") == "[[MISSING: पत्ता]]"
    assert missing_marker("hi", "दिनांक") == "[[MISSING: दिनांक]]"
    assert missing_marker("xx", "x") == "[[HIÁNYZÓ: x]]"


def test_pick_label_chain() -> None:
    labels = {"hu": "Polgári jog", "en": "Civil law", "hi": None, "mr": "दिवाणी"}
    assert pick_label(labels, "mr") == "दिवाणी"
    assert pick_label(labels, "hi") == "Civil law"  # requested -> en -> hu
    assert pick_label(labels, "hu") == "Polgári jog"
    assert pick_label({"hu": "Polgári jog", "en": "  "}, "hi") == "Polgári jog"
    assert pick_label({}, "en") is None
    column_form = {"key": "polgari", "label_hu": "Polgári jog", "label_en": "Civil law", "label_mr": None}
    assert pick_label(column_form, "mr") == "Civil law"


def test_module_exports_resolve() -> None:
    for name in languages.__all__:
        assert hasattr(languages, name), name
