"""The OCR cross-check: a second Tesseract reading of Marathi pages corrects व that the main model read as ब.

The main ("fast") mar model reads व as ब where the loop of व is filled in (ink spread, blurred 150 DPI scans);
the second reading (tessdata_best mar, installed as ``mar_best``) decides only that letter
(``languages.OCR_CROSS_CHECKS``). Everything else of the page (lines, other letters, confidence) stays as the
main model read it. Tesseract is faked here; the real models run in the OCR self-test of the image
(``samples/ocr-smoke/mr_inkspread.pdf``).
"""

from __future__ import annotations

import logging

import pytesseract
import pytest

from tests.fixtures.ingestion.builders import image_pdf
from verdictum.config import Settings
from verdictum.languages import OCR_CROSS_CHECKS, tesseract_cross_check_for
from verdictum.services.ingestion import ocr as ocr_module
from verdictum.services.ingestion.extract_pdf import extract_pdf
from verdictum.services.ingestion.ocr import (
    CROSS_CHECK_MAX_BLOCK,
    CrossCheck,
    PageOcr,
    cross_check_text,
    missing_language_packs,
    resolve_ocr_cross_check,
    resolve_ocr_languages,
)

FULL_ALLOW_LIST = "hun+eng+hin+mar"
BA_VA = (("ब", "व"),)
MR_CHECK = CrossCheck(languages="mar_best+eng", letters=BA_VA)


def _settings(**overrides) -> Settings:
    values = {"env": "test", "ocr_engine": "tesseract", "ocr_languages": FULL_ALLOW_LIST}
    values.update(overrides)
    return Settings(_env_file=None, **values)  # type: ignore[call-arg]


# --------------------------------------------------------------------------- cross_check_text
def test_a_ba_the_second_reading_reads_as_va_is_corrected():
    assert cross_check_text("बकील हजर आहेत.", "वकील हजर आहेत.", BA_VA) == ("वकील हजर आहेत.", 1)


def test_a_ba_both_readings_agree_on_stays():
    assert cross_check_text("बँकेने नोटीस दिली.", "बँकेने नोटीस दिली.", BA_VA) == ("बँकेने नोटीस दिली.", 0)


def test_only_the_named_letter_pair_is_corrected():
    # The second reading has another letter for ब, or व where the main reading has another letter: kept.
    assert cross_check_text("बाद", "पाद", BA_VA) == ("बाद", 0)
    assert cross_check_text("पाद", "वाद", BA_VA) == ("पाद", 0)


def test_va_is_never_turned_into_ba():
    assert cross_check_text("वाद आणि बाब", "बाद आणि वाब", BA_VA) == ("वाद आणि वाब", 1)


def test_other_differences_stay_as_the_main_model_read_them():
    # The second reading also differs in a vowel sign of the same word: only ब changes.
    assert cross_check_text("बकील", "वकिल", BA_VA) == ("वकील", 1)


def test_lines_and_paragraphs_of_the_main_reading_are_kept():
    primary = "पहिली ओळ बादी\nदुसरी ओळ\n\nनवीन परिच्छेद बसुली"
    second = "पहिली ओळ वादी दुसरी ओळ नवीन परिच्छेद वसुली"
    text, changed = cross_check_text(primary, second, BA_VA)
    assert text == "पहिली ओळ वादी\nदुसरी ओळ\n\nनवीन परिच्छेद वसुली"
    assert changed == 2


def test_words_only_one_reading_has_do_not_shift_the_alignment():
    primary = "अर्ज बादीने सादर केला"
    second = "मा. अर्ज वादीने केला"  # one word more at the start, one less in the middle
    assert cross_check_text(primary, second, BA_VA) == ("अर्ज वादीने सादर केला", 1)


