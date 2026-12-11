# ADR 0007: Local Tesseract OCR with an optional Claude vision fallback

- **Status:** Accepted
- **Date:** 2026-10-17
- **Amended:** 2026-10-20, OCR language per document, allow-list, per-language thresholds,
  [ADR 0015](0015-legal-profiles-and-per-document-content-language.md)
  ([amendment](#amendment-2026-10-20-adr-0015)); 2026-11-03, the Hindi model
  ([amendment](#amendment-2026-11-03-the-hindi-model-ob-1)); 2026-12-11, a second Marathi reading for व read as ब
  ([amendment](#amendment-2026-12-11-the-marathi-cross-check-ob-33))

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
3. **Optional vision fallback** (`VERDICTUM_OCR_VISION_FALLBACK`, default `false`; never in demo mode until
   2026-11-12, when the demo provider began to simulate it with a fixed demo text,
   [FU-30](../follow-ups.md#fu-30-the-firms-ai-vision-switch-on-a-test-stack)): when
   Tesseract is unavailable, switched off (`VERDICTUM_OCR_ENGINE=none`) or fails on a page, or a page's
   confidence is below 60, the page is rendered as a PNG at decreasing resolutions until it fits under the
   provider's 5 MiB image limit and is transcribed by Claude with the `ocr_transcribe` prompt at effort `low` (since 2026-10-28 the setting
   `VERDICTUM_AI_EFFORT_OCR`, default `low`).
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

## Amendment (2026-10-20, ADR 0015)

This section records later changes to steps 1 to 4 of the decision
([ADR 0015](0015-legal-profiles-and-per-document-content-language.md)); the rest of the record is unchanged. Step 2
already names the new allow-list default: that sentence was edited in place on 2026-10-20, and later changes are
recorded here instead. For Hungarian documents nothing changed: `hun+eng`, the threshold 60, the `ocr_transcribe`
prompt and the labels `N. oldal`.

- **OCR language per document.** Each document is read with the models of its content language only
  (`languages.TESSERACT_LANGUAGES`): `hu` `hun+eng`, `en` `eng`, `hi` `hin+eng`, `mr` `mar+eng`. The four languages
  are never combined for one page.
- **`VERDICTUM_OCR_LANGUAGES` is an allow-list**, default `hun+eng+hin+mar` (configuration, image, Compose and
  `.env.example`). When a language's primary model is not allowed, Tesseract is not used for that document, and its
  pages without text get the warning `ocr_language_unavailable` unless vision reads them. An invalid value falls
  back to `hun+eng` with a warning. Tesseract 5.3.0 does not fail when an allowed model is not installed: it reads
  the page with `eng` alone and returns low-confidence Latin text. The worker therefore logs
  `ocr.language_pack_missing` at start-up, and CI checks `tesseract --list-langs` in the image.
- **Image.** The backend image also installs `tesseract-ocr-hin` and `tesseract-ocr-mar` (Debian `1:4.1.0-2`, the
  "fast" models, about 3.2 MB together); the build fails when one of the four models is missing.
- **Threshold per language** (`languages.LOW_CONFIDENCE_THRESHOLDS`) instead of 60 for every page: `hu` and `en`
  60, `hi` and `mr` 83. Every language started at 60; `hi` and `mr` were calibrated on 2026-10-27 on the fictional
  OCR proof pages and 220 degraded readings of them, and the product owner confirmed 83 the same day
  ([testing.md](../testing.md)). The viewer's page badge turns orange below the same per-language threshold (a
  frontend mirror of the values, kept equal by a test).
- **Vision fallback per firm.** Vision needs the deployment switch and the firm's own switch
  (`firms.ocr_vision_fallback`): on for existing and new Hungarian-profile firms, off for new India-profile firms;
  moving a firm to the India profile switches it off (unless the same request sets it), and a profile switch never
  switches it on.
  Non-Hungarian documents use the `ocr_transcribe_generic` prompt with a language hint taken from a constant (it
  keeps Devanagari exactly and writes neutral markers such as `[illegible]`); Hungarian documents keep
  `ocr_transcribe` unchanged.
- **Hindi danda** (2026-10-21). Tesseract text of Hindi documents gets a `|` read for a danda turned back into `।`;
  Marathi, English and Hungarian OCR text and vision text stay as read.
- **Suspect Devanagari text layers.** A Hindi or Marathi page whose text layer is fragmented or in a legacy font
  (Shree-Lipi as the primary check since 2026-10-26, Kruti Dev as the second signal) is read again with Tesseract
  only, never with vision. The reading replaces the layer only when its confidence reaches the language threshold
  and it is better; otherwise the layer is kept and the document gets `text_layer_suspect`.
- **Language check.** The detected language is stored in `documents.language`; when it disagrees with the chosen
  language the document gets `language_mismatch`, and the language never changes by itself.
- **Models measured.** `tessdata_best` was measured on 2026-10-27 and not adopted: not better on the clean proof
  pages, 0.15 percentage points of character error rate better on the degraded page, about 1.3 to 1.6 times
  slower and about 33 MB larger. The OCR self-test (`python -m verdictum.ocr_selftest`) checks the image's models
  on the proof pages in CI (maximum character error rate 0.03 on the clean pages).

## Amendment (2026-11-03): the Hindi model (OB-1)

This section records a later change to the image bullet of the amendment above, which stays as written.

- **Hindi model.** The image reads Hindi with the `tessdata_best` `script/Devanagari` model, saved as
  `hin.traineddata`, instead of the Debian package `tesseract-ocr-hin`. Every `hin` model measured (Debian "fast",
  `tessdata_best`, `tessdata` 4.0.0) read the cheque number `004512` of the Hindi proof page wrongly; the
  Devanagari script model read it and all other tokens at the same character error rate (0.0058) and a higher
  confidence (94.2 against 91.8), and the number on all 16 further degraded renders. It is about 27 MB larger and
  about 1.1 to 1.2 times as slow on a Hindi page. Marathi, Hungarian and English keep their Debian models: the
  Devanagari model read the Marathi proof page worse (character error rate 0.0046 against 0.0015).
- **Pinning.** The image build downloads the model from a pinned commit of tesseract-ocr/tessdata_best with
  `ADD --checksum` (SHA-256) and checks the file again after the packages are installed; CI installs the same file
  for its real-Tesseract tests. The language codes (`hin`, the allow-list `hun+eng+hin+mar`) are unchanged.
- **Proof.** The OCR self-test now also enforces the tokens of the Hindi proof page. Details and measurements:
  [open-bugs.md OB-1](../open-bugs.md#ob-1-hindi-ocr-proof-page-misreads-the-cheque-number),
  [testing.md §3.3](../testing.md#33-real-tesseract-tests-and-the-ocr-proof).

## Amendment (2026-12-11): the Marathi cross-check (OB-33)

This section adds a step for Marathi pages; the amendments above stay as written.

- **Problem.** The Debian "fast" `mar` model reads व as ब where spread ink or blur fills in the loop of व
  (photocopies, faxes, blurred scans). On real Marathi court scans of a pilot user, read locally and not in the
  repository, it read 13 of 152 व as ब on the lines corrected by hand.
- **Decision.** The image adds the `tessdata_best` `mar` model as `mar_best.traineddata`, pinned like the Hindi model
  (same commit, `ADD --checksum`, checked again with `sha256sum -c`; about 13.4 MB). A scanned Marathi page whose
  main reading holds a ब is read a second time with `mar_best+eng`; the two readings are aligned, and a ब whose
  aligned letter in the second reading is व becomes व. Nothing else of the second reading is used: the text, its
  lines and its confidence, and so the threshold and the vision fallback, stay those of the main reading. The pairs
  a language may correct are code (`OCR_CROSS_CHECKS` in `languages.py`; Marathi only, ब → व only); the setting
  `VERDICTUM_OCR_CROSS_CHECK` (on by default) turns it off. Without `mar_best` the check is skipped with a warning
  and the worker lists the model in `ocr.language_pack_missing`.
- **Why not another model.** On the corrected lines the fast model had the lowest character error rate of the
  programs that fit the image (3.02 %; `tessdata_best` `mar` 3.93 %); the better Surya (2.78 %) takes about
  4 minutes a page on a laptop and its weights' licence restricts commercial use. So the fast model stays the main
  reading and `tessdata_best` only decides ब against व: it corrected 10 of the 13 and changed none of 88 real ब
  (3.02 % → 2.91 %), at one more Tesseract run per page with a ब (1.5 to 2.2 s per Marathi proof page in the image).
  A correction from a Marathi word list was tried and dropped: it turned real ब into व.
- **Proof.** A fourth fictional OCR proof page, `samples/ocr-smoke/mr_inkspread.pdf` (spread ink, 200 DPI), whose
  three व words are enforced by the self-test, and browser journey 52. Details:
  [open-bugs.md OB-33](../open-bugs.md#ob-33-marathi-ocr-reads-the-letter-va-as-ba-on-photocopied-scans),
  [testing.md §3.3](../testing.md#33-real-tesseract-tests-and-the-ocr-proof),
  [USER_DECISIONS.md](../design/indic/USER_DECISIONS.md#marathi-ocr-va-read-as-ba-2026-12-11).

## References

- `backend/verdictum/services/ingestion/ocr.py`, `extract_pdf.py`, `pipeline.py` (`_vision_transcriber`,
  `make_heartbeat`), `backend/verdictum/ai/prompts/ocr_transcribe.md`, `backend/Dockerfile`
- Tests: `backend/tests/test_ingestion_extract.py` (with a fake Tesseract; `test_real_tesseract_reads_the_scanned_invoice`
  runs the real binary on `samples/03_vegszamla_szkennelt.pdf` and is skipped where Tesseract is not installed;
  CI installs it), `test_ingestion_pipeline.py`
- [ai-pipeline.md](../ai-pipeline.md), [third-party.md](../third-party.md)
