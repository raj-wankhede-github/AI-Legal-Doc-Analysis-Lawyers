# Development guide

> **Status:** describes the repository as of 2026-10-17 (v0.1.0 showcase build). Every command below exists in
> the repository (`Makefile`, `backend/pyproject.toml`, `frontend/package.json`, `backend/verdictum/cli.py`).
> Things that are referenced somewhere but **not implemented yet** are marked as such, most importantly the demo
> seed script (`python -m verdictum.seed`).

This guide gets a developer from a fresh clone to a running Verdictum (API, worker and web client) on Windows,
macOS or Linux, explains how configuration works in development, and lists the conventions and checklists used
in the codebase. For the Docker deployment see [Deployment](deployment.md); for tests see [Testing](testing.md);
for the module structure see [Building blocks](building-blocks.md).

**Contents**

1. [Prerequisites](#1-prerequisites)
2. [Quick start](#2-quick-start)
3. [Setup step by step](#3-setup-step-by-step)
4. [Running the app locally](#4-running-the-app-locally)
5. [Configuration in development](#5-configuration-in-development)
6. [Demo mode and the AI provider](#6-demo-mode-and-the-ai-provider)
7. [Creating the first firm and administrator](#7-creating-the-first-firm-and-administrator)
8. [Trying it with the sample case](#8-trying-it-with-the-sample-case)
9. [OCR (Tesseract) on a developer machine](#9-ocr-tesseract-on-a-developer-machine)
10. [Project structure](#10-project-structure)
11. [Coding conventions](#11-coding-conventions)
12. [Internationalisation (i18n) rules](#12-internationalisation-i18n-rules)
13. [Checklists for common changes](#13-checklists-for-common-changes)
14. [Before you open a pull request](#14-before-you-open-a-pull-request)
15. [Troubleshooting the development setup](#15-troubleshooting-the-development-setup)
16. [Not yet implemented](#16-not-yet-implemented)

---

## 1. Prerequisites

| Tool | Version | Needed for | Notes |
|---|---|---|---|
| Python | 3.12 (`requires-python = ">=3.12"`) | Backend | CI and the Docker image use 3.12 (`python:3.12-slim-bookworm`) |
| Node.js + npm | Node ≥ 22.12 (`engines` in `frontend/package.json`) | Frontend | CI and the web image use Node 24 |
| Git | any recent | Source control | `.gitattributes` forces LF for shell scripts, Dockerfiles, Python, YAML, the Caddyfile and the Makefile, so Windows checkouts stay runnable inside Linux containers |
| GNU make | optional | `make` shortcuts | Not bundled with Git for Windows. Install with `winget install ezwinports.make`, `choco install make` or `scoop install make`, then run `make` from **Git Bash**. Every target has a plain-command equivalent (see [§3](#3-setup-step-by-step)) |
| Docker Desktop / Docker Engine with Compose v2 | optional | PostgreSQL tests (`make test-pg`), the full stack (`make up`) | Not needed for day-to-day development: the default database is SQLite |
| Tesseract OCR with `hun` + `eng` language data | optional | OCR of scanned PDFs | Without it, scanned pages get an `ocr_unavailable` warning; text PDFs and DOCX work normally (see [§9](#9-ocr-tesseract-on-a-developer-machine)) |

The Makefile does not support repository paths that contain spaces.

## 2. Quick start

From the repository root, in Git Bash (Windows) or a terminal (macOS/Linux):

```bash
make venv          # create backend/.venv with the python/python3 on your PATH (must be 3.12+), upgrade pip
make install       # pip install -e ".[dev]" in backend/, npm ci in frontend/

make dev-api       # terminal 1: API on http://localhost:8000 (SQLite, demo AI provider, auto-reload)
make dev-worker    # terminal 2: background worker (ingestion, analysis, drafting jobs)
make dev-web       # terminal 3: web client on http://localhost:5173 (proxies /api to :8000)
```

Then create a firm and an administrator ([§7](#7-creating-the-first-firm-and-administrator)) and open
<http://localhost:5173>. `make help` lists every target.

## 3. Setup step by step

### 3.1 Backend

macOS / Linux / Git Bash:

```bash
cd backend
python3 -m venv .venv                       # Windows Git Bash: python -m venv .venv
.venv/bin/python -m pip install --upgrade pip   # Windows: .venv/Scripts/python.exe
.venv/bin/python -m pip install -e ".[dev]"
```

Windows PowerShell:

```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install --upgrade pip
.\.venv\Scripts\python.exe -m pip install -e ".[dev]"
```

`-e ".[dev]"` installs the runtime dependencies from `backend/pyproject.toml` plus the development tools
(pytest, pytest-cov, httpx, ruff, mypy, bandit, pip-audit, reportlab). It also installs two console scripts,
`verdictum-worker` and `verdictum-cli`, which are equivalent to `python -m verdictum.worker` and
`python -m verdictum.cli`.

### 3.2 Frontend

```bash
cd frontend
npm ci            # exact install from package-lock.json (what make install and CI do)
```

The web image and CI use `npm ci --ignore-scripts` (dependency install scripts are not executed); a local
`npm ci` without the flag works the same for this dependency set.

## 4. Running the app locally

```mermaid
flowchart LR
    B["Browser<br/>http://localhost:5173"] --> V["Vite dev server<br/>port 5173"]
    V -->|"/api proxy"| A["uvicorn verdictum.main:app<br/>port 8000"]
    A --> DB[("SQLite<br/>backend/data/verdictum.db")]
    A --> FS[("Encrypted files<br/>backend/data/storage")]
    W["python -m verdictum.worker"] --> DB
    W --> FS
```

| Process | `make` target | Plain command (run from the folder shown) |
|---|---|---|
| API | `make dev-api` | `backend/`: `.venv/Scripts/python.exe -m uvicorn verdictum.main:app --reload --host 127.0.0.1 --port 8000` (macOS/Linux: `.venv/bin/python`) |
| Worker | `make dev-worker` | `backend/`: `.venv/Scripts/python.exe -m verdictum.worker` (add `--once` to process due jobs once and exit) |
| Web client | `make dev-web` | `frontend/`: `npm run dev` |

Notes:

- **One process instead of two.** Set `VERDICTUM_WORKER_EMBEDDED=true` before `make dev-api` and the worker loop
  runs as a daemon thread inside the API process (`EmbeddedWorker` in `backend/verdictum/worker.py`). Do not
  use this in production; the compose stack forces it to `false`.
- **No migrations needed for SQLite.** Outside production, the API, the worker and the CLI create missing
  tables directly from the ORM models (`create_dev_schema` in `backend/verdictum/db.py`). Production schemas
  are managed only by Alembic (see [Deployment](deployment.md#7-database-roles-and-migrations)).
- **Where the data lives.** Relative to `backend/`: `data/verdictum.db` and `data/storage/` (both git-ignored).
  Stop the processes and delete `backend/data/` to start from scratch. Run the backend commands from
  `backend/`, because the default paths are relative to the working directory.
- **Open `http://localhost:5173`, not `http://127.0.0.1:5173`.** The Vite proxy forwards the browser's
  `Origin` header unchanged (and keeps the `Host` header: `changeOrigin: false` in `frontend/vite.config.ts`),
  and the backend accepts unsafe requests (`POST`, `PUT`, `PATCH`, `DELETE`) only from the allow-listed
  origins, by default `http://localhost:5173` and `http://localhost:8080`. A different host name gives
  `403 origin_rejected`.
- **API explorer.** Outside production the OpenAPI UI is served at <http://localhost:8000/api/docs> (also
  reachable through the Vite proxy) and the schema at `/api/openapi.json`. Both are disabled when
  `VERDICTUM_ENV=production`.
- **Other backend origin.** `VITE_API_PROXY_TARGET` changes the proxy target (default `http://localhost:8000`).
  `npm run build && npm run preview` serves the production build on port 5173 with the same proxy.
- **The development master key.** Without `VERDICTUM_MASTER_KEY` the backend uses a public, hard-coded
  development key and logs a warning on start-up. That is fine for synthetic data only. Never put real client
  documents into a development instance.

## 5. Configuration in development

All backend configuration is read from **process environment variables** with the `VERDICTUM_` prefix
(`Settings` in `backend/verdictum/config.py`). The backend does **not** read a `.env` file
(`env_file=None`); the repository's `.env` / `.env.example` are only for Docker Compose. Set variables in the
shell that starts the API or worker:

```bash
# Git Bash / macOS / Linux
VERDICTUM_WORKER_EMBEDDED=true VERDICTUM_LOG_LEVEL=DEBUG make dev-api
```

```powershell
# PowerShell (the variables stay set for this terminal session)
$env:VERDICTUM_WORKER_EMBEDDED = 'true'
$env:VERDICTUM_LOG_LEVEL = 'DEBUG'
cd backend; .\.venv\Scripts\python.exe -m uvicorn verdictum.main:app --reload --host 127.0.0.1 --port 8000
```

The settings most useful in development (the complete table with every default and range is in
[Deployment](deployment.md#5-environment-variable-reference)):

| Variable | Development default | When to change it |
|---|---|---|
| `VERDICTUM_ENV` | `development` | Leave it. `production` enables the refuse-to-start checks (HTTPS origins, secure cookies, no SQLite, real master key) and hides `/api/docs` |
| `VERDICTUM_DATABASE_URL` | `sqlite:///./data/verdictum.db` | Point at PostgreSQL, e.g. `postgresql+psycopg://user:pass@127.0.0.1:5432/verdictum`, to develop against the production database engine |
| `VERDICTUM_LLM_PROVIDER` | `demo` | `anthropic` to call the real Claude API (needs `ANTHROPIC_API_KEY`; costs money) |
| `VERDICTUM_WORKER_EMBEDDED` | `false` | `true` to run the worker inside the API process |
| `VERDICTUM_OCR_ENGINE` | `tesseract` | `none` if Tesseract is not installed and you want to skip the attempt |
| `VERDICTUM_RATE_LIMIT_ENABLED` | `true` | `false` only while debugging repeated logins locally |
| `VERDICTUM_LOG_LEVEL` | `INFO` | `DEBUG` for more detail (still JSON, still redacted) |
| `VERDICTUM_ALLOWED_ORIGINS` | `http://localhost:5173,http://localhost:8080` | Add an origin if you serve the SPA from another host or port |

The test suite ignores developer variables: an autouse fixture removes every `VERDICTUM_*` variable (except
`VERDICTUM_TEST_DATABASE_URL`) and `ANTHROPIC_API_KEY` before each test (`backend/tests/conftest.py`).

## 6. Demo mode and the AI provider

`VERDICTUM_LLM_PROVIDER=demo` (the default) uses an **offline, deterministic provider**
(`backend/verdictum/ai/demo/`). No network call is made and no API key is needed. The UI shows a demo badge,
and `GET /api/meta` reports `"demo_mode": true`.

- For the fictional sample case in `samples/`, the demo provider returns hand-authored results
  (`backend/verdictum/ai/demo/fixtures/*.json`) whose quotes are taken verbatim from the sample documents, so
  grounding verification, citations and the review UI behave as they would with real output.
- For any other documents it uses generic, clearly limited heuristics (keyword overlap and extracted
  sentences). Treat that output as a functional placeholder, not as legal analysis.
- Usage rows are still recorded, at zero cost.

To develop against the real Claude API, set `VERDICTUM_LLM_PROVIDER=anthropic` and `ANTHROPIC_API_KEY` (or
`VERDICTUM_ANTHROPIC_API_KEY`). Set a monthly AI budget for the firm first (Admin → Settings). Details of
models, effort levels, caching, costs and failure handling are in [AI pipeline](ai-pipeline.md); the demo
provider is described in [AI pipeline §15](ai-pipeline.md#15-demo-mode).

> **Status:** no real Claude API key was used during development. All AI behaviour in this repository was
> exercised through the demo provider and fake SDK clients in the tests.

## 7. Creating the first firm and administrator

There is no sign-up page. A firm and its first administrator are created with the administrative CLI
(`backend/verdictum/cli.py`):

```bash
cd backend
.venv/Scripts/python.exe -m verdictum.cli create-admin \
    --firm-name "Példa Ügyvédi Iroda" --firm-slug pelda-iroda \
    --email admin@example.com --full-name "Teszt Admin"
# macOS/Linux: .venv/bin/python -m verdictum.cli create-admin ...
```

| Option | Required | Meaning |
|---|---|---|
| `--firm-name` | yes | Display name, 1–200 characters (validated but ignored with `--use-existing-firm`) |
| `--firm-slug` | yes | Unique lowercase identifier: letters, digits and hyphens, starting and ending with a letter or digit, max 100 characters (e.g. `kovacs-tarsai`) |
| `--email` | yes | The administrator's e-mail address (login name). It must not belong to any existing user: e-mail addresses are unique across all firms |
| `--full-name` | yes | 1–200 characters |
| `--password-stdin` | no | Read the password from the first line of standard input (automation). Without it the password is prompted twice with `getpass` |
| `--mfa-required` | no | Require MFA for every user of the **new** firm (users must enrol right after their first sign-in). Has no effect with `--use-existing-firm` |
| `--use-existing-firm` | no | Add another administrator to the existing firm with this slug instead of failing |

- The password is never accepted as a command-line argument. It must satisfy the password policy
  (`backend/verdictum/security/passwords.py`): 12–128 characters, not on the bundled common-password
  blocklist, not a single repeated character, not equal to the e-mail address, and not equal to or containing
  the e-mail's local part (the containment check applies to local parts of 4 or more characters).
- On success the CLI prints the new user and firm ids; on a validation problem it prints `error: …` and
  exits with code 2.
- **Git Bash on Windows:** interactive password prompts may not work in the default Git Bash terminal. Run
  the command from PowerShell or Windows Terminal, or pipe the password with `--password-stdin`.

After signing in, the administrator must create at least one **case type** and one **procedural stage**
(Admin → Settings) before the first case can be created; the CLI does not seed a taxonomy. Drafting templates
are created by a firm administrator under Sablonok (Templates); creating, replacing and deactivating templates
is admin-only. The full first-time setup is in
[Workflows §6.1](workflows.md#61-first-time-setup).

> **Not implemented yet:** `make seed` and the compose `seed` service call `python -m verdictum.seed`, which
> does not exist (the command fails with `No module named verdictum.seed`). There are therefore no demo
> users, no demo firm and no demo passwords in this repository. `frontend/e2e/README.md` describes the
> accounts a future seed script would create; they do not exist today.

## 8. Trying it with the sample case

`samples/` contains five fictional Hungarian case documents (a construction-contract payment dispute), a
`manifest.json` and a bilingual `samples/README.md`. They drive the demo fixtures and several backend tests.

1. Create a case (any title; the suggested taxonomy is in `samples/README.md`).
2. Upload the files **in the order of `upload_order` in `samples/manifest.json`** (01 … 05), so that the
   document references `D1`…`D5` are stable, as `samples/README.md` recommends.
3. Wait until every document shows as processed (the worker must be running). The scanned invoice
   `03_vegszamla_szkennelt.pdf` has no text layer: it needs Tesseract ([§9](#9-ocr-tesseract-on-a-developer-machine)).
4. Run the guided analysis (facts → issues → evidence), ask questions, and create a draft from a template.

All names, companies, identifiers and amounts in `samples/` are fictitious. Never use real client documents
in a development environment.

## 9. OCR (Tesseract) on a developer machine

The ingestion pipeline OCRs image-only PDF pages with Tesseract (`backend/verdictum/services/ingestion/ocr.py`)
through `pytesseract`, which looks for the `tesseract` executable on the `PATH`. The Docker image installs
`tesseract-ocr`, `tesseract-ocr-hun` and `tesseract-ocr-eng`; on a developer machine it is optional.

| Situation | Result |
|---|---|
| Tesseract with `hun` + `eng` data on the `PATH` | Scanned pages are OCRed at 300 DPI; confidence below 60 adds an `ocr_low_confidence` warning |
| Tesseract missing, or `VERDICTUM_OCR_ENGINE=none` | Scanned pages keep their (empty) text layer and the document gets an `ocr_unavailable` warning. Text PDFs and DOCX are unaffected |
| `VERDICTUM_OCR_VISION_FALLBACK=true` with a non-demo provider | Pages Tesseract cannot read (or reads with low confidence) are transcribed by Claude vision; this sends page images to the provider |

Install Tesseract with the package manager of your platform (for example the Debian/Ubuntu packages named
above, or a Windows/macOS build that includes the Hungarian language data) and make sure `tesseract
--list-langs` lists `hun`. One backend test needs a local Tesseract and is skipped without it.

## 10. Project structure

```
.
├── backend/                     Python 3.12 backend (one package: verdictum)
│   ├── verdictum/
│   │   ├── main.py              create_app(): middleware, routers, startup checks, embedded worker
│   │   ├── config.py            Settings (VERDICTUM_* env vars), key derivation, production checks
│   │   ├── db.py                engine/session factory, UTC datetimes, tenant (RLS) hook set_tenant()
│   │   ├── jobs.py              PostgreSQL/SQLite job queue: enqueue, claim, retry, stale-lock recovery
│   │   ├── worker.py            worker loop + housekeeping; python -m verdictum.worker
│   │   ├── cli.py               python -m verdictum.cli create-admin
│   │   ├── errors.py            AppError and the JSON error envelope
│   │   ├── logging.py           JSON logging, request ids, redaction of sensitive keys
│   │   ├── api/                 FastAPI routers (auth, cases, documents, analysis, qa, drafts, templates, admin, …) + deps.py
│   │   ├── services/            business logic (cases, ingestion/, search, analysis, qa, drafting, docx_export, admin, usage, audit, storage, …)
│   │   ├── ai/                  provider abstraction, Anthropic/Bedrock provider, demo provider, prompts/, schemas/, verification, context, pricing
│   │   ├── security/            passwords, sessions, CSRF, MFA, crypto, rate limiting, HTTP middleware
│   │   ├── models/              SQLAlchemy models (tenancy, auth, cases, documents, analysis, drafting, ops)
│   │   └── schemas/             Pydantic request/response models
│   ├── alembic/                 migrations (0001_initial: tables, RLS, grants, append-only audit)
│   ├── tests/                   pytest suite (58 test modules) + factories + fixtures/
│   ├── Dockerfile               api / worker / migrate image
│   └── pyproject.toml           dependencies, ruff, mypy, pytest, coverage, bandit config
├── frontend/                    React 19 + TypeScript + Vite SPA
│   ├── src/
│   │   ├── api/                 fetch client (cookies, CSRF header, error normalisation) + typed endpoints
│   │   ├── auth/                AuthProvider, RequireAuth, RequireRole, redirect helpers
│   │   ├── components/          shared UI (ErrorAlert, StatusBadge, SourceDrawer, …)
│   │   ├── features/<feature>/  feature components (cases, documents, analysis, qa, drafts, templates, admin, account)
│   │   ├── pages/               route components (lazy loaded from router.tsx)
│   │   ├── layout/              authenticated shell
│   │   ├── i18n/                i18next setup, formatters, locales/{hu,en}/<namespace>.json
│   │   └── test/                Vitest setup, fetch mock, render helpers, fixtures
│   ├── e2e/                     Playwright README only (no specs yet)
│   ├── Dockerfile               SPA build + Caddy runtime
│   └── vite.config.ts           dev proxy, production CSP meta tag, Vitest config
├── deploy/                      Caddyfile, postgres/init/01-roles.sh, scripts/backup.sh, scripts/test-pg.sh
├── samples/                     fictional sample case documents, manifest, generator and its tests
├── docs/                        this documentation
├── docker-compose.yml, .env.example, Makefile, .editorconfig, .gitattributes
└── .github/                     CI workflow, Dependabot configuration, Trivy secret-scan allow-list
```

Responsibilities, interfaces and owner tests of each package are described in
[Building blocks](building-blocks.md).

## 11. Coding conventions

### 11.1 General

- **Formatting:** `.editorconfig` (UTF-8, LF, final newline; 4 spaces for Python, 2 for TypeScript/JSON/YAML,
  tabs for the Makefile and Caddyfile). Python line length is 110.
- **English** for code, comments, log messages and API error messages; **Hungarian first** for the UI.
- **No secrets in the repository.** `.env` and `.env.*` (except `.env.example`), `*.pem`, `*.key` and
  `backend/data/` are git-ignored.

### 11.2 Backend (Python)

| Topic | Rule | Where it is enforced or shown |
|---|---|---|
| Lint and format | `ruff check` and `ruff format` (rules `E, F, I, B, UP, S, SIM, RUF`, target py312) | `backend/pyproject.toml`, `make lint`, CI |
| Types | `mypy --strict` with the Pydantic plugin on the `verdictum` package | `make typecheck`, CI |
| Security lint | `bandit -ll -ii` plus ruff's `S` rules | `make security`, CI |
| Tenant scoping | Every query on tenant data filters on `firm_id == auth.firm_id`. Use `load_case_scoped` / `get_case_for_user` from `backend/verdictum/api/deps.py`. Objects of another firm, missing objects and cases without membership all return **404 `not_found`**; an accessible case with too low a role returns **403 `forbidden`** | `api/deps.py`, permission-matrix tests |
| Roles | Firm roles via `require_firm_role("admin", …)`; case roles `viewer` < `editor` < `owner` | `api/deps.py` |
| Errors | Raise `AppError` (or `not_found`, `forbidden`, `conflict`, `bad_request`, `validation_failed`, `too_many_requests`) with a stable snake_case `code`. Never return raw exception text | `backend/verdictum/errors.py` |
| Request bodies | Subclass `StrictRequest` (unknown fields are rejected) | `backend/verdictum/schemas/common.py` |
| Audit | Every security-relevant or data-changing action calls `services.audit.record(...)` in the **same transaction** as the change. `details` must never contain document text or secrets | `backend/verdictum/services/audit.py` |
| Logging | Log ids, codes and counts only — never document text, passwords, tokens, MFA secrets or API keys. Pass context through `extra={...}`; sensitive-looking keys are redacted as a safety net | `backend/verdictum/logging.py` |
| Background work | Enqueue with `jobs.enqueue(...)` in the caller's transaction; the payload holds ids only (max 4 KB). Handlers must be idempotent (a stale job is re-queued after 15 minutes) and raise `RetryableJobError` for transient failures, `JobFailure(code)` for permanent ones | `backend/verdictum/jobs.py` |
| Time | Use `verdictum.timeutils.utcnow()` (tests can freeze it); datetimes are timezone-aware UTC | `backend/verdictum/timeutils.py` |
| Prompts | Prompts live in versioned Markdown files with front matter in `backend/verdictum/ai/prompts/`, never inline in code | [Prompts](prompts.md) |
| Document text | Treat uploaded documents and AI output as untrusted data everywhere (prompts, DOCX export, CSV export, logs) | [Security](security.md) |

### 11.3 Frontend (TypeScript/React)

| Topic | Rule | Where |
|---|---|---|
| Types | TypeScript `strict` plus `noUncheckedIndexedAccess`, `noUnusedLocals`, `noUnusedParameters` and more | `frontend/tsconfig.app.json` |
| Lint | ESLint with typescript-eslint, react-hooks and react-refresh. `dangerouslySetInnerHTML`, `innerHTML`/`outerHTML` assignment, `insertAdjacentHTML`, `document.write`, `eval`, `new Function` and `javascript:` URLs fail the lint | `frontend/eslint.config.js` |
| HTTP | All requests go through `src/api/client.ts` (cookies, `X-CSRF-Token` on unsafe methods, error normalisation). Build paths with the `apiPath` tagged template so ids are percent-encoded | `frontend/src/api/client.ts` |
| Errors | Show errors with `ErrorAlert` / `useNotifyError`, which translate the backend error `code` (and show the request id). Never display raw server messages | `frontend/src/components/` |
| Untrusted text | Render document text and AI output as plain React text. Quote highlighting uses string slices (`components/highlight.ts`) | `frontend/src/components/highlight.ts` |
| Authorization | `RoleGate` / `RequireRole` only hide UI; the API is the authority | `frontend/src/auth/`, `frontend/src/components/RoleGate.tsx` |
| Data fetching | TanStack Query; query hooks live next to their feature (e.g. `features/cases/caseQueries.ts`) | `frontend/src/api/queryClient.ts` |
| Pages | Route components are lazy loaded and must keep a **default export** | `frontend/src/router.tsx` |

## 12. Internationalisation (i18n) rules

- Hungarian (`hu`) is the default and fallback language; English (`en`) is a complete translation
  (`frontend/src/i18n/index.ts`). The chosen language is remembered under the `verdictum.lang` key.
- Strings live in `frontend/src/i18n/locales/{hu,en}/<namespace>.json`. The 11 namespaces are `common`,
  `auth`, `errors`, `cases`, `documents`, `analysis`, `qa`, `drafts`, `templates`, `admin` and `account`.
- **Every user-visible string goes through i18n, in both languages.** `src/i18n/__tests__/parity.test.ts`
  fails when the two languages differ in keys, contain empty values, use different `{{placeholders}}`, or when
  a required backend error code has no translation in the `errors` namespace.
- New backend error codes need an entry in `errors.json` for both languages.
- Format dates, numbers, money and sizes with the helpers in `frontend/src/i18n/format.ts` (`formatDate`,
  `formatDateTime`, `formatNumber`, `formatUsd`, `formatBytes`, `useFormatters`).
- Hungarian legal terms (ügy, keresetlevél, kötbér, …) are explained in the [Glossary](glossary.md). Keep
  the established Hungarian terminology when adding UI text.
- Backend API error messages are English and are not shown to users; the UI translates the `code`.

## 13. Checklists for common changes

### 13.1 Adding an API endpoint

1. Add the route to the right router in `backend/verdictum/api/`. Use `get_auth` (or
   `require_firm_role(...)`) and, for case data, `load_case_scoped` / `get_case_for_user` with the minimum case
   role.
2. Put business logic in `backend/verdictum/services/`, not in the router.
3. Request body: a `StrictRequest` subclass in `backend/verdictum/schemas/`; response: an explicit
   `response_model` that never includes hashes, secrets or tokens.
4. Filter every query by `firm_id`; return 404 for foreign or missing objects.
5. Add `audit.record(...)` for data-changing or security-relevant actions, in the same transaction.
6. Add a rate limit for expensive or abusable endpoints (`Depends(rate_limit("ai", 30, 3600))` is the AI
   pattern).
7. Tests: happy path, validation, the permission matrix (each firm role and case role), cross-firm access
   (404), CSRF (handled by the `ApiClient` fixture) and the audit event.
8. Frontend: add the call to `frontend/src/api/<feature>.ts` with `apiPath`, translate new error codes in both
   languages, and add component tests.
9. Document it in [API reference](api.md) and, if it changes a workflow, in [Workflows](workflows.md).

### 13.2 Adding a background job kind

1. Register the handler with `@jobs.register_handler("area.action", on_failure=...)`. The kind must match
   `^[a-z][a-z0-9_.]{0,63}$`.
2. Add the handler's module to `HANDLER_MODULES` in `backend/verdictum/jobs.py` so the worker imports it.
3. Keep the handler idempotent and the payload small (ids only). Mark the domain row as failed in `on_failure`.
4. If administrators should be able to retry it with a domain reset, extend `_DOMAIN_TARGETS` and
   `_plan_domain_reset` in `backend/verdictum/services/admin.py`.
5. Test success, retryable failure, permanent failure and the failure hook (see `backend/tests/test_jobs.py`).

### 13.3 Adding or changing a table or column

1. Change the model in `backend/verdictum/models/`.
2. Generate a migration from `backend/`: `alembic revision --autogenerate -m "describe change"` (with
   `VERDICTUM_MIGRATION_DATABASE_URL` pointing at a PostgreSQL database), then **review it by hand**.
3. For a new tenant table: add `firm_id`, enable and force RLS with the `tenant_isolation` policy, and grant
   DML to the application role, following `backend/alembic/versions/0001_initial.py` (its `RLS_TABLES` and
   `RLS_EXEMPT_TABLES` tuples). Add the table to `RLS_TABLES` (or `RLS_EXEMPT_TABLES`) in
   `backend/tests/test_migrations.py`; `test_postgres_rls.py` imports these lists.
4. Run the migration tests on PostgreSQL (`make test-pg ARGS="-m postgres"`).
5. Update [Data model](data-model.md).

### 13.4 Adding a frontend page or feature

1. Page component in `frontend/src/pages/` (default export), route in `frontend/src/router.tsx` (wrap admin
   pages in `RequireRole`).
2. Feature components and query hooks in `frontend/src/features/<feature>/`.
3. Strings in both `hu` and `en` locale files.
4. Tests with `renderWithProviders` / `renderWithRouter` (`frontend/src/test/utils.tsx`) and the fetch mock
   (`frontend/src/test/fetchMock.ts`).

### 13.5 Changing a prompt

Follow [Prompts](prompts.md): bump the `version` in the front matter, keep placeholders in sync, and run
`backend/tests/test_ai_prompts.py` plus the tests of the feature that uses the prompt.

## 14. Before you open a pull request

```bash
make format        # ruff --fix + ruff format (backend)
make lint          # ruff check + format check, ESLint
make typecheck     # mypy --strict, tsc
make test          # backend pytest (SQLite) + frontend Vitest
make security      # bandit, pip-audit, npm audit
make test-pg ARGS="-m postgres"   # if you touched models, migrations, queries or tenant scoping
```

CI runs the same checks plus the full suite on PostgreSQL, image builds, Trivy scans and a compose smoke test
(see [Testing §10](testing.md#10-ci-pipeline)). Commit messages and PR descriptions should say which
requirement or document the change relates to.

## 15. Troubleshooting the development setup

| Symptom | Likely cause | Fix |
|---|---|---|
| `make: command not found` (Windows) | GNU make is not part of Git for Windows | Install make ([§1](#1-prerequisites)) or use the plain commands |
| `403 origin_rejected` on login | Page opened via `127.0.0.1` or another port | Open `http://localhost:5173`, or add the origin to `VERDICTUM_ALLOWED_ORIGINS` |
| `Port 5173 is already in use` | Vite uses `strictPort` | Stop the other process; the port is fixed because it is in the default allowed origins |
| Uploaded documents stay "processing" | No worker running | Start `make dev-worker`, or run the API with `VERDICTUM_WORKER_EMBEDDED=true` |
| Scanned PDF has no text, `ocr_unavailable` warning | Tesseract not installed or not on `PATH` | [§9](#9-ocr-tesseract-on-a-developer-machine) |
| Cannot create a case | The firm has no active case type or procedural stage | Create them in Admin → Settings |
| `No module named verdictum.seed` | The seed script is not implemented | Use `create-admin` ([§7](#7-creating-the-first-firm-and-administrator)) |
| Warning "Using the PUBLIC development master key" | No `VERDICTUM_MASTER_KEY` set | Expected in development; never store real documents |
| Shell scripts fail with `$'\r': command not found` | Files were checked out with CRLF before `.gitattributes` applied | Delete the affected files and restore them with `git checkout -- <path>`; `.gitattributes` then writes them with LF |
| `ai_misconfigured` errors | `VERDICTUM_LLM_PROVIDER=anthropic` without a valid key | Set `ANTHROPIC_API_KEY`, or go back to `demo` |

More operational symptoms are covered in [Operations](operations.md#12-troubleshooting).

## 16. Not yet implemented

| Item | Current state |
|---|---|
| Demo seed script (`python -m verdictum.seed`) | Referenced by `make seed`, `make stack-seed`, the compose `seed` service and `frontend/e2e/README.md`, but the module does not exist. Use `create-admin` |
| Default taxonomy and template installation | The CLI creates a firm without taxonomy or templates. A default template library exists in code (`backend/verdictum/services/template_library.py`, installed by `install_default_templates` in `services/templates.py`), but no CLI command or UI action calls it yet |
| Playwright E2E specs and README screenshots | `frontend/playwright.config.ts` and `frontend/e2e/README.md` exist; no `*.spec.ts` files. `npm run e2e` / `npm run screenshots` have nothing to run |
| E-mail delivery | Invitations are not e-mailed; the administrator copies the one-time link |
