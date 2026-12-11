"""Text extraction: PDF text layer + page labels, OCR (mocked Tesseract, vision fallback), DOCX blocks.

Languages: per-document Tesseract models (hu ``hun+eng``, en ``eng``, hi ``hin+eng``, mr ``mar+eng``) within
the deployment allow-list, page labels per language, and suspect Devanagari text layers (fragmented by
PDFium, or a legacy font) that are re-read with Tesseract only, never with vision. Real Tesseract tests run
only where the language packs are installed (CI, the Docker image).
"""

from __future__ import annotations

import hashlib
import itertools
import json
import shutil
import unicodedata
from functools import cache

import pytesseract
import pytest
from PIL import Image
from rapidfuzz.distance import Levenshtein

from tests.fixtures.ingestion import shree_lipi
from tests.fixtures.ingestion.builders import (
    DEVA_TEXT_LAYER_PDF,
    DEVA_TEXT_LAYER_SOURCE,
    IN_NOTICE_EN_PDF,
    IN_RECEIPT_HI_DOCX,
    IN_REPLY_MR_DOCX,
    IN_STATEMENT_EN_DOCX,
    LEGACY_FONT_LINES,
    OCR_SMOKE_DIR,
    REPO_SAMPLES_DIR,
    SAMPLE_DOCX,
    SAMPLE_PDF,
    docx_bytes,
    image_pdf,
    image_with_text_layer_pdf,
    minimal_docx_entries,
    render_pdf_page,
    shree_lipi_lines,
    shree_lipi_sentences,
    text_pdf,
    unicode_text_pdf,
    zip_bytes,
)
from verdictum.config import Settings
from verdictum.languages import LOW_CONFIDENCE_THRESHOLDS, OCR_DANDA_LANGUAGES
from verdictum.services.ingestion import EN_MARKERS, HU_MARKERS, IngestionError
from verdictum.services.ingestion import ocr as ocr_module
from verdictum.services.ingestion.chunking import chunk_page, sentence_spans
from verdictum.services.ingestion.extract_docx import BLOCK_CHARS, extract_docx
from verdictum.services.ingestion.extract_pdf import (
    LEGACY_FONT_MAX_LATIN_MARKERS,
    MIN_TEXT_CHARS,
    SHREE_LIPI_MIN_GLYPH_CODE_SHARE,
    SHREE_LIPI_MIN_SYMBOLS,
    extract_pdf,
    ocr_page_text,
    pdf_page_label,
    shree_lipi_score,
    text_layer_suspect,
)
from verdictum.services.ingestion.normalize import normalize_text
from verdictum.services.ingestion.ocr import (
    MAX_RENDER_PIXELS,
    PageOcr,
    missing_language_packs,
    render_scale,
    resolve_ocr_cross_check,
    resolve_ocr_languages,
)
from verdictum.text.scripts import WORD_RE, deva_fragmentation, devanagari_share, fold_match, fold_search

FULL_ALLOW_LIST = "hun+eng+hin+mar"


def _settings(**overrides) -> Settings:
    values = {"env": "test", "ocr_engine": "tesseract", "ocr_languages": "hun+eng"}
    values.update(overrides)
    return Settings(_env_file=None, **values)  # type: ignore[call-arg]


def _tesseract_data(lines: list[tuple[int, int, int, str, float]]) -> dict[str, list]:
    """Fake ``image_to_data`` output from (block, paragraph, line, word, confidence) tuples."""
    data: dict[str, list] = {key: [] for key in ("block_num", "par_num", "line_num", "text", "conf")}
    data["block_num"].append(0)  # page-level record without text
    data["par_num"].append(0)
    data["line_num"].append(0)
    data["text"].append("")
    data["conf"].append(-1)
    for block, paragraph, line, word, confidence in lines:
        data["block_num"].append(block)
        data["par_num"].append(paragraph)
        data["line_num"].append(line)
        data["text"].append(word)
        data["conf"].append(confidence)
    return data


INVOICE_WORDS = [
    (1, 1, 1, "VÉGSZÁMLA", 95.0),
    (1, 1, 2, "Számlaszám:", 91.0),
    (1, 1, 2, "EM-2026/0147", 88.0),
    (2, 1, 1, "Bruttó", 90.0),
    (2, 1, 1, "összeg:", 90.0),
    (2, 1, 1, "43", 93.0),
    (2, 1, 1, "116", 93.0),
    (2, 1, 1, "500", 93.0),
    (2, 1, 1, "Ft", 92.0),
]


class FakeTesseract:
    def __init__(self, result=None, error: BaseException | None = None) -> None:
        self.result = result
        self.error = error
        self.calls: list[dict] = []

    def __call__(self, image, **kwargs):
        self.calls.append({"size": image.size, "mode": image.mode, **kwargs})
        if self.error is not None:
            raise self.error
        return self.result


@pytest.fixture
def fake_tesseract(monkeypatch):
    def install(result=None, error=None) -> FakeTesseract:
        fake = FakeTesseract(result, error)
        monkeypatch.setattr(ocr_module.pytesseract, "image_to_data", fake)
        return fake

    return install


# --------------------------------------------------------------------------- PDF text layer
def test_text_pdf_pages_get_labels_and_text():
    data = text_pdf([["First page line one of the contract text."], ["Second page with more text here."]])
    result = extract_pdf(data, max_pages=10, ocr=PageOcr(_settings(ocr_engine="none")))
    assert [(p.page_no, p.label, p.method) for p in result.pages] == [
        (1, "1. oldal", "text"),
        (2, "2. oldal", "text"),
    ]
    assert result.pages[0].text == "First page line one of the contract text."
    assert result.warnings == []
    assert result.ocr_used is False


def test_hungarian_sample_pdf_page_references():
    result = extract_pdf(SAMPLE_PDF.read_bytes(), max_pages=500, ocr=PageOcr(_settings(ocr_engine="none")))
    assert [p.label for p in result.pages] == ["1. oldal", "2. oldal", "3. oldal", "4. oldal"]
    first = result.pages[0].text
    assert "VÁLLALKOZÁSI SZERZŐDÉS" in first
    assert "Építő-Mester Kft." in first
    assert "LB-VSZ-2026/004" in first
    assert "\r" not in first
    for page in result.pages:
        for chunk in chunk_page(page.text):
            assert page.text[chunk.char_start : chunk.char_end] == chunk.text


def test_extraction_errors():
    ocr = PageOcr(_settings(ocr_engine="none"))
    with pytest.raises(IngestionError) as info:
        extract_pdf(text_pdf([["x"]], encrypt=("user", "owner")), max_pages=10, ocr=ocr)
    assert info.value.code == "pdf_encrypted"
    with pytest.raises(IngestionError) as info:
        extract_pdf(b"%PDF-1.4 broken", max_pages=10, ocr=ocr)
    assert info.value.code == "pdf_unreadable"
    with pytest.raises(IngestionError) as info:
        extract_pdf(text_pdf([["a"], ["b"], ["c"]]), max_pages=2, ocr=ocr)
    assert info.value.code == "too_many_pages"


# --------------------------------------------------------------------------- OCR
def test_image_only_page_is_ocred_at_300_dpi(fake_tesseract):
    fake = fake_tesseract(result=_tesseract_data(INVOICE_WORDS))
    data = image_pdf(["VEGSZAMLA EM-2026/0147"])
    result = extract_pdf(data, max_pages=10, ocr=PageOcr(_settings()))
    page = result.pages[0]
    assert page.method == "ocr"
    assert page.label == "1. oldal"
    assert page.text == "VÉGSZÁMLA\nSzámlaszám: EM-2026/0147\n\nBruttó összeg: 43 116 500 Ft"
    assert page.ocr_confidence == pytest.approx(91.7, abs=0.05)
    assert result.ocr_used is True
    assert result.warnings == []
    call = fake.calls[0]
    assert call["lang"] == "hun+eng"
    assert call["mode"] == "L"
    width, _ = call["size"]
    assert abs(width - round(595.3 * 300 / 72)) <= 3  # 1240 px at 150 dpi -> A4 width at 300 dpi
    assert call["timeout"] > 0


def test_pages_with_enough_text_are_not_ocred(fake_tesseract):
    fake = fake_tesseract(result=_tesseract_data(INVOICE_WORDS))
    extract_pdf(text_pdf([["x" * (MIN_TEXT_CHARS + 5)]]), max_pages=10, ocr=PageOcr(_settings()))
    assert fake.calls == []


def test_tesseract_missing_gives_empty_text_and_warning_once(fake_tesseract):
    fake = fake_tesseract(error=pytesseract.TesseractNotFoundError())
    result = extract_pdf(image_pdf(["one", "two"]), max_pages=10, ocr=PageOcr(_settings()))
    assert [(p.text, p.method, p.ocr_confidence) for p in result.pages] == [
        ("", "text", None),
        ("", "text", None),
    ]
    assert result.warnings == ["ocr_unavailable"]
    assert result.ocr_used is False
    assert len(fake.calls) == 1  # not re-spawned for every page


def test_missing_language_data_counts_as_unavailable(fake_tesseract):
    fake_tesseract(error=pytesseract.TesseractError(1, "Failed loading language 'hun'"))
    result = extract_pdf(image_pdf(["x"]), max_pages=10, ocr=PageOcr(_settings()))
    assert result.warnings == ["ocr_unavailable"]


def test_tesseract_timeout_is_ocr_failed(fake_tesseract):
    fake_tesseract(error=RuntimeError("Tesseract process timeout"))
    result = extract_pdf(image_pdf(["x"]), max_pages=10, ocr=PageOcr(_settings()))
    assert result.warnings == ["ocr_failed"]
    assert result.pages[0].text == ""


