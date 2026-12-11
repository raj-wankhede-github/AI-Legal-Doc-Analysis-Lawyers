# Development guide

> **Status:** describes the repository as of 2026-10-17 (v0.1.0 showcase build); the demo seed
> (`python -m verdictum.seed`, [§7.1](#71-demo-data)) was added on 2026-10-19. Updated on 2026-10-27 for the
> Hindi/Marathi work and the India legal profile, which were built and merged into `main` in phases (status per
> phase in [docs/design/indic/README.md](design/indic/README.md)). Updated on 2026-10-29 for migration `0004` and
> the AI model and effort per feature (both of 2026-10-28), and with the pull-request and worktree notes of
> [§14](#14-before-you-open-a-pull-request). Every command below exists in the
> repository (`Makefile`, `backend/pyproject.toml`, `frontend/package.json`, `backend/verdictum/cli.py`,
> `backend/verdictum/seed/`). Things that are **not implemented yet** are marked as such and listed in
> [§16](#16-not-yet-implemented).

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
| Tesseract OCR with `hun` + `eng` language data (plus `hin` + `mar` for Hindi and Marathi scans) | optional | OCR of scanned PDFs | Without it, scanned pages get an `ocr_unavailable` warning; text PDFs and DOCX work normally (see [§9](#9-ocr-tesseract-on-a-developer-machine)) |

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

CI, mypy (`python_version = "3.12"`) and ruff (`py312`) use Python 3.12, so create the virtualenv with 3.12 even
when a newer Python is first on your `PATH`: on Windows with several Pythons, `make venv PYTHON="py -3.12"` (or
`py -3.12 -m venv .venv` in [§3.1](#31-backend)).

Then create a firm and an administrator ([§7](#7-creating-the-first-firm-and-administrator)), or load the
fictional demo data with `make seed` ([§7.1](#71-demo-data)), and open <http://localhost:5173>. `make help` lists
every target.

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
- **Dev databases created before a later migration.** `create_dev_schema` creates missing tables, not missing
  columns, and a database it created has no `alembic_version` table. A `backend/data/verdictum.db` created before
  `0002` (languages and legal profile) or before `0004` (`firms.ai_model_settings`, 2026-10-28) lacks those
  columns. Delete it (and `backend/data/storage`), or upgrade it in place from `backend/`: stamp the last revision
  whose columns it has, then upgrade. That is `.venv/Scripts/python -m alembic stamp 0001` for a database without
  `firms.legal_profile`, or `.venv/Scripts/python -m alembic stamp 0003` for one with `firms.legal_profile` but
  without `firms.ai_model_settings` (`0003` changes nothing on SQLite), and then
  `.venv/Scripts/python -m alembic upgrade head` (`.venv/bin/python` on Linux and macOS). On the original
  development machine the database from before `0002` was kept as `backend/data/verdictum.db.pre-0002.bak`.
  Without one of the two, queries fail on the missing columns (`sqlite3.OperationalError: no such column:
  firms.legal_profile` or `firms.ai_model_settings`).
- **A PostgreSQL development database must use UTF-8.** Migration `0002` first checks `server_encoding` and
  stops, before changing anything, with `Verdictum migration 0002 needs a UTF8 database (server_encoding is …)`.
  The `postgres` Docker image, the compose stack and `make test-pg` create UTF-8 databases; on your own server
  create it with `createdb -E UTF8 -T template0 --locale=C.UTF-8 verdictum` (PostgreSQL refuses an encoding
  that does not match the locale, so use a UTF-8 locale the server has), or dump, recreate and restore an
  existing one ([Deployment §7.3](deployment.md#73-database-encoding)). SQLite is not checked.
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
| `VERDICTUM_DATABASE_URL` | `sqlite:///./data/verdictum.db` | Point at PostgreSQL, e.g. `postgresql+psycopg://user:pass@127.0.0.1:5432/verdictum`, to develop against the production database engine (the database must use UTF-8, [§4](#4-running-the-app-locally)) |
| `VERDICTUM_LLM_PROVIDER` | `demo` | `anthropic` to call the real Claude API (needs `ANTHROPIC_API_KEY`; costs money) |
| `VERDICTUM_WORKER_EMBEDDED` | `false` | `true` to run the worker inside the API process |
| `VERDICTUM_OCR_ENGINE` | `tesseract` | `none` if Tesseract is not installed and you want to skip the attempt |
| `VERDICTUM_OCR_LANGUAGES` | `hun+eng+hin+mar` | `hun+eng` if your Tesseract has no Hindi and Marathi models: Hindi and Marathi scans then get `ocr_language_unavailable` instead of an English-only reading ([§9](#9-ocr-tesseract-on-a-developer-machine)) |
| `VERDICTUM_RATE_LIMIT_ENABLED` | `true` | `false` only while debugging repeated logins locally, and on a test stack of its own for the functional browser journeys ([§8.3](#83-functional-browser-journeys)); never in production. The per-account lockout stays on |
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

Each AI feature (analysis, draft, revise, qa, ocr) runs on a deployment default model (`VERDICTUM_AI_MODEL_<FEATURE>`;
empty means `VERDICTUM_ANTHROPIC_MODEL`, default `claude-opus-5-5`) and effort (`VERDICTUM_AI_EFFORT_ANALYSIS`,
`_DRAFT` and `_REVISE` `high`, `_QA` `medium`, `_OCR` `low`; the product owner wants these efforts kept). A firm
administrator can override both per feature (Admin → Settings, `GET`/`PATCH /api/admin/ai-settings`, stored in
`firms.ai_model_settings` since migration `0004`, audited as `firm.ai_model_settings_changed`);
`backend/verdictum/ai/model_choice.py` (`resolve`) is the one place that decides. Q&A uses the 1-hour prompt cache
(`VERDICTUM_AI_QA_CACHE_TTL=1h`). Draft generation can run through the Message Batches API at half price where a firm
administrator switched batch drafting on (`firms.ai_batch_drafting`, migration `0006`, `backend/verdictum/ai/batch.py`;
the job waits with `jobs.JobDeferred`; [ADR 0016](adr/0016-batch-drafting-with-waiting-jobs.md)); the demo provider
simulates batches, and the tests use a fake batch provider or the real SDK on a mock transport. Prices and
trade-offs: [AI costs](ai-costs.md#2-model-and-effort-per-feature).
Make no paid Claude API call without the product owner's go-ahead; the demo provider is enough for tests and gates.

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
| `--legal-profile {hu,in}` | no | The legal profile of a **new** firm (default `hu`). An `in` firm starts with English as its default document language and AI vision OCR off. With `--use-existing-firm` it must match the firm's profile; an existing firm's profile is changed in Admin → Settings |
| `--install-defaults` | no | Install the legal profile's default categories and templates (for `in`: 37 categories and 25 starter templates), audited as `firm.defaults_installed` with `via: "cli"` |

- The password is never accepted as a command-line argument. It must satisfy the password policy
  (`backend/verdictum/security/passwords.py`): 12–128 characters, not on the bundled common-password
  blocklist, not a single repeated character, not equal to the e-mail address, and not equal to or containing
  the e-mail's local part (the containment check applies to local parts of 4 or more characters).
- On success the CLI prints the new user and firm ids; on a validation problem it prints `error: …` and
  exits with code 2.
- **Git Bash on Windows:** interactive password prompts may not work in the default Git Bash terminal. Run
  the command from PowerShell or Windows Terminal, or pipe the password with `--password-stdin`.

After signing in, the administrator must create at least one **case type** and one **procedural stage**
(Admin → Settings) before the first case can be created. The CLI seeds no taxonomy unless `--install-defaults` is
given; Admin → Settings → *Install missing defaults* installs the legal profile's default categories and templates at
any time. Drafting templates are created by a firm administrator under Sablonok (Templates); creating, replacing,
deactivating and permanently deleting templates (the last only while no draft uses one) is admin-only. The full
first-time setup is in [Workflows §6.1](workflows.md#61-first-time-setup).

### 7.1 Demo data

For evaluation, demos and the screenshots, `python -m verdictum.seed` (`backend/verdictum/seed/`) loads a
complete set of **fictional** demo data. It works through the same services, request schemas and audit events
as the API:

- the firm **Kovács & Társai Ügyvédi Iroda** (slug `kovacs-tarsai`, monthly AI budget USD 50.00, MFA not
  required) with an administrator, two lawyers and an assistant, and a pending invitation for
  `gyakornok@kovacs-tarsai.example` (lawyer). One lawyer, Dr. Tóth Márton, has two-step sign-in switched on: the
  seed gives him a random TOTP secret that is stored only encrypted (bound to his user id) and is never printed,
  and it discards his recovery codes, so nobody can complete his sign-in. He shows an MFA-protected colleague in
  the user list;
- the firm **Horváth Legal Kft.** (slug `horvath-legal`) with one administrator and one case without documents,
  for checking tenant isolation;
- in both firms, the categories (5 case types, 4 procedural stages, 5 drafting objectives, with Hungarian and
  English labels, created like `POST /api/admin/taxonomy`) and the four default templates of
  `services/template_library.py`;
- the sample case from `samples/manifest.json` (*KT/2026/0412*, Dr. Szabó Péter and Dr. Kovács Anna owners, Nagy
  Eszter viewer) with its five documents, uploaded through the ingestion pipeline and processed, plus four
  cases with metadata only (one of them closed);
- **with the offline `demo` provider only:** on the sample case, the analysis steps facts, issues (with the lawyer
  guidance "Különösen a kötbért és a beszámítást vizsgáld.") and evidence; three questions with citations; a
  payment demand draft; and a statement of claim draft with an AI revision of the facts section (feedback:
  "Egészítsd ki a tényállást a szerződés 7.3. pontjával: csekély jelentőségű hiányok miatt a Megrendelő az
  átvételt nem tagadhatja meg.") and a manual edit that fills in the fee-payment exhibit (versions 1 to 3). The
  competent court stays a `[[HIÁNYZÓ: …]]` marker, so the current version still shows a flagged paragraph;
- the Indian firm **Deshpande & Associates, Advocates** (slug `deshpande-advocates`, legal profile `in`, default
  document language English, AI vision OCR off, monthly AI budget USD 30.00) with an administrator, an advocate and a
  clerk whose interface languages are English, Marathi and Hindi, and a pending invitation for
  `junior@deshpande-advocates.example`; the India taxonomy (37 categories) and the 25 starter templates, installed
  like `POST /api/admin/settings/install-defaults`; three cases with metadata only; and the Indian sample case from
  `samples/in/manifest.json` (*DA/2026/0138*, a cheque dishonour matter) with its five documents in English, Hindi and
  Marathi, each uploaded with its own document language (the scanned Marathi cheque return memo is read with the
  `mar+eng` models). With the offline `demo` provider: the three analysis steps (issues with the guidance "Focus on the
  security-cheque defence and the alleged cash payment."), four questions (one asked in Marathi; the answers are in
  the case language, English), the complaint under s.138 in English (an AI revision and a manual edit that fills in
  the India Post tracking report, versions 1 to 3) and in Marathi (version 1);
- **an illustrative history**, outside production and unless `--no-history` is given: the seeded records are
  moved to deterministic working days of the last seven weeks (cases, documents, analyses, questions, drafts,
  versions, jobs and the demo provider's usage rows; the audit log keeps its real times and the invitation its
  real 72-hour expiry), the users get plausible last sign-ins, and with the demo provider the seed adds AI usage
  rows for three weeks of work on the sample case. Those rows carry Claude token counts priced with
  `ai/pricing.py` (about USD 20-30 over three weeks) and the model label `claude-opus-5-5 (illustrative)`
  (databases seeded before 2026-10-21 store the Hungarian `(illusztratív)`; the usage report shows the label in the
  UI language either way). The Indian firm gets the same kind of rows for eight working days (about USD 16 of its
  USD 30 budget). They are demo figures for the usage report and the dashboard; no API call is made.

| Account | Firm role | Name |
|---|---|---|
| `admin@kovacs-tarsai.example` | admin | Dr. Kovács Anna |
| `lawyer@kovacs-tarsai.example` | lawyer | Dr. Szabó Péter |
| `assistant@kovacs-tarsai.example` | assistant | Nagy Eszter |
| `toth.marton@kovacs-tarsai.example` | lawyer, MFA on (cannot sign in; display only) | Dr. Tóth Márton |
| `admin@horvath-legal.example` | admin (second firm) | Dr. Horváth Gábor |
| `admin@deshpande-advocates.example` | admin (Indian firm, English interface) | Adv. Meera Deshpande |
| `advocate@deshpande-advocates.example` | lawyer (Indian firm, Marathi interface) | Adv. Rohan Patil |
| `clerk@deshpande-advocates.example` | assistant (Indian firm, Hindi interface) | Sunita Jadhav |

The e-mail addresses use the reserved `.example` domain. All accounts share one password, which must pass the
regular password policy:

1. the first line of standard input with `--password-stdin` (like `cli create-admin --password-stdin`);
2. otherwise the value of `VERDICTUM_SEED_PASSWORD`;
3. otherwise, outside production and **only when `VERDICTUM_PUBLIC_URL` is a localhost address** (`localhost`,
   `127.0.0.1`, `::1`), the public demo password `Verdictum-Demo-2026!`. A stack reachable under another name
   needs a password of its own, even in development mode.

**Running it**

```bash
make seed                                               # local development (SQLite by default)
cd backend && .venv/Scripts/python.exe -m verdictum.seed   # the same without make (macOS/Linux: .venv/bin/python)

make stack-seed                                         # Docker stack (local evaluation profile)
docker compose --profile demo run --rm seed             # the same without make
```

- **Local development:** the seed runs the demo firms' background jobs itself, so no worker needs to be running.
  It creates the SQLite tables if they are missing. Without Tesseract ([§9](#9-ocr-tesseract-on-a-developer-machine))
  the seed still completes, but the scanned invoice and the scanned Marathi memo are stored without text (warning
  `ocr_unavailable`). Then
  start the API and the web app ([§4](#4-running-the-app-locally)) and sign in.
- **Docker:** the compose `seed` service (profile `demo`) runs after `migrate`, mounts `samples/` read-only and
  uses the stack's database and document storage. Its image includes Tesseract with the `hun`, `eng`, `hin` and
  `mar` models, so the scanned invoice and the scanned Marathi memo are OCR'd. `VERDICTUM_SEED_PASSWORD` is **not** part of the environment that `docker-compose.yml` passes to the
  containers, and a value in `.env` does not reach them either. To use your own password, pipe it in
  (`docker compose --profile demo run --rm -T seed python -m verdictum.seed --password-stdin < password-file`),
  or export the variable in your shell and hand it over by name, so the value never appears on the command line:
  `docker compose --profile demo run --rm -e VERDICTUM_SEED_PASSWORD seed`.
- **Options:** `--only hu` or `--only in` loads only the Hungarian or the Indian set (default `all`: every set whose
  samples are present; without `samples/in` the Indian set is skipped, and `--only in` is refused); `--skip-ai` loads
  everything except analyses, questions and drafts; `--no-history` keeps the real
  timestamps and adds no illustrative usage; `--password-stdin` reads the password from standard input;
  `--samples-dir PATH` reads the sample files from another folder, with the Indian set in its `in/` subfolder
  (default: `$VERDICTUM_SAMPLES_DIR`, else `<repo>/samples`); `--timeout SECONDS` is the wait per background job (default 600); `--allow-production` is
  described below.
- **Output:** one progress line per step, then the demo accounts and the sign-in URL (`VERDICTUM_PUBLIC_URL`).
  The password is printed only when it is the public default outside production; MFA secrets, invitation links
  and the database URL never are. Exit codes: `0` done or already seeded, `1` failed or found the data of an
  interrupted run, `2` refused (environment, configuration, password, samples) before anything was written.

**Safety rules**

- **Production is refused.** The seed treats the environment as production when `VERDICTUM_ENV=production`, and
  also when `VERDICTUM_ENV` is not set at all while the database is not SQLite: `config.py` defaults a missing
  value to development, but a host run pointed at PostgreSQL may be pointed at production. Set
  `VERDICTUM_ENV=development` explicitly to seed a local PostgreSQL database. Note that `docker-compose.yml`
  defaults `VERDICTUM_ENV` to `production`, so the stack must use the local evaluation profile of
  `.env.example`. `--allow-production` overrides the refusal only together with a password of your own
  (`--password-stdin` or `VERDICTUM_SEED_PASSWORD`, never the public one) and only when the configuration passes
  the API's own production checks (master key, HTTPS URLs, secure cookies, PostgreSQL). A production seed never
  adds the illustrative history. Never seed a database that holds client data.
- **No paid API calls, no foreign work.** AI content is generated only when `VERDICTUM_LLM_PROVIDER=demo`. With
  any other provider the seed skips it and says so. The seed runs only the demo firms' background jobs inline;
  jobs of any other firm in the same database are never claimed.
- **Idempotent per set, and honest about interrupted runs.** The last step of each set writes the audit event
  `seed.completed` on its marker firm (`kovacs-tarsai` for the Hungarian set, `deshpande-advocates` for the Indian
  one). A set whose marker firm exists with that event is left alone, so a run with everything in place changes
  nothing and exits 0, and a database seeded before the Indian set existed only gets the Indian firm (add-on mode).
  When a marker firm exists without the event, a previous run was interrupted (failure, timeout, Ctrl+C): the seed
  says so and exits 1 instead of reporting success. If a demo e-mail address (users and the invitations) or the
  slug `horvath-legal` is already taken by other data, it refuses before writing anything, so existing accounts
  are never taken over.
- **Verified samples.** Each sample file is checked against the SHA-256 and size in `samples/manifest.json` (and
  `samples/in/manifest.json`) before the database is opened.
- **No secrets in errors.** A configuration error (for example a malformed `VERDICTUM_MASTER_KEY`) is reported
  with the field name only; settings validation hides input values everywhere. A data validation error shows
  field locations and error types, never the (possibly document-derived) input.
- **Reset.** To load the data again, start from an empty database: `docker compose down -v` (this **deletes all
  data** of the stack), then `up -d` and the seed; locally, delete `backend/data/verdictum.db` and
  `backend/data/storage`. If the seed fails halfway, it says so; reset the same way before running it again.

The tests are in `backend/tests/test_seed.py`: the full demo contract (also of the Indian firm), the illustrative
history and its working days, tenant isolation of the seeded firms through the API (including the MFA account), add-on
mode, `--only`, `--skip-ai`,
`--no-history`, idempotency and interrupted runs, other firms' jobs, the production refusal (including a missing
`VERDICTUM_ENV` with PostgreSQL and the production configuration checks), the localhost rule for the public
password, `--password-stdin`, the password policy, configuration and validation errors without secrets, tampered
sample files and existing accounts.

### 7.2 Testing aid: expire an invitation

`expire-invitation` (since 2026-11-05) makes a pending invitation expire now, so that the invalid-invitation page of
an expired link can be checked in a browser without moving a clock (journey 11 of the browser journeys,
[§8.3](#83-functional-browser-journeys)). It is a testing aid, and the product owner allowed it in every deployment
(answer "19a" of 2026-11-05,
[USER_DECISIONS.md](design/indic/USER_DECISIONS.md#more-browser-journeys-fu-23-2026-11-05)): it does less than an
administrator's *Revoke*, and it is audited.

```bash
cd backend
.venv/Scripts/python.exe -m verdictum.cli expire-invitation --firm-slug horvath-legal --email invitee@horvath-legal.example
.venv/Scripts/python.exe -m verdictum.cli expire-invitation --invitation-id <uuid>   # the id of GET /api/admin/invitations
docker compose exec -T api python -m verdictum.cli expire-invitation --invitation-id <uuid>   # the compose stack
```

- **Selection:** `--invitation-id`, or `--firm-slug` together with `--email` (trimmed and lower-cased); given
  together, all of them must match. Only pending invitations match (not accepted, not revoked, not expired);
  inviting an address again revokes its earlier pending invitation, so a firm and an address normally match one.
- **Effect:** `expires_at` is set to now. The link then shows the invalid-invitation page
  (`GET /api/invitations/{token}` and the accept answer `404 not_found`), and *Admin > Users* no longer lists it.
  The audit row is `invitation.expired` without an actor (shown as "System / unknown"), with
  `{email, role, via: "cli"}`, written in the invitation's firm.
- **Output:** exit code 0 and one line per invitation (`Expired invitation <id> for <email> in firm <slug>
  (expires_at …; testing aid)`); exit code 2 and `error: …` on standard error when nothing matches (also on a
  second run), for an unknown slug, an invalid address or incomplete options. The command never sees the token
  (only its hash is stored), so it can print no link.
- **Tests:** `backend/tests/test_cli_worker.py` and, on PostgreSQL as the RLS-bound application role,
  `backend/tests/test_postgres_rls.py`.

### 7.3 Testing aid: end a sign-in lock

`expire-lock` (since 2026-11-12, [FU-29](follow-ups.md#fu-29-the-second-lockout-and-the-4-hour-cap-in-a-browser))
lets the running sign-in lock of an account end now and keeps its count of consecutive failed sign-ins. Five wrong
passwords lock an account for 15 minutes, and each further wrong password after a lock has run out doubles it, up to
4 hours (`LOCKOUT_BASE`, `LOCKOUT_MAX` and `_lock_duration` in `backend/verdictum/api/auth.py`); while the account is
locked a sign-in is refused without counting. With this command the second lock and the 4-hour cap can be checked in
a browser without waiting 15 minutes or more for each lock to run out (journey 15 of the browser journeys,
[§8.3](#83-functional-browser-journeys)). An administrator's *Unlock sign-in* is different: it also resets the count.
Like `expire-invitation`, it needs a shell on the server and works in every deployment: it never lets anyone sign in
who could not after an *Unlock sign-in*, and the count it keeps makes the next lock longer, not shorter. For
`expire-lock` that is the agent's default of 2026-11-12, taken by analogy with the owner's answer "19a" for
`expire-invitation` (§7.2); the product owner's own answer is pending.

```bash
cd backend
.venv/Scripts/python.exe -m verdictum.cli expire-lock --email lawyer@horvath-legal.example
docker compose exec -T api python -m verdictum.cli expire-lock --email lawyer@horvath-legal.example  # the compose stack
```

- **Selection:** `--email` (required; trimmed and lower-cased), the account's address, which is unique across firms.
- **Effect:** `locked_until` is set to now, as if the lock had run out, and `failed_login_count` stays. The next
  wrong password locks the account again for twice the last lock (`failed_login_count` 6: 30 minutes, 7: 60, 8:
  2 hours, 9 and more: 4 hours); the correct password signs in and resets the count. *Admin > Users* no longer shows
  the *Locked* badge. The audit row is `user.lock_expired` without an actor (shown as "System / unknown"), with
  `{failed_count, via: "cli"}`, written in the user's firm.
- **Output:** exit code 0 and one line (`Ended the sign-in lock of <email> in firm <slug> (locked_until …;
  failed_login_count <n> kept; testing aid)`); exit code 2 and `error: …` on standard error for an unknown or
  invalid address and for an account that is not locked (never locked, unlocked by an administrator, signed in
  since, or its lock has run out), which the command leaves as it is.
- **Tests:** `backend/tests/test_cli_worker.py` and, on PostgreSQL as the RLS-bound application role,
  `backend/tests/test_postgres_rls.py`.

### 7.4 Testing aid: queue the hearing reminders now

`queue-hearing-reminders` (since 2026-11-16,
[FU-45](follow-ups.md#fu-45-a-browser-journey-and-screenshots-of-the-hearing-diary-and-calendar)) claims and queues the
e-mail reminders of the next day's hearings of one India-profile firm now, whatever the hour; with `--morning` (since
2026-11-16, [FU-51](follow-ups.md#fu-51-a-reminder-on-the-morning-of-a-hearing-and-reminder-times-per-firm)) the morning
reminders of today's hearings that have not started yet. The worker's own pass does the same only from the firm's
evening and morning hours (by default `VERDICTUM_HEARING_REMINDER_HOUR`, 18:00 in Kolkata, and
`VERDICTUM_HEARING_MORNING_REMINDER_HOUR`, 08:00) and about every ten minutes
(`backend/verdictum/services/hearing_reminders.py`), so without the command a browser journey would have to wait for the
evening. It is how journey 51 reads the reminder e-mail in a mail catcher ([§8.3](#83-functional-browser-journeys)).
Like the other testing aids it needs a shell on the server and works in every deployment: it sends the reminders that
the evening's pass would send, only earlier, and never a second time (a claimed hearing is not queued again). That is
the agent's default of 2026-11-16, taken by analogy with the owner's answer "19a" (§7.2); the product owner's own answer
is pending.

```bash
cd backend
.venv/Scripts/python.exe -m verdictum.cli queue-hearing-reminders --firm-slug deshpande-advocates
# the compose stack:
docker compose exec -T api python -m verdictum.cli queue-hearing-reminders --firm-slug deshpande-advocates
# the morning reminders of today's hearings:
docker compose exec -T api python -m verdictum.cli queue-hearing-reminders --firm-slug deshpande-advocates --morning
```

- **Selection:** `--firm-slug` (required; trimmed and lower-cased), the firm's slug.
- **Effect:** the hearings of tomorrow (in the firm's timezone) in its open cases that no pass has claimed yet are
  claimed (`reminder_queued_at`), and one `hearing.reminder` job is queued per active member who has the case in their
  own calendar ([FU-50](follow-ups.md#fu-50-each-user-keeps-their-own-calendar-of-hearings)) and has not switched the
  reminders off ([FU-46](follow-ups.md#fu-46-let-each-user-choose-whether-and-when-they-get-hearing-reminders)); the
  worker then sends the e-mails. With `--morning`: today's hearings that have not started yet (no time, or a time still
  ahead) and no morning claim (`morning_reminder_queued_at`), for the members who have not switched the morning
  reminder off. No audit row (the worker's pass writes none either); the log line `hearing_reminder.queued` carries
  `via: "cli"` and the `reminder`.
- **Output:** exit code 0 and one line (`Queued the reminders of <n> hearing(s) on <day> in firm <slug> (the worker
  sends them; testing aid)`, with `--morning` `Queued the morning reminders of …`, `<n>` 0 when there was nothing left
  to claim); exit code 2 and `error: …` on standard error for an unknown firm, a firm whose legal profile keeps no
  hearing diary, while e-mail (`VERDICTUM_SMTP_HOST`) or the reminders (`VERDICTUM_HEARING_REMINDERS_ENABLED`) are
  off, and with `--morning` while the firm has switched the morning reminder off.
- **Tests:** `backend/tests/test_hearing_reminders.py` (`test_the_cli_testing_aid_…`).

## 8. Trying it with the sample case

`samples/` contains five fictional Hungarian case documents (a construction-contract payment dispute), a
`manifest.json` and a bilingual `samples/README.md`. They drive the demo fixtures and several backend tests. The
demo seed ([§7.1](#71-demo-data)) loads this case ready-made; to walk through it by hand:

1. Create a case (any title; the suggested taxonomy is in `samples/README.md`).
2. Upload the files **in the order of `upload_order` in `samples/manifest.json`** (01 … 05), so that the
   document references `D1`…`D5` are stable, as `samples/README.md` recommends.
3. Wait until every document shows as processed (the worker must be running). The scanned invoice
   `03_vegszamla_szkennelt.pdf` has no text layer: it needs Tesseract ([§9](#9-ocr-tesseract-on-a-developer-machine)).
4. Run the guided analysis (facts → issues → evidence), ask questions, and create a draft from a template.

All names, companies, identifiers and amounts in `samples/` are fictitious. Never use real client documents
in a development environment.

`samples/in/` holds a second fictional case, an Indian cheque-dishonour matter with documents in English, Hindi and
Marathi (one of them a scanned Marathi page), and `samples/ocr-smoke/` holds Hindi and Marathi OCR proof pages with
ground truth ([samples/in/README.md](../samples/in/README.md)). The demo seed ([§7.1](#71-demo-data)) loads
`samples/in` as the Indian demo firm's sample case. Their checks need the sample tooling, which is not in the backend
virtualenv:
`python -m pip install -r samples/source/requirements.txt` in a separate virtualenv (`python -m venv samples/.venv`;
the commands of [§8.1](#81-regenerating-the-indian-samples) use that path), then
`VERDICTUM_SAMPLES_STRICT=1 python -m pytest samples/source/tests` and `python samples/source/verify_samples.py --set
in` (or `--set ocr-smoke`; the default `hu` checks the Hungarian set). Without the tooling the tests skip and the run
passes without checking anything; `VERDICTUM_SAMPLES_STRICT=1` turns that into an error.

### 8.1 Regenerating the Indian samples

`samples/source/in/build_in.py` regenerates the Indian set (`samples/in/`), the OCR proof pages
(`samples/ocr-smoke/`), the memo's OCR ground truth and the fragmented-layer test fixture
(`backend/tests/fixtures/ingestion/deva/`). It is a manual Windows step; CI only checks the committed bytes.

- **Tools:** the sample-tooling virtualenv above, Google Chrome (the pages are printed by headless Chrome, which
  shapes Devanagari with HarfBuzz) and the two font files of Noto Serif Devanagari v2.006 (SIL Open Font License
  1.1). The script checks the fonts against pinned SHA-256 values and embeds them; it installs nothing system-wide
  and stops if a proprietary Devanagari font such as Nirmala UI ends up in a PDF.
- **Ground truth** is written from the NFC source strings that were rendered, never from a PDF text layer:
  PDFium splits Chrome-printed Devanagari words and sometimes repeats a syllable.
- **Commands** (PowerShell, from the repository root; details in [samples/in/README.md](../samples/in/README.md)):

  ```powershell
  samples/.venv/Scripts/python samples/source/in/build_in.py --chrome "C:\Program Files\Google\Chrome\Application\chrome.exe" `
      --devanagari-font-dir <folder with NotoSerifDevanagari-Regular.ttf and -Bold.ttf>
  samples/.venv/Scripts/python samples/source/verify_samples.py --set in
  samples/.venv/Scripts/python samples/source/verify_samples.py --set ocr-smoke
  samples/.venv/Scripts/python -m pytest samples/source/tests -q
  ```

- **Afterwards:** the script writes `samples/ocr-smoke/manifest.json` in its phase-1 form (`max_cer` null, no token
  enforced). Put the measured gates back, after measuring again in the api image if the proof pages changed
  ([Testing §3.3](testing.md#33-real-tesseract-tests-and-the-ocr-proof)); `backend/tests/test_ocr_selftest.py` and
  `samples/source/tests/test_samples_in.py` fail until then. The demo fixtures
  `backend/verdictum/ai/demo/fixtures/in_sample_case_*.json` quote the documents verbatim, and the seed checks
  every file against the SHA-256 in `samples/in/manifest.json`, so commit the refreshed manifests with the files. A
  different Chrome version can shift line breaks.

### 8.2 Screenshots of the demo firms

`frontend/e2e/` captures the documentation screenshots with Playwright against a running stack with the demo seed
([frontend/e2e/README.md](../frontend/e2e/README.md)). `E2E_FIRM` picks the demo firm:

- `hu` (default): Kovács & Társai, time zone Europe/Budapest, `e2e/screenshots.spec.ts`, interface languages `en`
  and `hu`;
- `in`: Deshpande & Associates, Advocates, time zone Asia/Kolkata, `e2e/screenshots-in.spec.ts`, interface
  languages `en`, `hi` and `mr`, written to `docs/images/screenshots-in/<language>/`.

The npm scripts set the firm themselves (`npm run screenshots:in`, `screenshots:in:hi` and `screenshots:in:mr` pass
`--firm in`), so set `E2E_FIRM` only when you call Playwright directly. `E2E_LANG` picks the interface language,
`E2E_BASE_URL` the stack (default `http://localhost:5173`) and `E2E_PASSWORD` the demo password; the Hungarian set
is overwritten only with `E2E_OVERWRITE_HU_SET=1`. The screenshot specs are the Playwright project `screenshots`,
which runs only when selected (`--project=screenshots`; the npm scripts do it), so `npm run e2e` never writes
screenshots.

### 8.3 Functional browser journeys

`frontend/e2e/functional/` holds 51 Playwright journeys (53 tests, the two phone journeys at two sizes) that carry out
the workflows in Chromium against a running stack: the ten core workflows of 2026-11-04 (sign-in with two-step
verification, upload until processed, search, the facts step, Q&A, drafting and the Word download, the account
switcher, the "AI budget used up" screens, an admin page refused, the language switch) and since 2026-11-05 accounts
and sign-in (11 to 19), administration (20 to 29), cases, documents, analysis and drafting (30 to 38), and the India
profile, the Hindi and Marathi interface, phone width and accessibility (40 to 48, and since 2026-11-12 49, AI
output on a Hindi case, and 50, the firm's AI vision switch; since 2026-11-16 51, the hearing diary; since 2026-12-11
52, a Marathi scan with spread ink whose व is read as व) ([Testing
§6.1](testing.md#61-functional-browser-journeys-playwright), [ADR
0018](adr/0018-functional-end-to-end-tests-with-playwright.md)).

```bash
cd frontend
npx playwright install chromium        # once per machine (firefox webkit too for e2e:browsers)
npm run e2e                            # = npm run e2e:functional; target http://localhost:5173
npm run e2e -- --grep "05 Q&A"         # one journey, by its number and title
E2E_BASE_URL=http://localhost:8080 npm run e2e   # the compose stack behind Caddy
npm run e2e:browsers                   # Chromium, Firefox and WebKit, by hand only
```

They need the stack of [§4](#4-running-the-app-locally) with the demo provider, a worker
(`VERDICTUM_WORKER_EMBEDDED=true` or `make dev-worker`), the demo seed with its three demo firms, and an API started
with `VERDICTUM_RATE_LIMIT_ENABLED=false`: every journey that changes an account invites a fresh user, more than the
invitation limits per IP allow (the product owner's answer "6b"; with `SHARE_ACCOUNT_USER = true` in
`functional/support-g1.ts` one run per 15 minutes fits a stack with the limits on). Never switch the limits off on a
shared or production stack. They run in English against the Hungarian demo firm (leave `E2E_LANG` and `E2E_FIRM`
unset) and sign in to the Indian demo firm's accounts by name. Journey 11 also checks an expired invitation link, and
journey 15 the doubled sign-in lock up to its 4-hour cap, when `E2E_CLI` holds the command that runs the stack's CLI
([§7.2](#72-testing-aid-expire-an-invitation), [§7.3](#73-testing-aid-end-a-sign-in-lock)): for the compose stack
`docker compose -p <project> --env-file <file> exec -T api python -m verdictum.cli`, for a local stack a script that
runs `.venv/Scripts/python -m verdictum.cli "$@"` from `backend/`; unset, those steps are skipped with an
annotation. Journey 38 also reads the batch-draft e-mails of its drafts when `E2E_MAIL_API` holds the address of a
mail catcher that receives the stack's e-mail (since 2026-11-12,
[FU-27](follow-ups.md#fu-27-check-the-batch-draft-e-mail-in-a-mail-catcher)); unset, that step is skipped with an
annotation. A test stack only, never production (the catcher shows every message to whoever reaches its port):

```bash
# the compose stack: VERDICTUM_SMTP_HOST=mailpit, VERDICTUM_SMTP_PORT=1025, VERDICTUM_SMTP_SECURITY=none and a
# VERDICTUM_SMTP_FROM in .env (commented lines of .env.example), then
docker compose --profile mail up -d     # the stack and the mailpit service (web page and API on 127.0.0.1:8025)
# a local stack: one Mailpit container (the image and digest of the mailpit service in docker-compose.yml), and the
# API started with VERDICTUM_SMTP_HOST=127.0.0.1 VERDICTUM_SMTP_PORT=1025 VERDICTUM_SMTP_SECURITY=none
# VERDICTUM_SMTP_FROM="Verdictum <noreply@verdictum.test>"
docker run -d --name verdictum-e2e-mailpit -p 127.0.0.1:1025:1025 -p 127.0.0.1:8025:8025 \
  axllent/mailpit:v1.32.0@sha256:0790692be935ea4420d085694f7985b1f692ca6a8771ab0e0bd8ba75ac180498
cd frontend && E2E_MAIL_API=http://127.0.0.1:8025 npm run e2e -- --grep "38 batch"
```

Journey 50 switches the Indian demo firm's *AI vision for low-confidence scans* and uploads proof scans only on a stack
whose API (and worker) runs with `VERDICTUM_OCR_VISION_FALLBACK=true`: the demo provider then simulates AI vision
with a fixed demo text per language, sends no image anywhere and records each reading at $0 (since 2026-11-12,
[FU-30](follow-ups.md#fu-30-the-firms-ai-vision-switch-on-a-test-stack)). Off (the default and CI), the journey checks
the read-only switch and skips the rest with an annotation. With the switch on, the scans of firm A (its own switch is
on in the seed) are read by the simulated vision too where Tesseract is missing, the demo seed's scanned invoice
included, and journeys 02 and 40 take their AI vision branch where it applies:

```bash
# the journeys' API (rate limits off, the embedded worker) with AI vision on
VERDICTUM_OCR_VISION_FALLBACK=true VERDICTUM_RATE_LIMIT_ENABLED=false VERDICTUM_WORKER_EMBEDDED=true make dev-api
cd frontend && npm run e2e -- --grep "50 AI vision"
```

They **change data**: run them against a freshly seeded stack of their own, never against the one you capture
screenshots from, and reseed a fresh database before the next screenshot run. Run one at a time per stack: journeys
change firm-wide settings and users' languages for a while. Two runs from one checkout at the same time need an
`--output` folder each, because a run empties its output folder when it starts. They are re-runnable on a used stack
(unique names per run, clean-up in `finally` or through `deferCleanup`, which the spec file's `afterEach` runs after a
failure or a timeout too). Without Tesseract the scan journeys 02 and 40 check the "Text recognition unavailable"
branch, with it the recognised text, and where AI vision reads the scan its (simulated) text. Details, the data
policy, the defaults the owner can change and how to write a journey:
[frontend/e2e/README.md](../frontend/e2e/README.md#functional-journeys). In CI they run in Chromium in the
workflow *Browser journeys* (`.github/workflows/browser-journeys.yml`): weekly and by hand since 2026-11-05
([FU-24](follow-ups.md#fu-24-run-the-functional-playwright-suite-in-ci)), and on every pull request that changes code
(outside `docs/` and top-level `*.md` files) since 2026-11-17, the owner's rule of 2026-11-17
([USER_DECISIONS.md](design/indic/USER_DECISIONS.md)). The same rule applies to every change:

- **A new feature** ships with unit tests (pytest for the backend, Vitest for the frontend) and a functional journey,
  or a step in an existing one, that drives it in the browser. A feature without a screen of its own (a worker job,
  an e-mail, a CLI testing aid) gets a journey step that checks its visible effect: an e-mail in the Mailpit catcher,
  a page that shows the result, an audit entry.
- **Every code change** runs the affected unit tests and the full functional journeys on a freshly seeded stack of
  its own before its push; the pull request's CI then runs the journeys again. A branch without a pull request can
  run them in CI with `gh workflow run browser-journeys.yml --ref <branch>`.

### 8.4 Screenshot baselines of key screens

Since 2026-11-12 ([FU-26](follow-ups.md#fu-26-compare-a-few-key-screens-with-screenshot-baselines)) the Playwright
project `visual` compares five screens with baselines committed next to its spec: the sign-in page (light and dark),
the dashboard, the source drawer and the draft editor (`frontend/e2e/visual/key-screens.spec.ts`, baselines in
`key-screens.spec.ts-snapshots/<name>-<platform>.png`; [Testing
§6.2](testing.md#62-screenshot-baselines-of-key-screens-playwright-visual)). It has `default: false`, so `npm run
e2e` does not run it; CI runs it in the workflow *Browser journeys* before the journeys, weekly and by hand (since
2026-11-13, [FU-33](follow-ups.md#fu-33-linux-baselines-of-the-key-screens-and-a-ci-run)) and on every pull request
that changes code (since 2026-11-17).

```bash
cd frontend
npm run e2e:visual                     # compare with the baselines of this platform (by hand)
npm run e2e:visual -- --grep "dashboard"   # one screen
npm run e2e:visual:update              # write new baselines after an intended change; review and commit them
```

It needs the journeys' stack (the demo seed and the demo provider; it also runs with the rate limits on) and changes
data like a journey (a fresh lawyer, deactivated at the end, and a case, deleted): run it on a test stack, not at
the same time as the journeys. A failure leaves the expected, actual and diff images in the output folder. Update the
baselines after an intended change of a covered screen, the seed's content shown on it or the Playwright version, never
to silence an unintended difference. A baseline belongs to one operating system and browser build: the committed
ones are `win32` (Windows) and `linux` (the CI runner, since 2026-11-13). Update both in the same change: the `win32`
ones with `npm run e2e:visual:update` on Windows, the `linux` ones with a run by hand of *Browser journeys* on the
branch, whose artifact `visual-baselines-linux` you review and take over (`gh run download <run-id> -n
visual-baselines-linux -D frontend/e2e/visual/key-screens.spec.ts-snapshots`):

```bash
gh workflow run browser-journeys.yml --ref <branch> -f run=update-linux-baselines
gh workflow run browser-journeys.yml --ref <branch> -f run=screenshots-only   # then check them
```

The masks, the tolerance and when to update:
[frontend/e2e/README.md](../frontend/e2e/README.md#screenshot-baselines-visual).

## 9. OCR (Tesseract) on a developer machine

The ingestion pipeline OCRs image-only PDF pages with Tesseract (`backend/verdictum/services/ingestion/ocr.py`)
through `pytesseract`, which looks for the `tesseract` executable on the `PATH`. The Docker image installs
`tesseract-ocr`, `tesseract-ocr-hun`, `tesseract-ocr-eng` and `tesseract-ocr-mar`, as `hin.traineddata` the
`tessdata_best` `script/Devanagari` model and as `mar_best.traineddata` the `tessdata_best` `mar` model of the Marathi
cross-check (since 2026-12-11, [OB-33](open-bugs.md#ob-33-marathi-ocr-reads-the-letter-va-as-ba-on-photocopied-scans)),
both pinned by commit and SHA-256 ([Deployment §5.9](deployment.md#59-ocr-languages-and-language-packs)); on a developer
machine it is optional.

| Situation | Result |
|---|---|
| Tesseract with `hun` + `eng` (and `hin` + `mar`) data on the `PATH` | Scanned pages are OCRed at 300 DPI with the models of the document's language (`hun+eng`, `eng`, `hin+eng` or `mar+eng`); a mean confidence below the language's threshold adds an `ocr_low_confidence` warning: 60 for Hungarian and English, 83 for Hindi and Marathi ([Testing §3.3](testing.md#33-real-tesseract-tests-and-the-ocr-proof)) |
| Tesseract without the `hin` or `mar` data | Hungarian and English scans are unaffected (each document uses only its own language's models). The worker logs `ocr.language_pack_missing` at start-up. Hindi or Marathi scans are not read with their model: Tesseract 5.3.0 prints `Failed loading language 'mar'` (or `'hin'`) but does not fail; it reads the page with `eng` alone and returns Latin-letter garbage at low confidence (about 40 on the OCR proof pages), so the page is stored as OCR text with the warning `ocr_low_confidence`, or re-read by vision where that is enabled (checked in the api image on 2026-10-26 with a tessdata folder lacking the model). Set `VERDICTUM_OCR_LANGUAGES=hun+eng` to skip them instead (`ocr_language_unavailable`) |
| Tesseract without `mar_best` | Marathi scans are read once with `mar+eng`, without the cross-check that corrects व read as ब; the worker lists `mar_best` in `ocr.language_pack_missing`, and each Marathi document with a scanned page that holds a ब logs `ocr cross-check model unavailable; the cross-check is skipped` once. `VERDICTUM_OCR_CROSS_CHECK=false` turns the check off |
| Tesseract missing, or `VERDICTUM_OCR_ENGINE=none` | Scanned pages keep their (empty) text layer and the document gets an `ocr_unavailable` warning. Text PDFs and DOCX are unaffected |
| `VERDICTUM_OCR_VISION_FALLBACK=true` with a non-demo provider | Pages Tesseract cannot read (or reads with low confidence) are transcribed by Claude vision; this sends page images to the provider |
| `VERDICTUM_OCR_VISION_FALLBACK=true` with the demo provider (since 2026-11-12, [FU-30](follow-ups.md#fu-30-the-firms-ai-vision-switch-on-a-test-stack)) | The same pages, in firms whose own switch is on, get the demo provider's simulated reading: a fixed text per content language marked `[DEMO]` (`backend/verdictum/ai/demo/vision_texts.json`), method `vision`, an `ocr.vision` usage row at $0. No image leaves the process. A test aid for the switch and the vision badge; without Tesseract every scan of such a firm reads this way |

Installing Tesseract with all five models, as in the image:

- **Windows:** the installer from the UB Mannheim build of Tesseract
  (<https://github.com/UB-Mannheim/tesseract/wiki>). In its component list, pick Hindi, Marathi and Hungarian among
  the additional language data; for an existing installation, copy `mar.traineddata` and `hun.traineddata` from
  <https://github.com/tesseract-ocr/tessdata_fast> into its `tessdata` folder. The installer does not add
  Tesseract to the `PATH`: add the installation folder (by default `C:\Program Files\Tesseract-OCR`) yourself and
  open a new terminal.
- **Debian/Ubuntu:** `sudo apt-get install tesseract-ocr tesseract-ocr-hun tesseract-ocr-eng tesseract-ocr-hin
  tesseract-ocr-mar` (the packages of CI; the Docker image leaves out `tesseract-ocr-hin`).
- **macOS:** `brew install tesseract tesseract-lang` (`tesseract-lang` holds every language model).
- **Then, on every system, the Hindi model of the image:** download
  <https://raw.githubusercontent.com/tesseract-ocr/tessdata_best/e12c65a915945e4c28e237a9b52bc4a8f39a0cec/script/Devanagari.traineddata>,
  check that its SHA-256 is `7ffe34c3cf6d512d2713a83c1f7ca580ae19e2e17d2b71c3f70e225652f907ce` (`sha256sum`, or
  `Get-FileHash` in PowerShell) and save it as `hin.traineddata` in the `tessdata` folder, replacing the file
  there. With the `hin` model of the packages, `hi_clean.pdf` reads its cheque number `004512` wrongly, and
  `test_real_tesseract_reads_devanagari_scans[hi_clean]` and `test_real_tesseract_passes_the_self_test` fail
  ([OB-1](open-bugs.md#ob-1-hindi-ocr-proof-page-misreads-the-cheque-number)).
- **And the Marathi cross-check model of the image:** download
  <https://raw.githubusercontent.com/tesseract-ocr/tessdata_best/e12c65a915945e4c28e237a9b52bc4a8f39a0cec/mar.traineddata>,
  check that its SHA-256 is `799405456528ffd688bc8173ea9179c0646120436ac35099dccb175c4c70f652` and save it as
  `mar_best.traineddata` next to the others, keeping `mar.traineddata` as it is. Without it Marathi scans are read
  without the cross-check, and `mr_inkspread.pdf` is skipped by `test_real_tesseract_reads_devanagari_scans` and
  left out of `test_real_tesseract_passes_the_self_test`.

Then `tesseract --list-langs` must list `eng`, `hin`, `hun`, `mar` and `mar_best`. Eight backend tests need a local
Tesseract and are skipped without it; seven of them also need the `mar` model, five of those `hin` too, and
`test_real_tesseract_passes_the_self_test` needs the four models of the allow-list, and `mar_best` to read all four
proof pages ([Testing §3.3](testing.md#33-real-tesseract-tests-and-the-ocr-proof)).

**OCR self-test.** `cd backend && .venv/Scripts/python -m verdictum.ocr_selftest --fixtures ../samples/ocr-smoke`
reads the Hindi and Marathi OCR proof pages exactly as ingestion does and checks them: the four models `hun`, `eng`,
`hin` and `mar` are installed, and `mar_best` while the Marathi cross-check is on (`VERDICTUM_OCR_CROSS_CHECK`, by
default on), every page is read by Tesseract with a numeric confidence, the Hindi and Marathi
pages give at least 200 letters with a Devanagari share of at least 0.6, and each file matches its manifest entry;
the manifest's `max_cer` and `enforce_must_contain` apply only when set (today: gate CER at most 0.03 on both clean
pages and 0.04 on `mr_inkspread`, the tokens of `hi_clean`, `mr_clean` and `mr_inkspread`; `--report-only` ignores
them). It prints one
JSON line per page (CER, confidence, time) and exits 1 on a failed gate. It needs no database, no `.env` and no
network, and exits 1 with `tesseract binary not found` on a machine without Tesseract. `--tessdata-dir DIR` reads the
pages a second time with the models in `DIR` (for example the larger `tessdata_best` models) and prints a comparison.
`make ocr-smoke` builds the api image as `verdictum-indic-verify/api:indic` (whose build fails without one of the five
models), checks the four models of the allow-list and runs the
self-test in a container without network, as CI does; it deletes nothing and prints the commands to remove what it
added.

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
│   │   ├── cli.py               python -m verdictum.cli create-admin (and three testing aids, §7.2 to §7.4)
│   │   ├── seed/                python -m verdictum.seed: fictional demo data (§7.1)
│   │   ├── ocr_selftest.py      python -m verdictum.ocr_selftest: Hindi/Marathi OCR proof (§9)
│   │   ├── languages.py         content languages, legal profiles, OCR models, thresholds, page labels
│   │   ├── text/                Unicode scripts, Devanagari folding and fragmentation, word lists
│   │   ├── legal_content/       Hungarian and India taxonomies, India starter templates
│   │   ├── errors.py            AppError and the JSON error envelope
│   │   ├── logging.py           JSON logging, request ids, redaction of sensitive keys
│   │   ├── api/                 FastAPI routers (auth, cases, documents, analysis, qa, drafts, templates, admin, …) + deps.py
│   │   ├── services/            business logic (cases, ingestion/, search, analysis, qa, drafting, docx_export, admin, usage, audit, storage, …)
│   │   ├── ai/                  provider abstraction, Anthropic/Bedrock provider, demo provider, prompts/, schemas/, verification, context, pricing
│   │   ├── security/            passwords, sessions, CSRF, MFA, crypto, rate limiting, HTTP middleware
│   │   ├── models/              SQLAlchemy models (tenancy, auth, cases, documents, analysis, drafting, ops)
│   │   └── schemas/             Pydantic request/response models
│   ├── alembic/                 migrations (0001_initial: tables, RLS, grants, append-only audit; 0002: languages and legal profile; 0003: prefix search index; 0004: firm AI model settings)
│   ├── tests/                   pytest suite (76 test modules) + factories + fixtures/ + golden/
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
│   │   ├── i18n/                i18next setup, formatters, locales/{en,hu,hi,mr}/<namespace>.json
│   │   └── test/                Vitest setup, fetch mock, render helpers, fixtures
│   ├── e2e/                     Playwright: functional/ journeys, screenshots.spec.ts, screenshots-in.spec.ts,
│   │                            support/ helpers, README
│   ├── Dockerfile               SPA build + Caddy runtime
│   └── vite.config.ts           dev proxy, production CSP meta tag, Vitest config
├── deploy/                      Caddyfile, postgres/init/01-roles.sh, scripts/backup.sh, scripts/test-pg.sh, scripts/smoke_languages.py
├── samples/                     fictional sample cases (Hungarian; Indian in in/), OCR proof pages (ocr-smoke/), generators and tests
├── docs/                        this documentation
├── docker-compose.yml, .env.example, Makefile, .editorconfig, .gitattributes
└── .github/                     CI workflow, Dependabot configuration, Trivy secret-scan allow-list
```

Responsibilities, interfaces and owner tests of each package are described in
[Building blocks](building-blocks.md).

## 11. Coding conventions

### 11.1 General

- **Formatting:** `.editorconfig` (UTF-8, LF, final newline; 4 spaces for Python, 2 for TypeScript/JSON/YAML,
  tabs for the Makefile and Caddyfile). Python line length is 110. Markdown is wrapped at 120 columns (tables and
  long URLs excepted). The frontend has no Prettier: ESLint only, and formatting by hand in the style of the
  surrounding code; never run `npx prettier` (it would reformat every file).
- **English** for code, comments, log messages and API error messages. The UI is English by default with a
  complete Hungarian translation and machine-translated Hindi and Marathi bundles, so every UI string exists in
  all four languages.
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
| Background work | Enqueue with `jobs.enqueue(...)` in the caller's transaction; the payload holds ids only (max 4 KB). Handlers must be idempotent (a stale job is re-queued after 15 minutes), keep the lock fresh in long jobs (`jobs.refresh_lock` between steps; one step that can itself take minutes, such as an AI provider call, inside `with jobs.lock_heartbeat(db, job):`, after a commit) and raise `RetryableJobError` for transient failures, `JobFailure(code)` for permanent ones | `backend/verdictum/jobs.py` |
| Time | Use `verdictum.timeutils.utcnow()` (tests can freeze it); datetimes are timezone-aware UTC | `backend/verdictum/timeutils.py` |
| Prompts | Prompts live in versioned Markdown files with front matter in `backend/verdictum/ai/prompts/`, never inline in code | [Prompts](prompts.md) |
| Document text | Treat uploaded documents and AI output as untrusted data everywhere (prompts, DOCX export, CSV export, logs) | [Security](security.md) |

### 11.3 Frontend (TypeScript/React)

| Topic | Rule | Where |
|---|---|---|
| Types | TypeScript `strict` plus `noUncheckedIndexedAccess`, `noUnusedLocals`, `noUnusedParameters` and more | `frontend/tsconfig.app.json` |
| Lint | ESLint with typescript-eslint, react-hooks and react-refresh. `dangerouslySetInnerHTML`, `innerHTML`/`outerHTML` assignment, `insertAdjacentHTML`, `document.write`, `eval`, `new Function` and `javascript:` URLs fail the lint | `frontend/eslint.config.js` |
| HTTP | All requests go through `src/api/client.ts` (cookies, `X-CSRF-Token` on unsafe methods, `X-Verdictum-User` with the id of the user the tab shows, error normalisation). The one request that cannot use `fetch`, the document upload with progress (`XMLHttpRequest` in `src/api/documents.ts`), takes the same headers from `managedHeaders` and raises the same auth events with `dispatchApiErrorEvents`; follow that pattern for any other. Build paths with the `apiPath` tagged template so ids are percent-encoded. Never set `X-Verdictum-User` yourself: the client manages it, and a request that asks which account is signed in passes `skipUserCheck`. Work that runs on after the user started it as one account (a queued upload) captures `getExpectedUserId()` when it is started and passes it as `expectedUserId`, so it is refused (`409 account_changed`), not done as another account, once the browser has switched. Write the `me` cache with `setMe`, or with `replaceMe` when the signed-in identity changes (`src/api/auth.ts`), so the header changes in the same step | `frontend/src/api/client.ts`, `frontend/src/api/auth.ts`, `frontend/src/api/documents.ts` |
| Errors | Show errors with `ErrorAlert` / `useNotifyError`, which translate the backend error `code` (and show the request id). Never display raw server messages | `frontend/src/components/` |
| Untrusted text | Render document text and AI output as plain React text. Quote highlighting uses string slices (`components/highlight.ts`) | `frontend/src/components/highlight.ts` |
| Authorization | `RoleGate` / `RequireRole` only hide UI; the API is the authority | `frontend/src/auth/`, `frontend/src/components/RoleGate.tsx` |
| Data fetching | TanStack Query; query hooks live next to their feature (e.g. `features/cases/caseQueries.ts`) | `frontend/src/api/queryClient.ts` |
| Pages | Route components are lazy loaded and must keep a **default export** | `frontend/src/router.tsx` |

## 12. Internationalisation (i18n) rules

- English (`en`) is the default and fallback language (`DEFAULT_LANGUAGE` in `frontend/src/i18n/index.ts`);
  Hungarian (`hu`) is a complete translation. The chosen language is remembered on the device under the
  `verdictum.lang` key in `localStorage`. After sign-in the language saved on the account applies
  (`users.locale`; new accounts get `en`, `DEFAULT_LOCALE` in `backend/verdictum/models/tenancy.py`),
  unless the user picked a language on a sign-in page (login, MFA, invitation) in the same tab. That
  choice is kept in `sessionStorage` (`verdictum.lang.sign-in-choice`, `rememberSignInLanguage` in
  `src/i18n/index.ts`) and `AuthProvider` saves it to the account (`PATCH /api/auth/me`) once the
  sign-in is complete instead of replacing it; the invitation page sends it as the new account's
  `locale`.
- The language dropdown (`frontend/src/components/LanguageSwitch.tsx`) takes its choices from
  `src/i18n/languages.ts`: English, Magyar, Hindi and Marathi, all selectable. Hindi and Marathi are machine
  translations awaiting native review and carry an *MT* badge; their bundles are lazy chunks that
  `ensureLanguageLoaded` (`src/i18n/index.ts`) loads before the switch. The backend accepts the same four values
  (`LOCALES` in `models/tenancy.py`, the `Locale` schema type, the `ck_users_locale` constraint widened by
  migration `0002`). Translation rules, glossary and review status: [Translations](translations.md).
- Strings live in `frontend/src/i18n/locales/{en,hu,hi,mr}/<namespace>.json`. The 11 namespaces are `common`,
  `auth`, `errors`, `cases`, `documents`, `analysis`, `qa`, `drafts`, `templates`, `admin` and `account`.
- **Every user-visible string goes through i18n, in all four languages.** `src/i18n/__tests__/parity.test.ts`
  fails when the languages differ in keys, contain empty values, use different `{{placeholders}}`, when a Hindi or
  Marathi string has no Devanagari letter (except the allow-listed keys), or when a required backend error code has
  no translation in the `errors` namespace.
- New backend error codes need an entry in `errors.json` for all four languages.
- Format dates, numbers, money, sizes and waits with the helpers in `frontend/src/i18n/format.ts` (`formatDate`,
  `formatDateTime`, `formatNumber`, `formatUsd`, `usdInputFormat` for USD inputs, `formatBytes`,
  `formatWaitDuration` for a `Retry-After` wait, `useFormatters`). Day fields use `DayInput`
  (`frontend/src/features/admin/DayInput.tsx`), not the browser's date input, whose format follows the browser
  and not the interface language.
- Accessible names of Mantine's own controls (close buttons of dialogs and drawers, the password toggle,
  pagination arrows) come from the theme in the interface language (`localizedTheme` in `frontend/src/theme.ts`,
  applied by `AppMantineProvider`); do not hard-code them in English.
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
8. Frontend: add the call to `frontend/src/api/<feature>.ts` with `apiPath`, translate new error codes in all four
   languages, and add component tests.
9. Document it in [API reference](api.md) and, if it changes a workflow, in [Workflows](workflows.md).

### 13.2 Adding a background job kind

1. Register the handler with `@jobs.register_handler("area.action", on_failure=...)`. The kind must match
   `^[a-z][a-z0-9_.]{0,63}$`.
2. Add the handler's module to `HANDLER_MODULES` in `backend/verdictum/jobs.py` so the worker imports it.
3. Keep the handler idempotent and the payload small (ids only). Mark the domain row as failed in `on_failure`.
4. If administrators should be able to retry it with a domain reset, extend `_DOMAIN_TARGETS` and
   `_plan_domain_reset` in `backend/verdictum/services/admin/jobs.py`.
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
   pages in `RequireRole`). Give it a `PageHeader` (or a `StatusPage`), which also sets the translated browser tab
   title `<page> – Verdictum`; a page without one calls `useDocumentTitle` itself. Pages about one case, document
   or draft use a generic title, never the case name or file name.
2. Feature components and query hooks in `frontend/src/features/<feature>/`.
3. Strings in all four locale files (`en`, `hu`, `hi`, `mr`; the parity test fails otherwise).
4. Tests with `renderWithProviders` / `renderWithRouter` (`frontend/src/test/utils.tsx`) and the fetch mock
   (`frontend/src/test/fetchMock.ts`). Enter text into fields with `enterText` from the same `utils.tsx` (one
   input event); `user.type` re-renders the form once per character and is for tests of the keys themselves
   ([Testing §9](testing.md#9-how-to-run-the-tests)).

### 13.5 Changing a prompt

Follow [Prompts](prompts.md): bump the `version` in the front matter, keep placeholders in sync, and run
`backend/tests/test_ai_prompts.py` plus the tests of the feature that uses the prompt.

### 13.6 Adding or changing a setting

1. Add the field to `Settings` in `backend/verdictum/config.py` (the variable is `VERDICTUM_` plus the field name in
   capitals) with its default and validation, and a test in `backend/tests/test_config.py`.
2. Add it to `.env.example` with a short comment, **and** to the `x-verdictum-env` block of `docker-compose.yml`
   (`VERDICTUM_X: ${VERDICTUM_X:-default}`). Compose passes only the variables listed there; a value that is only
   in `.env` never reaches the containers
   ([OB-4](open-bugs.md#ob-4-verdictum_usd_inr_rate-in-env-does-not-reach-the-docker-stack)).
   `test_compose_passes_every_setting_to_the_containers` in `backend/tests/test_config.py` fails when a field of
   `Settings` is missing there.
3. Add a row to [Deployment §5.1](deployment.md#51-application-settings-settings-prefix-verdictum_) (default,
   compose value, purpose, allowed values) and, for an operator-facing setting, to [Operations](operations.md).

## 14. Before you open a pull request

```bash
make format        # ruff --fix + ruff format (backend)
make lint          # ruff check + format check, ESLint
make typecheck     # mypy --strict, tsc
make test          # backend pytest (SQLite) + frontend Vitest
make security      # bandit, pip-audit, npm audit
make test-pg ARGS="-m postgres"   # if you touched models, migrations, queries or tenant scoping
cd frontend && npm run e2e        # every code change, on a freshly seeded stack of its own (§8.3)
cd frontend && npm run e2e:visual # on Windows, if you touched the look of a key screen (§8.4)
```

Since 2026-11-17 (the owner's rule of 2026-11-17, [USER_DECISIONS.md](design/indic/USER_DECISIONS.md)) every new
feature ships with unit tests (pytest, Vitest) and a functional journey, or a step in an existing one, that drives it
in the browser, and every code change runs the affected unit tests and the full journeys before its push
([§8.3](#83-functional-browser-journeys)).

CI runs the same checks plus (on `main`) the full suite on PostgreSQL, image builds, the Tesseract language packs and
the Devanagari OCR self-test in the api image, Trivy scans and a compose smoke test (see
[Testing §10](testing.md#10-ci-pipeline)). The browser journeys of [§8.3](#83-functional-browser-journeys) and the
screenshot baselines of [§8.4](#84-screenshot-baselines-of-key-screens) run in the workflow *Browser journeys*: on
every pull request that changes code (since 2026-11-17), weekly and by hand.
Commit messages and PR descriptions should say which requirement or document
the change relates to. A pull request opened on the GitHub website starts from the template
[pull_request_template.md](pull_request_template.md): the title with its OB or FU ids, what changed, why, how it was
tested, a checklist of this repository's rules and the local checks. `gh pr create --body` does not fill it in, so a
pull request created from the command line writes the same sections into its body.

### 14.1 Branches, pull requests and merging

- One branch per change, from an up-to-date `main` (`fix/…`, `feature/…`, `docs/…`). Split a large change into
  small stacked pull requests: one branch per pull request, each based on the branch below it, each true and
  tested on its own.
- CI runs on every pull request, stacked ones included. To save GitHub Actions minutes (private repository,
  2,000 free minutes a month; the product owner's choice of 2026-11-02 in
  [USER_DECISIONS.md](design/indic/USER_DECISIONS.md#ci-and-github-actions-minutes-2026-11-02)):
  - A pull request runs `Changes`, `Backend` (the SQLite suite in parallel with pytest-xdist, then the
    PostgreSQL-only tests), `Frontend`, `Sample documents` and `Container images`.
  - A change that touches only `docs/` or top-level `*.md` files runs `Changes` and `Docs check` (the backend
    tests with the marker `docs`, which read `README.md` and `docs/`), about a minute. Give a new backend test
    that reads those files the marker `@pytest.mark.docs`.
  - `Backend (full suite on PostgreSQL)` runs on pushes to `main` and on manual runs, not on pull requests.
  - The functional Playwright journeys have a workflow of their own, `.github/workflows/browser-journeys.yml`
    (*Browser journeys*), in Chromium: on every pull request that changes code (a change outside `docs/` and
    top-level `*.md` files, the same rule as `Changes`; since 2026-11-17, the owner's rule of 2026-11-17 in
    [USER_DECISIONS.md](design/indic/USER_DECISIONS.md)), weekly on Monday on `main` and by hand on any branch; not
    on pushes to `main`, whose pull request ran them on the same code. A docs-only pull request does not run them.
    From 2026-11-05 to 2026-11-17 they ran only weekly, by hand and on a pull request that changed that file (the
    owner's choice of 2026-11-05). The ten journeys of 2026-11-04 took about 5 minutes a run; the 47 of 2026-11-05
    took 15.4 minutes locally on the Docker stack on 2026-11-06, and a CI run 16 minutes, the tests 12 of them; a
    run of the 51 journeys and the five key screens takes about 19 minutes, so each code pull request costs about
    19 Actions minutes more. Since 2026-11-13 it compares the five key screens of the `visual` project with
    their Linux baselines before the journeys, and a run by hand can run the screens only or write new Linux
    baselines (the input `run`; §8.4,
    [FU-33](follow-ups.md#fu-33-linux-baselines-of-the-key-screens-and-a-ci-run)).
  - Push as few times as possible: every push starts a run, and a cancelled run still costs the minutes it used.
    A commit that only records a pull request number (for example in [follow-ups.md](follow-ups.md)) carries
    `[skip ci]` in its message; the run of the commit before it then counts.

  Merge only when every job that ran passed (skipped jobs are expected); there is no branch protection to stop a
  red merge. After the merge, check the full PostgreSQL suite of the `main` run and fix a failure at once.
- Merge with a merge commit (`gh pr merge <n> --merge`), bottom-up. **Before merging an upper stacked pull
  request, retarget it to `main`** (`gh pr edit <n> --base main`); otherwise it merges into the lower branch, not
  into `main` (pull requests #22 and #23 did, and needed the landing pull request #24). The order for a stack:
  merge the lowest pull request, retarget the next one to `main`, then delete the merged branch
  (`git push origin --delete <branch>`; GitHub also retargets on deletion, but do not rely on it), then merge the
  next one. Retargeting does not start CI (`ci.yml` does not listen to the `edited` event), so the upper pull
  request's checks are from its run against the lower branch; if `main` changed in between, push a commit to the
  upper branch (or close and reopen the pull request) so that CI runs against `main` again.
- A push to `main` cancels the earlier `main` runs (`concurrency`), so after several merges check the last `main`
  run.
- Dated test counts (in `README.md`, [Testing](testing.md), [Requirements traceability](requirements-traceability.md)
  NF-13 and [Vision](vision.md)) are updated together, in a commit of their own.

### 14.2 Where to record what you leave for later

A defect you find but do not fix goes to [Open bugs](open-bugs.md) (OB-n); a follow-up feature, improvement or
clean-up to [Follow-ups](follow-ups.md) (FU-n); something not tested to
[Testing §13](testing.md#13-gaps-and-next-steps). The product owner's decisions are recorded verbatim in
[design/indic/USER_DECISIONS.md](design/indic/USER_DECISIONS.md).

### 14.3 Working in a git worktree

- **Backend:** the virtualenv exists only in the main checkout, and its editable install points at the main
  checkout's `backend/`. Run a worktree's backend with the main checkout's Python:
  `cd <worktree>/backend && PYTHONPATH="$PWD" <main>/backend/.venv/Scripts/python -m pytest -q`. pytest run from
  `<worktree>/backend` already imports the worktree's code (`tests/` is a package, so pytest puts `backend/` first
  on `sys.path`); set `PYTHONPATH` anyway, so that any other Python process started from elsewhere (a script,
  `python -c`, a tool run from the repository root) does not fall back to the main checkout's editable install.
  The `make` targets and `deploy/scripts/test-pg.sh` use the checkout's own `backend/.venv` and do not work in a
  worktree; run the PostgreSQL suite from the main checkout with the branch checked out.
- **Frontend:** link `<worktree>/frontend/node_modules` to the main checkout's. Git Bash:
  `cmd //c mklink //J "<worktree>\frontend\node_modules" "<main>\frontend\node_modules"` (note `//J` and the
  quotes: Git Bash turns `/J` into a path and drops unquoted backslashes). PowerShell:
  `New-Item -ItemType Junction -Path <worktree>\frontend\node_modules -Target <main>\frontend\node_modules`.
  Elsewhere: `ln -s`.
- **Before `git worktree remove`, delete only the link.** Git Bash: `rm <worktree>/frontend/node_modules` (no
  `-r`, no trailing slash), or `cmd //c rmdir "<worktree>\frontend\node_modules"`. PowerShell:
  `(Get-Item <worktree>\frontend\node_modules).Delete()`. Git Bash `rmdir` fails on a junction ("Not a
  directory"), and a non-interactive `Remove-Item` stops at its confirmation prompt. Never aim a recursive delete
  at the link (`rm -rf .../node_modules/` with a trailing slash, `Remove-Item -Recurse`): it empties the main
  checkout's `node_modules`.

## 15. Troubleshooting the development setup

| Symptom | Likely cause | Fix |
|---|---|---|
| `make: command not found` (Windows) | GNU make is not part of Git for Windows | Install make ([§1](#1-prerequisites)) or use the plain commands |
| `403 origin_rejected` on login | Page opened via `127.0.0.1` or another port | Open `http://localhost:5173`, or add the origin to `VERDICTUM_ALLOWED_ORIGINS` |
| `Port 5173 is already in use` | Vite uses `strictPort` | Stop the other process; the port is fixed because it is in the default allowed origins |
| Uploaded documents stay "processing" | No worker running | Start `make dev-worker`, or run the API with `VERDICTUM_WORKER_EMBEDDED=true` |
| Scanned PDF has no text, `ocr_unavailable` warning | Tesseract not installed or not on `PATH` | [§9](#9-ocr-tesseract-on-a-developer-machine) |
| A Hindi or Marathi scan holds Latin-letter garbage with `ocr_low_confidence`; the worker logged `ocr.language_pack_missing` | Tesseract lacks the `hin` or `mar` model and read the page with `eng` alone | Install the model ([§9](#9-ocr-tesseract-on-a-developer-machine)), then upload the document again (a processed document is re-processed only when its language is changed); or set `VERDICTUM_OCR_LANGUAGES=hun+eng` so that such scans get `ocr_language_unavailable` instead |
| `no such column: firms.legal_profile` or `firms.ai_model_settings` (or another new column) on SQLite | The development database was created before migration `0002` or `0004` | Delete `backend/data/` or stamp and upgrade it ([§4](#4-running-the-app-locally)) |
| `alembic upgrade` stops with `migration 0002 needs a UTF8 database` | The PostgreSQL database does not use UTF-8 | Recreate it with UTF-8 ([§4](#4-running-the-app-locally)) |
| Cannot create a case | The firm has no active case type or procedural stage | Create them in Admin → Settings |
| The seed prints that the demo data is already loaded, or refuses because demo addresses already exist | The seed never changes existing data | Start from an empty database ([§7.1](#71-demo-data), *Reset*) |
| The seed refuses with `refusing to load demo data into a production environment` | `VERDICTUM_ENV=production` | Expected; seed only development or evaluation databases ([§7.1](#71-demo-data)) |
| The seed refuses because `VERDICTUM_ENV is not set and the database is not SQLite` | A host run against PostgreSQL without `VERDICTUM_ENV` is treated as production | Set `VERDICTUM_ENV=development` explicitly for a local PostgreSQL database |
| The seed refuses: `the public demo password is only used with a localhost VERDICTUM_PUBLIC_URL` | The stack is reachable under another host name | Supply a password of your own (`--password-stdin` or `VERDICTUM_SEED_PASSWORD`) |
| The seed exits 1: `the seed that created it did not finish` | A previous run was interrupted, so the database holds partial demo data | Start from an empty database ([§7.1](#71-demo-data), *Reset*) |
| Warning "Using the PUBLIC development master key" | No `VERDICTUM_MASTER_KEY` set | Expected in development; never store real documents |
| Shell scripts fail with `$'\r': command not found` | Files were checked out with CRLF before `.gitattributes` applied | Delete the affected files and restore them with `git checkout -- <path>`; `.gitattributes` then writes them with LF |
| `ai_misconfigured` errors | `VERDICTUM_LLM_PROVIDER=anthropic` without a valid key | Set `ANTHROPIC_API_KEY`, or go back to `demo` |

More operational symptoms are covered in [Operations](operations.md#12-troubleshooting).

## 16. Not yet implemented

| Item | Current state |
|---|---|
| Functional Playwright E2E tests in other browsers, and for the remaining workflows | Since 2026-11-04 functional journeys in `frontend/e2e/functional/` drive the workflows end to end, 47 of them since 2026-11-05 and 49 since 2026-11-12 ([§8.3](#83-functional-browser-journeys)), next to the screenshot specs `frontend/e2e/screenshots.spec.ts` and `screenshots-in.spec.ts` ([`frontend/e2e/README.md`](../frontend/e2e/README.md)). They run in CI in Chromium, weekly and by hand since 2026-11-05 ([FU-24](follow-ups.md#fu-24-run-the-functional-playwright-suite-in-ci)) and on every pull request that changes code since 2026-11-17 (the owner's rule, [§14.1](#141-branches-pull-requests-and-merging)), about 19 Actions minutes a run; Firefox and WebKit run by hand only, Safari on macOS not at all; five key screens are compared with screenshot baselines by hand (since 2026-11-12) and in the same CI runs, with Linux baselines (since 2026-11-13, [§8.4](#84-screenshot-baselines-of-key-screens)); some workflows have no journey yet: what they still leave out is in [testing.md §13](testing.md#13-gaps-and-next-steps) and follow-up FU-28 |
| E-mail delivery | Invitations are not e-mailed; the administrator copies the one-time link. Outgoing e-mail exists only for the AI budget alerts and the batch-draft e-mail (`backend/verdictum/services/mail.py`, off unless `VERDICTUM_SMTP_HOST` is set). The backend tests never use a real server: `backend/tests/test_budget_alerts.py` replaces `smtplib.SMTP` and `SMTP_SSL` with fakes (`install_fake_smtp`). For a look at the messages, point `VERDICTUM_SMTP_HOST` at a local catcher with `VERDICTUM_SMTP_SECURITY=none`: the `mailpit` service of the compose profile `mail` (a test stack only), whose API journey 38 reads with `E2E_MAIL_API` ([§8.3](#83-functional-browser-journeys)) |
