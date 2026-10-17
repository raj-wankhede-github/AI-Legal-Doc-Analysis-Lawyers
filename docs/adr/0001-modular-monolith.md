# ADR 0001: Modular monolith with an API process and a worker process

- **Status:** Accepted
- **Date:** 2026-10-17

## Context

Verdictum has two kinds of work:

- **interactive requests** (login, case lists, search, Q&A, draft edits) that must answer quickly; and
- **slow work** (decrypting and parsing uploads, OCR at 300 DPI, model calls that can take minutes, drafting
  section by section) that must survive restarts and be retried.

The product is built and maintained by a small team within a budget of about 12 weeks, and it will be handed over to
another developer or to the client's IT partner. Domain rules cut across features: the same tenant scoping,
case-role checks, audit rules and AI usage accounting apply to documents, analysis, Q&A and drafting. Several
operations must be atomic across features, for example "create the document row **and** its ingestion job" or
"create the analysis run **and** its job".

## Decision

Build one Python package, `backend/verdictum`, deployed as **one container image** that runs in two process
roles, plus migrations:

| Role | Command | Purpose |
|---|---|---|
| API | `uvicorn verdictum.main:app` | HTTP API under `/api` |
| Worker | `python -m verdictum.worker` | Background jobs (`document.ingest`, `analysis.run`, `draft.generate`, `draft.revise`) |
| Migrate | `alembic upgrade head` | One-shot schema migration |

Inside the package, responsibilities are separated by layer:

| Package | Responsibility | Must not |
|---|---|---|
| `api/` | Routing, request and response schemas, authentication and authorization dependencies, audit of the action | Hold domain logic beyond orchestration |
| `services/` | Domain logic: cases, ingestion pipeline, search, analysis, Q&A, templates, drafting, DOCX export, usage, admin, audit, storage | Define routes or read request data (`audit`, `admin`, `cases` and the ingestion pipeline accept the Starlette request object only to pass IP and user agent to the audit log) |
| `ai/` | Provider protocol and implementations, passage selection, verification, prompts, output schemas, pricing | Import from `api/` or `services/`, or import FastAPI or Starlette (it does neither today; `ai/context.py` reads chunks through `models` and `db`) |
| `security/` | Sessions, CSRF, MFA, passwords, encryption, rate limiting, HTTP hardening middleware | Depend on domain services |
| `models/`, `schemas/` | ORM tables; HTTP schemas | Contain behaviour beyond validation |
| `jobs.py`, `worker.py` | Queue, retries, stale-lock recovery, worker loop | Contain domain logic (handlers live in services) |

Slow work is expressed as **job kinds** registered by the service that owns them
(`jobs.register_handler(kind, on_failure=...)` in `services/ingestion/pipeline.py`, `services/analysis.py` and
`services/drafting.py`), so features stay decoupled even though they share a process and a database. For local development the worker can run inside the API process (`VERDICTUM_WORKER_EMBEDDED=true`).

## Consequences

**Easier**

- One build, one version, one image to scan and deploy. API and worker can never run incompatible code.
- Local transactions instead of distributed ones: a job exists if and only if its domain row commits
  (`jobs.enqueue` adds to the caller's session).
- Shared types and helpers (tenant scoping, audit, usage) are imported, not duplicated or called over the
  network.
- Debugging follows one request id through one codebase; tests run the whole flow in-process.

**Harder**

- Scaling is per process role, not per feature: more workers scale ingestion, analysis and drafting together.
- Module boundaries are kept by convention and review; no import-linter rule enforces them yet.
- A memory-hungry workload (OCR of a 500-page scan) shares a worker with model calls; the worker has its own
  memory limit (2 GB in `docker-compose.yml`) so it cannot starve the API.

## Alternatives considered

- **Microservices** (separate ingestion, AI, drafting and auth services). Rejected: adds service-to-service
  authentication, distributed transactions or outboxes, versioned internal APIs and more containers to secure,
  with no team-structure benefit for a single small team.
- **Serverless functions.** Rejected: poor fit for native binaries (PDFium, Tesseract) and long-running OCR and
  model calls, ties the client to one cloud, and weakens on-premises and EU-residency options.
- **A separate AI service in another language or framework.** Rejected: the AI layer is a few thousand lines of
  Python with strong typing and tests; splitting it would only add a network hop and a deployment.

## Revisit when

- Several teams own different parts of the product and need independent release cycles.
- One workload needs different hardware (for example GPU OCR) or a separate availability target.
- Worker replicas no longer isolate workloads well enough; a first step would be per-kind worker pools
  (filtering `claim_next` by job kind), still inside the monolith.

## References

- `backend/verdictum/main.py`, `backend/verdictum/worker.py`, `backend/verdictum/jobs.py`
- `backend/Dockerfile`, `docker-compose.yml`
- [building-blocks.md](../building-blocks.md), [architecture.md §5](../architecture.md#5-containers-c4-level-2)
- Tests: `backend/tests/test_jobs.py`, `backend/tests/test_cli_worker.py`
