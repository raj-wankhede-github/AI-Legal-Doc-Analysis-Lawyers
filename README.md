# Verdictum

**Secure, multi-tenant legal document analysis and drafting for Hungarian law firms.**

Verdictum gives each law firm its own isolated workspace. Lawyers upload case documents, including scanned
ones, and get three things back. First, a guided AI analysis: facts, then legal issues, then evidence and gaps.
Second, answers to their questions, each pointing to the page and passage it came from. Third, a first draft
built from the firm's own templates. Lawyers review, edit and revise the draft, then export it as an editable
Word document. The server checks the quote behind every AI statement against the source text. Anything it
cannot verify is flagged for the lawyer instead of being shown as fact. The stack is a Python/FastAPI backend with PostgreSQL, a
React 19 frontend with a Hungarian-first interface, and Claude through a provider abstraction (Claude API, Amazon
Bedrock in an EU region, or an offline demo provider).

> **Status: v0.1.0 showcase build (as of 2026-10-17).** The features below are implemented and covered by
> automated tests. Three important things have **not** been done yet. No live Claude API call was made during
> development: all AI behaviour was exercised through the offline demo provider and fake SDK clients. There has
> been no independent security review or penetration test. The Hungarian legal content has not been reviewed by
> a Hungarian lawyer. Smaller open items (demo seed module, browser end-to-end tests and screenshots, e-mail
> delivery, password reset, malware scanning) are listed under [Status and roadmap](#status-and-roadmap).

| | |
|---|---|
| **API** | 71 HTTP operations under `/api` ([reference](docs/api.md)) |
| **Backend tests** | 1,215 pytest tests in 58 modules: on SQLite 1,179 passed and 36 skipped (environment-gated), 0 failed |
| **Frontend tests** | 493 Vitest tests in 40 files, all passing |
| **Quality gates** | ruff, mypy `--strict`, eslint, `tsc` strict, bandit, pip-audit, npm audit, Trivy (CI) |
| **Languages** | Hungarian user interface (default) and English |
| **Decisions** | 14 Architecture Decision Records ([docs/adr](docs/adr/README.md)) |

---

## Contents

- [What it does](#what-it-does)
- [Requirement coverage](#requirement-coverage)
- [Product tour](#product-tour)
- [Architecture](#architecture)
- [Security highlights](#security-highlights)
- [Testing and quality](#testing-and-quality)
- [Quickstart](#quickstart)
- [Demo (offline) mode](#demo-offline-mode)
- [Using the real Claude API or Amazon Bedrock](#using-the-real-claude-api-or-amazon-bedrock)
- [Repository structure](#repository-structure)
- [Documentation](#documentation)
- [Status and roadmap](#status-and-roadmap)
- [License and third-party software](#license-and-third-party-software)

---

## What it does

```mermaid
flowchart LR
    up["Upload<br/>PDF, DOCX, scans"] --> ing["Validate, encrypt,<br/>extract text, OCR"]
    ing --> idx["Pages and passages<br/>Hungarian search"]
    idx --> an["Guided analysis<br/>facts, issues, evidence"]
    idx --> qa["Questions and answers<br/>with citations"]
    an --> dr["Draft from a<br/>firm template"]
    idx --> dr
    dr --> rev["Lawyer review<br/>edit, AI revision, versions"]
    rev --> docx["Editable Word<br/>export"]
```

| Client need | What Verdictum delivers |
|---|---|
| **A secure, separate workspace for each firm** | Each firm is a tenant. Firm roles are *admin*, *lawyer* and *assistant*; each case also has its own team with the roles *owner*, *editor* and *viewer*. Onboarding is by invitation only. Firm admins manage case teams but **cannot read case content without being a member**. An admin can add themselves to a case, and that is audited. Isolation is enforced in the application and again by PostgreSQL Row-Level Security. |
| **Take in case documents, including scans** | PDF and DOCX upload with strict validation. Text is extracted per page; near-empty pages are OCR'd with Tesseract (`hun+eng`), with an optional Claude vision fallback. Pages carry Hungarian labels (*3. oldal*, "page 3"). Search uses PostgreSQL's `hungarian` full-text configuration. |
| **Extract and organise the case** | Analysis step 1 (*tényállás*, the facts): parties, timeline, amounts, each side's claims, a document overview and open questions. Parties, timeline events, amounts and claims each cite the passages they come from. |
| **Guided AI analysis** | Three steps: facts, then legal issues (legal basis, strength of the client's position, arguments for and against, evidence needed), then evidence and gaps (support per assertion, missing evidence, contradictions). The lawyer can add guidance per run. Each run records its model, prompt version, author and cost. |
| **Answers with source references** | Q&A uses Claude's native citations, resolved to the stored page and passage. A source drawer shows the quoted text in context. Uncited content is flagged. |
| **Drafts from templates** chosen by case type, procedural stage and objective | Firm templates mix AI-written sections with fixed, firm-controlled text. Generation runs section by section, with sources. Missing facts become visible `[[HIÁNYZÓ: …]]` ("missing") markers instead of invented text. Four Hungarian default templates exist as data in `backend/verdictum/services/template_library.py`: a payment demand (*fizetési felszólítás*), a statement of claim (*keresetlevél*), a statement of defence (*ellenkérelem*) and an employment-law opinion. |
| **Iterative lawyer review and revision** | Flagged paragraphs are highlighted and navigable. Manual edits are saved as immutable versions with conflict detection. The AI can revise selected sections based on the lawyer's feedback. Versions can be compared with a word diff. Drafts move through the statuses draft → in review → final. |
| **Editable Word export** | A4 DOCX with an AI-review notice, citation markers and a sources list, Word comments on flagged paragraphs, and missing-data markers in bold red. |
| **Hungarian user interface** | Hungarian is the default and fallback language, with English as the second. Translation keys in the two languages are kept identical by a test. |
| **Cost control** | Every provider call is recorded and priced. Firms can set a monthly AI budget (`402 ai_budget_exceeded` once it is reached). AI requests are limited to 30 per hour per user. Admins get a usage report by purpose, user and case. |
| **Evaluation without an API key** | The offline demo provider runs the whole product deterministically and labels it clearly ([below](#demo-offline-mode)). |

## Requirement coverage

Every client requirement (paraphrased) is traced to code, tests and an honest status in
[docs/requirements-traceability.md](docs/requirements-traceability.md):

| Area | Rows | Done | Partial | Planned |
|---|---:|---:|---:|---:|
| Functional requirements | 32 | 30 | 0 | 2 |
| AI integration | 6 | 4 | 1 | 1 |
| Non-functional requirements | 23 | 15 | 4 | 4 |
| Documentation and handover | 6 | 5 | 1 | 0 |
| **Total** | **67** | **54** | **6** | **7** |

The *Planned* rows are listed under [Status and roadmap](#status-and-roadmap).

## Product tour

**Screenshots have not been captured yet.** `frontend/package.json` already defines `npm run screenshots`, but the
Playwright spec it runs (`frontend/e2e/screenshots.spec.ts`) has not been written. It is on the roadmap, and the
images will be added here once it exists. Until then, [docs/vision.md](docs/vision.md) gives a
screen-by-screen walkthrough of the finished product. It has wireframes drawn from the real React components and
Hungarian UI strings:

| Screen | Walkthrough |
|---|---|
| Sign-in, two-step verification, invitations | [vision.md §8.1](docs/vision.md#81-sign-in-two-step-verification-and-invitations-built) |
| Dashboard and cases | [§8.3](docs/vision.md#83-dashboard-built), [§8.4](docs/vision.md#84-cases-list-and-case-creation-built) |
| Documents and the document viewer | [§8.6](docs/vision.md#86-documents-tab-and-document-viewer-built) |
| Guided analysis | [§8.7](docs/vision.md#87-guided-analysis-facts-legal-issues-evidence-built) |
| Questions and answers with citations | [§8.8](docs/vision.md#88-questions-and-answers-with-citations-and-the-source-drawer-built) |
| Draft editor, revision, versions and diff | [§8.10](docs/vision.md#810-draft-editor-review-flags-manual-editing-ai-revision-versions-and-diff-built) |
| Administration | [§8.13](docs/vision.md#813-administration-built) |

The demo case used throughout is the fictional Hungarian commercial dispute in [`samples/`](samples/README.md).
It has five documents: a contract, handover minutes, a **scanned** final invoice, correspondence and a payment
demand. They contain deliberate evidence gaps and contradictions.

## Architecture

```mermaid
flowchart LR
    user["Lawyer or admin<br/>web browser"]
    subgraph host["Docker host - docker compose"]
        web["web<br/>Caddy 2: TLS, SPA, /api proxy"]
        api["api<br/>FastAPI on uvicorn"]
        worker["worker<br/>ingestion, OCR, analysis, drafting"]
        migrate["migrate<br/>Alembic, one-shot"]
        db[("db: PostgreSQL 17<br/>data, job queue, search, RLS")]
        files[("storage volume<br/>AES-256-GCM encrypted originals")]
    end
    llm["Claude API or<br/>Amazon Bedrock EU"]
    user -->|"HTTPS, session cookie, CSRF header"| web
    web --> api
    api --> db
    worker --> db
    migrate --> db
    api --> files
    worker --> files
    api -->|"Q and A"| llm
    worker -->|"analysis, drafting, vision OCR"| llm
```

The backend is one Python package (`backend/verdictum`) and one container image. That image runs the API, the
background worker and the migrations. In demo mode no request leaves the host: the demo provider runs
in-process. In local development the same code runs without Docker, on SQLite with the Vite dev server.

**Why this architecture fits Verdictum** (full rationale, alternatives and trade-offs in
[docs/architecture.md §10](docs/architecture.md#10-why-this-architecture-fits-verdictum)):

- **Modular monolith, five containers.** A small firm or a small maintaining team can run it. A deploy is one
  `docker compose up`, and there are no internal service APIs to secure
  ([ADR 0001](docs/adr/0001-modular-monolith.md), [ADR 0013](docs/adr/0013-single-host-docker-compose-behind-caddy.md)).
- **PostgreSQL for all structured state.** It holds the system of record, the job queue (`FOR UPDATE SKIP LOCKED`),
  Hungarian full-text search and the rate-limit counters. Only the encrypted original files live outside it, on
  a volume. There is no Redis, Celery or Elasticsearch holding a second copy of privileged text
  ([ADR 0002](docs/adr/0002-postgresql-system-of-record-fts-and-job-queue.md)).
- **Tenant isolation in three independent layers.** Application filters on firm and case membership are the
  first. PostgreSQL RLS with `FORCE` on 13 tenant tables is the second. The third is encryption that binds each
  file to its firm and document
  ([ADR 0004](docs/adr/0004-tenant-isolation-app-level-and-rls.md), [ADR 0008](docs/adr/0008-aes-gcm-encryption-at-rest-hkdf-keys.md)).
- **Grounding is verified, not trusted.** The model must return verbatim quotes. The server checks each quote
  against the cited passage, with guards for numbers and negations, and labels its support. Q&A uses API-native
  citations ([ADR 0005](docs/adr/0005-grounding-structured-outputs-quote-verification-citations.md)).
- **Full context first, no vector database in v1.** A case's passages are sent in full up to the passage budget
  (`VERDICTUM_AI_CONTEXT_TOKEN_BUDGET`, default 150,000 tokens). When a case does not fit, the truncation is
  recorded and shown to the lawyer
  ([ADR 0006](docs/adr/0006-full-context-first-passage-selection.md)).
- **One setting switches the AI provider.** `VERDICTUM_LLM_PROVIDER` selects the Claude API, Amazon Bedrock
  (EU region by default) or the offline demo provider, behind one protocol
  ([ADR 0011](docs/adr/0011-claude-provider-abstraction-bedrock-eu.md), [ADR 0012](docs/adr/0012-offline-demo-provider.md)).
- **Cookie sessions with CSRF protection, not JWTs in the browser.** Revocation is instant, idle timeouts are
  real, and no script-readable credential exists ([ADR 0003](docs/adr/0003-server-side-sessions-and-csrf.md)).
- **Hungarian first throughout.** That covers Tesseract `hun`, Hungarian-aware sentence splitting and search,
  Hungarian negations in quote verification, and a Hungarian UI and DOCX output
  ([ADR 0007](docs/adr/0007-tesseract-ocr-with-vision-fallback.md), [ADR 0009](docs/adr/0009-frontend-react-mantine-tanstack-i18next.md)).

More detail: [architecture.md](docs/architecture.md) (C4 views, sequence diagrams, deployment, risks) ·
[building-blocks.md](docs/building-blocks.md) (modules) · [data-model.md](docs/data-model.md) (ER diagram, RLS) ·
[ai-pipeline.md](docs/ai-pipeline.md) (the AI layer).

## Security highlights

Security was the client's top priority. The full threat model (STRIDE), the control catalogue with the code and
test for each control, the authorization matrix, OWASP LLM Top 10 mapping, GDPR considerations and the known
gaps are in [docs/security.md](docs/security.md). Report vulnerabilities as described in [SECURITY.md](SECURITY.md).

| Area | Top controls |
|---|---|
| **Tenant isolation** | `firm_id` scoping and case-membership checks on every query, with `404` for anything outside the caller's reach. PostgreSQL RLS (`ENABLE` + `FORCE`) on 13 tenant tables. The API and worker connect as a role with `NOBYPASSRLS` and no DDL rights. RLS is tested as the real database roles in `backend/tests/test_postgres_rls.py`. |
| **Sign-in** | Argon2id password hashes; at least 12 characters and a common-password list. After 5 consecutive failures the account is locked for 15 minutes, doubling up to 4 hours, with IP and unknown-account limits. TOTP two-step verification with single-use recovery codes; firms can make MFA mandatory. |
| **Sessions and CSRF** | Opaque 256-bit session tokens, stored only as hashes. The session cookie is `HttpOnly` and `SameSite=Strict`, and `Secure` (mandatory in production). 30-minute idle and 12-hour absolute expiry. A session-bound CSRF token plus an Origin allow-list on unsafe methods. Users can list and revoke their sessions; admins can revoke a user's sessions. |
| **Encryption at rest** | Original files and MFA secrets are encrypted with AES-256-GCM, using purpose-specific keys derived with HKDF-SHA256 from `VERDICTUM_MASTER_KEY`. Key ids support rotation (`VERDICTUM_PREVIOUS_MASTER_KEYS`). Extracted text, analyses and drafts are plain database rows behind RLS, so the database volume and backups should be encrypted by the operator. In production the API refuses to start with the public development key, insecure cookies, `http://` origins or SQLite. |
| **Uploads** | PDF and DOCX only, checked by extension and magic bytes. Encrypted PDFs, macros, remote templates and zip bombs are rejected. Size and page caps (25 MB and 500 pages by default). Downloads are served as attachments with `nosniff`. |
| **LLM safety** | Documents are passed as escaped evidence with request-local references, and the system prompt treats document text as evidence only. The model has no tools. Output must match a JSON schema. Quotes are verified on the server, and unverified statements are flagged in the UI and in the exported Word file. |
| **Web and edge** | Strict CSP (`default-src 'self'`, `frame-ancestors 'none'`), Host validation in Caddy, body limits at the edge and in the app, and error envelopes that leak no internals. |
| **Accountability** | Append-only `audit_events`: database triggers reject `UPDATE`, `DELETE` and `TRUNCATE`. The audit log can be exported as CSV. JSON logs carry request ids and redact invitation tokens; document text never goes into logs or job payloads. |
| **Containers** | Only Caddy publishes ports, bound to `127.0.0.1` unless configured otherwise. The database sits on an internal network with no egress. All containers run non-root with a read-only root filesystem, `cap_drop: ALL` and `no-new-privileges`. |
| **Supply chain** | GitHub Actions pinned to commit SHAs, bandit, pip-audit, `npm audit`, a Trivy image scan and weekly Dependabot updates. |

**Not yet in place:** malware scanning of uploads, e-mail delivery of invitations, a password-reset flow, and an
independent penetration test. Before production use, work through the
[production hardening checklist](docs/security.md#production-hardening-checklist).

## Testing and quality

| Suite | Scope | Result (2026-10-17) |
|---|---|---|
| Backend, `backend/tests/` (58 test modules, 1,215 tests) | API, services, security, ingestion, AI layer (with fake SDK clients and the demo provider), jobs, CLI, DOCX export, migrations | **1,179 passed, 36 skipped, 0 failed** on SQLite. Of the skips, 35 need PostgreSQL (RLS, migration up/down, PostgreSQL full-text search) and 1 needs a local Tesseract binary. |
| Backend on PostgreSQL 17 | The same suite in PostgreSQL mode, plus the `postgres`-marked RLS, role and migration tests | The 41 migration and RLS tests (13 + 28) pass on PostgreSQL 17. The last full local PostgreSQL run of all 1,215 tests gave 1,211 passed, 1 skipped and 3 failed. The 3 failures were PostgreSQL-specific test-data issues (NUL bytes in fixtures, a JSONB key-order assertion); those tests were fixed, and the full suite now passes on PostgreSQL 17 in CI. Run it locally with `make test-pg`. |
| Frontend, `frontend/src/**/__tests__/` | Pages, features, API client, auth guards, i18n parity (Vitest and Testing Library) | **493 tests in 40 files**, all passing |
| Sample documents, `samples/source/tests/` | Fiction markers, extraction facts and OCR ground truth of the five sample files | 39 tests, passing |
| Static and security checks | ruff, mypy `--strict`, eslint, `tsc`, bandit, pip-audit | Clean; bandit has no findings and pip-audit reports no known vulnerabilities |
| Docker stack | Production-mode compose stack with Caddy, PostgreSQL 17 and Tesseract | Verified end to end locally: CLI admin, then sign-in, upload, OCR of the scanned invoice, search and demo analysis. A backup was taken and its database dump restored into a scratch database; restoring the document store has not been drilled yet. |

The CI workflow (`.github/workflows/ci.yml`) has five jobs:

- `backend`: lint, types, security scanners, database roles, `alembic upgrade/check/downgrade/upgrade`, pytest
  on SQLite with coverage, then the PostgreSQL-only tests;
- `backend-postgres`: the full suite on PostgreSQL 17;
- `samples`: the sample-document tests;
- `frontend`: lint, typecheck, tests, build, `npm audit`;
- `docker`: builds both images, scans them with Trivy, and runs a production-mode compose smoke test that checks
  the CSP and other security headers through Caddy.

The results above come from local runs. On GitHub Actions all five CI jobs pass (2026-10-18): `backend`
(reporting 95% backend coverage, statements and branches), `backend-postgres`, `frontend`, `samples` and
`docker` (image builds, Trivy scan, compose smoke test). The first runs there surfaced two issues, both fixed:
day bucketing in the usage report on the runner's SQLite version, and Trivy secret-scan false positives inside
installed third-party Python packages (allow-listed in `.github/trivy-secret.yaml`).

**Gap:** browser end-to-end tests are not written yet. Only `frontend/playwright.config.ts` and
`frontend/e2e/README.md` exist. Details and run commands: [docs/testing.md](docs/testing.md).

```bash
make test          # backend (SQLite) + frontend unit tests
make test-pg       # backend against a throwaway PostgreSQL 17 container (needs Docker)
make lint typecheck security
```

## Quickstart

### Prerequisites

- **Python ≥ 3.12** and **Node.js ≥ 22.12** for local development (the images and CI use Python 3.12 and
  Node 24);
- **Docker** with Compose v2 for the containerised stack;
- optional: **GNU make** (on Windows: `winget install ezwinports.make`; run the targets from Git Bash) and
  **Tesseract** with the `hun` language pack, to OCR scanned PDFs outside Docker. Without Tesseract, scanned pages
  stay empty and the document gets an `ocr_unavailable` warning. The Docker image includes Tesseract.

### Option A: local development (SQLite, demo AI, no Docker)

```bash
# 1. Backend virtualenv and dependencies (Windows Git Bash shown; on macOS/Linux use .venv/bin/python)
cd backend
python -m venv .venv
.venv/Scripts/python.exe -m pip install -e ".[dev]"

# 2. Create a firm and its first administrator (the password is prompted twice, minimum 12 characters)
.venv/Scripts/python.exe -m verdictum.cli create-admin \
    --firm-name "Példa Ügyvédi Iroda" --firm-slug pelda-iroda \
    --email admin@example.com --full-name "Példa Admin"

# 3. API on http://localhost:8000 with the background worker embedded in the same process
VERDICTUM_WORKER_EMBEDDED=true .venv/Scripts/python.exe -m uvicorn verdictum.main:app --reload --port 8000

# 4. In a second terminal: the web app on http://localhost:5173 (proxies /api to :8000)
cd frontend
npm ci
npm run dev
```

With `make`, the equivalents are `make venv install`, then `make dev-api`, `make dev-worker` (the worker as a
separate process) and `make dev-web`. The defaults need no configuration. They are SQLite in
`backend/data/verdictum.db`, files in `backend/data/storage`, the `demo` AI provider, and a **public development
master key**, which the API warns about at startup: never store real documents with it. In development mode the
OpenAPI UI is served at `http://localhost:8000/api/docs`.

`create-admin` also accepts these flags:

- `--mfa-required`: every user of the new firm must set up MFA;
- `--use-existing-firm`: add another admin to an existing firm;
- `--password-stdin`: read the password from the first line of standard input, for automation. The password is
  never accepted as a command-line argument.

### Option B: Docker Compose (PostgreSQL, Caddy, production-like)

```bash
cp .env.example .env
# Replace every CHANGE_ME value. The commands to generate the secrets are at the top of .env.example:
#   openssl rand -base64 32  -> VERDICTUM_MASTER_KEY
#   openssl rand -hex 32     -> POSTGRES_PASSWORD, POSTGRES_OWNER_PASSWORD, POSTGRES_APP_PASSWORD
docker compose up -d --build        # db -> migrate (one-shot) -> api, worker -> web

# Create the firm and its first administrator inside the stack (interactive password prompt)
docker compose run --rm api python -m verdictum.cli create-admin \
    --firm-name "Példa Ügyvédi Iroda" --firm-slug pelda-iroda \
    --email admin@example.com --full-name "Példa Admin"
```

Then open **http://localhost:8080**. Use `localhost`, not `127.0.0.1`: Caddy refuses unknown Host values. The
`.env.example` defaults are a **local evaluation profile**: plain HTTP, bound to `127.0.0.1`, development mode. For
a real server with a domain and automatic TLS, work through the *PRODUCTION CHECKLIST* at the top of
`.env.example` and follow [docs/deployment.md](docs/deployment.md). Useful commands: `make up`, `make logs`,
`make ps`, `make down` (data volumes are kept), and `make backup` (database dump plus the encrypted document store).
`docker compose down -v` **deletes all data**.

### After the first sign-in

1. **Settings** (*Beállítások*): create at least one case type (*ügytípus*) and one procedural stage (*eljárási
   szakasz*). A case cannot be created without them, and `create-admin` does not seed any. Objectives are optional.
2. **Templates** (*Sablonok*): create the firm's drafting templates. The four default Hungarian templates exist as
   data in `backend/verdictum/services/template_library.py`, but no UI button or CLI command installs them yet.
3. **Users** (*Felhasználók*): invite colleagues. Verdictum does not send e-mail; the admin copies the one-time
   invitation link, which is valid for 72 hours.
4. Create a case, upload the five files from `samples/`, and run the guided analysis.

> **Demo data:** `make seed`, `make stack-seed` and the compose `seed` service (profile `demo`) call
> `python -m verdictum.seed`, **which does not exist yet**. These commands fail until the seed module is added
> (see the roadmap). No default or demo accounts exist in the code. The accounts listed in `frontend/e2e/README.md`
> are planned seed data.

More: [docs/development.md](docs/development.md) (developer setup, conventions, adding features) ·
[docs/deployment.md](docs/deployment.md) (every environment variable, TLS, database roles, backup and restore) ·
[docs/operations.md](docs/operations.md) (runbook).

## Demo (offline) mode

`VERDICTUM_LLM_PROVIDER=demo` is the **default**, so the whole product works **without an API key and without
network access**:

- **Deterministic and grounded.** The demo provider receives the same passages the real model would see and
  produces **verbatim quotes** from them. Server-side verification, review flags, citations and the DOCX export
  therefore behave exactly as they would with Claude.
- **Sample case.** When the fictional documents from `samples/` are uploaded (they are recognised by signature
  sentences), the analysis returns hand-written Hungarian results (`backend/verdictum/ai/demo/fixtures/`). The quotes in them are located in the
  actual passages at runtime.
- **Other documents.** Any other documents get conservative heuristic output: dates, amounts and parties; keyword
  outlines marked as preliminary; keyword-overlap Q&A; and pattern-based draft sections. This output is
  deliberately simple.
- **Clearly labelled.** `GET /api/meta` reports `demo_mode: true`, and the UI shows a **DEMÓ MÓD** badge. Its
  tooltip says that the AI responses come from an offline demo provider and the Claude API is not enabled. Usage
  rows record the model `demo-offline` at zero cost.
- **What it cannot show:** real model quality, latency, token usage and cost, prompt-cache behaviour or refusals.
  Those require the evaluation runs listed in the roadmap.

Details: [docs/ai-pipeline.md §15](docs/ai-pipeline.md#15-demo-mode) and
[ADR 0012](docs/adr/0012-offline-demo-provider.md).

## Using the real Claude API or Amazon Bedrock

| Provider | Settings | Notes |
|---|---|---|
| Claude API | `VERDICTUM_LLM_PROVIDER=anthropic`, `ANTHROPIC_API_KEY=…` (or `VERDICTUM_ANTHROPIC_API_KEY`), `VERDICTUM_ANTHROPIC_MODEL` (default `claude-opus-5-5`) | Effort per task: `VERDICTUM_AI_EFFORT_ANALYSIS` / `_DRAFT` (`high`) and `_QA` (`medium`). Prompt caching and the server-side refusal fallback (`VERDICTUM_AI_FALLBACKS`) are used. |
| Amazon Bedrock | `VERDICTUM_LLM_PROVIDER=bedrock`, `VERDICTUM_BEDROCK_REGION` (default `eu-central-1`), standard AWS credentials | An EU data-residency option. `boto3`/`botocore` (the `anthropic[bedrock]` extra) are **not** in the default install or the image, so requests signed with AWS credentials fail until they are added (see [docs/third-party.md §4](docs/third-party.md#4-optional-backend-dependencies)). There is no refusal fallback on Bedrock. This path is tested only with a fake client and **has not been run against AWS**. |
| Vision OCR fallback | `VERDICTUM_OCR_VISION_FALLBACK=true` (off by default) | Sends rendered page images of poorly scanned pages to the configured provider. Never used with `demo`. |

What each provider receives, and how costs are priced and budgeted:
[docs/ai-pipeline.md](docs/ai-pipeline.md), [docs/security.md](docs/security.md#what-leaves-the-host) and
[docs/third-party.md](docs/third-party.md#11-external-services).

## Repository structure

```text
.
├── backend/                      Python 3.12 package "verdictum" (API, worker, CLI) + migrations + tests
│   ├── verdictum/
│   │   ├── api/                  thin FastAPI routers; deps.py = auth, tenancy, case roles, rate limits
│   │   ├── services/             domain logic: cases, ingestion/, search, analysis, qa, templates,
│   │   │                         drafting, docx_export, admin, usage, audit, storage
│   │   ├── ai/                   provider protocol, Claude/Bedrock client, demo/ provider, context selection,
│   │   │                         quote verification, pricing, prompts/ (versioned .md), schemas/
│   │   ├── security/             passwords, sessions, CSRF, MFA, crypto, rate limiting, HTTP middleware
│   │   ├── models/               SQLAlchemy models (19 tables)
│   │   ├── schemas/              Pydantic request/response models
│   │   └── main.py, worker.py, jobs.py, cli.py, config.py, db.py, errors.py, logging.py
│   ├── alembic/                  migration 0001_initial: schema, RLS policies, audit triggers, grants
│   ├── tests/                    pytest suite (58 test modules plus shared helpers and fixtures)
│   ├── Dockerfile                one image for api, worker and migrate (includes Tesseract hun+eng)
│   └── pyproject.toml
├── frontend/                     React 19 + TypeScript SPA (Vite, Mantine, TanStack Query, i18next)
│   ├── src/                      pages/, features/, api/, components/, auth/, i18n/ (hu, en), layout/
│   ├── e2e/                      Playwright instructions (specs not written yet)
│   ├── Dockerfile                SPA build served by Caddy
│   └── package.json
├── deploy/
│   ├── Caddyfile                 TLS, Host validation, security headers, /api proxy, SPA, redacted access log
│   ├── postgres/init/01-roles.sh owner and application roles (NOSUPERUSER, NOBYPASSRLS)
│   └── scripts/                  backup.sh (pg_dump + document store), test-pg.sh
├── samples/                      five fictional Hungarian case documents, manifest.json, generator and checks
├── docs/                         documentation; start at docs/README.md
├── .github/                      CI workflow and Dependabot configuration
├── docker-compose.yml            db, migrate, api, worker, web (+ seed in the "demo" profile)
├── .env.example                  every setting, with a production checklist
├── Makefile                      developer tasks (make help)
└── SECURITY.md                   vulnerability reporting policy
```

## Documentation

The full index, with a reading order for each audience, is [docs/README.md](docs/README.md).

| Audience | Start with |
|---|---|
| **Client / product** | [Vision and product walkthrough](docs/vision.md) · [Requirements traceability](docs/requirements-traceability.md) · [Workflows](docs/workflows.md) · [Glossary](docs/glossary.md) |
| **Developers** | [Development](docs/development.md) · [Architecture](docs/architecture.md) · [Building blocks](docs/building-blocks.md) · [Data model](docs/data-model.md) · [API](docs/api.md) · [AI pipeline](docs/ai-pipeline.md) · [Prompts](docs/prompts.md) · [Testing](docs/testing.md) · [ADRs](docs/adr/README.md) |
| **Operators** | [Deployment](docs/deployment.md) · [Operations runbook](docs/operations.md) · [Third-party components](docs/third-party.md) |
| **Security reviewers** | [Security](docs/security.md) · [SECURITY.md](SECURITY.md) · [Data model: RLS](docs/data-model.md#5-tenant-isolation-and-row-level-security) · [ADR 0004](docs/adr/0004-tenant-isolation-app-level-and-rls.md) · [ADR 0008](docs/adr/0008-aes-gcm-encryption-at-rest-hkdf-keys.md) |

## Status and roadmap

**Done (v0.1.0):**

- **Backend core.** Configuration with refuse-to-start production checks, the PostgreSQL job queue and worker,
  JSON logging and the error envelope.
- **Security and accounts.** Authentication, MFA and sessions; invitations; firm and case roles; the account
  security page.
- **Cases and documents.** Cases and case teams; document upload and ingestion (PDF, DOCX, Tesseract OCR); search.
- **AI features.** Guided analysis (facts, issues, evidence); Q&A with citations; templates, section-based
  drafting, revision, versions and DOCX export.
- **Administration.** Users, invitations, firm settings and taxonomy, usage and costs, the audit log with CSV
  export, the job monitor with retry.
- **Frontend.** All screens, in Hungarian and English.
- **Delivery.** The Alembic migration with PostgreSQL RLS; Dockerfiles, Docker Compose and Caddy; the backup
  script; the CI workflow; Dependabot. The production-mode stack was brought up and exercised end to end locally.
  The automatic certificate (ACME) flow with a real public domain has not been tried yet.

**Next steps** (proposed order; the itemised list is in
[requirements-traceability.md §10](docs/requirements-traceability.md#10-not-yet-implemented-consolidated-list)):

1. **Evaluate with the real Claude API** on representative Hungarian cases, and verify the Bedrock path against
   AWS (EU region).
2. **Demo seed module** (`python -m verdictum.seed`): a demo firm, users, taxonomy, the default templates and the
   sample case. Also an install path for the default templates and taxonomy for new firms.
3. **Playwright end-to-end specs and README screenshots.**
4. **Independent security review and penetration test.**
5. **Malware scanning of uploads**, e.g. ClamAV in the ingestion job.
6. **E-mail delivery of invitations, and a password-reset flow.**
7. **Review of the Hungarian legal content** (templates, prompts, demo fixtures) by a Hungarian lawyer.
8. **Operational hardening.** A hashed Python lock file for reproducible images, egress filtering, monitoring and
   alerting, configurable retention.

The longer-term product roadmap is in [docs/vision.md §9](docs/vision.md#9-v1-this-repository-compared-with-the-full-product).
It covers SSO, large-case retrieval, firm letterhead in DOCX, linked legal sources, streaming answers and
document-management integrations.

## License and third-party software

Verdictum is **proprietary**: `backend/pyproject.toml` declares `Proprietary`, and `frontend/package.json` declares
`UNLICENSED`. No open-source licence is granted. A `LICENSE` file is to be agreed with the client.

**No Python or npm runtime dependency is GPL- or AGPL-licensed.** `pypdfium2` (Apache-2.0 / BSD-3-Clause) was
chosen over the AGPL-licensed PyMuPDF ([ADR 0010](docs/adr/0010-pypdfium2-instead-of-pymupdf.md)). The
copyleft components that do appear are disclosed:

- `psycopg` (LGPL-3.0), used unmodified as a separately installed library;
- MPL-2.0 packages, used only in development and build tooling;
- in the backend image, unmodified Debian libraries installed with Tesseract (some LGPL, and `libgomp` under
  GPL-3+ with the GCC Runtime Library Exception). They are used by the separate `tesseract` process, not linked
  into Verdictum's code.

The Inter font is self-hosted under the SIL Open Font License. Every dependency, with its version, licence, the
system packages in the Docker images and the external services, is listed in
[docs/third-party.md](docs/third-party.md).

"Claude" and "Anthropic" are trademarks of Anthropic; "Amazon Bedrock" and "AWS" are trademarks of Amazon.com, Inc.
or its affiliates. Their use here only describes compatibility.

The sample documents in `samples/` are entirely fictional. Any resemblance to real persons or companies is
coincidental.
