# ADR 0002: PostgreSQL as system of record, full-text search and job queue (no Redis or Celery)

- **Status:** Accepted
- **Date:** 2026-10-17

## Context

Verdictum needs:

- a relational store for firms, users, cases, documents, analysis runs, drafts and audit events, with flexible
  JSON for AI results and draft content;
- **durable background jobs** that are created atomically with the domain row they belong to, survive
  restarts, retry transient failures and recover from crashed workers;
- **per-case search** over Hungarian text;
- **rate limiting** whose counters are shared by every API process (the worker purges expired counters);
- as few stateful services as possible, because a small team (often the firm's IT partner) operates and backs
  them up.

Load is modest: a firm uploads tens to hundreds of documents a day and runs a handful of analysis steps and
drafts per case. Each document produces one ingestion job; each analysis step or draft produces one job.

## Decision

Use **PostgreSQL 16+** (the compose file ships PostgreSQL 17) for all four concerns. SQLite is supported for
development and fast tests through a small number of dialect branches.

| Concern | Implementation |
|---|---|
| System of record | SQLAlchemy 2 typed ORM (`backend/verdictum/models/`), Alembic migrations (`backend/alembic/`); JSON columns become `JSONB` on PostgreSQL (`JSONType` in `backend/verdictum/db.py`) |
| Job queue | `jobs` table (`backend/verdictum/jobs.py`): `enqueue` in the caller's transaction; `claim_next` with `SELECT … FOR UPDATE SKIP LOCKED` (a conditional `UPDATE` on SQLite); retryable errors back off `30 s * 2**attempts` (60 s, then 120 s) up to `max_attempts` (default 3); running jobs locked for more than 15 minutes are re-queued or failed; `on_failure` hooks mark the domain row failed; payloads capped at 4 KB and limited to ids |
| Worker | `backend/verdictum/worker.py` polls every `VERDICTUM_WORKER_POLL_SECONDS` (default 2 s), processes up to 10 due jobs per pass, and runs housekeeping every 10 minutes |
| Full-text search | `to_tsvector('hungarian', text) @@ websearch_to_tsquery('hungarian', :q)` ranked by `ts_rank` (`backend/verdictum/services/search.py`); expression GIN index `ix_chunks_fts` created by the migration; on SQLite a Python scorer with Hungarian-friendly prefix matching |
| Rate limiting | `rate_limit_buckets` with a single atomic `INSERT … ON CONFLICT DO UPDATE … RETURNING` per hit, each in its own short transaction (`backend/verdictum/security/rate_limit.py`) |

## Consequences

**Easier**

- **Transactional enqueue.** The document row, its job and its audit event commit together, so there is never a
  job for a rolled-back document or a document without a job. No outbox pattern is needed.
- One service to secure, monitor, back up and restore; one backup (`deploy/scripts/backup.sh`) captures
  domain data and queue state consistently.
- Row-Level Security, roles and grants apply uniformly ([ADR 0004](0004-tenant-isolation-app-level-and-rls.md)).
- Adding worker replicas is safe: `SKIP LOCKED` hands each job to exactly one worker.
- The admin job monitor and retry (`/api/admin/jobs`) are plain SQL queries.

**Harder**

- Job pickup latency is up to the poll interval (2 s by default) when the queue was idle; there is no push
  notification.
- Queue throughput is bounded by the database. Comfortable for this workload; not designed for thousands of
  jobs per minute.
- Under RLS, PostgreSQL cannot use the GIN index for the application role, because the `@@` operator is not
  marked leakproof. Per-case search uses the `case_id` index instead, which is fast for one case
  (verified in `backend/tests/test_postgres_rls.py`); firm-wide search at scale would need a DBA decision.
- SQLite allows one writer at a time; acceptable for development, never allowed in production
  (`Settings.production_problems`).

## Alternatives considered

- **Celery or RQ with Redis.** Mature, with scheduling and priorities, but another stateful service to secure,
  persist and back up, and a dual-write problem between broker and database. Rejected for v1.
- **A managed cloud queue (SQS, Pub/Sub).** Same dual-write problem plus cloud lock-in; conflicts with
  on-premises installations.
- **Elasticsearch or OpenSearch** for search. A second copy of privileged text with its own tenancy and backup
  story, and a JVM cluster to run, for a per-case search that PostgreSQL serves well.
- **Redis for rate limiting.** Faster, but the volume of rate-limited requests is small and the counters
  belong with the data they protect.
- **`LISTEN/NOTIFY` for instant job pickup.** Not needed at a 2 s poll; it can be added later without changing
  the queue model.

## Revisit when

- Queue age in the job monitor grows despite additional workers, or job volume approaches thousands per
  minute.
- Scheduled jobs, priorities or fan-out become requirements.
- Cross-case or firm-wide search over millions of chunks is required.

## References

- `backend/verdictum/jobs.py`, `backend/verdictum/worker.py`, `backend/verdictum/services/search.py`,
  `backend/verdictum/security/rate_limit.py`, `backend/alembic/versions/0001_initial.py`
- Tests: `backend/tests/test_jobs.py`, `test_search_service.py`, `test_postgres_rls.py`, `test_migrations.py`
- [data-model.md](../data-model.md), [operations.md](../operations.md)