def test_low_confidence_warning(fake_tesseract):
    words = [(1, 1, 1, "elmosódott", 40.0), (1, 1, 1, "szöveg", 50.0)]
    fake_tesseract(result=_tesseract_data(words))
    result = extract_pdf(image_pdf(["x"]), max_pages=10, ocr=PageOcr(_settings()))
    assert result.pages[0].method == "ocr"
    assert result.pages[0].ocr_confidence == 45.0
    assert result.warnings == ["ocr_low_confidence"]


def test_ocr_engine_none_skips_tesseract(fake_tesseract):
    fake = fake_tesseract(result=_tesseract_data(INVOICE_WORDS))
    result = extract_pdf(image_pdf(["x"]), max_pages=10, ocr=PageOcr(_settings(ocr_engine="none")))
    assert fake.calls == []
    assert result.warnings == ["ocr_unavailable"]


def test_vision_fallback_when_tesseract_missing(fake_tesseract):
    fake_tesseract(error=pytesseract.TesseractNotFoundError())
    received: list[bytes] = []

    def vision(png: bytes) -> str:
        received.append(png)
        return "Számlaszám: EM-2026/0147\r\n"

    result = extract_pdf(image_pdf(["x"]), max_pages=10, ocr=PageOcr(_settings(), vision=vision))
    page = result.pages[0]
    assert (page.method, page.text, page.ocr_confidence) == ("vision", "Számlaszám: EM-2026/0147", None)
    assert result.ocr_used is True
    assert result.warnings == []
    assert received[0].startswith(b"\x89PNG")
    assert len(received[0]) <= ocr_module.MAX_VISION_PNG_BYTES


def test_vision_failure_falls_back_to_warning(fake_tesseract):
    fake_tesseract(error=pytesseract.TesseractNotFoundError())
    result = extract_pdf(image_pdf(["x"]), max_pages=10, ocr=PageOcr(_settings(), vision=lambda png: None))
    assert result.warnings == ["ocr_unavailable"]


def test_low_confidence_page_is_retried_with_vision(fake_tesseract):
    fake_tesseract(result=_tesseract_data([(1, 1, 1, "zaj", 20.0)]))
    result = extract_pdf(
        image_pdf(["x"]), max_pages=10, ocr=PageOcr(_settings(), vision=lambda png: "Tiszta szöveg a képről")
    )
    assert result.pages[0].method == "vision"
    assert result.pages[0].text == "Tiszta szöveg a képről"
    assert result.warnings == []


def test_render_scale_is_capped():
    assert render_scale(595, 842, 300) == pytest.approx(300 / 72)
    huge = render_scale(14_400, 14_400, 300)
    assert (14_400 * huge) ** 2 <= MAX_RENDER_PIXELS * 1.0001


def test_invalid_language_setting_falls_back_to_default():
    assert ocr_module.ocr_languages(_settings(ocr_languages="hun; rm -rf /")) == "hun+eng"
    assert ocr_module.ocr_languages(_settings(ocr_languages="deu+eng")) == "deu+eng"


@pytest.mark.skipif(
    shutil.which("tesseract") is None, reason="Tesseract is not installed (it is in the Docker image)"
)
def test_real_tesseract_reads_the_scanned_invoice():
    path = REPO_SAMPLES_DIR / "03_vegszamla_szkennelt.pdf"
    if not path.is_file():
        pytest.skip("samples/03_vegszamla_szkennelt.pdf not available")
    available = set(pytesseract.get_languages(config=""))
    languages = "+".join(lang for lang in ("hun", "eng") if lang in available) or "eng"
    ocr = PageOcr(_settings(ocr_languages=languages), languages=languages)
    result = extract_pdf(path.read_bytes(), max_pages=10, ocr=ocr)
    page = result.pages[0]
    assert page.method == "ocr"
    assert "EM-2026/0147" in page.text
    assert result.ocr_used is True


# --------------------------------------------------------------------------- languages
def _line_words(
    lines: list[str] | tuple[str, ...], confidence: float
) -> list[tuple[int, int, int, str, float]]:
    """Fake Tesseract words: every line its own paragraph (rebuilt with a blank line in between)."""
    return [
        (1, paragraph, 1, word, confidence)
        for paragraph, line in enumerate(lines, start=1)
        for word in line.split()
    ]


@pytest.mark.parametrize(
    ("content_language", "tesseract", "label"),
    [
        ("hu", "hun+eng", "1. oldal"),
        ("en", "eng", "Page 1"),
        ("hi", "hin+eng", "पृष्ठ 1"),
        ("mr", "mar+eng", "पृष्ठ 1"),
    ],
)
def test_each_document_is_ocred_with_the_models_of_its_language(
    fake_tesseract, content_language, tesseract, label
):
    fake = fake_tesseract(result=_tesseract_data(INVOICE_WORDS))
    settings = _settings(ocr_languages=FULL_ALLOW_LIST)
    ocr = PageOcr(settings, languages=resolve_ocr_languages(settings, content_language))
    result = extract_pdf(image_pdf(["x"]), max_pages=10, ocr=ocr, language=content_language)
    assert fake.calls[0]["lang"] == tesseract  # one or two models, never the whole allow-list
    assert (result.pages[0].label, result.pages[0].method) == (label, "ocr")


def test_bare_page_ocr_keeps_hungarian_models_with_the_full_allow_list(fake_tesseract):
    fake = fake_tesseract(result=_tesseract_data(INVOICE_WORDS))
    ocr = PageOcr(_settings(ocr_languages=FULL_ALLOW_LIST))
    assert ocr.languages == "hun+eng"
    extract_pdf(image_pdf(["x"]), max_pages=10, ocr=ocr)
    assert fake.calls[0]["lang"] == "hun+eng"


def test_resolve_ocr_languages_within_the_allow_list():
    full = _settings(ocr_languages=FULL_ALLOW_LIST)
    assert [resolve_ocr_languages(full, code) for code in ("hu", "en", "hi", "mr")] == [
        "hun+eng",
        "eng",
        "hin+eng",
        "mar+eng",
    ]
    hungarian_only = _settings(ocr_languages="hun+eng")
    assert resolve_ocr_languages(hungarian_only, "hi") is None  # eng alone would read Devanagari as garbage
    assert resolve_ocr_languages(hungarian_only, "en") == "eng"
    assert resolve_ocr_languages(_settings(ocr_languages="mar"), "mr") == "mar"  # allowed models only
    assert resolve_ocr_languages(_settings(ocr_languages="hun; rm -rf /"), "hu") == "hun+eng"
    with pytest.raises(ValueError):
        resolve_ocr_languages(full, "de")


def test_page_ocr_rejects_an_invalid_language_string():
    with pytest.raises(ValueError):
        PageOcr(_settings(), languages="hin; rm -rf /")


def test_language_without_an_allowed_model_skips_tesseract(fake_tesseract):
    fake = fake_tesseract(result=_tesseract_data(INVOICE_WORDS))
    settings = _settings(ocr_languages="hun+eng")
    ocr = PageOcr(settings, languages=resolve_ocr_languages(settings, "hi"))
    assert ocr.languages is None
    result = extract_pdf(image_pdf(["x", "y"]), max_pages=10, ocr=ocr, language="hi")
    assert fake.calls == []
    assert [(p.label, p.text, p.method) for p in result.pages] == [
        ("पृष्ठ 1", "", "text"),
        ("पृष्ठ 2", "", "text"),
    ]
    assert result.warnings == ["ocr_language_unavailable"]
    # With OCR switched off the warning stays the general one.
    off = PageOcr(_settings(ocr_engine="none"), languages=None)
    assert extract_pdf(image_pdf(["x"]), max_pages=10, ocr=off, language="hi").warnings == ["ocr_unavailable"]


def test_vision_reads_pages_of_a_language_without_a_tesseract_model(fake_tesseract):
    fake = fake_tesseract(result=_tesseract_data(INVOICE_WORDS))
    ocr = PageOcr(_settings(), languages=None, vision=lambda png: "धनादेश परत ज्ञापन")
    result = extract_pdf(image_pdf(["x"]), max_pages=10, ocr=ocr, language="mr")
    assert fake.calls == []
    assert (result.pages[0].method, result.pages[0].text, result.warnings) == (
        "vision",
        "धनादेश परत ज्ञापन",
        [],
    )


def test_the_language_threshold_decides_low_confidence(fake_tesseract):
    fake_tesseract(result=_tesseract_data([(1, 1, 1, "धनादेश", 72.0), (1, 1, 1, "क्रमांक", 68.0)]))
    assert LOW_CONFIDENCE_THRESHOLDS == {"hu": 60.0, "en": 60.0, "hi": 83.0, "mr": 83.0}
    default = extract_pdf(image_pdf(["x"]), max_pages=10, ocr=PageOcr(_settings(), languages="mar+eng"))
    assert default.warnings == []  # the PageOcr default (60)
    marathi = PageOcr(_settings(), languages="mar+eng", threshold=LOW_CONFIDENCE_THRESHOLDS["mr"])
    assert extract_pdf(image_pdf(["x"]), max_pages=10, ocr=marathi).warnings == ["ocr_low_confidence"]


