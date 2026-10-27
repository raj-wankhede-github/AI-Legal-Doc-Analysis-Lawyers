# Testing

> **Status:** numbers as of 2026-10-17/18 (v0.1.0 showcase build). The backend and frontend results below were
> verified locally after all merges. The CI workflow in `.github/workflows/ci.yml` is configured as described in
> [§10](#10-ci-pipeline). Its first run on GitHub found two problems: a date-bucketing bug in the usage report
> on the runner's SQLite version (fixed in the backend) and Trivy secret-scanning false positives in installed
> third-party Python packages (allow-listed in `.github/trivy-secret.yaml`). After those fixes all five jobs
> (`backend`, `backend-postgres`, `frontend`, `samples` and `docker` with image builds, Trivy and the compose
> smoke test) passed on GitHub Actions (2026-10-18). On 2026-10-19 the demo seed and its tests (`test_seed.py`)
> and the Playwright screenshot spec were added. Functional end-to-end browser tests are **not written yet**.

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
| Backend on SQLite (default) | pytest | 72 test modules, **2,228 tests** collected | **2,167 passed, 61 skipped, 0 failed** (2026-10-27, phase 4 close-out: the calibrated hi/mr OCR threshold and the India demo Q&A ranking; on 2026-10-26 2,158 passed after the review fixes of the Shree-Lipi check and the digit-neutral search; before them 2,155 passed and 59 skipped; earlier that day 2,118 passed and 58 skipped after the fixes of the phase 3 code review; before them the phase 3 gate (Indian demo firm and demo provider, OCR self-test, frontend screens) had 2,116 passed; earlier that day 2,022 passed and 57 skipped after the fixes of the phase 2 code review; on 2026-10-21 after the English-default change, and earlier that day the gate of the phase-2 answers: Marathi full stop, Hindi OCR danda, re-run after its review fixes; on 2026-10-20 the wave-2 gate covered per-document OCR, Devanagari search and verification, India prompts, profiles API). The 61 skips are environment-gated: 54 need PostgreSQL, 7 need a local Tesseract binary (with `hin` and `mar` for six of them); all 7 passed inside the api image (below) |
| Backend `postgres`-marked tests on PostgreSQL 17 | pytest `-m postgres` (`test_migrations.py`, `test_postgres_rls.py`, `test_core.py`, `test_search_service.py`, `test_postgres_profiles.py`, `test_postgres_document_language.py`) | 54 tests | **54 passed** (2026-10-27, within the full PostgreSQL run of the phase 4 close-out; on 2026-10-26 within the full PostgreSQL run after the review fixes of the Shree-Lipi check and the digit-neutral search, which added the index plans of a Devanagari-digit query; 52 before them, and in the phase 3 gate; earlier that day after the fixes of the phase 2 code review; on 2026-10-21 after the review fixes of the phase-2 answers; on 2026-10-20 the wave-2 gate; migration `0002` on a LATIN2 database, RLS, per-language search index plans, concurrent profile and language changes) |
| Backend full suite on PostgreSQL 17 | pytest via `deploy/scripts/test-pg.sh` locally; CI job `backend-postgres` | 2,228 tests | **2,220 passed, 8 skipped** (2026-10-27, local `deploy/scripts/test-pg.sh`, phase 4 close-out; 2,211 on 2026-10-26 after the review fixes of the Shree-Lipi check and the digit-neutral search, 2,206 before them; 7 skips need a local Tesseract binary, and `test_queries_without_devanagari_digits_return_the_recorded_results` compares the recorded SQLite results on SQLite only, while on PostgreSQL the recorded statements pin them; earlier that day 2,170 passed and 6 skipped after the fixes of the phase 3 code review), including the 39 seed tests |
| Real-Tesseract tests in the api image | pytest inside `verdictum-indic-verify/api:indic` (Tesseract 5.3.0, `hun`, `eng`, `hin`, `mar`), the repository mounted read-only | 9 modules (`test_ingestion_extract`, `test_ocr_selftest`, `test_ingestion_pipeline`, `test_worker_ocr_packs`, `test_demo_sample_fixtures`, `test_demo_sample_fixtures_in`, `test_config`, `test_languages`, `test_text_scripts`), 367 tests | **367 passed, 0 skipped** (2026-10-27, phase 4 close-out, with the calibrated threshold 83 for the Hindi and Marathi re-reads; 360 on 2026-10-26 after the review fixes of the Shree-Lipi check, 358 before them, 334 before the check), including the seven real-OCR tests that skip on Windows (the Shree-Lipi re-read of the Marathi proof page: Tesseract replaced the layer, confidence 93.8, gate CER 0.0031); `python -m verdictum.ocr_selftest` passed in the image for the three Hindi/Marathi proof pages (gate CER 0.0058, 0.0015, 0.0061) |
| Backend coverage | pytest-cov, branch coverage | `verdictum` package | **94 %** in the local SQLite run, **95 %** in the CI `backend` job (statements and branches; [§12](#12-coverage)) |
| Frontend | Vitest + Testing Library (jsdom) | **53 test files, 780 tests** | **All passing** (2026-10-27, phase 4 close-out; on 2026-10-26 after the fixes of the phase 3 code review) |
| Lint and types | ruff, mypy `--strict`, ESLint, `tsc -b --noEmit` | – | Clean; the frontend production build succeeds |
| Security scanners | bandit `-ll -ii`, pip-audit | – | bandit: no findings; pip-audit: no known vulnerabilities |
| Sample documents | pytest (`samples/source/tests`) | 57 test functions, **94 tests** collected (39 for the Hungarian set, 55 for the Indian set and the OCR proof pages) | **94 passed** (2026-10-27, phase 4 close-out, with the generator tooling, on Windows, `VERDICTUM_SAMPLES_STRICT=1`; on 2026-10-20 also in a Linux `python:3.12-slim-bookworm` container); also runs in CI's `samples` job ([§8](#8-sample-document-tests)) |
| Browser (screenshots) | Playwright, Chromium (`frontend/e2e/screenshots.spec.ts`; `screenshots-in.spec.ts` for the Indian demo firm, written in phase 3 and first run in phase 4) | **23 tests** in the Hungarian firm's spec (one per screenshot; a Hungarian run skips the English-only language-menu shot), 13 in the Indian firm's | English set: **23 passed** against the seeded local Docker stack (2026-10-19; shots 17 and 23 retaken on 2026-10-27). The Hungarian set was captured earlier that day, before the language dropdown (22 passed). Indian set: **13 passed** in English, **3** each in Hindi and Marathi (2026-10-27; `04` and `09` retaken after the review fixes: 2, 1 and 1 passed). Not in CI. Functional end-to-end tests: not implemented ([§13](#13-gaps-and-next-steps)) |

In prose elsewhere in the documentation the backend suite is referred to as "~1,600 backend tests".

## 2. Strategy and test pyramid

Verdictum handles privileged client documents, so the testing strategy puts **security and tenant isolation
first**, then **grounded AI output**, then functional correctness. Every AI-dependent test runs **offline**:
either with the deterministic demo provider or with fake SDK clients that assert the exact request shape. No test
calls the real Claude API.

```mermaid
flowchart TB
    E2E["Browser - Playwright<br/>screenshot spec only, functional specs planned"]
    SMOKE["Container smoke test - CI docker job<br/>production-mode stack behind Caddy"]
    PG["PostgreSQL integration - 54 postgres-marked tests<br/>RLS, roles, grants, migrations, FTS"]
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

Counts are collected test items (parametrized cases count individually), recounted on 2026-10-27 in the phase 4
close-out (calibrated Hindi/Marathi OCR threshold, India demo Q&A ranking).

| Area | Test modules | Tests | Highlights |
|---|---|---|---|
| Core and infrastructure | `test_core`, `test_config`, `test_middleware`, `test_deps`, `test_cli_worker`, `test_jobs`, `test_migrations`, `test_worker_ocr_packs`, `test_ocr_selftest` | 168 | Clock, JSON logging, DB types, tenant context; settings parsing and production startup checks; security headers, request ids, body limits (also chunked), error envelope, generic 500; authorization helpers; bootstrap CLI and worker; job queue (claim, retry with backoff, permanent failure, stale locks, limiting work to given firms); migration parity with the ORM and complete downgrade; the OCR self-test (`python -m verdictum.ocr_selftest`: its gates, manifest checks, isolation from the database and `.env`, `--tessdata-dir`) |
| Authentication and security primitives | `test_auth_login`, `test_sessions_csrf`, `test_mfa`, `test_passwords`, `test_crypto`, `test_storage`, `test_audit`, `test_invitations`, `test_account` | 138 | Login, lockout, enumeration resistance; session expiry, rotation, revocation; CSRF and Origin check; TOTP replay and recovery codes; password policy; AES-GCM format, AAD binding, rotation; storage path traversal; audit redaction; invitation lifecycle |
| Cases, users, taxonomy | `test_cases_api`, `test_users_api`, `test_taxonomy_service` | 75 | Case CRUD and membership with the permission matrix; directory, taxonomy and meta endpoints |
| Documents, ingestion, search | `test_documents_api`, `test_ingestion_validate`, `test_ingestion_extract`, `test_ingestion_normalize`, `test_ingestion_chunking`, `test_ingestion_pipeline`, `test_search_service`, `test_postgres_document_language` | 416 | Upload validation (magic bytes, macros, ZIP bombs, encrypted PDFs, remote templates), PDF/DOCX extraction, OCR with mocked Tesseract and the vision fallback (the danda restored in Hindi Tesseract text only; table rows, vision text and text layers, also a Hindi one, kept as read), suspect Devanagari text layers (Shree-Lipi layers of real Hindi and Marathi sentences, also with English lines, and Kruti Dev layers re-read with Tesseract only; exact layers with abbreviations, tabular English annexures, accented Latin-1 text, an English file list with URLs and Windows paths and every sample text layer are not suspect; the fixture encoder holds only the codes the fixtures use), Hungarian-aware normalisation and chunking with exact offsets, the ingest job end to end, search per content language with snippets (a Devanagari-digit query finds the number in both digit forms in every language and excludes both forms; queries without one keep a recorded golden statement and result set) |
| AI layer | `test_ai_provider`, `test_ai_anthropic_provider`, `test_ai_context`, `test_ai_prompts`, `test_ai_schemas`, `test_ai_verification`, `test_ai_pricing`, `test_ai_usage`, `test_ai_demo` | 347 | Provider selection and error hierarchy; Claude/Bedrock request shapes, stop reasons and error mapping with fake clients; passage selection and the injection-proof bundle; prompt files and safe rendering; output schemas; quote verification and fabrication guards; pricing; usage and budget gate; demo provider |
| Analysis and Q&A | `test_analysis_api`, `test_analysis_job`, `test_demo_analysis`, `test_qa_api`, `test_qa_citations`, `test_demo_qa`, `test_demo_sample_fixtures`, `test_demo_sample_fixtures_in` | 190 | Analysis permissions, budget, rate limit, in-progress guard; the `analysis.run` job with grounding; Q&A with resolved citations; demo fixtures checked against the real `samples/` and `samples/in/` documents; the India demo heuristics and answers in English, Hindi and Marathi; golden snapshots of the Hungarian demo outputs (`tests/golden/`) |
| Templates, drafting, export | `test_templates_api`, `test_templates_render`, `test_drafts_api`, `test_drafts_jobs`, `test_drafts_demo`, `test_drafts_lifecycle`, `test_docx_export` | 202 | Template CRUD; placeholder rendering and injection safety; the default template library; draft permission matrix, optimistic concurrency and status transitions; generation and revision jobs with retries and resume; a full lifecycle (create → v1 → edit v2 → revise v3 → DOCX); DOCX layout and untrusted-text handling |
| Administration | `test_admin_access`, `test_admin_users`, `test_admin_invitations`, `test_admin_settings`, `test_admin_usage`, `test_admin_audit`, `test_admin_jobs`, `test_admin_taxonomy` | 292 | Every `/api/admin` endpoint admin-only and firm-scoped (66 tests); last-admin protection, MFA reset, unlock; invitations; settings and budget; exact usage aggregation; audit filters and injection-safe CSV; job retry with domain reset; taxonomy |
| PostgreSQL Row-Level Security | `test_postgres_rls` | 37 | Isolation, fail-closed without a tenant, cross-tenant write rejection, append-only audit, the `after_begin` hook, and an API + worker flow as the real application role ([§5](#5-postgresql-tests)) |
| Demo seed | `test_seed` | 39 | The full demo data contract (firms, users with the MFA account, invitation, categories, templates, cases, documents, analyses with guidance ranking, questions, drafts v1–v3); the illustrative history (working days, real audit times, usage rows labelled in English, no Hungarian model label) and `--no-history`; isolation of the seeded firms through the API; the Indian demo firm (legal profile `in`, its sample case in English, Hindi and Marathi), add-on mode, `--only` and the per-set completion markers; `--skip-ai`, idempotency and interrupted runs; other firms' jobs never run; no AI content and no API calls with another provider; production refused without explicit opt-in and an own password (also with a missing `VERDICTUM_ENV` on PostgreSQL, and without the production configuration checks), which is never printed; the localhost rule for the public password; `--password-stdin`; password policy; configuration and validation errors without secrets; tampered sample files refused before the database opens; existing accounts (users and the invitation) never taken over; `--timeout` bounds; `.example` addresses |
| Languages and India content | `test_languages`, `test_text_scripts`, `test_text_lexicon`, `test_search_language_field`, `test_factories_languages`, `test_legal_content_in`, `test_ai_schema_overrides_in`, `test_legal_profiles`, `test_postgres_profiles` | 324 | The language registry and profiles (Tesseract and page-label maps, output languages, missing markers); Unicode script detection, invisible code points, search folding of Devanagari digits and nukta (the same as the SQL `translate()` of migration `0002`), the Devanagari fragmentation score on real Hindi, Marathi and English prose; the danda restored in Hindi OCR text (`restore_ocr_danda`; lines that look like table rows left as read); word lists; the `language` field of search hits; the language arguments of the test factories; the India taxonomy and starter templates rendered with real English, Hindi and Marathi case data (Marathi sentences end with the full stop, Hindi ones with the danda); India schema-description overrides that leave no Hungarian wording |
| **Total** | 72 modules | **2,228** | |

`test_admin_support.py` and `test_drafts_helpers.py` contain shared helpers only.

## 4. Security test catalogue

The full control catalogue (control → code → test) is in [Security](security.md#control-catalogue). The table
below is the test-side view.

| Control | Where it is tested | Examples |
|---|---|---|
| Tenant isolation in the application | `test_cases_api`, `test_documents_api`, `test_drafts_api`, `test_templates_api`, `test_qa_api`, `test_admin_access`, `test_admin_audit`, `test_deps` | Objects of another firm return 404; admin endpoints never show another firm's data |
| Tenant isolation in the database (RLS) | `test_postgres_rls` (PostgreSQL) | Queries without a tenant return nothing; writes for another firm are rejected; the owner role cannot bypass `FORCE` RLS |
| Authorization matrix | `test_cases_api`, `test_documents_api`, `test_drafts_api`, `test_analysis_api`, `test_admin_access` | Each firm role × case role combination per endpoint |
| Login and brute force | `test_auth_login` | `test_wrong_password_unknown_email_and_inactive_user_are_indistinguishable`, `test_account_lockout_after_five_failures_with_doubling`, `test_ip_rate_limit_after_twenty_failures` |
| Sessions | `test_sessions_csrf` | `test_idle_timeout_and_activity_extension`, `test_absolute_expiry_despite_activity`, `test_deactivated_user_session_stops_working` |
| CSRF and Origin check | `test_sessions_csrf` | `test_csrf_token_of_another_session_is_rejected`, `test_csrf_cookie_tossing_does_not_help`, `test_cross_origin_unsafe_requests_are_rejected` |
| MFA | `test_mfa` | `test_totp_code_cannot_be_replayed`, `test_recovery_code_is_single_use`, `test_firm_mfa_enforcement_gates_everything_until_enrolled` |
| Password policy and hashing | `test_passwords`, `test_auth_login` | Length, blocklist, e-mail containment, repetitive passwords; outdated hashes are rehashed at login (`test_successful_login_rehashes_outdated_hash`) |
| Production configuration | `test_config` | `test_create_app_refuses_unsafe_production_config`, `test_production_app_starts_with_safe_config_and_hides_docs` |
| HTTP hardening | `test_middleware` | `test_security_headers_on_api_responses`, `test_json_body_limit_for_chunked_streams`, `test_unhandled_exception_returns_generic_500_without_internals`, `test_access_log_redacts_invitation_tokens` |
| Encryption at rest | `test_crypto`, `test_storage` | Tampering and AAD mismatch fail; `test_key_rotation_keeps_old_blobs_readable`; path-traversal resistance |
| Upload and parser hardening | `test_ingestion_validate`, `test_documents_api` | Wrong magic bytes, macro-enabled and remote-template DOCX, ZIP bombs, encrypted PDFs, size and page limits |
| Prompt injection and grounding | `test_ai_context`, `test_ai_verification`, `test_ai_prompts`, `test_drafts_demo` | `test_bundle_escapes_content_so_structure_cannot_be_forged`; fabricated quotes are flagged; hostile passages |
| Output encoding | `test_docx_export`, `test_admin_audit`, `test_templates_render` | Untrusted text in DOCX; CSV formula neutralisation and BOM; placeholder injection |
| Secrets in logs and audit | `test_core`, `test_audit`, `test_middleware`, `test_ai_anthropic_provider` | Redaction of sensitive keys; no API key or provider bodies in logs |
| Rate limits | `test_auth_login`, `test_mfa`, `test_analysis_api`, `test_drafts_api`, `test_documents_api`, `test_admin_invitations`, `test_admin_audit` | Limits enforced, `Retry-After` set |
| Append-only audit log | `test_postgres_rls`, `test_migrations` (PostgreSQL) | `UPDATE`, `DELETE`, `TRUNCATE` rejected for every role |
| Frontend: XSS-inert rendering | `components/__tests__/SourceDrawer.test.tsx`, `highlight.test.ts`; ESLint rules | "renders markup in document text as inert text (no HTML injection)" |
| Frontend: request hygiene | `api/__tests__/client.test.ts` | CSRF header only on unsafe methods; `apiPath` percent-encodes and rejects traversal; malformed error codes ignored (no i18n key injection) |
| Frontend: open redirect | `auth/__tests__/redirect.test.ts` | `safeNextPath` rejects external targets |
| Frontend: route guards and session loss | `auth/__tests__/RequireAuth.test.tsx`, `__tests__/router.test.tsx` | `RequireRole` shows a 403 screen without the role; anonymous deep links go to the login page; MFA-pending sessions go to `/login/mfa`; cached data is wiped when the session is lost |

## 5. PostgreSQL tests

The production database is PostgreSQL 17; development and the default test run use SQLite. Two mechanisms cover
PostgreSQL:

1. **The `postgres` marker** (`backend/pyproject.toml`). 54 tests (`test_postgres_rls` 37, `test_migrations` 8,
   `test_postgres_profiles` 3, `test_search_service` 3, `test_postgres_document_language` 2, `test_core` 1) need
   PostgreSQL. Without `VERDICTUM_TEST_DATABASE_URL` they are skipped by `conftest.py`.
   - `test_migrations.py` and `test_postgres_rls.py` create a **temporary database and temporary roles** per
     test or module (an owner role and an application role with the real attributes), run
     `alembic upgrade head` as the owner and then connect as the application role. The URL's role therefore
     needs `CREATEDB` and `CREATEROLE` (the `postgres` superuser of a throwaway container is fine).
   - They check: schema parity with the ORM (except the three migration-only full-text indexes), RLS on 13 tables,
     grants, the append-only triggers, a complete and repeatable downgrade, concurrent upgrades serialising under
     the advisory lock, the full-text index behaviour under RLS, and an end-to-end API + worker + CLI flow as
     the application role. For migration `0002`: it refuses a non-UTF-8 (LATIN2) database before changing
     anything, backfills existing rows to `hu`, its downgrade restores exactly the `0001` schema (grants and
     policies included), its partial index definitions, and that the SQL `translate()` folding equals the Python
     one.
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
- **What is covered (53 files, 780 tests):**

  | Area | Files |
  |---|---|
  | API client and auth plumbing | `src/api/__tests__/client.test.ts`, `auth.test.tsx`, `documents.test.ts`, `admin.test.ts`, `templates.test.ts`, `types.test.ts` (the frontend copy of the legal-profile registry equals `backend/verdictum/languages.py`); `src/auth/__tests__/RequireAuth.test.tsx`, `redirect.test.ts`, `AuthProvider.test.tsx` (the account's language applies after sign-in, unless one was picked on a sign-in page: that one is kept and saved, after MFA if needed) |
  | Routing and layout | `src/__tests__/router.test.tsx`, `src/layout/__tests__/AppLayout.test.tsx` |
  | Shared components | `src/components/__tests__/ErrorAlert.test.tsx`, `LanguageSwitch.test.tsx` (English first; all four languages selectable, Hindi and Marathi with the *MT* badge and its tooltip; switching loads the Hindi bundle and saves the choice to the account; keyboard selection), `SourceDrawer.test.tsx` (the stored quote and page link when a re-processed document no longer has the cited passage; the not-found error for a deleted document), `SupportBadge.test.tsx`, `highlight.test.ts` |
  | Pages | 15 files in `src/pages/__tests__/` (login, MFA, invitation, dashboard, cases, case detail, document, draft editor, templates, account security, and the five admin pages) |
  | Features | `features/*/__tests__/` for cases, documents (including the upload queue with a fake XHR), analysis, Q&A and citations, drafts, templates, admin and account utilities |
  | i18n | `src/i18n/__tests__/parity.test.ts`: English, Hungarian, Hindi and Marathi have identical keys, non-empty values, matching placeholders, and translations for the required backend error codes; every Hindi and Marathi string contains Devanagari (except allow-listed keys); English is the default and fallback language; `englishDefault.test.ts` (no Hungarian interface text in the English, Hindi and Marathi bundles, except the Hungarian drafts' marker `[[HIÁNYZÓ: …]]` next to `[[MISSING: …]]`; English is the default also for a browser set to Hungarian with nothing stored on the device); `terminology.test.ts` (Hungarian "MI"; Hindi and Marathi keep "AI", the brand names, the formal register and the fixed legal terms); `lazyLoad.test.ts` (Hindi and Marathi bundles load on demand); `pageLabel.test.ts` (stored *N. oldal* labels shown as *Page N* in English, other labels unchanged); `format.test.ts` (USD amounts with a fixed number of decimals) |

- Frontend code coverage is not measured (no coverage provider is configured).
- **Lazy routes under load:** in full local runs on 2026-10-18 and 2026-10-19 (Windows, a loaded machine),
  some routes of `src/__tests__/router.test.tsx` failed because the lazily loaded page did not render within the
  suite's 5-second `findBy` timeout (`asyncUtilTimeout` in `src/test/setup.ts`); the file always passed alone.
  Its assertions now wait up to 12 seconds (`LAZY_PAGE`, within the 15-second test timeout).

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
against the real files in `samples/`, and is skipped if `samples/` is not present.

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

(On macOS/Linux use `.venv/bin/python` instead of `.venv/Scripts/python.exe`.)

Practical notes:

- The full backend suite takes several minutes (about 17 minutes was measured on a busy Windows development
  machine). Use `-k` or a module path while iterating.
- Without Tesseract, the seven real-OCR tests are skipped (the Hungarian invoice scan, the fragmented Marathi text
  layer, the Shree-Lipi text layer of a Marathi proof page, the three Hindi/Marathi OCR proof pages and the OCR
  self-test). CI installs Tesseract with `hun`, `eng`, `hin` and `mar`, as in the Docker image, so all seven run there.
- Tests never need network access or an API key.

## 10. CI pipeline

`.github/workflows/ci.yml` runs on pushes to `main`/`master`, on every pull request and on manual dispatch. The
workflow token is read-only (`permissions: contents: read`), runs of the same ref cancel each other
(`concurrency` with `cancel-in-progress`), checkouts use `persist-credentials: false`, and every third-party
action is pinned to a full commit SHA. Python 3.12 and Node 24 are used.

```mermaid
flowchart LR
    T["push to main or master<br/>pull request<br/>manual dispatch"] --> B["backend"]
    T --> BP["backend-postgres"]
    T --> S["samples"]
    T --> F["frontend"]
    B --> D["docker"]
    F --> D
```

| Job | Runs on | Steps |
|---|---|---|
| **backend** (`Backend`, 30 min) | Ubuntu + `postgres:17-alpine` service | Install Tesseract (`hun`, `eng`, `hin`, `mar`, as in the image); `pip install -e ".[dev]"`; ruff check and format check; mypy; bandit; pip-audit; create the roles with `deploy/postgres/init/01-roles.sh`; as the owner role `alembic upgrade head`, `alembic check` (no drift between models and migrations), `alembic downgrade base`, `alembic upgrade head`; pytest on SQLite with coverage (`--cov-report=xml`); pytest `-m postgres` against the service (superuser URL, fresh `verdictum_test` database); upload `coverage.xml` as the `backend-coverage` artifact (14 days) |
| **backend-postgres** (`Backend (full suite on PostgreSQL)`, 30 min) | Ubuntu + `postgres:17-alpine` service | `pip install -e ".[dev]"`; the whole pytest suite with `VERDICTUM_TEST_DATABASE_URL` set (no Tesseract installed here, so the seven real-OCR tests are skipped) |
| **samples** (`Sample documents`, 15 min) | Ubuntu | `pip install -r samples/source/requirements.txt`; `pytest samples/source/tests` with `VERDICTUM_SAMPLES_STRICT=1` (missing tooling fails the job instead of skipping the tests) |
| **frontend** (`Frontend`, 20 min) | Ubuntu, Node 24 | `npm ci --ignore-scripts`; lint; typecheck; unit tests; production build; `npm audit --audit-level=high --omit=dev` |
| **docker** (`Container images`, 40 min; needs `backend` and `frontend`) | Ubuntu + Buildx | `docker compose --env-file .env.example config`; build the backend image; check that its `tesseract --list-langs` lists `hun`, `eng`, `hin` and `mar`, then run `python -m verdictum.ocr_selftest --fixtures /fixtures` in it (no network, read-only root, tmpfs `/tmp`, no capabilities; `samples/ocr-smoke` mounted read-only; the sanity gates and, since phase 4, the manifest thresholds: gate CER at most 0.03 on `hi_clean` and `mr_clean`, the required tokens of `mr_clean`); build the web image (both with the GitHub Actions cache); Trivy scan of both images (fail on fixable CRITICAL; secret-scan allow-list in `.github/trivy-secret.yaml`); **compose smoke test** in production mode with freshly generated secrets: start the stack, wait for `/api/ready` through Caddy on port 8080, assert the CSP header, `frame-ancestors 'none'`, `X-Content-Type-Options: nosniff`, no `Server` header, and that `migrate` exited with code 0; dump logs and tear down with `down -v` |

The equivalent of each job was run locally during development (the numbers in [§1](#1-summary); the compose
stack was brought up in production mode and checked by hand). Trivy runs only in CI.

**Dependabot** (`.github/dependabot.yml`) proposes weekly updates for pip, npm, GitHub Actions, the Dockerfile
base images and the compose `postgres` image; each update PR goes through the same pipeline
([Operations §9](operations.md#9-dependency-and-image-updates)).

## 11. Test data

All test data is synthetic. No real client documents or personal data are used anywhere.

| Data | Location | Used by |
|---|---|---|
| Fictional sample case (5 documents: contract PDF, handover DOCX, image-only scanned invoice PDF, e-mail export DOCX, payment demand PDF) with `manifest.json` (upload order, key facts, verbatim sentences and their locations, timeline) | `samples/` | Demo fixtures, `test_demo_sample_fixtures`, ingestion tests, manual demos |
| OCR ground truth for the scanned invoice | `samples/source/ocr_ground_truth/` | Sample checks; comparing OCR output |
| Copies of two sample documents (contract PDF, handover DOCX) and `builders.py`, which generates PDF, DOCX and ZIP inputs (including hostile ones) in memory | `backend/tests/fixtures/ingestion/` | Ingestion and validation tests |
| Demo provider fixtures (facts, issues, evidence, documents) | `backend/verdictum/ai/demo/fixtures/*.json` | Demo mode and its tests |
| Factory data | `backend/tests/factories.py` | Every backend test |
| Demo seed data: two fictional Hungarian firms, users (`…@kovacs-tarsai.example`, `admin@horvath-legal.example`), categories, templates, cases and the sample case with AI content; the fictional Indian firm (`…@deshpande-advocates.example`) with the Indian sample case | `backend/verdictum/seed.py` ([Development §7.1](development.md#71-demo-data)) | `test_seed.py`, the screenshot spec, demos |
| Frontend fixtures | `frontend/src/test/fixtures.ts`, `features/*/__tests__/*Fixtures.ts` | Component and page tests |

The sample documents are deliberately imperfect (unproven dates, oral extra-work orders, contradictions) so the
guided analysis has real findings to make; see `samples/README.md`.

## 12. Coverage

Backend coverage is measured with `pytest-cov` (`[tool.coverage.run]` in `backend/pyproject.toml`: source
`verdictum`, **branch coverage on**).

| Measurement (2026-10-17, full suite on SQLite, 1,179 passed / 36 skipped) | Value |
|---|---|
| Statements | 9,994, of which 430 not executed |
| Branches | 2,504, of which 283 only partially taken |
| **Total (statements and branches combined)** | **94 %** |
| Modules with 100 % | 39 of 88 |
| Lowest modules | `services/admin.py` 81 %, `services/ingestion/extract_docx.py` 81 %, `api/invitations.py` 87 %, `jobs.py` 88 %, `main.py` 88 %, `services/ingestion/extract_pdf.py` 88 %, `db.py` 89 %, `services/search.py` 89 % |

Part of the gap in `db.py`, `jobs.py` and `services/search.py` is PostgreSQL-only code (the RLS tenant hook,
`FOR UPDATE SKIP LOCKED` claiming, PostgreSQL full-text search), which is exercised by the PostgreSQL runs but not
counted in this SQLite measurement. The 36 environment-gated tests were skipped in this run.

To reproduce:

```bash
cd backend
.venv/Scripts/python.exe -m pytest -q --cov --cov-report=term       # add --cov-report=html for htmlcov/
```

CI produces `coverage.xml` on every run of the `backend` job and uploads it as the `backend-coverage` artifact.
The CI run on GitHub Actions (Ubuntu, with Tesseract installed) reports **95 %** total coverage for
`--cov=verdictum`, slightly above the local Windows measurement above. No minimum coverage threshold is enforced.
Frontend coverage is not measured.

## 13. Gaps and next steps

| Gap | Why it matters | Next step |
|---|---|---|
| **No functional end-to-end browser tests.** `frontend/playwright.config.ts` (Chromium, the browser locale from `E2E_LANG`, the time zone of the `E2E_FIRM` demo firm, 1440×900) has two screenshot specs, `e2e/screenshots.spec.ts` and `e2e/screenshots-in.spec.ts`. They sign in through the real form and check the seeded content of each screen, but they do not drive any workflow, and Playwright does not run in CI | The UI and API are tested together only for viewing seeded data | Write specs for login + MFA, upload → processed, guided analysis, Q&A with source drawer, draft → revise → DOCX, admin pages; run them in CI against the compose stack with the demo seed |
| No automated small-screen check | Badges and breadcrumbs were fixed and the main pages checked at 390 px width with a one-off script (2026-10-19); nothing guards this in CI | Add a phone-width Playwright project that asserts no horizontal overflow |
| The seed tests have not run on PostgreSQL in CI yet | `test_seed.py` was added on 2026-10-19, after the last CI run; it runs on SQLite. The seed itself ran on PostgreSQL 17 in the Docker stack | The next CI run covers it in the `backend` and `backend-postgres` jobs |
| No real-Claude evaluation | All AI tests are offline; answer quality, latency, cache hit rates and real costs are unmeasured | An evaluation set on the sample case and anonymised real matters, run against the Claude API |
| Bedrock path not exercised | Only unit tests with fakes; `boto3`/`botocore` are missing from the image | Add the dependencies and an opt-in integration test |
| Hungarian legal content not reviewed by a lawyer | Templates and demo fixtures are fictional and unreviewed | Review by a Hungarian lawyer |
| No independent penetration test or dedicated security review | Automated security tests are not a substitute | Commission one before production use |
| No load or performance tests | Throughput and limits of a single host are unknown | Load test uploads, ingestion and concurrent AI jobs |
| Frontend coverage not measured | Unknown blind spots in the UI | Add a coverage provider to Vitest |
| Full suite on PostgreSQL runs as the URL's role | RLS is covered only by the dedicated tests | Optional conftest mode that migrates and connects as an application role |
| Automatic TLS on a real domain and the backup restore of files not exercised in tests | Verified manually only (local TLS, database restore) | Restore drills in operations ([Deployment §11](deployment.md#11-backup-and-restore)) |

## 14. Writing new tests

- Put backend tests in `backend/tests/test_<area>.py`; use the `client`/`make_client`, `db` and factories rather
  than building objects by hand. Mark PostgreSQL-only tests with `@pytest.mark.postgres` (`--strict-markers`
  rejects unknown markers).
- For every new endpoint, cover the permission matrix and cross-firm access ([Development §13.1](development.md#131-adding-an-api-endpoint)).
- Never call the network: use the demo provider or a fake client, as in `test_ai_anthropic_provider.py` and
  `test_drafts_jobs.py`.
- Use `frozen_time` instead of `sleep` for anything time-dependent.
- Frontend tests: render with `renderWithProviders`, mock the API with `installFetchMock`, query by role and
  accessible name, and add translations in all four languages (the parity test enforces it).
- Keep test data fictional, and keep document text out of assertion messages that might end up in CI logs.
