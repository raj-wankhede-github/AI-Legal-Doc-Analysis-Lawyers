# Testing

> **Status:** numbers as of 2026-10-27, after the Hindi/Marathi work and the India legal profile, which were built
> and merged into `main` in phases (status per phase in [docs/design/indic/README.md](design/indic/README.md)), and
> after the fixes of the UI test campaign of the same day (the rows of [§1](#1-summary) say which run each result
> comes from). The
> v0.1.0 showcase build was first verified on 2026-10-17/18. The backend and frontend results below were verified
> locally; the commit of the phase 4 close-out also passed all five CI jobs on GitHub Actions on 2026-10-26
> ([§10](#10-ci-pipeline)).
> CI times are UTC and local dates are local time (UTC+5:30): the CI run (21:05-21:17 UTC) was already on
> 2026-10-27 in local time, after the local close-out.
> The CI workflow in `.github/workflows/ci.yml` is configured as described in
> [§10](#10-ci-pipeline). Its first run on GitHub found two problems: a date-bucketing bug in the usage report
> on the runner's SQLite version (fixed in the backend) and Trivy secret-scanning false positives in installed
> third-party Python packages (allow-listed in `.github/trivy-secret.yaml`). After those fixes all five jobs
> (`backend`, `backend-postgres`, `frontend`, `samples` and `docker` with image builds, Trivy and the compose
> smoke test) passed on GitHub Actions (2026-10-18). On 2026-10-19 the demo seed and its tests (`test_seed.py`)
> and the Playwright screenshot spec were added. On 2026-11-04 ten functional Playwright journeys were added
> ([§6.1](#61-functional-browser-journeys-playwright)); they run against a running stack, and since 2026-11-05 in CI
> weekly and by hand, since 2026-11-17 also on every pull request that changes code ([§10](#10-ci-pipeline)). On
> 2026-11-05 the suite grew to 47 journeys (FU-23), on 2026-11-12 to
> 48 (FU-32) and 49 (FU-30); the same day screenshot baselines of five key screens were added (FU-26,
> [§6.2](#62-screenshot-baselines-of-key-screens-playwright-visual)), compared in CI with Linux baselines since
> 2026-11-13 (FU-33).

This document explains how Verdictum is tested: the strategy, what each suite covers, the security tests, how to
run everything locally (on SQLite and on PostgreSQL), what CI runs, the test data, coverage, and the known gaps.

**Contents**

1. [Summary](#1-summary)
2. [Strategy and test pyramid](#2-strategy-and-test-pyramid)
3. [Backend test suite](#3-backend-test-suite)
4. [Security test catalogue](#4-security-test-catalogue)
5. [PostgreSQL tests](#5-postgresql-tests)
6. [Frontend tests](#6-frontend-tests)
7. [Static analysis and dependency scanning](#7-static-analysis-and-dependency-scanning)
8. [Sample-document tests](#8-sample-document-tests)
9. [How to run the tests](#9-how-to-run-the-tests)
10. [CI pipeline](#10-ci-pipeline)
11. [Test data](#11-test-data)
12. [Coverage](#12-coverage)
13. [Gaps and next steps](#13-gaps-and-next-steps)
14. [Writing new tests](#14-writing-new-tests)

---

## 1. Summary

| Suite | Tool | Size | Last verified result (2026-10-17 unless dated) |
|---|---|---|---|
| Backend on SQLite (default) | pytest | 101 test modules, **3,341 tests** collected | **3,245 passed, 96 skipped, 0 failed** (2026-12-11, after the Marathi OCR cross-check of OB-33, with the new module `test_ocr_cross_check` and the fourth OCR proof page in `test_ingestion_extract` and `test_ocr_selftest`; run in parallel with `pytest -n 4` in 4 min 55 s; the 96 skips are 88 PostgreSQL and 8 Tesseract tests). **3,217 passed, 95 skipped, 0 failed** (earlier on 2026-12-11, after the DRT court papers, the filing copy and the PDF export, with the new modules `test_advocate_profile`, `test_in_drt_templates`, `test_docx_filing`, `test_pdf_export` and `test_drafts_export_api`; run in parallel with `pytest -n 3` in 7 min 7 s; the first run had 1 failure, the real LibreOffice conversion of `test_pdf_export.py`, which LibreOffice on Windows ends with a crash when its profile folder lies deeper than about 147 characters, as pytest's temporary folders under xdist do (refused above 130 characters since, and the tests convert in a short folder of their own, [§3.4](#34-the-real-libreoffice-test-of-the-pdf-export)); the 95 skips are 88 PostgreSQL and 7 Tesseract tests; the real conversion ran, LibreOffice 26.8 being installed). **3,022 passed, 94 skipped, 0 failed** (2026-11-17, after OB-27, FU-50 and FU-51, with the new modules `test_email_register` and `test_admin_hearing_reminders`; run in parallel with `pytest -n 4` in 18 min 42 s while other work ran on the machine; the first run had 4 failures of `test_ai_available.py`, whose list of the firm fields of `/api/auth/me` lacked the new `hearing_reminder_times` (hours, no amount), added and the module re-run: 19 passed; the 94 skips are 87 PostgreSQL and 7 Tesseract tests). **2,956 passed, 91 skipped, 0 failed** (2026-11-16, after the follow-ups FU-34 to FU-48, with the new modules `test_docx_export_results`, `test_search_all`, `test_cases_list_sort`, `test_page_search_marks`, `test_admin_usage_export`, `test_admin_user_email` and `test_hearing_feed`; run in parallel with `pytest -n 4` in 17 min 13 s; the 91 skips are 84 PostgreSQL and 7 Tesseract tests). **2,799 passed, 84 skipped, 0 failed** of 2,883 (2026-11-16, after the hearing diary of the India profile, pull request #68, with the new modules `test_hearings_api`, `test_hearing_reminders` and `test_ics`; run in parallel with `pytest -n 4` in 18 min 37 s; the 84 skips are 77 PostgreSQL and 7 Tesseract tests; the 2,884th test, added after that run, passed in its module's run, 46 of 46 with `test_hearings_api`; in the CI `backend` job on `main` (commit b7fc15d), with Tesseract, **2,807 passed, 77 skipped**, then the 77 PostgreSQL-only tests passed, and the full suite on PostgreSQL 17 had **2,876 passed, 8 skipped**). On 2026-11-13 **2,735 passed, 82 skipped, 0 failed** ( after the follow-ups FU-25 to FU-32: the permanent template delete, `expire-lock` and the demo provider's simulated AI vision, with new tests in `test_templates_api`, `test_drafts_api`, `test_cli_worker`, `test_postgres_rls`, `test_ai_demo`, `test_users_api` and `test_ingestion_pipeline`; run in parallel with `pytest -n 4` in 12 min 20 s; the 82 skips are 75 PostgreSQL and 7 Tesseract tests). On 2026-11-06 **2,713 passed, 79 skipped, 0 failed** (after the browser journeys of FU-23: new recovery codes and the CLI command `expire-invitation`, with new tests in `test_mfa`, `test_cli_worker` and `test_postgres_rls`; run in parallel with `pytest -n 4` in 12 min 44 s; the 79 skips are 72 PostgreSQL and 7 Tesseract tests). On 2026-11-04 **2,704 passed, 78 skipped, 0 failed** ( after switching between signed-in accounts, with the new modules `test_switch_account` and `test_postgres_switch_account`; one run with `pytest -q` in 34 min; the 78 skips are 71 PostgreSQL and 7 Tesseract tests; in the CI `backend` job on `main` (commit 438a975, and the same counts at 25104c3 after FU-21 and FU-22), with Tesseract, **2,711 passed, 71 skipped**, then the 71 PostgreSQL-only tests passed, and the full suite on PostgreSQL 17 had **2,774 passed, 8 skipped**). On 2026-11-03 **2,656 passed, 74 skipped, 0 failed** of 2,730 (after batch drafting (FU-8) and the fix of OB-7, with the new modules `test_ai_batch_provider`, `test_drafts_batch` and `test_draft_emails`; run in parallel with `pytest -n 4` in 12.5 min; the 74 skips are 67 PostgreSQL and 7 Tesseract tests; in the CI `backend` job on `main` (commit 86de6ed), with Tesseract, **2,663 passed, 67 skipped**, then the 67 PostgreSQL-only tests passed, and the full suite on PostgreSQL 17 had **2,722 passed, 8 skipped**). On 2026-11-02 **2,548 passed, 73 skipped, 0 failed** of 2,621 ( after the job lock heartbeat of FU-17, FU-19 and OB-6, with the new module `test_postgres_job_heartbeat`; run in parallel with `pytest -n 4`; the 73 skips are 66 PostgreSQL and 7 Tesseract tests; in the CI `backend` job on `main` (commit 5b22e89), with Tesseract, **2,555 passed, 66 skipped**, then the 66 PostgreSQL-only tests passed). Earlier that day **2,531 passed, 70 skipped, 0 failed** of 2,601 (after the AI cost follow-ups and the code structure follow-ups of FU-4 to FU-16, with the new module `test_ai_context_budget`; run in parallel with `pytest -n 4` in 11 min 5 s; the 70 skips are 63 PostgreSQL and 7 Tesseract tests; in the CI `backend` job on `main`, with Tesseract, **2,538 passed, 63 skipped**, then the 63 PostgreSQL-only tests passed). Earlier that day **2,449 passed, 70 skipped, 0 failed** of 2,519 (after the AI budget notices and alerts of FU-1 and FU-2, with the new modules `test_ai_available`, `test_budget_alerts` and `test_postgres_budget_alerts`; run in parallel with `pytest -n 4` in 11 min 49 s instead of about 26 min one after another; the 70 skips are 63 PostgreSQL and 7 Tesseract tests; in the CI `backend` job the same day, with Tesseract, **2,456 passed, 63 skipped**). On 2026-10-28 **2,343 passed, 63 skipped** (gate of the AI model settings: the corrected prices, the separate efforts, the firm's model and effort per feature with the new module `test_admin_ai_settings`, the 1-hour Q&A cache, migration `0004`; the 63 skips are 56 PostgreSQL and 7 Tesseract tests). Earlier that day **2,217 passed, 62 skipped** (gate of the open-bug fixes and the rupee amounts; the 7 new tests cover the rate setting `VERDICTUM_USD_INR_RATE` and `usd_inr_rate` of `/api/meta`). On 2026-10-27, final gate after the fixes of the UI test campaign, **2,210 passed** of 2,272; a first run of the campaign had 1 failure, `test_ai_context.py::test_output_texts_cover_every_language`, which counted the new punctuation field `full_stop` of the draft texts as a text that must contain Devanagari, while the Marathi sentence end is the plain full stop "."; the test now checks the field's value instead). Earlier that day **2,167 passed, 61 skipped, 0 failed** of 2,228 (phase 4 close-out: the calibrated hi/mr OCR threshold and the India demo Q&A ranking); on 2026-10-26 2,158 passed after the review fixes of the Shree-Lipi check and the digit-neutral search; before them 2,155 passed and 59 skipped; earlier that day 2,118 passed and 58 skipped after the fixes of the phase 3 code review; before them the phase 3 gate (Indian demo firm and demo provider, OCR self-test, frontend screens) had 2,116 passed; earlier that day 2,022 passed and 57 skipped after the fixes of the phase 2 code review; on 2026-10-21 after the English-default change, and earlier that day the gate of the phase-2 answers: Marathi full stop, Hindi OCR danda, re-run after its review fixes; on 2026-10-20 the wave-2 gate covered per-document OCR, Devanagari search and verification, India prompts, profiles API). The skips are environment-gated: 55 tests need PostgreSQL (54 at the phase 4 close-out), 7 need a local Tesseract binary (six of them with the Marathi model `mar`, four of those also with `hin`); all 7 passed inside the api image (below). In the CI `backend` job on the commit of the phase 4 close-out (Ubuntu, Tesseract with `hun`, `eng`, `hin` and `mar`): **2,174 passed, 54 skipped** (2026-10-26; the 7 real-OCR tests ran, the 54 PostgreSQL tests run in the job's next step) |
| Backend `postgres`-marked tests on PostgreSQL 17 | pytest `-m postgres` (`test_migrations.py`, `test_postgres_rls.py`, `test_core.py`, `test_search_service.py`, `test_postgres_profiles.py`, `test_postgres_document_language.py`, `test_postgres_job_heartbeat.py`, `test_postgres_switch_account.py`) | 87 tests (since OB-27, FU-50 and FU-51 of 2026-11-17: the PostgreSQL downgrade tests of migrations `0010` and `0011`, the first with its backfill under RLS, and the morning reminder pass as the app role; 84 since the follow-ups FU-34 to FU-48 of 2026-11-16: new RLS and migration tests of the search across cases, migrations `0008` and `0009`, the calendar feed and the CLI testing aid; 77 since 2026-11-16: `test_migrations.py::test_postgres_downgrade_0007_restores_the_exact_0006_schema` and `test_postgres_rls.py::test_hearing_reminders_are_queued_per_firm_as_the_app_role`; 75 since 2026-11-12: the permanent template delete as the application role, its race with a new draft and `expire-lock`, all in `test_postgres_rls.py`; 72 since 2026-11-06: `test_postgres_rls.py::test_cli_expire_invitation_runs_as_the_app_role`; 71 since 2026-11-04: the four tests of switching between accounts of two firms as the application role; 67 since 2026-11-03: the PostgreSQL round trip of migration `0006`; 66 since 2026-11-02: the three tests of the job lock heartbeat; 63 earlier that day: the PostgreSQL tests of the AI budget alerts and the round trip of migration `0005`; 56 since 2026-10-28, the 56th is `test_migrations.py::test_postgres_downgrade_0004_restores_the_exact_0003_schema`, the PostgreSQL round trip of migration `0004`) | **77 passed** (2026-11-16, `deploy/scripts/test-pg.sh -m postgres` on a throwaway PostgreSQL 17 container after the hearing diary, in 5 min 12 s; a first run had 2 failures: the re-upgrade checks of `test_postgres_downgrade_0002_…` and `…_0004_…` compared the policies with a snapshot taken before the new table `hearings`, and now leave out every table added after `0004`; also in the CI `backend` job on `main`). **75 passed** (2026-11-13, within the local full PostgreSQL run below, after the follow-ups FU-25 to FU-32). **72 passed** (2026-11-06, `deploy/scripts/test-pg.sh -m postgres` on a throwaway PostgreSQL 17 container after the browser journeys of FU-23, in 1.5 min). **71 passed** (2026-11-04, `deploy/scripts/test-pg.sh -m postgres` on a throwaway PostgreSQL 17 container after switching between signed-in accounts). **67 passed** (2026-11-03, `deploy/scripts/test-pg.sh -m postgres` on a throwaway PostgreSQL 17 container after batch drafting, FU-8; the same day 475 tests of the 15 modules the change touched passed on PostgreSQL). **66 passed** (2026-11-02, the CI `backend` job's `-m postgres` step on `main` after FU-17 to FU-19). Earlier that day **63 passed** (the same step after the AI budget notices and alerts of FU-1 and FU-2). Before that **56 passed** (2026-10-28, gate of the AI model settings, on a throwaway PostgreSQL 17 container as `deploy/scripts/test-pg.sh -m postgres` does; on the same server `alembic upgrade head`, `downgrade -1`, `upgrade head` and `alembic check` ran without drift). Before that **55 passed** of the 55 of then (2026-10-27, `deploy/scripts/test-pg.sh -m postgres` after the fixes of the UI test campaign, which added the highlight test of the search, and again within the full PostgreSQL run of the final gate; earlier that day 54 of 54 within the full PostgreSQL run of the phase 4 close-out; on 2026-10-26 within the full PostgreSQL run after the review fixes of the Shree-Lipi check and the digit-neutral search, which added the index plans of a Devanagari-digit query; 52 before them, and in the phase 3 gate; earlier that day after the fixes of the phase 2 code review; on 2026-10-21 after the review fixes of the phase-2 answers; on 2026-10-20 the wave-2 gate; migration `0002` on a LATIN2 database, RLS, per-language search index plans, concurrent profile and language changes); in the CI `backend` job's `-m postgres` step: **54 passed** (2026-10-26) |
| Backend full suite on PostgreSQL 17 | pytest via `deploy/scripts/test-pg.sh` locally; CI job `backend-postgres` | 3,341 tests (3,312 at the local run of 2026-12-11 after the DRT court papers, 3,116 at the local run of 2026-11-17, 3,047 at the local run of 2026-11-16 after FU-34 to FU-48, 2,884 at the CI run of 2026-11-16 after the hearing diary, 2,817 at the local run of 2026-11-13, 2,621 at the CI run of 2026-11-02, 2,272 at the local full PostgreSQL run of 2026-10-27, 2,228 at the phase 4 close-out) | **3,304 passed, 8 skipped, 0 failed** (2026-12-11, after the DRT court papers, the filing copy and the PDF export, a local full run on a throwaway PostgreSQL 17 in one go, one test after another, in 21 min 31 s). **3,108 passed, 8 skipped, 0 failed** (2026-11-17, after OB-27, FU-50 and FU-51, a local full run on a throwaway PostgreSQL 17 in one go, one test after another, in 1 h 17 min 15 s; slowed by the image builds, the browser journeys and the screenshots that ran on the machine at the same time). **3,039 passed, 8 skipped, 0 failed** (2026-11-16, after the follow-ups FU-34 to FU-48, a local full run on a throwaway PostgreSQL 17 in one go, one test after another, in 40 min 28 s; the first run had one failure, an order assumption of the new `test_admin_user_email.py` about two jobs queued in one transaction, fixed and the module re-run: 24 passed). **2,876 passed, 8 skipped, 0 failed** (2026-11-16, CI job `backend-postgres` on `main` (commit b7fc15d) after the hearing diary, 12 min 53 s). **2,809 passed, 8 skipped, 0 failed** (2026-11-13, after the follow-ups FU-25 to FU-32, a local full `deploy/scripts/test-pg.sh` run in one go, one test after another, in 25 min; the 8 skips are the 7 Tesseract tests and `test_queries_without_devanagari_digits_return_the_recorded_results`). **2,613 passed, 8 skipped, 0 failed** (2026-11-02, CI job `backend-postgres` on `main` (commit 5b22e89) after FU-17 to FU-19, 12 min 12 s; a local full `deploy/scripts/test-pg.sh` run passed too). Earlier that day **2,593 passed, 8 skipped** (CI job `backend-postgres` on `main` after the AI cost follow-ups and the code structure follow-ups of FU-4 to FU-16, 13 min 10 s; a local full `deploy/scripts/test-pg.sh` run passed). Earlier that day **2,511 passed, 8 skipped** (CI job `backend-postgres` on `main` after the AI budget notices and alerts of FU-1 and FU-2; since that day the job runs on pushes to `main` only). On 2026-10-27 **2,264 passed, 8 skipped, 0 failed** (final gate after the fixes of the UI test campaign, local `deploy/scripts/test-pg.sh` in three module groups, each on its own throwaway container; 7 skips need a local Tesseract binary, and `test_queries_without_devanagari_digits_return_the_recorded_results` compares the recorded SQLite results on SQLite only, while on PostgreSQL the recorded statements pin them; earlier that day 2,220 passed and 8 skipped of 2,228 at the phase 4 close-out; on 2026-10-26 2,211 passed after the review fixes of the Shree-Lipi check and the digit-neutral search, 2,206 before them, and earlier that day 2,170 passed and 6 skipped after the fixes of the phase 3 code review), including the 39 seed tests. CI job `backend-postgres` on the commit of the phase 4 close-out: **2,220 passed, 8 skipped** (2026-10-26). On 2026-10-28 (gate of the AI model settings) 459 tests of 17 modules (`test_migrations`, the three `test_postgres_*` modules, the ten `test_admin_*` modules including `test_admin_ai_settings`, `test_qa_api`, `test_drafts_lifecycle`, `test_analysis_job`) passed on PostgreSQL 17, none skipped; the full suite was not rerun on PostgreSQL |
| Real-Tesseract tests in the api image | pytest inside `verdictum-indic-verify/api:indic` (Tesseract 5.3.0, `hun`, `eng`, `hin`, `mar`), the repository mounted read-only (on 2026-10-28 in `verdictum-ob-verify/api:ob`, same Tesseract and models) | 9 modules (`test_ingestion_extract`, `test_ocr_selftest`, `test_ingestion_pipeline`, `test_worker_ocr_packs`, `test_demo_sample_fixtures`, `test_demo_sample_fixtures_in`, `test_config`, `test_languages`, `test_text_scripts`), 373 tests | **373 passed, 0 skipped** (2026-10-28, gate of the open-bug fixes and the rupee amounts, OCR self-test again gate CER 0.0058, 0.0015, 0.0061; 367 on 2026-10-27, final gate after the fixes of the UI test campaign, and before that at the phase 4 close-out, with the calibrated threshold 83 for the Hindi and Marathi re-reads, since confirmed by the product owner; 360 on 2026-10-26 after the review fixes of the Shree-Lipi check, 358 before them, 334 before the check), including the seven real-OCR tests that skip on Windows (the Shree-Lipi re-read of the Marathi proof page: Tesseract replaced the layer, confidence 93.8, gate CER 0.0031); `python -m verdictum.ocr_selftest` passed in the image for the three Hindi/Marathi proof pages (gate CER 0.0058, 0.0015, 0.0061; [§3.3](#33-real-tesseract-tests-and-the-ocr-proof)) |
| Backend coverage | pytest-cov, branch coverage | `verdictum` package | **94 %** in the local SQLite run (2026-10-17), **95 %** in the CI `backend` job (2026-10-26: 13,538 statements, 484 missed; 3,556 branches, 337 partial; [§12](#12-coverage)) |
| Frontend | Vitest + Testing Library (jsdom) | **79 test files, 1,371 tests** | **1,371 passed** (2026-12-11, after the DRT court papers, the filing copy and the PDF export, one full run with `--maxWorkers=3` in 206 s, with the new `features/drafts/__tests__/DraftExportMenu.test.tsx`). **1,355 passed** (2026-11-17, after OB-28 and FU-47, one full run with `--maxWorkers=3` in 513 s, with the new files of the details from eCourts: `ecourtsParse`, `ecourtsImport`, `ecourtsBridge`, `EcourtsImportModal` and `EcourtsReceivePage`). **1,299 passed** (2026-11-17, after OB-27, FU-50 and FU-51, one full run with `--maxWorkers=2` in 609 s while other work ran on the machine). **1,283 passed** (2026-11-16, after the follow-ups FU-34 to FU-48, one full run with `--maxWorkers=2` in 375 s). **1,219 passed** (2026-11-16, after the hearing diary of the India profile, pull request #68, with the new `features/hearings/__tests__/hearingUtils.test.ts`, `HearingsTab.test.tsx` and `pages/__tests__/CalendarPage.test.tsx`, one full run with `--maxWorkers=3` in 279 s; also in the CI `frontend` job on `main`, commit b7fc15d). **1,187 passed** (2026-11-13, after the fixes of OB-16 to OB-20 (pull request #64, with the new `i18n/__tests__/labelInName.test.ts`) and the follow-ups FU-25 to FU-32 (the template delete in `TemplatePages.test.tsx` and `api/__tests__/templates.test.ts`, the audit labels in `AdminAuditPage.test.tsx`), one full run with `--maxWorkers=3` in 227 s). **1,154 passed** (2026-11-06, after the browser journeys of FU-23, with the new `features/drafts/__tests__/VersionHistory.test.tsx`, one full run with `--maxWorkers=3` in 235 s). **1,113 passed** (2026-11-04, after the account switcher's firm line of FU-22, with the new `components/__tests__/AccountLines.test.tsx`, one full run with the default number of workers; also in the CI `frontend` job on `main`, commit 25104c3). **1,110 passed** earlier that day (after switching between signed-in accounts, with the new `authBroadcast.test.ts`, two full runs with the default number of workers in 298 s each; also in the CI `frontend` job on `main`, commit 438a975). **1,033 passed** (2026-11-03, after batch drafting, FU-8, with the new `BatchDraftingCard.test.tsx` and `GenerationIndicator.test.tsx`, one full run with the default number of workers in 217 s). **1,004 passed** (2026-11-02, after the faster frontend tests of FU-18, in three full runs with the default number of workers in 229.7, 203.7 and 217.2 s, the slowest test 5.1, 4.8 and 5.2 s). **1,004 passed** earlier that day (after the code structure follow-ups of FU-11 to FU-16, with the default number of workers in 206 s, the slowest test 4.4 s, as FU-11 removed the `TemplatePages.test.tsx` timeout; also in CI). **1,000 passed** earlier that day (after the AI budget notices and alerts of FU-1 and FU-2, run with `--maxWorkers=3`, and in CI the same day). **968 passed** of 61 files on 2026-10-28 (gate of the AI model settings, with the new `AiModelSettingsCard.test.tsx`, run with `--maxWorkers=3`; a first full run with the default number of workers had 967 passed: the India template-language test of `TemplatePages.test.tsx` hit the 15-second timeout on the loaded machine and passed when its file was run alone, 21 of 21, in 5.7 s); 952 of 60 files passed earlier that day (gate of the open-bug fixes and the rupee amounts); 919 of 58 files passed on 2026-10-27 (final gate after the follow-up fixes of the UI test campaign; 899 of 57 files passed in the gate before them). An earlier full run that day, on a heavily loaded machine, had 898 passed: one `TemplatePages.test.tsx` test hit the 15-second timeout and passed when its file was run again (20 of 20; the cause, typing key by key into the template editor, was removed on 2026-11-02, [FU-11](follow-ups.md#fu-11-make-the-slow-template-language-test-reliable-under-load)). Earlier still that day all 780 tests of 53 files passed (phase 4 close-out) |
| Lint and types | ruff, mypy `--strict`, ESLint, `tsc -b --noEmit` | – | Clean (2026-11-13, after the follow-ups FU-25 to FU-32: ruff check and format check of `verdictum`, `tests` and `alembic`, mypy `--strict` on 139 source files, `eslint .`, `tsc -b`; 2026-10-28, gate of the AI model settings: ruff on 200 files, mypy `--strict` on 103 files, `eslint .`, tsc of `tsconfig.app.json` and `tsconfig.node.json`; 2026-10-27: ruff on 198 files, mypy `--strict` on 103 files, ESLint, tsc); the frontend production build succeeds (CI, 2026-10-26) |
| Security scanners | bandit `-ll -ii`, pip-audit | – | bandit: no findings; pip-audit: no known vulnerabilities (both again in CI on 2026-10-26) |
| Sample documents | pytest (`samples/source/tests`) | 59 test functions, **97 tests** collected (39 for the Hungarian set, 58 for the Indian set and the OCR proof pages) | **97 passed** (2026-12-11, after the fourth OCR proof page of OB-33, on Windows, `VERDICTUM_SAMPLES_STRICT=1`). **94 passed** (2026-10-27, final gate after the fixes of the UI test campaign and at the phase 4 close-out, with the generator tooling, on Windows, `VERDICTUM_SAMPLES_STRICT=1`; on 2026-10-20 also in a Linux `python:3.12-slim-bookworm` container); also runs in CI's `samples` job ([§8](#8-sample-document-tests)) |
| Language smoke test against a running stack | `deploy/scripts/smoke_languages.py` ([§9](#9-how-to-run-the-tests)) | Upload, OCR, labels, warnings, change of language, search and tenant isolation over the API | **52 passed, 0 failed** against the seeded local Docker stack (2026-10-27, phase 4); 37 further read-only API checks of an ad-hoc script (not part of the repository) also passed. Not in CI |
| Browser (screenshots) | Playwright, Chromium (`frontend/e2e/screenshots.spec.ts`; `screenshots-in.spec.ts` for the Indian demo firm, written in phase 3 and first run in phase 4) | **26 tests** in the Hungarian firm's spec (one per screenshot; a Hungarian run skips the English-only shots 23 to 26: the language menu and switching between accounts), 13 in the Indian firm's | English set: **3 passed** for the shots of switching between accounts (24 to 26, added 2026-11-04, `--only 24,25,26` against a freshly seeded local development stack); **23 passed** against a freshly seeded local Docker stack (2026-10-27, after the fixes of the UI test campaign; first captured on 2026-10-19). The Hungarian set was captured on 2026-10-19, before the language dropdown (22 passed), and is kept as published. Indian set: **13 passed** in English, **3** each in Hindi and Marathi (2026-10-27, the same stack). Not in CI. Since 2026-11-04 the screenshot specs are the Playwright project `screenshots` (`default: false`; the `screenshots*` npm scripts select it). The functional journeys are the next row |
| Browser (functional journeys) | Playwright with axe-core (`@axe-core/playwright` 4.14), Chromium (`frontend/e2e/functional/`, project `functional`, `npm run e2e`); Firefox and WebKit by hand (`npm run e2e:browsers`); [§6.1](#61-functional-browser-journeys-playwright) | **53 tests** in 20 files: 51 journeys, the two phone journeys at two sizes (journey 51 added on 2026-11-16, journey 52 on 2026-12-11) | See [§6.1](#61-functional-browser-journeys-playwright). In CI weekly and by hand since 2026-11-05, and on every pull request that changes code since 2026-11-17, in Chromium (workflow *Browser journeys*, [§10](#10-ci-pipeline)) |
| Browser (screenshot baselines) | Playwright, Chromium (`frontend/e2e/visual/`, project `visual`, `npm run e2e:visual`; since 2026-11-12, FU-26); [§6.2](#62-screenshot-baselines-of-key-screens-playwright-visual) | **5 tests** in 1 file: the sign-in page (light and dark), the dashboard, the source drawer and the draft editor, each compared with its baseline (`win32` and `linux` committed) | **5 passed** twice in a row on the local development stack, and twice more after a fresh reseed (2026-11-12); a deliberate CSS change failed them with a diff image. By hand, and since 2026-11-13 in CI before the journeys (workflow *Browser journeys*, Linux baselines written on its runner): 5 passed in the run that wrote them and in a full run on another runner, and the brand navy one shade lighter failed four of them with diff images in the artifact ([§10](#10-ci-pipeline)) |
| Browser check of the AI model settings | Playwright, Chromium, a scratch script (not in the repository) against the seeded Docker stack | The admin card and its audit entries, a lawyer's access, the budget refusal of every AI action, the Hungarian UI | **All checks passed** (2026-10-28, gate of the AI model settings). The stack migrated to `0004` and was seeded; in Chromium the admin of the Indian demo firm changed Q&A to Sonnet 5.5 with effort Medium and Revise with AI to Haiku 5.5 with effort Low in the card *AI model and effort per feature* (one audit entry per feature with the previous and new model and effort, readable in English and Hindi), the lawyer of the firm had no administration menu, got 403 from `/api/admin/ai-settings` and could still ask questions, and with the budget at 0 or below the month's spend Q&A, an analysis step, a new draft and a revision were refused with 402 `ai_budget_exceeded` while viewing documents, search, manual edits and the Word export kept working; the Hungarian UI showed the card in Hungarian. Not in CI |

Prose elsewhere in the documentation rounds these numbers or quotes an earlier run; the exact current counts are
the ones in this table.

## 2. Strategy and test pyramid

Verdictum handles privileged client documents, so the testing strategy puts **security and tenant isolation
first**, then **grounded AI output**, then functional correctness. Every AI-dependent test runs **offline**:
either with the deterministic demo provider or with fake SDK clients that assert the exact request shape. No test
calls the real Claude API.

```mermaid
flowchart TB
    E2E["Browser - Playwright<br/>51 functional journeys (CI: code pull requests, weekly) and the screenshot specs"]
    SMOKE["Container smoke test - CI docker job<br/>production-mode stack behind Caddy"]
    PG["PostgreSQL integration - 56 postgres-marked tests<br/>RLS, roles, grants, migrations, FTS"]
    API["API and job integration - pytest + TestClient<br/>real database per test, permission matrices"]
    UNIT["Unit tests - pytest and Vitest<br/>parsing, verification, crypto, utils, components"]
    STATIC["Static analysis - ruff, mypy strict, bandit, ESLint, tsc<br/>pip-audit, npm audit, Trivy"]
    E2E --- SMOKE --- PG --- API --- UNIT --- STATIC
```

Principles used throughout the suites:

- **Real database, no mocks of the data layer.** Each backend test gets a fresh SQLite database (or a reset
  PostgreSQL schema). API tests go through the real FastAPI app with `TestClient`, including middleware, CSRF
  and rate limiting.
- **Permission matrices.** For the routers that serve case data (cases, documents, analysis, drafts) and for
  every `/api/admin` endpoint, tests assert the outcome for each firm role and case role, for non-members and
  for another firm (404, never a hint that the object exists).
- **Negative paths are first-class:** malformed and hostile uploads, prompt-injection attempts in documents,
  fabricated quotes, expired sessions, replayed MFA codes, CSV/DOCX injection.
- **Deterministic time.** `frozen_time` freezes `verdictum.timeutils.utcnow()` for expiry, lockout and budget
  month tests.
- **Frontend tests render real components** with providers and a fetch mock; they assert on what the user sees
  (in Hungarian: `src/test/setup.ts` switches every test to `hu`, although the app itself defaults to English)
  and on what is sent to the API.

## 3. Backend test suite

### 3.1 How the tests are built

`backend/tests/conftest.py` provides function-scoped fixtures:

| Fixture | What it gives |
|---|---|
| `settings` / `make_settings(**overrides)` | Isolated `Settings`: env `test`, a fresh SQLite file in `tmp_path` (or `VERDICTUM_TEST_DATABASE_URL`), a fixed test master key, temporary storage, rate limiting **on**, demo LLM provider, OCR **off**, origin `http://localhost:5173` |
| `app` | `create_app(settings)` |
| `db` | A SQLAlchemy session on the app's engine |
| `client` / `make_client()` | `ApiClient`, a `TestClient` that behaves like the SPA: correct `Origin`, and the `vd_csrf` cookie copied into `X-CSRF-Token` on unsafe methods (can be switched off to test CSRF failures). `make_client` gives independent cookie jars for multi-user tests |
| `frozen_time` | Freezes the application clock; `frozen_time.advance(minutes=31)` |

An autouse fixture removes every `VERDICTUM_*` variable (except `VERDICTUM_TEST_DATABASE_URL`) and
`ANTHROPIC_API_KEY` from the environment, so developer settings never leak into tests.

`backend/tests/factories.py` creates firms, users (with MFA), cases, documents with pages and chunks, and
invitations, and provides `login`, `login_with_mfa`, `totp_code` and `run_jobs` (runs due background jobs
synchronously). `backend/tests/fixtures/ingestion/` holds copies of two sample documents (the contract PDF and
the handover DOCX from `samples/`) plus `builders.py`, which generates PDFs, DOCX files and ZIP archives,
including hostile and edge-case ones, in memory at test time (reportlab, Pillow, python-docx).

### 3.2 What each area covers

Counts are collected test items (parametrized cases count individually),
recounted on 2026-12-11 after the Marathi OCR cross-check of OB-33 (the new module `test_ocr_cross_check`, the fourth
OCR proof page in `test_ingestion_extract` and `test_ocr_selftest`, the setting in `test_config`, a scanned Marathi
page in `test_ingestion_pipeline`), before that the same day after the DRT court papers, the filing copy and the PDF
export (the new modules
`test_advocate_profile`, `test_in_drt_templates`, `test_docx_filing`, `test_pdf_export` and `test_drafts_export_api`,
migration `0012` in `test_migrations`, `pdf_export` of `/api/meta` in `test_users_api`, the DRT categories and templates
in the India content tests), before that on 2026-11-17 after OB-27, FU-50 and FU-51 (the new modules `test_email_register` and
`test_admin_hearing_reminders`, migrations `0010` and `0011` in `test_migrations`, new tests in the hearing, feed,
reminder, seed, account, CLI and configuration modules), before that on 2026-11-16 after the follow-ups FU-34 to
FU-48 (the new modules `test_docx_export_results`,
`test_search_all`, `test_cases_list_sort`, `test_page_search_marks`, `test_admin_usage_export`,
`test_admin_user_email` and `test_hearing_feed`, new tests in many others), before that on 2026-11-16 after the
hearing diary of the India profile (pull request #68: the new modules
`test_hearings_api`, `test_hearing_reminders` and `test_ics`, migration `0007` in `test_migrations`, the reminder
settings in `test_config`, a hearing per firm and the reminder pass in `test_postgres_rls`, the Indian seed in
`test_seed`), before that on 2026-11-13 after the follow-ups FU-25 to FU-32 (new tests in `test_templates_api`, `test_drafts_api`, `test_cli_worker`, `test_postgres_rls`, `test_ai_demo`, `test_users_api` and `test_ingestion_pipeline`), before that on 2026-11-03 after batch drafting (FU-8 and FU-20: the new modules `test_ai_batch_provider`, `test_drafts_batch`
and `test_draft_emails`, and new tests in `test_jobs`, `test_config`, `test_migrations`, `test_ai_context`,
`test_admin_ai_settings`, `test_admin_usage` and `test_users_api`), before that on 2026-11-02 after the job lock
heartbeat (FU-17 to FU-19; the new module `test_postgres_job_heartbeat`), before that the same day after the AI cost
follow-ups and the code structure follow-ups (FU-4 to FU-16; the new module `test_ai_context_budget`), before that
the same day after the AI budget notices and alerts (`test_ai_available`, `test_budget_alerts`,
`test_postgres_budget_alerts`, the SMTP settings in `test_config`, migration `0005` in `test_migrations`), before
that on 2026-10-28 after the AI
model changes of that day (the corrected prices in `test_ai_pricing`, the provider's per-model requests, the
separate efforts in `test_config`, the firm's model and effort per feature in the new `test_admin_ai_settings` and
the analysis, Q&A, drafting and ingestion tests, the 1-hour Q&A cache, migration `0004`), before that the same day
after the rupee amounts (the rate setting in `test_config` and `/api/meta` in `test_users_api`) and before that
on 2026-10-27 after the fixes of the UI test campaign (sign-out and CSRF repair, rate-limit codes, MFA-pending
sign-ins, search prefix match and stopword report, Hungarian demo answers to English questions, the language of the
India demo analyses, drafting notes and flags).

| Area | Test modules | Tests | Highlights |
|---|---|---|---|
| Core and infrastructure | `test_core`, `test_config`, `test_middleware`, `test_deps`, `test_cli_worker`, `test_jobs`, `test_migrations`, `test_worker_ocr_packs`, `test_ocr_selftest` | 273 | Clock, JSON logging, DB types, tenant context; settings parsing and production startup checks; security headers, request ids, body limits (also chunked), error envelope, generic 500; authorization helpers; bootstrap CLI and worker; job queue (claim, retry with backoff, permanent failure, stale locks, limiting work to given firms, the lock heartbeat during one long step, a run that lost its job leaving it to the run that took it over); migration parity with the ORM and complete downgrade; the OCR self-test (`python -m verdictum.ocr_selftest`: its gates, manifest checks, isolation from the database and `.env`, `--tessdata-dir`) |
| Authentication and security primitives | `test_auth_login`, `test_sessions_csrf`, `test_mfa`, `test_passwords`, `test_crypto`, `test_storage`, `test_audit`, `test_invitations`, `test_account`, `test_switch_account` | 200 | Login, lockout, enumeration resistance; session expiry, rotation, revocation; several accounts in one browser (adding up to three, the limit checked before the password, listing, switching, sign-out that hands over to the next account, sign-out of all, the tampered `vd_accounts` cookie, the stale-tab guard `409 account_changed`, kept alive by use); CSRF and Origin check, and the CSRF cookie re-issued by `GET /api/auth/me` when it is missing or damaged; TOTP replay and recovery codes; a password alone of an MFA user audited as `auth.login.mfa_pending`, not as a sign-in; the neutral `rate_limited` of the signed-in account limits (password change, MFA setup, enable, disable); password policy; AES-GCM format, AAD binding, rotation; storage path traversal; audit redaction; invitation lifecycle |
| Cases, hearings, users, taxonomy | `test_cases_api`, `test_cases_list_sort`, `test_hearings_api`, `test_hearing_reminders`, `test_ics`, `test_hearing_feed`, `test_users_api`, `test_taxonomy_service`, `test_advocate_profile` | 204 | Case CRUD and membership with the permission matrix; the court details and the hearing diary of the India profile (404 elsewhere, members read, editors write, the calendar of one's own cases, `.ics` files with escaping and folding, the reminder pass and its e-mails); the case language (an India-profile case takes any of the profile's output languages; changes are audited); the case list's sort (empty values last, the firm's category order, the next hearing in India-profile firms only) and its case type and stage filters; directory, taxonomy and meta endpoints; the private calendar subscription link (token hash only, revocation, the public feed); each advocate's own details for court papers (lengths, blanks, audit only on a change, India firms) and their print in a draft |
| Documents, ingestion, search | `test_documents_api`, `test_page_search_marks`, `test_ingestion_validate`, `test_ingestion_extract`, `test_ingestion_normalize`, `test_ingestion_chunking`, `test_ingestion_pipeline`, `test_ocr_cross_check`, `test_search_service`, `test_search_all`, `test_postgres_document_language` | 486 | Upload validation (magic bytes, macros, ZIP bombs, encrypted PDFs, remote templates), the document language at upload (default from the case, then the firm; 422 `validation_error` with the field code `invalid_language` outside the profile) and its change with `PATCH /api/documents/{id}` (re-processing, 409 while processing, the upload rate limit, audit, a race on PostgreSQL), PDF/DOCX extraction, Tesseract models and page labels per document language, `language_mismatch` and `ocr_language_unavailable`, OCR with mocked Tesseract and the vision fallback (the danda restored in Hindi Tesseract text only; table rows, vision text and text layers, also a Hindi one, kept as read), the Marathi cross-check of OB-33 (only a ब that the `mar_best` reading has as व becomes व, never the reverse; a missing model skipped and logged once), suspect Devanagari text layers (Shree-Lipi layers of real Hindi and Marathi sentences, also with English lines, and Kruti Dev layers re-read with Tesseract only; exact layers with abbreviations, tabular English annexures, accented Latin-1 text, an English file list with URLs and Windows paths and every sample text layer are not suspect; the fixture encoder holds only the codes the fixtures use), Hungarian-aware normalisation and chunking with exact offsets, the ingest job end to end, search per content language with snippets (a Devanagari-digit query finds the number in both digit forms in every language and excludes both forms; queries without one keep a recorded golden statement and result set; on PostgreSQL Hungarian and English words also match by stem prefix, as on SQLite: inflected forms the Snowball stemmer cuts short, phrases across hyphenated words, later groups of hyphenated numbers; highlights by Snowball lexeme; stopwords reported as `ignored_words`), and the search across one's cases (member cases only, also for an administrator; each hit as in its own case's search) |
| AI layer | `test_ai_provider`, `test_ai_anthropic_provider`, `test_ai_context`, `test_ai_context_budget`, `test_ai_prompts`, `test_ai_schemas`, `test_ai_verification`, `test_ai_pricing`, `test_ai_usage`, `test_ai_available`, `test_budget_alerts`, `test_ai_demo`, `test_ai_batch_provider` | 606 | Provider selection and error hierarchy; Claude/Bedrock request shapes, stop reasons and error mapping with fake clients; passage selection and the injection-proof bundle; prompt files and safe rendering; output schemas; quote verification and fabrication guards; pricing; usage and budget gate; the `firm.ai_available` flag of `/api/auth/me` (every role and sign-in path, no amounts, follows the budget, 402 kept; added 2026-10-30); the AI budget alerts in `test_budget_alerts` (one alert, audit entry and e-mail job per threshold and month; the e-mail per active administrator in each one's language with the interface's money format, through a fake `smtplib`; retries without duplicates; nothing private in logs; added 2026-11-02); demo provider |
| Analysis and Q&A | `test_analysis_api`, `test_analysis_job`, `test_demo_analysis`, `test_qa_api`, `test_qa_citations`, `test_demo_qa`, `test_demo_sample_fixtures`, `test_demo_sample_fixtures_in` | 206 | Analysis permissions, budget, rate limit, in-progress guard; the `analysis.run` job with grounding; Q&A with resolved citations; demo fixtures checked against the real `samples/` and `samples/in/` documents; the India demo heuristics and answers in English, Hindi and Marathi (the demo analyses of a Hindi or Marathi case stay English, and the README and `workflows.md` must say so); the English example questions of the interface answered from the Hungarian sample case (demo glossary); golden snapshots of the Hungarian demo outputs (`tests/golden/`) |
| Templates, drafting, export | `test_templates_api`, `test_templates_render`, `test_drafts_api`, `test_drafts_jobs`, `test_drafts_demo`, `test_drafts_lifecycle`, `test_docx_export`, `test_docx_export_results`, `test_drafts_batch`, `test_draft_emails`, `test_docx_filing`, `test_pdf_export`, `test_drafts_export_api` | 378 | Template CRUD (*Mark as reviewed* drops the starter notice); placeholder rendering and injection safety, with an empty case field named in the template language; the default template library; draft permission matrix, optimistic concurrency, flags set and cleared by hand or by a filled-in marker, and status transitions; generation and revision jobs with retries and resume; page labels of the India demo drafts in the draft language; a full lifecycle (create → v1 → edit v2 → revise v3 → DOCX); DOCX layout, review comments as sentences and untrusted-text handling; the Word export of analysis runs and of questions and answers; the filing copy (court layout, numbering, cause title, docket, no AI notice, red markers), the PDF conversion through LibreOffice (command, environment, template profile, timeout, slots, the Windows path limit, one real conversion) and the export routes (modes, roles, audit, file names) |
| Administration | `test_admin_access`, `test_admin_users`, `test_admin_invitations`, `test_admin_settings`, `test_admin_usage`, `test_admin_audit`, `test_admin_usage_export`, `test_admin_user_email`, `test_admin_jobs`, `test_admin_taxonomy`, `test_admin_ai_settings`, `test_admin_hearing_reminders` | 414 | Every `/api/admin` endpoint admin-only and firm-scoped (69 tests); last-admin protection, MFA reset, unlock; invitations; settings and budget; the legal profile switch (missing defaults installed, a disallowed default language moved, AI vision switched off for India unless the same request sets it, and never switched on) and *Install missing defaults* (idempotent, audited); exact usage aggregation; audit filters and injection-safe CSV; job retry with domain reset; taxonomy; the firm's AI model and effort per feature (admin-only, firm-isolated, validated, audited with the previous and new values, absent from every non-admin response); the AI usage CSV export; an administrator's change of a user's e-mail address; the firm's hearing reminder times (India profile only, admins only, bounds, audit) |
| PostgreSQL Row-Level Security | `test_postgres_rls`, `test_postgres_budget_alerts`, `test_postgres_job_heartbeat`, `test_postgres_switch_account` | 61 | Isolation, fail-closed without a tenant, cross-tenant write rejection, append-only audit, the `after_begin` hook, an API + worker flow, the job lock heartbeat and switching between accounts of two firms as the real application role ([§5](#5-postgresql-tests)) |
| Demo seed | `test_seed` | 41 | The full demo data contract (firms, users with the MFA account, invitation, categories, templates, cases, documents, analyses with guidance ranking, questions, drafts v1–v3); the illustrative history (working days, real audit times, usage rows labelled in English, no Hungarian model label) and `--no-history`; isolation of the seeded firms through the API; the Indian demo firm (legal profile `in`, its sample case in English, Hindi and Marathi), add-on mode, `--only` and the per-set completion markers; `--skip-ai`, idempotency and interrupted runs; other firms' jobs never run; no AI content and no API calls with another provider; production refused without explicit opt-in and an own password (also with a missing `VERDICTUM_ENV` on PostgreSQL, and without the production configuration checks), which is never printed; the localhost rule for the public password; `--password-stdin`; password policy; configuration and validation errors without secrets; tampered sample files refused before the database opens; existing accounts (users and the invitation) never taken over; `--timeout` bounds; `.example` addresses |
| Languages and India content | `test_languages`, `test_text_scripts`, `test_text_lexicon`, `test_search_language_field`, `test_factories_languages`, `test_legal_content_in`, `test_ai_schema_overrides_in`, `test_legal_profiles`, `test_postgres_profiles`, `test_email_register`, `test_in_drt_templates` | 472 | The language registry and profiles (Tesseract and page-label maps, output languages, missing markers); Unicode script detection, invisible code points, search folding of Devanagari digits and nukta (the same as the SQL `translate()` of migration `0002`), the Devanagari fragmentation score on real Hindi, Marathi and English prose; the danda restored in Hindi OCR text (`restore_ocr_danda`; lines that look like table rows left as read); word lists; the `language` field of search hits; the language arguments of the test factories; the India taxonomy and starter templates rendered with real English, Hindi and Marathi case data (Marathi sentences end with the full stop, Hindi ones with the danda); India schema-description overrides that leave no Hungarian wording; the formal address (आप, आपण) of the Hindi and Marathi e-mails; the 16 DRT templates (sections, fixed texts, placeholders, case types and stages) |
| **Total** | 101 modules | **3,341** | |

`test_admin_support.py`, `test_drafts_helpers.py` and `test_job_lock_helpers.py` contain shared helpers only.

Added on 2026-12-11 and not yet in the counts above: `test_in_drt_templates` (the sixteen DRT starter templates, their
categories and placeholders, each drafted end to end with the demo provider), `test_advocate_profile` (the advocate's
details for court papers and their placeholders), `test_docx_filing` (the filing copy: page set-up, the parts it
leaves out, red markers, cause title, layouts by section key, numbering, docket, list of dates, file names),
`test_pdf_export` (the LibreOffice conversion, [§3.4](#34-the-real-libreoffice-test-of-the-pdf-export)) and
`test_drafts_export_api` (both export routes: modes, roles and tenancy, `503 pdf_unavailable` and `pdf_failed`, the
`pdf-export` rate limit, the audit details, a Hungarian firm's review copy unchanged).

### 3.3 Real-Tesseract tests and the OCR proof

Most OCR tests use a fake Tesseract that returns fixed words and confidences. Eight tests read real pages with a
real Tesseract binary and skip themselves when it, or a model they need, is missing:

| Test | Models | What it proves |
|---|---|---|
| `test_ingestion_extract.py::test_real_tesseract_reads_the_scanned_invoice` | `hun` and `eng` (those installed) | The Hungarian sample scan `samples/03_vegszamla_szkennelt.pdf` is read by OCR and contains the invoice number `EM-2026/0147` |
| `test_ingestion_extract.py::test_real_tesseract_reads_devanagari_scans` (4: `hi_clean`, `mr_clean`, `mr_degraded`, `mr_inkspread`) | `hin`, `mar`; `mar_best` for `mr_inkspread` | Each OCR proof page, read with the production threshold (and the Marathi cross-check, [OB-33](open-bugs.md#ob-33-marathi-ocr-reads-the-letter-va-as-ba-on-photocopied-scans)), passes the same gates as in the self-test (below) and gets no `ocr_low_confidence` warning |
| `test_ingestion_extract.py::test_real_tesseract_rereads_the_fragmented_marathi_layer` | `mar` | The Chrome-printed Marathi PDF whose PDFium text layer is fragmented is re-read by Tesseract (`mar+eng`, never vision) at the production threshold: fragmentation at most 0.2, gate CER at most 0.05, at least two source sentences verbatim |
| `test_ingestion_extract.py::test_real_tesseract_rereads_a_shree_lipi_layer` | `mar` | A Marathi page whose text layer holds Shree-Lipi glyph codes: the Tesseract text replaces the layer without warnings, is mostly Devanagari, has no legacy codes left and a gate CER of at most 0.05 (measured in the api image: confidence 93.8, gate CER 0.0031) |
| `test_ocr_selftest.py::test_real_tesseract_passes_the_self_test` | `hun`, `eng`, `hin`, `mar`; `mar_best` for all four pages | `python -m verdictum.ocr_selftest --fixtures samples/ocr-smoke` passes every gate of the committed manifest: all four pages where `mar_best` is installed; without it the three older pages, with the cross-check off |

They are skipped on a development machine without Tesseract (the Tesseract-only skips of [§1](#1-summary)) and in
the `backend-postgres` CI job. They run in the CI `backend` job, which installs Tesseract with `hun`, `eng`, `hin` and
`mar` but not yet `mar_best` ([FU-66](follow-ups.md#fu-66-the-marathi-cross-check-model-and-the-journey-count-in-ci)):
there `mr_inkspread` is skipped and `test_real_tesseract_passes_the_self_test` reads the three older pages with the
cross-check off, while the `docker` job's self-test reads all four pages in the api image. They passed inside the api
image (the 373-test row of [§1](#1-summary)). For `hin` the job installs, like the api image, the `tessdata_best`
`script/Devanagari` model (commit
`e12c65a9`, SHA-256 `7ffe34c3…`, checked with `sha256sum -c`) over the file of Ubuntu's `tesseract-ocr-hin` package,
because the `hin` models read the cheque number of `hi_clean` wrongly
([OB-1](open-bugs.md#ob-1-hindi-ocr-proof-page-misreads-the-cheque-number), fixed on 2026-11-03).

**The proof pages.** `samples/ocr-smoke/` holds four fictional, image-only A4 pages of 15 lines each
([samples/ocr-smoke/README.md](../samples/ocr-smoke/README.md)). Three are from a cheque-dishonour matter:
`hi_clean.pdf` (Hindi) and `mr_clean.pdf` (Marathi) as clean 300 DPI scans, and `mr_degraded.pdf`, the Marathi text at
200 DPI with more skew, blur, noise and JPEG artefacts. The fourth, `mr_inkspread.pdf` (2026-12-11,
[OB-33](open-bugs.md#ob-33-marathi-ocr-reads-the-letter-va-as-ba-on-photocopied-scans)), is a hearing summary of a
fictional recovery case full of व, set in 12 pt and scanned at 200 DPI with the strokes spread by 2 pixels, like a
photocopy of a photocopy: the Debian `mar` model reads some of its व as ब, and the Marathi cross-check corrects them.
Each page has a ground-truth file written from the NFC source strings that were rendered, never from a PDF text layer.
`manifest.json` lists the content language, the hash and size, the tokens to look for (`must_contain`) and the gates of
each page.

**How a page is judged** (`backend/verdictum/ocr_selftest.py`; the pytest above applies the same rules):

- The character error rate (CER) is the Levenshtein distance divided by the length of the ground truth.
- The **gate CER** compares both texts after the ingestion normalisation (`normalize_text`), the folding of quote
  verification (`fold_match`: every digit to Latin, the nukta and chandrabindu folded) and with whitespace runs
  collapsed. A Devanagari digit read as the same Latin digit is therefore no error; search and the quote check treat
  them as equal too. The **raw CER** is the same without `fold_match` and is printed for information only.
- **Sanity gates, always:** the models of the allow-list are installed, and `mar_best` while the Marathi
  cross-check is on (`VERDICTUM_OCR_CROSS_CHECK`, read from the environment like the allow-list; a Marathi page is
  then read as ingestion reads it, with the second reading); each file matches the hash and size in the manifest;
  the page was read by Tesseract with a numeric confidence; a Hindi or Marathi page has at least 200 letters, at
  least 60 % of them Devanagari (a page read as Latin gibberish fails here).
- **Threshold gates, where the manifest sets them** (`--report-only` ignores them): the gate CER is at most
  `max_cer`, and every `must_contain` token is found when `enforce_must_contain` is true.
- **Phase 1 and phase 2 of the manifest.** In phase 1 (what the generator writes) the clean pages carry the
  product owner's 5 % target (`target_cer` 0.05) but no `max_cer`, and no token is enforced, so only the sanity
  gates apply. Phase 2 sets the gates from one measurement in the built api image: for each clean page
  `max_cer = min(0.05, ceil((gate CER + 0.02) × 100) / 100)`, and `enforce_must_contain` is true only when every
  token was found. The degraded page stays report-only (`max_cer` null); `mr_inkspread` got its gates by the same rule
  on 2026-12-11. A clean page above 0.05 would have meant one better fixture and then a question to the product owner;
  neither was needed. Since 2026-12-11 the generator keeps the gates of a page whose bytes did not change and writes
  the phase-1 values only for a new or changed page.

**Measured numbers.** In the api image (Tesseract 5.3.0, Leptonica 1.82.0), in a container with a read-only root,
no network and no capabilities. The Marathi pages were measured on 2026-10-27 with the Debian "fast" `mar` model
`1:4.1.0-2` (7 runs per page, identical). The Hindi page was measured again on 2026-11-03 with the
`tessdata_best` `script/Devanagari` model that the image uses as `hin` since then (3 runs, identical; the Marathi
numbers were unchanged in that run). `mr_inkspread` was measured on 2026-12-11 with the Marathi cross-check (two gated
runs, identical; the three older pages read as before, with and without the cross-check).

| Page | Models | Gate CER | Raw CER | Confidence | Letters (Devanagari share) | `max_cer` | Tokens enforced |
|---|---|---:|---:|---:|---|---|---|
| `hi_clean.pdf` | `hin+eng` (`hin`: `tessdata_best` `script/Devanagari`) | 0.0058 | 0.0058 | 94.2 | 324 (0.849) | 0.03 | Yes, since 2026-11-03. With the Debian `hin` model (gate CER 0.0058, confidence 91.8) the page read the cheque number `004512` as `004542` (also `138` as `738` and `₹` as `F`), so the tokens were not enforced; [OB-1](open-bugs.md#ob-1-hindi-ocr-proof-page-misreads-the-cheque-number), fixed |
| `mr_clean.pdf` | `mar+eng` | 0.0015 | 0.0015 | 94.2 | 315 (0.86) | 0.03 | Yes |
| `mr_degraded.pdf` | `mar+eng` | 0.0061 | 0.0061 | 92.7 | 316 (0.861) | none (report only) | No |
| `mr_inkspread.pdf` | `mar+eng`, cross-check `mar_best+eng` | 0.0153 (0.0209 without the cross-check) | 0.0153 | 89.4 | 362 (0.967) | 0.04 | Yes; without the cross-check पावती, वाहनाची and सुनावणीचे are missing (read with ब) |

- That is 0.58 %, 0.15 %, 0.61 % and 1.53 % against the 5 % target. The rule gives `max_cer` 0.03 for both clean
  pages: 0.0058 + 0.02 = 0.0258 and 0.0015 + 0.02 = 0.0215, both rounded up to the next hundredth; and 0.04 for
  `mr_inkspread` (0.0153 + 0.02 = 0.0353).
- Without `--report-only`, the self-test exits 0 with "all gates passed (4 fixtures)" in the image locally and in
  CI. `test_ocr_selftest.py::test_the_committed_phase_2_manifest_gates_on_the_measured_thresholds` pins the
  committed values.
- Other pages read in the same image: the Indian demo memo `samples/in/03_cheque_return_memo_scanned.pdf`
  (`mar+eng`) at confidence 91.9, CER 0.0074 against its ground truth, label `पृष्ठ 1`, no warning; the Hungarian
  invoice scan at 89.6, label `1. oldal`, no warning.

**The Hindi and Marathi confidence threshold: 83.** Tesseract's mean word confidence decides the warning
`ocr_low_confidence` and, where AI vision OCR is on, a re-read by Claude vision. `LOW_CONFIDENCE_THRESHOLDS` in
`backend/verdictum/languages.py` is 60 for Hungarian and English and **83 for Hindi and Marathi**; the product
owner confirmed the 83 on 2026-10-27.

- The design's rule was: the degraded page below the threshold, the clean pages above it. But the degraded page is
  read within the 5 % target at 92.7, between the clean pages (91.8 and 94.2 with the Debian models of then), so no
  threshold puts it below without also flagging the clean Hindi page and the demo memo (91.9).
- The threshold was therefore calibrated on further degraded renders of `hi_clean` and `mr_clean`: 22 settings
  (75-200 DPI, rotation 1.2-2.5°, blur 0.8-1.5, grain σ 7-18, JPEG quality 25-55) × 2 pages × 5 seeded noise draws
  = **220 readings**, each read the way ingestion reads a scan. 152 were within the 5 % target, 68 worse.
- The mean confidence does not separate the two groups: they overlap between 83.4 (the lowest reading within 5 %)
  and 88.4 (the highest worse one).
- At 83 no reading within 5 % is flagged and 60 of the 68 worse ones are. The 8 missed (11.8 %) have a gate CER of
  0.0505-0.0979 at confidence 83.6-88.4. Other values (missed / wrongly flagged): 82 gives 12 / 0, 84 gives 7 / 2,
  85 gives 6 / 3, and from 89 on nothing is missed but 54 or more good readings are flagged. 83 has the fewest
  errors of the whole numbers 70 to 92.
- Mean confidence cannot see a missing line: 23 of the 220 readings lost at least one of the 15 lines, and the
  worst miss at 83 (gate CER 0.0979) scored 87.2 with one line dropped.
- The proof and demo pages stay well above 83: the demo memo by 8.9 points, `mr_degraded` by 9.7, `mr_clean` by
  11.2 and `hi_clean` by 11.2 (8.8 with the Debian `hin` model of the sweep).
- The sweep used the Debian `hin` model. With the Devanagari model that reads Hindi since 2026-11-03, a small sample
  (16 further degraded renders of `hi_clean`, below) was still separated at 83: no reading within 5 % below 92.4,
  all 4 worse ones at 82.1 or below. It is not a new calibration.
- The sweep script is not part of the repository; its settings and results are recorded here and in the comment
  above `LOW_CONFIDENCE_THRESHOLDS`.

The same per-language value gates two more things:

- **Replacing a suspect text layer.** A Tesseract re-read of a broken Hindi or Marathi text layer (fragmented,
  Shree-Lipi or Kruti Dev) replaces the layer only at or above the threshold. At 83, a re-read at 60-82.9 keeps the
  layer with `text_layer_suspect` (at 60 it would have replaced it). The measured re-reads are well above: the
  fragmented Marathi fixture at 93.9, the Shree-Lipi fixture at 93.8.
  `test_ingestion_extract.py::test_the_production_threshold_gates_replacing_a_suspect_layer` pins it with a fake
  Tesseract (75 and 82.9 keep the layer, 83.0 replaces it), and the two real re-read tests use the production
  threshold.
- **The warning and the page badge.** The viewer's page badge uses the same per-language thresholds
  (`LOW_CONFIDENCE_THRESHOLDS` in `frontend/src/features/documents/documentUtils.ts`), so a Hindi or Marathi page
  read below 83 gets the document warning `ocr_low_confidence` and an orange page badge.
  `test_ocr_selftest.py::test_the_record_shows_the_calibrated_low_confidence_threshold` pins the warning at 82.9
  and none at 83.0; `documentUtils.test.ts` reads `languages.py` and keeps the frontend thresholds equal to it.

**`tessdata_best` compared.** `python -m verdictum.ocr_selftest --tessdata-dir DIR` read the proof pages a second
time with the larger `tessdata_best` models (`hin`, `mar` and `eng` of tesseract-ocr/tessdata_best, commit
`e12c65a9`):

| Page | Gate CER, Debian fast models | Gate CER, `tessdata_best` |
|---|---:|---:|
| `hi_clean.pdf` | 0.0058 | 0.0102 |
| `mr_clean.pdf` | 0.0015 | 0.0031 |
| `mr_degraded.pdf` | 0.0061 | 0.0046 |

- Worse on both clean pages, and better on the degraded page by only 0.15 percentage points (0.61 % → 0.46 %; the
  design asked for at least 2).
- On 44 further degraded renders read with both: `tessdata_best` had the lower CER 6 times, the higher 34 times and
  the same 4 times; mean CER +0.0132.
- 1.3 to 1.6 times slower per page (mean over the 44 renders: 3.93 s against 2.51 s).
- About 33 MB larger (33,379,763 bytes for `hin`, `mar` and `eng`; 22,092,250 for `hin` and `mar` alone).
- Decision: the image keeps the Debian fast models.

**The Hindi model compared (2026-11-03, [OB-1](open-bugs.md#ob-1-hindi-ocr-proof-page-misreads-the-cheque-number)).**
Every `hin` model read the cheque number of `hi_clean` wrongly, so the candidates were read with `--report-only
--tessdata-dir` in the api image (Tesseract 5.3.0; read-only container without network), each in a copy of the
image's tessdata with only `hin.traineddata` replaced. A `script/Devanagari` model saved as `hin.traineddata` reads
exactly as `script/Devanagari+eng` (same text and confidence on `hi_clean` and `mr_clean`). Every run was
identical.

| Model as `hin` | Line 3 (`004512`) | Line 14 (`138`) | `₹` read (of 2) | Gate CER | Confidence | Size |
|---|---|---|---:|---:|---:|---:|
| Debian "fast" `hin` (= tessdata_fast 4.1.0) | `004542` | `738` | 1 | 0.0058 | 91.8 | 1,122,751 |
| `tessdata_best` `hin` | `00452` | `738` | 0 | 0.0073 | 91.7 | 11,895,564 |
| `tessdata_best` `hin` and `eng` | `004572` | `38` | 0 | 0.0102 | 91.3 | 11,895,564 + 15,400,601 |
| `tessdata` 4.0.0 `hin` | `00452` | `738` | 0 | 0.0073 | 91.1 | 1,651,010 |
| **`tessdata_best` `script/Devanagari`** | `004512` | `138` | 1 | 0.0058 | 94.2 | 28,561,664 |
| `tessdata_fast` `script/Devanagari` | `004512` | `138` | 0 | 0.0044 | 93.8 | 17,943,870 |

- Only the two script models read every token. On 16 further degraded renders of `hi_clean` (75-200 DPI, rotation
  1.2-2.5°, blur 0.8-1.5, grain σ 7-15, JPEG quality 30-55; 8 settings × 2 seeds) the Debian `hin` model read
  `004512` and `138` in none, both script models `004512` in all 16 and `138` in 15. The `tessdata_best` model had
  the lower gate CER than the Debian model in 11 of 16 (median 0.0037 against 0.0109), the `tessdata_fast` one the
  higher in 11 of 16.
- Time per Hindi page (median, models in memory, runs interleaved): about 1.1 to 1.2 times the Debian model for the
  `tessdata_best` script model, about 0.85 times for the `tessdata_fast` one.
- Used for Marathi as well, both script models read worse: `mr_clean` gate CER 0.0046 (`tessdata_best`) and 0.0153
  (`tessdata_fast`) against 0.0015, and no `₹` on either Marathi page.
- Decision (2026-11-03, under the product owner's instruction to decide from the measurement): Hindi uses the
  `tessdata_best` `script/Devanagari` model as `hin` in the image and in CI, pinned by commit and SHA-256 (+27.4 MB);
  Marathi, Hungarian and English keep the Debian models. `hi_clean`'s tokens are enforced since then.

**The Marathi cross-check (2026-12-11,
[OB-33](open-bugs.md#ob-33-marathi-ocr-reads-the-letter-va-as-ba-on-photocopied-scans)).** The Debian `mar` model reads
व as ब where the loop of व is filled in (spread ink of a photocopy or fax, a blurred scan of about 150 DPI). It was
measured locally on real Marathi court scans of a pilot user (15 pages, not in the repository; 159 lines of 5 pages
corrected by hand, the doubtful letters settled in a blind check by the product owner):

- Character error rate on the corrected lines: Surya 2.78 % (its weights' licence restricts commercial use; about 4
  minutes a page), Tesseract with the Debian `mar` model 3.02 %, `tessdata_best` `mar` 3.93 %, `tessdata_best`
  `script/Devanagari` 3.94 %, PaddleOCR-VL 4.06 % (about 4 minutes a page), PaddleOCR 4.5 to 5.0 %, EasyOCR 10.6 %,
  the local vision model qwen3.5:4b 13 %.
- The Debian model read 13 of the 152 व as ब. Taking व where the `tessdata_best` model reads व at the aligned place
  corrected 10 of them and changed none of the 88 real ब (CER 3.02 % → 2.91 %); a correction from Tesseract's
  Marathi word list turned real ब into व and was dropped. On all 15 pages the cross-check changed 0 to 12 letters a
  page. On the 7 pages not corrected by hand it changed 28 words, and in a blind check (both spellings next to the
  word's crop of the scan, in random order) the product owner judged the corrected spelling right in all 28.
- Time: about 3.3 s more per page on the laptop (Tesseract 5.4); in the api image 1.5 to 2.2 s more per Marathi proof
  page (`mr_clean` 1.84 → 4.04 s, `mr_degraded` 2.32 → 3.79 s, `mr_inkspread` 1.07 → 2.54 s). A page whose main
  reading has no ब is read once.
- Decision (the product owner's request,
  [USER_DECISIONS.md](design/indic/USER_DECISIONS.md#marathi-ocr-va-read-as-ba-2026-12-11)): the image adds the
  `tessdata_best` `mar` model as `mar_best` (+13.4 MB), and `VERDICTUM_OCR_CROSS_CHECK` (on by default) lets it decide ब
  against व on scanned Marathi pages; the main reading stays the Debian model. `backend/tests/test_ocr_cross_check.py`
  holds its unit tests, `mr_inkspread` and journey 52 its proof.

### 3.4 The real-LibreOffice test of the PDF export

The PDF export (since 2026-12-11) is tested with a fake `soffice` that records its command line and environment and
writes a small PDF (`test_pdf_export.py`: the command, the scrubbed environment, the template profile, the timeout
that kills the process tree, the per-process slots, the removal of every temporary directory). One test converts with
the real program: `test_pdf_export.py::test_real_conversion_is_an_a4_pdf_with_text` turns a fictional filing copy into
a PDF and checks, with `pypdfium2`, an A4 page with the expected text and a real list number, and that the only thing
left in the temporary folder is the template profile, which never saw the draft. The tests convert in a short
directory of their own in the system's temporary directory (`vpt-…`), not under pytest's `tmp_path`, whose path is too
deep for LibreOffice on Windows: since 2026-12-11 the export refuses a profile path longer than 130 characters there
(`WINDOWS_PROFILE_PATH_LIMIT`; LibreOffice crashes beyond about 147), which
`test_a_deep_temporary_directory_is_refused_on_windows_before_the_draft_is_written` checks (nothing written, the
length logged and not the path).

It is skipped with the reason "LibreOffice is not installed (soffice on PATH, C:\Program Files\LibreOffice,
/usr/bin/soffice)" where none of these exists: an allowed skip reason, like those of the PostgreSQL-only and the
Tesseract-only tests. The CI `backend` and `backend-postgres` jobs install no LibreOffice, so it is skipped there; it
runs on a development machine with LibreOffice installed and in the api image, which contains it. The *Browser
journeys* run converts through the image as well: journey 42 downloads a filing copy as PDF where `GET /api/meta`
reports `pdf_export: true`, and otherwise checks that the PDF item is disabled and records an annotation.

## 4. Security test catalogue

The full control catalogue (control → code → test) is in [Security](security.md#control-catalogue). The table
below is the test-side view.

| Control | Where it is tested | Examples |
|---|---|---|
| Tenant isolation in the application | `test_cases_api`, `test_documents_api`, `test_drafts_api`, `test_templates_api`, `test_qa_api`, `test_admin_access`, `test_admin_audit`, `test_admin_usage_export`, `test_deps` | Objects of another firm return 404; admin endpoints never show another firm's data |
| Tenant isolation in the database (RLS) | `test_postgres_rls` (PostgreSQL) | Queries without a tenant return nothing; writes for another firm are rejected; the owner role cannot bypass `FORCE` RLS |
| Authorization matrix | `test_cases_api`, `test_documents_api`, `test_drafts_api`, `test_drafts_export_api`, `test_analysis_api`, `test_docx_export_results`, `test_admin_access` | Each firm role × case role combination per endpoint |
| Login and brute force | `test_auth_login` | `test_wrong_password_unknown_email_and_inactive_user_are_indistinguishable`, `test_account_lockout_after_five_failures_with_doubling`, `test_ip_rate_limit_after_twenty_failures` |
| Sessions | `test_sessions_csrf` | `test_idle_timeout_and_activity_extension`, `test_absolute_expiry_despite_activity`, `test_deactivated_user_session_stops_working` |
| Several accounts in one browser | `test_switch_account`, `test_postgres_switch_account` (PostgreSQL) | `test_fourth_account_is_refused_before_the_password` (no Argon2, audit or rate-limit count), `test_switch_to_a_session_that_is_not_in_the_browser_is_404`, `test_switch_needs_the_csrf_token_of_a_valid_active_session`, `test_garbage_in_the_accounts_cookie_is_ignored_and_pruned`, `test_a_stale_tab_gets_account_changed` (`test_a_stale_tab_gets_account_changed_while_mfa_enrolment_is_pending` for the enrolment endpoints), `test_logout_all_without_a_valid_active_session_needs_no_csrf_but_the_origin`, `test_keep_alive_never_revives_or_extends`, `test_switch_across_firms_moves_the_tenant`; on PostgreSQL `test_switch_between_firms_as_the_application_role` |
| CSRF and Origin check | `test_sessions_csrf` | `test_csrf_token_of_another_session_is_rejected`, `test_csrf_cookie_tossing_does_not_help`, `test_cross_origin_unsafe_requests_are_rejected`, `test_me_reissues_a_damaged_or_missing_csrf_cookie`, `test_me_does_not_hand_out_csrf_tokens_without_a_session` |
| MFA | `test_mfa` | `test_totp_code_cannot_be_replayed`, `test_recovery_code_is_single_use`, `test_firm_mfa_enforcement_gates_everything_until_enrolled` |
| Password policy and hashing | `test_passwords`, `test_auth_login` | Length, blocklist, e-mail containment, repetitive passwords; outdated hashes are rehashed at login (`test_successful_login_rehashes_outdated_hash`) |
| Production configuration | `test_config` | `test_create_app_refuses_unsafe_production_config`, `test_production_app_starts_with_safe_config_and_hides_docs` |
| HTTP hardening | `test_middleware` | `test_security_headers_on_api_responses`, `test_json_body_limit_for_chunked_streams`, `test_unhandled_exception_returns_generic_500_without_internals`, `test_access_log_redacts_invitation_tokens` |
| Encryption at rest | `test_crypto`, `test_storage` | Tampering and AAD mismatch fail; `test_key_rotation_keeps_old_blobs_readable`; path-traversal resistance |
| Upload and parser hardening | `test_ingestion_validate`, `test_documents_api` | Wrong magic bytes, macro-enabled and remote-template DOCX, ZIP bombs, encrypted PDFs, size and page limits |
| Prompt injection and grounding | `test_ai_context`, `test_ai_verification`, `test_ai_prompts`, `test_drafts_demo` | `test_bundle_escapes_content_so_structure_cannot_be_forged`; fabricated quotes are flagged; hostile passages |
| Output encoding | `test_docx_export`, `test_docx_filing`, `test_docx_export_results`, `test_admin_audit`, `test_admin_usage_export`, `test_templates_render` | Untrusted text in DOCX; CSV formula neutralisation and BOM; placeholder injection |
| Secrets in logs and audit | `test_core`, `test_audit`, `test_middleware`, `test_ai_anthropic_provider` | Redaction of sensitive keys; no API key or provider bodies in logs |
| Rate limits | `test_auth_login`, `test_mfa`, `test_analysis_api`, `test_drafts_api`, `test_drafts_export_api`, `test_documents_api`, `test_admin_invitations`, `test_admin_audit`, `test_admin_usage_export` | Limits enforced, `Retry-After` set |
| PDF export: LibreOffice as a subprocess (since 2026-12-11) | `test_pdf_export`, `test_drafts_export_api` | `test_conversion_command_environment_template_and_cleanup` (no shell, fixed arguments, no `VERDICTUM_`, `ANTHROPIC_` or `AWS_` variable in its environment, output discarded, directory removed), `test_timeout_kills_the_process_and_removes_the_directory`, `test_conversions_are_limited_per_process`, `test_a_failed_conversion_is_pdf_failed_and_not_audited` |
| Append-only audit log | `test_postgres_rls`, `test_migrations` (PostgreSQL) | `UPDATE`, `DELETE`, `TRUNCATE` rejected for every role |
| Language allow-lists and constant search SQL | `test_documents_api`, `test_ingestion_pipeline`, `test_admin_settings`, `test_search_service` | `test_invalid_or_forbidden_upload_language_is_rejected`, `test_language_change_rejects_languages_outside_the_profile` (422 `validation_error`, field code `invalid_language`); `test_mixed_statement_uses_literal_configs_folds_and_language_predicates`, `test_postgres_mixed_case_binds_no_language_values` (search configurations and language predicates are SQL constants, never bound values) |
| AI vision OCR off for India-profile firms; Tesseract-only re-reads of text layers | `test_ingestion_pipeline`, `test_admin_settings`, `test_ingestion_extract` | `test_new_indian_firms_have_vision_off_and_hungarian_firms_on`, `test_vision_is_skipped_when_the_firm_switch_is_off`, `test_switch_hu_to_in_installs_defaults_and_turns_vision_off`, `test_switch_in_to_hu_never_turns_vision_on`; suspect text layers are re-read with a vision callable that fails the test if it is called (`_forbidden_vision`); the demo provider's simulated vision (FU-30) has the same switches, budget check and trigger (`test_the_simulated_vision_has_the_gates_of_the_real_one`, `test_the_simulated_vision_has_the_trigger_of_the_real_one`) and costs $0 without a budget alert (`test_the_demo_provider_simulates_vision_ocr_at_no_cost`) |
| Frontend: XSS-inert rendering | `components/__tests__/SourceDrawer.test.tsx`, `highlight.test.ts`; ESLint rules | "renders markup in document text as inert text (no HTML injection)" |
| Frontend: request hygiene | `api/__tests__/client.test.ts` | CSRF header only on unsafe methods; `apiPath` percent-encodes and rejects traversal; malformed error codes ignored (no i18n key injection) |
| Frontend: open redirect | `auth/__tests__/redirect.test.ts` | `safeNextPath` rejects external targets |
| Frontend: route guards and session loss | `auth/__tests__/RequireAuth.test.tsx`, `__tests__/router.test.tsx` | `RequireRole` shows a 403 screen without the role; anonymous deep links go to the login page; MFA-pending sessions go to `/login/mfa`; cached data is wiped when the session is lost |
| Frontend: sign-out | `layout/__tests__/AppLayout.test.tsx`, `api/__tests__/auth.test.tsx` | "Signed out" only after the server ended the session (`204`, or `401`); after a network error, a `503` or a CSRF token that stays invalid the user stays signed in and is told so; a `403 csrf_failed` is repaired once through `GET /api/auth/me`; when another account of the browser takes over, the tab stays in the application as that account and names both; a stale tab (`409 account_changed`) signs nothing out; *Sign out of all accounts* is claimed only after the server answered |
| Frontend: several accounts in one browser | `api/__tests__/client.test.ts`, `auth.test.tsx`, `authBroadcast.test.ts`, `documents.test.ts`, `auth/__tests__/AuthProvider.test.tsx`, `layout/__tests__/AppLayout.test.tsx`, `pages/__tests__/LoginPage.test.tsx`, `__tests__/router.test.tsx`, `features/documents/__tests__/DocumentsTab.test.tsx` | `X-Verdictum-User` set by the client only, to an id only, and left out of the requests that ask who is signed in; the expected user changes with every write of the `me` cache; `409 account_changed` and another tab's message reload `me` and the account list and drop the previous user's data; the switcher, *Add another account* disabled at three, "Continue as" on the sign-in page; the document upload sends the same headers, and a queued file keeps the account it was added as (after a switch it is refused and the rest of the queue stops, with one notice); the move to the dashboard also after the tab passed through the sign-in pages (another tab's added account with a second factor, or a sign-out of all accounts), and never to the previous account's page |

## 5. PostgreSQL tests

The production database is PostgreSQL 17; development and the default test run use SQLite. Two mechanisms cover
PostgreSQL:

1. **The `postgres` marker** (`backend/pyproject.toml`). 75 tests (`test_postgres_rls` 42, `test_migrations` 11,
   `test_postgres_budget_alerts` 5, `test_search_service` 4, `test_postgres_switch_account` 4,
   `test_postgres_job_heartbeat` 3, `test_postgres_profiles` 3, `test_postgres_document_language` 2, `test_core` 1)
   need PostgreSQL. Without `VERDICTUM_TEST_DATABASE_URL` they are skipped by `conftest.py`.
   - `test_migrations.py` and `test_postgres_rls.py` create a **temporary database and temporary roles** per
     test or module (an owner role and an application role with the real attributes), run
     `alembic upgrade head` as the owner and then connect as the application role. The URL's role therefore
     needs `CREATEDB` and `CREATEROLE` (the `postgres` superuser of a throwaway container is fine).
   - They check: schema parity with the ORM (except the four migration-only full-text indexes), RLS on 14 tables,
     grants, the append-only triggers, a complete and repeatable downgrade, concurrent upgrades serialising under
     the advisory lock, the full-text index behaviour under RLS, an end-to-end API + worker + CLI flow as the
     application role, and since 2026-11-12
     ([FU-25](follow-ups.md#fu-25-delete-a-template-that-no-draft-uses)) the permanent delete of a template as that
     role (the `DELETE` grant, RLS hiding another firm's template, the foreign key from `drafts` refusing a template
     a draft uses; through the API `204`, `409 template_in_use` and `404`; a second permanent delete and a new
     draft that wait for another transaction's uncommitted delete of the template answer `404` and `422
     invalid_template` once it commits, and nothing is audited). For migration `0002`: it refuses a
     non-UTF-8 (LATIN2) database before changing
     anything, backfills existing rows to `hu`, its downgrade restores exactly the `0001` schema (grants and
     policies included), its partial index definitions, and that the SQL `translate()` folding equals the Python
     one.
   - `test_postgres_profiles.py` and `test_postgres_document_language.py` also run as the application role with
     RLS in force: `create-admin --legal-profile in --install-defaults` writes the Indian firm, its 37 categories
     and 25 starter templates (audited with `via: "cli"`, invisible without the tenant); installing defaults
     without the firm's tenant is refused; a profile switch and a concurrent *install defaults* serialise on the
     firm row (no duplicates, no error); two concurrent language changes of one document queue exactly one
     `document.ingest` job, and the loser gets `409 conflict`; the change is tenant-scoped.
   - `test_postgres_budget_alerts.py` (added 2026-11-02) runs the AI budget alerts as
     the application role: two requests that reach the budget at the same time give one alert, one audit entry and
     one e-mail job per threshold; a request that waits for the firm lock counts the cost of the one before it;
     two transactions claiming the same alert get it once; another firm and a session without a tenant see no
     alert; the e-mail job commits its progress under RLS. `test_migrations.py` covers migration `0005` (offline
     SQL, the SQLite round trip and the PostgreSQL downgrade to the exact `0004` schema).
   - `test_postgres_job_heartbeat.py` (added 2026-11-02,
     [FU-17](follow-ups.md#fu-17-keep-the-job-lock-fresh-during-one-long-ai-call)) runs the job lock heartbeat as
     the application role: a step that outlasts `STALE_AFTER` keeps its lock while the job's session holds an open
     transaction under the tenant, and another worker re-queues nothing; every heartbeat transaction has
     `app.firm_id` set to the job's firm; after the step the lock ages and the job of a worker that died is
     re-queued; a job re-queued by another worker during the step is not taken back.
   - `test_postgres_switch_account.py` (added 2026-11-04,
     [ADR 0017](adr/0017-multiple-signed-in-accounts-per-browser.md)) runs switching between accounts of two firms as
     the application role with RLS in force: after a switch the new firm's data is visible and the old firm's is
     not; keep-alive refreshes background sessions of another firm; a sign-out that hands the browser to an account
     of another firm and *Sign out of all accounts* write each account's audit row in its own firm (an audit row for
     a firm other than `app.firm_id` would be rejected).
   - `test_postgres_rls.py` and `test_search_service.py` check the search statements per content language: the
     index plans of the Hungarian index and the partial English and Devanagari indexes (outside RLS; under RLS a
     btree index on the case or firm, never a sequential scan), a Devanagari-digit query, a mixed-language
     statement, a Hungarian-only case running the recorded Hungarian statement (no language predicate; since
     2026-10-27 with the stem-prefix arm on the `simple` vector), highlights of every Snowball hit, and that the
     `simple` parser keeps Devanagari words whole.
2. **The whole suite on PostgreSQL.** With `VERDICTUM_TEST_DATABASE_URL` set, every test runs against
   PostgreSQL; each test drops and recreates the schema with the ORM metadata, connected as the URL's role.
   This catches dialect differences (JSONB, text constraints, locking). It does **not** exercise RLS for the
   general suite, because it connects as the URL's role on a schema without the migration's policies; RLS is
   covered by `test_postgres_rls.py`.

Running them locally needs Docker:

```bash
make test-pg ARGS="-m postgres"     # only the PostgreSQL-specific tests
make test-pg                        # the whole backend suite on PostgreSQL 17
make test-pg ARGS="-k rls"          # any pytest arguments
```

`deploy/scripts/test-pg.sh` starts a throwaway `postgres:17-alpine` container with a random password on a
random loopback port (Docker Desktop on Windows reserves many fixed ports), waits until it is ready, exports
`VERDICTUM_TEST_DATABASE_URL`, runs pytest with your arguments and removes the container afterwards. Against an
existing server:

```bash
cd backend
VERDICTUM_TEST_DATABASE_URL=postgresql+psycopg://postgres:<password>@127.0.0.1:5432/verdictum_test \
    .venv/bin/python -m pytest -q -m postgres
```

## 6. Frontend tests

- **Tooling:** Vitest 5 with jsdom, Testing Library (React, user-event, jest-dom). Configuration in
  `frontend/vite.config.ts` (`test` section): setup file `src/test/setup.ts`, tests matched by
  `src/**/*.{test,spec}.{ts,tsx}`, CSS disabled, mocks and globals restored after each test, 15 s timeout, at most
  half the CPU threads as workers (with one worker per thread, typing-heavy form tests were starved past the
  timeout in full local runs, 2026-10-26).
- **Helpers** in `frontend/src/test/`: `renderWithProviders` and `renderWithRouter` (i18n, Mantine, TanStack
  Query, router), `installFetchMock` with `jsonResponse` / `errorResponse` (backend error envelope), and shared
  fixtures.
- **What is covered (79 files, 1,371 tests):**

  | Area | Files |
  |---|---|
  | API client and auth plumbing | `src/api/__tests__/client.test.ts` (also the `X-Verdictum-User` header and the `409 account_changed` event), `auth.test.tsx` (also adding, listing and switching accounts, sign-out that hands over to the next account, sign-out of all), `authBroadcast.test.ts` (the cross-tab message, also without `BroadcastChannel`; added 2026-11-04), `documents.test.ts` (also the upload's `X-Verdictum-User`, the account a queued file was added as, and a language change refused with `409 account_changed`, which is not "being processed"), `drafts.test.ts` (a deleted draft is not read again while its editor is still shown), `admin.test.ts`, `templates.test.ts`, `types.test.ts` (the frontend copy of the legal-profile registry equals `backend/verdictum/languages.py`); `src/auth/__tests__/RequireAuth.test.tsx`, `redirect.test.ts`, `AuthProvider.test.tsx` (the account's language applies after sign-in, unless one was picked on a sign-in page: that one is kept and saved, after MFA if needed; the expected user follows the `me` cache; another tab's account change and `409 account_changed` are followed) |
  | Routing and layout | `src/__tests__/router.test.tsx` (also `/login/add`, and an account change made in another tab while this tab is on the sign-in pages), `src/layout/__tests__/AppLayout.test.tsx` (sign-out only after the server ended the session; the phone header keeps the language switch and the user menu, and the menu drawer carries the account entries; the account switcher, *Add another account*, *Sign out of all accounts* and the move to the dashboard when the browser's account changes), `src/__tests__/fontStacks.test.ts` (every font stack of the theme and the CSS names Noto Sans Devanagari) |
  | Shared components | `src/components/__tests__/ErrorAlert.test.tsx` (a `Retry-After` wait written as a duration), `AiPaused.test.tsx` (the notice and the disabled AI button with its tooltip while the firm's AI budget is used up; added 2026-10-30), `AppMantineProvider.test.tsx` (the theme in the UI language: named close, password, pagination and calendar controls in all four languages, menus without a `role="presentation"` child, the contrast of dimmed, gold and red text, of the demo badge, of light-variant badge text, of dark-scheme buttons and links, of red and teal fills and of the question meta line), `useDocumentTitle.test.tsx` (the tab title `<page> – Verdictum` in the UI language), `LanguageSwitch.test.tsx` (English first; all four languages selectable, Hindi and Marathi with the *MT* badge and its tooltip; switching loads the Hindi bundle and saves the choice to the account; keyboard selection), `SourceDrawer.test.tsx` (the stored quote and page link when a re-processed document no longer has the cited passage; the stored file name and quote, without an error or a Retry button, for a deleted document; a quote that is the whole passage neither repeated nor highlighted; the quote marks of the UI language), `SupportBadge.test.tsx`, `FileName.test.tsx` (a file name breaks only after `_`, `-` or `.`; its text and the accessible name around it stay the file name), `highlight.test.ts` |
  | Pages | 17 files in `src/pages/__tests__/` (the eCourts receiving page among them; login, with *Add another account* and "Continue as"; MFA, with a cancel that hands back to the previous account; invitation, dashboard, cases, case detail, document, draft editor, templates, account security, the hearing calendar of the India profile, and the five admin pages) |
  | Features | `features/*/__tests__/` for cases, the hearing diary (the *Hearings* tab, its dialog with *Record outcome* and the next date, and its date helpers), documents (including the upload queue with a fake XHR, also across an account switch), analysis, Q&A and citations, drafts (since 2026-12-11 also the export menu of India-profile firms with its filing check and the disabled PDF items, `DraftExportMenu.test.tsx`, not yet in the counts above), templates, admin and account utilities |
  | i18n | `src/i18n/__tests__/parity.test.ts`: English, Hungarian, Hindi and Marathi have identical keys, non-empty values, matching placeholders, and translations for the required backend error codes; every Hindi and Marathi string contains Devanagari (except allow-listed keys); English is the default and fallback language; `englishDefault.test.ts` (no Hungarian interface text in the English, Hindi and Marathi bundles, except the Hungarian drafts' marker `[[HIÁNYZÓ: …]]` next to `[[MISSING: …]]`; English is the default also for a browser set to Hungarian with nothing stored on the device); `terminology.test.ts` (Hungarian "MI"; Hindi and Marathi keep "AI", the brand names, the formal register and the fixed legal terms); `labelInName.test.ts` (in every language the names of the buttons whose `aria-label` replaces their text, such as the documents table's *Delete*, contain that text as whole words; WCAG 2.5.3, OB-19); `lazyLoad.test.ts` (Hindi and Marathi bundles load on demand); `pageLabel.test.ts` (stored *N. oldal* labels shown as *Page N* in English, other labels unchanged); `format.test.ts` (USD amounts with a fixed number of decimals; `Retry-After` waits as seconds, minutes or hours in each language, never rounded down) |

- Frontend code coverage is not measured (no coverage provider is configured).
- **Lazy routes under load:** in full local runs on 2026-10-18 and 2026-10-19 (Windows, a loaded machine),
  some routes of `src/__tests__/router.test.tsx` failed because the lazily loaded page did not render within the
  suite's 5-second `findBy` timeout (`asyncUtilTimeout` in `src/test/setup.ts`); the file always passed alone.
  Its assertions now wait up to 12 seconds (`LAZY_PAGE`, within the 15-second test timeout).

### 6.1 Functional browser journeys (Playwright)

Fifty-one journeys in 20 spec files of `frontend/e2e/functional/` (53 tests: the two phone journeys run at two sizes)
drive the real interface against a running stack. Journeys 01 to 10 (2026-11-04) follow the product owner's list of that
day ([USER_DECISIONS.md](design/indic/USER_DECISIONS.md#functional-playwright-suite-2026-11-04)); journeys 11 to 48
(2026-11-05, [FU-23](follow-ups.md#fu-23-cover-more-of-the-application-with-the-functional-playwright-suite)) cover the
rest of the application in four groups, shaped by the owner's answers of that day
([USER_DECISIONS.md](design/indic/USER_DECISIONS.md#more-browser-journeys-fu-23-2026-11-05)), journey 49 (2026-11-12,
[FU-32](follow-ups.md#fu-32-ai-output-on-a-hindi-case)) adds AI output on a Hindi case, and journey 50 (2026-11-12,
[FU-30](follow-ups.md#fu-30-the-firms-ai-vision-switch-on-a-test-stack)) the firm's AI vision switch with scans read by
the demo provider's simulated AI vision, and journey 51 (2026-11-16,
[FU-45](follow-ups.md#fu-45-a-browser-journey-and-screenshots-of-the-hearing-diary-and-calendar)) the hearing diary of
the India profile, and journey 52 (2026-12-11,
[OB-33](open-bugs.md#ob-33-marathi-ocr-reads-the-letter-va-as-ba-on-photocopied-scans)) a Marathi scan with spread ink
whose व is read as व; the reasons for the set-up are in [ADR
0018](adr/0018-functional-end-to-end-tests-with-playwright.md). They cover what neither the Vitest suite (jsdom, a
mocked `fetch`, an in-memory `BroadcastChannel`) nor the backend's `TestClient` tests can see: the real cookies
(HttpOnly, `SameSite=Strict`, `vd_accounts` with `Path=/api`) and CSRF header in a browser, messages between real tabs,
uploads processed by the worker, a real download, two-step enrolment from the QR step to the second sign-in, and the
SPA's route guards against the real server; since 2026-11-05 also the phone layout at two sizes and an accessibility
audit with axe-core of the rendered pages in four languages and both colour schemes.

- **Configuration** (`frontend/playwright.config.ts`, project `functional`, the default): Playwright 1.64.1, desktop
  Chromium at 1440×900, browser locale `en-GB`, time zone Europe/Budapest, one worker, 180 seconds per test (300 for
  journeys 35 and 37, 360 for 38, twice the project's for 47 and 48, three more minutes for journey 51's mail step; a
  background job is waited for up to 120 seconds), traces and screenshots kept on failure except in the four files that
  type or show a fresh user's secrets (`mfa.spec.ts`, `accounts.spec.ts`, `users.spec.ts`, `admin-mfa.spec.ts` turn both
  off); when `CI` is set, one retry and `forbidOnly`. Two more projects, `functional-firefox` and `functional-webkit`
  (`default: false`, 360 seconds per test), run the same journeys in desktop Firefox and WebKit by hand only (`npm run
  e2e:browsers`; the owner's answer "13a"). The screenshot specs are the project `screenshots` (`default: false`), so
  `npm run e2e` cannot write into `docs/images/`, and the screenshot baselines the project `visual` (`default: false`,
  [§6.2](#62-screenshot-baselines-of-key-screens-playwright-visual)).
- **The stack:** the demo seed with its three demo firms, the demo provider, a worker, and an API started with
  `VERDICTUM_RATE_LIMIT_ENABLED=false` (every journey makes its own fresh user, the owner's answer "6b", which
  needs more invitation acceptances than the per-IP limit allows; with `SHARE_ACCOUNT_USER = true` in
  `functional/support-g1.ts` one Chromium run per 15 minutes fits a stack with the limits on). `E2E_CLI` runs the
  test-only commands `expire-invitation` for journey 11
  ([Development §7.2](development.md#72-testing-aid-expire-an-invitation)) and `expire-lock` for journey 15
  ([§7.3](development.md#73-testing-aid-end-a-sign-in-lock)) and `queue-hearing-reminders` for journey 51
  ([§7.4](development.md#74-testing-aid-queue-the-hearing-reminders-now)); unset, those steps are skipped and
  annotated.
  `E2E_MAIL_API`, the address of a mail catcher that receives the stack's e-mail (Mailpit, the compose profile `mail`;
  since 2026-11-12, [FU-27](follow-ups.md#fu-27-check-the-batch-draft-e-mail-in-a-mail-catcher)), lets journey 38
  read its batch-draft e-mails and journey 51 (with `E2E_CLI`) its hearing reminder e-mails; unset, those steps are
  skipped and annotated. Tesseract is optional (journeys 02 and 40
  take the branch the stack gives), and so is AI vision: with `VERDICTUM_OCR_VISION_FALLBACK=true` (off by default and
  in CI) the demo provider simulates it (since 2026-11-12,
  [FU-30](follow-ups.md#fu-30-the-firms-ai-vision-switch-on-a-test-stack)), journeys 02 and 40 take its branch where
  it reads their scan, and journey 50 switches firm C's own switch; without it journey 50 checks the read-only switch
  and skips the rest with an annotation. Journey 38 waits for the deployment's batch poll (60 seconds on the Docker
  stack). Details:
  [frontend/e2e/README.md](../frontend/e2e/README.md#the-stack).
- **How they check:** by role, accessible name and the interface's own English labels (`tr()` reads
  `frontend/src/i18n/locales/en/`), then the existing `data-testid`s (no test id was added to the application for
  them; the recovery-code form of 2026-11-05 came with its own); each journey also checks the server's side from the
  page with `api()` (status and error codes, stored values), and waits on what the page shows, never with fixed
  sleeps. Negative paths are part of each journey. Journeys 47 and 48 run axe-core (`@axe-core/playwright` 4.14) and
  fail on critical, serious and moderate violations (the owner's answer "12b") that the documented `ALLOW_LIST` does
  not accept ([frontend/e2e/README.md](../frontend/e2e/README.md#accessibility-axe)).
- **Data:** the journeys change data and run against their own freshly seeded stack, never the one used for the
  screenshots, and only one run at a time per stack (they change firm-wide and account-wide state for a while). Firm
  A gets the case work, firm B the firm-wide settings and the fresh users, firm C the India journeys. They restore
  what they change, firm-wide and account-wide state also after a failure, a timeout or a first Ctrl+C, from the
  spec file's `afterEach` in a browser of its own ([frontend/e2e/README.md, Data
  policy](../frontend/e2e/README.md#data-policy)).

**The first ten (2026-11-04)**

| # | Spec | Account | What it proves | Leaves behind |
|---|---|---|---|---|
| 01 sign-in with two-step verification | `mfa.spec.ts` | Firm B's admin (Horváth Legal), then the invitee | *Admin > Users* invites `e2e-mfa-<stamp>-<n>@horvath-legal.example` as a lawyer (`201`); the one-time link panel shows the link once, and the pending invitations list the address. The link opens in a browser of its own: the accept page names the firm and the address, a random 23-character password meets all four password rules, and the new lawyer of firm B lands on the dashboard. On *Account security* two-step verification goes from off to on: the TOTP code is computed in the test from the key of the setup step (RFC 6238, `node:crypto`), `POST /api/auth/mfa/enable` answers `200`, and exactly 10 recovery codes of the form `xxxx-xxxx` are shown once, with the warning. Signed out and in again, the password answers `mfa_required: true`, the browser is on `/login/mfa`, and `GET /api/cases` answers `403 mfa_required` (the password alone opens no data). A wrong code is refused (`400 invalid_mfa_code`, the translated error, the fields cleared, still on the page). The code that enabled two-step verification is refused once more, also `400 invalid_mfa_code`: inside the server's window of ±1 time step only the replay guard (`mfa_last_step`) refuses it, and the annotation `replay-guard` records whether the server's clock (the response's `Date` header) still had that step in its window (`checked`) or not (`not conclusive`). A code of a later time step than the enrolment's (the server accepts each step once per user) opens the dashboard, and `GET /api/cases` answers `200`. The admin sees the account active with two-step verification on and deactivates it through the row's menu and the confirmation dialog | One deactivated user and its accepted invitation in firm B (if the journey stops early, `finally` deactivates the account or revokes the invitation) |
| 02 upload a PDF, a Word file and a scan until processed | `documents.spec.ts` | Firm A's admin (Kovács & Társai) | A new case from *Cases > New case*: an empty documents list, the upload language set to the case's (Hungarian), and the "no OCR language pack" hint exactly when `/api/meta` lacks `hu`. `01_vallalkozasi_szerzodes.pdf`, `02_atadas_atveteli_jegyzokonyv.docx` and the scan `03_vegszamla_szkennelt.pdf`, added in one selection, each reach "Uploaded, processing has started" and then *Ready* (a failed file fails the test with its error code): three rows, each labelled Hungarian, the contract with 4 pages and no OCR, the Word file with "Blocks: N". The scan opens in the viewer (URL, file name, language badge, page navigation). The OCR branch is read from the processed scan and recorded as the annotation `ocr`: with Tesseract the page was read by OCR and contains the invoice number `EM-2026/0147`, with the confidence badge of the API's value and the OCR badge in the viewer and the table; without Tesseract the scan carries the translated *Text recognition unavailable* warning with its hint, and the page has no text and no OCR badge and shows the explanation *The text of this scanned page could not be recognised, so the page is not included in analyses.* (since 2026-11-05, [OB-13](open-bugs.md#ob-13-without-tesseract-an-unreadable-scanned-page-never-showed-its-explanation); the Tesseract branch checks that it is absent); since 2026-11-12 ([FU-30](follow-ups.md#fu-30-the-firms-ai-vision-switch-on-a-test-stack)) a third branch, only where `/api/meta` reports AI vision on (firm A's own switch is on): the page read by AI vision (method `vision`; with the demo provider exactly its simulated Hungarian text), *AI transcription* without a confidence badge, the OCR badge in the viewer and the table, no warning; anything else fails | Nothing (the case is deleted in `finally`) |
| 03 search | `documents.spec.ts` | Firm A's admin | On the sample case `KT/2026/0412`, `kötbér` gives the same hits in the interface as `GET /api/cases/{id}/search` (8 on the development seed) with the matching "Results: N": each hit is named "Open in document: <file>, <page>", shows the page as the interface writes it (PDF pages, Word blocks such as `¶ 1–12`), has the API's snippet, and highlights only words that contain the term; the contract is among them. The first hit opens the viewer at `?chunk=<id>&from=search&q=<term>` with that passage highlighted and announced as *Search hit*, and the words the search matched marked in it, each containing the term (FU-44); going back keeps the term and the results. A nonsense term gives "No results for “…”." (and the API none); a one-letter term shows "Enter at least 2 characters." and sends no request; *Clear search* empties the field | Nothing (read only) |
| 04 facts analysis step | `documents.spec.ts` | Firm A's admin | On a new case the facts step has no run, and *Run analysis* is refused with the translated `no_documents_ready` message (`409`; the API shows that no run was made); *Go to documents* leads there. With the four text sample documents (01, 02, 04, 05) processed and the lawyer's guidance typed (the counter "N / 4000 characters"), the run completes: the stepper reads "1. Facts and parties Completed", the button becomes *Run again*, and the API holds exactly one succeeded facts run with the guidance, shown under "Lawyer's guidance given for this run". The source verification summary shows the run's own counts ("Of N statements: X backed by sources, Y to be checked, Z without a source", `data-flagged` = Y + Z, at least one backed). The parties table lists the stored parties in order (Építő-Mester Kft. and Lakóház Beruházó Zrt. among them), each with its translated grounding badge and one chip per source. The first verified chip opens the *Source passage* drawer: file name, page, *Verified quote*, the quote, and in the passage exactly one highlight, equal to the quote; Escape closes it | Nothing (the case, its documents and its run are deleted in `finally`) |
| 05 Q&A with the source drawer | `ai.spec.ts` | Firm A's lawyer | On the sample case's Q&A tab an empty question shows "Please enter a question." and sends no `POST /qa`. The English example question about the late-completion penalty answers `200`, and the new exchange shows the question and the answer, with an empty question box. The citation chips match the response's citations; chip 1 is named "Open source 1: <file>, <page>" and verified, and the Sources list shows "1. <file> · <page>". Chip 1 opens the drawer with the file, the page badge, *Verified quote* and the quoted words of the answer („…”); every highlighted fragment of the passage is part of that quote; there is no "quote not found" warning and no whole-passage fallback. *Open in document* links to the document; Escape closes the drawer and the exchange stays | One question on the sample case (questions cannot be deleted) |
| 06 drafting, editing a version and downloading the Word file | `ai.spec.ts` | Firm A's lawyer | *Generate draft* without a template shows "Choose a template." and sends nothing. From the firm template *Fizetési felszólítás (ügyvédi)* with a unique title the request answers `202`; the draft list follows the generation until v1; the editor opens with the title, the tab title "Edit draft – Verdictum" and v1 · AI generation as current. In edit mode *Save as new version* stays disabled until a paragraph changes; one sentence added to the first paragraph of the first AI-written section gives "1 changed paragraph", and saving (`201`) shows "Saved as a new version (v2).": the selector and the history list v2 *Manual edit* (current) and v1, and the paragraph shows *Edited by hand*. v1 stays unchanged and read-only (the older-version notice, the paragraph without the added sentence and without the badge, a disabled Edit button; *Go to the current version* returns to v2). *Export to Word* downloads exactly `<title>_v2.docx`: not empty, starting with `PK\x03\x04`, with `word/document.xml` in its central directory, and that part, inflated with `node:zlib`, holds the title and the added sentence | Nothing (the draft is deleted in `finally`, `204` as a soft check) |
| 07 switcher across two tabs, including the stale tab | `auth.spec.ts` | Firm A's admin and firm B's admin | One browser, three tabs. Tab 1 (firm A's admin) uses *Add another account* ("You stay signed in as Dr. Kovács Anna"); firm B's admin signs in without two-step verification and tab 1 shows them. Tab 2, on *Templates*, follows through `BroadcastChannel` without a reload by the test: the "You are now signed in as … (Horváth Legal Kft.)" notice, the new header and the dashboard. A third tab whose `BroadcastChannel` is removed with `addInitScript` shows firm B's admin. Tab 1 switches back to firm A's admin (`200`): tabs 1 and 2 follow, the stale tab does not and sends nothing. When the stale tab opens *Templates*, `GET /api/templates` carries `X-Verdictum-User` of firm B's admin and is refused with `409 account_changed`; the tab then shows the translated notice, firm A's admin and the dashboard. No `2xx` answer it received after the switch was for a request naming firm B's admin, so it never showed firm A's data as firm B's. *Sign out of all accounts* (`204`) ends tabs 1 and 2 on the sign-in page without *Continue as* entries; the stale tab's next request gets `401`, the "session expired" notice and the sign-in page; `GET /api/auth/accounts` lists no account | Nothing (sign-ins only) |
| 08 AI budget used up screen | `ai.spec.ts` | Firm B's admin, then firm A's admin | Two states in which new AI work is refused. **Firm B, budget 0 (AI switched off):** the budget is read first (the seed: unlimited) and AI is available. On *Admin > Settings* 0 is typed in *Monthly AI budget (₹)*: the `PATCH /api/admin/settings` answers `200` with exactly `{monthly_ai_budget_usd: 0}`, "The settings were saved." appears, and `me.firm.ai_available` turns false; *Usage and costs* shows "AI features are disabled (the budget is 0)." and no administrators' budget notice (a budget of 0 is AI switched off on purpose, not used up: `budgetNotice` gives none). In firm B's case `HL/2026/0007` the Q&A tab, the facts step and the new-draft dialog show "AI features are paused until an administrator raises the firm's AI budget." with *Send question*, *Run analysis* and *Generate draft* disabled and marked paused; a question can still be typed, but a forced click or Ctrl+Enter sends nothing and keeps it. Requests forced past the interface (`POST /qa`, `POST /analyses` for the facts step) answer `402 ai_budget_exceeded`. The previous budget is put back in exact US$ and read back; AI is available again and *Send question* is enabled after a reload. **Firm A, budget used up:** firm A's budget (the seed: US$50) is set to US$0.01 through the API, which the firm's spend of the current UTC month (the seed's illustrative usage of the last working days) has used up, and `me.firm.ai_available` turns false. The administrators' notice "The monthly AI budget is used up" (`role=alert`, with *Change budget*) is shown on the dashboard, the sample case and *Usage and costs*, whose budget card says "The budget is used up – new AI work is refused."; on the sample case the issues and evidence steps' *Run again* and a draft's *Start revision* are disabled with the paused notice (the revision feedback can still be typed). The budget is put back and read back, and after a reload the card no longer says used up and no used-up notice is shown. Without spend this month (a seed with `--no-history`, or its illustrative usage all in an earlier month) the used-up state cannot be reached: the annotation `budget` records which branch ran | Nothing (both budgets are restored, also after a failure or a timeout by the file's `afterEach`; a budget of US$0.01 in firm A or 0 in firm B found at the start is taken as left over from a killed run and reset to the seed's, noted as the annotation `cleanup`; a case is created and deleted only if firm B has none to use) |
| 09 admin-only page refused to a lawyer | `access.spec.ts` | Firm A's lawyer | The navigation shows *Dashboard*, *Cases* and *Templates*, no *Administration* section and no `/admin` link. `/admin/users` opened directly shows the "Access denied" page (403) at the same URL, with the tab title "Access denied – Verdictum", no user list, and no request to `/api/admin/`. The API refuses as well: `GET /api/admin/users` answers `403 forbidden`, and a forced `POST /api/admin/invitations` `403 forbidden`, not `csrf_failed` (the CSRF header was accepted, the role refused). *Back to dashboard* leads to the dashboard | Nothing |
| 10 language switch | `access.spec.ts` | Firm A's assistant | *Magyar* in the header dropdown is saved on the account (`PATCH /api/auth/me` answers `200`): `<html lang="hu">`, the page title *Irányítópult*, the Hungarian tab title, navigation and dropdown label (*Nyelv*), and `me.locale` is `hu`. With the device's remembered language set back to English and a reload, the page stays Hungarian (the account's language wins). The dropdown switches back to English, and `me.locale` is `en` | Nothing (the language is restored; after a failure or a timeout by the file's `afterEach`, through the API in a browser of its own) |

**Accounts and sign-in (11 to 19).** `accounts.spec.ts`, `users.spec.ts` and `admin-mfa.spec.ts` keep no trace and no
failure screenshot (they type fresh users' passwords and show TOTP keys and recovery codes). Every journey that
changes an account works on a fresh firm B user of its own (`SHARE_ACCOUNT_USER = false`, the owner's answer "6b"),
which it checks at its starting state and deactivates at the end.

| # | Spec | Account | What it proves | Leaves behind |
|---|---|---|---|---|
| 11 invitation links and the password rules | `accounts.spec.ts` | Firm B's admin, then the invitee | The invite form refuses a malformed address in the page (nothing sent) and an address with an account (`409 email_in_use`, translated, no link). *Revoke* from the pending list (the dialog with the cannot-be-undone note, `204`): that link shows the invalid-invitation page (its own lookup `404 not_found`, the title, the tab title, no form, *Go to sign in*). A second invitation to the same address makes the first link invalid. An invitation expired with `expire-invitation` through `E2E_CLI` leaves the pending list, is audited as `invitation.expired` without an actor (`{email, role, via: cli}`), shows the invalid page, and its accept answers `404 not_found` with no account made; a second run of the command exits 2 (skipped with the annotation `E2E_CLI` when the variable is unset). The accept page shows firm, address and role; an empty name, a short password, one containing the address's user name and a mismatched confirmation are refused in the page with no request; a common password passes the page's rules and gets `422 weak_password` with the reason `password_too_common`, translated, and no account. Switching to Magyar translates the page, the refusal included; accepting in Hungarian opens a Hungarian dashboard, `me.locale` is `hu`, and a fresh English browser signing in shows Hungarian. After the accept the page does not look the used invitation up again (no `GET /api/invitations/{token}` until the dashboard, OB-10); the used link is invalid | One deactivated user, two revoked invitations and one expired one in firm B |
| 12 password change ends the other sessions | `accounts.spec.ts` | A fresh firm B lawyer in two browsers | A wrong current password gets `400 invalid_current_password`, translated, and both browsers stay signed in; mismatched new passwords are refused in the page with nothing sent; a common new password gets `422` with `password_too_common`, the unchanged one with `password_unchanged`. A real change gets `204`, the notice and an emptied form; this browser stays signed in, the other one's next request gets `401`, the session-expired notice and the sign-in page. Audit: `auth.password.changed` with `other_sessions_revoked` ≥ 1 and one `auth.password.failure`. The old password gets `401 invalid_credentials` at sign-in, the new one works | The deactivated user |
| 13 sessions list ends other browsers | `accounts.spec.ts` | A fresh firm B lawyer in four browsers | The list matches `GET /api/auth/sessions`; the current row is *This device* without a button. *Sign out all other devices* shows the count, sends one `DELETE` per other session and leaves only the current row; both browsers are signed out by the server (`401`, the notice, the sign-in page). A fourth browser's row is ended from the list (the button and dialog name the device, `204`), that browser is signed out, and ending it again gets `404`; audited as `auth.session.revoked` | The deactivated user |
| 14 recovery codes and turning two-step verification off | `accounts.spec.ts` | A fresh firm B lawyer | Setup: an incomplete code is refused in the page, a wrong code gets `400 invalid_mfa_code`, *Cancel* leaves it off. After enrolment, *Cancel and sign out* on the two-step page signs out (`204`). A recovery code signs in (audited with `recovery_code` and 9 left), the same code again gets `400`, the alert and an emptied field. **New recovery codes** (the owner's answer "2b"): the disable action is hidden while the form is open; an empty form shows both field errors and sends nothing; a wrong password gets `400 invalid_password`, a wrong code `400 invalid_mfa_code`, no codes shown; the password and a TOTP code give `200`, the notice, "Your previous recovery codes no longer work." and 10 new codes of the form `xxxx-xxxx`, all different and none an old one, equal to the server's answer; *Download (.txt)* gives the named file with the codes; after a reload no code is shown; exactly three requests were sent. The session id is unchanged and a second browser stays signed in ("18a"). Audit: `auth.mfa.recovery_codes_regenerated` with `{method: totp, new_codes: 10, unused_codes_replaced: 8}` and two `auth.mfa.failure` with `stage: recovery_codes`. At sign-in seven of the eight old unused codes (the first six and the last, so that the journey stays within the 20 two-step attempts per user even when the authenticator code needs its retry; the owner's answer "21b") get `400 invalid_mfa_code` and a new code signs in. Disable: an empty form refused in the page, a wrong password `400 invalid_password`, the password and a new code `204` (audited `self_service`); the next sign-in asks for the password only | The deactivated user |
| 15 lockout after five wrong passwords and the admin unlocks | `accounts.spec.ts` (Chromium only, the owner's answer "5a") | A fresh firm B lawyer, firm B's admin | The sign-in form refuses an empty and a malformed address in the page. *Admin > Users* offers no *Unlock* while the account is not locked. Five wrong passwords each get `401 invalid_credentials` with the same message; then `failed_login_count` is 5 and `locked_until` is set. The correct password while locked gets `429 too_many_attempts` with `Retry-After` between 840 and 900 s and "Please try again in 15 minutes.", and `GET /me` is `401`. Since 2026-11-12, with `E2E_CLI` ([FU-29](follow-ups.md#fu-29-the-second-lockout-and-the-4-hour-cap-in-a-browser); skipped with the annotation `E2E_CLI` when the variable is unset): `expire-lock` ends each lock (exit 0, the count kept; after the first, *Admin > Users* shows no *Locked* badge and `failed_login_count` 5), and each further wrong password (`401`, the same message) locks again with the count one higher, up to 10; after the sixth the correct password gets `Retry-After` between 1,740 and 1,800 s and "Please try again in 30 minutes.", after the tenth between 14,340 and 14,400 s and "Please try again in 4 hours." (the cap, not 8 hours); each end is audited as `user.lock_expired` without an actor (`{failed_count, via: cli}`, 5 to 9). The *Locked* badge; *Unlock sign-in* (`200`) clears it, `locked_until` and the count; the user signs in at once. Audit: one `auth.login.locked` per lock (`failed_count` 5 with `lock_seconds` 900; with `E2E_CLI` up to 10, doubling to 14,400 and staying there), `user.unlocked` (`was_locked`), one `bad_password` failure per wrong password (5, or 10) and one `locked` per refused correct password (1, or 3) | The deactivated user; 6 failed sign-ins of the IP, 13 with `E2E_CLI` |
| 16 roles, the last admin and revoking sessions | `users.spec.ts` | Firm B's admin, a fresh firm B lawyer | Lawyer → assistant → admin → lawyer through the row's role select: each dialog shows the change (the admin warning only when promoting), `200`, the notice, `user.updated` with `{field: role, from, to}`. At the user's next page load: `me.role`, the *Admin > Users* link only for an admin, no *New case* for an assistant, `GET /api/admin/users` `200` only for an admin, `POST /api/cases` `403` for an assistant. The admin's own role: the self warning, then `409 last_admin` in the dialog, still admin, nothing audited (a left-over admin of a killed run is deactivated first and noted). *Revoke sessions*: the count, `200`, both of the user's browsers signed out by the server, `active_sessions` 0, the entry disabled; `auth.session.revoked` with `by_admin`, `scope: all` | The deactivated user |
| 17 deactivation, reactivation and the two-step reset | `users.spec.ts` | Firm B's admin, a fresh firm B lawyer | The admin's own menu has no *Deactivate* or *Reset two-step verification*, and the API refuses both (`409 cannot_modify_self`). *Deactivate* (`200`, *Inactive*) signs the user's browser out, and the sign-in gets `401 invalid_credentials`, the same message as a wrong password; audited (`user.deactivated` with `revoked_sessions` ≥ 1, `auth.login.failure` `inactive`). *Reactivate* lets the same password in (`user.reactivated`). The user enrols and downloads the recovery codes as a `.txt` file (name, header, the 10 codes, the note); *Reset two-step verification* (`200`, *Not set up*) ends the session, the next sign-in needs the password only and *Account security* shows *Disabled*; `user.mfa_reset` with `mfa_was_enabled` | The deactivated user; 1 failed sign-in of the IP |
| 18 continue as and the three-account limit | `switcher.spec.ts` | Firm A's lawyer, assistant and admin | Adding firm A's seeded lawyer with two-step verification and cancelling at the second step hands the browser back (logout `204`). With three accounts `GET /api/auth/accounts` lists them with `max` 3, *Add another account* is disabled ("Up to 3 accounts"), and a fourth sign-in on `/login/add` gets `409 account_limit_reached` before any password check, translated; the browser keeps three accounts. *Sign out* hands over ("Signed out of X. You are now signed in as Y."). The active session ended from another browser of the same user: the next request gets `401` and the sign-in page offers *Continue as* the remaining account; one click gets `200` and its dashboard with no `POST /api/auth/login`. *Sign out of all accounts* (`204`) leaves no account | One ended session of the seeded assistant |
| 19 sign-in return address and language, profile name and language | `accounts.spec.ts` | A fresh firm B lawyer, firm B's admin | `/login?next=https://example.org/…` ends on the dashboard; `/account/security` opened signed out returns there after sign-in. Magyar picked on the sign-in page is saved only after sign-in (`PATCH /api/auth/me` `200`). The answers "16a" and "17b" (OB-8, OB-9): *Sign out* on a case's documents page lands on `/login` without `next`, also after Back within the page load and into an earlier one (Back is pressed at once, before the sign-in page has rendered, which left a blank page until [OB-21](open-bugs.md#ob-21-back-pressed-right-after-sign-out-left-a-blank-page-at-the-previous-pages-address) was fixed); the link typed in afterwards gives `/login?next=<page>`, and firm B's admin then lands on the dashboard, the case id nowhere in the address; when the session is ended from a second browser, `next` is kept, the same user follows it and another account does not. Profile: email, firm and role; *Save* disabled until something changes; an empty and a 201-character name refused in the page; a new name saved (`200`), shown in the header and to the admin, audited `{fields: [full_name], self_service: true}`; Hindi shows the machine-translation hint; Magyar sets `lang=hu` and the Hungarian titles, kept after a reload; English and the original name back in one save | The deactivated user (its case deleted at the end) |

**Administration (20 to 29).** Firm-wide settings are changed in firm B (Horváth Legal) and restored; reports, the
audit log and the job monitor are read in firm A (Kovács & Társai), on cases the journeys make themselves.

| # | Spec | Account | What it proves | Leaves behind |
|---|---|---|---|---|
| 20 legal profile switch and install missing defaults | `admin.spec.ts` | Firm B's admin | The AI vision switch is read-only while the deployment has it off, with its note (editable and showing the firm's value while it is on; journey 50 changes it). Choosing India: *Install missing defaults* disabled until saved, the default document language offers English, Hindi and Marathi, the confirmation names the vision side effect, *Cancel* sends nothing. Confirmed, the `PATCH` body is exactly `{legal_profile: in, default_content_language: en}`; the server stores it with vision off; `firm.legal_profile_changed` lists exactly the categories and templates the firm did not have; the India case type `cheque_dishonour` and the English s.138 complaint are active; the categories table shows English, Hindi and Marathi columns. *Install missing defaults* then answers 0/0 and audits nothing. Back to Hungary in the page; vision restored through the API. A renamed and deactivated Hungarian default template is reinstalled (`firm.defaults_installed`, one template), and a second click installs nothing | The India categories and templates (first run), one inactive renamed template per run |
| 21 two-step verification required for every user | `admin-mfa.spec.ts` | Firm B's admin, a fresh firm B admin | The fresh admin (the owner's answer "6b") switches the policy on (the self warning; switching back is no change); the body is `{mfa_required: true}`. They are then held on *Account security* with only the two-step card: `/cases`, `/admin/settings` and `/` lead there, and `GET /api/cases`, `/api/admin/settings`, `/api/admin/users` and a settings `PATCH` answer `403 mfa_enrollment_required`; firm B's own admin is held too. After enrolment the app works again (`auth.mfa.enabled`); *Make new recovery codes* is offered and disabling is replaced by the firm-required note (the API: `400 mfa_required_by_firm`). The policy is switched off in the page (two `settings.updated` entries naming the fresh admin); an empty disable form and a wrong code are refused, a recovery code turns it off (`204`, `self_service`). Firm B's admin is free again and deactivates the fresh admin | One deactivated admin and its accepted invitation |
| 22 AI model and effort per feature and batch drafting | `admin.spec.ts` | Firm B's admin | The demo note. Q&A starts on the deployment default (selects and *Save* disabled); unchecked, Haiku shows its warning, Sonnet with Low hides it; the confirmation lists the change and *Cancel* sends nothing; saved, the body is `{features: {qa: {sonnet, low}}}` and the override shows; `firm.ai_model_settings_changed` has the previous (default) and new values, readable on the audit page. Past the UI an unknown model, an unsupported effort and an unknown feature get `422` with field codes and nothing is stored. Batch drafting: the trade-offs, the demo note, the confirmation with *Cancel*, on and off, two `firm.ai_batch_drafting_changed`. Back to the default: `{qa: null}`, audited `new_is_default` | Nothing |
| 23 AI budget in rupees and US$ with validation | `admin.spec.ts` | Firm B's admin | The firm name refused in the form when blank or longer than 200 characters (no `PATCH`). The budget in English: the label in rupees, the rate hint, the *Unlimited* placeholder, an amount above the maximum refused with the rupee range and *Save* disabled, a minus sign stripped; ₹9,595 with Indian grouping saved as US$100 (the body in US$, read back after a reload); the usage card in rupees. Past the UI -1, 100000.01 and 12.345 get `422` and nothing changes. In Hungarian the field shows `100,00 USD` without a rate hint, the usage card is in USD. Back to unlimited through the page (`{monthly_ai_budget_usd: null}`) | Nothing |
| 24 nearly used AI budget notice | `admin-reports.spec.ts` | Firm A's admin, firm A's lawyer | With a budget derived from the month's spend: at 85 % the usage card warns ("Above 75%") and no page shows a notice; at 95 % the *nearly used* notice (`role=status`, the percent rounded down, spend and limit in rupees, a link to *Usage and costs*) on the dashboard, the sample case and the usage page, the card "Above 90%", `ai_available` still true, *Change budget* opens the settings. The lawyer sees no notice, never requests `/api/admin/usage`, and gets an answer on a case of their own. After the restore the notice is gone. With less than US$0.50 spent this month (the seed's illustrative usage of the last working days lies in an earlier month, as on the first working day of a UTC month, or the seed ran with `--no-history`) the notice cannot be reached and the journey is reported as skipped, with the spend in the reason | AI usage rows (US$0) |
| 25 audit log filters and CSV export | `admin-reports.spec.ts` | Firm A's admin | Page 2 of the log; the action, person and day filters picked in the page, each request awaited, all four in the address; the total matches the API, every row is `case.*` by the admin, the journey's own `case.created` with *Open case*. A *From* after *To* shows the range error, disables the export and sends nothing (the API: `422`); a day without entries shows the empty state. *Export CSV* downloads `verdictum-audit-YYYYMMDD-HHMMSS.csv` with a BOM, the header row and exactly the filtered rows; the export is audited (`audit.exported` with the filters and the count). *Clear filters* resets the address and the total | One audit export |
| 26 usage and costs per user, case and purpose | `admin-reports.spec.ts` | Firm A's lawyer, firm A's admin | The lawyer asks one question on a new case. The report (API and page) lists the case with 1 call at ₹0.00 and a link, the lawyer under *By user*, *Questions and answers* under purposes, and exactly one recent call for the case. *Last month* shows another range without the case; a custom range ending before it starts is refused with no request (the API: `422`); a custom range of today lists it. In Hungarian the cost is `0,0000 USD` without a rate hint; back in English, rupees | AI usage rows (US$0) |
| 27 job monitor: a failed processing job retried | `admin-reports.spec.ts` | Firm A's admin | A readable Word file's job succeeds; a Word file with a malformed main part passes the upload (`201`) and fails for good with `docx_unreadable`. *Failed* lists only failed jobs, this one with its kind, code, attempts, translated error, the file it processes, the user who uploaded it and the case's title as the link to the case (FU-40); *Succeeded* lists the other one without a retry. *Retry* (confirmed, `202`, "queued again") runs it again; it fails again, and `job.retried` is audited. Retrying the succeeded job gets `409 job_not_retryable` (`not_failed`). The document deleted, a *Retry* from the stale page gets `404 not_found`: the notice "The job no longer exists …" (`admin:jobs.retry_gone`, OB-12) outlives the row and its dialog, and the job is not queued | Nothing (the case is deleted) |
| 28 another firm's case, document, draft and template stay hidden | `isolation.spec.ts` | Firm B's admin, firm A's admin | Firm A's case and a case tab show "Case not found" with *Back to cases* and no tabs; the document shows not found with two *Back to cases* links to `/cases` and no link to the case (OB-11); the draft "Draft not found", the template "Template not found"; none names the case, its client, the file, the draft or the template. Firm B's case search does not list it. Twelve reads answer `404 not_found` with the same body as an unknown id, and so do the writes (the permanent delete of the template too, since 2026-11-12), which go to objects firm A's admin made for the journey (a case with one document, a template with one fixed section and a draft of it, the document's processing job) or change nothing (firm A's lawyer to the role they have, an unlock), so that a regression would not touch the seed; firm A's audit trail and users are not visible. Firm A's admin then finds the sample case and the journey's objects unchanged. Firm B calls no AI endpoint; firm A's admin makes one AI request (the draft) | Nothing: the case is deleted (with the draft), then the template permanently ([FU-25](follow-ups.md#fu-25-delete-a-template-that-no-draft-uses)) |
| 29 categories added, edited and deactivated | `admin.spec.ts` | Firm B's admin | Empty labels and key, and a key with spaces, are refused in the form (nothing posted); an existing key gets `409` on the field. A new case type is added (`201`, `taxonomy.created`) and offered in the new-case dialog; its English label is edited (`PATCH {label_en}`); deactivated (`PATCH {is_active: false}`), audited, listed only as inactive by `/api/taxonomy` and no longer offered ("Nothing found") | One inactive case type per run |

**Cases, documents, analysis and drafting (30 to 38).** In firm A, on cases the journeys make themselves and delete
through `deferCleanup` (also after a timeout); the sample case is only read.

| # | Spec | Account | What it proves | Leaves behind |
|---|---|---|---|---|
| 30 case lifecycle and the case list | `cases.spec.ts` | Firm A's lawyer | *New case* with empty required fields shows the field errors and sends nothing; filled in, `201` and the overview ("My role: Owner", the values, status *Open*, the workflow with documents next), matched by the API. *Edit details* without a change and with an emptied title send nothing; an edit sends only the changed fields. *Closed*, *Open*, *Archived*: the case list's status filter and the API's `?status=` agree each time, the filters kept in the address. Search by client and by title finds exactly the case; a term without matches gives the empty state, *Clear filters* resets. *Delete case* (the title, cannot be undone, `204`): `GET` answers `404` and the old address shows "Case not found" | Nothing |
| 31 case team: a viewer, then an editor, then removed | `cases.spec.ts` | Firm A's lawyer and assistant | The assistant's case list holds only their cases; the new case is "not found" for them (`404`), and `POST /api/cases` answers `403`. Added as a viewer on *Members* (`{user_id, role: viewer}`; a second add `409 already_member`): read-only overview, no upload or delete, read-only analysis and drafts, *Leave the case*; the API refuses upload, edit and delete (`403`). Made an editor: the upload area (`201`) and the analysis run button; deleting a document, managing members and editing the case still `403`. The last owner's row offers no lower role (the options are disabled, with the hint "Make another member owner first.") and a disabled *Remove*; demoting or removing them through the API still gets `409 last_owner`. Removed (`204`): "not found" again. Added again, *Leave the case* (`204`, "You have left the case.") | Nothing |
| 32 a viewer of a draft and an administrator outside a case | `cases.spec.ts` | Firm A's assistant, firm A's admin | The assistant, a seeded viewer of the sample case, reads its statement of claim with the viewer notice and without *Edit*, *Export to Word*, *Delete draft*, the revision box or the status select, compares v2 with v3 and shows v1. On a draft of a case of the run that the assistant views (firm A's lawyer writes it, so that a regression could not change the seeded draft) the API answers `403` to the export, a status change, an edit, a revision and the deletion, and the draft is unchanged. Firm A's admin, not a member of a case of the run, sees it as *Not a member*, with the member-only tabs locked (the API: `404` for documents, analyses, drafts and Q&A); *Add me to the case* (`201`, viewer) is audited with `self_added` and opens the documents | Nothing (the case is deleted; one AI request of the lawyer, one refused of the assistant) |
| 33 document language: the mismatch warning and processing again | `case-documents.spec.ts` | Firm A's lawyer | `samples/in/01` (English PDF) and `02` (Hindi DOCX) uploaded as Hungarian get `language_mismatch` (detected `en` and `hi`), the *Language may be wrong* badge and Hungarian labels (*N. oldal*), also in the search hits. The viewer offers *Re-run OCR as English*; confirmed (`PATCH {content_language: en}`), the open viewer follows to English without a warning; the API has `Page N` labels, new passages only (the old ones `404`), and search follows. *Change language…* back to Hungarian brings the warning and the labels back. The Hindi document has no re-run, its dialog offers only Hungarian and English, and `PATCH` to `hi` gets `422 invalid_language`; the stored language again processes nothing | Nothing |
| 34 refused uploads, a duplicate, the download and deleted documents | `case-documents.spec.ts` | Firm A's lawyer | One selection of eleven files: a `.txt`, a PDF one byte over `max_upload_mb` and an empty PDF are refused in the browser (never sent; "The file is too large." with the limit); refused by the server, each with its translated reason, are a text file named `.pdf` (unsupported type), a DOCX with `word/vbaProject.bin` (the macro reason) and, made in the test since 2026-11-12 ([FU-31](follow-ups.md#fu-31-upload-refusals-that-need-special-files)), a PDF with a user password (`pdf_encrypted`), a PDF of 501 blank pages (`too_many_pages`, against the default `VERDICTUM_MAX_PAGES` of 500, `STACK_MAX_PAGES`), a DOCX with a part that inflates about 1,000 times (`archive_suspicious`) and a DOCX with an external `attachedTemplate` (the macro reason); each refusal's code and details name the rule it hit (`recordRefusals`); two Word files upload; exactly 8 requests were sent, and only the two Word files reach the case. Through the API a `.docm` and the macro DOCX get `422 macro_not_allowed`. The same file again gets `duplicate_document` (*Possible duplicate* on its row). *Download* returns the original bytes. Each copy deleted (`204`) leaves the list, the API (`404`) and the search results, which update by themselves until "No results" | Nothing |
| 35 analysis steps 2 and 3, the run history and a re-run | `analysis.spec.ts` (300 s) | Firm A's lawyer | On a case with the four sample text documents all steps say *Not run yet*, and the soft gates of steps 2 and 3 name what is missing with *Go to*. The facts step (`202`), then issues with guidance A (the guidance, assessment, issues with their strength badges, review summary and footer as stored; *Collapse all* / *Expand all*), then evidence (missing evidence, assessed assertions, contradictions as stored). Issues re-run with guidance B: a new run, the old one kept with A and shown from the run history; the evidence result warns that *2. Legal issues* was updated. The overview shows the three steps done and *Continue: Draft submission* | Nothing (four analysis runs, deleted with the case) |
| 36 firm template: created, offered for its case type and stage, edited, deactivated, deleted | `drafting.spec.ts` | Firm A's admin, firm A's lawyer | An empty form and a duplicate section key are refused (no `POST`); an unknown placeholder is pointed out; a third section is added, moved and removed. Created (`201`) with an AI section and a fixed section for one case type and stage, version 1, as the API stores it. The new-draft dialog of a case of that type and stage offers it ("Sections: 2 (AI-written: 1)"), another case type filter hides it, the API filters the same way. The lawyer sees it read-only (`POST /api/templates` `403`). Renamed (`PUT`, version 2); *Deactivate* disabled while unsaved, then `204`: listed only with *Include inactive templates*, no longer offered, and a draft from it gets `409 template_inactive`. Since 2026-11-12 ([FU-25](follow-ups.md#fu-25-delete-a-template-that-no-draft-uses)): the seeded payment-demand template, which the sample case's draft uses, shows the number of its drafts and no *Delete permanently*; the journey's template, which no draft uses, offers it (disabled while unsaved), its confirmation names *Install missing defaults* and says it cannot be undone, `DELETE …?permanent=true` `204`, back on the list, gone also with *Include inactive templates*, `GET` `404`, and the `template.deleted` audit entry holds its name, language, starter flag and version 2 | Nothing: the template is deleted permanently, the case is deleted |
| 37 draft review: flags, revision, word diff, statuses and deletion | `drafting.spec.ts` (300 s) | Firm A's admin, firm A's lawyer | On a payment-demand draft of the sample documents: the flagged count, paragraph total and missing-information list match the version; *Next flagged paragraph* steps through all and wraps. Two flagged paragraphs ticked in edit mode (one with a `[[HIÁNYZÓ]]` marker); leaving asks *Unsaved changes*; saved as v2, the plain one is no longer flagged, the marked one still is. *Revise with AI*: no feedback refused, then `{feedback, section_keys}` `202`, v3. *Compare* v2 with v3: words inserted, only the revised section changed. The lawyer as editor sets *In review* but `PATCH final` is `403`; the owner finalises (edit disabled, revision refused, `409 draft_final`, the Word export still works) and reopens. A save on a replaced base gets `409` and *Load the latest version*. Rename; *Delete draft* (`204`, "Draft not found") | Nothing |
| 38 batch drafting: a draft waits for its simulated batch | `drafting.spec.ts` (360 s) | Firm A's admin, a fresh firm A lawyer (with `E2E_MAIL_API` also a fresh one in the Hungarian interface) | *Admin > Settings*: the demo note, batch drafting available, switched on through its confirmation (`{batch_drafting: true}`; the restore registered before). The admin's case gets the fresh lawyer as an editor (since 2026-11-12, so that the e-mail goes to an address of the run's own), who starts a draft from a one-AI-section template: `202` with `generation_mode` `batch`, the row's *Batch* badge and polling note, the editor's batch banner with the e-mail line that matches `/api/meta`, "The first version is not ready yet.". Within three batch polls plus 120 s (at most what the 360 s leave after 90 s kept for the rest, 190 s with the mail catcher, so a missing batch fails with the wait's own message) version 1 arrives and the open editor drops the banner; the fixed section has the case's reference and title filled in; every AI call of the case in the usage report is marked batch. With the mail catcher (`E2E_MAIL_API`, [FU-27](follow-ups.md#fu-27-check-the-batch-draft-e-mail-in-a-mail-catcher)) the Hungarian lawyer starts a second batch draft through the API, and each lawyer's e-mail is read there: one message, to that lawyer only, plain text marked `Auto-Submitted: auto-generated`, the subject and the whole text exactly the backend's own in the lawyer's interface language (`TEXTS` of `services/draft_emails.py`), the link the draft's page (ids only), which opens the editor in the lawyer's signed-in page, and none of the case's title or reference, the template's or drafts' names, the document's file name or lines, or the drafts' paragraphs; without the catcher the step is skipped with the annotation `E2E_MAIL_API`, and a stack that sends no e-mail while the variable is set fails at once. Switched off again in the page; the annotation `batch` records the poll. A switch left on by a killed run is switched off first, and the restore always puts it back off, as the seed has it | Nothing in firm A but the deactivated fresh lawyers: the case is deleted (with the drafts), then the template permanently ([FU-25](follow-ups.md#fu-25-delete-a-template-that-no-draft-uses)); the e-mails it read are deleted from the catcher |

**India, languages and platforms (40 to 51).** The Indian demo firm's own accounts (firm C) in their seeded interface
languages, which are restored; the phone and accessibility journeys in firm A.

| # | Spec | Account | What it proves | Leaves behind |
|---|---|---|---|---|
| 40 India documents in English, Hindi and Marathi with Devanagari search | `india.spec.ts` | Firm C's admin | *New case* shows the India title placeholder and exactly the firm's India case types and stages, and the case languages English, Hindi and Marathi (a Hungarian case: `422 invalid_language`). The five files of `samples/in/` are uploaded in the page with their own languages (a Hungarian upload `422`), with the language badges and no mismatch warning on the text documents; the Hindi and Marathi upload hints say whether AI vision re-reads scans as `/api/meta` and the firm's own switch (`/api/auth/me`) say together. The scanned Marathi memo takes one of three branches, recorded as `ocr`: Tesseract (`ocr`, `004512`, `lang=mr`, the confidence and OCR badges), the *Text recognition unavailable* warning with an empty page and the explanation of the unreadable page (OB-13), or, only while both vision switches are on (since 2026-11-12, FU-30), AI vision (*AI transcription*, the demo provider's Marathi text). The Marathi reply's blocks and the Hindi receipt's ₹4,50,000 sentence (ending with the danda) carry their `lang`. `धनादेश` and `००४५१२` (which also finds the Latin `004512` of the English documents) are compared with the API (hits, labels, snippets, `lang`, highlights); the common word `आणि` alone gives the *too common* hint | Nothing (the case is deleted) |
| 41 India Q&A, facts and a draft in the case language (Marathi) | `india.spec.ts` | Firm C's advocate (Marathi interface) | On a Marathi case (a file uploaded without a language takes the case's): an empty question refused in Marathi; a Marathi question answered with the Marathi intro, verified citations of the reply and a Marathi closing with a full stop and no danda; an unanswerable one gets exactly the Marathi "no answer" without citations. The facts step verifies quotes of the Hindi receipt and the Marathi reply, the amount `4,50,000` INR with lakh grouping, as the API stores them. A draft from the Marathi starter complaint (filtered to the case's type and stage) has `output_language` `mr`, the cheque number and amount, no Hungarian marker, and `lang=mr` paragraphs | Nothing (the case is deleted; 4 AI requests) |
| 42 India starter templates, taxonomy filters, rupee amounts and a court paper's filing copy | `india.spec.ts` | Firm C's admin | The template list matches `GET /api/templates` (starter badges, languages en, hi and mr); the language filter offers the three languages and Marathi narrows to the API's `?language=mr`; the case-type filter lists the India types; Marathi with *consumer* shows the empty state; a Marathi starter template opens with the starter notice. Rupees at `/api/meta`'s `usd_inr_rate` on the dashboard tile, the usage page and the budget field (whole rupees, the rate hint); an amount above the maximum shows the limit with lakh grouping (₹95,95,000) and nothing is saved. Court papers (added 2026-12-11): the admin's details for court papers saved on *Account security*; on a new SARFAESI case with one document, a draft from the applicant's DRT Vakil Patra starter prints the court and the admin's printed name and marks the empty enrolment number as missing; *Filing copy (Word)* first lists that missing field in the check dialog, then downloads `<title>_v1_filing.docx` with the printed name and without the review copy's AI notice; *Filing copy (PDF)* does the same and downloads a PDF where `/api/meta` reports `pdf_export`, else the item is disabled (annotated) | Nothing (the case is deleted and the admin's details restored in `finally`) |
| 43 Hindi interface loaded on demand with the MT badge and Devanagari titles | `languages.spec.ts` | Firm C's clerk (Hindi interface) | The English sign-in page has downloaded no Hindi or Marathi bundle; after sign-in all 11 Hindi bundles are downloaded, no Marathi one. `<html lang>`, titles, tab titles, landmarks, links and the skip link are Hindi; dates have Devanagari month names with Latin digits. The language menu has four options, Hindi and Marathi with the *MT* badge and its Hindi tooltip. On the sample case the tabs and the Q&A read-only notice are Hindi (ending with the danda) while the seeded Marathi question stays Marathi. `PATCH` locale `xx` gets `422`. English and back to Hindi are saved, the bundles not downloaded again | Nothing (Hindi restored) |
| 44 Marathi interface and the language picked on the sign-in page | `languages.spec.ts` | Firm C's advocate (Marathi interface) | Hindi picked on the sign-in page switches it at once and saves nothing while signed out; after sign-in it wins over the account's Marathi and is saved (`200 hi`). Marathi picked in the header downloads its bundles and is saved; no danda anywhere; dates in Marathi with Latin digits. A reload with Marathi remembered on the device ends in Marathi text; after sign-out the sign-in page stays Marathi. Exactly two saves | Nothing (Marathi restored) |
| 45 phone navigation drawer, user menu and main pages without sideways scrolling | `phone.spec.ts`, at 390 × 844 and 360 × 740 (the owner's answer "14b") | Firm A's admin | The header keeps the burger, the language code and the avatar; the drawer is off screen until opened and offers the navigation (Administration included), the account section (name and firm, *Add another account*, *Account security*, the colour scheme, which works, *Sign out*, the demo block; no switch entries with one account) and closes when a page is chosen. The user menu fits the screen. None of the dashboard, cases, the case's five tabs, the viewer, a draft, templates, a template, account security and the five admin pages scrolls sideways (the error names what sticks out) | Nothing |
| 46 phone case, document viewer and the drawer account entries | `phone.spec.ts`, at both sizes | Firm A's lawyer, firm B's admin | Every case tab reachable by tap, the search without sideways scrolling; the viewer's page select and previous and next buttons (`?page=`, "3 / 4", *Next* disabled on the last page). The drawer's *Add another account* signs in firm B's admin, then lists the lawyer under *Switch account* (never the active account) and offers *Sign out of all accounts*; switching gives `200` and the notice; *Sign out of all accounts* gives `204` and no account left | Nothing |
| 47 accessibility of the main pages in English, light and dark | `a11y.spec.ts` (twice the project's timeout) | Firm A's admin | The sign-in page, the dashboard, cases and the new-case dialog, the sample case's six tabs, the viewer, a draft, templates and a template, account security with the user menu open, and the five admin pages, each in light and dark: axe-core 4.14 (WCAG 2.0 to 2.2 A and AA, contrast included) and the own checks (`lang`, the tab title, one `main`, a banner and the named navigation, the skip link first in the Tab order, names of every control, image alternatives, id references, nothing focusable inside `aria-hidden`, zoom). Critical, serious and moderate violations fail (the owner's answer "12b") unless `ALLOW_LIST` accepts them (empty since 2026-11-12, when OB-19 was fixed) | Nothing |
| 48 accessibility in Hungarian, Hindi and Marathi, light and dark | `a11y.spec.ts` | Firm A's admin (Hungarian), firm C's clerk (Hindi) and advocate (Marathi) | The same audit and skip-link check per language, each in a browser context of its own: Hungarian on the sign-in page, dashboard, case documents and settings (the admin's language picked on the sign-in page, restored to English); Hindi on the dashboard, the language menu, cases, case documents and Q&A; Marathi on the dashboard, the Marathi draft and templates | Nothing (languages restored) |
| 49 India Q&A and a draft in Hindi, on a Hindi case | `india.spec.ts` | Firm C's advocate (Marathi interface) and clerk (Hindi interface) | Added 2026-11-12 ([FU-32](follow-ups.md#fu-32-ai-output-on-a-hindi-case)). The advocate makes a Hindi case (`cheque_dishonour`, `pre_litigation`; the seed has no Hindi case) with the Hindi receipt (no language sent: it takes the case's) and the English notice and ledger, and adds the clerk as an editor (`201`). The clerk's Hindi question is answered with the Hindi intro, verified citations that include the receipt (its *good condition* sentence), a Hindi closing that ends with the danda and not a full stop, and the source drawer in Hindi (*verified*). The advocate's unanswerable Hindi question, asked in the Marathi interface, gets exactly the Hindi "no answer" (ending with the danda) without citations, and the Marathi one is not on the page: the case language decides. The clerk's draft from the Hindi s.138 legal notice (offered with its Hindi badge for the case's type and stage) has `output_language` `hi`, exactly the template's sections with Hindi titles, Hindi in every paragraph, the cheque number and amount, no Hungarian marker, and `lang=hi` paragraphs only. With the demo provider's Hindi closing or "no answer" changed to end with a full stop, the journey fails | Nothing (the case is deleted, also after a timeout; 3 AI requests) |
| 50 AI vision for scans: the firm switch, the upload hints and scans read by AI vision | `india.spec.ts` | Firm C's admin | Added 2026-11-12 ([FU-30](follow-ups.md#fu-30-the-firms-ai-vision-switch-on-a-test-stack)). While `/api/meta` reports the deployment's AI vision off (the CI stack), *AI vision for low-confidence scans* on *Admin > Settings* is off and read-only with the note *Switched off for this deployment.*, and the rest is skipped with the annotation `vision`. Otherwise the firm's switch (off in the seed; one left on by a killed run is switched off first) is switched on in the page: the `PATCH` body is exactly `{ocr_vision_fallback: true}`, one `settings.updated` entry holds `{from: false, to: true}`, `/api/auth/me` follows. On a new Marathi case the Hindi and Marathi upload hints say AI vision re-reads scans (none for English); `hi_clean.pdf` and `mr_degraded.pdf` of `samples/ocr-smoke/`, uploaded in the page with their languages, are read by AI vision (method `vision`, with the demo provider exactly its text of the language from `backend/verdictum/ai/demo/vision_texts.json`, Hindi ending with the danda, Marathi with the full stop, no `language_mismatch`): *AI transcription* without a confidence badge, `lang` of the language, the OCR badge in the viewer and the table; one `ocr.vision` call each among the usage report's recent calls of the case (`demo-offline`, $0). A scan Tesseract reads at or above 83 is recorded as not sent to AI vision instead. Switched off in the page (`{ocr_vision_fallback: false}`, audited `{from: true, to: false}`): the hints say re-reading is off, and `mr_clean.pdf` is read by Tesseract or flagged *Text recognition unavailable*, never by AI vision, with no new AI vision call. With the demo text of every language changed to the English one, the journey fails (`language_mismatch` on the Hindi scan) | Nothing (the case is deleted, also after a timeout; firm C's switch back off, also after a timeout); its AI vision usage rows at $0 stay |
| 51 hearing diary: court details, a hearing and its outcome, the calendar and the .ics files | `india.spec.ts` | Firm C's admin, firm C's clerk (Hindi interface) | Added 2026-11-16 ([FU-45](follow-ups.md#fu-45-a-browser-journey-and-screenshots-of-the-hearing-diary-and-calendar)). On the seeded consumer case DA/2026/0121 (the admin an editor): the court details card with the CNR number and *Check on eCourts*, whose two menu links have the official addresses, `target="_blank"` and `rel="noopener noreferrer"` (not followed); a past hearing (yesterday in Kolkata, 10:15) added in the dialog with the date picker and the time field (`201`, the outcome field shown for a past day); its outcome recorded with the next date (today, 09:05; `PATCH` and `POST`), which is the case's `next_hearing_id` and is shown as the next hearing on the diary, the overview, the cases list (*Next hearing*; since 2026-11-17 also that the list fits its card at 1440 and 1366 px, [OB-28](open-bugs.md#ob-28-at-1440-px-the-case-list-of-an-indian-firm-runs-past-its-card)) and the Calendar page (the month grid's link and the agenda with court and court hall); the details from eCourts on a case of the run (since 2026-11-17, FU-47: a fictional eCourts page served by the test at the eCourts address, the small window, the *Send to Verdictum* bookmark's script run on that page, the review and the applied court details and next hearing; nothing reaches eCourts); the case in the admin's own calendar (`in_my_calendar`, *In my calendar*; FU-50); `verdictum-hearings.ics` and `hearing-<day>.ics` downloaded (`BEGIN:VCALENDAR`, the hearing's `UID`, the case title and CNR number). The clerk, added as a viewer, reads the diary in Hindi with no add, outcome, edit or delete action, gets `403` for `POST` and `PATCH`, finds the hearing not in their calendar, chooses *Add to my calendar* (`PUT …/calendar`, `204`) and then finds it there. With `E2E_CLI` and `E2E_MAIL_API`: a hearing of tomorrow reminded at once (`queue-hearing-reminders`), the admin's English e-mail (no case title, party or purpose; the hearings and *Account security* links), the clerk's Hindi one and the advocate's read and deleted, then a hearing of today without a time reminded at once with `queue-hearing-reminders --morning` and the admin's morning e-mail (*Hearings today*) read and deleted; otherwise annotated. Read only: the *Hearing reminders* card of *Admin › Settings* and the two switches on *Account security* (FU-51) | Nothing: its hearings deleted and the clerk removed (also after a timeout); the case taken out of the admin's calendar if it was not there before |

**Results.** The first ten journeys passed twice in a row on the development stack and on the Docker stack on
2026-11-04 ([§1](#1-summary)); on 2026-11-05 each group's journeys passed twice in a row and alone on a development
stack of its own, and journeys 01 to 10, 19, 21, 33, 34 and 40 to 48 also in Firefox and WebKit (19 also after the
fix of [OB-21](open-bugs.md#ob-21-back-pressed-right-after-sign-out-left-a-blank-page-at-the-previous-pages-address),
on 2026-11-06, with its Back pressed at once).
The whole suite of 49 tests in one run, on the Docker stack (PostgreSQL 17, the worker with Tesseract, a batch poll
of 60 seconds) on 2026-11-06: on a freshly seeded stack 48 passed in 14.9 minutes and journey 43 failed, since its
count of Hindi bundles included a page load whose bundles the browser took from its cache (the built files are
`immutable`; the development server answers `304`, which counts nothing); after the journey was changed to stay
within one page load it passed twice alone, and all 49 then passed in 15.4 minutes on the same stack. On the
development stack the suite ran per group (above), not as one run. Journey 49 (2026-11-12) passed twice in a row and
alone on a development stack, and failed there while the demo provider's Hindi closing line, then its Hindi "no
answer", ended with a full stop. Journey 38 with its e-mail step (2026-11-12) passed twice in a row and alone on a
development stack with a Mailpit catcher and `E2E_MAIL_API`, once without the variable (the step skipped) and once
with e-mail off, and failed at the Hungarian e-mail while the backend wrote every e-mail in English. Journey 50
(2026-11-12) passed twice in a row and alone on a development stack (no Tesseract) with
`VERDICTUM_OCR_VISION_FALLBACK=true`, and once with it off (the switch read-only, the rest skipped); it failed while
the demo provider returned the English text for every language. Journeys 02, 03, 20, 26, 33, 34, 40 and 46 passed
on that stack with AI vision on (02 and 40 in their AI vision branch, 40 with firm C's switch on as well) and 02, 20
and 40 again with it off.

On 2026-11-13 the whole suite of 51 tests ran once per engine on a development stack on Windows (SQLite, the
embedded worker, the demo provider with `VERDICTUM_OCR_VISION_FALLBACK=true`, a Mailpit catcher with
`E2E_MAIL_API`, `E2E_CLI`, no Tesseract, a batch poll of 5 seconds), freshly seeded before each run: in Chromium all
51 passed in 21.5 minutes; in Firefox (`functional-firefox`) 50 passed in 38.1 minutes and in WebKit
(`functional-webkit`) 50 passed in 37.0 minutes, with the lockout journey 15 skipped in both, as intended (Chromium
only, the answer "5a"). No difference between the engines was found, so nothing was fixed or filed; Safari itself on
macOS has not run them ([FU-28](follow-ups.md#fu-28-run-the-journeys-in-safari-on-macos)). The same day all 51
passed in Chromium in 21.0 minutes on a freshly built and seeded Docker stack (PostgreSQL 17, the worker with
Tesseract, a batch poll of 60 seconds, `VERDICTUM_OCR_VISION_FALLBACK=true`, the profile `mail` with its Mailpit
catcher and `E2E_MAIL_API`, `E2E_CLI`, the rate limits off).

What the journeys still do **not** cover is in [§13](#13-gaps-and-next-steps) and in follow-up FU-28
([follow-ups.md](follow-ups.md#open)); how screens look is compared by the screenshot baselines of
[§6.2](#62-screenshot-baselines-of-key-screens-playwright-visual). The defects the journeys found are OB-8 to OB-21
([open-bugs.md](open-bugs.md)).
They run in CI in Chromium ([§10](#10-ci-pipeline)): weekly and by hand since 2026-11-05
([FU-24](follow-ups.md#fu-24-run-the-functional-playwright-suite-in-ci)), and on every pull request that changes code
since 2026-11-17. The owner's rule of 2026-11-17 ([USER_DECISIONS.md](design/indic/USER_DECISIONS.md)) also says that
every new feature ships with unit tests (pytest, Vitest) and a journey, or a step in an existing one, that drives it in
the browser (a feature without a screen of its own: a step that checks its visible effect, such as an e-mail in the
Mailpit catcher, a page that shows the result or an audit entry), and that every code change runs the affected unit
tests and the full journeys on a freshly seeded stack of its own before its push. How to run them:
[§9](#9-how-to-run-the-tests) and [frontend/e2e/README.md](../frontend/e2e/README.md#functional-journeys).

### 6.2 Screenshot baselines of key screens (Playwright, `visual`)

Since 2026-11-12 ([FU-26](follow-ups.md#fu-26-compare-a-few-key-screens-with-screenshot-baselines)) the Playwright
project `visual` compares five key screens with screenshot baselines through `toHaveScreenshot()`, so that a broken
layout that keeps every label and role (an overlapping panel, a missing icon, a theme colour gone wrong) fails a
test: the journeys of §6.1 check roles, texts and the server's answers, and the screenshot specs write `docs/images/`
and compare nothing.

- **Screens** (`frontend/e2e/visual/key-screens.spec.ts`, one test each): the sign-in page, light and dark; the
  dashboard of a fresh firm A lawyer with a fixed name, an editor of one case the test makes with a fixed title,
  reference and client (deleted at the end, also after a failure or a timeout; the lawyer is deactivated); the source
  drawer of the sample case's facts step and the draft editor of its Keresetlevél (v3), seeded and only read.
- **Configuration** (`frontend/playwright.config.ts`): Chromium, `default: false` (not part of `npm run e2e`; by
  hand, and since 2026-11-13 in the CI workflow *Browser journeys* before the journeys), always English, 1440×900 at
  `deviceScaleFactor` 1, browser locale `en-GB`, time zone Europe/Budapest, the light scheme, reduced motion,
  animations disabled and the caret hidden; baselines next to the spec
  (`frontend/e2e/visual/key-screens.spec.ts-snapshots/<name>-<platform>.png`, never `docs/images/`).
  Tolerance: at most 0.002 % of the pixels, about 26, may differ (`VISUAL_MAX_DIFF_PIXEL_RATIO`; 0.1 % would let a
  missing icon of 74 pixels pass), at a colour distance of 0.1 (`VISUAL_THRESHOLD`; Playwright's default 0.2 let the
  brand navy's buttons one shade lighter pass).
- **Masks:** every date and time the English interface writes, the draft editor's version picker (its options carry
  the dates) and the dashboard's greeting of the time of day; the names, counts and ids on these screens are the
  seed's or the test's own. Before each shot the page settles (no spinner, skeleton, toast or tooltip; fonts and
  images loaded; no scrolling), and Playwright waits for two identical screenshots.
- **Platforms:** a baseline belongs to one operating system and browser build. The committed baselines are `win32`
  (Windows 10, the Chromium of Playwright 1.64.1, the development stack) and, since 2026-11-13, `linux`: the runner
  of *Browser journeys* (`ubuntu-26.04`, pinned in the workflow; the same Chromium; the Docker Compose stack),
  written there by the workflow's run by hand `update-linux-baselines`, which uploads them as an artifact to review
  and commit ([FU-33](follow-ups.md#fu-33-linux-baselines-of-the-key-screens-and-a-ci-run)). The run on a pull
  request that changes code (since 2026-11-17; before, on one that changed the workflow), the weekly run and a run by
  hand compare the five screens with them before the journeys.
- **Results (2026-11-12, development stack: SQLite, the demo provider, no Tesseract):** two unchanged runs in a row
  passed (27 and 29 seconds), two more after a fresh reseed, each test alone, and two more with the final tolerance.
  Runs differed by no pixel at the threshold of 0.1 (by 4 at a threshold of 0). A deliberate change of the theme's
  light primary shade (navy 6 instead of 7 in `frontend/src/theme.ts`) failed the sign-in page, the dashboard and the
  draft editor with a diff image in the report (15,124, 4,627 and 6,561 pixels), and a quote highlight 3 pixels wider
  (`frontend/src/styles/global.css`) failed the source drawer (3,136 pixels); a missing icon on a dashboard tile
  differed by 74 pixels. With each change reverted exactly the runs passed again.
- **Results in CI (2026-11-13, the Linux baselines):** the run that wrote them passed (the five screens in 14.2
  seconds), and a full run on another runner and a freshly seeded stack passed them (21.1 seconds) before its
  journeys. The brand navy one shade lighter on a throwaway branch failed the sign-in page (15,150 pixels), the
  dashboard (4,663), the source drawer (580: the logo under the drawer's overlay, which the Windows run let pass)
  and the draft editor (6,843), each on both attempts, with the expected, actual and diff images and the HTML
  report in the artifact; the dark sign-in page passed ([§10](#10-ci-pipeline)).

How to run them and when to update the baselines: [§9](#9-how-to-run-the-tests) and
[frontend/e2e/README.md](../frontend/e2e/README.md#screenshot-baselines-visual).

## 7. Static analysis and dependency scanning

| Check | Command | Scope |
|---|---|---|
| Python lint + format | `ruff check verdictum tests alembic`, `ruff format --check verdictum tests alembic` | Rules `E, F, I, B, UP, S, SIM, RUF` (`S` = bandit rules) |
| Python types | `mypy` (strict, Pydantic plugin) | The `verdictum` package |
| Python security lint | `bandit -q -c pyproject.toml -r verdictum -ll -ii` | Medium+ severity and confidence |
| Python dependencies | `pip-audit --progress-spinner off --skip-editable` | Installed packages against known vulnerabilities |
| TypeScript lint | `npm run lint` (`eslint .`) | Includes the forbidden-syntax security rules (`dangerouslySetInnerHTML`, `innerHTML`, `eval`, …) |
| TypeScript types | `npm run typecheck` (`tsc -b --noEmit`) | Strict mode |
| npm dependencies | `npm audit --audit-level=high --omit=dev` | Runtime dependencies, high and critical |
| Container images | Trivy (CI only) | Both images: vulnerability and secret scanning, fails on fixable CRITICAL findings. Installed third-party Python packages are allow-listed for secret scanning only (`.github/trivy-secret.yaml`) |
| Workflow and scripts | – | actionlint, shellcheck and `caddy validate` were run on the CI workflow, shell scripts and Caddyfile during development; they are not part of CI (the web image build does run `caddy validate`) |

`make lint`, `make typecheck` and `make security` run the local checks.

## 8. Sample-document tests

`samples/source/tests/test_samples.py` (24 test functions, 39 collected tests with parametrisation; 39 passed
on 2026-10-20) checks the fictional sample documents and their generator: consistent money and calendar facts, Hungarian number words, identifiers that deliberately fail
official check digits, reserved `.example` contact addresses, HTML/CSS escaping in the generator, the
verifier's detection of PDF JavaScript, DOCX external relationships, macros and ZIP-bomb ratios, the image-only
scan, manifest sentences found at the stated locations, and byte-reproducible DOCX builds.

`samples/source/tests/test_samples_in.py` (33 test functions, 55 collected tests; 55 passed on 2026-10-21) does the
same for the Indian set in `samples/in/` (English, Hindi and Marathi documents), the OCR proof pages in
`samples/ocr-smoke/` and the Devanagari text-layer fixture: Indian digit grouping and number words, NFC source
strings, fictional identifiers that fail the real PAN/GSTIN checks, the fictional notice in three languages on every
page, the 300 DPI image-only Marathi scan, OCR ground truth equal to the rendered source strings, and every quote of
the Indian demo fixtures found verbatim in the extracted text. `python samples/source/verify_samples.py --set in`
and `--set ocr-smoke` run the same file checks as the tests (`--set hu`, the default, checks the Hungarian set).

The modules skip themselves when the generator tooling (`python-docx`, `pypdf`, `pypdfium2`, `numpy`, `Pillow`) is
missing, so a run without it passes while checking nothing (the backend virtualenv does not have it). With
`VERDICTUM_SAMPLES_STRICT=1` (`samples/source/tests/conftest.py`) a missing package stops the run with an error
instead; CI sets it. To run them:

```bash
python -m pip install -r samples/source/requirements.txt   # in a separate virtualenv
VERDICTUM_SAMPLES_STRICT=1 python -m pytest samples/source/tests -q   # from the repository root
```

Separately, `backend/tests/test_demo_sample_fixtures.py` checks the demo provider's hand-authored fixtures
against the real files in `samples/`, and is skipped if `samples/` is not present; `test_demo_sample_fixtures_in.py`
does the same for the Indian fixtures and `samples/in/`.

## 9. How to run the tests

| Goal | With `make` (Git Bash on Windows) | Without `make` |
|---|---|---|
| All unit/integration tests | `make test` | both rows below |
| Backend on SQLite | `make test-backend` | `cd backend && .venv/Scripts/python.exe -m pytest -q` |
| One backend module or test | `make test-backend ARGS="-k test_mfa"` | `… -m pytest tests/test_mfa.py -q` or `-k name` |
| Backend with coverage | – | `cd backend && .venv/Scripts/python.exe -m pytest -q --cov --cov-report=term` |
| Backend on PostgreSQL | `make test-pg` / `make test-pg ARGS="-m postgres"` | `bash deploy/scripts/test-pg.sh [pytest args]` |
| Frontend | `make test-frontend` | `cd frontend && npm test` (watch mode: `npm run test:watch`) |
| Language end-to-end check (needs a running stack, an India-profile and a Hungarian firm admin) | – | `VERDICTUM_SMOKE_PASSWORD=… VERDICTUM_SMOKE_HU_PASSWORD=… python deploy/scripts/smoke_languages.py --base-url http://localhost:8080 --email <IN admin> --hu-email <HU admin>`: uploads `samples/in` and a Hungarian scan over the API and prints a PASS/FAIL table (OCR, labels, warnings, change of language, search, tenant isolation) |
| Lint, types, security | `make lint`, `make typecheck`, `make security` | see [§7](#7-static-analysis-and-dependency-scanning) |
| OCR self-test (Hindi/Marathi proof pages) | `make ocr-smoke` (builds the api image as `verdictum-indic-verify/api:indic` and runs it there) | `cd backend && .venv/Scripts/python.exe -m verdictum.ocr_selftest --fixtures ../samples/ocr-smoke` (needs Tesseract with `hun`, `eng`, `hin`, `mar`; [Development §9](development.md#9-ocr-tesseract-on-a-developer-machine)) |
| Browser screenshots (needs a running stack with the demo seed) | – | `cd frontend && npx playwright install chromium`, then `E2E_BASE_URL=http://localhost:8080 npm run screenshots` (English set); the Hungarian set is overwritten only with `E2E_OVERWRITE_HU_SET=1 npm run screenshots:hu`; the Indian firm's sets: `npm run screenshots:in`, `screenshots:in:hi`, `screenshots:in:mr` ([`frontend/e2e/README.md`](../frontend/e2e/README.md)) |
| Functional browser journeys (needs a running, freshly seeded stack with the demo provider, a worker and `VERDICTUM_RATE_LIMIT_ENABLED=false`; not the stack used for the screenshots; one run at a time per stack) | – | `cd frontend && npx playwright install chromium`, then `npm run e2e` (or `npm run e2e:functional`; default target `http://localhost:5173`, `E2E_BASE_URL=http://localhost:8080` for the compose stack); one journey with `npm run e2e -- --grep "07 switcher"`; with `E2E_CLI` set to the stack's `python -m verdictum.cli` command (for the compose stack `docker compose -p <project> --env-file <file> exec -T api python -m verdictum.cli`) journey 11 also checks an expired link and journey 15 the doubled lock up to 4 hours; with `E2E_MAIL_API` set to a mail catcher that receives the stack's e-mail (`http://127.0.0.1:8025`, the compose profile `mail`) journey 38 also reads its batch-draft e-mails; in Firefox and WebKit too: `npx playwright install firefox webkit`, then `npm run e2e:browsers`; parallel runs from one checkout need an `--output` folder each ([§6.1](#61-functional-browser-journeys-playwright), [`frontend/e2e/README.md`](../frontend/e2e/README.md#functional-journeys)). In CI against the Docker stack: `gh workflow run browser-journeys.yml --ref <branch>` (or *Actions > Browser journeys > Run workflow*) ([§10](#10-ci-pipeline)) |
| Screenshot baselines of key screens (needs a running stack with the demo seed and the demo provider; a test stack, not at the same time as the journeys; by hand, and in CI with the journeys) | – | `cd frontend && npm run e2e:visual` (compares; one screen with `-- --grep "draft editor"`); after an intended change of a covered screen or a new Playwright version, `npm run e2e:visual:update` writes new baselines of this platform, to review and commit, and `gh workflow run browser-journeys.yml --ref <branch> -f run=update-linux-baselines` new Linux baselines (the artifact `visual-baselines-linux`; `-f run=screenshots-only` compares with them) ([§6.2](#62-screenshot-baselines-of-key-screens-playwright-visual), [`frontend/e2e/README.md`](../frontend/e2e/README.md#screenshot-baselines-visual)) |

(On macOS/Linux use `.venv/bin/python` instead of `.venv/Scripts/python.exe`.)

Practical notes:

- The full backend suite takes several minutes (about 17 minutes was measured on a busy Windows development
  machine). Use `-k` or a module path while iterating.
- Without Tesseract, the eight real-OCR tests are skipped (the Hungarian invoice scan, the fragmented Marathi text
  layer, the Shree-Lipi text layer of a Marathi proof page, the four Hindi/Marathi OCR proof pages and the OCR
  self-test). CI installs Tesseract with `hun`, `eng`, `hin` and `mar` as in the Docker image (for `hin` the
  pinned `tessdata_best` `script/Devanagari` model, [§3.3](#33-real-tesseract-tests-and-the-ocr-proof)), so they
  run there, except `mr_inkspread`, which needs the cross-check model `mar_best` that only the image has so far
  ([FU-66](follow-ups.md#fu-66-the-marathi-cross-check-model-and-the-journey-count-in-ci)).
- Without LibreOffice, the real-LibreOffice test of the PDF export is skipped
  ([§3.4](#34-the-real-libreoffice-test-of-the-pdf-export)); CI installs no LibreOffice, so it is skipped there too.
- Tests never need network access or an API key.
- `user.type` re-renders a controlled form, in most tests the whole page, once per character: about 0.1 s per
  character in the template editor and the draft editor, about 40 ms on the sign-in page and in the account and
  new-draft forms, several times that on a loaded machine. That took the template editor tests over the 15-second
  timeout ([FU-11](follow-ups.md#fu-11-make-the-slow-template-language-test-reliable-under-load)) and the
  sign-in tests to 13 s ([FU-18](follow-ups.md#fu-18-keep-the-slowest-frontend-tests-clear-of-the-timeout)), both
  fixed on 2026-11-02. Enter text in one input event with `enterText(user, field, text)` from
  `frontend/src/test/utils.tsx` (it clicks the field, then pastes); keep `user.type` or `user.keyboard` only where
  the keys themselves are under test (Enter that submits, a code field that moves on or submits by itself, a
  number field that refuses a key). If a test still times out on a loaded machine, rerun its file alone, or the
  suite with fewer workers (`cd frontend && npx vitest run --maxWorkers=3`), before treating it as a failure.
- In a git worktree, run the backend tests with `PYTHONPATH` set to the worktree's `backend/`
  ([Development §14.3](development.md#143-working-in-a-git-worktree)).

## 10. CI pipeline

`.github/workflows/ci.yml` runs on pushes to `main`/`master`, on every pull request and on manual dispatch. The
workflow token is read-only (`permissions: contents: read`), runs of the same ref cancel each other
(`concurrency` with `cancel-in-progress`), checkouts use `persist-credentials: false`, and every third-party
action is pinned to a full commit SHA. Python 3.12 and Node 24 are used.

To save GitHub Actions minutes (private repository, 2,000 free minutes a month; the product owner's choice of
2026-11-02), the `changes` job decides what runs: a change that touches only `docs/` or top-level `*.md` files runs
only `docs`; any other change runs `backend`, `samples`, `frontend` and `docker`, and on pushes to `main` and
manual runs also `backend-postgres`. A commit whose message contains `[skip ci]` starts no run.

```mermaid
flowchart LR
    T["push to main or master<br/>pull request<br/>manual dispatch"] --> C["changes"]
    C -- "docs only" --> DOC["docs"]
    C -- "code" --> B["backend"]
    C -- "code, not a pull request" --> BP["backend-postgres"]
    C -- "code" --> S["samples"]
    C -- "code" --> F["frontend"]
    B --> D["docker"]
    F --> D
```

| Job | Runs on | Steps |
|---|---|---|
| **changes** (`Changes`, 5 min) | Ubuntu | Full checkout; `git diff --name-only` against the pull request's base or the push's previous commit; `code=false` when every changed file is under `docs/` or a top-level `*.md` file, else (also for an unknown range or an empty diff) `code=true` |
| **docs** (`Docs check`, 10 min; only when `code=false`) | Ubuntu | `pip install -e ".[dev]"`; `pytest -m docs` (the backend tests that read `README.md` and `docs/`) |
| **backend** (`Backend`, 30 min) | Ubuntu + `postgres:17-alpine` service | Install Tesseract (`hun`, `eng`, `hin`, `mar`, as in the image); `pip install -e ".[dev]"`; ruff check and format check; mypy; bandit; pip-audit; create the roles with `deploy/postgres/init/01-roles.sh`; as the owner role `alembic upgrade head`, `alembic check` (no drift between models and migrations), `alembic downgrade base`, `alembic upgrade head`; pytest on SQLite in parallel (`-n auto`, pytest-xdist) with coverage (`--cov-report=xml`); pytest `-m postgres` against the service (superuser URL, fresh `verdictum_test` database); upload `coverage.xml` as the `backend-coverage` artifact (14 days) |
| **backend-postgres** (`Backend (full suite on PostgreSQL)`, 30 min; pushes to `main` and manual runs only) | Ubuntu + `postgres:17-alpine` service | `pip install -e ".[dev]"`; the whole pytest suite with `VERDICTUM_TEST_DATABASE_URL` set (no Tesseract installed here, so the seven real-OCR tests are skipped; with the SQLite-only golden comparison of digit-free search results that makes 8 skips) |
| **samples** (`Sample documents`, 15 min) | Ubuntu | `pip install -r samples/source/requirements.txt`; `pytest samples/source/tests` with `VERDICTUM_SAMPLES_STRICT=1` (missing tooling fails the job instead of skipping the tests) |
| **frontend** (`Frontend`, 20 min) | Ubuntu, Node 24 | `npm ci --ignore-scripts`; lint; typecheck; unit tests; production build; `npm audit --audit-level=high --omit=dev` |
| **docker** (`Container images`, 40 min; needs `backend` and `frontend`) | Ubuntu + Buildx | `docker compose --env-file .env.example config`; build the backend image; check that its `tesseract --list-langs` lists `hun`, `eng`, `hin` and `mar` (the image build itself fails without `mar_best`), then run `python -m verdictum.ocr_selftest --fixtures /fixtures` in it (no network, read-only root, tmpfs `/tmp`, no capabilities; `samples/ocr-smoke` mounted read-only; the sanity gates and, since phase 4, the manifest thresholds: gate CER at most 0.03 on `hi_clean` and `mr_clean`, the required tokens of `mr_clean`, and since 2026-12-11 gate CER at most 0.04 and the six tokens of `mr_inkspread`, read with the Marathi cross-check); build the web image (both with the GitHub Actions cache); Trivy scan of both images (fail on fixable CRITICAL; secret-scan allow-list in `.github/trivy-secret.yaml`); **compose smoke test** in production mode with freshly generated secrets: start the stack, wait for `/api/ready` through Caddy on port 8080, assert the CSP header, `frame-ancestors 'none'`, `X-Content-Type-Options: nosniff`, no `Server` header, and that `migrate` exited with code 0; dump logs and tear down with `down -v` |

**Browser journeys.** A second workflow, `.github/workflows/browser-journeys.yml` (*Browser journeys*, since
2026-11-05; the product owner's choice "Weekly and by hand please",
[FU-24](follow-ups.md#fu-24-run-the-functional-playwright-suite-in-ci)), runs the whole `functional` project of the
Playwright journeys ([§6.1](#61-functional-browser-journeys-playwright)) in Chromium: on every pull request that
changes code (since 2026-11-17, the owner's rule of 2026-11-17 "every code change should trigger this
test/playwright", [USER_DECISIONS.md](design/indic/USER_DECISIONS.md); the same rule as the `changes` job, so a pull
request that touches only `docs/` or top-level `*.md` files does not run it), weekly on Monday at 03:17 UTC on
`main`, and on manual dispatch (*Run workflow* on any branch, or `gh workflow run browser-journeys.yml`); not on
pushes to `main`, whose pull request ran it on the same code. Until 2026-11-17 it ran on a pull request only when
that changed the workflow file. A run of the 51 journeys and the five key screens takes about 19 minutes, so each
code pull request costs about 19 more GitHub Actions minutes. Firefox and WebKit do not run
there (the owner's answer "13a" of 2026-11-05). Since pull request #62 the stack runs with
`VERDICTUM_RATE_LIMIT_ENABLED=false` (the journeys make a fresh user each, the owner's answer "6b") and the job sets
`E2E_CLI` to the stack's `docker compose … exec -T api python -m verdictum.cli`, so journey 11 also checks an
expired invitation link, and since 2026-11-12 journey 15 the doubled sign-in lock up to its 4-hour cap. Its stack
has no mail catcher, so journey 38's e-mail step is skipped there with its annotation. It has the
same read-only token, `concurrency` and SHA pinning as `ci.yml`. Since 2026-11-13
([FU-33](follow-ups.md#fu-33-linux-baselines-of-the-key-screens-and-a-ci-run)) it first compares the five key
screens of the `visual` project with their Linux baselines on the freshly seeded stack
([§6.2](#62-screenshot-baselines-of-key-screens-playwright-visual)), then runs the journeys also when a screen
differs; either failing fails the run. A run by hand chooses with the input `run`: `journeys-and-screenshots`
(the default, as the weekly run and pull requests), `screenshots-only`, or `update-linux-baselines` (writes the
five Linux baselines instead of comparing them and uploads them as the artifact `visual-baselines-linux`, 5
days). Its runner image is pinned, `ubuntu-26.04`, because the Linux baselines belong to it.

| Job | Runs on | Steps |
|---|---|---|
| **journeys** (`Browser journeys`) | Ubuntu 26.04 (pinned since 2026-11-13) + Buildx, Node 24 | Build the backend and web images (reading, not writing, the GitHub Actions cache of `docker`); a `.env` from `.env.example` in its local evaluation profile (`VERDICTUM_ENV=development`, `http://localhost:8080`, the demo provider; since pull request #62 with `VERDICTUM_RATE_LIMIT_ENABLED=false`) with freshly generated secrets, masked in the log; `docker compose up --wait`; the demo seed (`--profile demo run --rm seed`); `npm ci --ignore-scripts`; `npx playwright install --with-deps chromium`; since 2026-11-13 the five key screens (`npm run e2e:visual -- --output=test-results-visual` with `PLAYWRIGHT_HTML_OUTPUT_DIR=playwright-report-visual`; with `update-linux-baselines` `npm run e2e:visual:update` and the upload of the artifact `visual-baselines-linux` instead); `E2E_BASE_URL=http://localhost:8080 npm run e2e` (since pull request #62 with `E2E_CLI`; `CI` set: one retry, `forbidOnly`, the HTML report; not with `screenshots-only` or `update-linux-baselines`); on a failure upload `frontend/playwright-report/`, `frontend/test-results/` and the two folders of the screens as the `browser-journeys-report` artifact (5 days) and print the stack's logs; always `down -v` |

**First run (2026-11-05, on pull request #60): passed in 4 min 32 s**, about 5 billed minutes, half the estimate
of FU-24: the image builds 55 s (from the cache of `ci.yml`), the stack start and the demo seed 44 s, `npm ci` and
Chromium with its system packages 55 s, the ten journeys 1 min 26 s (10 passed, no retry), the clean-up 2 s.

**Checks after the merge of pull request #60 (2026-11-05):**

- a run by hand on `main` passed in 5 min 34 s, the ten journeys in 1.7 min;
- a run by hand on a throwaway branch with one deliberately broken label in journey 09 failed as intended (1
  failed, 9 passed; the failing journey retried once) and uploaded the artifact `browser-journeys-report` (8.9 MB)
  with the HTML report and, for both attempts, `trace.zip`, the failure screenshot and `error-context.md`; the
  throwaway branch and the artifact were deleted afterwards;
- the `main` run of `ci.yml` after the merge passed, the full suite on PostgreSQL included.

**First run of the 47 journeys (2026-11-06, on pull request #62): passed in 15 min 56 s**, about 16 billed minutes a
run, so about 64 to 80 of the 2,000 free minutes a month when weekly (the question "23" estimated 130 to 170): the
image builds 1.5 min (from the cache of `ci.yml`), the stack start and the demo seed 41 s, `npm ci` and Chromium with
its system packages 58 s, the 49 tests 12.0 min (49 passed, no retry, journey 11's `expire-invitation` step through
`E2E_CLI` included), the clean-up 1 s. Locally on the Docker stack the whole suite took 15.4 minutes the same day.

**First runs with the screenshot baselines (2026-11-13, FU-33, runs by hand on its branch):**

- `update-linux-baselines` passed in 3 min 20 s (the five screens in 14.2 s) and uploaded the five Linux
  baselines, which were looked at and committed;
- `journeys-and-screenshots` with them, on another runner, passed in 18 min 56 s: the five screens in
  21.1 seconds, then the 51 journey tests (49 journeys; all passed, no retry) in 14.3 min;
- `screenshots-only` on a throwaway branch with the brand navy one shade lighter (`primaryShade` light 6 in
  `frontend/src/theme.ts`) failed as intended (4 of the 5 screens on both attempts; the dark sign-in page passed)
  and uploaded the artifact `browser-journeys-report` with each screen's expected, actual and diff image and the
  HTML report; the throwaway branch and the artifact were deleted afterwards. Its first attempt stopped at a Docker
  Hub error (`502 Bad Gateway` while building the web image) and passed that step when rerun.

The equivalent of each job was run locally during development (the numbers in [§1](#1-summary); the compose
stack was brought up in production mode and checked by hand). Trivy runs only in CI. The screenshot specs run only
by hand. The journeys run on every pull request that changes code since 2026-11-17; every code change also runs them
locally before its push, on a freshly seeded stack of its own ([§9](#9-how-to-run-the-tests)).

**Latest run (2026-10-26, 21:05-21:17 UTC, the commit of the phase 4 close-out): all five jobs passed.**

- `backend`: 2,174 passed and 54 skipped on SQLite (the seven real-OCR tests ran), coverage 95 %; then the
  `-m postgres` step: 54 passed.
- `backend-postgres`: 2,220 passed, 8 skipped.
- `samples`: 94 passed.
- `frontend`: 780 tests passed in 53 files; the production build succeeded.
- `docker`: the api image lists all four models; the OCR self-test passed every gate ("all gates passed (3
  fixtures)", [§3.3](#33-real-tesseract-tests-and-the-ocr-proof)); Trivy and the compose smoke test passed.

**Dependabot** (`.github/dependabot.yml`) proposes weekly updates for pip, npm, GitHub Actions, the Dockerfile
base images and the compose `postgres` image; each update PR goes through the same pipeline
([Operations §9](operations.md#9-dependency-and-image-updates)).

## 11. Test data

All test data is synthetic. No real client documents or personal data are used anywhere.

| Data | Location | Used by |
|---|---|---|
| Fictional sample case (5 documents: contract PDF, handover DOCX, image-only scanned invoice PDF, e-mail export DOCX, payment demand PDF) with `manifest.json` (upload order, key facts, verbatim sentences and their locations, timeline) | `samples/` | Demo fixtures, `test_demo_sample_fixtures`, ingestion tests, the functional browser journeys 02, 04, 34, 35, 37 and 38 (uploaded through the browser or the API), manual demos |
| Fictional Indian sample case (5 documents in English, Hindi and Marathi: legal notice PDF, delivery receipt DOCX, image-only scanned cheque return memo PDF, reply notice DOCX, statement of account DOCX) with its own `manifest.json` | `samples/in/` | Indian demo fixtures, `test_demo_sample_fixtures_in`, `test_seed`, `smoke_languages.py`, the functional browser journeys 33, 40 and 41, manual demos |
| Hindi and Marathi OCR proof pages with ground truth and the gates in `manifest.json` | `samples/ocr-smoke/` | `python -m verdictum.ocr_selftest`, the real-Tesseract tests ([§3.3](#33-real-tesseract-tests-and-the-ocr-proof)) |
| OCR ground truth for the scanned invoice and the scanned Indian memo | `samples/source/ocr_ground_truth/`, `samples/source/in/ocr_ground_truth/` | Sample checks; comparing OCR output |
| Copies of two sample documents (contract PDF, handover DOCX) and `builders.py`, which generates PDF, DOCX and ZIP inputs (including hostile ones) in memory; the Chrome-printed Marathi PDF with a fragmented text layer and its source (`deva/`); `shree_lipi.py`, which encodes the sample sentences in Shree-Dev-0714 glyph codes for the Shree-Lipi fixtures | `backend/tests/fixtures/ingestion/` | Ingestion and validation tests |
| Golden snapshots of the Hungarian demo outputs (analysis, Q&A, drafts) and of search results for queries without Devanagari digits, each recorded before the change it guards | `backend/tests/golden/` | `test_demo_analysis`, `test_demo_qa`, `test_drafts_demo`, `test_search_service` |
| Demo provider fixtures (facts, issues, evidence, documents; `sample_case_*` for the Hungarian case, `in_sample_case_*` for the Indian one) | `backend/verdictum/ai/demo/fixtures/*.json` | Demo mode and its tests |
| Factory data | `backend/tests/factories.py` | Every backend test |
| Demo seed data: two fictional Hungarian firms, users (`…@kovacs-tarsai.example`, `admin@horvath-legal.example`), categories, templates, cases and the sample case with AI content; the fictional Indian firm (`…@deshpande-advocates.example`) with the Indian sample case | `backend/verdictum/seed/` ([Development §7.1](development.md#71-demo-data)) | `test_seed.py`, the screenshot specs, the functional browser journeys (the accounts of all three firms, both sample cases, firm B's case, settings and budget; [§6.1](#61-functional-browser-journeys-playwright)), demos |
| Frontend fixtures | `frontend/src/test/fixtures.ts`, `features/*/__tests__/*Fixtures.ts` | Component and page tests |

The sample documents are deliberately imperfect (unproven dates, oral extra-work orders, contradictions) so the
guided analysis has real findings to make; see `samples/README.md`.

## 12. Coverage

Backend coverage is measured with `pytest-cov` (`[tool.coverage.run]` in `backend/pyproject.toml`: source
`verdictum`, **branch coverage on**).

| Measurement | Local, 2026-10-17 (Windows, full suite on SQLite, 1,179 passed / 36 skipped) | CI `backend` job, 2026-10-26 (Ubuntu, SQLite, Tesseract installed, 2,174 passed / 54 skipped) |
|---|---|---|
| Statements | 9,994, of which 430 not executed | 13,538, of which 484 not executed |
| Branches | 2,504, of which 283 only partially taken | 3,556, of which 337 only partially taken |
| **Total (statements and branches combined)** | **94 %** | **95 %** |
| Modules with 100 % | 39 of 88 | not recorded |
| Lowest modules | `services/admin.py` 81 %, `services/ingestion/extract_docx.py` 81 %, `api/invitations.py` 87 %, `jobs.py` 88 %, `main.py` 88 %, `services/ingestion/extract_pdf.py` 88 %, `db.py` 89 %, `services/search.py` 89 % | not recorded |

Part of the gap in `db.py`, `jobs.py` and `services/search.py` is PostgreSQL-only code (the RLS tenant hook,
`FOR UPDATE SKIP LOCKED` claiming, PostgreSQL full-text search), which is exercised by the PostgreSQL runs but not
counted in these SQLite measurements. The environment-gated tests were skipped in both runs (36 locally; in CI the 54
PostgreSQL tests, which run in the job's next step without coverage).

To reproduce:

```bash
cd backend
.venv/Scripts/python.exe -m pytest -q --cov --cov-report=term       # add --cov-report=html for htmlcov/
```

CI produces `coverage.xml` on every run of the `backend` job and uploads it as the `backend-coverage` artifact.
The CI runs on GitHub Actions (Ubuntu, with Tesseract installed) report **95 %** total coverage for
`--cov=verdictum` (the right-hand column above is the run of 2026-10-26), slightly above the local Windows
measurement. No minimum coverage threshold is enforced.
Frontend coverage is not measured.

## 13. Gaps and next steps

This table lists what is not tested or measured yet. Defects that were found but not fixed yet are in
[open-bugs.md](open-bugs.md) (the misread cheque number on the Hindi OCR proof page, OB-1, was fixed on 2026-11-03
with another Hindi model; since the fix of OB-19 on 2026-11-12 the browser journeys allow-list no accessibility defect);
follow-up work, including test work, is in [follow-ups.md](follow-ups.md).

| Gap | Why it matters | Next step |
|---|---|---|
| **Functional browser journeys run in CI in Chromium only, and leave some workflows out.** Since 2026-11-05 the journeys of [§6.1](#61-functional-browser-journeys-playwright) (49 since 2026-11-12) drive accounts and sign-in, administration, cases, documents, analysis, Q&A, drafting, the Indian demo firm, the Hindi and Marathi interface, phone widths and accessibility, in CI against the Docker stack weekly and by hand, and since 2026-11-17 on every pull request that changes code ([§10](#10-ci-pipeline)). Firefox and WebKit run by hand only (`npm run e2e:browsers`); all journeys passed there on Windows on 2026-11-13 (lockout journey 15 in Chromium only). How screens look is compared for five key screens only (since 2026-11-12 by hand, since 2026-11-13 also in the same CI runs with Linux baselines; [§6.2](#62-screenshot-baselines-of-key-screens-playwright-visual), [FU-26](follow-ups.md#fu-26-compare-a-few-key-screens-with-screenshot-baselines), [FU-33](follow-ups.md#fu-33-linux-baselines-of-the-key-screens-and-a-ci-run)): no other screen, language or phone width. Not driven in a browser: the budget alert e-mails (they need a charged usage row, and the demo provider costs nothing; the batch-draft e-mail is read by journey 38 since 2026-11-12, only on a stack with a mail catcher, not in CI, [FU-27](follow-ups.md#fu-27-check-the-batch-draft-e-mail-in-a-mail-catcher)); Safari on macOS ([FU-28](follow-ups.md#fu-28-run-the-journeys-in-safari-on-macos)); the firm's AI vision switch and a scan read by AI vision only on a stack with `VERDICTUM_OCR_VISION_FALLBACK=true`, not in CI (journey 50 since 2026-11-12, with the demo provider's simulated reading, [FU-30](follow-ups.md#fu-30-the-firms-ai-vision-switch-on-a-test-stack)), and AI vision on a real low-confidence Tesseract reading (no fixture reads below the threshold); the server's own upload size limit (it would send over 25 MB per run; the refusals that need special files are driven since 2026-11-12, [FU-31](follow-ups.md#fu-31-upload-refusals-that-need-special-files)); and smaller items: the *Copy* buttons (clipboard permissions differ per browser), the retry of analysis and draft jobs and the `job_not_retryable` reasons other than `not_failed`, the usage page's daily chart switch, cut-off answers and batch badge, the 366-day period limit, pagination of the case list and the job monitor, `409` conflicts while an analysis or a re-processing is running, *Mark as reviewed* on starter templates and reactivating a template, an expired or failed batch, revising every AI section at once, the administration pages in Hindi and Marathi, the admin's own *Revoke sessions* and an Indian account as a second account in the switcher | Since 2026-11-17 a change that breaks a journey (a renamed label, a route, a cookie path, the message between tabs) is caught by the pull request's own CI; a defect that shows only in Firefox, WebKit or Safari, or in a workflow without a journey, is not, and the items left out are tested only through the API and in components | Every new feature ships with a journey or a journey step, and every code change runs the suite locally before its push (the owner's rule of 2026-11-17, [USER_DECISIONS.md](design/indic/USER_DECISIONS.md)), and the screenshot baselines after a change to a key screen's look; `npm run e2e:browsers` by hand after a change that may differ per browser; the follow-up FU-28. Each CI run costs about 19 GitHub Actions minutes per code pull request (the owner chose weekly and by hand on 2026-11-05, [FU-24](follow-ups.md#fu-24-run-the-functional-playwright-suite-in-ci), and every code pull request on 2026-11-17) |
| Hearing diary and calendar (India profile, 2026-11-16): what no test drives | Covered by the backend suites (the API, each user's own calendar, the evening and the morning reminder pass and their jobs, the firm's reminder times, the `.ics` writer, migrations `0007` to `0011` with their RLS, the Indian seed), by Vitest in jsdom (the *Hearings* tab with *Add to my calendar*, its dialog, the *Calendar* page with its empty calendar and the subscription link, the *Hearing reminders* card of *Admin › Settings*, the court details with *Check on eCourts*, the dialog *Details from eCourts* with its reader of the page text, the bookmarklet and the receiving page, the *Next hearing* column, the reminder switches) and by journey 51 (the date and time pickers, the month grid, the `.ics` downloads, a viewer, a second member adding the case to their own calendar and, with `E2E_CLI` and `E2E_MAIL_API`, the evening and the morning reminder e-mails in a mail catcher; passed on the Docker stack on 2026-11-17). The Indian screenshots 14 and 15 were captured on 2026-11-17. Not driven at all: an `.ics` file imported into Google Calendar or Outlook, a calendar app subscribed to the private link (FU-48), the reminder e-mails through a real mail provider, and a real eCourts page (FU-47: the reader was written from the published layout of the case status pages and tried on fictional pages only; the bookmark was dragged to no real bookmarks bar) | [FU-45](follow-ups.md#fu-45-a-browser-journey-and-screenshots-of-the-hearing-diary-and-calendar) |
| AI budget alert, batch-draft and hearing reminder e-mails not sent through a real mail server | The SMTP code (`services/mail.py`) is tested in the backend only against a fake `smtplib`: STARTTLS, implicit TLS, sign-in, time-outs, `4xx` and `5xx` replies. Since 2026-11-12 journey 38 reads the batch-draft e-mails a stack sent over plain SMTP to a Mailpit catcher (with `E2E_MAIL_API`, run by hand; the CI stack of *Browser journeys* has no catcher, [FU-27](follow-ups.md#fu-27-check-the-batch-draft-e-mail-in-a-mail-catcher)). Delivery to a real mailbox, spam filtering, STARTTLS and sign-in against a real provider were not observed, and the budget alert e-mails reach no catcher from a browser (the demo provider costs nothing) | Send a test alert through the chosen provider before go-live ([deployment.md §5.10](deployment.md#510-outgoing-e-mail-smtp)); the catcher in the CI runs of *Browser journeys* would need a change to its workflow (a `mailpit` service and `E2E_MAIL_API`) and a little more of their time, now on every code pull request |
| Switching accounts not driven with an account of another interface language | Switching between several signed-in accounts (2026-11-04) is tested with the backend suites (SQLite and PostgreSQL), with Vitest in jsdom (an in-memory `BroadcastChannel`, `src/test/broadcastChannel.ts`), and in Chromium by journeys 07 (two tabs, the stale tab, *Sign out of all accounts*), 18 (*Continue as*, the three-account limit, the hand-over on *Sign out*) and 46 (the phone drawer's account entries), with accounts of the two Hungarian firms; 07 also passed in Firefox and WebKit. Not driven: an Indian firm's account, whose interface language differs, as a second account (screenshots 24 to 26 show it, without assertions on the language after the switch). A switch by hand on 2026-11-16 between the Marathi advocate and an English account found the notice after the switch in the previous account's language ([OB-25](open-bugs.md#ob-25-the-notice-after-a-switch-of-accounts-is-in-the-previous-accounts-interface-language)), fixed the same day and covered in Vitest (`layout/__tests__/AppLayout.test.tsx`), not yet in a browser | Add the Indian firm's advocate as the second account in a journey, asserting the language of the notice |
| Phone widths checked in portrait only | Journeys 45 and 46 run at 390 × 844 and 360 × 740 with touch (since 2026-11-05, the owner's answer "14b"): the drawer, the user menu, a case, the viewer and no horizontal scroll on the main pages, in CI weekly and, since 2026-11-17, on every code pull request. Not checked: landscape, widths under 360 px, and Firefox's phone layout (it has no mobile emulation) | Add a size to `PHONE_SIZES` in `frontend/e2e/functional/phone.spec.ts` when a smaller or a landscape screen matters |
| Accessibility scan not of every page in every language | Since 2026-11-05 journeys 47 and 48 run axe-core (WCAG 2.0 to 2.2 A and AA, contrast included) and their own checks on the main pages in English and on a few pages in Hungarian, Hindi and Marathi, light and dark, failing on critical, serious and moderate violations. No violation is allow-listed since 2026-11-12, when the four `label-content-name-mismatch` cases were fixed: the user menu's, OB-16, the analysis steps', [OB-17](open-bugs.md#ob-17-the-analysis-steps-accessible-names-leave-out-the-step-number-their-icon-shows), the draft history's version buttons', [OB-18](open-bugs.md#ob-18-the-version-buttons-of-a-drafts-history-are-named-view-vn-but-show-vn-and-the-source), and four Hungarian names that used another form of the visible word, [OB-19](open-bugs.md#ob-19-hungarian-törlés-in-the-documents-table-is-named-with-another-word-form) (three of them on pages the journeys do not audit in Hungarian: a case team, the pending invitations and the job monitor); the administration pages are audited in English and the settings in Hungarian only, and no screen reader or keyboard-only user has tried the app | Audit more pages per language (the administration pages in Hungarian, Hindi and Marathi); a manual check with a screen reader |
| No real-Claude evaluation | All AI tests are offline; answer quality, latency, cache hit rates and real costs are unmeasured | An evaluation set on the sample case and anonymised real matters, run against the Claude API |
| Bedrock path not exercised | Only unit tests with fakes; `boto3`/`botocore` are missing from the image | Add the dependencies and an opt-in integration test |
| Batch drafting not run against the real Message Batches API | No paid call was allowed (the product owner, 2026-11-03: "I do not want to spend money as of now"). The request the SDK sends and the parsing of every result type are tested with a real `anthropic.Anthropic` on a mock HTTP transport (`test_ai_batch_provider.py`), the job flow with the demo provider and a fake batch provider (`test_drafts_batch.py`); how long real batches take, how often the 1-hour cache is read between sections and the real cost per draft are unmeasured | One batch draft of the sample case on a test key, with the usage rows compared to [AI costs §5.6](ai-costs.md#56-batch-drafting), before a firm switches batch drafting on |
| Hungarian legal content not reviewed by a lawyer | Templates and demo fixtures are fictional and unreviewed | Review by a Hungarian lawyer |
| Indian legal content not reviewed by an advocate | The India prompts, the 25 starter templates (the sixteen court papers for the Debts Recovery Tribunal of 2026-12-11 included), the taxonomy and the Indian demo fixtures are unreviewed; their statutory references carry "verify" tags, and the Hindi and Marathi texts are machine-written | Review by an Indian advocate (a Maharashtra advocate for the Marathi complaint) before any non-demo use |
| No native-speaker review of Hindi and Marathi | The Hindi and Marathi UI bundles are machine translations (shown with the *MT* badge), and the word lists behind Devanagari search, chunking and the negation guard (`backend/verdictum/text/lexicon.py`) were written without a native speaker. Devanagari search (the `simple` configuration with a light stemmer) has not been evaluated on real queries | Native-speaker review per language before a client demo in India ([Translations](translations.md)); a search evaluation with native speakers |
| No OCR benchmark on real scans | The OCR proof, the threshold sweep and the demo memo are synthetic renders of fictional text in one font ([§3.3](#33-real-tesseract-tests-and-the-ocr-proof)); stamps, handwriting, phone photos and other fonts are unmeasured. Since 2026-12-11 Marathi OCR was measured locally on 15 real pages of one pilot user (159 lines of 5 pages corrected by hand, not in the repository; [OB-33](open-bugs.md#ob-33-marathi-ocr-reads-the-letter-va-as-ba-on-photocopied-scans)), not on a corpus, and Hindi scans not at all. The Hindi/Marathi threshold 83 (confirmed by the product owner on 2026-10-27) rests on that synthetic sweep, and mean confidence misses some poor readings (8 of 68 in the sweep, dropped lines among them). The sweep used the Debian `hin` model; the Devanagari model that reads Hindi since 2026-11-03 was checked on only 16 degraded renders of one page | A corpus of anonymised real Hindi and Marathi scans with ground truth; run the self-test and the sweep on it |
| Token estimate for Devanagari not calibrated | The context budget counts one token per Devanagari code point (and `ceil(len / 3)` for Latin text). The estimate is conservative, so a large Hindi or Marathi case may be truncated earlier than needed | Count the tokens of the Indian demo case with the token-counting API (needs an API key and the product owner's go-ahead) and adjust `estimate_tokens` |
| Fragmented text layers stay fragmented without Tesseract | On a deployment without Tesseract (or with `VERDICTUM_OCR_ENGINE=none`), a fragmented or legacy-font Hindi or Marathi text layer is kept and only flagged `text_layer_suspect`, which hurts search and quoting on those pages; a re-read below the threshold also keeps the layer | Run the Docker image, which has Tesseract; a join heuristic for split clusters could be evaluated on real PDFs |
| No real Shree-Lipi PDF yet | The Shree-Lipi check is calibrated on synthetic Shree-Dev-0714 encodings of the sample sentences (the fixture encoder holds only the codes they use); other Shree-Lipi fonts and real files may differ | Add a PDF typed with a real Shree-Lipi font by a Maharashtra office as a test fixture, with fictional (or fully anonymised) content |
| No independent penetration test or dedicated security review | Automated security tests are not a substitute | Commission one before production use |
| No load or performance tests | Throughput and limits of a single host are unknown | Load test uploads, ingestion and concurrent AI jobs |
| Frontend coverage not measured | Unknown blind spots in the UI | Add a coverage provider to Vitest |
| Full suite on PostgreSQL runs as the URL's role | RLS is covered only by the dedicated tests | Optional conftest mode that migrates and connects as an application role |
| Automatic TLS on a real domain and the backup restore of files not exercised in tests | Verified manually only (local TLS, database restore) | Restore drills in operations ([Deployment §11](deployment.md#11-backup-and-restore)) |

## 14. Writing new tests

- Every new feature ships with unit tests (pytest for the backend, Vitest for the frontend) and a functional journey,
  or a step in an existing one, that drives it in the browser; a feature without a screen of its own (a worker job,
  an e-mail, a CLI testing aid) gets a journey step that checks its visible effect (an e-mail in the Mailpit catcher,
  a page that shows the result, an audit entry). Every code change runs the affected unit tests and the full journeys
  on a freshly seeded stack of its own before its push, and CI runs the journeys on its pull request (the owner's rule
  of 2026-11-17, [USER_DECISIONS.md](design/indic/USER_DECISIONS.md); [§10](#10-ci-pipeline)).
- Put backend tests in `backend/tests/test_<area>.py`; use the `client`/`make_client`, `db` and factories rather
  than building objects by hand. Mark PostgreSQL-only tests with `@pytest.mark.postgres` (`--strict-markers`
  rejects unknown markers).
- For every new endpoint, cover the permission matrix and cross-firm access ([Development §13.1](development.md#131-adding-an-api-endpoint)).
- Never call the network: use the demo provider or a fake client, as in `test_ai_anthropic_provider.py` and
  `test_drafts_jobs.py`.
- Use `frozen_time` instead of `sleep` for anything time-dependent.
- A test that needs a real Tesseract must skip itself when the binary or a model is missing
  (`shutil.which("tesseract")`, `pytesseract.get_languages()`), as the tests of
  [§3.3](#33-real-tesseract-tests-and-the-ocr-proof) do; the CI `backend` job installs `hun`, `eng`, `hin` and `mar`
  (not yet `mar_best`, [FU-66](follow-ups.md#fu-66-the-marathi-cross-check-model-and-the-journey-count-in-ci)), so it
  runs there.
- Keep the Hungarian behaviour pinned when changing shared code: the Hungarian prompt files are checked against
  SHA-256 digests (`test_ai_prompts.py::test_hungarian_prompt_files_are_unchanged`), and the golden snapshots in
  `backend/tests/golden/` hold the Hungarian demo outputs and the search results of queries without Devanagari
  digits.
- Frontend tests: render with `renderWithProviders`, mock the API with `installFetchMock`, query by role and
  accessible name, and add translations in all four languages (the parity test enforces it).
- Browser journeys go into `frontend/e2e/functional/`, with the next free two-digit number at the start of the
  title, the helpers of `functional/support.ts`, unique names per run and a clean-up in `finally` (`deferCleanup`
  for firm-wide or account-wide state, so that it runs after a timeout too)
  ([frontend/e2e/README.md, Writing a journey](../frontend/e2e/README.md#writing-a-journey)); list each new one
  in [§6.1](#61-functional-browser-journeys-playwright). Run the suite twice in a row against a freshly seeded
  stack before calling a journey done: the second run shows that it can run again.
- Keep test data fictional, and keep document text out of assertion messages that might end up in CI logs.