def test_recognize_without_vision_never_calls_vision(fake_tesseract):
    def forbidden_vision(png: bytes) -> str:
        raise AssertionError("vision must not be called")

    def render(dpi: int) -> Image.Image:
        return Image.new("L", (400, 560), color=255)

    fake_tesseract(result=_tesseract_data([(1, 1, 1, "धूसर", 20.0)]))
    low = PageOcr(_settings(), languages="hin+eng", vision=forbidden_vision).recognize(
        render, "", allow_vision=False
    )
    assert (low.method, low.text, low.warnings) == ("ocr", "धूसर", ["ocr_low_confidence"])
    fake_tesseract(error=pytesseract.TesseractNotFoundError())
    missing = PageOcr(_settings(), languages="hin+eng", vision=forbidden_vision).recognize(
        render, "", allow_vision=False
    )
    assert (missing.method, missing.warnings) == ("text", ["ocr_unavailable"])
    # The same page with vision allowed goes to vision, as before.
    allowed = PageOcr(_settings(), languages="hin+eng", vision=lambda png: "स्पष्ट पाठ").recognize(render, "")
    assert (allowed.method, allowed.text) == ("vision", "स्पष्ट पाठ")


# --------------------------------------------------------------------------- OCR danda (Hindi documents only)
# Tesseract's "fast" models can read a danda as "|" (the Debian mar model did on the earlier Marathi fixtures;
# on the Hindi proof page hi_clean the real hin model read all 12 dandas as "।", 2026-10-21), and so can a
# vision model. These tests fake that reading. Four lines: a Hindi sentence ending in "|", one ending in "||",
# a Latin table row and a Hindi table row without borders.
BAR_WORDS = [
    (1, 1, 1, "चेक", 91.0),
    (1, 1, 1, "वापस", 91.0),
    (1, 1, 1, "आया", 91.0),
    (1, 1, 1, "|", 91.0),
    (1, 1, 2, "नोटिस", 91.0),
    (1, 1, 2, "भेजा", 91.0),
    (1, 1, 2, "गया", 91.0),
    (1, 1, 2, "||", 91.0),
    (1, 1, 3, "Total", 91.0),
    (1, 1, 3, "|", 91.0),
    (1, 1, 3, "4,50,000", 91.0),
    (1, 1, 4, "नाम", 91.0),
    (1, 1, 4, "|", 91.0),
    (1, 1, 4, "पता", 91.0),
    (1, 1, 4, "|", 91.0),
    (1, 1, 4, "फोन", 91.0),
]
# As read: what every other language keeps.
BAR_TEXT = "चेक वापस आया |\nनोटिस भेजा गया ||\nTotal | 4,50,000\nनाम | पता | फोन"


def test_only_hindi_is_an_ocr_danda_language():
    assert set(OCR_DANDA_LANGUAGES) == {"hi"}


@pytest.mark.parametrize(
    ("language", "expected"),
    [
        ("hi", "चेक वापस आया।\nनोटिस भेजा गया॥\nTotal | 4,50,000\nनाम | पता | फोन"),  # the table row stays
        ("mr", BAR_TEXT),  # Marathi ends sentences with ".": a "|" is left as read
        ("en", BAR_TEXT),
        ("hu", BAR_TEXT),
    ],
)
def test_tesseract_bar_becomes_the_danda_in_hindi_documents_only(fake_tesseract, language, expected):
    fake_tesseract(result=_tesseract_data(BAR_WORDS))
    settings = _settings(ocr_languages=FULL_ALLOW_LIST)
    ocr = PageOcr(settings, languages=resolve_ocr_languages(settings, language))
    page = extract_pdf(image_pdf(["x"]), max_pages=10, ocr=ocr, language=language).pages[0]
    assert (page.method, page.text, page.ocr_confidence) == ("ocr", expected, 91.0)


# What the generic vision prompt asks for: the danda written as such, table cells separated by " | ".
VISION_TABLE_TEXT = "चेक संख्या | 004512\nराशि | ₹ 4,50,000/-\nवापसी का कारण | अपर्याप्त निधि\nचेक वापस आया।"


@pytest.mark.parametrize("language", ["hi", "mr", "en", "hu"])
def test_vision_text_keeps_its_bars_in_every_language(fake_tesseract, language):
    """A bar in vision text is a cell separator (the prompt writes the danda itself): a two-column row, which
    has exactly one bar, must not get a false sentence end, also in a Hindi document."""
    fake_tesseract(error=pytesseract.TesseractNotFoundError())
    ocr = PageOcr(_settings(), languages=None, vision=lambda png: VISION_TABLE_TEXT)
    page = extract_pdf(image_pdf(["x"]), max_pages=10, ocr=ocr, language=language).pages[0]
    assert (page.method, page.text) == ("vision", VISION_TABLE_TEXT)
    assert len(sentence_spans(page.text)) == 1  # the rows are no sentences of their own


def test_reread_legacy_font_page_gets_the_danda_back(fake_tesseract):
    """A suspect text layer replaced by Tesseract is OCR text too: its bars become dandas (Hindi)."""
    read_as_bars = [line.replace("।", " |") for line in HINDI_RECEIPT_LINES]
    fake_tesseract(result=_tesseract_data(_line_words(read_as_bars, 88.0)))
    ocr = PageOcr(_settings(ocr_languages=FULL_ALLOW_LIST), languages="hin+eng", vision=_forbidden_vision)
    page = extract_pdf(text_pdf([list(LEGACY_FONT_LINES)]), max_pages=5, ocr=ocr, language="hi").pages[0]
    assert (page.method, page.text) == ("ocr", "\n\n".join(HINDI_RECEIPT_LINES))


def test_text_layers_vision_and_docx_text_are_never_changed():
    text = "चेक वापस आया |\nTotal | 4,50,000"
    for method in ("text", "docx", "vision"):
        assert ocr_page_text(text, method, "hi") == text
    for language in ("mr", "en", "hu"):
        assert ocr_page_text(text, "ocr", language) == text
        assert ocr_page_text(text, "vision", language) == text
    assert ocr_page_text(text, "ocr", "hi") == "चेक वापस आया।\nTotal | 4,50,000"


def test_a_hindi_text_layer_keeps_its_bars_through_extract_pdf(fake_tesseract):
    """The whole path, not only ocr_page_text: a good Hindi text layer is stored as extracted."""
    fake = fake_tesseract(result=_tesseract_data([(1, 1, 1, "पाठ", 99.0)]))
    # One bar on the first line: the same line read by OCR would get the danda.
    lines = ["चेक वापस आया | नोटिस भेजा गया।", *HINDI_RECEIPT_LINES]
    ocr = PageOcr(_settings(ocr_languages=FULL_ALLOW_LIST), languages="hin+eng", vision=_forbidden_vision)
    result = extract_pdf(unicode_text_pdf(lines), max_pages=5, ocr=ocr, language="hi")
    page = result.pages[0]
    assert fake.calls == []  # a good text layer is never read again
    assert (page.method, page.label, result.warnings, result.ocr_used) == ("text", "पृष्ठ 1", [], False)
    assert page.text == "\n".join(lines)
    assert page.text.startswith("चेक वापस आया | नोटिस")
    assert ocr_page_text(page.text, "ocr", "hi").startswith("चेक वापस आया। नोटिस")


def test_page_labels_follow_the_content_language():
    data = text_pdf([["First page of the legal notice, long enough."], ["Second page of the legal notice."]])
    ocr = PageOcr(_settings(ocr_engine="none"))
    for language, labels in (
        ("hu", ["1. oldal", "2. oldal"]),
        ("en", ["Page 1", "Page 2"]),
        ("hi", ["पृष्ठ 1", "पृष्ठ 2"]),
        ("mr", ["पृष्ठ 1", "पृष्ठ 2"]),
    ):
        result = extract_pdf(data, max_pages=10, ocr=ocr, language=language)
        assert [p.label for p in result.pages] == labels
    assert pdf_page_label(3) == "3. oldal"  # the default stays Hungarian


def test_english_indian_sample_notice_gets_english_labels():
    result = extract_pdf(
        IN_NOTICE_EN_PDF.read_bytes(), max_pages=10, ocr=PageOcr(_settings(ocr_engine="none")), language="en"
    )
    assert [p.label for p in result.pages] == ["Page 1", "Page 2"]
    assert "Cheque No. 004512" in result.pages[0].text
    assert result.warnings == []


def test_missing_language_packs(monkeypatch):
    monkeypatch.setattr(ocr_module.pytesseract, "get_languages", lambda config="": ["eng", "hun", "osd"])
    # mar_best: the Marathi cross-check model, a pack of its own while VERDICTUM_OCR_CROSS_CHECK is on.
    assert missing_language_packs(_settings(ocr_languages=FULL_ALLOW_LIST)) == ["hin", "mar", "mar_best"]
    assert missing_language_packs(_settings(ocr_languages=FULL_ALLOW_LIST, ocr_cross_check=False)) == [
        "hin",
        "mar",
    ]
    assert missing_language_packs(_settings(ocr_languages="hun+eng")) == []
    assert missing_language_packs(_settings(ocr_engine="none", ocr_languages=FULL_ALLOW_LIST)) == []

    def absent(config=""):
        raise pytesseract.TesseractNotFoundError()

    monkeypatch.setattr(ocr_module.pytesseract, "get_languages", absent)
    assert missing_language_packs(_settings(ocr_languages=FULL_ALLOW_LIST)) == []


# --------------------------------------------------------------------------- suspect text layers
def _source_lines() -> list[str]:
    return [line for line in DEVA_TEXT_LAYER_SOURCE.read_text(encoding="utf-8").splitlines() if line.strip()]


def _no_space(text: str) -> str:
    return "".join(text.split())


def _forbidden_vision(png: bytes) -> str:
    raise AssertionError("a page with a text layer must never be sent to vision")


