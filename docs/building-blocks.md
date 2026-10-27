# Building block view

This document breaks Verdictum down into its building blocks: what each block is responsible for, which files
implement it, which interfaces it offers, what it depends on, and which tests own it. It follows section 5 of
[arc42](https://arc42.org/overview) and has three levels:

* **Level 1**: the system as runtime containers (browser app, edge, API, worker, database, storage, AI
  provider).
* **Level 2**: the packages inside the backend (`backend/verdictum`) and the frontend (`frontend/src`).
* **Level 3**: four key blocks in detail: ingestion pipeline, AI layer, drafting, and auth/security.

| | |
|---|---|
| **Status** | Describes the code as of 2026-10-17 (v1 showcase build). All paths are relative to the repository root |
| **Read with** | [Architecture](architecture.md) (context, runtime and deployment views, rationale) · [Data model](data-model.md) · [AI pipeline](ai-pipeline.md) · [Security](security.md) · [API reference](api.md) · [Testing](testing.md) |

---

## Contents

1. [Level 1: system decomposition](#1-level-1-system-decomposition)
2. [Level 2: backend packages](#2-level-2-backend-packages)
3. [Level 2: frontend packages](#3-level-2-frontend-packages)
4. [Level 3: ingestion pipeline](#4-level-3-ingestion-pipeline)
5. [Level 3: AI layer](#5-level-3-ai-layer)
6. [Level 3: drafting](#6-level-3-drafting)
7. [Level 3: authentication and security](#7-level-3-authentication-and-security)
8. [Dependency rules and known deviations](#8-dependency-rules-and-known-deviations)
9. [Where to change what](#9-where-to-change-what)

---

## 1. Level 1: system decomposition

```mermaid
flowchart LR
    browser["Browser<br/>React SPA"]
    subgraph webc["web container"]
        caddy["Caddy 2<br/>TLS, host check, headers,<br/>static SPA, /api proxy"]
    end
    subgraph backendimg["backend image - one codebase"]
        api["API process<br/>FastAPI on uvicorn"]
        worker["Worker process<br/>python -m verdictum.worker"]
        migrate["migrate - one-shot<br/>alembic upgrade head"]
        tess["Tesseract OCR<br/>hun, eng, hin, mar"]
    end
    db[("PostgreSQL 17<br/>records, full-text search,<br/>job queue, rate limits")]
    blobs[("storage volume<br/>AES-256-GCM blobs")]
    llm["Claude API or<br/>Amazon Bedrock"]

    browser -->|HTTPS| caddy
    caddy -->|"/api/*"| api
    api --> db
    worker --> db
    migrate --> db
    api --> blobs
    worker --> blobs
    api -->|"questions - synchronous"| llm
    worker -->|"analysis, drafting, vision OCR"| llm
    worker --> tess
```

The offline **demo provider** (`VERDICTUM_LLM_PROVIDER=demo`, the default) runs inside the API and worker
processes and makes no network calls. In demo mode the "Claude API or Amazon Bedrock" box is not used.

| Block | Responsibility | Code | Runs as | Interfaces | Owner tests |
|---|---|---|---|---|---|
| **Web SPA** | Every screen; UI in English (default), Hungarian (full translation), Hindi and Marathi (machine-translated, native review pending); talks only to `/api` | `frontend/src/` | Static build served by Caddy. In development: Vite on `:5173`, which proxies `/api` to `:8000` | JSON over HTTP with cookies, plus the `X-CSRF-Token` header on unsafe methods | `frontend/src/**/__tests__/` (Vitest, 48 files) |
| **Edge** | TLS termination (automatic HTTPS for a real domain), Host validation, security headers, SPA fallback, reverse proxy, upload body limit (`VERDICTUM_PROXY_MAX_UPLOAD`, default `30MB`) | `deploy/Caddyfile`, `frontend/Dockerfile` | `web` container, the only one that publishes ports (default `127.0.0.1:8080` / `8443`) | HTTP(S) | CI job `docker` in `.github/workflows/ci.yml`: validates the compose file, builds both images, scans them with Trivy (fails on fixable CRITICAL findings), then a compose smoke test checks `/api/ready` through Caddy, the CSP / `frame-ancestors` / `nosniff` headers, that the `Server` header is removed, and that `migrate` exits with 0 |
| **API** | REST API, authentication and authorisation, upload acceptance, search, synchronous Q&A, DOCX export, administration | `backend/verdictum/` (`main.py`, `api/`, `services/`, …) | `api` container: `uvicorn verdictum.main:app` on `:8000` | 73 HTTP operations under `/api` (see [API](api.md)); `/api/health`, `/api/ready` | `backend/tests/` (~1,600 tests) |
| **Worker** | Background jobs `document.ingest`, `analysis.run`, `draft.generate`, `draft.revise`; recovery of stale locks; housekeeping every 600 s | `backend/verdictum/worker.py`, `backend/verdictum/jobs.py` | `worker` container: `python -m verdictum.worker`. In development optionally a thread inside the API (`VERDICTUM_WORKER_EMBEDDED=true`) | Polls the `jobs` table every `VERDICTUM_WORKER_POLL_SECONDS` (default 2.0 s) when idle | `tests/test_jobs.py`, `tests/test_cli_worker.py` |
| **Migrations** | Schema, Row-Level Security policies, append-only audit triggers, least-privilege grants | `backend/alembic/` (revisions `0001` initial schema and `0002` languages and legal profile) | One-shot `migrate` container with the schema-owner role | `alembic upgrade head` | `tests/test_migrations.py` (partly PostgreSQL-only) |
| **PostgreSQL** | System of record, full-text search per content language, job queue (`FOR UPDATE SKIP LOCKED`), rate-limit counters | none (schema: [Data model](data-model.md)) | `db` container `postgres:17-alpine` on an internal network with no egress | SQL. The app role (`verdictum_app`) is bound by RLS | `tests/test_postgres_rls.py` (marked `postgres`) |
| **Blob storage** | Original uploaded files, encrypted | `backend/verdictum/services/storage.py` | `storage` volume, mounted only into `api` and `worker` (and the optional `seed` service, see the note below) | `StorageBackend` protocol: `put` / `get` / `delete` | `tests/test_storage.py` |
| **AI provider** | Structured analysis and drafting output, cited answers, vision OCR | `backend/verdictum/ai/` | External HTTPS (Claude API, or Bedrock with the default region `eu-central-1`), or the in-process demo provider | `LLMProvider` protocol (§5) | `tests/test_ai_*.py`, `tests/test_demo_*.py` |
| **OCR engine** | Text for scanned PDF pages | `backend/verdictum/services/ingestion/ocr.py` | Tesseract subprocess. The `hun` and `eng` language packs are installed in `backend/Dockerfile` | `pytesseract` | `tests/test_ingestion_extract.py` (Tesseract is mocked; the real-binary test is skipped when Tesseract is not installed) |

> **Demo data:** the compose file defines an optional one-shot `seed` service (`--profile demo`), and
> `Makefile` has `seed` / `stack-seed` targets. Both run `python -m verdictum.seed` (`backend/verdictum/seed.py`),
> which loads fictional demo data for evaluation and refuses production mode
> ([Development §7.1](development.md#71-demo-data)). A real firm and its first administrator are created with
> `python -m verdictum.cli create-admin`.

---

## 2. Level 2: backend packages

```mermaid
flowchart TD
    main["main.py<br/>create_app"]
    worker["worker.py<br/>loop and housekeeping"]
    jobs["jobs.py<br/>job queue on the database"]
    cli["cli.py<br/>create-admin"]
    api["api/<br/>routers + deps.py"]
    schemas["schemas/<br/>API request and response models"]
    services["services/<br/>domain logic"]
    ingestion["services/ingestion/<br/>validate, extract, OCR, chunk"]
    ai["ai/<br/>provider, context, prompts,<br/>schemas, verification, pricing"]
    security["security/<br/>sessions, CSRF, MFA, crypto,<br/>rate limit, middleware"]
    models["models/<br/>SQLAlchemy ORM, 19 tables"]
    db["db.py<br/>engine, Base, tenant hook"]
    core["config.py, errors.py,<br/>logging.py, timeutils.py"]

    main --> api
    main --> security
    api --> schemas
    api --> services
    api --> security
    api --> models
    services --> ingestion
    services --> ai
    services --> security
    services --> models
    services -->|enqueue| jobs
    ingestion --> ai
    ai --> models
    worker --> jobs
    jobs -.->|"loads handlers"| services
    cli --> services
    cli --> security
    cli --> models
    models --> db
    jobs --> db
    db --> core
```

Every package also uses the `core` modules (configuration, errors, logging, clock). Those arrows are left out.
`jobs.py` imports the handler modules (`services/ingestion/pipeline.py`, `services/analysis.py`,
`services/drafting.py`) dynamically through `jobs.HANDLER_MODULES`, so the dashed arrow is a runtime
dependency, not a static import.

| Package / module | Responsibility | Key files | Public interfaces | Depends on | Owner tests |
|---|---|---|---|---|---|
| `main.py` | ASGI app factory. Refuses to start in production with unsafe settings (`Settings.production_problems()`), installs the error handlers and `SecurityMiddleware`, mounts the routers, optionally starts the embedded worker. `/api/docs` and `/api/openapi.json` are enabled only outside production | `verdictum/main.py` | `create_app(settings)`; the `app` attribute is built lazily | `api`, `security.middleware`, `db`, `config` | `test_core.py`, `test_config.py` |
| `api/` | HTTP layer: one router per area (`admin`, `analysis`, `auth`, `cases`, `documents`, `drafts`, `health`, `invitations`, `qa`, `templates`, `users`) plus shared dependencies | `api/*.py`, `api/deps.py` | 73 operations; `deps.get_auth`, `get_auth_allow_pending`, `get_auth_allow_enrollment`, `require_firm_role`, `get_case_for_user`, `load_case_scoped`, `rate_limit`, `enforce_rate_limit`, `pagination` | `schemas`, `services`, `security`, `models` | `test_*_api.py`, `test_auth_login.py`, `test_account.py`, `test_invitations.py`, `test_deps.py`, `test_admin_*.py` |
| `schemas/` | Pydantic request and response models. `StrictRequest` rejects unknown fields; input cleaning strips control characters and normalises e-mail addresses | `schemas/{admin,analysis,auth,cases,common,documents,drafts,qa,templates}.py` | `UserRef`, `Paginated`, `ErrorBody`, the per-area `*In` / `*Out` models | `pydantic` | Through the API tests |
| `services/` | Domain logic, one module per area. Functions take a `Session` and firm-scoped ids, write an audit event through `audit.record` in the caller's transaction, and usually leave the commit to the caller. Exceptions that commit themselves: the mutations in `admin.py`, `ingestion/pipeline.accept_upload` (document row, job and audit event in one commit), `cases.delete_case` (commits before removing blobs), and the job handlers (they commit their progress) | `cases.py`, `analysis.py`, `qa.py`, `templates.py`, `template_library.py`, `drafting.py`, `docx_export.py`, `search.py`, `storage.py`, `taxonomy.py`, `usage.py`, `audit.py`, `admin.py`, `ingestion/` | e.g. `cases.create_case` / `delete_case`, `analysis.create_analysis_run`, `qa.ask_question`, `drafting.create_draft` / `request_revision` / `apply_manual_edit`, `docx_export.build_docx`, `search.search`, `usage.record_usage` / `check_budget`, `audit.record` | `models`, `ai`, `security.crypto`, `jobs` | See §4–§6 and the `test_*` files named after each module |
| `services/ingestion/` | Upload validation, PDF and DOCX extraction, OCR, normalisation, chunking, and the `document.ingest` job | `validate.py`, `extract_pdf.py`, `extract_docx.py`, `ocr.py`, `normalize.py`, `chunking.py`, `pipeline.py` | `pipeline.accept_upload`, `delete_document`, `handle_ingest_job` | `pypdfium2`, `python-docx`, `pytesseract`, `storage`, `ai` (vision fallback) | `test_ingestion_*.py` |
| `ai/` | Provider abstraction (Claude API, Bedrock, demo), passage selection and the escaped passage bundle, versioned prompts, output schemas, grounding verification, pricing | `provider.py`, `anthropic_provider.py`, `demo/`, `context.py`, `prompts/`, `schemas/`, `verification.py`, `pricing.py` | `get_provider`, `LLMProvider`, `select_passages`, `render_bundle`, `load_prompt`, `annotate`, `verify_sources`, `cost` | `anthropic` (only in `anthropic_provider.py`), `rapidfuzz`, `models` | `test_ai_*.py`, `test_demo_*.py` |
| `security/` | Security primitives | `sessions.py`, `csrf.py`, `mfa.py`, `passwords.py`, `crypto.py`, `rate_limit.py`, `request_info.py`, `middleware.py` | §7 | `cryptography`, `argon2-cffi`, `pyotp`, `models` | `test_sessions_csrf.py`, `test_mfa.py`, `test_passwords.py`, `test_crypto.py`, `test_middleware.py` |
| `models/` | ORM classes for the 19 tables, plus status and role tuples that mirror the CHECK constraints | `tenancy.py`, `auth.py`, `cases.py`, `documents.py`, `analysis.py`, `drafting.py`, `ops.py` | `Firm`, `User`, `Case`, `Document`, `Chunk`, `AnalysisRun`, `Draft`, `Job`, `AuditEvent`, … | `db` | `test_core.py`, `test_migrations.py` |
| `db.py` | Engine and session factories, `UTCDateTime`, `JSONType` (JSONB on PostgreSQL), constraint naming convention, **tenant hook** (`set_tenant`, plus an `after_begin` listener that sets `app.firm_id` for RLS) | `verdictum/db.py` | `make_engine`, `make_session_factory`, `get_db`, `set_tenant`, `create_dev_schema`, `Base` | `sqlalchemy`, `timeutils` | `test_core.py`, `test_postgres_rls.py` |
| `jobs.py` / `worker.py` | Job queue on the database (no Redis): enqueue in the caller's transaction, claim with `SKIP LOCKED`, retry with backoff (`30 s × 2^attempts`), requeue stale locks after 15 min, failure hooks; worker loop and housekeeping | `verdictum/jobs.py`, `verdictum/worker.py` | `enqueue`, `register_handler`, `run_pending_jobs`, `RetryableJobError`, `JobFailure`; `python -m verdictum.worker [--once]` | `db`, `models` and the handler modules | `test_jobs.py`, `test_cli_worker.py` |
| `cli.py` | Bootstrap: creates a firm and its first administrator. The password comes from `getpass` (typed twice) or from `--password-stdin` | `verdictum/cli.py` | `python -m verdictum.cli create-admin --firm-name … --firm-slug … --email … --full-name … [--password-stdin] [--mfa-required] [--use-existing-firm]` | `models`, `security.passwords`, `services.audit` | `test_cli_worker.py` |
| `config.py` | `Settings` from the `VERDICTUM_*` environment variables. HKDF-SHA256 derives purpose-specific keys from the master key, and key ids make rotation possible | `verdictum/config.py` | `get_settings`, `Settings.derived_key`, `Settings.derived_keys` | `pydantic-settings` | `test_config.py` |
| `errors.py` | `AppError` and the uniform error envelope `{"error": {code, message, details}, "request_id"}` | `verdictum/errors.py` | `AppError`, `not_found`, `forbidden`, `conflict`, `validation_failed`, … | | `test_core.py` |
| `logging.py` | JSON logs carrying the request id. Field names that look sensitive are redacted | `verdictum/logging.py` | `configure_logging`, `is_sensitive_key` | | `test_core.py` |
| `timeutils.py` | The single application clock, which tests can freeze | `verdictum/timeutils.py` | `utcnow`, `set_clock` | | used throughout |
| `languages.py`, `text/` | Language registry (content languages `hu`/`en`/`hi`/`mr`, legal profiles `hu`/`in` with their defaults, UI locales, Tesseract and page-label maps) and shared text utilities (Unicode scripts, invisible code points, search folding of Devanagari digits and nukta, Devanagari fragmentation score, word lists). The registry is code, not data: rows store only the codes | `verdictum/languages.py`, `text/scripts.py`, `text/lexicon.py` | `PROFILES`, `profile_spec`, `tesseract_languages_for`, `ocr_content_languages`, `page_label`, `parse_page_label`; `text.scripts.INVISIBLE_CODEPOINTS`, `normalize_query`, `deva_fragmentation` | | `test_languages.py`, `test_text_scripts.py`, `test_text_lexicon.py` |
| `legal_content/` | India legal profile content as data: taxonomy (24 items with English, Hindi and Marathi labels), nine starter templates, starter disclaimers. Installed into a firm by `services/legal_profiles.install_profile_defaults` (CLI `create-admin --install-defaults`, `POST /api/admin/settings/install-defaults`, profile switch) | `legal_content/in_taxonomy.py`, `in_templates.py`, `__init__.py` | `IN_TAXONOMY`, `IN_TEMPLATES`, `TaxonomySeed`, `STARTER_DISCLAIMERS` | | `test_legal_content_in.py` |

Non-Python assets in the package: `ai/prompts/*.md` (eight versioned Hungarian prompts in use, plus eight
India-profile prompts, `*_in` and `ocr_transcribe_generic`, which the services select for India-profile firms;
see [Prompts](prompts.md)), `ai/demo/fixtures/*.json` (hand-written analysis outputs for the sample case
in `samples/`, plus the signature sentences that recognise its documents; the `in_sample_case_*.json` files for the
Indian sample case in `samples/in/` are not used by the demo provider yet), and
`security/common_passwords.txt` (password blocklist).

---

## 3. Level 2: frontend packages

```mermaid
flowchart TD
    entry["main.tsx + App.tsx<br/>providers"]
    router["router.tsx<br/>lazy routes and guards"]
    auth["auth/<br/>AuthProvider, RequireAuth,<br/>RequireRole"]
    layout["layout/AppLayout.tsx<br/>shell and navigation"]
    pages["pages/<br/>18 page modules"]
    features["features/<br/>account, admin, analysis, cases,<br/>documents, drafts, qa, templates"]
    components["components/<br/>shared UI, SourceDrawer, badges"]
    apimod["api/<br/>per-area hooks on TanStack Query"]
    client["api/client.ts<br/>fetch wrapper, CSRF, errors"]
    i18n["i18n/<br/>en default, hu, 11 namespaces"]
    backend["Verdictum API"]

    entry --> router
    entry --> auth
    router --> layout
    router --> pages
    pages --> features
    pages --> apimod
    features --> components
    features --> apimod
    components --> apimod
    auth --> apimod
    apimod --> client
    client -->|"/api"| backend
    features --> i18n
    components --> i18n
```

| Package | Responsibility | Key files | Public interfaces | Owner tests |
|---|---|---|---|---|
| `main.tsx`, `App.tsx`, `theme.ts` | Bootstraps the app and nests the providers: i18n → Mantine → React Query → modals and notifications → auth → router. Visual identity: navy `#1B2A4A`, gold `#B8964E`, Inter typeface | `src/main.tsx`, `src/App.tsx`, `src/theme.ts` | none | `src/__tests__/router.test.tsx` |
| `router.tsx` | Code-split routes (`React.lazy`; page modules keep a default export). `RequireAuth` wraps the authenticated shell and `RequireRole(['admin'])` wraps `/admin/*`. Templates can be read by every firm user; the API allows only admins to write them | `src/router.tsx` | `routes`, `CASE_TABS`, `createAppRouter` | `src/__tests__/router.test.tsx` |
| `auth/` | Client auth state from the `me` query. Redirects for login, MFA and forced enrolment. Open-redirect-safe `next` handling. Formats for TOTP and recovery codes; client-side password policy | `AuthProvider.tsx`, `RequireAuth.tsx`, `RequireRole.tsx`, `redirect.ts`, `codes.ts`, `passwordPolicy.ts` | `useAuth()` (from `context.ts`), `safeNextPath` | `src/auth/__tests__/` |
| `api/` | One module per backend area. Each exports query keys, plain API functions and `use…` hooks. Polls while work is pending: documents `uploaded` / `processing`, analysis runs and admin jobs `queued` / `running`, drafts with `generation_state` `running`. Queries never retry 4xx responses (`queryClient.shouldRetryQuery`; network errors and 5xx are retried up to twice) | `client.ts`, `queryClient.ts`, `auth.ts`, `cases.ts`, `documents.ts`, `analysis.ts`, `qa.ts`, `drafts.ts`, `templates.ts`, `admin.ts`, `sources.ts`, `types.ts` | `api.get/post/put/patch/delete/upload/download`, `apiPath` (encodes path segments, rejects `.` and `..`), `ApiError`; hooks such as `useCases`, `useCaseDocuments`, `useStartAnalysis`, `useAskQuestion`, `useDraft`, `useChunk` | `src/api/__tests__/` |
| `pages/` | One module per route (table below) | `src/pages/*.tsx` | Default-exported page components | `src/pages/__tests__/` |
| `features/` | Feature UI composed by the pages. The three features that render AI output (`analysis`, `qa`, `drafts`) each have a `normalize.ts` that parses it **defensively**: every enum is checked against an allow-list, and malformed items degrade to empty values instead of breaking the page | `features/{account,admin,analysis,cases,documents,drafts,qa,templates}/` | Components such as `AnalysisTab`, `QATab`, `DocumentsTab`, `DraftsTab`, `DraftEditor`, `TemplateForm`, `UsersPanel` | `features/*/__tests__/` |
| `components/` | Shared UI: `PageHeader`, `EmptyState`, `StatusBadge`, `SupportBadge`, `SourceChip`, `SourceDrawer` (shows the cited passage with the quote highlighted), `ErrorAlert`, `ConfirmButton`, `RoleGate`, `LanguageSwitch` | `src/components/*`, `highlight.ts` (normalises text the same way as the backend verifier, so highlights match), `sourceView.ts` | Barrel export `components/index.ts` | `src/components/__tests__/` |
| `layout/` | Application shell with navigation | `src/layout/AppLayout.tsx` | `AppLayout` | `src/layout/__tests__/` |
| `i18n/` | i18next setup. `en` is the default and fallback, `hu` is a full translation, `hi` and `mr` are machine translations awaiting native review ([translations.md](translations.md)). `en` and `hu` are bundled statically; `hi` and `mr` are lazy chunks loaded by `ensureLanguageLoaded` before a switch. Namespaces: `common`, `auth`, `errors`, `cases`, `documents`, `analysis`, `qa`, `drafts`, `templates`, `admin`, `account`. A parity test fails when the four languages differ. `languages.ts` lists the language dropdown's choices, all selectable; `hi` and `mr` carry the *MT* badge | `src/i18n/index.ts`, `languages.ts`, `format.ts`, `locales/{en,hu,hi,mr}/*.json` | `useTranslation(ns)`, `useFormatters()`, `ensureLanguageLoaded(lng)` | `src/i18n/__tests__/parity.test.ts`, `terminology.test.ts`, `lazyLoad.test.ts`, `format.test.ts` |
| `test/` | Test harness: providers, a fetch mock, fixtures | `src/test/*` | `renderWithProviders`, `installFetchMock` | none |

**Route → page → feature map** (from `src/router.tsx` and each page's imports):

| Route | Page | Feature components | API module |
|---|---|---|---|
| `/login`, `/login/mfa` | `LoginPage`, `MfaPage` | none | `api/auth.ts` |
| `/invite/:token` | `InviteAcceptPage` | none | `api/auth.ts` |
| `/` | `DashboardPage` | `cases/CaseCard`, `cases/AiCostTile`, `cases/CreateCaseModal` | `api/cases.ts` |
| `/cases` | `CasesPage` | `cases/CasesTable`, `cases/CreateCaseModal` | `api/cases.ts` |
| `/cases/:caseId/:tab?` | `CaseDetailPage` | Tabs: `cases/OverviewTab`, `documents/DocumentsTab`, `analysis/AnalysisTab`, `qa/QATab`, `drafts/DraftsTab`, `cases/MembersTab` | `cases`, `documents`, `analysis`, `qa`, `drafts` |
| `/cases/:caseId/documents/:documentId` | `DocumentPage` | `documents/DocumentViewer` | `api/documents.ts`, `api/sources.ts` |
| `/cases/:caseId/drafts/:draftId` | `DraftEditorPage` | `drafts/DraftEditor` with `ReviewPanel`, `RevisionBox`, `VersionHistory`, `VersionDiffModal`, `DraftStatusControl` | `api/drafts.ts` |
| `/templates`, `/templates/:templateId` | `TemplatesPage`, `TemplateEditorPage` | `templates/TemplatesTable`, `TaxonomySelect`, `TemplateForm`, `TemplateView` | `api/templates.ts` |
| `/admin/users` | `AdminUsersPage` | `admin/UsersPanel`, `admin/InvitationsPanel` | `api/admin.ts` |
| `/admin/usage` | `AdminUsagePage` | `admin/UsageSummary`, `UsageCharts`, `UsageTables`, `UsagePeriodPicker` | `api/admin.ts` |
| `/admin/audit` | `AdminAuditPage` | `admin/AuditTable`, `AuditFiltersBar`, `AuditExportLink` | `api/admin.ts` |
| `/admin/jobs` | `AdminJobsPage` | `admin/JobsTable` | `api/admin.ts` |
| `/admin/settings` | `AdminSettingsPage` | `admin/FirmSettingsCard`, `admin/TaxonomyManager` | `api/admin.ts` |
| `/account/security` | `AccountSecurityPage` | `account/ProfileCard`, `ChangePasswordCard`, `MfaCard`, `SessionsCard` | `api/auth.ts` |
| `*` (inside the shell) | `NotFoundPage` | none | none |

`RouteErrorPage` is the `errorElement` of every top-level route. It is the only page that is not lazy-loaded.

> **Browser tests:** `frontend/e2e/screenshots.spec.ts` (Playwright) signs in and captures the
> [screenshots](screenshots.md) against a seeded stack. Functional end-to-end specs are **not implemented yet**.
> See [Testing](testing.md).

---

## 4. Level 3: ingestion pipeline

**Responsibility:** turn an untrusted upload into an encrypted original plus page-level text and
citation-ready chunks with exact character offsets.

```mermaid
flowchart TD
    up["upload endpoint<br/>api/documents.py"]
    spool["validate.spool_upload<br/>byte cap and SHA-256"]
    val["validate.validate_upload<br/>magic bytes, PDF and DOCX checks"]
    put["storage.put<br/>AES-256-GCM blob"]
    reg["pipeline.accept_upload<br/>Document row, job, audit - one commit"]
    queue[("jobs table<br/>document.ingest")]
    handler["pipeline.handle_ingest_job<br/>status processing"]
    reval["decrypt and re-validate"]
    pdf["extract_pdf<br/>PDFium text layer"]
    ocr["ocr.PageOcr<br/>Tesseract, optional vision"]
    docx["extract_docx<br/>paragraphs and table rows"]
    norm["normalize.normalize_text"]
    chunk["chunking.chunk_page<br/>max 1200 chars, page-local"]
    done["replace_pages<br/>pages and chunks, status ready"]
    fail["mark_document_failed<br/>status failed, error_code"]

    up --> spool --> val --> put --> reg --> queue --> handler --> reval
    reval -->|PDF| pdf
    reval -->|DOCX| docx
    pdf -->|"page under 25 chars"| ocr
    pdf --> norm
    ocr --> norm
    docx --> norm
    norm --> chunk --> done
    handler -.->|"permanent error"| fail
```

| Step | What happens | File |
|---|---|---|
| Spool | Copies the stream to an anonymous temp file in 1 MiB pieces. Enforces `VERDICTUM_MAX_UPLOAD_MB` (default 25) on the bytes actually received, never trusting `Content-Length`. Computes SHA-256 | `services/ingestion/validate.py` |
| Validate | Checks the extension **and** the magic bytes. **PDF:** opened with PDFium; must not need a password (`pdf_encrypted`) and must have 1 to `VERDICTUM_MAX_PAGES` (500) pages. JavaScript or embedded files only add the `pdf_active_content` warning. **DOCX:** at most 2000 ZIP entries, at most 200 MB uncompressed, compression ratio at most 100, no traversal, absolute, duplicate or encrypted entries (`archive_suspicious`); macros, `.docm` / `.dotm` and remote templates give `macro_not_allowed`. Anything else: 415 `unsupported_file_type`. `sanitize_filename` builds the display name | `validate.py` |
| Store | Random 32-hex key, AAD = `<firm_id>:<document_id>`, atomic write (temp file + `os.replace`), path confined to the storage root | `services/storage.py`, `security/crypto.py` |
| Register | `Document(status=uploaded)`, the `document.ingest` job and the `document.uploaded` audit event commit together. The job exists if and only if the document does. If the commit fails, the blob is removed again | `pipeline.py` |
| Extract PDF | PDFium text layer per page. A page with fewer than 25 non-whitespace characters goes to OCR. Every PDFium call holds `PDFIUM_LOCK`, because PDFium is not thread-safe | `extract_pdf.py`, `services/ingestion/__init__.py` |
| OCR | Tesseract on a 300 DPI grayscale render, with the models of the document's content language (hu `hun+eng`, en `eng`, hi `hin+eng`, mr `mar+eng`) within the allow-list `VERDICTUM_OCR_LANGUAGES` (default `hun+eng+hin+mar`). If Tesseract is unavailable (or `VERDICTUM_OCR_ENGINE=none`), fails on the page, or its mean word confidence is below the language's threshold (60; 83 for Hindi and Marathi, calibrated on the OCR proof pages), and both `VERDICTUM_OCR_VISION_FALLBACK=true` (with a non-demo provider) and the firm's switch `firms.ocr_vision_fallback` (off for new India-profile firms) are on, the page image goes to Claude vision (`ocr_transcribe` prompt for Hungarian documents, `ocr_transcribe_generic` for English, Hindi and Marathi ones; usage purpose `ocr.vision`; skipped when the AI budget is used up). Without a usable fallback the document gets `ocr_low_confidence`, `ocr_unavailable`, `ocr_language_unavailable` or `ocr_failed`. A page of a Hindi or Marathi PDF whose text layer looks broken (words split apart by PDFium, or a legacy Shree-Lipi or Kruti Dev font) is read again with Tesseract only, never vision; the OCR text replaces the layer when its mean confidence reaches the language's threshold (83) and it is better, otherwise the document gets `text_layer_suspect`. PDFium's lock is released while OCR runs, and long OCR runs refresh the job lock (heartbeat, at most once a minute). Tesseract text of a Hindi document gets each `|` that stands for a danda turned back into `।` (`||` into `॥`, the spaces before it removed; `extract_pdf.ocr_page_text`, `text/scripts.restore_ocr_danda`); a line with two or more bars (a table row), vision text (its prompt writes the danda and separates table cells with `" \| "`), Marathi, English and Hungarian OCR text and every text layer stay as read | `ocr.py`, `extract_pdf.py`, `pipeline.py` |
| Extract DOCX | Body paragraphs and table rows in document order, including tracked insertions but not deletions. Grouped into blocks of at most 12 units or about 3,000 characters, labelled `¶ a–b` | `extract_docx.py` |
| Normalise | Line endings, NFC, soft hyphens, invisible and bidi characters, Hungarian-aware rejoining of words hyphenated at line ends, non-BMP characters replaced (so offsets match between Python and JavaScript) | `normalize.py` |
| Chunk | Paragraph-aware and page-local, at most 1,200 characters, Hungarian-aware sentence splitting (`Kft.`, `Ptk.`, `2026. július 14.`, …), and `chunk.text == page.text[start:end]` always holds | `chunking.py` |
| Persist | Replaces the pages and chunks (idempotent), then sets `ready`, `page_count`, `ocr_used`, `warnings`, `language` and `processed_at` | `pipeline.replace_pages`, `process_document` |
| Fail | Permanent errors raise `JobFailure` with a code (`pdf_encrypted`, `pdf_unreadable`, `docx_unreadable`, `too_many_pages`, `file_missing`, `file_corrupted`, …). Storage I/O errors and transient database errors are retryable. When the job finally fails, the failure hook sets `status=failed` and `error_code` | `pipeline.mark_document_failed`, `jobs.py` |

**Public interfaces:** `POST /api/cases/{case_id}/documents` (multipart, `editor` role; rate limit 100 per
hour), `GET /api/documents/{document_id}`, `…/file`, `…/pages/{page_no}`, `GET /api/chunks/{chunk_id}`,
`GET /api/cases/{case_id}/search`, `DELETE /api/documents/{document_id}` (`owner` role).

**Search** (`services/search.py`): each passage is searched in its own content language. On PostgreSQL a case
whose ready documents are all Hungarian runs `to_tsvector('hungarian', text) @@ websearch_to_tsquery('hungarian', :q)`
ranked by `ts_rank`, as before. Any other case gets one `OR` branch per language with a literal language check:
English passages with the `english` configuration, Hindi and Marathi passages with `to_tsquery('simple', …)` over
the Devanagari-folded text (`translate(text, …)`), the expressions of the partial indexes `ix_chunks_fts_en` and
`ix_chunks_fts_deva`. A query of exclusions only finds nothing there. In the English and Hungarian branches a query with Devanagari
digits runs in both digit forms, as typed and with Latin digits (`search.digit_forms`, `text.scripts.fold_deva_digits`;
`websearch_to_tsquery(q) || websearch_to_tsquery(q_latin)`, query-side only: their index expressions are unchanged),
so `००४५१२` finds `004512` in every language and still finds `००४५१२` written in an English or Hungarian passage. On SQLite it scans the case's chunks in
Python with prefix stemming (Devanagari: folding and `deva_stem`). Both return plain-text snippets with highlight
offsets. Under RLS (the application role) PostgreSQL does not use the GIN indexes and filters through
`ix_chunks_case_id` instead; see [Data model §6](data-model.md#6-postgresql-only-objects-created-by-the-migration).

**Owner tests:** `test_ingestion_validate.py`, `test_ingestion_extract.py`, `test_ingestion_normalize.py`,
`test_ingestion_chunking.py`, `test_ingestion_pipeline.py`, `test_documents_api.py`, `test_storage.py`,
`test_search_service.py`; frontend `features/documents/__tests__/`.

> **Not yet implemented:** malware or antivirus scanning of uploads, and a user-facing "re-process document"
> action (an administrator can retry a failed ingest job instead).

---

## 5. Level 3: AI layer

**Responsibility:** every interaction with the language model. It selects and escapes the case passages,
renders versioned prompts, calls the configured provider, validates structured output, verifies every quote
on the server, and records token usage and cost. Services above it never touch the Anthropic SDK.

```mermaid
flowchart LR
    caller["services<br/>analysis, qa, drafting,<br/>ingestion OCR"]
    select["context.select_passages<br/>token budget, S and D refs"]
    bundle["context.render_bundle<br/>escaped passage XML"]
    prompts["prompts.load_prompt<br/>id at version"]
    provider["provider.get_provider"]
    anth["AnthropicProvider<br/>Claude API or Bedrock"]
    demo["DemoProvider<br/>offline, deterministic"]
    verify["verification.annotate<br/>quote check, support"]
    cite["qa.resolve_answer<br/>native citations to chunk ids"]
    usage["services/usage.record_usage<br/>pricing.cost"]
    store[("analysis_runs, qa_exchanges,<br/>draft_versions, ai_usage")]

    caller --> select --> bundle --> provider
    caller --> prompts --> provider
    provider --> anth
    provider --> demo
    anth -->|"structured output"| verify
    demo -->|"structured output"| verify
    anth -->|"cited answer"| cite
    demo -->|"cited answer"| cite
    verify --> store
    cite --> store
    caller --> usage --> store
```

Analysis and drafting use structured output and server-side quote verification. Q&A uses the provider's
native citations instead: `services/qa.resolve_answer` maps each citation back to a chunk of the request and
drops citations that point outside it. Vision OCR (`transcribe_page_image`) returns plain text and is not
verified; only its usage is recorded.

| Block | Responsibility | Key files | Interface |
|---|---|---|---|
| Provider contract | Provider-neutral types and the error hierarchy: `AIRetryableError` (`ai_unavailable`, retried), `AIRefusalError` (`ai_refused`), `AITruncatedError` (`ai_output_truncated`), `AIConfigurationError` (`ai_misconfigured`), `AIRequestError` (`ai_request_failed`). Every error carries `usage` when the provider answered, so failed calls are still costed | `ai/provider.py` | `LLMProvider.generate_structured`, `.answer_with_citations`, `.transcribe_page_image`; `get_provider(settings)` |
| Claude implementation | One class for the Claude API and Amazon Bedrock. The system prompt and the passage bundle are cached blocks (`cache_control: ephemeral`). Effort is set through `output_config.effort`. Structured output uses `output_config.format` with the SDK's JSON schema; `stop_reason` is checked **before** validation. Optional server-side refusal fallback (`VERDICTUM_AI_FALLBACKS`, Claude API only). No tools, no temperature settings, no prefill | `ai/anthropic_provider.py` | `AnthropicProvider(settings, platform="anthropic" \| "bedrock")` |
| Demo provider | Offline and deterministic. Generators registered per output schema return **verbatim** quotes from the passages they receive, so verification behaves as in production. **Analysis:** for the bundled sample case (`samples/`, recognised by signature sentences) it returns the hand-written Hungarian fixtures in `ai/demo/fixtures/`; for other documents it uses conservative keyword heuristics. **Drafting:** pattern-based composers keyed by template objective and section key (`COMPOSERS`: sections of the four default templates, richest for the payment demand and the statement of claim) plus a generic composer for every other section, with `[[HIÁNYZÓ: …]]` markers for missing facts. **Q&A:** keyword overlap; cites the best-matching passages or says that nothing was found. Vision OCR is never sent to the demo provider. Reports provider `demo`, model `demo-offline`, zero tokens and zero cost | `ai/demo/__init__.py`, `analysis.py`, `qa.py`, `drafting.py`, `fixtures/*.json` | `DemoProvider`, `register_structured`, `register_qa` |
| Context selection | If the whole case fits `VERDICTUM_AI_CONTEXT_TOKEN_BUDGET` (150,000), every passage is sent. Otherwise each document's first passage is kept, the rest are ranked by lexical relevance to focus terms, and `truncated` is recorded. Refs (`D1`, `S12`) are local to the request; database ids never reach the model. Text is XML-escaped and stripped of control and bidi characters | `ai/context.py` | `select_passages`, `render_bundle`, `context_note`, `RefMap`, `build_citation_documents` |
| Prompts | Versioned Markdown with front matter (`id`, `version`, `purpose`, `placeholders`). Placeholders are checked when the file is loaded, and values are XML-escaped when rendered. Results store `Prompt.ref` = `id@version` | `ai/prompts/loader.py`, `ai/prompts/*.md` | `load_prompt(id).render(**values)` |
| Output schemas | Pydantic models for `FactsOutput`, `IssuesOutput`, `EvidenceOutput` and `DraftSectionOutput`. Field descriptions are prompt text. `[[HIÁNYZÓ: …]]` markers force `needs_review` | `ai/schemas/*.py` | Model classes; `has_missing_marker`, `missing_markers` |
| Verification | Every `{ref, quote}` is checked against the passage it names: an exact normalised substring scores 100. Otherwise a fuzzy match with `partial_ratio ≥ 90` counts, but only for quotes of 12 to 1,000 normalised characters, and only if the matched region contains every number of the quote (digit-group separators and grouping commas ignored, so `4,50,000` = `450000` and `1,500` = `1500` on both sides) and the same count of negation words (`nem`, `sem`, `nincs`, … / `not`, `no`, … / Hindi and Marathi `नहीं`, `नाही`, …) as the quote, and no Devanagari word of the quote stands there with or without a negating prefix (`वैध`/`अवैध`, `उचित`/`अनुचित`). Devanagari digits, nukta and chandrabindu variants are folded on both sides. A quote longer than its passage is compared with the full `ratio`. An unknown ref scores 0. Each source item gets `support`; the result gets a `review` summary | `ai/verification.py` | `annotate`, `verify_sources`, `support_of`, `match_score`, `prompt_view` |
| Pricing | USD-per-million-token price table, including cache-write and cache-read prices. Unknown models are priced at the most expensive known rate | `ai/pricing.py` | `cost(usage)`, `set_price` |
| Usage and budget | One `ai_usage` row per provider call, failed calls included. A soft monthly budget per firm (402 `ai_budget_exceeded`) | `services/usage.py` | `record_usage`, `record_failure`, `check_budget` |

**Callers:** `services/analysis.py` (`analysis.run` job, effort `VERDICTUM_AI_EFFORT_ANALYSIS`),
`services/qa.py` (synchronous in the API request, native citations, effort `VERDICTUM_AI_EFFORT_QA`),
`services/drafting.py` (one call per AI section, effort `VERDICTUM_AI_EFFORT_DRAFT`), and
`services/ingestion/pipeline.py` (vision OCR fallback).

**Owner tests:** `test_ai_provider.py`, `test_ai_anthropic_provider.py` (uses a fake client, no network),
`test_ai_context.py`, `test_ai_prompts.py`, `test_ai_schemas.py`, `test_ai_verification.py`,
`test_ai_pricing.py`, `test_ai_usage.py`, `test_ai_demo.py`, `test_demo_analysis.py`, `test_demo_qa.py`,
`test_demo_sample_fixtures.py`, `test_analysis_job.py`, `test_analysis_api.py`, `test_qa_api.py`,
`test_qa_citations.py`.

> **Status:** no real Claude API key was used while building v1. All AI behaviour was exercised through the
> demo provider and fake SDK clients. An evaluation run against the real model is a roadmap item. See
> [AI pipeline](ai-pipeline.md).

---

## 6. Level 3: drafting

**Responsibility:** produce a Hungarian legal draft from a firm template and the case documents, one section
at a time. Every factual paragraph is grounded in a verified source, and every missing fact is marked. The
lawyer can then revise, edit, version, review and export the draft.

```mermaid
flowchart TD
    tpl["templates<br/>fixed and ai sections"]
    create["drafting.create_draft<br/>draft running + job"]
    gen["draft.generate job<br/>run_generation"]
    fixed["render_fixed_section<br/>allowlisted placeholders"]
    aisec["one AI call per section<br/>draft_section prompt"]
    verify["ai_section_from_output<br/>verify sources, flags"]
    progress["generation_progress<br/>done and total, partial"]
    store["_store_version<br/>compare-and-swap"]
    versions[("draft_versions<br/>v1, v2, ... never updated")]
    revise["draft.revise job<br/>targeted AI sections only"]
    manual["apply_manual_edit<br/>manual_edit version"]
    export["docx_export.build_docx"]

    tpl --> create --> gen
    gen --> fixed
    gen --> aisec --> verify
    fixed --> progress
    verify --> progress
    progress --> store --> versions
    versions -->|"current version"| revise --> store
    versions -->|"current version"| manual --> store
    versions -->|"any version"| export
```

The first version has source `ai_generate`, revisions `ai_revise`, and lawyer edits `manual_edit`.

| Block | Responsibility | Key files | Interface |
|---|---|---|---|
| Templates | Firm-scoped CRUD and validation. Sections are `fixed` (boilerplate) or `ai` (instructions for the model). An `ai` section needs instructions and a `fixed` section needs text. Fixed text uses single-pass replacement of six allowlisted placeholders and never a template engine; unknown placeholders are left in place and flagged, and a placeholder whose case field is empty becomes a flagged `[[HIÁNYZÓ: …]]` marker. A `PUT` increases `version`, and `DELETE` only deactivates | `services/templates.py`, `schemas/templates.py`, `api/templates.py` | `GET/POST /api/templates`, `GET/PUT/DELETE /api/templates/{template_id}` (writes: admins only) |
| Template library | Four default Hungarian templates as data: fizetési felszólítás (payment demand), keresetlevél (statement of claim), írásbeli ellenkérelem (written defence), munkajogi jogi vélemény (employment-law opinion) | `services/template_library.py` | `DEFAULT_TEMPLATES`, `REQUIRED_TAXONOMY`; `services/templates.install_default_templates` (idempotent, needs the taxonomy keys in `REQUIRED_TAXONOMY` first; **not called by any command or endpoint yet**, see [Data model §11](data-model.md#11-known-gaps-and-discrepancies)) |
| Generation | Walks the template sections in order. Fixed sections are rendered; each AI section is one structured call that receives the case passages, the latest succeeded analysis results (sources stripped, size-capped) and the earlier sections. Progress and each `ai_usage` row are committed after every section, so a retried job resumes after the last completed one. A failed **optional** section becomes a flagged `[[HIÁNYZÓ: …]]` placeholder. Starting a draft needs the `editor` case role, an active template, at least one `ready` document and remaining AI budget | `services/drafting.py` (`run_generation`, `render_fixed_section`, `ai_section_from_output`) | `POST /api/cases/{case_id}/drafts` (202) |
| Revision | Regenerates only the targeted AI sections (all AI sections when none are named) with the lawyer's feedback and copies every other section unchanged. Paragraphs whose text is unchanged keep their id, sources and flags. If the draft gained a newer version in the meantime, the job fails with `version_conflict` | `drafting.request_revision`, `run_revision` | `POST /api/drafts/{draft_id}/revise` (202) |
| Manual edit | Optimistic concurrency on `base_version_no`. Listed paragraphs get new text (empty text removes the paragraph), the review flags are recomputed, and a `manual_edit` version is created | `drafting.apply_manual_edit` | `POST /api/drafts/{draft_id}/versions` (201, or 409 `version_conflict`) |
| Lifecycle | `draft` → `in_review` → `final`. Only a case owner can finalise a draft or reopen a final one. While a generation is running, the draft cannot be edited, revised, sent to review or finalised; a final draft cannot be edited or revised. Deleting a draft needs the `owner` case role | `drafting.change_status`, `delete_draft` | `PATCH` / `DELETE /api/drafts/{draft_id}` |
| DOCX export | Editable Word file: A4, firm name in the header, review notice in the footer, `[n]` citation markers, a closing "Források" (sources) list showing verified (✓) and unverified (⚠) quotes, flagged paragraphs highlighted with a Word comment, `[[HIÁNYZÓ]]` markers in bold red | `services/docx_export.py` | `GET /api/drafts/{draft_id}/versions/{version_no}/export.docx` |
| Frontend | Draft list and creation, editor with review panel, revision box, version history and diff (`diff` library), unsaved-changes guard | `frontend/src/features/drafts/*`, `pages/DraftEditorPage.tsx`, `features/templates/*` | none |

**Owner tests:** `test_templates_api.py`, `test_templates_render.py`, `test_drafts_api.py`,
`test_drafts_jobs.py`, `test_drafts_lifecycle.py`, `test_drafts_helpers.py`, `test_drafts_demo.py`,
`test_docx_export.py`; frontend `features/drafts/__tests__/`, `features/templates/__tests__/`,
`pages/__tests__/DraftEditorPage.test.tsx`, `pages/__tests__/TemplatePages.test.tsx`.

---

## 7. Level 3: authentication and security

**Responsibility:** authenticate users, keep every request within the caller's firm and case role, and harden
the HTTP surface. The diagram follows one request through the layers.

```mermaid
flowchart TD
    req["HTTP request"]
    mw["SecurityMiddleware<br/>request id, origin check,<br/>body limits, headers, access log"]
    route["router endpoint"]
    getauth["deps.get_auth<br/>vd_session cookie to AuthSession"]
    tenant["db.set_tenant<br/>app.firm_id for RLS"]
    csrf["csrf.verify_csrf<br/>unsafe methods"]
    mfa["MFA gate<br/>mfa_required or enrolment"]
    role["require_firm_role or<br/>get_case_for_user"]
    rl["rate_limit<br/>DB fixed window"]
    svc["service call"]

    req --> mw --> route --> getauth --> tenant --> csrf --> mfa --> role --> rl --> svc
```

FastAPI may resolve the `rate_limit` dependency before or after the role check, depending on how an endpoint
declares its dependencies. The diagram shows the logical layers, not a guaranteed order.

| Module | Responsibility | Interface |
|---|---|---|
| `security/middleware.py` | Pure ASGI, safe for streaming responses. Accepts or generates an `X-Request-ID`. **Origin check** on unsafe methods (`403 origin_rejected`). JSON body limit `VERDICTUM_MAX_JSON_BODY_BYTES` and upload limit, both enforced on the streamed bytes. CSP, nosniff, frame-ancestors, Referrer-Policy, Permissions-Policy, COOP/CORP, HSTS when cookies are Secure, `Cache-Control: no-store` on `/api`. Last-resort 500 envelope. One JSON access-log line per request, with invitation tokens redacted | `SecurityMiddleware` |
| `security/sessions.py` | Opaque 256-bit tokens. Only the SHA-256 is stored. Idle timeout (`VERDICTUM_SESSION_IDLE_MINUTES`, default 30) and absolute lifetime (`VERDICTUM_SESSION_ABSOLUTE_HOURS`, default 12). Rotation after MFA verification, password change and MFA enrolment | `create_session`, `resolve_session`, `rotate_session`, `revoke_user_sessions`, `set_session_cookies` |
| `security/csrf.py` | Signed double-submit: `vd_csrf` = HMAC-SHA256 of the **server-side** session id. The client echoes it in `X-CSRF-Token` | `csrf_token_for`, `verify_csrf` |
| `security/mfa.py` | TOTP (RFC 6238, ±1 step, replay guard through `mfa_last_step`). Ten recovery codes, stored as keyed hashes | `verify_totp`, `generate_recovery_codes`, `consume_recovery_code` |
| `security/passwords.py` | Argon2id. Passwords are NFKC-normalised first. Policy: 12–128 characters, must not equal the e-mail address or its local part (nor contain a local part of 4 or more characters), checked against a blocklist. `dummy_verify` makes unknown e-mails take as long as wrong passwords | `hash_password`, `verify_password`, `password_policy_violations` |
| `security/crypto.py` | AES-256-GCM blob format `VDE1 \| key_id \| nonce \| ciphertext+tag`, with keys derived per purpose by HKDF | `encrypt_document`, `decrypt_document`, `encrypt_small`, `decrypt_small` |
| `security/rate_limit.py` | Fixed-window counters in the database, one atomic upsert per check, each in its own transaction (counters survive a rolled-back request) | `RateLimiter`, `check_and_increment`, `purge_expired` |
| `security/request_info.py` | Client IP with safe proxy handling (`VERDICTUM_TRUST_PROXY_HEADERS`, `VERDICTUM_TRUSTED_PROXY_COUNT`); sanitised user agent | `client_ip`, `user_agent` |
| `api/deps.py` | Builds the `AuthContext`. Firm roles `assistant` < `lawyer` < `admin`; case roles `viewer` < `editor` < `owner`. Objects of another firm, missing objects and cases without membership all return **404**; an insufficient role returns **403** | `get_auth`, `require_firm_role`, `get_case_for_user`, `load_case_scoped`, `rate_limit` |
| `api/auth.py`, `api/invitations.py` | Login answers the same way and takes about the same time for unknown accounts as for wrong passwords (a dummy Argon2 check runs), with a per-account lockout (5 failures → 15 min, doubling up to 4 h). MFA endpoints. Password change. Session list and revocation. Single-use invitation acceptance | `/api/auth/*`, `/api/invitations/{token}` |
| `db.py` (tenant hook) | Sets `app.firm_id` at the start of every transaction, which activates PostgreSQL RLS as a second line of defence | `set_tenant` |

**Owner tests:** `test_middleware.py`, `test_sessions_csrf.py`, `test_mfa.py`, `test_passwords.py`,
`test_crypto.py`, `test_deps.py`, `test_auth_login.py`, `test_account.py`, `test_invitations.py`,
`test_admin_access.py`, `test_postgres_rls.py`; frontend `src/auth/__tests__/`, `src/api/__tests__/`,
`pages/__tests__/LoginPage.test.tsx`, `MfaPage.test.tsx`, `AccountSecurityPage.test.tsx`.

See [Security](security.md) for the threat model and the control catalogue.

---

## 8. Dependency rules and known deviations

Rules the code follows (checked by reading the imports on 2026-10-17):

* Only `ai/anthropic_provider.py` imports the `anthropic` SDK. Everything else uses the `LLMProvider`
  protocol.
* `models`, `security` and `ai` never import from `services` or `api`.
* Job payloads carry ids only. Handlers load everything else from the database within the job's tenant.
* All time-dependent code uses `timeutils.utcnow()`.

Known deviations, kept as small technical debt:

| Deviation | Where | Impact |
|---|---|---|
| A service imports from the API layer | `services/admin.py` imports `AuthContext` and `Pagination` from `api/deps.py` | Admin services cannot be reused outside the HTTP context without that type. Low impact |
| Services import API schemas | `services/drafting.py` (`DraftVersionCreate`), `services/templates.py` (`TemplateIn`), `services/admin.py` (the response models in `schemas/admin.py`, plus `UserRef`) | Couples domain functions to the request and response shapes. Acceptable at this size |
| The AI layer reads the database | `ai/context.py` loads `Chunk` / `Document` / `DocumentPage` rows itself | Passage selection is not a pure function. It applies its own `firm_id` filter as defence in depth |
| The demo seed reaches into several layers | `seed.py` builds the request schemas and calls the services directly (with a transient `AuthContext` for the admin services) instead of going through HTTP | It must follow service signature changes; `tests/test_seed.py` catches breakage. Low impact |

---

## 9. Where to change what

| Change | Touch these blocks |
|---|---|
| Add an API endpoint | `api/<area>.py` (with the right `deps` guard), `schemas/<area>.py`, `services/<area>.py`, the audit action in `services/audit.record`, `frontend/src/api/<area>.ts`, i18n error codes in all four languages, tests on both sides. Checklist: [Development](development.md) |
| Add an analysis step | `services/analysis.STEP_SPECS` and `STEPS`, `ANALYSIS_STEPS` and the CHECK in `models/analysis.py` plus a **new Alembic migration** that replaces `ck_analysis_runs_step`, the `AnalysisStep` literal in `schemas/analysis.py`, a new output model in `ai/schemas/analysis.py`, a new prompt file and its id in `ai/prompts/loader.PROMPT_IDS`, a demo generator in `ai/demo/analysis.py`, `AI_PURPOSES` in `services/usage.py`, the step loop in `services/drafting.analysis_context`, and on the frontend a result view in `frontend/src/features/analysis/results/` plus `features/analysis/normalize.ts` |
| Change a prompt | `ai/prompts/<id>.md`. Increase `version`; placeholders are validated on load. See [Prompts](prompts.md) |
| Support a new file type | `services/ingestion/validate.py` (extension, magic bytes and checks, `detect_kind`), a new extractor and its branch in `pipeline.process_document`, `SUPPORTED_MIME_TYPES` in `services/ingestion/__init__.py`, and the client-side check in `frontend/src/features/documents/documentUtils.ts` (`ALLOWED_EXTENSIONS`, `UPLOAD_ACCEPT`, `checkUploadFile`) |
| Add a template placeholder | `services/templates.ALLOWED_PLACEHOLDERS`, `placeholder_values` and `MISSING_VALUE_LABELS`, `frontend/src/api/templates.ts` (`ALLOWED_PLACEHOLDERS`), `features/templates/PlaceholderHelp.tsx` |
| Change a table | ORM model **and** a new Alembic revision. A new tenant table also needs RLS and grants in that revision (see the `RLS_TABLES` pattern in `0001_initial.py`) and an entry in `RLS_TABLES` in `tests/test_migrations.py`, which `tests/test_postgres_rls.py` imports |
| Swap the AI provider | Implement `LLMProvider` and add a branch to `ai/provider.get_provider` and to the `VERDICTUM_LLM_PROVIDER` literal in `config.py` |
