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
- **[follow-ups.md](follow-ups.md):** follow-ups of finished work (smaller features, improvements and clean-ups)
  that give no wrong result today.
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
  ([USER_DECISIONS](design/indic/USER_DECISIONS.md#answers-after-phases-4-and-5-2026-10-27), Q5). Still open
  after the fix attempt of 2026-10-28 (branch `fix/ob1-hindi-ocr-proof`): no body size and no Latin font tried
  made the page read `004512`; see "Fix attempt" below.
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
- **Fix attempt (2026-10-28, branch `fix/ob1-hindi-ocr-proof`; did not fix it):** step 1 of the proposed fix.
  The three pages were regenerated in a scratch folder with `build_ocr_smoke` of `build_in.py` (Chrome
  156.0.8078.48, the pinned Noto Serif Devanagari v2.006) and read in the api image (Tesseract 5.3.0, Debian
  "fast" models) with `python -m verdictum.ocr_selftest --report-only` in a read-only container without network.
  The unchanged generator first rebuilt the committed `hi_clean.pdf`, `mr_clean.pdf` and `mr_degraded.pdf` byte
  for byte, and the committed pages read as recorded above (`004542`, gate CER 0.0058, confidence 91.8). Every
  variant rendered each source line as one line. One run per variant (the reading of a page is deterministic;
  seven identical runs on 2026-10-27); the Hindi page's reading of line 3 and its gate CER:
  * body 13 pt: `004522`, gate CER 0.0232; 14 pt: `00452`, 0.0189; 16 pt: `004522`, 0.0247; 17 pt: `00452`,
    0.0232; 18 pt: `00452`, 0.0247; 20 pt: `00452`, 0.0145 (confidence 91.1 to 91.7);
  * body 15 pt with the Latin text and digits set in Times New Roman (`font-family: "Times New Roman", "Noto
    Serif Devanagari", serif`): `00452`, gate CER 0.0174; the same with Arial: `00452`, 0.0189.

  In every variant the Latin digit `1` is lost or misread (`2`, `4`, dropped), and `138` on line 14 reads as `38`
  or `738`; the Marathi pages kept all their tokens in every variant. The cause is the Hindi model's reading of the
  Latin `1`, not the size or the typeface of the page, and every variant reads the page worse overall than the
  committed one (gate CER 0.0145 to 0.0247 against 0.0058). So nothing was committed except this record: the
  pages, `manifest.json` (`enforce_must_contain` stays `false` for `hi_clean.pdf`) and the numbers in the other
  documents are unchanged. Left to decide: whether the fix is a model change measured on this number (the
  `tessdata_best` `hin` model or the `script/Devanagari` model; whether they read `004512` was never recorded),
  or whether the defect stays accepted as deferred.
- **Proposed fix:** one attempt, then decide (step 1 was tried on 2026-10-28 and did not fix it, see "Fix
  attempt" above):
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

  Next step (step 1 failed; it needs the product owner's decision before any change to the api image): measure
  whether the `tessdata_best` `hin` model or the `script/Devanagari` model reads `004512`, in a scratch image or
  with `--tessdata-dir`. Measured on 2026-10-27, `tessdata_best` read `hi_clean` worse overall (gate character
  error rate 0.0102 against 0.0058), 1.3 to 1.6 times slower and about 33 MB larger; whether it reads this cheque
  number correctly was not recorded. The other choice is to keep the defect accepted as deferred. Not a fix:
  changing the ground truth or dropping `004512` from `must_contain`, which would hide the defect.
- **Revisit:** when the product owner schedules it, and whenever the OCR proof pages or the Tesseract models
  change.

## Closed

### OB-6: A run whose job was taken over still wrote the job's final state

- **Status:** Fixed (2026-11-02, pull request #PRNUM). Found and fixed in the work on follow-up
  [FU-17](follow-ups.md#fu-17-keep-the-job-lock-fresh-during-one-long-ai-call). `run_job` in
  `backend/verdictum/jobs.py` now writes a run's final state with one conditional update that matches only while
  the job is still `running` with the worker id and attempt number the run started with; otherwise it leaves the
  row to the run that took the job over, skips the failure hook, logs `job lock lost` (job id and kind only) and
  returns `lost`. Checked with `test_jobs.py::test_a_run_that_lost_its_job_leaves_it_to_the_run_that_took_it_over`
  (three cases), which failed before the fix as described below and passes after it; the rest of `test_jobs.py`
  and the job tests of analysis, drafting, ingestion and the budget alerts pass unchanged.
- **Found:** 2026-11-02, in the review of the FU-17 change (what happens to the first run after a stale-lock
  re-queue).
- **Area:** the job queue (`backend/verdictum/jobs.py`, `run_job`).
- **Severity:** Low. It needs a run that stops making progress for longer than 15 minutes and then carries on (for
  example a paused machine, or a database outage during which the heartbeat cannot write), while another worker
  loop re-queues and claims the job again. Since FU-17 a long AI call alone no longer causes it.
- **Description:** `run_job` wrote the end of a run (succeeded, queued for a retry, or failed with the failure
  hook) to the job row by its id alone. In the test, the first run's job is re-queued by `requeue_stale` and
  claimed again by `worker-2` (attempt 2) while the first run is still going; when the first run then ended, the
  row of the second, still running attempt became `succeeded` (locked by nobody), `queued` with a 120-second
  backoff (so a third run could start), or `failed` with the failure hook marking the domain row failed, instead of
  staying `running` for `worker-2`.
- **Impact:** a wrong job status in the administrators' job list, a possible third run of the same job (and its AI
  calls), or a document, analysis or draft shown as failed while the second run was still working on it.
- **How to reproduce (before the fix):** `cd backend && .venv/Scripts/python -m pytest tests/test_jobs.py -k
  lost_its_job` failed with `('succeeded', None, 2, None)`, `('queued', None, 2, None)` and `('failed', None, 2,
  None)` instead of `('running', 'worker-2', 2, <claim time>)`.
- **Workaround:** none needed after the fix; before it, one worker loop.
- **Where it is referenced:**
  [follow-ups.md FU-17](follow-ups.md#fu-17-keep-the-job-lock-fresh-during-one-long-ai-call);
  [ai-pipeline.md §16](ai-pipeline.md#16-known-limitations-and-next-steps) ("Job lock for long AI jobs").
- **Proposed fix:** done as described. What the first run's handler had already committed stays (handlers are
  idempotent); stopping a run as soon as it loses its job was not built, because the AI call it waits for has been
  made (and billed) by then anyway.
- **Revisit:** not needed.

### OB-5: A long analysis or draft job was re-queued while it was still running

- **Status:** Fixed (2026-11-02, pull request #43). Found and fixed in the same change (follow-up
  [FU-6](follow-ups.md#fu-6-keep-the-job-lock-fresh-during-long-analysis-and-draft-jobs)): analysis jobs refresh
  their lock before and after their AI call, and draft and revision jobs with every committed section
  (`jobs.refresh_lock` in `backend/verdictum/jobs.py`). Checked with the two tests below, which failed before the fix
  and pass after it, and with `test_a_dead_draft_job_is_still_requeued_and_resumed` and
  `test_a_dead_analysis_job_is_still_requeued_and_rerun`: a job whose worker died is still re-queued after 15
  minutes.
- **Found:** 2026-11-02, by the first test of follow-up FU-6.
- **Area:** the job queue (`backend/verdictum/jobs.py`) and the `analysis.run`, `draft.generate` and `draft.revise`
  jobs.
- **Severity:** Medium. It happens only with more than one worker loop (several worker processes, or the embedded
  worker next to the worker service): a job that ran longer than 15 minutes could then run twice, generating and
  billing sections or the analysis call twice, with two runs writing to one draft (the draft version
  compare-and-swap kept a second version from being stored).
- **Description:** every worker runs `requeue_stale` before it claims a job, and it re-queues a `running` job whose
  `locked_at` is older than 15 minutes (`STALE_AFTER`). Only the ingestion job refreshed its lock. In
  `backend/tests/test_drafts_jobs.py::test_a_long_draft_that_keeps_writing_sections_is_not_requeued` every AI section
  takes 10 minutes on the test clock, and a second worker's `requeue_stale` runs after each section. Before the fix
  the second check re-queued the job, 20 minutes after it was claimed, while the first run was still writing
  sections: the counts were `[0, 1, 0, 0, …]` instead of all zeros, and the log said `stale job recovered` with the
  status `queued` (`last_error` `stale_lock: re-queued`). In
  `backend/tests/test_analysis_job.py::test_a_long_analysis_job_that_makes_progress_is_not_requeued` (preparation,
  the AI call and the source check take 10 minutes each) the counts were `[0, 1, 0]`.
- **Impact:** double cost and two runs of one job.
- **How to reproduce (before the fix):** `cd backend && .venv/Scripts/python -m pytest
  tests/test_drafts_jobs.py tests/test_analysis_job.py -k "long_draft or long_analysis"` failed with the counts
  above.
- **Workaround:** none needed after the fix; before it, run exactly one worker loop (no embedded worker next to the
  worker service).
- **Where it is referenced:**
  [follow-ups.md FU-6](follow-ups.md#fu-6-keep-the-job-lock-fresh-during-long-analysis-and-draft-jobs);
  [ai-costs.md §3, "Retries"](ai-costs.md#retries).
- **Proposed fix:** done as described. One AI call that itself runs longer than 15 minutes was not covered by this
  fix; that was follow-up [FU-17](follow-ups.md#fu-17-keep-the-job-lock-fresh-during-one-long-ai-call), done the
  same day (pull request #PRNUM: a heartbeat keeps the lock fresh during every AI call of a job).
- **Revisit:** not needed; FU-17 covered the rest.

### OB-4: VERDICTUM_USD_INR_RATE in .env does not reach the Docker stack

- **Status:** Fixed (2026-10-30, branch `fix/ob4-usd-inr-rate-compose`). `docker-compose.yml` passes
  `VERDICTUM_USD_INR_RATE: ${VERDICTUM_USD_INR_RATE:-95.95}` in `x-verdictum-env`. Checked with
  `docker compose config` and `VERDICTUM_USD_INR_RATE=90`: `api`, `worker` and `seed` get `"90"`. The new test
  `test_compose_passes_every_setting_to_the_containers` (`backend/tests/test_config.py`) compares the fields of
  `Settings` with the variables of `x-verdictum-env`; it failed with `['usd_inr_rate']` before the fix.
- **Found:** 2026-10-29, in the documentation check before the handover to a new session.
- **Area:** the compose stack (`docker-compose.yml`), the rupee display of the English, Hindi and Marathi interface.
- **Severity:** Medium. Amounts are stored and billed correctly in US$, but a deployment that sets its own rate
  shows rupee amounts at the wrong rate.
- **Description:** `VERDICTUM_USD_INR_RATE` (`usd_inr_rate` in `backend/verdictum/config.py`, added on
  2026-10-28) is in `.env.example` and
  [deployment.md §5.1](deployment.md#51-application-settings-settings-prefix-verdictum_), but not in the
  `x-verdictum-env` block of `docker-compose.yml`, and the services have no `env_file`. Compose passes only the
  variables listed in that block, and `Settings` reads no `.env` file itself (`env_file=None`). A rate set in
  `.env` therefore never reaches `api`, which always serves the code default 95.95 as `usd_inr_rate` in
  `GET /api/meta`.
- **Impact:** an operator cannot change the rupee rate of a Docker deployment; the interface keeps showing amounts
  at 95.95 rupees per US$.
- **How to reproduce:** `grep -n USD_INR docker-compose.yml` finds nothing, while every other setting of
  `Settings` is listed there. With `VERDICTUM_USD_INR_RATE=90` in `.env`, `docker compose config` shows no such
  variable for `api`.
- **Workaround:** none needed after the fix; before it, only editing `docker-compose.yml`.
- **Where it is referenced** (updated with the fix):
  [deployment.md §5.1](deployment.md#51-application-settings-settings-prefix-verdictum_)
  (the "Compose" cell of the row), [development.md §13.6](development.md#136-adding-or-changing-a-setting),
  [operations.md §5](operations.md#5-ai-usage-costs-and-budgets) (the "Currency on screen" row), the open items
  of the [project README](../README.md#status-and-roadmap).
- **Proposed fix:** add `VERDICTUM_USD_INR_RATE: ${VERDICTUM_USD_INR_RATE:-95.95}` to `x-verdictum-env` after
  `VERDICTUM_OCR_VISION_FALLBACK`, set the "Compose" cell of deployment.md back to `95.95`, restore the `.env`
  sentence of the operations.md row, drop the README item, and consider a test that compares the fields of
  `Settings` with the variables of `x-verdictum-env`.
- **Revisit:** not needed; the test guards every future setting.

### OB-2: Long file names in the documents list break in the middle of a word

- **Status:** Fixed (2026-10-28, branch `fix/ob2-ob3-documents-drafts`). The two screenshots named below, one of
  them shown in the README, were retaken on 2026-10-28 and now break the names after the underscores. The
  Hungarian set stays locked.
- **Found:** 2026-10-27, when the English and Indian screenshot sets were captured again after the UI test
  campaign.
- **Area:** frontend, documents list (`frontend/src/features/documents/DocumentsTable.tsx`).
- **Severity:** Low (cosmetic; no wrong result).
- **Description:** at a 1440 px wide window the file name column wrapped long names at any character, for example
  `02_atadas_atveteli_jegyzokonyv.doc|x` in `docs/images/screenshots-en/05-documents.png` (shown in the README)
  and `03_cheque_return_memo_scanned.pd|f` in `docs/images/screenshots-in/en/03-documents.png`. The new Language
  column and the "Blocks: N" cell take width, and the file name used `overflowWrap: 'anywhere'`.
- **Impact:** the extension or the last letters of a name landed on their own line, which reads badly.
- **How to reproduce:** open a case's Documents tab at 1440 x 900 with the demo data.
- **Workaround:** none was needed; the full name was shown and the link worked.
- **Where it is referenced:** this file only.
- **Fix:** the shared component `frontend/src/components/FileName.tsx` renders a file name with a `<wbr>` after
  every `_`, `-` and `.`, except the dot before the extension, so the extension stays with the last word
  (`02_atadas_atveteli_` / `jegyzokonyv.docx`). The text is exactly the file name, so the link text and the
  accessible names (the `aria-label` of the list link) do not change. The documents list uses it with
  `overflow-wrap: break-word` instead of `anywhere`: a name without these characters is not broken inside; the
  column becomes as wide as the name, and the table scrolls sideways when it no longer fits. The same component
  shows the file name in the document viewer's title, the search hits, the source drawer heading and the source
  chip tooltip. Not changed: the upload panel (it cuts a long name with an ellipsis and shows it in full on hover),
  the breadcrumbs and the source lines under a Q&A answer (plain text labels).
- **How it was checked:** `src/components/__tests__/FileName.test.tsx` (the rendered text equals the file name;
  break opportunities only after `_`, `-` and `.`, none before the extension and none in a name without these
  characters; the accessible name of a link and of a heading around it is unchanged) and a new test in
  `src/features/documents/__tests__/DocumentsTab.test.tsx` (the list link: text, break positions, `aria-label`,
  `break-word`); the full frontend suite, `tsc` and ESLint. In headless Chromium (Playwright), a 242 px wide first
  column of a 960 px table with the old styling wrapped `02_atadas_atveteli_jegyzokonyv.do` / `cx`; with the fix it
  wrapped `02_atadas_atveteli_` / `jegyzokonyv.docx` and `03_cheque_return_memo_` / `scanned.pdf`, and a
  54-character name without separators widened the column to 392 px instead of breaking. The running app at
  1440 x 900 is checked when the screenshots are retaken.
- **Revisit:** none.

### OB-3: Draft source chips are not marked when the cited document was deleted

- **Status:** Fixed (2026-10-28, branch `fix/ob2-ob3-documents-drafts`).
- **Found:** 2026-10-27, in the UI test campaign, while fixing the deleted-document sources of analyses and
  answers.
- **Area:** frontend, draft editor (`frontend/src/features/drafts/ParagraphCard.tsx`).
- **Severity:** Low (the drawer already showed the deleted-document view when the chip was opened).
- **Description:** in analyses and answers, a source of a deleted document is greyed and counted in the review
  banner (`frontend/src/features/analysis/deletedSources.ts`). The draft editor's source chips did not use it, so a
  chip of a deleted document looked like any other until it was opened.
- **Impact:** a lawyer reviewing a draft saw the deleted source only after opening it.
- **How to reproduce:** delete a document that a draft cites, then open the draft: its chips looked unchanged;
  opening one showed "Document deleted".
- **Workaround:** none is needed any more.
- **Where it is referenced:** this file; [ai-pipeline.md](ai-pipeline.md) (review banner and draft review panel) and
  [api.md](api.md) (`PATCH /api/documents/{id}`, the deleted-document view) describe the fixed behaviour.
- **Fix:** the draft editor (`DraftEditor.tsx`) loads the case's document list with the same query as the
  Documents, Analysis and Q&A tabs (`useCaseDocuments`, shared cache) and passes the ids through
  `CaseDocumentIdsContext`. `ParagraphCard` marks a chip with `isDeletedSource` of `deletedSources.ts`, so it looks
  as in analyses and answers: grey, the "document deleted" icon, "Document deleted" in the tooltip and the
  accessible name, and the drawer shows the stored quote without a request. The review panel adds a line with the
  number of paragraphs that cite a deleted document (`countDeletedSourceParagraphs` in `draftUtils.ts`, new key
  `drafts:review.deleted_sources`); the version's own counters and the flagged-paragraph navigation do not change,
  as in the analysis review banner. As in analyses, a cited document missing from a list that was loaded before
  the shown version reached the browser is checked against a reloaded list before it is marked; this extra request
  is made only when a cited document is missing. For this, the draft detail now seeds the version cache only once
  per version (`useDraft`), so the time a version arrived is not moved by every poll.
- **How it was checked:** `src/pages/__tests__/DraftEditorPage.test.tsx` (four new tests: grey chips, the review
  panel line and unchanged counters, the drawer's stored quote without a chunk request and one list request; no
  mark and no second request when every cited document is in the case; a list older than the shown version is
  loaded again before a document is called deleted; nothing is marked while the list cannot be loaded) and
  `src/features/drafts/__tests__/draftUtils.test.ts` (the paragraph count); the full frontend suite, `tsc` and
  ESLint.
- **Revisit:** none.