def test_chrome_printed_marathi_text_layer_is_fragmented():
    result = extract_pdf(
        DEVA_TEXT_LAYER_PDF.read_bytes(),
        max_pages=5,
        ocr=PageOcr(_settings(ocr_engine="none"), vision=_forbidden_vision),
        language="mr",
    )
    page = result.pages[0]
    source = "\n".join(_source_lines())
    assert deva_fragmentation(page.text) >= 0.3  # PDFium put spaces inside the words
    assert deva_fragmentation(source) <= 0.05
    assert _no_space(page.text) == _no_space(source)  # the only defect is spacing
    assert text_layer_suspect(page.text, "mr") == "fragmented"
    assert (page.method, page.label, result.warnings) == ("text", "पृष्ठ 1", ["text_layer_suspect"])


@pytest.mark.parametrize("source", ["02_hi", "04_mr", "ocr_proof_ground_truth"])
def test_exact_indian_sample_texts_are_not_fragmented(source):
    """Calibration (design D8): the exact texts of the Indian samples measure at most 0.05, block by block as
    ingestion measures them (the cause title of 04 is full of one-cluster abbreviations) and as a whole."""
    if source == "ocr_proof_ground_truth":
        blocks = [path.read_text(encoding="utf-8") for path in sorted(OCR_SMOKE_DIR.glob("*.gt.txt"))]
    else:
        path = IN_RECEIPT_HI_DOCX if source == "02_hi" else IN_REPLY_MR_DOCX
        blocks = [page.text for page in extract_docx(path.read_bytes(), max_blocks=500).pages]
    assert blocks
    for text in [*blocks, "\n\n".join(blocks)]:
        value = deva_fragmentation(text)
        assert value is not None and value <= 0.05, (value, text[:80])


# An exact Marathi cause title with cheque details (one-cluster abbreviations everywhere: मा., प्रा. लि., रा.,
# ता., जि., क्र., दि., रु.) and a Hindi receipt with real one-cluster words (हूँ, दी). Neither is fragmented.
CAUSE_TITLE_MR_LINES = [
    "मा. मुख्य न्यायदंडाधिकारी, पुणे यांचे न्यायालयात",
    "फौजदारी फिर्याद क्र. १२३/२०२६",
    "फिर्यादी: मुळशी व्हॅली बिल्डिंग सप्लाईज प्रा. लि., रा. पिरंगुट, ता. मुळशी, जि. पुणे.",
    "विरुद्ध",
    "आरोपी: विक्रम कुलकर्णी, कल्पित कन्स्ट्रक्शन्स, रा. बाणेर, ता. हवेली, जि. पुणे.",
    "धनादेशाचा तपशील:",
    "१. धनादेश क्र. ००४५१२, दि. १०.०८.२०२६, रु. ४,५०,०००/-",
    "२. बँक: उदाहरण सहकारी बँक लि., हिंजवडी शाखा.",
    "३. धनादेश न वटता परत आल्याचा दि. १४.०८.२०२६.",
    "४. मेमो मिळाल्याचा दि १७.०८.२०२६.",  # an abbreviation before a date without its period
    "५. नोटीस पाठवल्याचा दि. १०.०९.२०२६.",
    "आरोपीने नोटीस मिळूनही पंधरा दिवसांत रक्कम दिली नाही. म्हणून ही फिर्याद दाखल करण्यात येत आहे.",
]
RECEIPT_HI_LINES = [
    "मैं यह प्रमाणित करता हूँ कि नीचे दी गई तालिका में लिखा सारा माल साइट पर प्राप्त हुआ।",
    "चेक सं. 004512, दि. 10.08.2026, रु. 4,50,000/- का भुगतान भी नहीं हुआ।",
    "आपको यह भी सूचित किया जाता है कि राशि का भुगतान पंद्रह दिनों में करें।",
    "मुझे यह भी बताया गया कि बिल की प्रति आपको दी जा चुकी है।",
]


@pytest.mark.parametrize(
    ("lines", "language", "tesseract"),
    [(CAUSE_TITLE_MR_LINES, "mr", "mar+eng"), (RECEIPT_HI_LINES, "hi", "hin+eng")],
    ids=["mr_cause_title", "hi_receipt"],
)
def test_an_exact_layer_with_abbreviations_is_never_suspect_nor_read_again(
    fake_tesseract, lines, language, tesseract
):
    text = "\n".join(lines)
    value = deva_fragmentation(text)
    assert value is not None and value <= 0.05
    assert text_layer_suspect(text, language) is None
    fake = fake_tesseract(result=_tesseract_data([(1, 1, 1, "पाठ", 99.0)]))
    ocr = PageOcr(_settings(ocr_languages=FULL_ALLOW_LIST), languages=tesseract, vision=_forbidden_vision)
    result = extract_pdf(unicode_text_pdf(lines), max_pages=5, ocr=ocr, language=language)
    assert fake.calls == []  # the exact layer is kept, never replaced by an OCR reading
    assert (result.pages[0].method, result.warnings) == ("text", [])
    assert result.pages[0].text.split() == text.split()


@pytest.mark.parametrize("language", ["hu", "en"])
def test_latin_languages_never_check_the_text_layer(fake_tesseract, language):
    fake = fake_tesseract(result=_tesseract_data(_line_words(_source_lines(), 95.0)))
    result = extract_pdf(
        DEVA_TEXT_LAYER_PDF.read_bytes(), max_pages=5, ocr=PageOcr(_settings()), language=language
    )
    assert fake.calls == []
    assert (result.pages[0].method, result.warnings) == ("text", [])


def test_fragmented_layer_is_replaced_by_a_better_tesseract_reading(fake_tesseract):
    fake = fake_tesseract(result=_tesseract_data(_line_words(_source_lines(), 91.0)))
    ocr = PageOcr(_settings(ocr_languages=FULL_ALLOW_LIST), languages="mar+eng", vision=_forbidden_vision)
    result = extract_pdf(DEVA_TEXT_LAYER_PDF.read_bytes(), max_pages=5, ocr=ocr, language="mr")
    page = result.pages[0]
    assert fake.calls[0]["lang"] == "mar+eng"
    assert (page.method, page.ocr_confidence, page.label) == ("ocr", 91.0, "पृष्ठ 1")
    assert page.text == normalize_text("\n\n".join(_source_lines()))
    assert "धनादेश क्रमांक ००४५१२ हा माझ्या अशिलांनी" in page.text  # whole words again
    assert result.warnings == []
    assert result.ocr_used is True


def test_low_confidence_reread_keeps_the_layer_and_never_calls_vision(fake_tesseract):
    """A suspect page of a Hindi document, Tesseract below the threshold: vision is NOT the fallback here."""
    fake = fake_tesseract(result=_tesseract_data(_line_words(_source_lines(), 41.0)))
    ocr = PageOcr(_settings(), languages="hin+eng", vision=_forbidden_vision)
    result = extract_pdf(DEVA_TEXT_LAYER_PDF.read_bytes(), max_pages=5, ocr=ocr, language="hi")
    page = result.pages[0]
    assert len(fake.calls) == 1
    assert (page.method, page.ocr_confidence) == ("text", None)
    assert deva_fragmentation(page.text) >= 0.3  # the PDFium layer is kept
    assert result.warnings == ["text_layer_suspect"]


@pytest.mark.parametrize(
    ("kind", "confidence", "replaced"),
    [
        ("fragmented", 82.9, False),
        ("fragmented", 83.0, True),
        ("legacy_font", 75.0, False),
        ("legacy_font", 82.9, False),
        ("legacy_font", 83.0, True),
    ],
)
def test_the_production_threshold_gates_replacing_a_suspect_layer(fake_tesseract, kind, confidence, replaced):
    """The pipeline builds ``PageOcr`` with ``LOW_CONFIDENCE_THRESHOLDS[content_language]``, and a re-read
    replaces a suspect layer only at or above it (D10). Since the phase-4 calibration that is 83 for Hindi and
    Marathi: a reading at 60 to 82.9, which replaced the layer while every language was at 60, now keeps the
    layer and warns (the real-Tesseract re-reads of both fixtures measure about 94; open product decision)."""
    if kind == "fragmented":
        data, reading = DEVA_TEXT_LAYER_PDF.read_bytes(), _source_lines()
    else:
        sentences = shree_lipi_sentences("mr")
        data, reading = text_pdf([shree_lipi_lines(sentences)]), list(sentences)
    fake = fake_tesseract(result=_tesseract_data(_line_words(reading, confidence)))
    ocr = PageOcr(
        _settings(ocr_languages=FULL_ALLOW_LIST),
        languages="mar+eng",
        vision=_forbidden_vision,
        threshold=LOW_CONFIDENCE_THRESHOLDS["mr"],
    )
    result = extract_pdf(data, max_pages=5, ocr=ocr, language="mr")
    page = result.pages[0]
    assert len(fake.calls) == 1  # one Tesseract-only re-read, never vision
    if replaced:
        assert (page.method, page.ocr_confidence, result.warnings) == ("ocr", confidence, [])
    else:
        assert (page.method, page.ocr_confidence, result.warnings) == ("text", None, ["text_layer_suspect"])


def test_reread_that_is_not_better_keeps_the_layer(fake_tesseract):
    fragmented = (
        extract_pdf(DEVA_TEXT_LAYER_PDF.read_bytes(), max_pages=5, ocr=PageOcr(_settings(ocr_engine="none")))
        .pages[0]
        .text
    )
    fake_tesseract(result=_tesseract_data(_line_words(fragmented.splitlines(), 96.0)))
    ocr = PageOcr(_settings(), languages="mar+eng", vision=_forbidden_vision)
    result = extract_pdf(DEVA_TEXT_LAYER_PDF.read_bytes(), max_pages=5, ocr=ocr, language="mr")
    assert (result.pages[0].method, result.warnings) == ("text", ["text_layer_suspect"])


