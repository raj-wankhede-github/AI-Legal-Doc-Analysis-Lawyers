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
| **Status** | Describes the code as of 2026-10-17 (v1 showcase build), with the language and legal-profile blocks (Hindi, Marathi and the India legal profile, built and merged into `main` in phases; per-phase status in [the design folder](design/indic/README.md)) rechecked on 2026-10-27, as were the fixes of the UI test campaign of the same day. All paths are relative to the repository root |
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
        tess["Tesseract OCR<br/>hun, eng, hin, mar, mar_best"]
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
| **Web SPA** | Every screen; UI in English (default), Hungarian (full translation), Hindi and Marathi (machine-translated, native review pending); talks only to `/api` | `frontend/src/` | Static build served by Caddy. In development: Vite on `:5173`, which proxies `/api` to `:8000` | JSON over HTTP with cookies, plus the `X-CSRF-Token` header on unsafe methods | `frontend/src/**/__tests__/` (Vitest, 58 files) |
| **Edge** | TLS termination (automatic HTTPS for a real domain), Host validation, security headers, SPA fallback, reverse proxy, upload body limit (`VERDICTUM_PROXY_MAX_UPLOAD`, default `30MB`) | `deploy/Caddyfile`, `frontend/Dockerfile` | `web` container, the only one that publishes ports (default `127.0.0.1:8080` / `8443`) | HTTP(S) | CI job `docker` in `.github/workflows/ci.yml`: validates the compose file, builds both images, scans them with Trivy (fails on fixable CRITICAL findings), then a compose smoke test checks `/api/ready` through Caddy, the CSP / `frame-ancestors` / `nosniff` headers, that the `Server` header is removed, and that `migrate` exits with 0 |
| **API** | REST API, authentication and authorisation, upload acceptance, search, synchronous Q&A, DOCX export, administration | `backend/verdictum/` (`main.py`, `api/`, `services/`, …) | `api` container: `uvicorn verdictum.main:app` on `:8000` | 78 HTTP operations under `/api` (see [API](api.md)); `/api/health`, `/api/ready` | `backend/tests/` (about 2,270 tests) |
| **Worker** | Background jobs `document.ingest`, `analysis.run`, `draft.generate`, `draft.revise`, `draft.email` (the e-mail about a batch draft), `budget_alert.email` (the AI budget alert to a firm's administrators, sent over SMTP when configured), `email_change.notice` (the notice of a changed sign-in address), `hearing.reminder`; recovery of stale locks; housekeeping every 600 s | `backend/verdictum/worker.py`, `backend/verdictum/jobs.py` | `worker` container: `python -m verdictum.worker`. In development optionally a thread inside the API (`VERDICTUM_WORKER_EMBEDDED=true`) | Polls the `jobs` table every `VERDICTUM_WORKER_POLL_SECONDS` (default 2.0 s) when idle | `tests/test_jobs.py`, `tests/test_cli_worker.py` |
| **Migrations** | Schema, Row-Level Security policies, append-only audit triggers, least-privilege grants | `backend/alembic/` (revisions `0001` initial schema, `0002` languages and legal profile, `0003` prefix search index, `0004` firm AI model settings, `0005` firm budget alerts, `0006` batch drafting) | One-shot `migrate` container with the schema-owner role | `alembic upgrade head` | `tests/test_migrations.py` (partly PostgreSQL-only) |
| **PostgreSQL** | System of record, full-text search per content language, job queue (`FOR UPDATE SKIP LOCKED`), rate-limit counters | none (schema: [Data model](data-model.md)) | `db` container `postgres:17-alpine` on an internal network with no egress | SQL. The app role (`verdictum_app`) is bound by RLS | `tests/test_postgres_rls.py` (marked `postgres`) |
| **Blob storage** | Original uploaded files, encrypted | `backend/verdictum/services/storage.py` | `storage` volume, mounted only into `api` and `worker` (and the optional `seed` service, see the note below) | `StorageBackend` protocol: `put` / `get` / `delete` | `tests/test_storage.py` |
| **AI provider** | Structured analysis and drafting output, cited answers, vision OCR | `backend/verdictum/ai/` | External HTTPS (Claude API, or Bedrock with the default region `eu-central-1`), or the in-process demo provider | `LLMProvider` protocol (§5) | `tests/test_ai_*.py`, `tests/test_demo_*.py` |
| **OCR engine** | Text for scanned PDF pages, and Tesseract-only re-reads of broken Hindi or Marathi text layers. Each document is read with the models of its content language only | `backend/verdictum/services/ingestion/ocr.py` | Tesseract subprocess. The `hun`, `eng`, `hin` and `mar` language packs, and `mar_best` for the Marathi cross-check, are installed in `backend/Dockerfile` (the build fails if `tesseract --list-langs` lacks one); `VERDICTUM_OCR_LANGUAGES` (default `hun+eng+hin+mar`) is the allow-list, `VERDICTUM_OCR_CROSS_CHECK` (default on) the cross-check | `pytesseract` | `tests/test_ingestion_extract.py` (Tesseract is mocked; the real-binary tests are skipped when Tesseract or its `hin`/`mar` models are not installed), `tests/test_ocr_selftest.py`, `tests/test_worker_ocr_packs.py`, `tests/test_ocr_cross_check.py`; CI runs `python -m verdictum.ocr_selftest` in the built image |

> **Demo data:** the compose file defines an optional one-shot `seed` service (`--profile demo`), and
> `Makefile` has `seed` / `stack-seed` targets. Both run `python -m verdictum.seed` (`backend/verdictum/seed/`),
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
    cli["cli.py<br/>create-admin, expire-invitation, expire-lock,<br/>queue-hearing-reminders"]
    lang["languages.py, text/<br/>language registry,<br/>text utilities"]
    content["legal_content/<br/>profile packs as data"]
    api["api/<br/>routers + deps.py"]
    schemas["schemas/<br/>API request and response models"]
    services["services/<br/>domain logic"]
    ingestion["services/ingestion/<br/>validate, extract, OCR, chunk"]
    ai["ai/<br/>provider, context, prompts,<br/>schemas, verification, pricing"]
    security["security/<br/>sessions, CSRF, MFA, crypto,<br/>rate limit, middleware"]
    models["models/<br/>SQLAlchemy ORM, 20 tables"]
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
    services --> content
    services --> lang
    ingestion --> lang
    ai --> lang
```

Every package also uses the `core` modules (configuration, errors, logging, clock). Those arrows are left out.
The language registry and text utilities (`languages.py`, `text/`) are used from almost every layer (models,
schemas and the API too); the diagram shows only the main users.
`jobs.py` imports the handler modules (`services/ingestion/pipeline.py`, `services/analysis.py`,
`services/drafting.py`) dynamically through `jobs.HANDLER_MODULES`, so the dashed arrow is a runtime
dependency, not a static import.

| Package / module | Responsibility | Key files | Public interfaces | Depends on | Owner tests |
|---|---|---|---|---|---|
| `main.py` | ASGI app factory. Refuses to start in production with unsafe settings (`Settings.production_problems()`), installs the error handlers and `SecurityMiddleware`, mounts the routers, optionally starts the embedded worker. `/api/docs` and `/api/openapi.json` are enabled only outside production | `verdictum/main.py` | `create_app(settings)`; the `app` attribute is built lazily | `api`, `security.middleware`, `db`, `config` | `test_core.py`, `test_config.py` |
| `api/` | HTTP layer: one router per area (`admin`, `analysis`, `auth`, `cases`, `documents`, `drafts`, `health`, `hearings`, `invitations`, `qa`, `templates`, `users`) plus shared dependencies | `api/*.py`, `api/deps.py` | 78 operations; `deps.get_auth`, `get_auth_allow_pending`, `get_auth_allow_enrollment`, `require_firm_role`, `get_case_for_user`, `load_case_scoped`, `rate_limit`, `enforce_rate_limit`, `pagination` | `schemas`, `services`, `security`, `models` | `test_*_api.py`, `test_auth_login.py`, `test_account.py`, `test_invitations.py`, `test_deps.py`, `test_admin_*.py` |
| `schemas/` | Pydantic request and response models. `StrictRequest` rejects unknown fields; input cleaning strips control characters and normalises e-mail addresses | `schemas/{admin,analysis,auth,cases,common,documents,drafts,qa,templates}.py` | `UserRef`, `Paginated`, `ErrorBody`, the per-area `*In` / `*Out` models | `pydantic` | Through the API tests |
| `services/` | Domain logic, one module per area. Functions take a `Session` and firm-scoped ids, write an audit event through `audit.record` in the caller's transaction, and usually leave the commit to the caller. Exceptions that commit themselves: the mutations in `admin/`, `ingestion/pipeline.accept_upload` (document row, job and audit event in one commit), `cases.delete_case` (commits before removing blobs), and the job handlers (they commit their progress) | `cases.py`, `analysis.py`, `qa.py`, `templates.py`, `template_library.py`, `legal_profiles.py`, `drafting.py`, `docx_export.py`, `docx_export_results.py`, `search.py`, `storage.py`, `taxonomy.py`, `usage.py`, `budget_alerts.py`, `draft_emails.py`, `hearings.py`, `hearing_calendar.py`, `ics.py`,`hearing_feed.py`,  `hearing_reminders.py`, `mail.py`, `audit.py`, `admin/` (one module per area), `firm_lock.py`, `ingestion/` | e.g. `cases.create_case` / `delete_case`, `analysis.create_analysis_run`, `qa.ask_question`, `drafting.create_draft` / `request_revision` / `apply_manual_edit`, `docx_export.build_docx`, `search.search`, `usage.record_usage` / `check_budget`, `budget_alerts.send_budget_alert` (job), `hearings.create_hearing` / `calendar_hearings` / `set_in_calendar`,`hearing_feed.create_feed` / `feed_owner`,  `hearing_reminders.queue_due_reminders` (worker pass) / `send_hearing_reminder` (job), `mail.connect`, `audit.record` | `models`, `ai`, `security.crypto`, `jobs` | See §4–§6 and the `test_*` files named after each module |
| `services/ingestion/` | Upload validation, the content language of a new document, PDF and DOCX extraction, OCR, normalisation, chunking, language detection, and the `document.ingest` job | `validate.py`, `extract_pdf.py`, `extract_docx.py`, `ocr.py`, `normalize.py`, `chunking.py`, `pipeline.py` | `pipeline.accept_upload`, `upload_language`, `change_content_language`, `detect_language`, `delete_document`, `handle_ingest_job` | `pypdfium2`, `python-docx`, `pytesseract`, `storage`, `ai` (vision fallback) | `test_ingestion_*.py` |
| `ai/` | Provider abstraction (Claude API, Bedrock, demo), passage selection and the escaped passage bundle, versioned prompts, output schemas, grounding verification, the fixed texts written into prompts and drafts per language, pricing | `provider.py`, `anthropic_provider.py`, `demo/`, `context.py`, `prompts/`, `schemas/`, `verification.py`, `output_text.py`, `pricing.py` | `get_provider`, `LLMProvider`, `select_passages`, `render_bundle`, `load_prompt`, `annotate`, `verify_sources`, `cost` | `anthropic` (calls only in `anthropic_provider.py`; `schemas/overrides.py` imports it for `transform_schema`, see §8), `rapidfuzz`, `models`, `languages`, `text` | `test_ai_*.py`, `test_demo_*.py` |
| `security/` | Security primitives | `sessions.py`, `accounts.py` (several accounts per browser), `csrf.py`, `mfa.py`, `passwords.py`, `crypto.py`, `rate_limit.py`, `request_info.py`, `middleware.py` | §7 | `cryptography`, `argon2-cffi`, `pyotp`, `models` | `test_sessions_csrf.py`, `test_switch_account.py`, `test_mfa.py`, `test_passwords.py`, `test_crypto.py`, `test_middleware.py` |
| `models/` | ORM classes for the 21 tables, plus status and role tuples that mirror the CHECK constraints | `tenancy.py`, `auth.py`, `cases.py`, `documents.py`, `analysis.py`, `drafting.py`, `ops.py` | `Firm`, `User`, `Case`, `Document`, `Chunk`, `AnalysisRun`, `Draft`, `Job`, `AuditEvent`, … | `db` | `test_core.py`, `test_migrations.py` |
| `db.py` | Engine and session factories, `UTCDateTime`, `JSONType` (JSONB on PostgreSQL), constraint naming convention, **tenant hook** (`set_tenant`, plus an `after_begin` listener that sets `app.firm_id` for RLS) | `verdictum/db.py` | `make_engine`, `make_session_factory`, `get_db`, `set_tenant`, `create_dev_schema`, `Base` | `sqlalchemy`, `timeutils` | `test_core.py`, `test_postgres_rls.py` |
| `jobs.py` / `worker.py` | Job queue on the database (no Redis): enqueue in the caller's transaction, claim with `SKIP LOCKED`, retry with backoff (`30 s × 2^attempts`), requeue stale locks after 15 min (long jobs keep theirs with `refresh_lock` and the `lock_heartbeat` thread during AI calls), failure hooks; worker loop and housekeeping | `verdictum/jobs.py`, `verdictum/worker.py` | `enqueue`, `register_handler`, `run_pending_jobs`, `RetryableJobError`, `JobFailure`; `python -m verdictum.worker [--once]` | `db`, `models` and the handler modules | `test_jobs.py`, `test_cli_worker.py` |
| `cli.py` | Bootstrap: creates a firm and its first administrator. The password comes from `getpass` (typed twice) or from `--password-stdin`. `--legal-profile` applies to a new firm only (an India firm starts with default language `en` and vision OCR off; an existing firm's profile is changed in the admin settings). `--install-defaults` installs the profile's taxonomy and default templates, audited as `firm.defaults_installed` with `via: "cli"`. The session is scoped to the firm (`set_tenant`) as soon as the firm row exists. Since 2026-11-05 also `expire-invitation`, a testing aid for the browser journeys: it lets a pending invitation (by id, or by firm slug and address) expire now and audits `invitation.expired` without an actor in the invitation's firm ([development.md §7.2](development.md#72-testing-aid-expire-an-invitation)). Since 2026-11-12 also `expire-lock`, the second testing aid: it lets the running sign-in lock of an account end now, keeps its count of failed sign-ins and audits `user.lock_expired` without an actor in the user's firm ([development.md §7.3](development.md#73-testing-aid-end-a-sign-in-lock)). Since 2026-11-16 also `queue-hearing-reminders`, the third: it queues the next day's hearing reminders of an India-profile firm now instead of from the reminder hour ([development.md §7.4](development.md#74-testing-aid-queue-the-hearing-reminders-now)) | `verdictum/cli.py` | `python -m verdictum.cli create-admin --firm-name … --firm-slug … --email … --full-name … [--password-stdin] [--mfa-required] [--use-existing-firm] [--legal-profile {hu,in}] [--install-defaults]`; `python -m verdictum.cli expire-invitation [--invitation-id …] [--firm-slug … --email …]`; `python -m verdictum.cli expire-lock --email …`; `python -m verdictum.cli queue-hearing-reminders --firm-slug …` | `models`, `security.passwords`, `services.audit`, `services.legal_profiles`, `services.hearing_reminders` | `test_cli_worker.py`, `test_hearing_reminders.py`, `test_postgres_profiles.py`, `test_postgres_rls.py` (`expire-invitation` and `expire-lock` as the application role) |
| `ocr_selftest.py` | OCR proof of the installed Tesseract models: reads the Hindi and Marathi proof pages (`samples/ocr-smoke`, with ground truth) exactly as ingestion reads a scan and checks sanity gates and, unless `--report-only`, the character error rate (`max_cer`) and required tokens per page that the manifest sets. Not a `cli.py` subcommand on purpose: it needs no database, no `.env` and no secrets, calls no AI provider and runs in a read-only container without network | `verdictum/ocr_selftest.py` | `python -m verdictum.ocr_selftest --fixtures DIR [--report-only] [--tessdata-dir DIR]`; exit 0 (all gates passed), 1 (a gate failed), 2 (an unusable `--fixtures` or `--tessdata-dir`). CI runs it in the api image; `make ocr-smoke` does the same locally | `config`, `services.ingestion`, `text`, `languages` | `test_ocr_selftest.py` |
| `config.py` | `Settings` from the `VERDICTUM_*` environment variables. HKDF-SHA256 derives purpose-specific keys from the master key, and key ids make rotation possible | `verdictum/config.py` | `get_settings`, `Settings.derived_key`, `Settings.derived_keys` | `pydantic-settings` | `test_config.py` |
| `errors.py` | `AppError` and the uniform error envelope `{"error": {code, message, details}, "request_id"}` | `verdictum/errors.py` | `AppError`, `not_found`, `forbidden`, `conflict`, `validation_failed`, … | | `test_core.py` |
| `logging.py` | JSON logs carrying the request id. Field names that look sensitive are redacted | `verdictum/logging.py` | `configure_logging`, `is_sensitive_key` | | `test_core.py` |
| `timeutils.py` | The single application clock, which tests can freeze | `verdictum/timeutils.py` | `utcnow`, `set_clock` | | used throughout |
| `languages.py` | The language registry: what each code means for OCR, page labels, search, prompts and legal profiles. Content languages `hu`, `en`, `hi`, `mr` and their script; legal profiles `hu` (documents `hu`, `en`; output `hu`; Europe/Budapest; vision OCR on for new firms) and `in` (documents and output `en`, `hi`, `mr`; default `en`; Asia/Kolkata; prompt suffix `_in`; vision OCR off for new firms, because it is charged per page and sends page images to the AI provider; the code comment cites the DPDP Act 2023); UI locales. Per content language: Tesseract models (`hun+eng`, `eng`, `hin+eng`, `mar+eng`, intersected with the allow-list), vision OCR hint, low-confidence threshold (60; 83 for `hi` and `mr`), stored page label (`{n}. oldal`, `Page {n}`, `पृष्ठ {n}`), search profile, output-language name, uncertainty and missing-data markers, month names. The registry is code, not data: rows store only the codes, and the language values that reach Tesseract, a prompt or SQL come from code constants, never from a request. The decision is recorded in [ADR 0015](adr/0015-legal-profiles-and-per-document-content-language.md) | `verdictum/languages.py` | `PROFILES`, `profile_spec`, `tesseract_languages_for`, `ocr_content_languages`, `LOW_CONFIDENCE_THRESHOLDS`, `OCR_DANDA_LANGUAGES`, `page_label`, `parse_page_label`, `SEARCH_PROFILE_OF`, `output_language_for`, `prompt_id`, `missing_marker`, `pick_label` | none (standard library only) | `test_languages.py` |
| `text/` | Script-aware text utilities shared by ingestion, search, quote verification and the AI context: the one word pattern (`WORD_RE`, which keeps Devanagari vowel signs and virama inside a word), query normalisation (NFC, invisible code points removed), search folding (`fold_search`, exactly the SQL `translate()` of the Devanagari index) and verification folding (`fold_match`), Devanagari digit folding for queries, grapheme clusters, script shares and the fragmentation score of broken text layers, the token estimate, the Hindi OCR danda restoration; Hindi and Marathi word lists (stopwords, negations, detection markers, abbreviations, negating prefixes) and the light stemmer. Stored text is never folded; only search and verification keys are | `text/scripts.py`, `text/lexicon.py` | `WORD_RE`, `INVISIBLE_CODEPOINTS`, `normalize_query`, `fold_search`, `fold_match`, `fold_deva_digits`, `deva_fragmentation`, `devanagari_share`, `estimate_tokens`, `restore_ocr_danda`, `SEARCH_FOLD_FROM` / `SEARCH_FOLD_TO`; `lexicon.deva_stem`, `DEVA_STOPWORDS`, `HI_NEGATIONS`, `MR_NEGATIONS` | none (`lexicon` uses `scripts`) | `test_text_scripts.py`, `test_text_lexicon.py` |
| `legal_content/` | Legal profile content as data. India: taxonomy `IN_TAXONOMY` (37 items: 10 case types, 10 procedural stages, 17 drafting objectives, with English, Hindi and Marathi labels), nine starter templates `IN_TEMPLATES` covering six documents (the s.138 legal notice in English, Hindi and Marathi; the s.138/142 complaint in English and Marathi; plaint, written statement, regular bail application, consumer complaint), since 2026-12-11 sixteen English court papers for the Debts Recovery Tribunal `IN_DRT_TEMPLATES` (`in_drt_templates.py`: the securitisation application under s.17 of the SARFAESI Act and its companions, interim applications, praecipes, the Vakalatnama, service affidavits, an undertaking), starter disclaimers per language and the grounding rule of every India AI section. Statutory references are hints marked "verify", and the Hindi and Marathi text is machine-written: an Indian advocate and native speakers must review it before non-demo use. Hungary: `HU_TAXONOMY` (14 items, kept identical to the demo seed's list by a test); the four Hungarian default templates stay in `services/template_library.py` | `legal_content/__init__.py`, `in_taxonomy.py`, `in_templates.py`, `hu_taxonomy.py` | `IN_TAXONOMY`, `IN_TEMPLATES`, `HU_TAXONOMY`, `TaxonomySeed`, `STARTER_DISCLAIMERS`, `strip_starter_disclaimer`, `GROUNDING_RULE_IN` | the `TemplateSpec` / `SectionSpec` types of `services/template_library.py` (§8) | `test_legal_content_in.py`, `test_legal_profiles.py` |
| `services/legal_profiles.py` | Installs a legal profile's default taxonomy and templates into a firm: idempotent and non-destructive (taxonomy items matched by kind and key, templates by name; nothing existing is changed or deleted), never commits. Locks the firm row first, so concurrent installs and profile switches run one after the other. Refuses to run unless the session's tenant is already that firm (`TenantNotSetError`), because `taxonomy_items` and `templates` are under forced RLS. Entry points: `create-admin --install-defaults`, `POST /api/admin/settings/install-defaults`, a profile switch in `PATCH /api/admin/settings` (`services/admin.update_settings`) and the demo seed | `services/legal_profiles.py` | `install_profile_defaults` (audited `firm.defaults_installed`), `install_missing_defaults` (for the profile switch, which records `firm.legal_profile_changed` itself), `taxonomy_for`, `templates_for`, `require_tenant` | `languages`, `legal_content`, `services.taxonomy`, `services.templates`, `services.audit`, `services.firm_lock` (`lock_firm`) | `test_legal_profiles.py`, `test_admin_settings.py`, `test_postgres_profiles.py` |

Non-Python assets in the package: `ai/prompts/*.md` (16 versioned prompts: the eight Hungarian ones, unchanged;
seven India-profile prompts with the suffix `_in`, which the services select for India-profile firms through
`languages.prompt_id`; and `ocr_transcribe_generic`, the vision OCR prompt for every non-Hungarian document; see
[Prompts](prompts.md)), `ai/demo/fixtures/*.json` (hand-written analysis outputs for the two sample cases, plus
the signature sentences that recognise their documents: `sample_case_*.json` for the Hungarian case in `samples/`,
used for Hungarian-profile firms, and `in_sample_case_*.json` for the Indian case in `samples/in/`, used for
India-profile firms), and `security/common_passwords.txt` (password blocklist).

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
    i18n["i18n/<br/>en default, hu, hi, mr;<br/>11 namespaces"]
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
| `main.tsx`, `App.tsx`, `theme.ts` | Bootstraps the app and nests the providers: i18n → Mantine (`components/AppMantineProvider.tsx`: the theme in the UI language, so close buttons, password toggles and pagination arrows are named in it, and contrast-safe dimmed, gold and red text) → React Query → modals and notifications → auth → router. Visual identity: navy `#1B2A4A`, gold `#B8964E`, Inter typeface; Hindi and Marathi text uses Noto Sans Devanagari (both self-hosted through `@fontsource`, declared in `src/styles/global.css`) | `src/main.tsx`, `src/App.tsx`, `src/theme.ts`, `src/components/AppMantineProvider.tsx` | none | `src/__tests__/router.test.tsx`, `src/__tests__/fontStacks.test.ts`, `src/components/__tests__/AppMantineProvider.test.tsx` |
| `router.tsx` | Code-split routes (`React.lazy`; page modules keep a default export). `RequireAuth` wraps the authenticated shell and `RequireRole(['admin'])` wraps `/admin/*`. Templates can be read by every firm user; the API allows only admins to write them | `src/router.tsx` | `routes`, `CASE_TABS`, `createAppRouter` | `src/__tests__/router.test.tsx` |
| `auth/` | Client auth state from the `me` query. Keeps the API client's expected user (`X-Verdictum-User`) equal to `me`, and follows the browser's active account: on `409 account_changed` and on another tab's account-change message it reloads `me` and the account list. Redirects for login, MFA and forced enrolment. Open-redirect-safe `next` handling. Formats for TOTP and recovery codes; client-side password policy | `AuthProvider.tsx`, `RequireAuth.tsx`, `RequireRole.tsx`, `redirect.ts`, `codes.ts`, `passwordPolicy.ts` | `useAuth()` (from `context.ts`), `safeNextPath` | `src/auth/__tests__/` |
| `api/` | One module per backend area. Each exports query keys, plain API functions and `use…` hooks. Polls while work is pending: documents `uploaded` / `processing`, analysis runs and admin jobs `queued` / `running`, drafts with `generation_state` `running`. Queries never retry 4xx responses (`queryClient.shouldRetryQuery`; network errors and 5xx are retried up to twice) | `client.ts`, `queryClient.ts`, `auth.ts`, `authBroadcast.ts` (the cross-tab `BroadcastChannel('verdictum-auth')`), `cases.ts`, `documents.ts`, `analysis.ts`, `qa.ts`, `drafts.ts`, `templates.ts`, `admin/` (one module per admin area, re-exported by `admin/index.ts`), `sources.ts`, `types.ts` | `api.get/post/put/patch/delete/upload/download`, `apiPath` (encodes path segments, rejects `.` and `..`), `ApiError`, `setExpectedUserId` (the `X-Verdictum-User` header); hooks such as `useAccounts`, `useSwitchAccount`, `useLogoutAll`, `useCases`, `useCaseDocuments`, `useStartAnalysis`, `useAskQuestion`, `useDraft`, `useChunk` | `src/api/__tests__/` |
| `pages/` | One module per route (table below) | `src/pages/*.tsx` | Default-exported page components | `src/pages/__tests__/` |
| `features/` | Feature UI composed by the pages. The three features that render AI output (`analysis`, `qa`, `drafts`) each have a `normalize.ts` that parses it **defensively**: every enum is checked against an allow-list, and malformed items degrade to empty values instead of breaking the page | `features/{account,admin,analysis,cases,documents,drafts,qa,templates}/` | Components such as `AnalysisTab`, `QATab`, `DocumentsTab`, `DraftsTab`, `DraftEditor`, `TemplateForm`, `UsersPanel` | `features/*/__tests__/` |
| `components/` | Shared UI: `PageHeader` (also sets the browser tab title), `StatusPage` (403, 404 and error pages), `EmptyState`, `LoadingState`, `StatusBadge`, `SupportBadge`, `SourceChip`, `SourceDrawer` (shows the cited passage with the quote highlighted; for a passage replaced by re-processing or a deleted document, the stored quote), `FileName` (a file name that wraps only after `_`, `-` or `.`), `ErrorAlert`, `ConfirmButton`, `CopyTextButton`, `RoleGate`, `LanguageSwitch`, `Wordmark`; `AppMantineProvider` (the theme in the UI language) and the `useDocumentTitle` hook (`<page> – Verdictum`) | `src/components/*`, `highlight.ts` (normalises text the same way as the backend verifier, so highlights match), `sourceView.ts`, `errorMessages.ts` (`describeError`: error codes and the `Retry-After` wait in the UI language) | Barrel export `components/index.ts` | `src/components/__tests__/` |
| `layout/` | Application shell with navigation. The user menu lists the other accounts signed in in the browser (*Switch account*), *Add another account* (`/login/add`; disabled at three accounts) and, with more than one account, *Sign out of all accounts*; when the browser's account changes, the shell moves to the dashboard and says who is signed in now. Below 768 px the header keeps the burger, the language switch and the user menu; the navigation drawer then holds the same account entries, account security, the colour-scheme switch, sign-out and the demo badge. Sign-out is reported only after the server ended the session (`endSession` in `api/auth.ts`); otherwise the user stays signed in and is told so. Above every page, firm administrators see the budget notice from 90% of the monthly AI budget and once it is used up (`features/admin/AdminBudgetNotice.tsx`, loaded only for them) | `src/layout/AppLayout.tsx` | `AppLayout` | `src/layout/__tests__/`, `src/features/admin/__tests__/AdminBudgetNotice.test.tsx` |
| `i18n/` | i18next setup. `en` is the default and fallback, `hu` is a full translation, `hi` and `mr` are machine translations awaiting native review ([translations.md](translations.md)). `en` and `hu` are bundled statically; `hi` and `mr` are lazy chunks loaded by `ensureLanguageLoaded` before a switch. Namespaces: `common`, `auth`, `errors`, `cases`, `documents`, `analysis`, `qa`, `drafts`, `templates`, `admin`, `account`, with 1,867 keys in every locale (2026-11-17). A parity test fails when the four languages differ. `languages.ts` lists the language dropdown's choices, all selectable; `hi` and `mr` carry the *MT* badge. `pageLabel.ts` shows a stored PDF page label (`3. oldal`, `Page 3`, `पृष्ठ 3`) in the interface language. | `src/i18n/index.ts`, `languages.ts`, `format.ts`, `pageLabel.ts`, `locales/{en,hu,hi,mr}/*.json` | `useTranslation(ns)`, `useFormatters()`, `ensureLanguageLoaded(lng)`, `parsePageLabel` | `src/i18n/__tests__/parity.test.ts`, `terminology.test.ts`, `lazyLoad.test.ts`, `format.test.ts`, `pageLabel.test.ts`, `englishDefault.test.ts` |
| `test/` | Test harness: providers (with `AppMantineProvider`, as in the app), a fetch mock, fixtures, a calendar helper for the date fields, a helper that enters a text in one input event (as a paste does; `user.type` re-renders the form once per character) | `src/test/*` | `renderWithProviders`, `installFetchMock`, `pickDay`, `enterText` | none |

**Route → page → feature map** (from `src/router.tsx` and each page's imports):

| Route | Page | Feature components | API module |
|---|---|---|---|
| `/login`, `/login/add`, `/login/mfa` | `LoginPage` (`/login/add`: *Add another account* while signed in), `MfaPage` | none | `api/auth.ts` |
| `/invite/:token` | `InviteAcceptPage` | none | `api/auth.ts` |
| `/ecourts-receive` | `EcourtsReceivePage` (public: where the *Send to Verdictum* bookmark brings the eCourts window; it hands the page text to the waiting case page, FU-47) | none | none |
| `/` | `DashboardPage` | `cases/CaseCard`, `cases/AiCostTile`, `cases/CreateCaseModal` | `api/cases.ts` |
| `/cases` | `CasesPage` | `cases/CasesTable`, `cases/CreateCaseModal` | `api/cases.ts` |
| `/cases/:caseId/:tab?` | `CaseDetailPage` | Tabs: `cases/OverviewTab`, `documents/DocumentsTab`, `analysis/AnalysisTab`, `qa/QATab`, `drafts/DraftsTab`, `cases/MembersTab` | `cases`, `documents`, `analysis`, `qa`, `drafts` |
| `/cases/:caseId/documents/:documentId` | `DocumentPage` | `documents/DocumentViewer` | `api/documents.ts`, `api/sources.ts` |
| `/cases/:caseId/drafts/:draftId` | `DraftEditorPage` | `drafts/DraftEditor` with `ReviewPanel`, `RevisionBox`, `VersionHistory`, `VersionDiffModal`, `DraftStatusControl` | `api/drafts.ts` |
| `/templates`, `/templates/:templateId` | `TemplatesPage`, `TemplateEditorPage` | `templates/TemplatesTable`, `TaxonomySelect`, `TemplateForm`, `TemplateView` | `api/templates.ts` |
| `/admin/users` | `AdminUsersPage` | `admin/UsersPanel`, `admin/InvitationsPanel` | `api/admin/users.ts` |
| `/admin/usage` | `AdminUsagePage` | `admin/UsageSummary`, `UsageCharts`, `UsageTables`, `UsagePeriodPicker`, `UsageExportLink` (on `CsvExportLink`) | `api/admin/usage.ts`, `csvExport.ts` |
| `/admin/audit` | `AdminAuditPage` | `admin/AuditTable`, `AuditFiltersBar`, `AuditExportLink` (on `CsvExportLink`) | `api/admin/audit.ts`, `csvExport.ts` |
| `/admin/jobs` | `AdminJobsPage` | `admin/JobsTable` | `api/admin/jobs.ts` |
| `/admin/settings` | `AdminSettingsPage` | `admin/FirmSettingsCard`, `admin/AiModelSettingsCard`, `admin/TaxonomyManager` | `api/admin/settings.ts`, `aiSettings.ts`, `taxonomy.ts` |
| `/account/security` | `AccountSecurityPage` | `account/ProfileCard`, `ChangePasswordCard`, `MfaCard`, `SessionsCard` | `api/auth.ts` |
| `*` (inside the shell) | `NotFoundPage` | none | none |

`RouteErrorPage` is the `errorElement` of every top-level route. It is the only page that is not lazy-loaded.

> **Browser tests:** `frontend/e2e/screenshots.spec.ts` (Playwright) signs in and captures the
> [screenshots](screenshots.md) against a seeded stack; `frontend/e2e/screenshots-in.spec.ts` (`E2E_FIRM=in`)
> captures the India set with the Indian demo firm. Since 2026-11-04 functional journeys in
> `frontend/e2e/functional/` (`npm run e2e`; 47 since 2026-11-05) drive these pages through their workflows: the
> sign-in, two-step, add-account and invitation pages, the dashboard, *Account security*, the cases list, every tab of
> a case, the document viewer, the templates and the template editor, the draft editor, all five administration
> pages, the access-denied and not-found pages and the language switch, also at phone width and in the Hindi and
> Marathi interface, with an accessibility audit (axe-core). See
> [Testing §6.1](testing.md#61-functional-browser-journeys-playwright).

---

## 4. Level 3: ingestion pipeline

**Responsibility:** turn an untrusted upload into an encrypted original plus page-level text and
citation-ready chunks with exact character offsets.

```mermaid
flowchart TD
    up["upload endpoint<br/>api/documents.py"]
    uplang["pipeline.upload_language<br/>content language"]
    spool["validate.spool_upload<br/>byte cap and SHA-256"]
    val["validate.validate_upload<br/>magic bytes, PDF and DOCX checks"]
    put["storage.put<br/>AES-256-GCM blob"]
    reg["pipeline.accept_upload<br/>Document row, job, audit - one commit"]
    queue[("jobs table<br/>document.ingest")]
    handler["pipeline.handle_ingest_job<br/>status processing"]
    reval["decrypt and re-validate"]
    pdf["extract_pdf<br/>PDFium text layer"]
    ocr["ocr.PageOcr<br/>Tesseract per content language,<br/>optional vision"]
    docx["extract_docx<br/>paragraphs and table rows"]
    norm["normalize.normalize_text"]
    chunk["chunking.chunk_page<br/>max 1200 chars, page-local"]
    done["replace_pages<br/>pages and chunks, detected language,<br/>status ready"]
    fail["mark_document_failed<br/>status failed, error_code"]

    up --> uplang --> spool --> val --> put --> reg --> queue --> handler --> reval
    reval -->|PDF| pdf
    reval -->|DOCX| docx
    pdf -->|"page under 25 chars, or a broken<br/>Hindi or Marathi text layer"| ocr
    pdf --> norm
    ocr --> norm
    docx --> norm
    norm --> chunk --> done
    handler -.->|"permanent error"| fail
```

| Step | What happens | File |
|---|---|---|
| Language | The document's content language is resolved first, before the upload is even spooled (`pipeline.upload_language`): the multipart field `language` when given (it must be a document language of the firm's legal profile, otherwise 422 with the field code `invalid_language`), else the case language when the profile allows it for documents, else the firm's default, else the profile's default. It selects the OCR models, the low-confidence threshold, the page labels and the search configuration. Ingestion never changes it; only `PATCH /api/documents/{id}` does (`change_content_language`: one conditional update of a `ready` or `failed` document, its queued and failed ingest jobs dropped, one new job queued, audited as `document.language_changed`) | `pipeline.py` |
| Spool | Copies the stream to an anonymous temp file in 1 MiB pieces. Enforces `VERDICTUM_MAX_UPLOAD_MB` (default 25) on the bytes actually received, never trusting `Content-Length`. Computes SHA-256 | `services/ingestion/validate.py` |
| Validate | Checks the extension **and** the magic bytes. **PDF:** opened with PDFium; must not need a password (`pdf_encrypted`) and must have 1 to `VERDICTUM_MAX_PAGES` (500) pages. JavaScript or embedded files only add the `pdf_active_content` warning. **DOCX:** at most 2000 ZIP entries, at most 200 MB uncompressed, compression ratio at most 100, no traversal, absolute, duplicate or encrypted entries (`archive_suspicious`); macros, `.docm` / `.dotm` and remote templates give `macro_not_allowed`. Anything else: 415 `unsupported_file_type`. `sanitize_filename` builds the display name | `validate.py` |
| Store | Random 32-hex key, AAD = `<firm_id>:<document_id>`, atomic write (temp file + `os.replace`), path confined to the storage root | `services/storage.py`, `security/crypto.py` |
| Register | `Document(status=uploaded)`, the `document.ingest` job and the `document.uploaded` audit event commit together. The job exists if and only if the document does. If the commit fails, the blob is removed again | `pipeline.py` |
| Extract PDF | PDFium text layer per page. A page with fewer than 25 non-whitespace characters goes to OCR. Every PDFium call holds `PDFIUM_LOCK`, because PDFium is not thread-safe. Each page is labelled in the content language: `3. oldal` (hu), `Page 3` (en), `पृष्ठ 3` (hi, mr), always with Latin digits (`languages.page_label`) | `extract_pdf.py`, `services/ingestion/__init__.py` |
| OCR | Tesseract on a 300 DPI grayscale render, with the models of the document's content language (hu `hun+eng`, en `eng`, hi `hin+eng`, mr `mar+eng`) within the allow-list `VERDICTUM_OCR_LANGUAGES` (default `hun+eng+hin+mar`); when the language's primary model is not in the allow-list, Tesseract is not used for the document. A Marathi page whose reading holds a ब is read a second time with `mar_best+eng`, and a ब that this reading has as व becomes व; the text otherwise, its lines and its confidence stay those of the first reading (`VERDICTUM_OCR_CROSS_CHECK`, on by default; `languages.OCR_CROSS_CHECKS`, `ocr.cross_check_text`; since 2026-12-11, [OB-33](open-bugs.md#ob-33-marathi-ocr-reads-the-letter-va-as-ba-on-photocopied-scans)). If Tesseract is unavailable (or `VERDICTUM_OCR_ENGINE=none`), fails on the page, or its mean word confidence is below the language's threshold (60; 83 for Hindi and Marathi, calibrated on the OCR proof pages), and both `VERDICTUM_OCR_VISION_FALLBACK=true` (with the demo provider a simulated reading, a fixed demo text per language at $0, since 2026-11-12) and the firm's switch `firms.ocr_vision_fallback` (off for new India-profile firms) are on, the page image goes to Claude vision (`ocr_transcribe` prompt for Hungarian documents, `ocr_transcribe_generic` for English, Hindi and Marathi ones; usage purpose `ocr.vision`; skipped when the AI budget is used up). Without a usable fallback the document gets `ocr_low_confidence`, `ocr_unavailable`, `ocr_language_unavailable` or `ocr_failed`. A page of a Hindi or Marathi PDF whose text layer looks broken (words split apart by PDFium, or a legacy font that maps Devanagari glyphs to Latin codes: Shree-Lipi is the primary check, Kruti Dev the second signal) is read again with Tesseract only, never vision; the OCR text replaces the layer when its mean confidence reaches the language's threshold (83) and it is better, otherwise the layer is kept and the document gets `text_layer_suspect`. PDFium's lock is released while OCR runs, and long OCR runs refresh the job lock (heartbeat, at most once a minute). Tesseract text of a Hindi document gets each `|` that stands for a danda turned back into `।` (`||` into `॥`, the spaces before it removed; `extract_pdf.ocr_page_text`, `text/scripts.restore_ocr_danda`); a line with two or more bars (a table row), vision text (its prompt writes the danda and separates table cells with `" \| "`), Marathi, English and Hungarian OCR text and every text layer stay as read | `ocr.py`, `extract_pdf.py`, `pipeline.py` |
| Extract DOCX | Body paragraphs and table rows in document order, including tracked insertions but not deletions. Grouped into blocks of at most 12 units or about 3,000 characters, labelled `¶ a–b` in every language | `extract_docx.py` |
| Normalise | Line endings, NFC, soft hyphens, invisible and bidi characters (zero-width joiner and non-joiner included; see the note in [Data model §4.2](data-model.md#42-cases-and-documents)), Hungarian-aware rejoining of words hyphenated at line ends, non-BMP characters replaced (so offsets match between Python and JavaScript). Devanagari passes through unchanged apart from NFC | `normalize.py` |
| Chunk | Paragraph-aware and page-local, at most 1,200 characters, Hungarian-aware sentence splitting (`Kft.`, `Ptk.`, `2026. július 14.`, …), and `chunk.text == page.text[start:end]` always holds. In Devanagari the danda ends a sentence, Devanagari abbreviations (`दि.`, `रु.`, `क्र.`, …) do not, and a hard cut never splits a conjunct or separates a vowel sign from its letter | `chunking.py` |
| Detect language | Function-word counts and script shares of the first 20 pages give `hu`, `en`, `hi`, `mr` or nothing (`pipeline.detect_language`); stored as `documents.language` (API field `detected_language`). The warning `language_mismatch` when the text contradicts the content language: another script (not for a bilingual page while the chosen language's script still has at least 20 % of the letters), Hungarian versus English, or Hindi versus Marathi on strong evidence only (at least 10 marker words, 2:1). The content language is never switched automatically | `pipeline.py`, `text/lexicon.py` |
| Persist | Replaces the pages and chunks (idempotent; every chunk carries the content language in `chunks.language`), then sets `ready`, `page_count`, `ocr_used`, `warnings`, `language` (the detected language) and `processed_at` | `pipeline.replace_pages`, `process_document` |
| Fail | Permanent errors raise `JobFailure` with a code (`pdf_encrypted`, `pdf_unreadable`, `docx_unreadable`, `too_many_pages`, `file_missing`, `file_corrupted`, …). Storage I/O errors and transient database errors are retryable. When the job finally fails, the failure hook sets `status=failed` and `error_code` | `pipeline.mark_document_failed`, `jobs.py` |

**Warnings** a document can get from ingestion (`documents.warnings`,
[Data model §7.9](data-model.md#79-documentswarnings)): `duplicate_document` and `pdf_active_content` at upload;
`ocr_low_confidence`, `ocr_unavailable`, `ocr_language_unavailable` and `ocr_failed` from OCR; `text_layer_suspect`
for a broken Hindi or Marathi text layer that the Tesseract re-read could not replace; `language_mismatch` from
detection; `no_text`. At start-up the worker logs `ocr.language_pack_missing` once when a model of the allow-list
is not installed (Tesseract would then read those pages with `eng` alone and produce low-confidence gibberish, not
an error).

**Public interfaces:** `POST /api/cases/{case_id}/documents` (multipart with the optional field `language`,
`editor` role; rate limit 100 per hour), `PATCH /api/documents/{document_id}` (change the content language and
process the document again; `editor` role, same rate-limit bucket), `GET /api/documents/{document_id}`, `…/file`,
`…/pages/{page_no}`, `GET /api/chunks/{chunk_id}`, `GET /api/cases/{case_id}/search`, `GET /api/search` (the
documents of all the caller's member cases), `DELETE /api/documents/{document_id}` (`owner` role).

**Search** (`services/search.py`): each passage is searched with the search profile of its content language
(`languages.SEARCH_PROFILE_OF`: `hu` → `hungarian`, `en` → `english`, `hi` and `mr` → `deva`). The regconfig names,
the `translate()` arguments and the language predicates are SQL constants, never bound parameters; only the query
strings are bound. On PostgreSQL a case whose ready documents are all Hungarian runs
`to_tsvector('hungarian', text) @@ websearch_to_tsquery('hungarian', :q)` OR, since 2026-10-27, the stem-prefix
match that SQLite uses on `to_tsvector('simple', text)` (`search.prefix_tsquery`), ranked by the better `ts_rank`:
the Snowball stemmer alone missed `kötbért` for `kötbér` (`kötb` vs `kötbér`), a phrase ending on the first half of
a hyphenated word (`"műszaki átadás"` in `műszaki átadás-átvételi`) and the later groups of `01-09-987654`. An
excluded word excludes a passage by either rule, for the whole query. Any other case gets one `OR` branch per
language with a literal language check: English passages with the `english` configuration and the same prefix
match, Hindi and Marathi passages with `to_tsquery('simple', …)` over the Devanagari-folded text
(`translate(text, …)`; light-stem prefix match with `lexicon.deva_stem`, exact for short or all-digit words, Hindi
and Marathi stopwords skipped), the expressions of the partial indexes `ix_chunks_fts_en` and `ix_chunks_fts_deva`.
A query of exclusions only finds nothing there. In the English and Hungarian branches a query with Devanagari
digits runs in both digit forms, as typed and with Latin digits (`search.digit_forms`,
`text.scripts.fold_deva_digits`; `websearch_to_tsquery(q) || websearch_to_tsquery(q_latin)`, query-side only: their
index expressions are unchanged), so `००४५१२` finds `004512` in every language and still finds `००४५१२` written in
an English or Hungarian passage. On SQLite it scans the case's chunks in Python with prefix stemming (Devanagari:
folding and `deva_stem`). Both return plain-text snippets with highlight offsets; on PostgreSQL the highlights also
mark the words the Snowball stemmer matched (`search.snowball_lexemes`, one `ts_lexize` round trip). Stopwords are
not searched on their own; the response lists them (`ignored_words`) so the interface can say so. Under RLS (the
application role)
PostgreSQL does not use the GIN indexes and filters through `ix_chunks_case_id` instead; see
[Data model §6](data-model.md#6-postgresql-only-objects-created-by-the-migration).

**Owner tests:** `test_ingestion_validate.py`, `test_ingestion_extract.py`, `test_ingestion_normalize.py`,
`test_ingestion_chunking.py`, `test_ingestion_pipeline.py`, `test_documents_api.py`, `test_storage.py`,
`test_search_service.py`, `test_search_all.py`, `test_page_search_marks.py`, `test_search_language_field.py`,
`test_postgres_document_language.py` (marked `postgres`), `test_ocr_selftest.py`, `test_worker_ocr_packs.py`;
frontend `features/documents/__tests__/`.

> **Not yet implemented:** malware or antivirus scanning of uploads, and a user-facing "re-process document"
> action in the same language (changing the content language re-processes the document; an administrator can
> retry a failed ingest job).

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
| Claude implementation | One class for the Claude API and Amazon Bedrock. The system prompt and the passage bundle are cached blocks (`cache_control: ephemeral`, 5 minutes; Q&A uses the 1-hour lifetime `VERDICTUM_AI_QA_CACHE_TTL`). Effort is set through `output_config.effort`. Structured output uses `output_config.format` with the SDK's JSON schema (for India-profile firms with the field descriptions replaced, `ai/schemas/overrides.schema_for`; the Hungarian schema is never changed); `stop_reason` is checked **before** validation. Optional server-side refusal fallback (`VERDICTUM_AI_FALLBACKS`, Claude API only). No tools, no temperature settings, no prefill | `ai/anthropic_provider.py` | `AnthropicProvider(settings, platform="anthropic" \| "bedrock")` |
| Demo provider | Offline and deterministic. Generators registered per output schema return **verbatim** quotes from the passages they receive, so verification behaves as in production. **Analysis:** for the bundled sample case (`samples/`, recognised by signature sentences) it returns the hand-written Hungarian fixtures in `ai/demo/fixtures/`; for other documents it uses conservative keyword heuristics. **Drafting:** pattern-based composers keyed by template objective and section key (`COMPOSERS`: sections of the four default templates, richest for the payment demand and the statement of claim) plus a generic composer for every other section, with `[[HIÁNYZÓ: …]]` markers for missing facts. **Q&A:** keyword overlap; cites the best-matching passages or says that nothing was found (for Hungarian-profile firms, English question words are first mapped to Hungarian words through `HU_QUESTION_GLOSSARY`, so the English interface's example questions find the sample case). **India-profile firms** take a separate path in each generator: the Indian sample case (`samples/in/`, `fixtures/in_sample_case_*.json`, English prose) and India heuristics for other documents, whose analyses are English also in a Hindi or Marathi case; drafting composers for the s.138 complaint in English and Marathi plus a language-aware generic composer, with `[[MISSING: …]]` markers; answers framed in the output language, with quotes kept verbatim in their original script. The Hungarian demo output is unchanged (golden snapshots in `backend/tests/golden/`). Vision OCR, where both switches are on, gets a simulated reading: a fixed text per content language marked as demo output, whatever the image shows (`ai/demo/vision.py`, `vision_texts.json`; since 2026-11-12, [FU-30](follow-ups.md#fu-30-the-firms-ai-vision-switch-on-a-test-stack)). Reports provider `demo`, model `demo-offline`, zero tokens and zero cost | `ai/demo/__init__.py`, `analysis/`, `qa.py`, `drafting/`, `text.py` (shared text helpers), `vision.py` with `vision_texts.json` (simulated vision OCR), `fixtures/*.json` | `DemoProvider`, `register_structured`, `register_qa` |
| Context selection | If the whole case fits `VERDICTUM_AI_CONTEXT_TOKEN_BUDGET` (150,000), every passage is sent. Otherwise each document's first passage is kept, the rest are ranked by lexical relevance to focus terms, and `truncated` is recorded. Focus terms are `WORD_RE` words: Hungarian and English ones match by 6-letter prefix stems, Devanagari ones by `lexicon.deva_stem` prefix. The token estimate is `ceil(len / 3)` for Latin text plus one token per Devanagari code point (`text.scripts.estimate_tokens`), deliberately conservative until it is calibrated with real token counts. Refs (`D1`, `S12`) are local to the request; database ids never reach the model. Text is XML-escaped and stripped of control and bidi characters | `ai/context.py` | `select_passages`, `render_bundle`, `context_note`, `RefMap`, `build_citation_documents` |
| Prompts | Versioned Markdown with front matter (`id`, `version`, `purpose`, `placeholders`). Placeholders are checked when the file is loaded, and values are XML-escaped when rendered. Results store `Prompt.ref` = `id@version`. The Hungarian prompts are unchanged (a test pins their SHA-256); India-profile firms get the `_in` variant of each id (`languages.prompt_id`), and its step prompts also take `$output_language` | `ai/prompts/loader.py`, `ai/prompts/*.md` | `load_prompt(id).render(**values)`, `languages.prompt_id(base, profile)` |
| Output schemas | Pydantic models for `FactsOutput`, `IssuesOutput`, `EvidenceOutput` and `DraftSectionOutput`, one class and one validation for every profile. Field descriptions are prompt text; for India-profile firms `descriptions_in.py` replaces the descriptions that mention Hungarian law, HUF or the Hungarian marker. `[[HIÁNYZÓ: …]]` and `[[MISSING: …]]` markers force `needs_review` | `ai/schemas/*.py`, `ai/schemas/descriptions_in.py`, `ai/schemas/overrides.py` | Model classes; `has_missing_marker`, `missing_markers`, `schema_for` |
| Verification | Every `{ref, quote}` is checked against the passage it names: an exact normalised substring scores 100. Otherwise a fuzzy match with `partial_ratio ≥ 90` counts, but only for quotes of 12 to 1,000 normalised characters, and only if the matched region contains every number of the quote (digit-group separators and grouping commas ignored, so `4,50,000` = `450000` and `1,500` = `1500` on both sides) and the same count of negation words (`nem`, `sem`, `nincs`, … / `not`, `no`, … / Hindi and Marathi `नहीं`, `नाही`, …) as the quote, and no Devanagari word of the quote stands there with or without a negating prefix (`वैध`/`अवैध`, `उचित`/`अनुचित`). Devanagari digits, nukta and chandrabindu variants are folded on both sides. A quote longer than its passage is compared with the full `ratio`. An unknown ref scores 0. Each source item gets `support`; the result gets a `review` summary | `ai/verification.py` | `annotate`, `verify_sources`, `support_of`, `match_score`, `prompt_view` |
| Model choice | The model and effort of each AI feature (`analysis`, `draft`, `revise`, `qa`, `ocr`): the firm administrator's choice from an allow-list of three Claude models (`firms.ai_model_settings`), else the deployment default (`VERDICTUM_AI_MODEL_*` or `VERDICTUM_ANTHROPIC_MODEL`, `VERDICTUM_AI_EFFORT_*`). Also decides which models get the server-side refusal fallback (not Claude Haiku 5.5) | `ai/model_choice.py` | `resolve`, `deployment_default`, `firm_override`, `choice_errors`, `supports_server_fallback` |
| Pricing | USD-per-million-token price table, including 5-minute and 1-hour cache-write and cache-read prices. Unknown models are priced at the most expensive known rate | `ai/pricing.py` | `cost(usage)`, `set_price` |
| Usage and budget | One `ai_usage` row per provider call, failed calls included. A soft monthly budget per firm (402 `ai_budget_exceeded`). After a charged call, the first time a month's spend reaches 90% and 100% of the budget is recorded once per threshold (`firm_budget_alerts`, audit `firm.ai_budget_threshold_reached`, race-safe through a firm-row lock and `INSERT … ON CONFLICT DO NOTHING`) and an e-mail job is queued | `services/usage.py`, `services/budget_alerts.py`, `services/mail.py` | `record_usage`, `record_failure`, `check_budget`, `claim_budget_alert`, `send_budget_alert` |

**Callers** (each resolves model and effort with `model_choice.resolve` for its feature and passes the model to
`get_provider`; the default effort is named): `services/analysis.py` (`analysis.run` job, feature `analysis`,
`VERDICTUM_AI_EFFORT_ANALYSIS`), `services/qa.py` (synchronous in the API request, native citations, feature
`qa`, `VERDICTUM_AI_EFFORT_QA`), `services/drafting.py` (one call per AI section, one provider per job, feature
`draft` with `VERDICTUM_AI_EFFORT_DRAFT` for generation and `revise` with `VERDICTUM_AI_EFFORT_REVISE` for
revision), and `services/ingestion/pipeline.py` (vision OCR fallback, feature `ocr`, `VERDICTUM_AI_EFFORT_OCR`,
with the language hint of the document's content language).
The language the AI writes in comes from `languages.output_language_for`: always Hungarian for Hungarian-profile
firms; for India-profile firms the case language in analysis and Q&A, and in drafting the template language when
the profile allows it, else the case language. (The demo provider writes the analyses of India-profile firms in
English whatever the case language.)

**Owner tests:** `test_ai_provider.py`, `test_ai_anthropic_provider.py` (uses a fake client, no network),
`test_ai_context.py`, `test_ai_prompts.py`, `test_ai_schemas.py`, `test_ai_verification.py`,
`test_ai_pricing.py`, `test_ai_usage.py`, `test_ai_demo.py`, `test_demo_analysis.py`, `test_demo_qa.py`,
`test_demo_sample_fixtures.py`, `test_demo_sample_fixtures_in.py`, `test_ai_schema_overrides_in.py`,
`test_analysis_job.py`, `test_analysis_api.py`, `test_qa_api.py`, `test_qa_citations.py`.

> **Status:** no real Claude API key was used while building v1. All AI behaviour was exercised through the
> demo provider and fake SDK clients. An evaluation run against the real model is a roadmap item. See
> [AI pipeline](ai-pipeline.md).

---

## 6. Level 3: drafting

**Responsibility:** produce a legal draft from a firm template and the case documents, one section at a time: in
Hungarian for Hungarian-profile firms, and in English, Hindi or Marathi for India-profile firms (the template
language when the profile allows it, else the case language). Every factual paragraph is grounded in a verified
source, and every missing fact is marked. The lawyer can then revise, edit, version, review and export the draft.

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
    export["docx_export.build_docx<br/>docx_filing, pdf_export"]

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
| Templates | Firm-scoped CRUD and validation. Sections are `fixed` (boilerplate) or `ai` (instructions for the model). An `ai` section needs instructions and a `fixed` section needs text. Fixed text uses single-pass replacement of 18 allowlisted placeholders (since 2026-12-11 with the case's court details and the drafting user's `advocate_profile`) and never a template engine; unknown placeholders are left in place and flagged, and a placeholder whose case field is empty becomes a flagged `[[HIÁNYZÓ: …]]` marker (`[[MISSING: …]]` in English, Hindi and Marathi templates), with a review note that names the field as the marker does (`missing_value_label`). Each template has a `language` (an output language of the firm's profile) and an `is_starter` flag for templates shipped with a legal profile. A `PUT` increases `version` (clearing `is_starter`, *Mark as reviewed*, also drops the starter notice from the description), and `DELETE` deactivates; `DELETE ?permanent=true` (`delete_template`, since 2026-11-12) deletes a template no draft of the firm refers to, else `409 template_in_use` | `services/templates.py`, `schemas/templates.py`, `api/templates.py` | `GET/POST /api/templates`, `GET/PUT/DELETE /api/templates/{template_id}` (writes: admins only) |
| Template library | Four default Hungarian templates as data: fizetési felszólítás (payment demand), keresetlevél (statement of claim), írásbeli ellenkérelem (written defence), munkajogi jogi vélemény (employment-law opinion). The nine India starter templates are data in `legal_content/in_templates.py` (§2). `services/legal_profiles.py` installs a profile's set: `create-admin --install-defaults`, `POST /api/admin/settings/install-defaults`, a profile switch and the demo seed | `services/template_library.py` | `DEFAULT_TEMPLATES`, `REQUIRED_TAXONOMY`, `TemplateSpec`; `services/templates.install_default_templates` (idempotent; needs the referenced taxonomy keys first, which the profile installation adds before the templates; see [Data model §11](data-model.md#11-known-gaps-and-discrepancies)) |
| Generation | Walks the template sections in order. Fixed sections are rendered; each AI section is one structured call that receives the case passages, the latest succeeded analysis results (sources stripped, size-capped) and the earlier sections. Progress and each `ai_usage` row are committed after every section, so a retried job resumes after the last completed one. A failed **optional** section becomes a flagged `[[HIÁNYZÓ: …]]` placeholder (`[[MISSING: …]]` in English, Hindi and Marathi drafts). India-profile firms use the `draft_section_in` and `draft_revise_in` prompts, and the draft records its `output_language`. Starting a draft needs the `editor` case role, an active template, at least one `ready` document and remaining AI budget | `services/drafting.py` (`run_generation`, `render_fixed_section`, `ai_section_from_output`) | `POST /api/cases/{case_id}/drafts` (202) |
| Revision | Regenerates only the targeted AI sections (all AI sections when none are named) with the lawyer's feedback and copies every other section unchanged. Paragraphs whose text is unchanged keep their id, sources and flags. If the draft gained a newer version in the meantime, the job fails with `version_conflict` | `drafting.request_revision`, `run_revision` | `POST /api/drafts/{draft_id}/revise` (202) |
| Manual edit | Optimistic concurrency on `base_version_no`. Listed paragraphs get new text (empty text removes the paragraph), the review flags are recomputed (`needs_review` marks a paragraph reviewed or flags it by hand; a flag whose only reason was a marker the lawyer has filled in is cleared), and a `manual_edit` version is created | `drafting.apply_manual_edit` | `POST /api/drafts/{draft_id}/versions` (201, or 409 `version_conflict`) |
| Lifecycle | `draft` → `in_review` → `final`. Only a case owner can finalise a draft or reopen a final one. While a generation is running, the draft cannot be edited, revised, sent to review or finalised; a final draft cannot be edited or revised. Deleting a draft needs the `owner` case role | `drafting.change_status`, `delete_draft` | `PATCH` / `DELETE /api/drafts/{draft_id}` |
| DOCX export | Editable Word file: A4, firm name in the header, review notice in the footer, `[n]` citation markers, a closing "Források" (sources) list showing verified (✓) and unverified (⚠) quotes, flagged paragraphs highlighted with a Word comment, `[[HIÁNYZÓ]]` markers in bold red. English, Hindi and Marathi drafts (`content.generation.output_language`) get the labels and notice in their language (for example "Sources"), the Word language `en-IN` (plus `hi-IN` or `mr-IN`), Nirmala UI named as the complex-script font (not embedded) and `[[MISSING: …]]` markers; a draft from a starter template carries a notice that an advocate must review it. A succeeded analysis run and a case's questions and answers export the same way, each statement with its support status and sources, the answers with their citation numbers and numbered sources | `services/docx_export.py`; `services/docx_export_results.py` | `GET /api/drafts/{draft_id}/versions/{version_no}/export.docx`, `GET /api/analyses/{analysis_id}/export.docx`, `GET /api/cases/{case_id}/qa/export.docx` |
| Filing copy and PDF export | Since 2026-12-11: the clean court copy of a draft version (no notice, comments or sources; A4 with the court's margins, Times New Roman 14 pt, layout by section key, typed numbering turned into Word numbering, missing-data markers in red; [Workflows §2.11.1](workflows.md#2111-the-filing-copy-india-profile)), and a PDF of either copy converted by LibreOffice as a subprocess (fixed arguments, no shell, an environment without secrets, a per-conversion directory, a timeout, per-process concurrency). The interface offers them to India-profile firms | `services/docx_filing.py`, `services/pdf_export.py` | `GET /api/drafts/{draft_id}/versions/{version_no}/export.docx?mode=filing`, `GET /api/drafts/{draft_id}/versions/{version_no}/export.pdf` (`mode` `review` or `filing`); `pdf_export` in `GET /api/meta` |
| Frontend | Draft list and creation, editor with review panel (a paragraph can be marked as reviewed or flagged for review), revision box, version history and diff (`diff` library), unsaved-changes guard; paragraphs and edit fields carry the draft's language as `lang` | `frontend/src/features/drafts/*`, `pages/DraftEditorPage.tsx`, `features/templates/*` | none |

**Owner tests:** `test_templates_api.py`, `test_templates_render.py`, `test_drafts_api.py`, `test_drafts_jobs.py`,
`test_drafts_lifecycle.py`, `test_drafts_helpers.py`, `test_drafts_demo.py`, `test_docx_export.py`,
`test_docx_export_results.py` (the analysis and Q&A exports), `test_docx_filing.py`, `test_pdf_export.py` and
`test_drafts_export_api.py` (the filing copy and the PDF export); frontend `features/drafts/__tests__/`,
`features/templates/__tests__/`, `pages/__tests__/DraftEditorPage.test.tsx`, `pages/__tests__/TemplatePages.test.tsx`.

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
    stale["X-Verdictum-User check<br/>409 account_changed"]
    csrf["csrf.verify_csrf<br/>unsafe methods"]
    mfa["MFA gate<br/>mfa_required or enrolment"]
    role["require_firm_role or<br/>get_case_for_user"]
    rl["rate_limit<br/>DB fixed window"]
    svc["service call"]

    req --> mw --> route --> getauth --> tenant --> stale --> csrf --> mfa --> role --> rl --> svc
```

FastAPI may resolve the `rate_limit` dependency before or after the role check, depending on how an endpoint
declares its dependencies. The diagram shows the logical layers, not a guaranteed order.

| Module | Responsibility | Interface |
|---|---|---|
| `security/middleware.py` | Pure ASGI, safe for streaming responses. Accepts or generates an `X-Request-ID`. **Origin check** on unsafe methods (`403 origin_rejected`). JSON body limit `VERDICTUM_MAX_JSON_BODY_BYTES` and upload limit, both enforced on the streamed bytes. CSP, nosniff, frame-ancestors, Referrer-Policy, Permissions-Policy, COOP/CORP, HSTS when cookies are Secure, `Cache-Control: no-store` on `/api`. Last-resort 500 envelope. One JSON access-log line per request, with invitation tokens redacted | `SecurityMiddleware` |
| `security/sessions.py` | Opaque 256-bit tokens. Only the SHA-256 is stored. Idle timeout (`VERDICTUM_SESSION_IDLE_MINUTES`, default 30) and absolute lifetime (`VERDICTUM_SESSION_ABSOLUTE_HOURS`, default 12). Rotation after MFA verification, password change and MFA enrolment | `create_session`, `resolve_session`, `rotate_session`, `revoke_user_sessions`, `set_session_cookies`, `set_csrf_cookie` |
| `security/accounts.py` | Several accounts per browser (since 2026-11-04, [ADR 0017](adr/0017-multiple-signed-in-accounts-per-browser.md)): the `vd_accounts` cookie (`HttpOnly`, `SameSite=Strict`, `Path=/api`) with the tokens of up to two background accounts, parsed without trust (size cap, token pattern, no repeats, at most two) and resolved like the auth dependency (expired and deactivated users' sessions revoked, MFA-pending ones and a second session of a user dropped); keeps the still-valid background sessions alive when the active one is refreshed; compares `X-Verdictum-User` with the session user | `MAX_ACCOUNTS_PER_BROWSER`, `parse_accounts_cookie`, `load_browser_sessions`, `keep_background_alive`, `names_another_user`, `set_active_cookies`, `write_accounts_cookie`, `clear_accounts_cookie` |
| `security/csrf.py` | Signed double-submit: `vd_csrf` = HMAC-SHA256 of the **server-side** session id. The client echoes it in `X-CSRF-Token` | `csrf_token_for`, `verify_csrf` |
| `security/mfa.py` | TOTP (RFC 6238, ±1 step, replay guard through `mfa_last_step`). Ten recovery codes, stored as keyed hashes | `verify_totp`, `generate_recovery_codes`, `consume_recovery_code` |
| `security/passwords.py` | Argon2id. Passwords are NFKC-normalised first. Policy: 12–128 characters, must not equal the e-mail address or its local part (nor contain a local part of 4 or more characters), checked against a blocklist. `dummy_verify` makes unknown e-mails take as long as wrong passwords | `hash_password`, `verify_password`, `password_policy_violations` |
| `security/crypto.py` | AES-256-GCM blob format `VDE1 \| key_id \| nonce \| ciphertext+tag`, with keys derived per purpose by HKDF | `encrypt_document`, `decrypt_document`, `encrypt_small`, `decrypt_small` |
| `security/rate_limit.py` | Fixed-window counters in the database, one atomic upsert per check, each in its own transaction (counters survive a rolled-back request) | `RateLimiter`, `check_and_increment`, `purge_expired` |
| `security/request_info.py` | Client IP with safe proxy handling (`VERDICTUM_TRUST_PROXY_HEADERS`, `VERDICTUM_TRUSTED_PROXY_COUNT`); sanitised user agent | `client_ip`, `user_agent` |
| `api/deps.py` | Builds the `AuthContext`; answers `409 account_changed` when `X-Verdictum-User` names another user (before the CSRF check) and refreshes the background accounts with the active session. Firm roles `assistant` < `lawyer` < `admin`; case roles `viewer` < `editor` < `owner`. Objects of another firm, missing objects and cases without membership all return **404**; an insufficient role returns **403** | `get_auth`, `require_firm_role`, `get_case_for_user`, `load_case_scoped`, `rate_limit` |
| `api/auth.py`, `api/invitations.py` | Login answers the same way and takes about the same time for unknown accounts as for wrong passwords (a dummy Argon2 check runs), with a per-account lockout (5 failures → 15 min, doubling up to 4 h). For an MFA user the correct password alone is audited `auth.login.mfa_pending`; `auth.login.success` and `last_login_at` follow the second factor. MFA endpoints. `GET /me` sets a `vd_csrf` cookie again when the browser's copy does not match the session. Password change. Session list and revocation. Several accounts per browser: login with `add_account` (`409 account_limit_reached` at three, before the password), the account list, the switch, sign-out that hands over to the next account, and sign-out of all accounts, each account's audit row written in its own firm. Single-use invitation acceptance | `/api/auth/*`, `/api/invitations/{token}` |
| `db.py` (tenant hook) | Sets `app.firm_id` at the start of every transaction, which activates PostgreSQL RLS as a second line of defence | `set_tenant` |

**Owner tests:** `test_middleware.py`, `test_sessions_csrf.py`, `test_mfa.py`, `test_passwords.py`,
`test_crypto.py`, `test_deps.py`, `test_auth_login.py`, `test_account.py`, `test_invitations.py`,
`test_switch_account.py`, `test_admin_access.py`, `test_postgres_rls.py`, `test_postgres_switch_account.py`; frontend
`src/auth/__tests__/`, `src/api/__tests__/`, `src/layout/__tests__/AppLayout.test.tsx`,
`pages/__tests__/LoginPage.test.tsx`, `MfaPage.test.tsx`, `AccountSecurityPage.test.tsx`.

See [Security](security.md) for the threat model and the control catalogue.

---

## 8. Dependency rules and known deviations

Rules the code follows (checked by reading the imports on 2026-10-17, and again for the language modules on
2026-10-27):

* Only `ai/anthropic_provider.py` calls the model through the `anthropic` SDK. Everything else uses the
  `LLMProvider` protocol. The one other import of the SDK is `ai/schemas/overrides.py`, which loads it inside
  `schema_for` to build the JSON schema with `anthropic.transform_schema` (no network call) and is used only by
  `ai/anthropic_provider.py`.
* `models`, `security` and `ai` never import from `services` or `api`.
* `languages.py` and `text/` import no other Verdictum module (`text/lexicon.py` uses `text/scripts.py`), so every
  layer can use them without cycles.
* Job payloads carry ids only. Handlers load everything else from the database within the job's tenant.
* All time-dependent code uses `timeutils.utcnow()`.

Known deviations, kept as small technical debt:

| Deviation | Where | Impact |
|---|---|---|
| A service imports from the API layer | `services/admin/` imports `AuthContext` and `Pagination` from `api/deps.py` | Admin services cannot be reused outside the HTTP context without that type. Low impact |
| Services import API schemas | `services/drafting.py` (`DraftVersionCreate`), `services/templates.py` (`TemplateIn`), `services/admin/` (the response models in `schemas/admin.py`, plus `UserRef`) | Couples domain functions to the request and response shapes. Acceptable at this size |
| The AI layer reads the database | `ai/context.py` loads `Chunk` / `Document` / `DocumentPage` rows itself | Passage selection is not a pure function. It applies its own `firm_id` filter as defence in depth |
| The demo seed reaches into several layers | `seed/seeder.py` builds the request schemas and calls the services directly (with a transient `AuthContext` for the admin services) instead of going through HTTP | It must follow service signature changes; `tests/test_seed.py` catches breakage. Low impact |
| The content packs import a service module | `legal_content/in_templates.py` takes the `TemplateSpec` and `SectionSpec` types from `services/template_library.py` (a data module without Verdictum imports), although the package docstring says `legal_content` imports no service code | Only types are shared; moving them into `legal_content/` would remove the import. Low impact |

---

## 9. Where to change what

| Change | Touch these blocks |
|---|---|
| Add an API endpoint | `api/<area>.py` (with the right `deps` guard), `schemas/<area>.py`, `services/<area>.py`, the audit action in `services/audit.record`, `frontend/src/api/<area>.ts`, i18n error codes in all four languages, tests on both sides. Checklist: [Development](development.md) |
| Add an analysis step | `services/analysis.STEP_SPECS` and `STEPS`, `ANALYSIS_STEPS` and the CHECK in `models/analysis.py` plus a **new Alembic migration** that replaces `ck_analysis_runs_step`, the `AnalysisStep` literal in `schemas/analysis.py`, a new output model in `ai/schemas/analysis.py`, a new prompt file and its id in `ai/prompts/loader.PROMPT_IDS`, a demo generator in `ai/demo/analysis/__init__.py`, `AI_PURPOSES` in `services/usage.py`, the step loop in `services/drafting.analysis_context`, and on the frontend a result view in `frontend/src/features/analysis/results/` plus `features/analysis/normalize.ts` |
| Change a prompt | `ai/prompts/<id>.md`. Increase `version`; placeholders are validated on load. A Hungarian prompt is also pinned by its SHA-256 in `tests/test_ai_prompts.py` (`HU_PROMPT_SHA256`), so a deliberate change updates that hash. See [Prompts](prompts.md) |
| Support a new file type | `services/ingestion/validate.py` (extension, magic bytes and checks, `detect_kind`), a new extractor and its branch in `pipeline.process_document`, `SUPPORTED_MIME_TYPES` in `services/ingestion/__init__.py`, and the client-side check in `frontend/src/features/documents/documentUtils.ts` (`ALLOWED_EXTENSIONS`, `UPLOAD_ACCEPT`, `checkUploadFile`) |
| Add a template placeholder | `services/templates.ALLOWED_PLACEHOLDERS`, `placeholder_values` and `MISSING_VALUE_LABELS`, `frontend/src/api/templates.ts` (`ALLOWED_PLACEHOLDERS`), `features/templates/PlaceholderHelp.tsx` |
| Change a table | ORM model **and** a new Alembic revision. A new tenant table also needs RLS and grants in that revision (see the `RLS_TABLES` pattern in `0001_initial.py`) and an entry in `RLS_TABLES` in `tests/test_migrations.py`, which `tests/test_postgres_rls.py` imports |
| Swap the AI provider | Implement `LLMProvider` and add a branch to `ai/provider.get_provider` and to the `VERDICTUM_LLM_PROVIDER` literal in `config.py` |
| Add a content language | **Registry** (`languages.py`): the `ContentLanguage` literal and `CONTENT_LANGUAGES`, `SCRIPT_OF`, `TESSERACT_LANGUAGES`, `VISION_LANGUAGE_HINTS`, `LOW_CONFIDENCE_THRESHOLDS`, `PAGE_LABEL_TEMPLATES` and the label pattern `_PAGE_LABEL_RE`, `SEARCH_PROFILE_OF`, `OUTPUT_LANGUAGE_NAMES`, `UNCERTAIN_MARKERS`, `MISSING_MARKER_KEYWORDS`, `MONTH_NAMES`, and the `document_languages` / `output_languages` of each profile that offers it. **Migration CHECKs:** a new Alembic revision that replaces the five content-language CHECKs (`ck_firms_default_content_language`, `ck_cases_content_language`, `ck_documents_content_language`, `ck_chunks_language`, `ck_templates_language`), plus the same strings in the models. **OCR pack:** the `tesseract-ocr-<code>` package and the `--list-langs` check in `backend/Dockerfile`, the `VERDICTUM_OCR_LANGUAGES` default (`config.py`, the Dockerfile, `docker-compose.yml`, `.env.example`) and the Tesseract steps of `.github/workflows/ci.yml`; ideally an OCR proof page in `samples/ocr-smoke/` for `python -m verdictum.ocr_selftest`. **Search profile:** reuse one in `SEARCH_PROFILE_OF`, or add a regconfig to `services/search.py` (`_REGCONFIG`, `_PROFILES`) with a partial GIN index in the new revision and its name in `MIGRATION_ONLY_INDEXES` (`alembic/env.py`). **Detection and verification:** function-word markers (`services/ingestion/__init__.py` for Latin script, `text/lexicon.py` for Devanagari) and the negation words of quote verification (`ai/verification.py`, `text/lexicon.py`). **Output texts:** `services/docx_export.EXPORT_LABELS`, `services/templates.MISSING_VALUE_LABELS`, `ai/output_text.py`. **Frontend:** `api/types.ts` (`ContentLanguage`, `CONTENT_LANGUAGES`), the stored label patterns in `i18n/pageLabel.ts`, the page-badge threshold in `features/documents/documentUtils.ts` (`LOW_CONFIDENCE_THRESHOLDS`, kept equal to the backend's by a test), and the language's name in every locale. **Locales**, if it is also a UI language: `UI_LOCALES` and a migration that replaces `ck_users_locale`, `frontend/src/i18n/languages.ts` and `index.ts` (lazy loading), and `locales/<code>/` with all 11 namespaces (the parity test fails otherwise) |
| Add a legal profile | `languages.py`: the `LegalProfile` literal, `LEGAL_PROFILES` and a `ProfileSpec` in `PROFILES` (the CLI's `--legal-profile` choices follow); a migration that replaces `ck_firms_legal_profile`; a content pack in `legal_content/` registered in `services/legal_profiles.py` (`_TAXONOMY`, `_TEMPLATES`); prompt files with the profile's suffix, their ids in `ai/prompts/loader.PROMPT_IDS`, and schema description overrides in `ai/schemas/overrides.DESCRIPTION_OVERRIDES`; the profile's branch in the demo generators (`ai/demo/`) if the demo should cover it; on the frontend `LEGAL_PROFILE_SPECS` in `api/types.ts`, `features/admin/FirmSettingsCard.tsx` and the profile names in the locales |
| Change an OCR threshold | `languages.LOW_CONFIDENCE_THRESHOLDS`, the only runtime value; it is also the bar a Tesseract re-read must reach to replace a broken Hindi or Marathi text layer. Update the calibration comment above the constant, and the values pinned in `tests/test_languages.py`, `tests/test_ingestion_extract.py` and `tests/test_ocr_selftest.py`. The page badge in the viewer mirrors the values in `LOW_CONFIDENCE_THRESHOLDS` of `frontend/src/features/documents/documentUtils.ts`; change both (`documentUtils.test.ts` fails while they differ). Measure first with `python -m verdictum.ocr_selftest` on the proof pages ([Testing](testing.md)) |
