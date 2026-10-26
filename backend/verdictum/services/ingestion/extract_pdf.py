"""PDF text extraction, one :class:`ExtractedPage` per PDF page (label in the document's language).

The text layer is read with PDFium. A page with fewer than :data:`MIN_TEXT_CHARS` non-whitespace characters
is treated as scanned and handed to :class:`~verdictum.services.ingestion.ocr.PageOcr`. Every PDFium call
holds :data:`~verdictum.services.ingestion.PDFIUM_LOCK`. The lock is released while Tesseract or the vision
API works, so uploads are not blocked by a long OCR run.

Page labels follow the content language (``languages.page_label``): ``"3. oldal"`` (hu, as before),
``"Page 3"`` (en), ``"पृष्ठ 3"`` (hi, mr), always with Latin digits.

Suspect text layers (Hindi and Marathi documents only). A Devanagari text layer can be unusable although it
has enough characters:

* **fragmented**: PDFium returns Devanagari printed by Chrome (and many other producers) with spaces inside
  words (:func:`~verdictum.text.scripts.deva_fragmentation` above
  :data:`~verdictum.text.scripts.DEVA_FRAGMENTATION_THRESHOLD`);
* **legacy font**: a non-Unicode Devanagari font draws its glyphs on 8-bit codes, so the layer reads back as
  Windows-1252 gibberish. Both checks need at least 100 letters and less than 10 % Devanagari; a page
  flagged by either is ``legacy_font``:

  1. *Shree-Lipi* (primary; Modular Infotech's Shree-Dev fonts, the usual legacy fonts in Maharashtra,
     product owner 2026-10-26): consonants sit on ASCII letters and on symbols, vowel signs and marks on
     lowercase letters and Latin-1 symbols (``_m`` = मा, ``§`` = anusvara, ``©`` = reph, ``«`` = ्र). At
     least 15 % of the tokens with a letter carry such a glyph-code symbol right next to a letter, and at
     least 4 different ones occur (:func:`shree_lipi_score`). English lines on the same page do not
     prevent it. Accented Latin-1 letters (``café``, Hungarian names) are letters, not glyph codes, ``₹`` is
     none either, ``°`` or ``§`` next to a digit or a space does not count, and e-mail addresses, URLs and
     Windows paths are left out.
  2. *Kruti Dev* (second signal, unchanged): fewer than 3 English or Hungarian function words, and at least
     10 % of the Latin tokens switch from a lowercase to an uppercase letter inside the token (glyph codes
     such as ``eSa``, ``dYfir``, ``gSA``; :func:`kruti_dev_share`).

  English annexure pages, also tables, letterheads and statements of account with hardly any function words,
  have neither kind of glyph code and are not suspect.

Such a page is read again with Tesseract only (``recognize(..., allow_vision=False)``: never vision, never a
paid call). The OCR text replaces the layer when its confidence reaches the language threshold and it is
better (less fragmented, or mostly Devanagari for a legacy font). Otherwise the layer is kept and the
document gets ``text_layer_suspect``.

OCR punctuation (Hindi documents only). Every page read by OCR (Tesseract or vision, also a re-read suspect
page) gets its text from :func:`ocr_page_text`, the one place where OCR page text becomes stored page text.
For a Hindi document it turns a ``|`` that Tesseract read for a danda back into ``।`` (``||`` into ``॥``;
:func:`~verdictum.text.scripts.restore_ocr_danda`). Vision text is left as read: its prompt
(``ocr_transcribe_generic``) asks for the danda itself and for ``" | "`` between table cells, so a bar there
is a cell separator. Marathi ends sentences with the full stop, so Marathi OCR text is left as read, and
Hungarian and English OCR text is never changed. Text layers are never changed.
"""

from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any, Literal, NamedTuple

import pypdfium2 as pdfium
from PIL import Image

from verdictum.languages import OCR_DANDA_LANGUAGES, SCRIPT_OF, is_content_language, page_label
from verdictum.services.ingestion import (
    EN_MARKERS,
    HU_MARKERS,
    PDFIUM_LOCK,
    WARNING_TEXT_LAYER_SUSPECT,
    IngestionError,
    unique,
)
from verdictum.services.ingestion.normalize import non_whitespace_length, normalize_text
from verdictum.services.ingestion.ocr import PageOcr, RenderFn, render_scale
from verdictum.text.scripts import (
    DEVA_FRAGMENTATION_THRESHOLD,
    WORD_RE,
    deva_fragmentation,
    devanagari_share,
    restore_ocr_danda,
)

MIN_TEXT_CHARS = 25
FPDF_ERR_PASSWORD = 4

