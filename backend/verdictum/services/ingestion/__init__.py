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

Every document has a content language (``hu``, ``en``, ``hi``, ``mr``), chosen at upload. It selects the
Tesseract models, the page labels and the search configuration. Ingestion never changes it; the detected
language is stored separately and only raises a warning when it disagrees.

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
WARNING_OCR_LANGUAGE_UNAVAILABLE = "ocr_language_unavailable"  # no Tesseract model for the language
WARNING_LANGUAGE_MISMATCH = "language_mismatch"  # the text looks like another language than the chosen one
WARNING_TEXT_LAYER_SUSPECT = "text_layer_suspect"  # broken Devanagari text layer that OCR could not replace
# Warnings that ingestion computes (and therefore resets when a document is processed again).
INGESTION_WARNINGS: frozenset[str] = frozenset(
    {
        WARNING_OCR_UNAVAILABLE,
        WARNING_OCR_LOW_CONFIDENCE,
        WARNING_OCR_FAILED,
        WARNING_NO_TEXT,
        WARNING_OCR_LANGUAGE_UNAVAILABLE,
        WARNING_LANGUAGE_MISMATCH,
        WARNING_TEXT_LAYER_SUSPECT,
    }
)

# Frequent Latin-script function words: language detection (Hungarian versus English) and the legacy-font
# check of Devanagari PDFs (a page with these words is an English or Hungarian page, not a broken font).
HU_MARKERS: frozenset[str] = frozenset(
    {"a", "az", "és", "hogy", "nem", "egy", "szerint", "valamint", "továbbá", "által", "illetve", "amely",
     "pedig", "vagy", "részére", "kell", "napján", "felek", "számú", "alapján"}
)  # fmt: skip
EN_MARKERS: frozenset[str] = frozenset(
    {"the", "and", "of", "to", "in", "is", "that", "for", "with", "by", "this", "shall", "be", "are", "on"}
)  # fmt: skip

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
    "EN_MARKERS",
    "HU_MARKERS",
    "INGESTION_WARNINGS",
    "PDFIUM_LOCK",
    "PDF_MIME",
    "SUPPORTED_MIME_TYPES",
    "WARNING_DUPLICATE",
    "WARNING_LANGUAGE_MISMATCH",
    "WARNING_NO_TEXT",
    "WARNING_OCR_FAILED",
    "WARNING_OCR_LANGUAGE_UNAVAILABLE",
    "WARNING_OCR_LOW_CONFIDENCE",
    "WARNING_OCR_UNAVAILABLE",
    "WARNING_PDF_ACTIVE_CONTENT",
    "WARNING_TEXT_LAYER_SUSPECT",
    "IngestionError",
    "unique",
]