@pytest.mark.parametrize(
    "error",
    [pytesseract.TesseractNotFoundError(), RuntimeError("Tesseract process timeout")],
    ids=["missing", "timeout"],
)
def test_reread_failures_keep_the_layer_with_the_suspect_warning_only(fake_tesseract, error):
    fake_tesseract(error=error)
    ocr = PageOcr(_settings(), languages="mar+eng", vision=_forbidden_vision)
    result = extract_pdf(DEVA_TEXT_LAYER_PDF.read_bytes(), max_pages=5, ocr=ocr, language="mr")
    assert (result.pages[0].method, result.warnings) == ("text", ["text_layer_suspect"])


def test_suspect_layer_without_a_tesseract_model_warns_without_ocr(fake_tesseract):
    fake = fake_tesseract(result=_tesseract_data(_line_words(_source_lines(), 95.0)))
    ocr = PageOcr(_settings(ocr_languages="hun+eng"), languages=None, vision=_forbidden_vision)
    result = extract_pdf(DEVA_TEXT_LAYER_PDF.read_bytes(), max_pages=5, ocr=ocr, language="mr")
    assert fake.calls == []
    assert result.warnings == ["text_layer_suspect"]


HINDI_RECEIPT_LINES = (
    "मैं, राजेश यादव, कल्पित रेज़िडेंसी, हिंजवडी (काल्पनिक) साइट पर कल्पित कंस्ट्रक्शन्स का साइट सुपरवाइज़र हूँ।",
    "मैं पुष्टि करता हूँ कि नीचे दी गई तालिका में लिखा सारा माल साइट पर प्राप्त हुआ है।",
    "सारा माल अच्छी हालत में प्राप्त हुआ है और किसी भी सामान में कोई कमी या खराबी नहीं पाई गई।",
    "स्टील और सीमेंट की गुणवत्ता की जाँच माल उतारते समय साइट पर ही की गई।",
)
ENGLISH_ANNEXURE_LINES = [
    "ANNEXURE A - Statement of account of the complainant",
    "The said cheque was returned unpaid on 14.08.2026 with the remark Funds Insufficient.",
    "No cash receipt is recorded for the customer in the books of account of the company.",
]


def test_legacy_font_layer_is_suspect_but_an_english_annexure_is_not(fake_tesseract):
    fake = fake_tesseract(result=_tesseract_data(_line_words(HINDI_RECEIPT_LINES, 88.0)))
    data = text_pdf([list(LEGACY_FONT_LINES), ENGLISH_ANNEXURE_LINES])
    ocr = PageOcr(_settings(ocr_languages=FULL_ALLOW_LIST), languages="hin+eng", vision=_forbidden_vision)
    result = extract_pdf(data, max_pages=5, ocr=ocr, language="hi")
    legacy, annexure = result.pages
    assert len(fake.calls) == 1  # only the legacy-font page is read again
    assert (legacy.method, legacy.ocr_confidence) == ("ocr", 88.0)
    assert legacy.text.startswith("मैं, राजेश यादव")
    assert devanagari_share(legacy.text) > 0.9
    assert (annexure.method, annexure.label) == ("text", "पृष्ठ 2")
    assert annexure.text.startswith("ANNEXURE A")
    assert result.warnings == []


def test_legacy_font_layer_is_kept_when_ocr_does_not_find_devanagari(fake_tesseract):
    fake_tesseract(result=_tesseract_data(_line_words(LEGACY_FONT_LINES, 90.0)))
    ocr = PageOcr(_settings(), languages="hin+eng", vision=_forbidden_vision)
    result = extract_pdf(text_pdf([list(LEGACY_FONT_LINES)]), max_pages=5, ocr=ocr, language="hi")
    assert (result.pages[0].method, result.warnings) == ("text", ["text_layer_suspect"])
    off = extract_pdf(
        text_pdf([list(LEGACY_FONT_LINES)]),
        max_pages=5,
        ocr=PageOcr(_settings(ocr_engine="none")),
        language="mr",
    )
    assert off.warnings == ["text_layer_suspect"]


# A tabular English annexure (fictional bank): hardly any English function words, like a letterhead or a
# statement of account, but no Kruti Dev glyph codes (a lowercase-to-uppercase switch inside a token).
ENGLISH_TABLE_ANNEXURE_LINES = [
    "UDAHARAN SAHAKARI BANK LTD. (FICTIONAL)",
    "Hinjewadi Branch, Pune 411057  IFSC: UDSB0000123",
    "Statement of Account",
    "Account No: 001234567890  Account Type: Current",
    "Customer: KALPIT CONSTRUCTIONS  Period: 01/07/2026 - 30/09/2026",
    "Date Narration Chq/Ref No Value Date Withdrawal Deposit Balance",
    "01/07/2026 OPENING BALANCE 1,25,000.00",
    "05/07/2026 NEFT-MULSHI VALLEY 220,000.00 3,45,000.00",
    "14/08/2026 CHQ RET 004512 FUNDS INSUFFICIENT 004512 14/08/2026 4,50,000.00",
    "14/08/2026 CHQ RET CHGS INCL GST 590.00",
    "30/09/2026 CLOSING BALANCE 2,95,410.00",
]


def test_english_table_annexures_are_not_legacy_font(fake_tesseract):
    statement = extract_docx(IN_STATEMENT_EN_DOCX.read_bytes(), max_blocks=500).pages[0].text
    table = "\n".join(ENGLISH_TABLE_ANNEXURE_LINES)
    for text in (statement, table):  # page 1 of sample 05: letterhead, GSTIN, customer block, table header
        assert sum(ch.isalpha() for ch in text) >= 100 and devanagari_share(text) < 0.1
        for language in ("hi", "mr"):
            assert text_layer_suspect(text, language) is None
    fake = fake_tesseract(result=_tesseract_data([(1, 1, 1, "पाठ", 99.0)]))
    ocr = PageOcr(_settings(ocr_languages=FULL_ALLOW_LIST), languages="mar+eng", vision=_forbidden_vision)
    result = extract_pdf(text_pdf([ENGLISH_TABLE_ANNEXURE_LINES]), max_pages=5, ocr=ocr, language="mr")
    assert fake.calls == []
    assert (result.pages[0].method, result.warnings) == ("text", [])


def test_text_layer_suspect_rules():
    legacy = "\n".join(LEGACY_FONT_LINES)
    assert text_layer_suspect(legacy, "hi") == "legacy_font"
    assert text_layer_suspect(legacy, "en") is None  # Latin-script documents are never checked
    assert text_layer_suspect("\n".join(ENGLISH_ANNEXURE_LINES), "mr") is None
    assert text_layer_suspect("\n".join(HINDI_RECEIPT_LINES), "hi") is None  # natural Hindi prose
    assert text_layer_suspect("eSa jkts'k ;kno", "hi") is None  # too few letters to judge
    reply = (
        "माझ्या अशिलांना आपली नोटीस दिनांक १४.०९.२०२६ रोजी मिळाली, हे माझे अशील मान्य करतात. "
        "नोटिशीतील मजकूर माझ्या अशिलांना मान्य नाही. सदर रकमेची पावती माझ्या अशिलांना देण्यात आली नाही."
    )
    assert text_layer_suspect(reply, "mr") is None


# --------------------------------------------------------------------------- Shree-Lipi layers (2026-10-26)
# Shree-Lipi is the primary legacy-font check (product owner: the target firms are mostly in Maharashtra);
# the Kruti Dev check stays as the second signal. The layers are the real sentences of the Indian samples
# (samples/source/in/case_facts_in.py) encoded as Shree-Dev-0714 codes (fixtures/ingestion/shree_lipi.py).
ENGLISH_LINES_ON_A_MARATHI_PAGE = [
    "Cheque No. 004512 dated 10.08.2026 drawn on Udaharan Sahakari Bank Ltd. (fictional), Hinjewadi Branch.",
    "The cheque was returned unpaid on 14.08.2026 with the remark Funds Insufficient.",
]
ORDINARY_LATIN_TEXT = (
    "Café au lait at the Hôtel Rénové: Mr. Kovács Ödön and Ms. Szűcs Éva paid ₹ 4,50,000 at 25°C in Zürich. "
    "The naïve façade, a résumé, déjà vu, Ångström, Øresund and Æsir; ½ kg, 3×4 m², Rs. 590/- and § 138."
)
# Underscores everywhere (a worst case): more than 15 % of the tokens, but one symbol only.
UNDERSCORE_LETTERHEAD = (
    "Kalpit Legal Chambers, Office No. 7, Karve Road, Kothrud, Pune 411000. E-mail: "
    "meera_deshpande@deshpande-advocates.example, accounts_team@mulshi-valley.example, "
    "s_more@more-law.example. Ref: DA/2026/0138. Enclosures: notice_scan_01.pdf, memo_scan_02.pdf, "
    "statement_of_account.pdf"
)
# Uploaded files listed by URL and Windows path, with symbols next to letters (°C, Nº, approx~10): the URLs
# and paths are left out like e-mail addresses (counted, they gave a share of 0.18 with 5 symbols).
ENGLISH_FILE_LIST = (
    "Documents uploaded: https://example.org/files/notice_scan_01.pdf, "
    "https://example.org/~legal/reply_mr.pdf, "
    r"D:\Cases\2026\Notice\memo_scan.pdf, C:\Users\Clerk\Desktop\statement_of_account.xlsx, "
    "temperature 25°C, Nº 5, the ratio 3:2, approx~10 cases, 2^10, file_name_final_v2.docx, "
    "see clause 4(b), as per Section 138 of the N.I. Act read with Section 142, the complainant states "
    "that the "
    "accused issued the cheque towards discharge of a legally enforceable debt and liability. "
) * 2