# Legacy-font checks (Devanagari glyphs on Windows-1252 code points). Both need these two gates.
LEGACY_FONT_MIN_LETTERS = 100
LEGACY_FONT_MAX_DEVANAGARI_SHARE = 0.10
# 1. Shree-Lipi (primary). The symbols that Shree-Dev fonts put Devanagari letters and signs on, and that
# ordinary English or Hungarian text has next to a letter only by exception: _ म, ` य, ~ ब, ^ भ, \ फ, the
# vowel signs and marks (¡ ै, ¥ ृ, § and ¨ anusvara, ± chandrabindu, ° candra, © reph, « ्र) and conjuncts
# (¸ क्क, º क्त, ½ ग्, ...). Left out although Shree-Dev uses them: quotes, dashes, the ellipsis, the bullet,
# the daggers, superscripts (m²), µ, ® and ™, the brackets, | & @ # $ >.
SHREE_LIPI_SYMBOLS: frozenset[str] = frozenset("_`~^\\¡¢£¤¥¦§¨©ª«¬¯°±¶¸º¼½¾¿×÷˜‰")
# Share of the tokens with a letter (e-mail addresses, URLs and Windows paths left out) that have such a
# symbol right next to a letter. Measured on synthetic Shree-Dev-0714 layers of real sample sentences
# (tests/fixtures/ingestion/shree_lipi.py): 0.29 (the Marathi OCR proof page, with an English line), 0.37 (a
# Marathi page with two English lines), 0.43 and 0.46 (Hindi receipt, Marathi reply); 0 on every sample text
# layer (English, Hungarian, Hindi, Marathi, the Chrome-printed fixture, the bank statement), 0.03 on
# accented Latin-1 text with ₹ and °, 0.06 on the Kruti Dev lines, 0.10 on an English page listing uploaded
# files by URL and Windows path with 25°C, Nº and approx~10 (0.18 if URLs and paths counted).
SHREE_LIPI_MIN_GLYPH_CODE_SHARE = 0.15
# Different glyph-code symbols among them: 8 or 9 on those Shree-Lipi pages, at most 2 on the samples and
# most other negatives (also on a letterhead full of underscore e-mail addresses and file names, which
# reaches a share of 0.19); 4 on that English page with file names, °C, Nº and ~, which the share stops.
SHREE_LIPI_MIN_SYMBOLS = 4
# 2. Kruti Dev (second signal).
LEGACY_FONT_MAX_LATIN_MARKERS = 2  # 3 or more English/Hungarian function words: a real Latin-script page
# Share of Latin tokens with a lowercase-to-uppercase switch inside (Kruti Dev glyph codes: eSa, dYfir, gSA).
# English words almost never have one (measured 0 on the English and Hungarian samples, 0.35 on Kruti Dev).
LEGACY_FONT_MIN_GLYPH_CODE_SHARE = 0.10
# OCR text replacing a legacy-font layer must be mostly Devanagari.
REPLACEMENT_MIN_DEVANAGARI_SHARE = 0.5

SuspectKind = Literal["fragmented", "legacy_font"]
_LATIN_MARKERS = HU_MARKERS | EN_MARKERS
_ASCII_LETTER_RE = re.compile(r"[A-Za-z]")
_CASE_SWITCH_RE = re.compile(r"[a-z][A-Z]")
_LETTER_RE = re.compile(r"[^\W\d_]")
_SHREE_LIPI_CLASS = "[" + "".join(re.escape(ch) for ch in sorted(SHREE_LIPI_SYMBOLS)) + "]"
# A glyph-code symbol with a letter right before or right after it.
_SHREE_LIPI_CODE_RE = re.compile(
    r"(?<=[^\W\d_])" + _SHREE_LIPI_CLASS + "|" + _SHREE_LIPI_CLASS + r"(?=[^\W\d_])"
)
# Tokens that are not words, whose _ ~ \ are no glyph codes: e-mail addresses, URLs, Windows paths (C:\...).
# A Shree-Lipi word has none of these sequences (its text keeps ASCII punctuation such as ":" before a space).
_NOT_A_WORD_RE = re.compile(r"@|://|www\.|[A-Za-z]:\\", re.IGNORECASE)


class ShreeLipiScore(NamedTuple):
    share: float  # tokens with a glyph-code symbol next to a letter / tokens with a letter
    symbols: int  # different glyph-code symbols in those tokens


@dataclass
class ExtractedPage:
    page_no: int
    label: str
    text: str  # normalised
    method: str  # text | ocr | vision | docx
    ocr_confidence: float | None = None


@dataclass
class ExtractionResult:
    pages: list[ExtractedPage]
    warnings: list[str] = field(default_factory=list)

    @property
    def ocr_used(self) -> bool:
        return any(page.method in {"ocr", "vision"} for page in self.pages)


