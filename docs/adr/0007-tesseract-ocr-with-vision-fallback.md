# ADR 0007: Local Tesseract OCR with an optional Claude vision fallback

- **Status:** Accepted
- **Date:** 2026-10-17

## Context

Hungarian case files routinely contain scanned documents: signed contracts, stamped invoices, handover minutes,
letters from the other side. Without OCR these pages contribute nothing to analysis, search or drafting. The
scans are privileged; sending them to an additional cloud OCR service would add a sub-processor, a data
processing agreement and a per-page cost. Hungarian text needs a Hungarian language model (accents such as
`ő` and `ű` change meaning).

## Decision

Text extraction in the `document.ingest` job (`backend/verdictum/services/ingestion/`):

1. **Text layer first.** PDF pages are read with PDFium ([ADR 0010](0010-pypdfium2-instead-of-pymupdf.md)). A page
   with fewer than 25 non-whitespace characters counts as scanned.
2. **Tesseract** (`VERDICTUM_OCR_ENGINE=tesseract`, languages `VERDICTUM_OCR_LANGUAGES`, default `hun+eng`; since the Indian languages the default allow-list is `hun+eng+hin+mar` and each document uses only its own language's models, so Hungarian pages still get `hun+eng`):
   the page is rendered at 300 DPI in grayscale (bounded at 35 megapixels), `image_to_data` returns words with
   confidences, text is rebuilt line by line, and the page confidence is the mean word confidence. Tesseract
   runs as a subprocess without a shell, with a 180-second timeout and a validated language string. The backend
   image ships `tesseract-ocr-hun` and `tesseract-ocr-eng`.
3. **Optional vision fallback** (`VERDICTUM_OCR_VISION_FALLBACK`, default `false`; never in demo mode): when
   Tesseract is unavailable, switched off (`VERDICTUM_OCR_ENGINE=none`) or fails on a page, or a page's
   confidence is below 60, the page is rendered as a PNG at decreasing resolutions until it fits under the
   provider's 5 MiB image limit and is transcribed by Claude with the `ocr_transcribe` prompt at effort `low`.
   The firm's AI budget is checked per page and each call is recorded in `ai_usage` with purpose `ocr.vision`;
   if the budget is used up, vision is skipped and the page keeps what Tesseract or the text layer produced.
4. Each page records its `method` (`text`, `ocr`, `vision`, `docx`) and OCR confidence; documents carry warnings
   such as `ocr_unavailable`, `ocr_low_confidence` and `ocr_failed`, which the UI shows.

The process-wide PDFium lock is released while Tesseract or the vision call runs, and long OCR runs refresh the
job lock (`make_heartbeat`, at most once a minute) so the job is not mistaken for a stale one.

## Consequences

**Easier**

- By default no document leaves the instance for OCR, and OCR costs nothing per page.
- Users see which pages were OCR'd and how confident the engine was, so they know when to check the original.
- Firms that accept the trade-off can switch on higher-quality transcription for difficult pages with one
  setting, using the sub-processor they already approved for analysis.

**Harder**

- Tesseract quality drops on poor scans, stamps over text, handwriting and complex tables.
- OCR is CPU-bound; large scanned files keep a worker busy (the worker container has a 2 GB memory limit and a
  1 GB `/tmp`).
- With the fallback enabled, page images go to the model provider and cost tokens.

## Alternatives considered

- **Cloud OCR services** (for example AWS Textract, Google Document AI, Azure Document Intelligence). Better on
  hard scans and tables, but an additional sub-processor for privileged documents, per-page fees and a network
  dependency. Rejected as the default; can be added as another `PageOcr` strategy.
- **Deep-learning OCR engines** (for example PaddleOCR or EasyOCR). Heavier dependencies, often GPU-oriented,
  with less mature Hungarian support. Rejected for v1.
- **Claude vision for every scanned page.** Simplest pipeline, but every scan would leave the instance and cost
  tokens. Kept as an opt-in fallback only.

## Revisit when

- Users report OCR errors that matter (for example wrong amounts) on real files.
- Table-heavy evidence (bank statements, schedules) becomes common.
- Throughput is limited by OCR: add worker replicas first, then consider a dedicated OCR service.

## References

- `backend/verdictum/services/ingestion/ocr.py`, `extract_pdf.py`, `pipeline.py` (`_vision_transcriber`,
  `make_heartbeat`), `backend/verdictum/ai/prompts/ocr_transcribe.md`, `backend/Dockerfile`
- Tests: `backend/tests/test_ingestion_extract.py` (with a fake Tesseract; `test_real_tesseract_reads_the_scanned_invoice`
  runs the real binary on `samples/03_vegszamla_szkennelt.pdf` and is skipped where Tesseract is not installed;
  CI installs it), `test_ingestion_pipeline.py`
- [ai-pipeline.md](../ai-pipeline.md), [third-party.md](../third-party.md)
