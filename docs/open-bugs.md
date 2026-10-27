# Open bugs and known defects

This file lists defects that were found and confirmed but are not fixed yet, usually because the product owner
deferred the fix. It keeps them from being forgotten and gives each one a stable id to refer to.

What goes where:

- **Here:** a concrete wrong result of the product, its fixtures or its tooling (something reads, shows or
  computes the wrong thing), whose fix was left for later.
- **[testing.md §13](testing.md#13-gaps-and-next-steps):** what is not tested or not measured yet (gaps in
  coverage, missing benchmarks). A gap that turns up a concrete wrong result gets an entry here as well.
- **The roadmap** ([../README.md](../README.md#status-and-roadmap),
  [requirements-traceability.md §10](requirements-traceability.md#10-not-yet-implemented-consolidated-list)):
  features and reviews that are not done yet.
- **[security.md](security.md#known-gaps-and-residual-risks):** security gaps and residual risks.

## How to add an entry

1. Take the next free id: `OB-` and the next number. Ids are never reused or renumbered.
2. Add a section `### OB-n: <short title>` under "Open" with the fields below, each checked against the code, the
   fixtures or a recorded measurement.
3. Link the entry from the places that describe the defect, and link those places back in "Where it is
   referenced".
4. When it is fixed, set the status to *Fixed (date, pull request or commit)*, say how the fix was checked, and move
   the section to "Closed". Keep the section, so that links and ids stay valid.

Fields of an entry:

- **Status:** *Open* (and, when the fix was deferred, who deferred it and when) or *Fixed*.
- **Found:** the date, and in which work it turned up.
- **Area:** the part of the product, fixtures or tooling.
- **Severity:** *High* (users get wrong results or data is at risk), *Medium* (wrong results in a narrow case, or
  a workaround is needed) or *Low* (tests, fixtures, tooling or cosmetics; no wrong result for users is known).
- **Description:** what happens, with the exact values seen.
- **Impact:** what it breaks or hides.
- **How to reproduce:** commands and the output that shows the defect.
- **Workaround:** what keeps things working until the fix, or *none*.
- **Where it is referenced:** the files and documents that mention it.
- **Proposed fix:** the next attempt, and what is not a fix.
- **Revisit:** when, or on which trigger, to look at it again.

## Open

### OB-1: Hindi OCR proof page misreads the cheque number

- **Status:** Open, deferred by the product owner on 2026-10-27: "thats ok for now, but note it down somewhere in
  any of the file for open bug. … We will revisit this later to fix it."
  ([USER_DECISIONS](design/indic/USER_DECISIONS.md#answers-after-phases-4-and-5-2026-10-27), Q5).
- **Found:** 2026-10-27, in the phase 4 OCR calibration (WP11, PR #16) of the Hindi and Marathi work.
- **Area:** the Devanagari OCR proof fixtures (`samples/ocr-smoke/`) and the OCR self-test
  (`python -m verdictum.ocr_selftest`); Hindi OCR with the Debian "fast" `hin` model.
- **Severity:** Low. The page passes its gates and the product works as designed; the defect weakens the proof.
  How often the same model misreads digits on real Hindi scans is not measured.
- **Description:** `samples/ocr-smoke/hi_clean.pdf` is a fictional, image-only Hindi page (clean 300 DPI scan,
  15 lines, body text 15 pt). Read with `hin+eng` by Tesseract 5.3.0 (Leptonica 1.82.0, Debian "fast" models
  `1:4.1.0-2`) in the api image, it reads the cheque number `004512` (line 3 of `hi_clean.gt.txt`,
  `चेक संख्या 004512 की राशि ₹ 4,50,000 थी।`) as `004542`. It also reads `138` (line 14, `धारा 138 …`) as `738` and
  the rupee sign `₹` as `F`. Seven runs gave identical results. The page still reads at a gate character error
  rate of 0.0058 (0.58 %, within its `max_cer` of 0.03 and the 5 % target), confidence 91.8.
- **Impact:** `004512` is one of the page's `must_contain` tokens and is not found, so `enforce_must_contain` is
  `false` for `hi_clean.pdf` in [`samples/ocr-smoke/manifest.json`](../samples/ocr-smoke/manifest.json). The
  self-test (in CI and `make ocr-smoke`) and the real-Tesseract test of the proof pages therefore check the Hindi
  page by its character error rate only and cannot assert the number or any other token on it. The cheque number
  is still asserted on the Marathi page `mr_clean.pdf`, where the tokens are enforced. For users: if the same
  model misreads a number on a real Hindi scan, the stored text holds the wrong number, a search for the right
  number does not find the page, and quote verification cannot notice it, because it checks quotes against the
  stored text.
- **How to reproduce:** build the backend image and run the self-test with `make ocr-smoke` (Docker), or run
  `python -m verdictum.ocr_selftest --fixtures <folder with samples/ocr-smoke>` inside the built api image. The
  JSON record of `hi_clean.pdf` lists `004512` in `missing_tokens` and still passes. With
  `enforce_must_contain` set to `true` for the page in a copy of the `samples/ocr-smoke` folder, the self-test
  exits 1 with `FAILED hi_clean.pdf: tokens not found: ['004512']`.
- **Workaround:** none needed for the product. The token check of `hi_clean` stays off; the number is checked on
  `mr_clean`. On real documents, a lawyer should check important numbers against the original.
- **Where it is referenced:** [`samples/ocr-smoke/manifest.json`](../samples/ocr-smoke/manifest.json) (the
  `false` flag); [samples/ocr-smoke/README.md](../samples/ocr-smoke/README.md) (phase 2 values);
  [testing.md §3.3](testing.md#33-real-tesseract-tests-and-the-ocr-proof) (measured numbers);
  [design/indic/README.md](design/indic/README.md) (phase 4 OCR calibration);
  [design/indic/USER_DECISIONS.md](design/indic/USER_DECISIONS.md#answers-after-phases-4-and-5-2026-10-27) (Q5);
  [testing.md §13](testing.md#13-gaps-and-next-steps) (intro); the open items of the
  [project README](../README.md#status-and-roadmap). The flag is pinned by
  `backend/tests/test_ocr_selftest.py::test_the_committed_phase_2_manifest_gates_on_the_measured_thresholds` and
  `samples/source/tests/test_samples_in.py::test_ocr_smoke_manifest_has_the_phase_2_thresholds`.
- **Proposed fix:** one attempt, then decide:
  1. Regenerate the Hindi page with clearer digits, for example a larger or different body size. The text of the
     pages is in `samples/source/in/ocr_smoke_sources.py`; the body size (15 pt, recorded there as
     `BODY_FONT_PT`) is set in the shared template `samples/source/in/templates/ocr_smoke.html`, so changing it
     there changes all three pages, and every source line must still render as exactly one line. Regenerate with
     `samples/source/in/build_in.py` and check with `samples/source/verify_samples.py --set ocr-smoke` (commands
     in [samples/ocr-smoke/README.md](../samples/ocr-smoke/README.md)).
  2. Measure again in the api image, set `max_cer` by the phase 2 rule and, if all five tokens are found, set
     `enforce_must_contain` to `true` for `hi_clean.pdf`.
  3. Update the two tests that pin the manifest and the numbers that describe the page: testing.md §3.3,
     `samples/ocr-smoke/README.md`, `docs/design/indic/README.md` and the comment above
     `LOW_CONFIDENCE_THRESHOLDS` in `backend/verdictum/languages.py` (it quotes `hi_clean` at 91.8). The threshold
     sweep of 2026-10-27 used renders of the old page and stays the record of how 83 was chosen.
  4. If the number is still misread, keep the flag `false` and record the attempt here.

  Not proposed: the `tessdata_best` models. Measured on 2026-10-27 they read `hi_clean` worse overall (gate
  character error rate 0.0102 against 0.0058), 1.3 to 1.6 times slower and about 33 MB larger; whether they read
  this cheque number correctly was not recorded. Not a fix: changing the ground truth or dropping `004512` from
  `must_contain`, which would hide the defect.
- **Revisit:** when the product owner schedules it, and whenever the OCR proof pages or the Tesseract models
  change.

### OB-2: Long file names in the documents list break in the middle of a word

- **Status:** Open. Found too late in the UI test campaign to fix in its pull request.
- **Found:** 2026-10-27, when the English and Indian screenshot sets were captured again after the UI test
  campaign.
- **Area:** frontend, documents list (`frontend/src/features/documents/DocumentsTable.tsx`).
- **Severity:** Low (cosmetic; no wrong result).
- **Description:** at a 1440 px wide window the file name column wraps long names at any character, for example
  `02_atadas_atveteli_jegyzokonyv.doc|x` in `docs/images/screenshots-en/05-documents.png` (shown in the README)
  and `03_cheque_return_memo_scanned.pd|f` in `docs/images/screenshots-in/en/03-documents.png`. The new Language
  column and the "Blocks: N" cell take width, and the file name uses `overflowWrap: 'anywhere'`.
- **Impact:** the extension or the last letters of a name land on their own line, which reads badly.
- **How to reproduce:** open a case's Documents tab at 1440 x 900 with the demo data.
- **Workaround:** none needed; the full name is still shown and the link works.
- **Where it is referenced:** this file only.
- **Proposed fix:** break file names only after `_`, `-` or `.` (for example by inserting `<wbr>` after those
  characters) and drop `overflowWrap: 'anywhere'`; then retake the two screenshots. The Hungarian set stays locked.
- **Revisit:** with the next change to the documents list.

### OB-3: Draft source chips are not marked when the cited document was deleted

- **Status:** Open. Outside the scope of the confirmed bug it was found next to.
- **Found:** 2026-10-27, in the UI test campaign, while fixing the deleted-document sources of analyses and
  answers.
- **Area:** frontend, draft editor (`frontend/src/features/drafts/ParagraphCard.tsx`).
- **Severity:** Low (the drawer already shows the deleted-document view when the chip is opened).
- **Description:** in analyses and answers, a source of a deleted document is greyed and counted in the review
  banner (`frontend/src/features/analysis/deletedSources.ts`). The draft editor's source chips do not use it, so a
  chip of a deleted document looks like any other until it is opened.
- **Impact:** a lawyer reviewing a draft sees the deleted source only after opening it.
- **How to reproduce:** delete a document that a draft cites, then open the draft: its chips look unchanged; opening
  one shows "Document deleted".
- **Workaround:** open the chip; the drawer says the document was deleted.
- **Where it is referenced:** this file only.
- **Proposed fix:** apply the same `documentIds` check of `deletedSources.ts` to the draft paragraph chips, with a
  test.
- **Revisit:** with the next change to the draft editor.

## Closed

None yet.