def pdf_page_label(page_no: int, language: str = "hu") -> str:
    """Stored label of PDF page ``page_no`` in ``language`` (``"3. oldal"``, ``"Page 3"``, ``"पृष्ठ 3"``)."""
    return page_label(language, page_no)


def ocr_page_text(text: str, method: str, language: str) -> str:
    """The stored text of a page that ``method`` produced: Tesseract text (``ocr``) of a Hindi document gets
    the danda back where Tesseract read a ``|`` (:func:`~verdictum.text.scripts.restore_ocr_danda`).
    Text-layer pages, vision text (its prompt writes the danda and separates table cells with ``" | "``) and
    every other language are returned unchanged."""
    if method == "ocr" and language in OCR_DANDA_LANGUAGES:
        return restore_ocr_danda(text)
    return text


# --------------------------------------------------------------------------- suspect text layers
def text_layer_suspect(text: str, language: str) -> SuspectKind | None:
    """Why the text layer ``text`` of a ``language`` page looks broken, or ``None`` (always for hu/en)."""
    if not (is_content_language(language) and SCRIPT_OF[language] == "deva"):
        return None
    fragmentation = deva_fragmentation(text)
    if fragmentation is not None and fragmentation > DEVA_FRAGMENTATION_THRESHOLD:
        return "fragmented"
    letters = sum(1 for ch in text if ch.isalpha())
    if letters < LEGACY_FONT_MIN_LETTERS or devanagari_share(text) >= LEGACY_FONT_MAX_DEVANAGARI_SHARE:
        return None
    shree = shree_lipi_score(text)
    if shree.share >= SHREE_LIPI_MIN_GLYPH_CODE_SHARE and shree.symbols >= SHREE_LIPI_MIN_SYMBOLS:
        return "legacy_font"  # Shree-Lipi, also on a page with English lines
    markers = sum(1 for token in WORD_RE.findall(text.casefold()) if token in _LATIN_MARKERS)
    if markers > LEGACY_FONT_MAX_LATIN_MARKERS:
        return None
    return "legacy_font" if kruti_dev_share(text) >= LEGACY_FONT_MIN_GLYPH_CODE_SHARE else None


def shree_lipi_score(text: str) -> ShreeLipiScore:
    """How much ``text`` looks like a Shree-Lipi (Shree-Dev) layer: the share of the whitespace-separated
    tokens with a letter that have a :data:`SHREE_LIPI_SYMBOLS` character right before or after a letter
    (``_mÂ`m`` for माझ्या, ``Apebm§Zm`` for अशिलांना), and how many different such symbols occur. E-mail
    addresses, URLs and Windows paths (tokens with ``@``, ``://``, ``www.`` or a drive such as ``C:\\``) are
    left out."""
    tokens = [
        token for token in text.split() if not _NOT_A_WORD_RE.search(token) and _LETTER_RE.search(token)
    ]
    if not tokens:
        return ShreeLipiScore(0.0, 0)
    coded = 0
    symbols: set[str] = set()
    for token in tokens:
        found = _SHREE_LIPI_CODE_RE.findall(token)
        if found:
            coded += 1
            symbols.update(found)
    return ShreeLipiScore(coded / len(tokens), len(symbols))


def kruti_dev_share(text: str) -> float:
    """Share of the whitespace-separated tokens with an ASCII letter that switch from a lowercase to an
    uppercase letter inside the token: how a Kruti Dev layer looks (``eSa``, ``dYfir``), not English text."""
    latin = [token for token in text.split() if _ASCII_LETTER_RE.search(token)]
    if not latin:
        return 0.0
    return sum(1 for token in latin if _CASE_SWITCH_RE.search(token)) / len(latin)


def _replaces_text_layer(kind: SuspectKind, ocr_text: str, text_layer: str) -> bool:
    """Is the OCR reading better than the suspect text layer?"""
    if kind == "legacy_font":
        return devanagari_share(ocr_text) >= REPLACEMENT_MIN_DEVANAGARI_SHARE
    ocr_fragmentation = deva_fragmentation(ocr_text)
    layer_fragmentation = deva_fragmentation(text_layer)
    # Too few Devanagari words to measure: keep the layer (and warn) rather than guess.
    return (
        ocr_fragmentation is not None
        and layer_fragmentation is not None
        and ocr_fragmentation < layer_fragmentation
    )


