# ADR 0010: pypdfium2 instead of the AGPL-licensed PyMuPDF

- **Status:** Accepted
- **Date:** 2026-10-17

## Context

Ingestion needs a PDF library that can:

- open untrusted PDFs safely and report encryption, page count and active content (JavaScript, embedded files);
- extract the text layer page by page;
- render pages to images for OCR at 300 DPI and for the optional vision fallback.

Verdictum is delivered to the client as proprietary software that users access over a network. The runtime
must therefore be free of strong copyleft licences whose obligations would extend to the application.

PyMuPDF is the most capable Python PDF library, but it is licensed under the **AGPL-3.0** (or a commercial
licence from Artifex). The AGPL's network-use clause would require offering the complete corresponding source
to every user who interacts with the application over a network, unless a commercial licence is bought.

## Decision

Use **pypdfium2**, the Python binding for Google's PDFium engine (the PDF engine of Chromium), licensed
Apache-2.0 / BSD-3-Clause, with **Pillow** for image handling.

- Validation at upload and again in the job: `backend/verdictum/services/ingestion/validate.py`
  (`inspect_pdf` opens the file with PDFium: password protection → `pdf_encrypted`; it returns the page count,
  which `validate_upload` checks against `VERDICTUM_MAX_PAGES` → `too_many_pages`; JavaScript actions or
  embedded files → `pdf_active_content` warning).
- Text extraction and rendering: `backend/verdictum/services/ingestion/extract_pdf.py` and `ocr.py`.
- PDFium is **not thread-safe**, so every call goes through one re-entrant process-wide lock
  (`PDFIUM_LOCK` in `backend/verdictum/services/ingestion/__init__.py`); upload validation runs in the API's
  thread pool, and in development the worker can share the API process. The lock is released while Tesseract or
  the vision model works, so upload validation is not blocked by long OCR runs in the same process.

## Consequences

**Easier**

- Permissive licensing; no copyleft obligations for the client's deployment ([third-party.md](../third-party.md)).
- A robust, widely deployed parser for hostile input, shipped as binary wheels (no compiler in the image).
- One library covers validation, extraction and rendering.

**Harder**

- PDF work is serialised per process by the lock; throughput scales with worker processes, not threads.
- Text extraction has no layout analysis: multi-column pages and tables come out in PDFium's reading order.
- Fewer high-level helpers than PyMuPDF (for example for annotations or document structure).

## Alternatives considered

- **PyMuPDF.** Best feature set, but AGPL-3.0 or a commercial licence. Rejected unless the client licenses it.
- **pdfminer.six** (MIT). Pure Python and slower, with no page rendering, so OCR would need a second library
  (pdfplumber, built on pdfminer.six, renders pages through pypdfium2 anyway).
- **pypdf** (BSD-3-Clause). Pure Python; weaker text extraction and no rendering.
- **Poppler tools** (`pdftotext`, `pdftoppm`). GPL-licensed and invoked as external processes.

## Revisit when

- The client acquires a commercial PyMuPDF licence and needs one of its features (layout-aware extraction,
  tables).
- Profiling shows the PDFium lock limiting throughput beyond what extra worker processes can solve.

## References

- `backend/verdictum/services/ingestion/__init__.py`, `validate.py`, `extract_pdf.py`, `ocr.py`
- Tests: `backend/tests/test_ingestion_validate.py`, `test_ingestion_extract.py`
- [third-party.md](../third-party.md)