def _shree_lipi_text(language: str) -> str:
    return "\n".join(shree_lipi_lines(shree_lipi_sentences(language)))


def _mixed_page_lines() -> list[str]:
    """A Marathi Shree-Lipi page with two English lines (set in a Latin font) in the middle."""
    marathi = shree_lipi_lines(shree_lipi_sentences("mr"))
    return [*marathi[:6], *ENGLISH_LINES_ON_A_MARATHI_PAGE, *marathi[6:]]


def _latin_markers(text: str) -> int:
    return sum(1 for token in WORD_RE.findall(text.casefold()) if token in EN_MARKERS | HU_MARKERS)


SHREE_LIPI_HAND_CHECKED = {
    "धनादेश क्रमांक ००४५१२": "YZmXoe H«_m§H 004512",
    "माझ्या अशिलांना": "_mÂ`m Apebm§Zm",
    "निर्णय फिर्यादीने": "pZU©` p\\`m©XrZo",
    "शुद्ध प्रत स्वतः बँकेत": "ewÕ àV ñdV… ~±HoV",
    "ॲड. हूँ। TMT": "A°S. hy±& TMT",
}


def _shree_lipi_fixture_texts() -> list[str]:
    """Everything the Shree-Lipi fixtures encode: the Marathi and Hindi sample sentences, the Marathi OCR
    proof page (``₹`` written रु.) and the hand-checked strings."""
    truth = (OCR_SMOKE_DIR / "mr_clean.gt.txt").read_text(encoding="utf-8").replace("₹", "रु.")
    return [*shree_lipi_sentences("mr"), *shree_lipi_sentences("hi"), truth, *SHREE_LIPI_HAND_CHECKED]


def test_the_shree_lipi_fixture_encoder():
    """Hand-checked codes (Shree-Dev-0714 layout, see the encoder's sources): consonants on ASCII letters and
    symbols, half forms and conjuncts on Latin-1, the short-i sign first, the reph last, digits as ASCII."""
    for text, codes in SHREE_LIPI_HAND_CHECKED.items():
        assert shree_lipi.encode(text) == codes
    # No code: the caller writes रु. for ₹, the fixtures avoid the eyelash ra, and the encoder knows only the
    # letters, half forms and signs the fixtures use (no ङ, no half ह, no virama at a word end).
    for unknown in ("₹ 4,50,000", "अपुऱ्या", "वाङ्मय", "ब्राह्मण", "वाक्"):
        with pytest.raises(ValueError):
            shree_lipi.encode(unknown)


def test_the_shree_lipi_encoder_holds_only_codes_the_fixtures_use(monkeypatch):
    """Neither source of the layout licenses its table (see the encoder's docstring), so the encoder keeps
    only the codes the fixtures use: every table entry is looked up while the fixture texts are encoded, and
    each single code (rakar, reph, nukta, short i, danda) is written for a text that does not contain it."""
    used: dict[str, set[str]] = {}

    class Recording(dict[str, str]):
        def __init__(self, name: str, data: dict[str, str]) -> None:
            super().__init__(data)
            self.name = name

        def __getitem__(self, key: str) -> str:
            used.setdefault(self.name, set()).add(key)
            return super().__getitem__(key)

        def __contains__(self, key: object) -> bool:
            found = super().__contains__(key)
            if found and isinstance(key, str):
                used.setdefault(self.name, set()).add(key)
            return found

    tables = {name: dict(getattr(shree_lipi, name)) for name in shree_lipi.TABLES}
    assert sum(len(table) for table in tables.values()) == 73  # the count the encoder's docstring states
    for name, table in tables.items():
        monkeypatch.setattr(shree_lipi, name, Recording(name, table))
    texts = _shree_lipi_fixture_texts()
    encoded = [shree_lipi.encode(text) for text in texts]
    unused = {name: sorted(set(table) - used.get(name, set())) for name, table in tables.items()}
    assert not any(unused.values()), unused
    singles = (
        shree_lipi.RAKAR,
        shree_lipi.REPH,
        shree_lipi.NUKTA_CODE,
        shree_lipi.SHORT_I,
        shree_lipi.DANDA_CODE,
    )
    for code in singles:
        assert any(code in out and code not in text for text, out in zip(texts, encoded, strict=True)), code


@pytest.mark.parametrize("language", ["mr", "hi"])
def test_shree_lipi_layer_round_trips_through_pdfium_and_is_legacy_font(language):
    lines = shree_lipi_lines(shree_lipi_sentences(language))
    off = PageOcr(_settings(ocr_engine="none"))
    layer = extract_pdf(text_pdf([lines]), max_pages=5, ocr=off, language="en").pages[0].text
    assert layer == "\n".join(lines)  # Windows-1252 codes come back as written
    assert devanagari_share(layer) == 0.0
    assert text_layer_suspect(layer, language) == "legacy_font"


@pytest.mark.parametrize(("language", "tesseract"), [("mr", "mar+eng"), ("hi", "hin+eng")], ids=["mr", "hi"])
def test_shree_lipi_layer_is_replaced_by_a_tesseract_reading(fake_tesseract, language, tesseract):
    sentences = shree_lipi_sentences(language)
    fake = fake_tesseract(result=_tesseract_data(_line_words(sentences, 89.0)))
    settings = _settings(ocr_languages=FULL_ALLOW_LIST)
    ocr = PageOcr(settings, languages=resolve_ocr_languages(settings, language), vision=_forbidden_vision)
    result = extract_pdf(text_pdf([shree_lipi_lines(sentences)]), max_pages=5, ocr=ocr, language=language)
    page = result.pages[0]
    assert [call["lang"] for call in fake.calls] == [tesseract]  # one Tesseract-only re-read, never vision
    assert (page.method, page.ocr_confidence, page.label) == ("ocr", 89.0, "पृष्ठ 1")
    assert page.text == normalize_text("\n\n".join(sentences))
    assert (result.warnings, result.ocr_used) == ([], True)


def test_a_shree_lipi_page_with_english_lines_is_legacy_font(fake_tesseract):
    """The English lines bring function words, which stop the Kruti Dev check; the Shree-Lipi check does not
    depend on them."""
    lines = _mixed_page_lines()
    text = "\n".join(lines)
    assert _latin_markers(text) > LEGACY_FONT_MAX_LATIN_MARKERS  # the Kruti Dev check alone would pass it
    score = shree_lipi_score(text)
    assert score.share >= 0.3 and score.symbols >= 7  # measured 0.37 and 8
    assert text_layer_suspect(text, "mr") == "legacy_font"
    reading = [
        *shree_lipi_sentences("mr")[:4],
        *ENGLISH_LINES_ON_A_MARATHI_PAGE,
        *shree_lipi_sentences("mr")[4:],
    ]
    fake = fake_tesseract(result=_tesseract_data(_line_words(reading, 87.0)))
    ocr = PageOcr(_settings(ocr_languages=FULL_ALLOW_LIST), languages="mar+eng", vision=_forbidden_vision)
    result = extract_pdf(text_pdf([lines]), max_pages=5, ocr=ocr, language="mr")
    assert len(fake.calls) == 1
    assert (result.pages[0].method, result.warnings) == ("ocr", [])
    assert "Funds Insufficient" in result.pages[0].text and "धनादेश" in result.pages[0].text


def test_shree_lipi_layer_is_kept_when_ocr_does_not_find_devanagari(fake_tesseract):
    lines = shree_lipi_lines(shree_lipi_sentences("mr"))
    fake_tesseract(result=_tesseract_data(_line_words(lines, 92.0)))  # Tesseract reads the same gibberish
    ocr = PageOcr(_settings(), languages="mar+eng", vision=_forbidden_vision)
    result = extract_pdf(text_pdf([lines]), max_pages=5, ocr=ocr, language="mr")
    assert (result.pages[0].method, result.pages[0].text) == ("text", "\n".join(lines))
    assert result.warnings == ["text_layer_suspect"]
    off = extract_pdf(
        text_pdf([lines]), max_pages=5, ocr=PageOcr(_settings(ocr_engine="none")), language="hi"
    )
    assert (off.pages[0].method, off.warnings) == ("text", ["text_layer_suspect"])


@pytest.mark.parametrize("language", ["hu", "en"])
def test_latin_languages_never_check_a_shree_lipi_layer(fake_tesseract, language):
    fake = fake_tesseract(result=_tesseract_data(_line_words(shree_lipi_sentences("mr"), 95.0)))
    data = text_pdf([shree_lipi_lines(shree_lipi_sentences("mr"))])
    result = extract_pdf(data, max_pages=5, ocr=PageOcr(_settings()), language=language)
    assert fake.calls == []
    assert (result.pages[0].method, result.warnings) == ("text", [])
    assert text_layer_suspect(result.pages[0].text, language) is None


@pytest.mark.parametrize("source", ["mr_reply", "hi_receipt", "mr_ocr_proof_page", "mixed_page"])
def test_shree_lipi_calibration_positives(source):
    """Measured: 0.46 / 8 symbols (Marathi reply), 0.43 / 9 (Hindi receipt), 0.29 / 9 (the Marathi OCR proof
    page with its English line, ₹ written रु.), 0.37 / 8 (two English lines). Thresholds: 0.15 and 4."""
    if source == "mixed_page":
        text = "\n".join(_mixed_page_lines())
    elif source == "mr_ocr_proof_page":
        truth = (OCR_SMOKE_DIR / "mr_clean.gt.txt").read_text(encoding="utf-8").replace("₹", "रु.")
        text = shree_lipi.encode(truth)
    else:
        text = _shree_lipi_text("mr" if source == "mr_reply" else "hi")
    score = shree_lipi_score(text)
    assert (SHREE_LIPI_MIN_GLYPH_CODE_SHARE, SHREE_LIPI_MIN_SYMBOLS) == (0.15, 4)
    assert score.share >= 0.28 and score.symbols >= 8, score  # margins of 1.9x and 2x at least
    assert text_layer_suspect(text, "mr") == text_layer_suspect(text, "hi") == "legacy_font"