def _recheck_suspect_page(
    ocr: PageOcr, render: RenderFn, text_layer: str, kind: SuspectKind, warnings: list[str]
) -> tuple[str, str, float | None]:
    """``(text, method, confidence)`` of a suspect text-layer page: the Tesseract reading when it is better,
    else the layer (and the ``text_layer_suspect`` warning)."""
    if ocr.tesseract_available:
        # An empty text layer: Tesseract's own reading comes back, and the comparison is made here.
        outcome = ocr.recognize(render, "", allow_vision=False)
        if (
            outcome.method == "ocr"
            and outcome.confidence is not None
            and outcome.confidence >= ocr.threshold
            and _replaces_text_layer(kind, outcome.text, text_layer)
        ):
            return outcome.text, "ocr", outcome.confidence
    warnings.append(WARNING_TEXT_LAYER_SUSPECT)
    return text_layer, "text", None


# --------------------------------------------------------------------------- PDFium
def _open(data: bytes) -> Any:
    with PDFIUM_LOCK:
        try:
            return pdfium.PdfDocument(data)
        except pdfium.PdfiumError as exc:
            if getattr(exc, "err_code", None) == FPDF_ERR_PASSWORD:
                raise IngestionError("pdf_encrypted", "the PDF is password protected") from None
            raise IngestionError("pdf_unreadable", "PDFium could not open the file") from None


def _make_renderer(page: Any, width: float, height: float) -> Callable[[int], Image.Image | None]:
    def render(dpi: int) -> Image.Image | None:
        if width <= 0 or height <= 0:
            return None
        scale = render_scale(width, height, dpi)
        with PDFIUM_LOCK:
            try:
                bitmap = page.render(scale=scale, grayscale=True)
            except pdfium.PdfiumError:
                return None
            try:
                image: Image.Image = bitmap.to_pil().convert("L")  # copy: the bitmap buffer is freed below
            finally:
                bitmap.close()
        return image

    return render


def _extract_page(pdf: Any, index: int, ocr: PageOcr, warnings: list[str], language: str) -> ExtractedPage:
    page_no = index + 1
    with PDFIUM_LOCK:
        try:
            page = pdf[index]
        except pdfium.PdfiumError:
            raise IngestionError("pdf_unreadable", f"page {page_no} could not be loaded") from None
        try:
            textpage = page.get_textpage()
            try:
                raw_text = textpage.get_text_bounded()
            finally:
                textpage.close()
            width, height = page.get_size()
        except pdfium.PdfiumError:
            page.close()
            raise IngestionError("pdf_unreadable", f"page {page_no} could not be read") from None
        except BaseException:
            page.close()
            raise
    text = normalize_text(raw_text or "")
    label = pdf_page_label(page_no, language)
    try:
        if non_whitespace_length(text) >= MIN_TEXT_CHARS:
            kind = text_layer_suspect(text, language)
            if kind is None:
                return ExtractedPage(page_no=page_no, label=label, text=text, method="text")
            render = _make_renderer(page, float(width), float(height))
            page_text, method, confidence = _recheck_suspect_page(ocr, render, text, kind, warnings)
        else:
            outcome = ocr.recognize(_make_renderer(page, float(width), float(height)), text)
            warnings.extend(outcome.warnings)
            page_text, method, confidence = outcome.text, outcome.method, outcome.confidence
    finally:
        with PDFIUM_LOCK:
            page.close()
    return ExtractedPage(
        page_no=page_no,
        label=label,
        text=ocr_page_text(page_text, method, language),
        method=method,
        ocr_confidence=confidence,
    )


def extract_pdf(
    data: bytes,
    *,
    max_pages: int,
    ocr: PageOcr,
    progress: Callable[[int], None] | None = None,
    language: str = "hu",
) -> ExtractionResult:
    """Extract every page of the PDF ``data``. ``progress(page_no)`` is called after each page (heartbeat).

    ``language`` is the document's content language: it sets the page labels and enables the suspect
    text-layer check for Hindi and Marathi. ``ocr`` must have been built for the same language.
    """
    pdf = _open(data)
    try:
        with PDFIUM_LOCK:
            page_count = len(pdf)
        if page_count < 1:
            raise IngestionError("pdf_unreadable", "the PDF has no pages")
        if page_count > max_pages:
            raise IngestionError("too_many_pages", f"{page_count} pages (maximum {max_pages})")
        warnings: list[str] = []
        pages: list[ExtractedPage] = []
        for index in range(page_count):
            pages.append(_extract_page(pdf, index, ocr, warnings, language))
            if progress is not None:
                progress(index + 1)
    finally:
        with PDFIUM_LOCK:
            pdf.close()
    return ExtractionResult(pages=pages, warnings=unique(warnings))


__all__ = [
    "MIN_TEXT_CHARS",
    "ExtractedPage",
    "ExtractionResult",
    "ShreeLipiScore",
    "SuspectKind",
    "extract_pdf",
    "kruti_dev_share",
    "ocr_page_text",
    "pdf_page_label",
    "shree_lipi_score",
    "text_layer_suspect",
]
