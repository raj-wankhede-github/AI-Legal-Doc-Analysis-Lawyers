# ADR 0004: Tenant isolation in the application plus PostgreSQL Row-Level Security

- **Status:** Accepted
- **Date:** 2026-10-17

## Context

One Verdictum instance can serve several firms. A leak of one firm's case documents to another firm, or of one
case team's documents to a colleague outside that case, would breach professional secrecy. Isolation therefore
must not depend on every developer remembering a `WHERE firm_id = …` clause in every future query.

Two scopes matter:

- **firm** (the tenant): users, cases, templates, taxonomy, usage, audit;
- **case**: only members of a case (roles `viewer` < `editor` < `owner`) see its documents, analyses, answers
  and drafts. This applies to firm administrators too: they see every case's metadata and can manage its
  membership, but they do not read case content without being a member, and only a case owner edits or
  deletes the case.

Some data must be read **before** a tenant is known: the login looks up a user by e-mail, the session cookie is
resolved to a user, an invitation link is resolved by token, and the worker picks the next due job of any firm.

## Decision

Enforce isolation in **three independent layers**.

**1. Application layer** (`backend/verdictum/api/deps.py`)

- `get_auth` resolves the session and scopes the database session to the user's firm (`set_tenant`).
- Every query filters on `firm_id == auth.firm_id`; `get_case_for_user` and `load_case_scoped` add case
  membership and the minimum case role.
- Another firm's object, a missing object and a case without membership all return **404 `not_found`**; a
  member with too low a role gets **403 `forbidden`**. Ids cannot be probed. (A firm admin who is not a member
  still sees the case's metadata, so changing it answers 403 rather than 404.)

**2. Database layer** (`backend/alembic/versions/0001_initial.py`, `backend/verdictum/db.py`)

- `ENABLE` and `FORCE ROW LEVEL SECURITY` on the 13 tenant tables (`taxonomy_items`, `cases`, `case_members`,
  `documents`, `document_pages`, `chunks`, `analysis_runs`, `qa_exchanges`, `templates`, `drafts`,
  `draft_versions`, `ai_usage`, `audit_events`) with policy `tenant_isolation`:
  `USING / WITH CHECK (firm_id = NULLIF(current_setting('app.firm_id', true), '')::uuid)`.
- An SQLAlchemy `after_begin` hook runs `SELECT set_config('app.firm_id', :fid, true)` at the start of every
  transaction of a tenant-scoped session. The setting is transaction-local, so it cannot leak through the
  connection pool.
- Without a tenant, RLS tables return **zero rows and reject writes** (fail closed). `FORCE` applies the
  policies to the table owner too. The API and worker connect as `verdictum_app` (`NOSUPERUSER NOBYPASSRLS`),
  never as the owner or a superuser.
- Six tables are deliberately exempt because they are read before a tenant exists or across tenants by design;
  the application filters them explicitly: `firms`, `users`, `auth_sessions`, `invitations`,
  `rate_limit_buckets` (no `firm_id`), `jobs` (the worker claims due jobs of all firms, then scopes the handler
  session to `job.firm_id`).
- `audit_events` additionally allows inserts without a tenant (pre-authentication events such as failed
  logins); once a tenant is set, writing another firm's audit row is rejected, and rows with a `NULL` firm are
  never readable.

**3. Cryptographic layer** ([ADR 0008](0008-aes-gcm-encryption-at-rest-hkdf-keys.md))

- Original files are encrypted with AES-256-GCM and the additional authenticated data
  `"{firm_id}:{document_id}"`; a blob copied to another document or firm fails to decrypt. Blob paths are
  partitioned by firm and validated against traversal.

## Consequences

**Easier**

- A forgotten filter in new code does not leak data on PostgreSQL; a forgotten `set_tenant` fails closed
  instead of open.
- The isolation claim can be tested as the real roles: `backend/tests/test_postgres_rls.py` creates owner and
  application roles, seeds two firms and checks isolation, fail-closed behaviour, cross-tenant write rejection,
  the owner being bound by `FORCE`, the append-only audit log, pool leakage, and an end-to-end API and worker
  flow on the RLS database.
- Auditors get a simple story: the database itself refuses cross-firm access.

**Harder**

- Every new tenant table needs a policy in a migration and a line in the RLS test; reviewers must check this.
- Code that runs outside a request (worker handlers, CLI, maintenance) must call `set_tenant` before touching
  tenant tables. `jobs.run_job` does this for every handler.
- SQLite has no RLS, so the second layer is only exercised in the PostgreSQL test runs (the CI workflow runs
  them on pushes to `main`/`master` and on pull requests; locally with `make test-pg`).
- The full-text GIN index is not usable under RLS (see [ADR 0002](0002-postgresql-system-of-record-fts-and-job-queue.md)).
- Firm-level isolation is logical, not physical: all firms share one database.

## Alternatives considered

- **Application filters only.** Simplest, but a single missed filter becomes a cross-firm leak. Rejected for
  privileged data.
- **RLS only.** Would make correctness depend on one mechanism and give poor error semantics (empty results
  instead of explicit 404/403 and no case-level roles). Rejected; RLS is the safety net, not the primary
  control.
- **Schema per firm.** Stronger separation, but migrations multiply per tenant, connection pooling and search
  paths get complicated, and it does not express case-level membership. Rejected for v1.
- **Database or instance per firm.** The strongest separation, and already possible operationally: deploy one
  instance per firm. Kept as a deployment option, not a code path.

## Revisit when

- A client contractually requires physical separation: deploy one instance (or one database) per firm; no code
  change is needed because everything is already firm-scoped.
- Cross-firm features are ever requested (for example a shared template marketplace): model them as explicit,
  audited publication, never by relaxing policies.

## References

- `backend/verdictum/api/deps.py`, `backend/verdictum/db.py`, `backend/alembic/versions/0001_initial.py`,
  `deploy/postgres/init/01-roles.sh`, `backend/verdictum/services/storage.py`
- Tests: `backend/tests/test_postgres_rls.py`, `test_deps.py`, `test_documents_api.py`, `test_cases_api.py`
- [security.md](../security.md), [data-model.md](../data-model.md)