def _sample_text_layers() -> list[tuple[str, str]]:
    """Every text layer of the repository's samples that a Hindi or Marathi document could carry:
    ``(name, text)`` per PDF page or DOCX block (English, Hungarian, Hindi, Marathi)."""
    off = PageOcr(_settings(ocr_engine="none"))
    layers: list[tuple[str, str]] = []
    pdfs = [SAMPLE_PDF, REPO_SAMPLES_DIR / "05_fizetesi_felszolitas.pdf", IN_NOTICE_EN_PDF]
    for path in pdfs:
        for page in extract_pdf(path.read_bytes(), max_pages=50, ocr=off, language="en").pages:
            layers.append((f"{path.name} {page.label}", page.text))
    docxs = [SAMPLE_DOCX, REPO_SAMPLES_DIR / "04_levelezes.docx", IN_RECEIPT_HI_DOCX, IN_REPLY_MR_DOCX]
    for path in [*docxs, IN_STATEMENT_EN_DOCX]:
        for page in extract_docx(path.read_bytes(), max_blocks=500).pages:
            layers.append((f"{path.name} {page.label}", page.text))
    return layers


def test_shree_lipi_check_never_flags_the_sample_text_layers():
    """Calibration negatives: every sample text layer measures 0 (no glyph-code token at all)."""
    layers = _sample_text_layers()
    assert len(layers) >= 20
    for name, text in layers:
        assert shree_lipi_score(text) == (0.0, 0), name
        for language in ("hi", "mr"):
            assert text_layer_suspect(text, language) is None, name


@pytest.mark.parametrize(
    "source",
    [
        "statement_page_1",
        "table_annexure",
        "annexure",
        "ordinary_latin",
        "underscore_letterhead",
        "file_list",
        "kruti_dev",
    ],
)
def test_shree_lipi_check_is_not_fooled_by_tables_accents_or_underscores(source):
    """Measured: 0 (sample 05 page 1, the bank statement, the annexure), 0.03 / 1 symbol (accented Latin-1
    letters, ₹ and °), 0.06 / 2 (Kruti Dev, which the second signal flags). The underscore letterhead passes
    the share (0.19) and is stopped by the symbol count (1); the file list has 4 symbols (_ ° º ~) and is
    stopped by the share (0.10), once its URLs and Windows paths are left out."""
    texts = {
        "statement_page_1": extract_docx(IN_STATEMENT_EN_DOCX.read_bytes(), max_blocks=500).pages[0].text,
        "table_annexure": "\n".join(ENGLISH_TABLE_ANNEXURE_LINES),
        "annexure": "\n".join(ENGLISH_ANNEXURE_LINES),
        "ordinary_latin": ORDINARY_LATIN_TEXT,
        "underscore_letterhead": UNDERSCORE_LETTERHEAD,
        "file_list": ENGLISH_FILE_LIST,
        "kruti_dev": "\n".join(LEGACY_FONT_LINES),
    }
    text = texts[source]
    score = shree_lipi_score(text)
    if source == "underscore_letterhead":
        assert score.share >= SHREE_LIPI_MIN_GLYPH_CODE_SHARE and score.symbols == 1, score
    elif source == "file_list":
        assert score.share < 0.11 and score.symbols == 4, score
        # The left-out tokens: two URLs and two Windows paths per copy, each with a glyph-code symbol.
        assert shree_lipi_score(text.replace("://", " ").replace(":\\", " ")).share > score.share
    else:
        assert score.share < SHREE_LIPI_MIN_GLYPH_CODE_SHARE and score.symbols <= 2, score
    expected = "legacy_font" if source == "kruti_dev" else None
    for language in ("hi", "mr"):
        assert text_layer_suspect(text, language) == expected


def test_chrome_printed_marathi_layer_stays_fragmented_not_legacy_font():
    off = PageOcr(_settings(ocr_engine="none"))
    layer = extract_pdf(DEVA_TEXT_LAYER_PDF.read_bytes(), max_pages=5, ocr=off, language="en").pages[0].text
    assert shree_lipi_score(layer) == (0.0, 0)
    assert text_layer_suspect(layer, "mr") == text_layer_suspect(layer, "hi") == "fragmented"


@cache
def _shree_lipi_scan_pdf() -> tuple[bytes, str]:
    """The Marathi OCR proof page (``mr_clean.pdf``, 300 DPI) with its ground truth as an invisible
    Shree-Lipi text layer: Devanagari glyphs on the page, legacy codes in the layer. Also the ground truth."""
    truth = (OCR_SMOKE_DIR / "mr_clean.gt.txt").read_text(encoding="utf-8")
    lines = [shree_lipi.encode(line.replace("₹", "रु.")) for line in truth.splitlines() if line.strip()]
    image = render_pdf_page((OCR_SMOKE_DIR / "mr_clean.pdf").read_bytes(), dpi=300)
    return image_with_text_layer_pdf(image, lines, dpi=300), truth


def test_shree_lipi_scan_fixture_has_the_legacy_layer_and_the_devanagari_image(fake_tesseract):
    data, _ = _shree_lipi_scan_pdf()
    off = PageOcr(_settings(ocr_engine="none"))
    layer = extract_pdf(data, max_pages=5, ocr=off, language="en").pages[0].text
    assert layer.startswith("YZmXoe naV Amë`m~m~V")  # धनादेश परत आल्याबाबत
    assert text_layer_suspect(layer, "mr") == "legacy_font"
    fake = fake_tesseract(result=_tesseract_data([(1, 1, 1, "धनादेश", 90.0)]))
    ocr = PageOcr(_settings(ocr_languages=FULL_ALLOW_LIST), languages="mar+eng", vision=_forbidden_vision)
    result = extract_pdf(data, max_pages=5, ocr=ocr, language="mr")
    assert (result.pages[0].method, result.pages[0].text) == ("ocr", "धनादेश")
    width, _ = fake.calls[0]["size"]
    assert abs(width - 2480) <= 3  # the page is re-rendered at 300 DPI, as every OCR page


@pytest.mark.skipif(
    shutil.which("tesseract") is None, reason="Tesseract is not installed (it is in the Docker image)"
)
def test_real_tesseract_rereads_a_shree_lipi_layer():
    """A page whose glyphs are Devanagari and whose text layer is Shree-Lipi: real Tesseract (mar+eng, never
    vision) reads the page, and its mostly Devanagari text replaces the layer."""
    if "mar" not in set(pytesseract.get_languages(config="")):
        pytest.skip("the Tesseract Marathi model (mar) is not installed")
    data, truth = _shree_lipi_scan_pdf()
    settings = _settings(ocr_languages=FULL_ALLOW_LIST)
    ocr = PageOcr(
        settings,
        languages=resolve_ocr_languages(settings, "mr"),
        vision=_forbidden_vision,
        threshold=LOW_CONFIDENCE_THRESHOLDS["mr"],  # as the pipeline builds it: the re-read must reach 83
    )
    result = extract_pdf(data, max_pages=5, ocr=ocr, language="mr")
    page = result.pages[0]
    gate_truth = _gate_text(truth)
    cer_gate = Levenshtein.distance(_gate_text(page.text), gate_truth) / len(gate_truth)
    print(
        json.dumps({"method": page.method, "confidence": page.ocr_confidence, "cer_gate": round(cer_gate, 4)})
    )
    assert page.method == "ocr", result.warnings
    assert result.warnings == []
    assert devanagari_share(page.text) >= 0.6
    assert shree_lipi_score(page.text).share < SHREE_LIPI_MIN_GLYPH_CODE_SHARE  # no legacy codes left
    # The proof pages' 5 % target: the image is a 300 DPI re-render of mr_clean.pdf, whose gate CER measured
    # 0.0015 to 0.0061 in the api image (docs/testing.md).
    assert cer_gate <= 0.05


@pytest.mark.skipif(
    shutil.which("tesseract") is None, reason="Tesseract is not installed (it is in the Docker image)"
)
def test_real_tesseract_rereads_the_fragmented_marathi_layer():
    if "mar" not in set(pytesseract.get_languages(config="")):
        pytest.skip("the Tesseract Marathi model (mar) is not installed")
    settings = _settings(ocr_languages=FULL_ALLOW_LIST)
    ocr = PageOcr(
        settings,
        languages=resolve_ocr_languages(settings, "mr"),
        vision=_forbidden_vision,
        threshold=LOW_CONFIDENCE_THRESHOLDS["mr"],  # as the pipeline builds it: the re-read must reach 83
    )
    result = extract_pdf(DEVA_TEXT_LAYER_PDF.read_bytes(), max_pages=5, ocr=ocr, language="mr")
    page = result.pages[0]
    truth = _gate_text(" ".join(_source_lines()))
    cer_gate = Levenshtein.distance(_gate_text(page.text), truth) / len(truth)
    print(
        json.dumps({"method": page.method, "confidence": page.ocr_confidence, "cer_gate": round(cer_gate, 4)})
    )
    assert page.method == "ocr", result.warnings
    assert deva_fragmentation(page.text) <= 0.2
    # Judged like the OCR proof pages (gate CER within the 5% target). Exact sentences are too strict an
    # oracle for real OCR: the Debian "fast" mar model reads an occasional word wrongly (measured in the
    # wave-2 gate on the earlier version of the fixture, whose sentences still ended with dandas that the
    # model read as "|": CER 0.021, 3 of 7 sentences verbatim; the fixture now ends them with ".").
    assert cer_gate <= 0.05
    ocr_text = fold_match(_no_space(page.text))
    found = [line for line in _source_lines() if fold_match(_no_space(line)) in ocr_text]
    assert len(found) >= 2, found


