# ADR 0013: Single-host Docker Compose deployment behind Caddy

- **Status:** Accepted
- **Date:** 2026-10-17

## Context

Verdictum will typically be operated by a law firm's IT partner or a small hosting provider, often on a single
virtual machine in an EU data centre or on the firm's own server. They need a deployment that:

- starts with one command and a filled-in `.env`;
- gets TLS certificates automatically;
- exposes as little as possible to the network;
- is hardened by default, because nobody will tune container security later;
- can be backed up and restored with documented commands.

High availability is not a v1 requirement: the product is a working-hours tool for lawyers, and a restore from
a recent backup (the operator schedules `deploy/scripts/backup.sh`, for example nightly) is an acceptable
recovery path.

## Decision

Ship a `docker-compose.yml` with five services: the stock `postgres:17-alpine` image plus two images built from
this repository (`backend/Dockerfile` for `migrate`, `api` and `worker`; `frontend/Dockerfile` for `web`):

| Service | Image | Role |
|---|---|---|
| `db` | `postgres:17-alpine` | Database; roles created by `deploy/postgres/init/01-roles.sh` (owner, application, superuser for bootstrap and backups only) |
| `migrate` | backend | `alembic upgrade head` as the schema owner, then exits; API and worker wait for it to complete |
| `api` | backend | `uvicorn verdictum.main:app`, `WEB_CONCURRENCY` processes (`VERDICTUM_API_WORKERS`, default 2) |
| `worker` | backend | `python -m verdictum.worker` |
| `web` | frontend build served by Caddy 2 | TLS, SPA, `/api` reverse proxy |

A one-shot `seed` service exists behind the `demo` profile. It runs `python -m verdictum.seed`, which loads
fictional demo data into an evaluation stack and refuses production mode (status note, 2026-10-19: the module was
added after this decision was recorded; see [deployment.md §9.1](../deployment.md#91-demo-data-evaluation-only)).

**Edge (Caddy, `deploy/Caddyfile`)**

- Automatic HTTPS when `VERDICTUM_SITE_ADDRESS` is a domain; plain HTTP on `localhost` for evaluation (the
  default of both the Caddyfile and `.env.example`, on port 8080).
- Plain-HTTP requests for any other host (direct IP access, spoofed `Host` headers) are aborted; Host validation
  lives at the edge, not in the API.
- Request-body limits: uploads up to `VERDICTUM_PROXY_MAX_UPLOAD` (default 30 MB), other API requests 2 MB.
- The same security headers as the API (CSP, `nosniff`, `frame-ancestors 'none'`, HSTS over HTTPS); `Server` and
  similar headers removed; API responses are never compressed (to avoid BREACH-style attacks).
- Access log in JSON with invitation tokens redacted and the `Cookie`, `Set-Cookie`, CSRF, `Authorization` and
  `Referer` headers removed; edge errors rendered in the API's error envelope (413 as `file_too_large` or
  `payload_too_large`, 502–504 as `503 service_unavailable`).

**Isolation and hardening**

- Only `web` publishes ports, bound to `VERDICTUM_BIND_ADDRESS` (default `127.0.0.1`; `0.0.0.0` with a real
  domain).
- Networks: `data` is internal with no route out (database, API, worker, migrate); `edge` connects Caddy and the
  API; `egress` gives the worker outbound HTTPS. The API reaches the model provider through `edge` for
  synchronous Q&A.
- All five services, the database included: read-only root filesystem, `tmpfs` for `/tmp`, `cap_drop: [ALL]`,
  `no-new-privileges`, memory and PID limits; non-root users (backend uid 10001, Caddy uid 10002, PostgreSQL
  uid 70); log rotation (`json-file`, 5 × 10 MB).
- Required secrets use compose's `${VAR:?message}` syntax, so a missing secret stops `docker compose up` with a
  clear error; the application additionally refuses unsafe production settings at startup.

**Operations**

- Health: `GET /api/health` (liveness, image `HEALTHCHECK`) and `GET /api/ready` (database reachable, used by
  compose before `web` starts).
- Backups: `deploy/scripts/backup.sh` (database dump, blob archive, checksums, optional `age` encryption,
  retention). The master key is stored separately.
- First administrator: `docker compose run --rm api python -m verdictum.cli create-admin --firm-name … --firm-slug …
  --email … --full-name …` (password typed twice, or `--password-stdin`).
- CI builds both images, scans them for CVEs (Trivy) and runs a compose smoke test in production mode behind Caddy.

## Consequences

**Easier**

- Runs on any Linux host with Docker, on premises or in an EU cloud; no orchestrator to learn.
- A secure default posture without operator effort.
- One backend image means API, worker and migrations are always the same version.

**Harder**

- No high availability: a host failure means downtime until the stack is restored elsewhere.
- Scaling is manual (`docker compose up --scale worker=3`, more API processes) and limited to one host while blobs
  live on a local volume.
- Secrets live in a `.env` file on the host; its permissions and the host's security matter.
- The ACME flow with a real public domain was not exercised in the build environment (local TLS, redirects and
  Host refusal were); it should be verified at installation.

## Alternatives considered

- **Kubernetes with Helm.** Gives HA and rolling updates, but is far more than a small firm's IT partner can
  operate. A chart can be derived from the compose file later.
- **A platform-as-a-service** (for example Render, Fly.io or Heroku). Simple operations, but weaker control over
  data location and sub-processors for privileged data.
- **nginx with certbot.** Mature, but more configuration for TLS renewal and headers than Caddy.
- **Traefik.** Viable; Caddy's single readable configuration file was preferred for handover.

## Revisit when

- An availability target beyond "restore from backup" is agreed.
- A hosting partner serves many firms from one platform: move to managed PostgreSQL, object storage for blobs and
  an orchestrator.
- Several hosts are needed: implement an object-storage `StorageBackend` first.

## References

- `docker-compose.yml`, `deploy/Caddyfile`, `deploy/postgres/init/01-roles.sh`, `deploy/scripts/backup.sh`,
  `backend/Dockerfile`, `frontend/Dockerfile`, `.env.example`, `Makefile`, `.github/workflows/ci.yml`
- [deployment.md](../deployment.md), [operations.md](../operations.md), [security.md](../security.md)
