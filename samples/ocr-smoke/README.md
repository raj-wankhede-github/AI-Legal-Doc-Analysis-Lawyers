# Devanagari OCR proof fixtures

> **Fictional data.** Every page ends with the line „काल्पनिक नमूना दस्तावेज़ – Verdictum डेमो” (Hindi) or
> „काल्पनिक नमुना दस्तऐवज – Verdictum डेमो” (Marathi).

These four image-only PDFs prove that the Tesseract Hindi and Marathi models in the Verdictum image read
Devanagari scans, and that the Marathi cross-check corrects व read as ब. CI and `make ocr-smoke` run them with
`python -m verdictum.ocr_selftest --fixtures …`.

| File | Language | Tesseract | Render | Use |
|---|---|---|---|---|
| `hi_clean.pdf` | hi | `hin+eng` | 300 DPI, rotation 0.2°, blur 0.25, light noise (0.5×), JPEG 85 | CER target 5 % |
| `mr_clean.pdf` | mr | `mar+eng` | as `hi_clean` | CER target 5 % |
| `mr_degraded.pdf` | mr | `mar+eng` | 200 DPI, rotation 1.2°, blur 0.8, 2× noise, JPEG 55 | a harder scan of the same text; Tesseract still reads it within the 5 % target (gate CER 0.0061, confidence 92.7), so it stays above the hi/mr low-confidence threshold (83, chosen on 220 readings of further degraded renders of the clean pages, where it misclassifies the fewest; `backend/verdictum/languages.py`) |
| `mr_inkspread.pdf` | mr | `mar+eng`, then the cross-check with `mar_best+eng` | 12 pt, 200 DPI, rotation 0.4°, blur 0.4, noise 1×, JPEG 35, ink spread 2 px (strokes thickened twice by a 3 × 3 minimum filter, like a photocopy of a photocopy) | the व/ब confusion of the Debian `mar` model (since 2026-12-11, [OB-33](../../docs/open-bugs.md#ob-33-marathi-ocr-reads-the-letter-va-as-ba-on-photocopied-scans)): without the cross-check पावती, वाहनाची and सुनावणीचे are read with ब; the real ब of जबाब, थकबाकी and बोजा must stay; CER target 5 % |

Layout: one A4 page, 15 lines, one column of left-aligned lines, body text 15 pt (12 pt on `mr_inkspread`; since
2026-12-11 the size is set per page, `body_pt` in `ocr_smoke_sources.py`). Every source line renders
as exactly one line, and nothing else shares a line with it. So Tesseract's `--psm 3` reading order equals the
source order. The content covers:

* matras;
* the conjuncts क्ष, त्र, द्ध and र्य;
* nukta letters;
* sentence ends: the danda `।` on the Hindi page, the full stop `.` on the Marathi pages (Marathi usage);
* Devanagari and Latin digits;
* rupee amounts with lakh grouping;
* one English line.

`mr_degraded` has the same text as `mr_clean`. `mr_inkspread` has a text of its own (`MR_VA_LINES`): a hearing
summary of a fictional recovery case, a heading and 13 sentences full of व (किंवा, पावती, नवीन, विभाग, सुनावणी) with
a few real ब (जबाब, थकबाकी, बोजा, बँक), then the fictional-sample notice. It was chosen in the api image on 2026-12-11
from about 30 render settings as one on which the main model misreads common व words and the cross-check corrects
them.

## Ground truth

`<name>.gt.txt` holds the NFC source strings that were rendered, one line per rendered line, in reading
order (`samples/source/in/ocr_smoke_sources.py`). It never comes from a PDF text layer. PDFium inserts spaces
inside Chrome-printed Devanagari words and sometimes repeats a syllable, and pypdf garbles them.

## `manifest.json`

```json
{"schema_version": 1, "fixtures": [{"file", "content_language", "ground_truth", "target_cer", "max_cer",
  "must_contain", "enforce_must_contain", "sha256", "size_bytes"}]}
```

* **Phase 1 (until 2026-10-27; what the generator writes):**
  * `target_cer` is 0.05 for the clean pages and `mr_inkspread`, and `null` for the degraded page;
  * `max_cer` is `null` everywhere, and `enforce_must_contain` is `false`;
  * the self-test reports the CER and gates only on its sanity checks.
* **Phase 2 (now; after one measurement in the built image):** for each clean page,
  `max_cer = min(0.05, ceil((measured gate CER + 0.02) × 100) / 100)`, and `enforce_must_contain` becomes
  `true` when all the tokens were found. The degraded page keeps `max_cer: null`. Measured on 2026-10-27 in the
  api image (Tesseract 5.3.0, Debian "fast" models, read-only container without network; seven runs per page,
  identical in every run; the raw CER equals the gate CER on all three pages):
  * `hi_clean`: gate CER 0.0058, confidence 91.8, so `max_cer` 0.03; `enforce_must_contain` stayed `false`,
    because the page read the cheque number `004512` as `004542` (and `138` as `738`, the rupee sign as `F`;
    open bug [OB-1](../../docs/open-bugs.md#ob-1-hindi-ocr-proof-page-misreads-the-cheque-number)). Since
    2026-11-03 the image reads Hindi with the `tessdata_best` `script/Devanagari` model under the name `hin`:
    every token is found (gate CER 0.0058 again, confidence 94.2; 3 identical runs), so `max_cer` stays 0.03 and
    `enforce_must_contain` is `true`;
  * `mr_clean`: gate CER 0.0015, confidence 94.2, so `max_cer` 0.03; all tokens found, so
    `enforce_must_contain` is `true`;
  * `mr_degraded`: gate CER 0.0061, confidence 92.7; `max_cer` `null`, `enforce_must_contain` `false`;
  * `mr_inkspread` (measured on 2026-12-11 in the api image, Tesseract 5.3.0, with the Marathi cross-check; two gated
    runs, identical): gate CER 0.0153, confidence 89.4, every token found, so `max_cer` 0.04
    (0.0153 + 0.02 = 0.0353, rounded up) and `enforce_must_contain` `true`. With `VERDICTUM_OCR_CROSS_CHECK=false`
    the gate CER is 0.0209 and पावती, वाहनाची and सुनावणीचे are missing. The three older pages read exactly as
    before, with and without the cross-check.

  With these values the self-test passes all gates ("all gates passed (4 fixtures)"), locally and in CI. Without
  `--report-only` it applies them; with it, only the sanity checks. The `tessdata_best` models (`--tessdata-dir`, a
  manual benchmark) were worse on the clean pages (gate CER 0.0102 and 0.0031) and only 0.15 percentage points better on
  the degraded one (0.0046), took about 1.3 to 1.6 times as long and would make the image about 33 MB larger, so the
  image keeps the Debian models, except for Hindi since 2026-11-03 (the comparison of the Hindi models is in [testing.md
  §3.3](../../docs/testing.md#33-real-tesseract-tests-and-the-ocr-proof)). Since 2026-12-11 the image also holds the
  `tessdata_best` `mar` model as `mar_best`, but only for the Marathi cross-check; the Debian model still reads the
  page.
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

The generator writes the phase-1 values (`max_cer` `null`, `enforce_must_contain` `false`) for a new page or a page
whose bytes changed; since 2026-12-11 it keeps the committed `max_cer` and `enforce_must_contain` of a page whose file
name and SHA-256 did not change (the rebuilt older pages were byte-identical). After a page changed, measure it again
in the image and set its phase-2 values (`test_samples_in.py` pins them).

The generator prints each page with headless Chrome, which shapes Devanagari with HarfBuzz using Noto Serif
Devanagari (SIL OFL 1.1, pinned by SHA-256; see `samples/in/README.md`). It then checks that the text layer shows exactly the source lines, and rasterises the
page with PDFium. Finally it degrades the image with the seeded `simulate_scan` from `build_samples.py`, so
the output is reproducible; `ink_spread` (0 for every other page and for the Hungarian scan, whose bytes stay the
same) thickens the strokes before the blur. Pillow never draws Devanagari: it has no raqm shaping.