# --------------------------------------------------------------------------- real Devanagari OCR (proof)
def _ocr_smoke_fixtures() -> list[dict]:
    path = OCR_SMOKE_DIR / "manifest.json"
    if not path.is_file():
        return []
    fixtures: list[dict] = json.loads(path.read_text(encoding="utf-8"))["fixtures"]
    return fixtures


def _gate_text(text: str) -> str:
    return " ".join(fold_match(normalize_text(text)).split())


def _installed_tesseract_languages() -> set[str]:
    if shutil.which("tesseract") is None:
        return set()
    try:
        return set(pytesseract.get_languages(config=""))
    except (pytesseract.TesseractNotFoundError, pytesseract.TesseractError, OSError):
        return set()


@pytest.mark.parametrize("fixture", _ocr_smoke_fixtures(), ids=lambda f: f["file"].removesuffix(".pdf"))
def test_real_tesseract_reads_devanagari_scans(fixture):
    """The OCR proof pages, judged exactly like ``python -m verdictum.ocr_selftest`` judges them."""
    installed = _installed_tesseract_languages()
    if not {"hin", "mar"} <= installed:
        pytest.skip("the Tesseract Hindi and Marathi models (hin, mar) are not installed")
    if fixture["file"] == "mr_inkspread.pdf" and "mar_best" not in installed:
        # Its tokens need the Marathi cross-check (OB-33). The image has mar_best, and CI's container job
        # reads the page there with the self-test; CI's backend job has Ubuntu's models and the pinned hin.
        pytest.skip("mr_inkspread needs the Marathi cross-check model mar_best (it is in the image)")
    data = (OCR_SMOKE_DIR / fixture["file"]).read_bytes()
    assert hashlib.sha256(data).hexdigest() == fixture["sha256"]
    assert len(data) == fixture["size_bytes"]
    language = fixture["content_language"]
    settings = _settings(ocr_languages=FULL_ALLOW_LIST)
    ocr = PageOcr(
        settings,
        languages=resolve_ocr_languages(settings, language),
        threshold=LOW_CONFIDENCE_THRESHOLDS[language],
        # As ingestion reads it; where mar_best is missing the cross-check is skipped with a warning.
        cross_check=resolve_ocr_cross_check(settings, language),
    )
    result = extract_pdf(data, max_pages=5, ocr=ocr, language=language)
    page = result.pages[0]
    truth = (OCR_SMOKE_DIR / fixture["ground_truth"]).read_text(encoding="utf-8")
    gate_ocr, gate_truth = _gate_text(page.text), _gate_text(truth)
    raw_ocr, raw_truth = " ".join(normalize_text(page.text).split()), " ".join(normalize_text(truth).split())
    cer_gate = Levenshtein.distance(gate_ocr, gate_truth) / len(gate_truth)
    cer_raw = Levenshtein.distance(raw_ocr, raw_truth) / len(raw_truth)
    missing = [token for token in fixture["must_contain"] if token not in fold_search(page.text)]
    print(
        json.dumps(
            {
                "file": fixture["file"],
                "language": language,
                "tesseract": ocr.languages,
                "confidence": page.ocr_confidence,
                "cer_gate": round(cer_gate, 4),
                "cer_raw": round(cer_raw, 4),
                "missing_tokens": missing,
            },
            ensure_ascii=False,
        )
    )
    # Sanity gates (always enforced).
    assert page.method == "ocr"
    assert isinstance(page.ocr_confidence, float)
    letters = sum(1 for ch in page.text if unicodedata.category(ch).startswith("L"))
    assert letters >= 200
    assert devanagari_share(page.text) >= 0.6
    # Every proof page, mr_degraded too, reads above the calibrated hi/mr threshold (languages.py).
    assert "ocr_low_confidence" not in result.warnings
    # Phase-2 thresholds, once the manifest sets them.
    if fixture["max_cer"] is not None:
        assert cer_gate <= fixture["max_cer"]
    if fixture["enforce_must_contain"]:
        assert missing == []


# --------------------------------------------------------------------------- DOCX
def test_docx_blocks_have_paragraph_labels():
    paragraphs = [f"{i}. bekezdés szövege." for i in range(1, 31)]
    result = extract_docx(docx_bytes(paragraphs), max_blocks=100)
    assert [(p.page_no, p.label, p.method) for p in result.pages] == [
        (1, "¶ 1–12", "docx"),
        (2, "¶ 13–24", "docx"),
        (3, "¶ 25–30", "docx"),
    ]
    assert result.pages[0].text.split("\n\n")[0] == "1. bekezdés szövege."
    assert result.pages[2].text.split("\n\n")[-1] == "30. bekezdés szövege."


def test_docx_tables_in_body_order_and_empty_paragraphs_skipped():
    blocks: list = [
        "Bevezető.",
        "",
        [["Ssz.", "Hiányosság", "Határidő"], ["1.", "Fészkesedés", "2026. július 31."]],
        "Záró.",
    ]
    result = extract_docx(docx_bytes(blocks), max_blocks=10)
    assert result.pages[0].text.split("\n\n") == [
        "Bevezető.",
        "Ssz. | Hiányosság | Határidő",
        "1. | Fészkesedés | 2026. július 31.",
        "Záró.",
    ]
    assert result.pages[0].label == "¶ 1–4"


def test_docx_blocks_split_by_size():
    long_paragraph = "A Vállalkozó a munkát elvégezte. " * 60  # ~2000 chars
    result = extract_docx(docx_bytes([long_paragraph, long_paragraph, "rövid"]), max_blocks=10)
    assert [p.label for p in result.pages] == ["¶ 1", "¶ 2–3"]
    assert all(len(p.text) <= BLOCK_CHARS or p.label == "¶ 1" for p in result.pages)


def test_docx_tracked_changes_merged_cells_and_alternate_content():
    body = (
        "<w:p><w:r><w:t>Elfogadott </w:t></w:r><w:ins><w:r><w:t>beszúrt</w:t></w:r></w:ins>"
        "<w:del><w:r><w:delText>törölt</w:delText></w:r></w:del><w:r><w:tab/><w:t>szöveg</w:t></w:r></w:p>"
        '<w:p><w:r><w:instrText>HYPERLINK "https://x"</w:instrText></w:r><w:r><w:t>Hivatkozás</w:t></w:r></w:p>'
        "<w:tbl>"
        '<w:tr><w:tc><w:tcPr><w:vMerge w:val="restart"/></w:tcPr>'
        "<w:p><w:r><w:t>Egyesített</w:t></w:r></w:p></w:tc>"
        "<w:tc><w:p><w:r><w:t>A</w:t></w:r></w:p></w:tc></w:tr>"
        "<w:tr><w:tc><w:tcPr><w:vMerge/></w:tcPr><w:p/></w:tc><w:tc><w:p><w:r><w:t>B</w:t></w:r></w:p></w:tc></w:tr>"
        "</w:tbl>"
        '<w:p><w:r><mc:AlternateContent><mc:Choice Requires="wps"><w:t>Választott</w:t></mc:Choice>'
        "<mc:Fallback><w:t>Tartalék</w:t></mc:Fallback></mc:AlternateContent></w:r></w:p>"
        "<w:sdt><w:sdtContent><w:p><w:r><w:t>Tartalomvezérlő</w:t></w:r></w:p></w:sdtContent></w:sdt>"
    )
    result = extract_docx(zip_bytes(minimal_docx_entries(body)), max_blocks=10)
    assert result.pages[0].text.split("\n\n") == [
        "Elfogadott beszúrt szöveg",
        "Hivatkozás",
        "Egyesített | A",
        "| B",
        "Választott",
        "Tartalomvezérlő",
    ]


def test_hungarian_sample_docx():
    result = extract_docx(SAMPLE_DOCX.read_bytes(), max_blocks=500)
    assert result.pages[0].label.startswith("¶ 1–")
    text = "\n\n".join(p.text for p in result.pages)
    assert "MŰSZAKI ÁTADÁS-ÁTVÉTELI JEGYZŐKÖNYV" in text
    assert "1. | Fészkesedés a födém alsó síkján" in text
    assert "A Felek egyéb észrevételt nem tettek." in text
    numbers = []
    for page in result.pages:
        first, _, last = page.label.removeprefix("¶ ").partition("–")
        numbers.append((int(first), int(last or first)))
        assert len(page.text.split("\n\n")) == numbers[-1][1] - numbers[-1][0] + 1
    assert all(b[0] == a[1] + 1 for a, b in itertools.pairwise(numbers))


def test_docx_errors():
    with pytest.raises(IngestionError) as info:
        extract_docx(
            zip_bytes({"[Content_Types].xml": b"<x/>", "word/document.xml": b"<not-closed"}), max_blocks=10
        )
    assert info.value.code == "docx_unreadable"
    with pytest.raises(IngestionError) as info:
        extract_docx(docx_bytes([f"p{i}" for i in range(40)]), max_blocks=2)
    assert info.value.code == "too_many_pages"


def test_empty_docx_has_no_pages():
    assert extract_docx(docx_bytes([""]), max_blocks=10).pages == []
