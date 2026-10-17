"""Document ingestion: upload validation, text extraction, normalisation, chunking.

Flow:

1. :mod:`.validate` streams the upload to a temp file with a hard byte cap, hashes it, and checks it by magic
   bytes and extension. PDFs are checked with pypdfium2 (encryption, page count). DOCX files get ZIP checks
   (entry count, sizes, compression ratio, unsafe names, macros, remote templates).
2. :mod:`.pipeline` encrypts the file into storage and creates the ``Document`` row. It enqueues the
   ``document.ingest`` job in the same transaction.
3. The job extracts text page by page:

   * PDF: text layer via :mod:`.extract_pdf`, with OCR of image-only pages via :mod:`.ocr`.
   * DOCX: paragraphs and tables via :mod:`.extract_docx`.

   Text is then normalised (:mod:`.normalize`) and split into page-local chunks with exact offsets
   (:mod:`.chunking`).

Everything that touches PDFium goes through :data:`PDFIUM_LOCK`. PDFium is not thread-safe, and uploads
(threadpool) and the embedded worker can run at the same time.
"""

from __future__ import annotations

import threading

PDF_MIME = "application/pdf"
DOCX_MIME = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
SUPPORTED_MIME_TYPES: frozenset[str] = frozenset({PDF_MIME, DOCX_MIME})

# Document.warnings codes (machine readable; translated by the frontend).
WARNING_DUPLICATE = "duplicate_document"
WARNING_OCR_UNAVAILABLE = "ocr_unavailable"
WARNING_OCR_LOW_CONFIDENCE = "ocr_low_confidence"
WARNING_OCR_FAILED = "ocr_failed"
WARNING_PDF_ACTIVE_CONTENT = "pdf_active_content"
WARNING_NO_TEXT = "no_text"
INGESTION_WARNINGS: frozenset[str] = frozenset(
    {WARNING_OCR_UNAVAILABLE, WARNING_OCR_LOW_CONFIDENCE, WARNING_OCR_FAILED, WARNING_NO_TEXT}
)

# Serialises every PDFium call in the process (see module docstring). Re-entrant so helpers can nest.
PDFIUM_LOCK = threading.RLock()


class IngestionError(Exception):
    """A permanent extraction failure with a machine-readable ``code`` (e.g. ``pdf_unreadable``)."""

    def __init__(self, code: str, message: str = "") -> None:
        super().__init__(message or code)
        self.code = code


def unique(items: list[str]) -> list[str]:
    """Remove duplicates from ``items`` and keep the first-seen order."""
    seen: set[str] = set()
    out: list[str] = []
    for item in items:
        if item not in seen:
            seen.add(item)
            out.append(item)
    return out


__all__ = [
    "DOCX_MIME",
    "INGESTION_WARNINGS",
    "PDFIUM_LOCK",
    "PDF_MIME",
    "SUPPORTED_MIME_TYPES",
    "WARNING_DUPLICATE",
    "WARNING_NO_TEXT",
    "WARNING_OCR_FAILED",
    "WARNING_OCR_LOW_CONFIDENCE",
    "WARNING_OCR_UNAVAILABLE",
    "WARNING_PDF_ACTIVE_CONTENT",
    "IngestionError",
    "unique",
]
