"""PDF text extraction, one :class:`ExtractedPage` per PDF page (label ``"{n}. oldal"``).

The text layer is read with PDFium. A page with fewer than :data:`MIN_TEXT_CHARS` non-whitespace characters
is treated as scanned and handed to :class:`~verdictum.services.ingestion.ocr.PageOcr`. Every PDFium call
holds :data:`~verdictum.services.ingestion.PDFIUM_LOCK`. The lock is released while Tesseract or the vision
API works, so uploads are not blocked by a long OCR run.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

import pypdfium2 as pdfium
from PIL import Image

from verdictum.services.ingestion import PDFIUM_LOCK, IngestionError, unique
from verdictum.services.ingestion.normalize import non_whitespace_length, normalize_text
from verdictum.services.ingestion.ocr import PageOcr, render_scale

MIN_TEXT_CHARS = 25
FPDF_ERR_PASSWORD = 4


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


def pdf_page_label(page_no: int) -> str:
    return f"{page_no}. oldal"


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


def _extract_page(pdf: Any, index: int, ocr: PageOcr, warnings: list[str]) -> ExtractedPage:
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
    label = pdf_page_label(page_no)
    if non_whitespace_length(text) >= MIN_TEXT_CHARS:
        with PDFIUM_LOCK:
            page.close()
        return ExtractedPage(page_no=page_no, label=label, text=text, method="text")
    try:
        outcome = ocr.recognize(_make_renderer(page, float(width), float(height)), text)
    finally:
        with PDFIUM_LOCK:
            page.close()
    warnings.extend(outcome.warnings)
    return ExtractedPage(
        page_no=page_no,
        label=label,
        text=outcome.text,
        method=outcome.method,
        ocr_confidence=outcome.confidence,
    )


def extract_pdf(
    data: bytes,
    *,
    max_pages: int,
    ocr: PageOcr,
    progress: Callable[[int], None] | None = None,
) -> ExtractionResult:
    """Extract every page of the PDF ``data``. ``progress(page_no)`` is called after each page (heartbeat)."""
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
            pages.append(_extract_page(pdf, index, ocr, warnings))
            if progress is not None:
                progress(index + 1)
    finally:
        with PDFIUM_LOCK:
            pdf.close()
    return ExtractionResult(pages=pages, warnings=unique(warnings))


__all__ = ["MIN_TEXT_CHARS", "ExtractedPage", "ExtractionResult", "extract_pdf", "pdf_page_label"]
