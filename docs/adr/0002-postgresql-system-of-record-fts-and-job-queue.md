# ADR 0002: PostgreSQL as system of record, full-text search and job queue (no Redis or Celery)

- **Status:** Accepted
- **Date:** 2026-10-17
- **Amended:** 2026-10-20, full-text search per chunk language,
  [ADR 0015](0015-legal-profiles-and-per-document-content-language.md)
  ([amendment](#amendment-2026-10-20-adr-0015)); 2026-10-27, prefix match in the Hungarian and English search
  ([amendment](#amendment-2026-10-27-prefix-match-in-the-hungarian-and-english-search))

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
| Full-text search | `to_tsvector('hungarian', text) @@ websearch_to_tsquery('hungarian', :q)` ranked by `ts_rank` (`backend/verdictum/services/search.py`); expression GIN index `ix_chunks_fts` created by the migration; on SQLite a Python scorer with Hungarian-friendly prefix matching. Amended 2026-10-27 ([amendment](#amendment-2026-10-27-prefix-match-in-the-hungarian-and-english-search)): the PostgreSQL statement also matches by that prefix rule on `to_tsvector('simple', text)` (index `ix_chunks_fts_simple`, migration `0003`), because the Snowball stemmer alone missed inflected forms (`kötbért` for `kötbér`) and phrases across hyphenated words |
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

## Amendment (2026-10-20, ADR 0015)

This section records a later change to the full-text search row of the decision
([ADR 0015](0015-legal-profiles-and-per-document-content-language.md)); the rest of the record is unchanged.
Per-case search now covers Hungarian, English, Hindi and Marathi text.

- Each chunk is searched with the configuration of its language (`chunks.language`,
  `languages.SEARCH_PROFILE_OF`): `hungarian` for `hu` (the statement above, unchanged), `english` for `en`, and for
  Hindi and Marathi (`hi`, `mr`) the `simple` configuration over `translate(text, …)`, which folds Devanagari
  digits, the danda, chandrabindu, the nukta and the nukta letters. The Devanagari `tsquery` is built in code: a
  word matches as the prefix of its light stem, short or all-digit words match exactly, and Hindi and Marathi
  stopwords are skipped.
- Migration `0002` adds two partial GIN expression indexes next to the unchanged `ix_chunks_fts`:
  `ix_chunks_fts_en` (`WHERE language = 'en'`) and `ix_chunks_fts_deva` (`WHERE language IN ('hi', 'mr')`). Their
  expressions match the search statements exactly. Regconfig names, the `translate` arguments and the language
  predicates are SQL constants, never bound parameters. All three indexes are created by the migrations only and
  hidden from autogenerate (`MIGRATION_ONLY_INDEXES` in `backend/alembic/env.py`).
- A case whose ready documents are all Hungarian runs exactly the earlier statement; any other case gets one `OR`
  branch per language profile. On SQLite the Python scorer picks the profile per row.
- Since 2026-10-26 a query with Devanagari digits runs in both digit forms in the `hungarian` and `english`
  branches (`००४५१२` also as `004512`). This is query-side only: no migration, no re-index. A query without
  Devanagari digits is unchanged byte for byte (golden snapshot
  `backend/tests/golden/search_without_devanagari_digits.json`).
- The RLS point under "Harder" applies to all three indexes: per-case search uses the `case_id` index and computes
  the vectors per row, and `translate()` adds CPU on Devanagari rows. A stored `tsvector` column per language is
  the next step if search on large cases gets slow.
- PostgreSQL must use UTF-8: the first statement of migration `0002` stops on any other server encoding, before it
  changes anything ([deployment.md](../deployment.md)).

## Amendment (2026-10-27): prefix match in the Hungarian and English search

This section records a later change to the full-text search row; the amendment above describes the state of
2026-10-20 (with the digit point of 2026-10-26) and stays as written.

- In the `hungarian` and `english` branches PostgreSQL matches a query word by the Snowball stemmer
  (`websearch_to_tsquery`) **or** by the prefix of its stem on `to_tsvector('simple', text)`, the rule the SQLite
  scorer always used (`search.prefix_tsquery`), and ranks a passage by the better `ts_rank`. The UI audit of
  2026-10-27 found that the stemmer alone missed `kötbért` for `kötbér` (stems `kötb` and `kötbér`), the phrase
  `"műszaki átadás"` inside `műszaki átadás-átvételi`, and the later groups of hyphenated numbers (`987654` in
  `01-09-987654`).
- An exclusion applies to the whole query (`(a | b) & !c`, as in the Devanagari branch and on SQLite; before, the
  precedence of `websearch_to_tsquery`, `a | (b & !c)`), and an excluded word excludes a passage by either rule.
- Migration `0003` adds the GIN index `ix_chunks_fts_simple` on `to_tsvector('simple', text)`. It is not partial,
  because the statement of a Hungarian-only case has no language predicate. The RLS point under "Harder" applies to
  it too.
- This supersedes "the statement above, unchanged" and "runs exactly the earlier statement" of the amendment above:
  a case whose ready documents are all Hungarian still runs the Hungarian statement without a language predicate,
  now with the prefix arm; only a query with nothing to include (exclusions or stopwords only) keeps the earlier
  statement. The golden snapshot `search_without_devanagari_digits.json` was regenerated for the new statements;
  the digit point holds as before (a query without Devanagari digits runs only as typed).
- Highlights also mark the words the stemmer matched (`search.snowball_lexemes`, one `ts_lexize` round trip), and
  the search response lists the query words skipped as stopwords (`ignored_words`).

## References

- `backend/verdictum/jobs.py`, `backend/verdictum/worker.py`, `backend/verdictum/services/search.py`,
  `backend/verdictum/security/rate_limit.py`, `backend/alembic/versions/0001_initial.py`
- Tests: `backend/tests/test_jobs.py`, `test_search_service.py`, `test_postgres_rls.py`, `test_migrations.py`
- [data-model.md](../data-model.md), [operations.md](../operations.md)
