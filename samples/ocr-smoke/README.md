# Devanagari OCR proof fixtures

> **Fictional data.** Every page ends with the line „काल्पनिक नमूना दस्तावेज़ – Verdictum डेमो” (Hindi) or
> „काल्पनिक नमुना दस्तऐवज – Verdictum डेमो” (Marathi).

These three image-only PDFs prove that the Tesseract Hindi and Marathi models in the Verdictum image read
Devanagari scans. CI and `make ocr-smoke` run them with `python -m verdictum.ocr_selftest --fixtures …`.

| File | Language | Tesseract | Render | Use |
|---|---|---|---|---|
| `hi_clean.pdf` | hi | `hin+eng` | 300 DPI, rotation 0.2°, blur 0.25, light noise (0.5×), JPEG 85 | CER target 5 % |
| `mr_clean.pdf` | mr | `mar+eng` | as `hi_clean` | CER target 5 % |
| `mr_degraded.pdf` | mr | `mar+eng` | 200 DPI, rotation 1.2°, blur 0.8, 2× noise, JPEG 55 | calibrates the hi/mr low-confidence thresholds; shows where AI vision is needed |

Layout: one A4 page, 15 lines, one column of left-aligned lines, body text 15 pt. Every source line renders
as exactly one line, and nothing else shares a line with it. So Tesseract's `--psm 3` reading order equals the
source order. The content covers:

* matras;
* the conjuncts क्ष, त्र, द्ध and र्य;
* nukta letters;
* sentence ends: the danda `।` on the Hindi page, the full stop `.` on the Marathi pages (Marathi usage);
* Devanagari and Latin digits;
* rupee amounts with lakh grouping;
* one English line.

`mr_degraded` has the same text as `mr_clean`.

## Ground truth

`<name>.gt.txt` holds the NFC source strings that were rendered, one line per rendered line, in reading
order (`samples/source/in/ocr_smoke_sources.py`). It never comes from a PDF text layer. PDFium inserts spaces
inside Chrome-printed Devanagari words and sometimes repeats a syllable, and pypdf garbles them.

## `manifest.json`

```json
{"schema_version": 1, "fixtures": [{"file", "content_language", "ground_truth", "target_cer", "max_cer",
  "must_contain", "enforce_must_contain", "sha256", "size_bytes"}]}
```

* **Phase 1 (now):**
  * `target_cer` is 0.05 for the clean pages and `null` for the degraded page;
  * `max_cer` is `null` everywhere, and `enforce_must_contain` is `false`;
  * the self-test reports the CER and gates only on its sanity checks.
* **Phase 2 (after one measurement in the built image):** for each clean page,
  `max_cer = min(0.05, ceil((measured gate CER + 0.02) × 100) / 100)`, and `enforce_must_contain` becomes
  `true` when all the tokens were found. The degraded page keeps `max_cer: null`.
* `must_contain` holds tokens after `fold_search`: Latin digits and no danda.
* **Gate CER:** Levenshtein distance / ground-truth length, after `fold_match` and whitespace collapsing on
  both sides, so a Devanagari digit read as the same Latin digit is not an error. The raw CER (without
  `fold_match`) is printed for information.

## Regenerate and verify

```powershell
samples/.venv/Scripts/python samples/source/in/build_in.py --chrome "C:\Program Files\Google\Chrome\Application\chrome.exe" `
    --devanagari-font-dir <folder with the Noto Serif Devanagari TTFs; see samples/in/README.md>
samples/.venv/Scripts/python samples/source/verify_samples.py --set ocr-smoke
```

The generator prints each page with headless Chrome, which shapes Devanagari with HarfBuzz using Noto Serif
Devanagari (SIL OFL 1.1, pinned by SHA-256; see `samples/in/README.md`). It then checks that the text layer shows exactly the source lines, and rasterises the
page with PDFium. Finally it degrades the image with the seeded `simulate_scan` from `build_samples.py`, so
the output is reproducible. Pillow never draws Devanagari: it has no raqm shaping.