def test_a_long_stretch_where_the_readings_went_apart_is_left_alone():
    words = " ".join(["बाब"] * (CROSS_CHECK_MAX_BLOCK // 3))
    other = " ".join(["वाव"] * (CROSS_CHECK_MAX_BLOCK // 3))
    assert len(words) > CROSS_CHECK_MAX_BLOCK
    assert cross_check_text(f"सुरुवात {words} शेवट", f"सुरुवात {other} शेवट", BA_VA)[1] == 0


@pytest.mark.parametrize(
    ("primary", "second"), [("बाद", ""), ("वाद", "वाद"), ("Bank of India", "Bank of lndia"), ("", "वाद")]
)
def test_nothing_to_correct(primary, second):
    assert cross_check_text(primary, second, BA_VA) == (primary, 0)


# --------------------------------------------------------------------------- which documents
def test_only_marathi_has_a_cross_check():
    assert set(OCR_CROSS_CHECKS) == {"mr"}
    settings = _settings()
    assert resolve_ocr_cross_check(settings, "mr") == MR_CHECK
    assert [resolve_ocr_cross_check(settings, code) for code in ("hu", "en", "hi")] == [None, None, None]


def test_the_cross_check_follows_the_setting_the_engine_and_the_allow_list():
    assert resolve_ocr_cross_check(_settings(ocr_cross_check=False), "mr") is None
    assert resolve_ocr_cross_check(_settings(ocr_engine="none"), "mr") is None
    assert resolve_ocr_cross_check(_settings(ocr_languages="hun+eng"), "mr") is None  # no mar: no Tesseract
    assert resolve_ocr_cross_check(_settings(ocr_languages="mar"), "mr") == CrossCheck("mar_best", BA_VA)
    assert tesseract_cross_check_for(FULL_ALLOW_LIST, "mr") == "mar_best+eng"
    with pytest.raises(ValueError):
        tesseract_cross_check_for(FULL_ALLOW_LIST, "de")  # as tesseract_languages_for


def test_the_cross_check_model_counts_as_a_language_pack(monkeypatch):
    def installed(config: str = "") -> list[str]:
        return ["eng", "hin", "hun", "mar", "osd"]

    monkeypatch.setattr(ocr_module.pytesseract, "get_languages", installed)
    assert missing_language_packs(_settings()) == ["mar_best"]
    assert missing_language_packs(_settings(ocr_cross_check=False)) == []
    assert missing_language_packs(_settings(ocr_languages="hun+eng")) == []


def test_page_ocr_rejects_an_invalid_cross_check_language_string():
    with pytest.raises(ValueError):
        PageOcr(_settings(), languages="mar+eng", cross_check=CrossCheck("mar_best; rm -rf /", BA_VA))


# --------------------------------------------------------------------------- PageOcr
def _data(words: list[str], confidence: float = 90.0) -> dict[str, list]:
    return {
        "block_num": [1] * len(words),
        "par_num": [1] * len(words),
        "line_num": [1] * len(words),
        "text": words,
        "conf": [confidence] * len(words),
    }


class Readings:
    """Fake ``image_to_data``: one result (or error) per ``-l`` value; records the calls."""

    def __init__(self, by_languages: dict[str, object]) -> None:
        self.by_languages = by_languages
        self.calls: list[str] = []

    def __call__(self, image, **kwargs):
        self.calls.append(kwargs["lang"])
        result = self.by_languages[kwargs["lang"]]
        if isinstance(result, BaseException):
            raise result
        return result


@pytest.fixture
def readings(monkeypatch):
    def install(by_languages: dict[str, object]) -> Readings:
        fake = Readings(by_languages)
        monkeypatch.setattr(ocr_module.pytesseract, "image_to_data", fake)
        return fake

    return install


def _marathi_ocr(settings: Settings | None = None) -> PageOcr:
    settings = settings or _settings()
    return PageOcr(
        settings,
        languages=resolve_ocr_languages(settings, "mr"),
        threshold=83.0,
        cross_check=resolve_ocr_cross_check(settings, "mr"),
    )


def test_a_marathi_page_is_read_twice_and_only_ba_is_corrected(readings):
    fake = readings(
        {
            "mar+eng": _data(["बकील", "बँकेत", "हजर", "होते."], 91.0),
            "mar_best+eng": _data(["वकील", "बँकेत", "हजल", "होते."], 70.0),
        }
    )
    result = extract_pdf(image_pdf(["x"]), max_pages=10, ocr=_marathi_ocr(), language="mr")
    page = result.pages[0]
    assert fake.calls == ["mar+eng", "mar_best+eng"]
    assert page.text == "वकील बँकेत हजर होते."  # the other difference (हजल) is not taken
    assert (page.method, page.ocr_confidence) == ("ocr", 91.0)  # the main reading's confidence
    assert result.warnings == []


def test_a_page_without_ba_is_read_once(readings):
    fake = readings({"mar+eng": _data(["अर्ज", "सादर", "केला."])})
    result = extract_pdf(image_pdf(["x"]), max_pages=10, ocr=_marathi_ocr(), language="mr")
    assert fake.calls == ["mar+eng"]
    assert result.pages[0].text == "अर्ज सादर केला."


@pytest.mark.parametrize(("language", "models"), [("hi", "hin+eng"), ("hu", "hun+eng"), ("en", "eng")])
def test_other_languages_are_read_once(readings, language, models):
    fake = readings({models: _data(["बाबत", "Bank"])})
    settings = _settings()
    ocr = PageOcr(
        settings,
        languages=resolve_ocr_languages(settings, language),
        cross_check=resolve_ocr_cross_check(settings, language),
    )
    result = extract_pdf(image_pdf(["x"]), max_pages=10, ocr=ocr, language=language)
    assert fake.calls == [models]
    assert result.pages[0].text == "बाबत Bank"


def test_switched_off_the_marathi_page_is_read_once(readings):
    fake = readings({"mar+eng": _data(["बकील"])})
    result = extract_pdf(
        image_pdf(["x"]), max_pages=10, ocr=_marathi_ocr(_settings(ocr_cross_check=False)), language="mr"
    )
    assert fake.calls == ["mar+eng"]
    assert result.pages[0].text == "बकील"


def test_without_the_cross_check_model_the_main_reading_is_kept_and_not_retried(readings, caplog):
    missing = pytesseract.TesseractError(1, "Failed loading language 'mar_best'")
    fake = readings({"mar+eng": _data(["बकील"]), "mar_best+eng": missing})
    with caplog.at_level(logging.WARNING, logger="verdictum.ingestion.ocr"):
        result = extract_pdf(image_pdf(["x", "y"]), max_pages=10, ocr=_marathi_ocr(), language="mr")
    assert fake.calls == ["mar+eng", "mar_best+eng", "mar+eng"]  # not tried again on page 2
    assert [page.text for page in result.pages] == ["बकील", "बकील"]
    assert [page.method for page in result.pages] == ["ocr", "ocr"]
    assert result.warnings == []  # the page itself was read
    assert [r.getMessage() for r in caplog.records] == [
        "ocr cross-check model unavailable; the cross-check is skipped"
    ]


def test_a_failed_cross_check_keeps_the_main_reading_and_is_tried_on_the_next_page(readings):
    fake = readings({"mar+eng": _data(["बकील"]), "mar_best+eng": RuntimeError("Tesseract process timeout")})
    result = extract_pdf(image_pdf(["x", "y"]), max_pages=10, ocr=_marathi_ocr(), language="mr")
    assert fake.calls == ["mar+eng", "mar_best+eng", "mar+eng", "mar_best+eng"]
    assert [page.text for page in result.pages] == ["बकील", "बकील"]
    assert result.warnings == []


def test_the_log_counts_letters_and_never_holds_text(readings, caplog):
    readings({"mar+eng": _data(["बकील", "बादी"]), "mar_best+eng": _data(["वकील", "वादी"])})
    with caplog.at_level(logging.INFO, logger="verdictum.ingestion.ocr"):
        extract_pdf(image_pdf(["x"]), max_pages=10, ocr=_marathi_ocr(), language="mr")
    [record] = [r for r in caplog.records if r.getMessage() == "ocr cross-check corrected letters"]
    assert record.letters == 2  # type: ignore[attr-defined]
    assert all("वकील" not in str(r.__dict__) and "बकील" not in str(r.__dict__) for r in caplog.records)
