"""Text extraction: PDF text layer + page labels, OCR (mocked Tesseract, vision fallback), DOCX blocks."""

from __future__ import annotations

import itertools
import shutil

import pytesseract
import pytest

from tests.fixtures.ingestion.builders import (
    REPO_SAMPLES_DIR,
    SAMPLE_DOCX,
    SAMPLE_PDF,
    docx_bytes,
    image_pdf,
    minimal_docx_entries,
    text_pdf,
    zip_bytes,
)
from verdictum.config import Settings
from verdictum.services.ingestion import IngestionError
from verdictum.services.ingestion import ocr as ocr_module
from verdictum.services.ingestion.chunking import chunk_page
from verdictum.services.ingestion.extract_docx import BLOCK_CHARS, extract_docx
from verdictum.services.ingestion.extract_pdf import MIN_TEXT_CHARS, extract_pdf
from verdictum.services.ingestion.ocr import MAX_RENDER_PIXELS, PageOcr, render_scale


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
    result = extract_pdf(path.read_bytes(), max_pages=10, ocr=PageOcr(_settings(ocr_languages=languages)))
    page = result.pages[0]
    assert page.method == "ocr"
    assert "EM-2026/0147" in page.text
    assert result.ocr_used is True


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
