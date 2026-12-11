# Deployment guide

> **Status:** describes the repository as of 2026-10-17 (v0.1.0 showcase build). The Docker Compose stack was
> brought up end to end in production mode on a local machine (migrations, API, worker, Caddy, CLI bootstrap,
> login, upload, OCR, search, demo analysis, a backup, and a restore of the database dump into a scratch
> database). On 2026-10-19 the demo seed ([§9.1](#91-demo-data-evaluation-only)) was run in the local evaluation
> profile on PostgreSQL 17. On 2026-10-27 a local evaluation stack with the Hindi and Marathi OCR models seeded
> both demo sets and passed the language smoke test (`deploy/scripts/smoke_languages.py`, 52 checks). **Not yet
> exercised:** automatic Let's Encrypt certificates on a real public domain, a restore of the document store
> ([§11.3](#113-restoring)), and the Amazon Bedrock provider against a real AWS account. The rationale for the
> single-host design is in [ADR 0013](adr/0013-single-host-docker-compose-behind-caddy.md).

This guide is for the person who installs and runs Verdictum on a server. It covers the Docker Compose
deployment, every environment variable, TLS with Caddy, the database roles and migrations, the choice of AI
provider, bootstrapping the first administrator, scaling, and backup and restore. Day-to-day maintenance
(monitoring, jobs, key rotation, upgrades, troubleshooting) is in [Operations](operations.md); local development
without Docker is in [Development](development.md).

**Contents**

1. [What gets deployed](#1-what-gets-deployed)
2. [Host requirements](#2-host-requirements)
3. [Deployment profiles](#3-deployment-profiles)
4. [Step by step: production deployment](#4-step-by-step-production-deployment)
5. [Environment variable reference](#5-environment-variable-reference)
6. [TLS and the Caddy edge](#6-tls-and-the-caddy-edge)
7. [Database roles and migrations](#7-database-roles-and-migrations)
8. [Choosing the AI provider: Claude API or Amazon Bedrock](#8-choosing-the-ai-provider-claude-api-or-amazon-bedrock)
9. [Bootstrapping the first administrator](#9-bootstrapping-the-first-administrator)
10. [Scaling](#10-scaling)
11. [Backup and restore](#11-backup-and-restore)
12. [Production readiness checklist](#12-production-readiness-checklist)
13. [Known gaps](#13-known-gaps)

---

## 1. What gets deployed

`docker-compose.yml` defines one project (`name: verdictum`) with seven services: five run by default (four
long-running, plus the one-shot `migrate`), built from two images; `seed` exists only in the opt-in `demo` profile,
and the mail catcher `mailpit` (a pinned upstream image) only in the opt-in `mail` profile of test stacks:

```mermaid
flowchart LR
    U["Browser"] -->|"HTTPS 443<br/>or HTTP 8080 locally"| WEB["web<br/>Caddy + SPA"]
    WEB -->|"/api proxy"| API["api<br/>uvicorn FastAPI"]
    API --> DB[("db<br/>PostgreSQL 17")]
    WK["worker<br/>python -m verdictum.worker"] --> DB
    MG["migrate<br/>alembic upgrade head"] --> DB
    API --> ST[("storage volume<br/>encrypted files")]
    WK --> ST
    API -->|"outbound HTTPS<br/>questions and answers"| LLM["Claude API<br/>or Amazon Bedrock"]
    WK -->|"outbound HTTPS<br/>analysis, drafting, OCR fallback"| LLM
    WK -.->|"SMTP, only when configured<br/>AI budget alerts, batch drafts"| MAIL["Mail server<br/>(the firm's or a provider's)"]
```

| Service | Image | Role | Networks | Volumes |
|---|---|---|---|---|
| `db` | `postgres:17-alpine` | System of record, job queue, rate-limit counters, full-text search, Row-Level Security | `data` | `pgdata`, init scripts from `deploy/postgres/init` (read-only) |
| `migrate` | backend image (`${VERDICTUM_IMAGE_PREFIX}/api:${VERDICTUM_IMAGE_TAG}`) | One-shot: `alembic upgrade head` as the schema-owner role, then exits | `data` | – |
| `api` | backend image (built from `backend/Dockerfile`) | HTTP API on port 8000, internal only; converts drafts to PDF with LibreOffice ([§5.11](#511-pdf-export-of-drafts-libreoffice)) | `data`, `edge` | `storage` |
| `worker` | backend image | `python -m verdictum.worker`: ingestion, OCR, analysis, drafting jobs (also the waiting jobs of batch drafting), AI budget alert and batch-draft e-mails ([§5.10](#510-outgoing-e-mail-smtp)), housekeeping | `data`, `egress` | `storage` |
| `web` | web image (built from `frontend/Dockerfile` with `deploy/Caddyfile`) | TLS termination, Host validation, security headers, SPA hosting, `/api` reverse proxy | `edge` | `caddy_data`, `caddy_config` |
| `seed` | backend image, profile `demo` | One-shot, on demand only: `python -m verdictum.seed` loads the fictional demo data ([§9.1](#91-demo-data-evaluation-only)). Refuses production mode | `data` | `storage`, `./samples` (read-only) |
| `mailpit` | `axllent/mailpit:v1.32.0` pinned by digest, profile `mail` | Test stacks only, never production: a mail catcher that keeps every e-mail the worker sends, delivers none, and shows them on its web page and API, published on `127.0.0.1:${VERDICTUM_MAIL_CATCHER_PORT:-8025}` only; SMTP on port 1025 inside the compose network ([§5.10](#510-outgoing-e-mail-smtp)) | `egress` | – (its messages live in a `tmpfs`) |

Start order: `db` healthy → `migrate` completed successfully → `api` and `worker` start → `web` starts once `api`
is healthy on `/api/ready`.

Security properties of the stack (all from `docker-compose.yml`):

- Only `web` publishes ports, bound to `VERDICTUM_BIND_ADDRESS` (default `127.0.0.1`); on a test stack started with
  `--profile mail`, `mailpit` publishes its web page and API on `127.0.0.1` only.
- The `data` network is `internal: true` (no route to the outside); PostgreSQL has no published port.
- `api` and `worker` connect as the least-privilege application role, which is subject to Row-Level Security;
  only `migrate` uses the schema-owner role; the superuser is used only by the postgres bootstrap and backups.
- Every container except `db` uses the shared `x-hardening` block (read-only root filesystem, `cap_drop: [ALL]`,
  `no-new-privileges`, rotated `json-file` logs of 10 MB × 5) and adds its own size-limited `tmpfs` for `/tmp`,
  a memory limit and (all except `seed`) a PID limit. `db` sets the same restrictions individually, runs as
  uid 70 and keeps its socket directory and `/tmp` on `tmpfs`.
- The backend image runs as uid 10001 with the application code owned by root and read-only; the web image runs
  Caddy as uid 10002. The test stacks' mail catcher (`mailpit`, profile `mail`) runs as `nobody` (uid 65534), set in
  `docker-compose.yml` because its upstream image would run as root.

## 2. Host requirements

| Item | Requirement |
|---|---|
| OS | A Linux server with Docker Engine and the Compose v2 plugin (`docker compose`). Docker Desktop works for local evaluation on Windows and macOS |
| Memory | The memory limits of the long-running containers add up to about 4.8 GB (`db` 1 GB, `api` 1.5 GB, `worker` 2 GB, `web` 256 MB); `migrate` (512 MB) runs only briefly. Size the host with headroom above that. Measured in demo mode on 2026-11-06 (Docker Desktop on Windows, the demo seed, then two runs of the 47 browser journeys): about 360 MB in use at rest and at most about 600 MB during the journeys (`api` up to 300 MB, `worker` up to 190 MB while OCR runs, `db` and `web` under 100 MB each); Docker Desktop's virtual machine took about 2.1 GB of the host's memory with the stack running. Since 2026-12-11 a PDF export runs LibreOffice inside `api` (up to four conversions at once with the defaults, [§5.11](#511-pdf-export-of-drafts-libreoffice)); its memory was not part of that measurement |
| Disk | PostgreSQL data (extracted text, chunks, results), the encrypted originals in the `storage` volume, Docker images, and local backups. Measured on 2026-11-06: the images take about 1.25 GB (`api` 649 MB, also used by `worker`, `migrate` and `seed`; `web` 173 MB; `postgres:17-alpine` 424 MB); building them locally leaves about 1.9 GB of build cache (`docker builder prune` frees it); the demo data after two runs of the browser journeys took 67 MB of PostgreSQL data and 2 MB of stored documents. With LibreOffice Writer and its fonts (since 2026-12-11) the `api` image measured 1.06 GB ([§5.11](#511-pdf-export-of-drafts-libreoffice)) |
| Network (production) | A DNS `A`/`AAAA` record for the chosen domain pointing at the host; inbound TCP 80 and 443 (and UDP 443 for HTTP/3) open; outbound HTTPS for certificate issuance and, unless the demo provider is used, for the Claude API or Bedrock |
| Tools for backups | `bash`, `docker` (Compose v2), `tar`, `find`, `sha256sum`; optionally [`age`](https://age-encryption.org) for encrypted backups |

## 3. Deployment profiles

The same compose file serves three purposes. `.env.example` is pre-filled for the first one.

| Profile | Key settings | Open in the browser | Use |
|---|---|---|---|
| **Local evaluation** (the `.env.example` defaults) | `VERDICTUM_ENV=development`, `VERDICTUM_SITE_ADDRESS=http://localhost`, ports 8080/8443 on `127.0.0.1`, origins and public URL `http://localhost:8080`, `VERDICTUM_COOKIE_SECURE=false` | `http://localhost:8080` | Trying the full stack on one machine. Development mode only relaxes the startup checks and serves `/api/docs`; it must never face a network |
| **Local TLS dry run** | `VERDICTUM_ENV=production`, `VERDICTUM_SITE_ADDRESS=localhost` (Caddy's internal CA, browser warning), origins and public URL `https://localhost:8443`, `VERDICTUM_COOKIE_SECURE=true` | `https://localhost:8443` directly (Caddy's automatic redirect assumes the public HTTPS port is 443) | Testing production mode before going live |
| **Production** | `VERDICTUM_ENV=production`, `VERDICTUM_SITE_ADDRESS=your.domain.tld`, `VERDICTUM_BIND_ADDRESS=0.0.0.0`, `VERDICTUM_HTTP_PORT=80`, `VERDICTUM_HTTPS_PORT=443`, origins and public URL `https://your.domain.tld`, `VERDICTUM_COOKIE_SECURE=true` | `https://your.domain.tld` | Real use |

Why development mode for the local profile: in production mode the API refuses to start with `http://` origins
or insecure cookies, so a plain-HTTP local login is only possible in development mode. Note that
`docker-compose.yml` itself defaults `VERDICTUM_ENV` to `production` when the variable is not set at all.

## 4. Step by step: production deployment

1. **Get the code** onto the server (a clone of this repository, or an export of a tagged release).
2. **Create the environment file** and keep it private (`.env` is git-ignored):

   ```bash
   cp .env.example .env
   chmod 600 .env
   ```

3. **Generate secrets** and replace every `CHANGE_ME` value:

   ```bash
   openssl rand -base64 32    # VERDICTUM_MASTER_KEY (base64, decodes to 32 bytes)
   openssl rand -hex 32       # POSTGRES_PASSWORD, POSTGRES_OWNER_PASSWORD, POSTGRES_APP_PASSWORD (one each)
   ```

   Without `openssl`, any Python 3 works:
   `python -c "import secrets,base64;print(base64.b64encode(secrets.token_bytes(32)).decode())"` and
   `python -c "import secrets;print(secrets.token_hex(32))"`. Use hex for the database passwords: they are
   embedded in database URLs. Use a different value for each of the three. The owner and application passwords
   must differ and be at least 16 characters, otherwise `deploy/postgres/init/01-roles.sh` aborts the
   database initialisation.
4. **Work through the PRODUCTION CHECKLIST** at the top of `.env.example`:
   - `VERDICTUM_ENV=production`;
   - `VERDICTUM_SITE_ADDRESS=your.domain.tld`;
   - `VERDICTUM_BIND_ADDRESS=0.0.0.0`, `VERDICTUM_HTTP_PORT=80`, `VERDICTUM_HTTPS_PORT=443`;
   - `VERDICTUM_PUBLIC_URL` and `VERDICTUM_ALLOWED_ORIGINS` = `https://your.domain.tld`;
   - `VERDICTUM_COOKIE_SECURE=true`;
   - fresh random values for every secret; DNS points at the host; ports 80 and 443 open;
   - backups scheduled and the master key stored in a password manager or vault.
5. **Choose the AI provider** ([§8](#8-choosing-the-ai-provider-claude-api-or-amazon-bedrock)). The default
   `VERDICTUM_LLM_PROVIDER=demo` makes no external AI calls.
6. **Build and start:**

   ```bash
   docker compose up -d --build      # or: make up (refuses to run without .env)
   docker compose ps -a              # migrate: exited (0); api, web: healthy; db: healthy; worker: running
   ```

7. **Verify:**

   ```bash
   curl -fsS https://your.domain.tld/api/ready     # {"status":"ok","db":"ok"}
   curl -sSI https://your.domain.tld/ | grep -i -E "strict-transport|content-security"
   ```

8. **Create the firm and its first administrator** ([§9](#9-bootstrapping-the-first-administrator)), sign in,
   enrol MFA, create the taxonomy (at least one case type and one procedural stage) and templates
   ([Workflows §6.1](workflows.md#61-first-time-setup)), and set a monthly AI budget.
9. **Schedule backups** ([§11](#11-backup-and-restore)) and record where the master key is kept.

If the API refuses to start, `docker compose logs api` shows `Refusing to start in production: …` with the list
of problems ([§5.8](#58-startup-checks-production-mode)).

## 5. Environment variable reference

`backend/verdictum/config.py` (`Settings`) is the source of truth for the application settings; everything else
is read by `docker-compose.yml`, the Caddyfile, the PostgreSQL init script, Alembic or the backup script. Values
are set in `.env` next to `docker-compose.yml`. Compose fails fast with a clear message when a required secret
(`:?` in the compose file) is missing.

### 5.1 Application settings (`Settings`, prefix `VERDICTUM_`)

"Default" is the value in `Settings` (used when running from source without compose); "Compose" is what
`docker-compose.yml` passes to `api`, `worker` and `seed` when the variable is not set in `.env`. Note that the
backend image itself (`backend/Dockerfile`) already sets `VERDICTUM_ENV=production`,
`VERDICTUM_STORAGE_DIR=/data/storage`, `VERDICTUM_OCR_ENGINE=tesseract` and `VERDICTUM_OCR_LANGUAGES=hun+eng+hin+mar`,
so a container started from the image without compose is in production mode too.

| Variable | Default | Compose | Purpose | Allowed values / production requirement |
|---|---|---|---|---|
| `VERDICTUM_ENV` | `development` | `production` | Runtime mode | `development`, `test`, `production`. **Must be `production` on a server.** Production enables the startup checks ([§5.8](#58-startup-checks-production-mode)), disables `/api/docs` and `/api/openapi.json`, and never creates tables outside Alembic |
| `VERDICTUM_DATABASE_URL` | `sqlite:///./data/verdictum.db` | `postgresql+psycopg://${POSTGRES_APP_USER}:${POSTGRES_APP_PASSWORD}@db:5432/${POSTGRES_DB}` | Database used by API, worker and CLI | Production refuses SQLite. Compose builds the URL from the PostgreSQL variables ([§5.3](#53-postgresql-bootstrap)) |
| `VERDICTUM_MASTER_KEY` | public development key | **required** | Root key; HKDF-SHA256 derives the purpose keys (`csrf`, `file-encryption`, `mfa-secrets`, `tokens`) | Base64 (standard or URL-safe). Must decode to ≥ 32 bytes and must not be the development key in production. Back it up **separately** from data backups |
| `VERDICTUM_MASTER_KEY_ID` | `1` | `1` | Key id written into every new ciphertext | 1–255. Change it when rotating the key ([Operations](operations.md#8-key-rotation)) |
| `VERDICTUM_PREVIOUS_MASTER_KEYS` | unset | empty | Retired keys, used for decryption only | `id:base64key[,id:base64key…]`. A malformed value blocks start-up in production |
| `VERDICTUM_STORAGE_DIR` | `./data/storage` | `/data/storage` (fixed; `storage` volume) | Root of the encrypted file store | Not configurable through compose |
| `VERDICTUM_ALLOWED_ORIGINS` | `http://localhost:5173,http://localhost:8080` | **required** | Browser origins allowed to send unsafe requests (Origin/Referer check) | Comma separated `scheme://host[:port]`, no path. Must match the address bar exactly. **Production: non-empty, all `https://`** |
| `VERDICTUM_PUBLIC_URL` | `http://localhost:5173` | **required** | Base URL of invitation links, of the links in e-mails and of the calendar subscription links (`/api/calendar/<token>.ics`) | **Production: `https://`** |
| `VERDICTUM_COOKIE_SECURE` | `false` | `true` | `Secure` flag on the session and CSRF cookies; when true the API also sends HSTS | **Production: `true`** |
| `VERDICTUM_SESSION_IDLE_MINUTES` | `30` | `30` | Session idle timeout | 1–1440 |
| `VERDICTUM_SESSION_ABSOLUTE_HOURS` | `12` | `12` | Absolute session lifetime | 1–168 |
| `VERDICTUM_MAX_UPLOAD_MB` | `25` | `25` | Maximum upload size; multipart bodies may be this plus 1 MiB | 1–500. Keep it below `VERDICTUM_PROXY_MAX_UPLOAD` and within the API's 512 MB `/tmp` tmpfs |
| `VERDICTUM_MAX_PAGES` | `500` | `500` | Maximum pages per PDF | 1–10000 |
| `VERDICTUM_MAX_JSON_BODY_BYTES` | `1048576` | `1048576` | Maximum non-multipart request body | ≥ 1024. Caddy additionally caps non-upload `/api` bodies at 2 MB |
| `VERDICTUM_LLM_PROVIDER` | `demo` | `demo` | AI provider | `demo` (offline), `anthropic` (Claude API), `bedrock` (Amazon Bedrock) |
| `VERDICTUM_ANTHROPIC_API_KEY` / `ANTHROPIC_API_KEY` | unset | `ANTHROPIC_API_KEY` passed through | Claude API key for `anthropic` | Either name is accepted (`VERDICTUM_ANTHROPIC_API_KEY` wins if both are set); compose passes only `ANTHROPIC_API_KEY` |
| `VERDICTUM_ANTHROPIC_MODEL` | `claude-opus-5-5` | `claude-opus-5-5` | Model id of every feature without a model of its own | On Bedrock the `anthropic.` prefix is added ([AI pipeline §3](ai-pipeline.md#3-models-effort-and-other-settings)) |
| `VERDICTUM_AI_MODEL_ANALYSIS`, `VERDICTUM_AI_MODEL_DRAFT`, `VERDICTUM_AI_MODEL_REVISE`, `VERDICTUM_AI_MODEL_QA`, `VERDICTUM_AI_MODEL_OCR` | unset | empty | Deployment default model of one feature (analysis, draft generation, "Revise with AI", Q&A, vision OCR) | Empty means `VERDICTUM_ANTHROPIC_MODEL`. Not validated against a list: an unknown id fails the call with `ai_misconfigured`. A firm administrator can override model and effort per feature for the firm (Admin → Settings) |
| `VERDICTUM_AI_EFFORT_ANALYSIS` | `high` | `high` | Effort for guided analysis | `low`, `medium`, `high`, `xhigh`, `max` |
| `VERDICTUM_AI_EFFORT_DRAFT` | `high` | `high` | Effort for draft generation | same |
| `VERDICTUM_AI_EFFORT_REVISE` | `high` | `high` | Effort for "Revise with AI" (draft revision) | same |
| `VERDICTUM_AI_EFFORT_QA` | `medium` | `medium` | Effort for Q&A | same |
| `VERDICTUM_AI_EFFORT_OCR` | `low` | `low` | Effort for vision OCR of scanned pages | same; used only when vision OCR is on |
| `VERDICTUM_AI_QA_CACHE_TTL` | `1h` | `1h` | Prompt-cache lifetime of Q&A requests | `1h` (a case's documents stay cached between questions up to an hour apart; a cache write costs 2 times input) or `5m` (the 5-minute cache, 1.25 times input). Analysis, drafting and revision always use 5 minutes ([AI costs §3](ai-costs.md#prompt-caching)) |
| `VERDICTUM_AI_FALLBACKS` | `true` | `true` | Server-side refusal fallback | Claude API only; ignored on Bedrock; never sent for Claude Haiku 5.5, which has none |
| `VERDICTUM_AI_CONTEXT_TOKEN_BUDGET` | `150000` | `150000` | Maximum estimated tokens of document passages per AI call; a call on Claude Haiku 5.5 gets at most 80,000, so that its prompts stay below the 100,000 tokens above which it costs five times as much | ≥ 1000 |
| `VERDICTUM_AI_MAX_OUTPUT_TOKENS` | `16000` | `16000` | Maximum output tokens per AI call (thinking included) of a feature without a cap of its own | ≥ 256 |
| `VERDICTUM_AI_MAX_OUTPUT_TOKENS_ANALYSIS` | `32000` | `32000` when unset (`${VERDICTUM_AI_MAX_OUTPUT_TOKENS_ANALYSIS-32000}`: an empty value reaches the app) | Maximum output tokens per call of the guided analysis; empty means `VERDICTUM_AI_MAX_OUTPUT_TOKENS` | ≥ 256 or empty. Above 21,333 the request is streamed ([AI costs §2](ai-costs.md#2-model-and-effort-per-feature)) |
| `VERDICTUM_AI_MAX_OUTPUT_TOKENS_DRAFT`, `_REVISE`, `_QA`, `_OCR` | empty | empty | Maximum output tokens per call of draft generation, *Revise with AI*, Q&A and vision OCR; empty means `VERDICTUM_AI_MAX_OUTPUT_TOKENS` | ≥ 256 or empty; above 21,333 the request is streamed |
| `VERDICTUM_AI_BATCH_ENABLED` | `true` | `true` | Whether a firm administrator may switch batch drafting on: draft generation through the Message Batches API at half price, results within 24 hours ([AI costs §5.6](ai-costs.md#56-batch-drafting)) | `true`, `false`. `false` stops new batches (a batch already submitted is still collected) and the firm setting cannot be switched on. Never available with `bedrock`; the demo provider simulates batches |
| `VERDICTUM_AI_BATCH_POLL_SECONDS` | `60` | `60` | How often a draft job that waits for its batch checks it | 5 to 3600 seconds; the job holds no worker or lock while it waits |
| `VERDICTUM_BEDROCK_REGION` | `eu-central-1` | `eu-central-1` | AWS region of the Bedrock client | Any Bedrock region that offers the model |
| `VERDICTUM_OCR_ENGINE` | `tesseract` | `tesseract` | OCR engine for image-only PDF pages | `tesseract`, `none`. The backend image contains Tesseract with `hun`, `eng`, `hin` and `mar`, and `mar_best` for the Marathi cross-check |
| `VERDICTUM_OCR_LANGUAGES` | `hun+eng+hin+mar` | `hun+eng+hin+mar` | Tesseract model allow-list (upper bound) | Validated; an invalid value falls back to `hun+eng` with a warning. Each document is OCR'd only with its language's models: hu `hun+eng`, en `eng`, hi `hin+eng`, mr `mar+eng`. A language whose main model is not in the list gets no Tesseract (warning `ocr_language_unavailable`); an allowed but uninstalled model is logged at worker start (`ocr.language_pack_missing`). See [§5.9](#59-ocr-languages-and-language-packs) |
| `VERDICTUM_OCR_CROSS_CHECK` | `true` | `true` | A second Tesseract reading of scanned Marathi pages with the `tessdata_best` model (`mar_best`, in the image) that corrects one letter confusion of the main model: व read as ब. Nothing else of the second reading is used ([§5.9](#59-ocr-languages-and-language-packs)) | `true`, `false`. About one more Tesseract run per scanned Marathi page; where `mar_best` is not installed the check is skipped with a warning (`ocr.language_pack_missing` at worker start) |
| `VERDICTUM_OCR_VISION_FALLBACK` | `false` | `false` | Deployment switch: send unreadable or low-confidence page images to Claude vision | Only for firms whose own switch (Admin → Settings) is on as well; new India-profile firms start with it off ([§8.1](#81-scanned-hindi-and-marathi-documents-and-the-vision-fallback)). Sends page images to the AI provider; with the demo provider the reading is simulated (a fixed demo text per language, cost $0, no image sent; a test aid since 2026-11-12) |
| `VERDICTUM_USD_INR_RATE` | `95.95` | `95.95` | Fixed rupees per US$ for the English, Hindi and Marathi interface, which show costs and budgets in rupees (the Hungarian one keeps US$) | > 0 and ≤ 1000, at most 4 decimals. Default: 95.95 rupees per US$, the last USD/INR quote found on 2026-10-28 (dated 2026-09-16) (verify); set the rate you want to show. Display only: costs and budgets stay stored, billed and exported (CSV) in US$, and `GET /api/meta` passes the rate to the SPA. Below 100 a budget typed in whole rupees reads back exactly as typed |
| `VERDICTUM_SMTP_HOST` | empty | empty | Mail server for outgoing e-mail; empty turns e-mail off ([§5.10](#510-outgoing-e-mail-smtp)) | Host name or IP address, no scheme or path. Today the AI budget alerts to firm administrators and the batch-draft e-mails to lawyers use it; invitation links are still copied by hand |
| `VERDICTUM_SMTP_PORT` | `587` | `587` | Port of the mail server | 1–65535. Usually 587 with `starttls`, 465 with `tls` |
| `VERDICTUM_SMTP_SECURITY` | `starttls` | `starttls` | How the connection is protected | `starttls` (upgrade a plain connection; refused if the server does not offer it), `tls` (TLS from the start), `none` (clear text, for a relay on the same host only). Certificates are verified. **Production: `none` together with a password is refused** |
| `VERDICTUM_SMTP_USERNAME` / `VERDICTUM_SMTP_PASSWORD` | unset | empty | Sign-in at the mail server | Set both or neither. The password is a secret: keep it in `.env` only (compose has no default for it); it is never logged |
| `VERDICTUM_SMTP_FROM` | empty | empty | Sender of every e-mail | Required when a host is set: an address, optionally with a name (`Verdictum <noreply@your.domain.tld>`) |
| `VERDICTUM_SMTP_TIMEOUT_SECONDS` | `10` | `10` | Time-out of the connection and of each reply | > 0 and ≤ 120. A server that does not answer in time is tried again with the job queue's back-off |
| `VERDICTUM_HEARING_REMINDERS_ENABLED` | `true` | `true` | E-mail reminders the evening before a hearing and on its morning to the members of its case who have it in their own calendar (India firms only; `services/hearing_reminders.py`) | `true`/`false`. Sent only when e-mail is on (`VERDICTUM_SMTP_HOST`); while off, nothing is queued, so turning it on later still reminds the next day's hearings |
| `VERDICTUM_HEARING_REMINDER_HOUR` | `18` | `18` | Default local hour from which the worker queues the next day's reminders; a firm administrator can set the firm's own (14 to 22, *Admin › Settings*) | 0 to 23, in the firm's timezone (Asia/Kolkata). The worker checks about every ten minutes; a hearing added later that evening is still reminded |
| `VERDICTUM_HEARING_MORNING_REMINDER_HOUR` | `8` | `8` | Default local hour from which the worker queues the reminders of the day's hearings that have not started yet (since 2026-11-16, [FU-51](follow-ups.md#fu-51-a-reminder-on-the-morning-of-a-hearing-and-reminder-times-per-firm)); a firm administrator can set the firm's own (5 to 11) or switch the morning reminder off | 0 to 23, in the firm's timezone (Asia/Kolkata). A timed hearing whose time has passed is left out |
| `VERDICTUM_LIBREOFFICE_PATH` | empty | empty | The LibreOffice program of the PDF export (since 2026-12-11, [§5.11](#511-pdf-export-of-drafts-libreoffice)) | A path, or a name looked up on the `PATH`; when set, nothing else is tried. Empty: `soffice` on the `PATH` (`soffice.com` on Windows), then `C:\Program Files\LibreOffice\program\soffice.com` (Windows) or `/usr/bin/soffice` (Linux; the api image). Not found: no PDF export (`pdf_export: false` in `/api/meta`) |
| `VERDICTUM_PDF_TIMEOUT_SECONDS` | `60` | `60` | Longest wait for one PDF conversion, and for a free conversion slot | 5 to 600. A conversion that takes longer is stopped (its process tree killed) with `503 pdf_failed` |
| `VERDICTUM_PDF_MAX_CONCURRENT` | `2` | `2` | PDF conversions running at once per API process | 1 to 16. Up to `VERDICTUM_API_WORKERS` × this value LibreOffice processes can run in `api` at once; size the container's memory for them |
| `VERDICTUM_WORKER_EMBEDDED` | `false` | `"false"` (fixed) | Run the worker inside the API process | Development convenience only; compose always runs the separate `worker` container |
| `VERDICTUM_WORKER_POLL_SECONDS` | `2.0` | `2` | Worker poll interval when idle | > 0 and ≤ 300 |
| `VERDICTUM_LOG_LEVEL` | `INFO` | `INFO` | Log level of the JSON logs | `DEBUG`, `INFO`, `WARNING`, `ERROR`, `CRITICAL` (case-insensitive) |
| `VERDICTUM_RATE_LIMIT_ENABLED` | `true` | `true` | All request rate limits: login per IP and per unknown e-mail, MFA, password change, invitation view/accept/create, uploads, AI requests, audit export. The per-account login lockout is separate and always on | Keep `true` in production |
| `VERDICTUM_TRUST_PROXY_HEADERS` | `false` | `"true"` (fixed) | Use `X-Forwarded-For` for the client IP | Enable only behind a proxy you control. Caddy replaces any client-supplied value, and nothing else can reach the API |
| `VERDICTUM_TRUSTED_PROXY_COUNT` | `1` | `"1"` (fixed) | Number of trusted proxy hops (client IP = n-th entry from the right) | 1–10 |

### 5.2 Edge, ports and images (compose and Caddy)

| Variable | Default | Purpose |
|---|---|---|
| `VERDICTUM_SITE_ADDRESS` | `http://localhost` | Caddy site address. `http://localhost`: plain HTTP for local evaluation. `localhost`: HTTPS with Caddy's local CA. `your.domain.tld`: automatic certificate (Let's Encrypt / ZeroSSL) plus HTTP→HTTPS redirect |
| `VERDICTUM_BIND_ADDRESS` | `127.0.0.1` | Host interface the `web` ports are published on. `0.0.0.0` in production |
| `VERDICTUM_HTTP_PORT` | `8080` | Caddy HTTP port, identical inside and outside the container. `80` in production |
| `VERDICTUM_HTTPS_PORT` | `8443` | Caddy HTTPS port (TCP and UDP), identical inside and outside. `443` in production |
| `VERDICTUM_PROXY_MAX_UPLOAD` | `30MB` | Caddy body limit for `POST /api/cases/{id}/documents`. The API enforces `VERDICTUM_MAX_UPLOAD_MB` precisely |
| `VERDICTUM_API_WORKERS` | `2` | Number of uvicorn worker processes in `api` (passed as `WEB_CONCURRENCY`) |
| `VERDICTUM_IMAGE_PREFIX` | `verdictum` | Image name prefix (e.g. a registry path such as `ghcr.io/your-org/verdictum`) |
| `VERDICTUM_IMAGE_TAG` | `local` | Image tag |

### 5.3 PostgreSQL bootstrap

These are read by the postgres image and `deploy/postgres/init/01-roles.sh` **only when the data volume is
empty** (first start). Changing them later does not change the roles; see
[§7.1](#71-roles).

| Variable | Default | Purpose |
|---|---|---|
| `POSTGRES_DB` | `verdictum` | Database name |
| `POSTGRES_USER` | `postgres` | Bootstrap superuser (used only by the image and by backups) |
| `POSTGRES_PASSWORD` | **required** | Superuser password |
| `POSTGRES_OWNER_USER` | `verdictum_owner` | Schema owner; runs migrations |
| `POSTGRES_OWNER_PASSWORD` | **required** | ≥ 16 characters, different from the app password |
| `POSTGRES_APP_USER` | `verdictum_app` | Application role used by `api` and `worker` |
| `POSTGRES_APP_PASSWORD` | **required** | ≥ 16 characters |
| `POSTGRES_APP_CONNECTION_LIMIT` | `80` | Connection limit of the application role |

### 5.4 Migrations (Alembic)

Set by compose for the `migrate` service; needed by hand only when running Alembic outside compose.

| Variable | Purpose |
|---|---|
| `VERDICTUM_MIGRATION_DATABASE_URL` | URL of the schema-owner role. Alembic uses, in order: an explicit URL passed programmatically, this variable, `VERDICTUM_DATABASE_URL`, then the SQLite default (`backend/alembic/env.py`) |
| `VERDICTUM_DB_APP_ROLE` | Role that receives the table grants (default `verdictum_app`; per run `alembic -x app_role=NAME`). Names such as `public` or `pg_*` are rejected; a missing role makes the migration skip the grants with a warning |

### 5.5 AI provider credentials

| Variable | Used by | Notes |
|---|---|---|
| `ANTHROPIC_API_KEY` | `anthropic` provider | Passed to `api` and `worker` |
| `AWS_ACCESS_KEY_ID`, `AWS_SECRET_ACCESS_KEY`, `AWS_SESSION_TOKEN` | `bedrock` provider | Leave empty to use an instance or task role. See the caveat in [§8](#8-choosing-the-ai-provider-claude-api-or-amazon-bedrock) |

### 5.6 Backups (`deploy/scripts/backup.sh`)

The script reads these from `.env` as data (it never executes the file).

| Variable | Default | Purpose |
|---|---|---|
| `VERDICTUM_BACKUP_DIR` | `./backups` (relative to the repository) | Target directory, created with mode 700. Prefer a path outside the repository: `backups/` is not listed in `.gitignore` |
| `VERDICTUM_BACKUP_RETENTION_DAYS` | `14` | Older `verdictum-*` files are deleted; `0` keeps everything |
| `VERDICTUM_BACKUP_AGE_RECIPIENT` | empty | `age` public key; when set, backup files are encrypted and the plaintext copies removed. Strongly recommended |
| `VERDICTUM_COMPOSE_ENV_FILE` | `<repo>/.env` | Environment file to read (shell environment, not `.env`) |
| `VERDICTUM_COMPOSE_PROJECT` | compose default | Compose project name override (shell environment) |

### 5.7 Development and test only

| Variable | Used by | Purpose |
|---|---|---|
| `VERDICTUM_TEST_DATABASE_URL` | `backend/tests/conftest.py` | Run the backend tests on PostgreSQL ([Testing](testing.md#5-postgresql-tests)) |
| `VITE_API_PROXY_TARGET` | `frontend/vite.config.ts` | Backend origin of the Vite dev/preview proxy (default `http://localhost:8000`) |
| `E2E_BASE_URL` | `frontend/playwright.config.ts` | Target of Playwright runs, the functional journeys and the screenshot specs (default `http://localhost:5173`) |
| `E2E_CLI` | `frontend/e2e/functional/support-cli.ts` | The command that runs `python -m verdictum.cli` against the stack under test, for the steps of the functional journeys that need a testing aid (journey 11: `expire-invitation`; journey 15: `expire-lock`; journey 51: `queue-hearing-reminders`); for the compose stack `docker compose -p <project> --env-file <file> exec -T api python -m verdictum.cli`. Unset: those steps are skipped with an annotation ([frontend/e2e/README.md](../frontend/e2e/README.md#the-test-only-cli-step-e2e_cli)) |
| `E2E_MAIL_API` | `frontend/e2e/functional/support-mail.ts` | The address of the mail catcher's web page and API (Mailpit) that receives the stack's e-mail, e.g. `http://127.0.0.1:8025`, so that journey 38 reads its batch-draft e-mails. Unset: that step is skipped with an annotation ([frontend/e2e/README.md](../frontend/e2e/README.md#the-mail-catcher-e2e_mail_api)) |
| `VERDICTUM_MAIL_CATCHER_PORT` | `docker-compose.yml` (`mailpit`, profile `mail`) | Host port of the test stack's mail catcher, published on `127.0.0.1` only (default `8025`; [§5.10](#510-outgoing-e-mail-smtp)) |
| `E2E_FIRM` | `frontend/e2e/support/firm.ts`, `frontend/playwright.config.ts` | Demo firm of a Playwright run: `hu` (default, the Hungarian firm) or `in` (the Indian firm: spec `screenshots-in.spec.ts`, time zone Asia/Kolkata, folder `docs/images/screenshots-in/<lang>/`). The screenshot npm scripts set it themselves; the functional journeys (`npm run e2e`) need `hu` |
| `E2E_LANG` | `frontend/e2e/support/i18n.ts`, `frontend/playwright.config.ts` | UI language of a Playwright run and the screenshot folder it writes: `en` (default, `docs/images/screenshots-en/`) or `hu` (`docs/images/screenshots/`) for the Hungarian firm; `en`, `hi` or `mr` for the Indian firm. The screenshot npm scripts set it themselves; the functional journeys need `en` |
| `E2E_OVERWRITE_HU_SET` | `frontend/e2e/run-screenshots.js`, `frontend/e2e/support/app.ts` | `1` allows a Hungarian run to overwrite the published Hungarian screenshots in `docs/images/screenshots/`; without it the run stops before writing anything there |
| `VERDICTUM_SAMPLES_DIR` | compose `seed` service, `verdictum.seed` | Folder with `manifest.json` and the sample files (the compose service mounts `samples/` at `/samples`; outside compose the default is `<repo>/samples`) |
| `VERDICTUM_SEED_PASSWORD` | `verdictum.seed` | Password of the demo accounts (`--password-stdin` takes precedence). Optional outside production when `VERDICTUM_PUBLIC_URL` is a localhost address (default: the public `Verdictum-Demo-2026!`); required for any other public URL, and required, different from that default, with `--allow-production`. Not passed to containers by `docker-compose.yml`: pipe it in with `--password-stdin` or hand it over with `-e VERDICTUM_SEED_PASSWORD` ([§9.1](#91-demo-data-evaluation-only)) |

### 5.8 Startup checks (production mode)

With `VERDICTUM_ENV=production`, `create_app` calls `Settings.production_problems()` and refuses to start
(`StartupConfigurationError: Refusing to start in production: …`) if any of these is true:

| Check | Fix |
|---|---|
| `VERDICTUM_MASTER_KEY` is the public development key | Generate a key (`openssl rand -base64 32`) |
| The master key decodes to fewer than 32 bytes | Use a 32-byte key |
| `VERDICTUM_PREVIOUS_MASTER_KEYS` cannot be parsed | Use `id:base64key` entries, ids 1–255 |
| `VERDICTUM_COOKIE_SECURE` is not `true` | Set it to `true` (requires HTTPS) |
| The database URL is SQLite | Use PostgreSQL |
| `VERDICTUM_ALLOWED_ORIGINS` is empty or contains a non-`https://` origin | List the public `https://` origin(s) |
| `VERDICTUM_PUBLIC_URL` is not `https://` | Set the public `https://` URL |

In any mode, a master key that is not valid base64 is rejected when the settings are loaded. Outside production,
using the development key only logs a warning.

Only the API runs these checks; `python -m verdictum.worker` does not. In compose the worker shares the API's
environment, so an unsafe configuration still keeps `api` (and therefore `web`) from starting. A worker started
on its own with an unsafe configuration would not be stopped (see
[architecture.md §12](architecture.md#12-risks-and-technical-debt), risk 18). Nothing blocks the `demo` provider
in production either: check `GET /api/meta` or the *DEMO MODE* badge (*DEMÓ MÓD* in the Hungarian interface)
after go-live.

### 5.9 OCR languages and language packs

The backend image installs Tesseract 5.3.0 with five models, `hun`, `eng`, `hin`, `mar` and `mar_best` (Apache-2.0;
see [Third-party components §9](third-party.md#9-container-images-and-system-packages)):

- `hun`, `eng` and `mar` are the Debian language packages `tesseract-ocr-hun`, `-eng` and `-mar` (version
  1:4.1.0-2, the tessdata "fast" models).
- `hin` is the `tessdata_best` `script/Devanagari` model, saved as `hin.traineddata` (since 2026-11-03,
  [OB-1](open-bugs.md#ob-1-hindi-ocr-proof-page-misreads-the-cheque-number): the `hin` models read Latin digits
  wrongly). The image build downloads it from a pinned commit of tesseract-ocr/tessdata_best
  (`e12c65a915945e4c28e237a9b52bc4a8f39a0cec`) with `ADD --checksum` (SHA-256
  `7ffe34c3cf6d512d2713a83c1f7ca580ae19e2e17d2b71c3f70e225652f907ce`) and checks it again with `sha256sum -c`
  after the packages are installed. Nothing is downloaded at runtime.
- `mar_best` is the `tessdata_best` `mar` model of the same commit, saved as `mar_best.traineddata` (since
  2026-12-11, [OB-33](open-bugs.md#ob-33-marathi-ocr-reads-the-letter-va-as-ba-on-photocopied-scans)), added and checked
  the same way (SHA-256 `799405456528ffd688bc8173ea9179c0646120436ac35099dccb175c4c70f652`). It does not read Marathi
  pages on its own: it is the second reading of the Marathi cross-check (below).

The Hindi and Marathi models add about 44.1 MB to the image (`hin.traineddata` 28,561,664 bytes,
`mar.traineddata` 2,118,233 bytes, `mar_best.traineddata` 13,437,670 bytes). The image build fails when
`tesseract --list-langs` lacks one of the five, and CI checks the list again in the built image.

`VERDICTUM_OCR_LANGUAGES` is an allow-list (an upper bound), not the language of a document:

- Each document is read only with the models of its own content language, chosen at upload: hu `hun+eng`, en
  `eng`, hi `hin+eng`, mr `mar+eng` (`TESSERACT_LANGUAGES` in `backend/verdictum/languages.py`). A model that is
  not in the allow-list is left out.
- When the allow-list lacks a language's first model, Tesseract is not used for documents of that language. Their
  scanned pages get the warning `ocr_language_unavailable`, unless the vision fallback reads them
  ([§8.1](#81-scanned-hindi-and-marathi-documents-and-the-vision-fallback)). Text-layer PDFs and DOCX files need no
  OCR model.
- A value that is not a `+`-separated list of model names falls back to `hun+eng`, with a warning in the log.
- **The Marathi cross-check** (`VERDICTUM_OCR_CROSS_CHECK`, on by default): a scanned Marathi page whose reading
  holds a ब is read a second time with `mar_best+eng`, and a ब whose aligned letter in that reading is व becomes व.
  Nothing else of the second reading is used; Hungarian, English and Hindi pages are read once. The Debian model
  reads व as ब where spread ink or blur fills in its loop (photocopies, faxes, blurred scans of about 150 DPI). The
  cost is one more Tesseract run per such page (about 1.5 to 2.2 s in the image). The check follows the allow-list:
  it runs only where `mar` is allowed. Where `mar_best` is not installed, the worker lists it in
  `ocr.language_pack_missing` at start-up and Marathi pages are read once, with a warning in the log; set
  `VERDICTUM_OCR_CROSS_CHECK=false` to read them once without it.
- `GET /api/meta` reports the content languages whose scans this deployment can read (`ocr_content_languages`,
  derived from the allow-list); the upload dialog shows a hint for the others.

To run without Hindi and Marathi OCR, set `VERDICTUM_OCR_LANGUAGES=hun+eng` (the value before the Indian languages
were added). A model that is in the allow-list but not installed (a custom image, or Tesseract installed by hand)
does not stop ingestion: Tesseract 5.3.0 then reads the page with `eng` alone, which for a Hindi or Marathi document
gives unusable Latin text with a low confidence. The worker logs `ocr.language_pack_missing` at start-up, and the
OCR self-test catches it ([Operations §3.1](operations.md#31-ocr-language-packs-and-the-self-test)).

The larger `tessdata_best` models were measured on the OCR proof pages and not adopted as the main readers: they
were not better on the clean pages, 1.3 to 1.6 times slower and about 33 MB larger ([Testing](testing.md)). Only the
Marathi one is in the image, for the cross-check (it reads व better and the other letters worse,
[Testing §3.3](testing.md#33-real-tesseract-tests-and-the-ocr-proof)).

### 5.10 Outgoing e-mail (SMTP)

Verdictum sends four kinds of e-mail:

- **The AI budget alert.** When a firm first reaches 90% and 100% of its monthly AI budget in a UTC month, each
  active administrator of the firm gets one e-mail per threshold, in their own interface language, with the spend
  and the budget and links to *Usage and costs* and the budget setting (`VERDICTUM_PUBLIC_URL`). A 90% alert that
  has not gone out yet when the budget is used up is replaced by the 100% one. The moment is also written to the
  audit log (`firm.ai_budget_threshold_reached`), with or without e-mail
  ([AI costs](ai-costs.md#when-the-firms-ai-budget-is-used-up)).
- **The batch-draft e-mail** (since 2026-11-03). A draft generated in batch mode ([AI costs
  §5.6](ai-costs.md#56-batch-drafting)) can take up to 24 hours, so the lawyer who started it gets one e-mail when
  it is ready or could not be finished, in their interface language, with a link to the draft
  (`VERDICTUM_PUBLIC_URL/cases/<id>/drafts/<id>`). It names no case and no draft title. Drafts generated the normal
  way send none.
- **The hearing reminder** (since 2026-11-16, India-profile firms only). The evening before a hearing (from
  `VERDICTUM_HEARING_REMINDER_HOUR`, default 18:00, in the firm's timezone, Asia/Kolkata) each active member of the open
  case who has it in their own calendar (FU-50) gets one e-mail listing their hearings of the next day: the time, the
  court and court hall and a link to the case's hearings (`VERDICTUM_PUBLIC_URL/cases/<id>/hearings`) and to the
  calendar. It names no case, party or purpose. The worker queues the reminders about every ten minutes (job
  `hearing.reminder`, one per member and day); `VERDICTUM_HEARING_REMINDERS_ENABLED=false` turns them off for the whole
  deployment, and each user can switch their own off on *Account security* (since 2026-11-16, FU-46). Each e-mail ends
  with that page's link. Since 2026-11-16
  ([FU-51](follow-ups.md#fu-51-a-reminder-on-the-morning-of-a-hearing-and-reminder-times-per-firm)) a second e-mail
  follows on the morning of the day (from `VERDICTUM_HEARING_MORNING_REMINDER_HOUR`, default 08:00), with the day's
  hearings that have not started yet; each firm's administrator can set the firm's own hours of both and switch the
  morning one off (*Admin › Settings*), and each user can switch each one off.
- **The notice of a changed sign-in address** (since 2026-11-16). When an administrator changes a user's e-mail
  address (*Users* › *Change email address*), the previous and the new address each get a short notice in the
  user's interface language, with the new address and the sign-in link (`VERDICTUM_PUBLIC_URL/login`); one job
  `email_change.notice` per address. With e-mail off nothing is queued and the change still applies.

Invitation links are still copied by hand, and there is no password reset by e-mail.

E-mail is **off by default** (`VERDICTUM_SMTP_HOST` empty): the alert is then recorded with the e-mail status
`skipped_no_smtp`, the batch-draft e-mail job logs `draft_email.email_off`, no hearing reminder is queued, and
nothing is sent; the lawyer's
notice on a batch draft then says to check back instead of promising an e-mail. To turn it on, set in `.env` and
run `docker compose up -d`:

```bash
VERDICTUM_SMTP_HOST=smtp.your-provider.example
VERDICTUM_SMTP_PORT=587
VERDICTUM_SMTP_SECURITY=starttls
VERDICTUM_SMTP_USERNAME=verdictum@your.domain.tld
VERDICTUM_SMTP_PASSWORD=...                       # from the provider; never commit it
VERDICTUM_SMTP_FROM=Verdictum <noreply@your.domain.tld>
```

- The `worker` container sends the e-mail (it is on the `egress` network); the `api` container never does. The
  host's firewall must let the worker reach the mail server's port.
- The sender domain needs SPF and DKIM records for the mail server you use, or the e-mails may land in spam.
- One connection per alert, draft or notice; messages are plain text, UTF-8, marked `Auto-Submitted: auto-generated`.
- A server that cannot be reached, times out or answers `4xx` is tried again with the job queue's back-off (five
  attempts over about 15 minutes). A refused sign-in, a TLS failure or a refused address fails the job; it shows
  under Admin → Jobs as *AI budget alert e-mail* (*Retry* e-mails only the administrators who did not get it),
  *Draft e-mail* (*Retry* sends it again) or *Email address change notice* (*Retry* sends that one notice again).
  A failed e-mail never changes the draft or the changed address.
- Logs name the alert, the threshold and the number of recipients, or the draft, the user and the outcome, never
  an address, a subject, a body, an amount or the password ([Security](security.md#outgoing-e-mail)).

To check the configuration without spending money, lower a test firm's budget to a few cents on a stack with a
paid provider, or look at the e-mail status of the alerts in the database (`firm_budget_alerts.email_status`); the
demo provider costs nothing and therefore never triggers an alert.

**A mail catcher on a test stack** (since 2026-11-12). The `mailpit` service of the compose profile `mail` (Mailpit
1.32.0, pinned by digest) receives every e-mail the worker sends and delivers none: its web page and API on
`http://127.0.0.1:8025` (`VERDICTUM_MAIL_CATCHER_PORT`) show the messages, and journey 38 of the browser journeys
reads its batch-draft e-mails there (`E2E_MAIL_API`,
[frontend/e2e/README.md](../frontend/e2e/README.md#the-mail-catcher-e2e_mail_api)). With the demo provider a batch
draft sends a real e-mail, so the whole path from the job to the message can be watched at no cost. Set in `.env`
(the commented lines of `.env.example`) and start the stack with the profile:

```bash
VERDICTUM_SMTP_HOST=mailpit
VERDICTUM_SMTP_PORT=1025
VERDICTUM_SMTP_SECURITY=none
VERDICTUM_SMTP_FROM=Verdictum <noreply@verdictum.test>
```

```bash
docker compose --profile mail up -d
```

Never on a production or shared stack: anyone who reaches the port reads every message, and no e-mail reaches its
recipient. A plain `docker compose up` does not start the service (only `--profile mail` does, or naming it on the
command line). It runs as `nobody` (uid 65534) with the shared hardening, its SMTP port is reachable only on the
compose network (`egress`, the worker's), and the messages are gone with the container.

### 5.11 PDF export of drafts (LibreOffice)

Since 2026-12-11 a lawyer can export a draft as PDF, the review copy or the filing copy
([API §2.10](api.md#210-drafts), [Workflows §2.11](workflows.md#211-export-to-word-and-pdf)). The API builds the Word
file and LibreOffice converts it, without a GUI, as a subprocess of the API process (`services/pdf_export.py`).

- **In the api image:** LibreOffice Writer without a GUI (`libreoffice-writer-nogui`), fontconfig and fonts
  metric-compatible with those of the Word files: Liberation Serif for Times New Roman (`fonts-liberation2`), Carlito
  and Caladea for Calibri and Cambria, and the Devanagari files of `fonts-noto-core` (Noto Sans and Noto Serif
  Devanagari) for the complex-script font Nirmala UI, which no free font matches in metrics.
  `backend/fontconfig/60-verdictum-fonts.conf` maps the names; the build fails when `soffice` is missing or Times New
  Roman or Nirmala UI does not map. The `api` image built from this branch on 2026-12-11 measured 1.06 GB
  (`docker images`); there was no earlier image on that machine to compare with, and LibreOffice and its fonts are
  estimated at about 350 MB of it, uncompressed (the 649 MB of [§2](#2-host-requirements) was measured on 2026-11-06,
  before them).
- **Settings** ([§5.1](#51-application-settings-settings-prefix-verdictum_)): `VERDICTUM_LIBREOFFICE_PATH` (empty: the
  image's `soffice`), `VERDICTUM_PDF_TIMEOUT_SECONDS` (60) and `VERDICTUM_PDF_MAX_CONCURRENT` (2). Without
  LibreOffice the PDF export is unavailable: `GET /api/meta` reports `pdf_export: false`, the export menu disables its
  PDF items and the route answers `503 pdf_unavailable`; the Word export works as before.
- **Memory and processes:** the limit on concurrent conversions applies per API process, so up to
  `VERDICTUM_API_WORKERS` × `VERDICTUM_PDF_MAX_CONCURRENT` LibreOffice processes run at once (4 with the defaults),
  next to the API processes themselves, within the `api` container's `mem_limit` of 1536m and `pids_limit` of 256
  (LibreOffice starts several threads, which count against the PID limit). At an estimated 150 to 250 MB per
  conversion (not measured on the stack), four at once take most of the limit: raise `mem_limit` before raising
  either setting, or lower `VERDICTUM_PDF_MAX_CONCURRENT` on a small host. A request that finds no free slot within
  the timeout fails with `503 pdf_failed`, like a conversion that takes too long (its process tree is killed).
- **First conversion per process:** each API process first builds a LibreOffice profile from a blank Word file it
  makes itself, and every conversion starts from a copy of it, so the first PDF after a start takes noticeably longer
  (in the code's measurement on Windows about 9 s for a new profile against 4 s for a conversion).
- **Temporary files:** each conversion uses its own directory under `/tmp` (the `api` container's `tmpfs` of 512 MB)
  for the input, the output and the profile copy, a few MB, removed afterwards.
- **Outside Docker:** the API looks for `soffice` on the `PATH` (`soffice.com` on Windows), then
  `C:\Program Files\LibreOffice\program\soffice.com` or `/usr/bin/soffice`. On a development machine without
  LibreOffice the PDF items are disabled and the real-LibreOffice test is skipped
  ([Testing §3.4](testing.md#34-the-real-libreoffice-test-of-the-pdf-export)).
- **Running natively on Windows, keep `TEMP` short:** LibreOffice on Windows crashes (exit code `0xC0000409`) when
  its profile directory lies deeper than about 147 characters (measured on 2026-12-11 with LibreOffice 26.8: a path of
  146 characters converted, one of 150 did not). The API therefore refuses a conversion whose profile path,
  `<TEMP>\verdictum-pdf-…\profile`, would be longer than 130 characters (`WINDOWS_PROFILE_PATH_LIMIT`), before the
  draft is written: `503 pdf_failed`, and a log line that gives only the length and says to set `TEMP` to a shorter
  directory. The usual path under `%TEMP%` has about 65 characters.

## 6. TLS and the Caddy edge

The `web` container runs Caddy 2 with `deploy/Caddyfile`. Its behaviour, verified with `curl` against the local
stack:

| Concern | Behaviour |
|---|---|
| Certificates | A real domain in `VERDICTUM_SITE_ADDRESS` gets an automatic certificate and an HTTP→HTTPS redirect. Certificates and the ACME account live in the `caddy_data` volume; keep it across restarts to avoid CA rate limits. `localhost` uses Caddy's internal CA |
| Host validation | Plain-HTTP requests whose `Host` does not match the site address are refused: the `http://` catch-all aborts them (direct IP access such as `http://127.0.0.1:8080` is refused too; use the host name). For a real domain, Caddy's automatic HTTP→HTTPS redirect takes precedence over the catch-all. The API has no Host check of its own by design |
| Routing | `POST /api/cases/{id}/documents` → `api:8000` with the upload limit (`VERDICTUM_PROXY_MAX_UPLOAD`, default 30 MB); other `/api/*` → `api:8000` with a 2 MB limit; the bare path `/api` → a JSON `404 not_found`; everything else → the SPA from `/srv` with `index.html` fallback |
| Errors at the edge | Over-limit bodies return `413` in the API's JSON error envelope (`file_too_large` / `payload_too_large`); an unreachable API (upstream 502/503/504) returns `503 service_unavailable`. Edge errors carry a UUID `request_id` and the security headers |
| Security headers | Same CSP as the API (`default-src 'self'`, `frame-ancestors 'none'`, …), `X-Content-Type-Options`, `Referrer-Policy: no-referrer`, `Permissions-Policy`, COOP, CORP, `X-Frame-Options: DENY`; set only when the API has not already set them. `Server`, `X-Powered-By` and `Via` are removed. HSTS (2 years, `includeSubDomains`) only over HTTPS and never for localhost |
| Caching | `/assets/*` (content-hashed): `public, max-age=31536000, immutable`, and a missing asset is a real 404. Everything else: `no-cache` |
| Compression | zstd/gzip for static files only. **`/api` responses are never compressed** (BREACH) |
| Access log | JSON on stdout; invitation tokens in the path are replaced by `[redacted]`; `Referer`, `X-CSRF-Token`, `Cookie`, `Authorization` and `Set-Cookie` are dropped. The API's own access log is a separate JSON line per request |
| Timeouts | `read_header 10s`, `read_body 5m`, `idle 2m` |
| Admin API | `admin off`, `persist_config off` |
| Proxy trust | Caddy has no `trusted_proxies`, so a client-supplied `X-Forwarded-For` is replaced with the real peer before proxying (a spoofed value was verified not to be recorded) |
| Health probe | `http://127.0.0.1:9180/healthz`, loopback only, used by the image `HEALTHCHECK` |

Putting another proxy or load balancer in front of Caddy is not covered by this configuration: Caddy would then
see the load balancer as the client. That needs `trusted_proxies` in the Caddyfile and a review of
`VERDICTUM_TRUSTED_PROXY_COUNT`.

## 7. Database roles and migrations

### 7.1 Roles

`deploy/postgres/init/01-roles.sh` runs once, when the postgres image initialises an empty data volume:

| Role | Attributes | Used by |
|---|---|---|
| `POSTGRES_USER` (`postgres`) | Superuser | The image itself and `deploy/scripts/backup.sh` |
| `POSTGRES_OWNER_USER` (`verdictum_owner`) | `LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS`; owns the database and the `public` schema | `migrate` |
| `POSTGRES_APP_USER` (`verdictum_app`) | `LOGIN NOSUPERUSER … NOBYPASSRLS NOINHERIT`, `CONNECTION LIMIT` from `POSTGRES_APP_CONNECTION_LIMIT`, `idle_in_transaction_session_timeout = 5min`; owns nothing | `api`, `worker`, CLI |

The script also revokes all database privileges from `PUBLIC` and `CREATE` on `public`. Passwords are read by
`psql` from the environment (`\getenv`), never from the command line, and stored as SCRAM-SHA-256. The
application role also gets `search_path = public`. Network logins to PostgreSQL use SCRAM
(`--auth-host=scram-sha-256`); the data directory is initialised with checksums. Connections over the Unix
socket **inside** the `db` container keep the image default (`trust`), which is why
`docker compose exec db psql -U postgres` works without a password: anyone who can run `docker` commands on the
host effectively has superuser access to the database, so restrict access to the Docker host accordingly.

**Changing a database password later.** Editing `.env` alone is not enough, because the roles already exist.
Set the new password inside PostgreSQL first, then update `.env` and recreate the services:

```bash
docker compose exec db psql -U postgres -d verdictum     # inside psql:  \password verdictum_app
# edit POSTGRES_APP_PASSWORD in .env, then:
docker compose up -d                                     # recreates api and worker with the new URL
```

(`docker compose down -v` would also re-run the init script, but it **deletes all data**.)

### 7.2 Migrations

- The `migrate` service runs `alembic upgrade head` as the owner role on every `docker compose up`, before
  `api` and `worker` start. A failed migration keeps `api` and `worker` from starting.
- On PostgreSQL all pending migrations run in **one transaction** under a transaction-level advisory lock, so
  concurrent runs serialise and a failed upgrade leaves the schema unchanged (`backend/alembic/env.py`; tested
  in `test_postgres_concurrent_upgrades_serialise`).
- The first revision, `backend/alembic/versions/0001_initial.py`, creates all tables plus PostgreSQL hardening:
  - Row-Level Security (`ENABLE` + `FORCE`, policy `tenant_isolation`) on 13 tenant tables. `firms`, `users`,
    `auth_sessions`, `invitations`, `rate_limit_buckets` and `jobs` are exempt because they are read before the
    tenant is known; the application filters them by firm explicitly;
  - an extra insert policy on `audit_events` (`audit_insert_untenanted`) for events written before a tenant is
    set (login, invitation acceptance, CLI bootstrap): it accepts rows without a firm, and rows of any firm
    while no tenant is set; once a tenant is set, rows for another firm are rejected. Rows without a firm are
    never readable;
  - append-only `audit_events` (triggers reject `UPDATE`, `DELETE` and `TRUNCATE` for every role, the owner
    included);
  - grants for the application role: DML on the application tables, only `SELECT`/`INSERT` on `audit_events`,
    nothing on `alembic_version`, no `TRUNCATE`;
  - the Hungarian full-text index `ix_chunks_fts`.
- The second revision, `0002_languages_and_legal_profile.py`, adds the language and legal-profile columns (firm
  legal profile, content languages of cases, documents and chunks, the per-firm vision-OCR switch, Hindi and
  Marathi UI locales) and two partial full-text indexes for English and Devanagari chunks. Existing rows are
  backfilled to the previous behaviour (every firm `hu`, every case, document and chunk `hu`, vision OCR on). It
  adds no tables, so RLS policies and grants are unchanged.
- The third revision, `0003_prefix_search_index.py`, adds the GIN index `ix_chunks_fts_simple` on
  `to_tsvector('simple', text)` for the stem-prefix match of Hungarian and English search (PostgreSQL only; it
  changes no data, and its downgrade drops the index).
- The fourth revision, `0004_firm_ai_model_settings.py` (2026-10-28), adds the nullable JSON column
  `firms.ai_model_settings` (JSONB on PostgreSQL): the firm administrator's model and effort per AI feature.
  Existing firms get NULL and keep the deployment defaults. It adds no table, so RLS policies and grants are
  unchanged; its downgrade drops the column, and the firms' choices are lost.
- Details of every table, policy and grant: [Data model §5–6](data-model.md#5-tenant-isolation-and-row-level-security).
- `0002` requires a UTF-8 database ([§7.3](#73-database-encoding)). The migration runs in one transaction: its
  `ALTER TABLE` statements lock `firms`, `users`, `taxonomy_items`, `cases`, `documents`, `chunks` and `templates`
  exclusively (reads too) until it commits. On a large database the two plain `CREATE INDEX` builds on `chunks` are
  the long part (`CONCURRENTLY` cannot run inside the migration transaction). Plan a maintenance window
  ([Operations §10](operations.md#10-upgrades-and-migrations)).

Useful commands (the `migrate` service already has the owner URL):

```bash
docker compose run --rm migrate                      # re-run "alembic upgrade head"
docker compose run --rm migrate alembic current      # show the applied revision
docker compose run --rm migrate alembic history      # list revisions
```

> **Full-text search under RLS.** PostgreSQL does not use the GIN full-text indexes (`ix_chunks_fts`, the
> partial `ix_chunks_fts_en` and `ix_chunks_fts_deva` of `0002`, `ix_chunks_fts_simple` of `0003`) for the
> application role, because the `@@` operator is not `LEAKPROOF` and may not be evaluated ahead of the RLS policy. Case-scoped search therefore uses a
> btree index on the case or firm (`ix_chunks_case_id` or `ix_chunks_firm_id`; no sequential scan), which is fine
> for per-case search. Fast cross-case search at scale would need a DBA decision (for example reviewing and
> marking the function `LEAKPROOF` as a superuser). This behaviour is asserted for every search profile in
> `backend/tests/test_postgres_rls.py`.

Downgrading (`alembic downgrade base`) removes **all** tables and data; it exists for tests. `alembic downgrade
0001` first drops `firms.ai_model_settings` of `0004` and the index of `0003`, then the language and legal-profile
columns of `0002`, and moves users with
the Hindi or Marathi interface to English. To roll back a release, restore a backup ([§11](#11-backup-and-restore)).

### 7.3 Database encoding

The database must use UTF-8 (`server_encoding = UTF8`), because Hindi and Marathi text cannot be stored otherwise.
Migration `0002` checks this as its first statement and stops, before changing anything, with the error
`Verdictum migration 0002 needs a UTF8 database (server_encoding is …)`. The schema then stays at `0001`, and `api`
and `worker` do not start. The compose stack, CI and `make test-pg` create UTF-8 databases (the `postgres` image
default), so this concerns databases created elsewhere, for example on an existing PostgreSQL server.

To move such a database to UTF-8 (take a backup first, and stop `api` and `worker`):

1. Dump it as a superuser, for example `pg_dump --format=custom --file=verdictum.dump verdictum`.
2. Create a new database with `ENCODING 'UTF8'`, owned by the schema owner, for example
   `createdb -E UTF8 -T template0 --locale=<a UTF-8 locale> -O verdictum_owner verdictum_utf8`. `template0` is
   needed because the default template has the old encoding, and PostgreSQL refuses an encoding that does not
   match the locale, so choose a UTF-8 locale that the server has (for example `C.UTF-8`).
3. Restore the dump into it as a superuser: `pg_restore --exit-on-error -d verdictum_utf8 verdictum.dump`. The dump
   records its encoding, so the text is converted to UTF-8 on the way in, and the tables keep their owner, grants,
   RLS policies and audit triggers (the roles must exist; on a new server create them first). Then repeat the
   database and `public` schema statements of `deploy/postgres/init/01-roles.sh` on the new database (owner,
   `REVOKE ALL … FROM PUBLIC`, the `CONNECT` and `USAGE` grants), because a restore into an existing database does
   not carry the database-level settings. Repeating them is harmless.
4. Point `VERDICTUM_DATABASE_URL` and `VERDICTUM_MIGRATION_DATABASE_URL` at the new database (or rename the two
   databases), then run the migrations as the owner role (`alembic upgrade head`). `0002` now passes.

## 8. Choosing the AI provider: Claude API or Amazon Bedrock

| | `demo` (default) | `anthropic` (Claude API) | `bedrock` (Amazon Bedrock) |
|---|---|---|---|
| What it is | Offline, deterministic generator; clearly labelled "demo" in the UI | Claude through Anthropic's API (`anthropic.Anthropic`) | The same Claude models through AWS (`anthropic.AnthropicBedrockMantle`) |
| Credentials | none | `ANTHROPIC_API_KEY` | AWS credentials in the environment or an instance/task role; `VERDICTUM_BEDROCK_REGION` |
| Where document content goes | Nowhere | Anthropic's API | The chosen AWS region (default `eu-central-1`, Frankfurt); whether requests stay in its geography depends on the endpoint type (see *Residency* below; verify) |
| Refusal fallback | – | Yes (`VERDICTUM_AI_FALLBACKS`), for Opus 5.5 and Sonnet 5.5, not for Haiku 5.5 | No |
| Batch drafting (half price, within 24 hours) | Simulated offline | Yes, where a firm administrator switches it on (`VERDICTUM_AI_BATCH_ENABLED`); not covered by zero data retention | No (Bedrock's batch inference is a different API) |
| Cost | 0 (usage rows still recorded) | Per token, see [AI pipeline §13](ai-pipeline.md#13-cost-tracking-and-budgets) | Billed by AWS. Verdictum estimates it with the Anthropic list prices of the same model in `backend/verdictum/ai/pricing.py`; Bedrock regional prices are not modelled |
| Verification status | Used for all development and tests | Unit-tested with fake SDK clients; **no real API call was made during development** | Unit-tested; **not run against AWS** |

Considerations for a Hungarian law firm (not legal advice):

- **Data flow.** With a non-demo provider, the passages selected for a request (and, with the vision fallback,
  page images) leave the host. The API sends Q&A requests; the worker sends analysis, drafting and OCR fallback
  requests. Both need outbound HTTPS (`edge` and `egress` networks).
- **Residency.** Bedrock lets the operator choose an EU region for model calls. Status 2026-10-27, verify:
  `eu-central-1` offers the Global and the EU endpoint types, Claude Opus 5.5 is listed on the Global endpoint type,
  which can route requests across regions, and Verdictum sets only the region, not an inference profile. Confirm
  with AWS that requests from `eu-central-1` stay in the EU before relying on EU residency. For the Claude API,
  review Anthropic's current commercial terms, data-processing terms and retention options with the firm.
- **Sub-processors and contracts.** The AI provider (and the hosting provider) are sub-processors of the firm's
  client data; see [Security: privacy and GDPR considerations](security.md#privacy-and-gdpr-considerations).
- **Budgets.** Set a monthly AI budget per firm in Admin → Settings before enabling a paid provider
  ([Operations §5](operations.md#5-ai-usage-costs-and-budgets)).

Considerations for an Indian law firm (India legal profile; not legal advice, **verify** with Indian counsel):

- **Vision OCR starts off.** New India-profile firms have the firm's vision switch off, because vision OCR is
  charged per page and sends page images to the AI provider. Switching a firm from the Hungarian to the India
  profile switches it off as well. When to switch it on:
  [§8.1](#81-scanned-hindi-and-marathi-documents-and-the-vision-fallback).
- **Bedrock region (status 2026-10-27; verify with AWS before relying on it).** Anthropic's documentation of Claude
  in Amazon Bedrock lists the Mumbai (`ap-south-1`) and Hyderabad (`ap-south-2`) regions with the *Global* endpoint
  type only, which routes requests dynamically across all available regions; regional (in-geography) endpoints
  exist only for the US, the EU, Japan and Australia. `VERDICTUM_BEDROCK_REGION=ap-south-1` therefore does **not**
  keep model inference in India. The default stays `eu-central-1`. Claude Opus 5.5 (`anthropic.claude-opus-5-5`)
  is offered on the global endpoint, and model access is granted per AWS account in the AWS console. The Bedrock
  path has not been called against AWS yet (caveat below).
- **DPDP Act and Rules (status 2026-10-27; verify).** For a firm in India the relevant data protection law is the
  Digital Personal Data Protection Act, 2023; which of its duties apply to case work is a question for Indian
  counsel. The DPDP Rules, 2025 were notified in November 2025 (Gazette dated 13 November 2025) and come into force
  in phases: the provisions on the Data Protection Board at once, consent managers one year after publication
  (about November 2026), and the operative duties (notice, security safeguards, breach intimation, retention, data
  principal rights, transfer outside India) eighteen months after publication (about May 2027). Verdictum makes no
  compliance claim. What the product does that relates to these duties is in
  [Security: DPDP Act and Rules](security.md#india-dpdp-act-2023-and-dpdp-rules-2025).

> **Bedrock caveat (verified by reading the installed SDK, not by a live call):** with AWS access keys or an
> instance role, the Bedrock client signs requests with SigV4, which needs `boto3`/`botocore`. These packages
> are **not** among the backend dependencies (`backend/pyproject.toml` depends on `anthropic`, not
> `anthropic[bedrock]`), so they are not in the image. Before using Bedrock, add them to the image (for
> example by depending on `anthropic[bedrock]`) and run a test call against the chosen region.

Switching the provider is a configuration change: set `VERDICTUM_LLM_PROVIDER` and the credentials in `.env`,
then `docker compose up -d` to recreate `api` and `worker`. `GET /api/meta` (any signed-in user) reports the
active provider, model and whether demo mode is on.

### 8.1 Scanned Hindi and Marathi documents and the vision fallback

Tesseract reads Marathi scans with the Debian "fast" model, cross-checked for व read as ब by the `tessdata_best`
`mar` model, and Hindi scans with the `tessdata_best` `script/Devanagari` model
([§5.9](#59-ocr-languages-and-language-packs)). On the synthetic OCR proof pages of
`samples/ocr-smoke` it reached a character error rate of 0.58 % (Hindi), 0.15 % (Marathi) and 0.61 % (a degraded
Marathi page). On renders of the clean pages degraded further (low resolution, skew, blur, grain, JPEG artefacts),
read with the Debian models, 68 of 220 readings were worse than 5 %, and the page confidence did not separate them
cleanly from the good ones. Real Marathi court scans of one pilot user were measured locally on 2026-12-11 (15
pages, not in the repository): character error rate 3.02 %, 2.91 % with the cross-check
([OB-33](open-bugs.md#ob-33-marathi-ocr-reads-the-letter-va-as-ba-on-photocopied-scans)); real Hindi scans have not been
measured yet. A Hindi or Marathi page whose mean confidence is below 83 (calibrated on 2026-10-27 and confirmed by the
product owner; 60 for Hungarian and English) gets the warning `ocr_low_confidence`. In that measurement the threshold
flagged 60 of the 68 poor readings and none of the 152 good ones ([Testing](testing.md)).

**Recommendation.** For a firm that works with poor scans in Hindi or Marathi (old certified copies, photocopied bank
memos, phone photos), switch the vision fallback on, once the firm has decided that page images may go to the AI
provider (provider contract and DPDP, see [§8](#8-choosing-the-ai-provider-claude-api-or-amazon-bedrock)) and has
set a monthly AI budget:

1. choose a non-demo provider ([§8](#8-choosing-the-ai-provider-claude-api-or-amazon-bedrock));
2. set the deployment switch `VERDICTUM_OCR_VISION_FALLBACK=true` in `.env`, then `docker compose up -d`;
3. the firm admin switches on Admin → Settings → *AI vision for low-confidence scans* (the firm switch);
4. the firm admin sets the monthly AI budget on the same page.

Each page that vision reads again is one AI call (purpose `ocr.vision` in the usage report), charged per token and
counted against the firm's budget. The budget is checked before every page; when it is used up, the page keeps its
Tesseract text and the warning.

**Fail-closed by design.** Vision runs only when the deployment switch and the firm switch are both on and budget is
left. New India-profile firms start with the firm switch off. A switch of a firm from the
Hungarian to the India profile turns it off unless the same request sets it, and a profile switch never turns it on.
Hungarian-profile firms start with the firm switch on, so for them the deployment switch decides, as before.
Suspect Devanagari text layers (fragmented, or set in a legacy font such as Shree-Lipi or Kruti Dev) are read again
with Tesseract only, never with vision, so a PDF with such a text layer never causes a paid call or sends an image.
Without vision, a low-confidence page keeps the Tesseract text with the warning, and the interface asks the lawyer
to check amounts, dates and names against the original.

**With the demo provider** (since 2026-11-12,
[FU-30](follow-ups.md#fu-30-the-firms-ai-vision-switch-on-a-test-stack)) the same switches, budget check and trigger
apply, but the reading is simulated: every page that would go to vision gets a fixed text of the document's language,
whose first line marks it as demo output (`[DEMO]`, `[DEMÓ]`, `[डेमो]`; `backend/verdictum/ai/demo/vision_texts.json`),
with the method `vision` and an `ocr.vision` usage row at $0, so no budget alert fires. No image leaves the process.
It lets a test or demo stack show the firm switch, the upload hints and the *AI transcription* badge; it is not a
reading of the page, so keep the deployment switch off on a demo stack that shows scans as they are (the default).
On a demo stack with the switch on and without Tesseract, every scan of a firm whose own switch is on (the Hungarian
demo firms) gets that text, the demo seed's scanned invoice included.

## 9. Bootstrapping the first administrator

Run the CLI inside the backend image; it uses the same database settings as the API:

```bash
docker compose run --rm api python -m verdictum.cli create-admin \
    --firm-name "Példa Ügyvédi Iroda" --firm-slug pelda-iroda \
    --email admin@example.com --full-name "Teszt Admin" --mfa-required
```

The password is prompted twice. For automation, pipe it on standard input with `-T` (no TTY) and
`--password-stdin`; do not put it on the command line:

```bash
printf '%s\n' "$ADMIN_PASSWORD" | docker compose run --rm -T api \
    python -m verdictum.cli create-admin --firm-name "…" --firm-slug … --email … --full-name "…" --password-stdin
```

All options and the password policy are listed in [Development §7](development.md#7-creating-the-first-firm-and-administrator).
`--use-existing-firm` adds another administrator to an existing firm (also the recovery path if every
administrator of a firm has lost access).

For an Indian firm add `--legal-profile in`. It applies to a new firm only (the default is `hu`; an existing firm's
profile is changed in Admin → Settings). The firm gets the India profile's document languages (English, Hindi,
Marathi) and starts with vision OCR off ([§8.1](#81-scanned-hindi-and-marathi-documents-and-the-vision-fallback));
with `--install-defaults` it also gets the India categories and starter templates (audited as
`firm.defaults_installed`).

After signing in, the administrator must create at least one case type and one procedural stage before the
first case can be created. The CLI creates no taxonomy and no templates unless `--install-defaults` is given; an
administrator can also install the legal profile's defaults at any time (Settings → *Install missing defaults*).

### 9.1 Demo data (evaluation only)

On an evaluation stack (the local evaluation profile of `.env.example`), the opt-in `seed` service loads
fictional demo data instead: two Hungarian firms with users, categories, the four default templates and cases,
and the sample case from `samples/` with its documents, analyses, questions and drafts; and an Indian firm (India
legal profile) with the Indian sample case from `samples/in/` (English, Hindi and Marathi documents). The README screenshots were taken
from such a stack.

```bash
docker compose up -d --build                    # start the stack first
docker compose --profile demo run --rm seed     # or: make stack-seed
```

The service runs after `migrate`, uses the stack's database and document storage and mounts `samples/`
read-only. It processes the demo firms' documents itself, OCR included (the worker may pick up some of the
jobs; the seed never runs another firm's jobs), and prints the demo accounts and the sign-in URL when it is done.
The accounts are `admin@kovacs-tarsai.example`, `lawyer@kovacs-tarsai.example`,
`assistant@kovacs-tarsai.example`, in a second firm `admin@horvath-legal.example`, and in the Indian firm
`admin@deshpande-advocates.example`, `advocate@deshpande-advocates.example` and `clerk@deshpande-advocates.example`;
another account,
`toth.marton@kovacs-tarsai.example`, has two-step sign-in on with a secret that is never shown, so it is for
display only. All of them use the public password `Verdictum-Demo-2026!` when `VERDICTUM_PUBLIC_URL` is a
localhost address and no password is supplied. For a stack reachable under another name, supply your own. That
variable is not in the environment `docker-compose.yml` passes to the containers, and setting it in `.env` has
no effect. Pipe the password in, or export it in your shell and hand it over by name, so the value does not
appear on the command line:

```bash
docker compose --profile demo run --rm -T seed python -m verdictum.seed --password-stdin < password-file
# or
read -rs VERDICTUM_SEED_PASSWORD && export VERDICTUM_SEED_PASSWORD
docker compose --profile demo run --rm -e VERDICTUM_SEED_PASSWORD seed
```

Outside production the seed also adds an illustrative history: past working-day dates for its records, plausible
last sign-ins and labelled demo AI usage rows (model `claude-opus-5-5 (illustrative)`), so the usage report and
the dashboard show figures. These are demo figures, not real costs; `--no-history` switches this off, and a
production seed never adds it.

Safety rules (details in [Development §7.1](development.md#71-demo-data)):

- With `VERDICTUM_ENV=production` the seed refuses to run (exit code 2), and so does a run without any
  `VERDICTUM_ENV` against a database that is not SQLite. `docker-compose.yml` defaults to production when the
  variable is unset, so the evaluation profile must set `VERDICTUM_ENV=development`. `--allow-production`
  overrides this only together with a password other than the public one and a configuration that passes the
  API's production checks. **Never run the seed against a database with client data.**
- AI content is generated only with `VERDICTUM_LLM_PROVIDER=demo`, so the seed never causes API costs.
- It skips each demo set whose completion marker (audit event `seed.completed`) exists, so a stack seeded before
  the Indian set gets only the Indian firm; it reports an interrupted run (exit code 1) instead of taking it for
  finished, and refuses when a demo e-mail address (users or invitations) belongs to another account. To start
  over, `docker compose down -v` (this **deletes all data**), then `up -d` and the seed again.

## 10. Scaling

Verdictum v1 is designed for a single host serving small and mid-sized firms.

| Lever | How | Notes |
|---|---|---|
| API processes | `VERDICTUM_API_WORKERS` (default 2) | Sessions, rate limits and jobs live in PostgreSQL, so API processes are stateless. Raise the `api` memory limit accordingly: each process can also run `VERDICTUM_PDF_MAX_CONCURRENT` LibreOffice conversions at once ([§5.11](#511-pdf-export-of-drafts-libreoffice)) |
| Worker replicas | `docker compose up -d --scale worker=2` | Jobs are claimed with `SELECT … FOR UPDATE SKIP LOCKED`, so several workers do not take the same job. Not load-tested |
| Database connections | `POSTGRES_APP_CONNECTION_LIMIT` (default 80) | Each backend process has a pool of up to 20 connections (10 + 10 overflow). Keep `20 × (API processes + worker replicas)` plus a margin for CLI runs below the limit: the defaults (2 API processes + 1 worker) need up to 60; two worker replicas would reach 80. The variable is read only when the database is first initialised; on an existing database change it with `ALTER ROLE verdictum_app CONNECTION LIMIT <n>` as the superuser |
| Database | Raise the `db` memory limit, tune PostgreSQL | Managed PostgreSQL is possible but not part of this compose file |
| Throughput of AI work | Worker replicas; provider rate limits | Long analyses and drafts run in the worker; Q&A runs synchronously in the API |

Limits of the single-host design:

- The encrypted file store is a local Docker volume shared by `api` and `worker`. Running them on several hosts
  needs shared storage or another implementation of the `StorageBackend` protocol
  (`backend/verdictum/services/storage.py`); none exists yet.
- No load or performance tests have been run.

## 11. Backup and restore

### 11.1 What to back up

| Item | Contains | How |
|---|---|---|
| PostgreSQL | All metadata, **extracted document text** (pages, chunks), analysis results, drafts, users, audit log | `deploy/scripts/backup.sh` (`pg_dump`, custom format) |
| `storage` volume | Original files, already AES-256-GCM encrypted by the application | `deploy/scripts/backup.sh` (tar) |
| `VERDICTUM_MASTER_KEY` (and retired keys) | The root of all encryption | **Separately**, in a password manager or vault. Without it the files and MFA secrets cannot be decrypted; anyone with the key **and** a backup can read everything |
| `.env` | All secrets and configuration | Separately and securely, with the master key |
| `caddy_data` volume | Certificates and ACME account | Optional; Caddy can re-issue certificates (subject to CA rate limits) |

### 11.2 Running a backup

```bash
deploy/scripts/backup.sh      # or: make backup   (Linux, macOS or Git Bash; the db service must be running)
```

The script:

1. dumps the database as the superuser (the owner and app roles are subject to `FORCE ROW LEVEL SECURITY` and
   would see nothing) with `pg_dump --format=custom --compress=6`, and verifies it with `pg_restore --list`;
2. archives the document store from the running `api` container (or a one-off `worker` container) and verifies
   the tar;
3. optionally encrypts both files with `age` for `VERDICTUM_BACKUP_AGE_RECIPIENT` and removes the plaintext;
4. writes SHA-256 checksums;
5. deletes `verdictum-*` files older than `VERDICTUM_BACKUP_RETENTION_DAYS`.

Output in `VERDICTUM_BACKUP_DIR`: `verdictum-<UTC timestamp>-db.dump`, `verdictum-<UTC timestamp>-storage.tar`
(each with `.age` when encrypted) and `verdictum-<UTC timestamp>.sha256`.

Schedule it, for example with cron on the host (adjust the path):

```cron
30 2 * * *  cd /opt/verdictum && deploy/scripts/backup.sh >> /var/log/verdictum-backup.log 2>&1
```

Copy the backup files off the host. Use `age` encryption: the database dump contains document text and
personal data in plain form.

### 11.3 Restoring

From the header of `deploy/scripts/backup.sh`, into a **fresh** stack with the same `.env` (the init script
recreates the roles):

```bash
# decrypt first if needed:  age -d -i key.txt -o file file.age
docker compose up -d db
docker compose exec -T db pg_restore -U postgres -d verdictum --clean --if-exists --exit-on-error \
    < backups/verdictum-<ts>-db.dump
docker compose run --rm --no-deps -T --entrypoint tar worker -C /data -xf - \
    < backups/verdictum-<ts>-storage.tar
docker compose up -d
```

Then check `/api/ready`, sign in, and open a document (this proves that the master key matches the files).

During the local stack test, a backup was taken and the database dump was restored into a scratch database with
all policies and triggers intact. The document-store restore command above was **not** exercised in that test.
Run your own full restore drill (database **and** files, on a separate host) before go-live and periodically
afterwards.

## 12. Production readiness checklist

Deployment-specific items; the security checklist is in
[Security: production hardening checklist](security.md#production-hardening-checklist).

- [ ] `VERDICTUM_ENV=production`; the API starts without `Refusing to start` errors.
- [ ] Real domain in `VERDICTUM_SITE_ADDRESS`; certificate issued; HTTP redirects to HTTPS; ports 80/443 only.
- [ ] `VERDICTUM_ALLOWED_ORIGINS` and `VERDICTUM_PUBLIC_URL` are the exact `https://` origin.
- [ ] All secrets freshly generated; `.env` has mode 600; the master key is stored in a vault, separately from
      backups.
- [ ] AI provider chosen deliberately; for Bedrock, `boto3`/`botocore` added and a test call made; firm AI
      budget set; vision OCR decided per firm ([§8.1](#81-scanned-hindi-and-marathi-documents-and-the-vision-fallback)).
- [ ] E-mail decided: either `VERDICTUM_SMTP_*` set (SPF and DKIM for the sender domain, worker allowed to reach
      the mail server) so administrators get the AI budget alerts, or left off on purpose
      ([§5.10](#510-outgoing-e-mail-smtp)).
- [ ] Backups scheduled, encrypted with `age`, copied off the host, and a restore drill done.
- [ ] Log collection and monitoring of `/api/ready` and of job failures in place ([Operations](operations.md)).
- [ ] Firm bootstrapped with `--mfa-required`; taxonomy and templates created; demo provider switched off if real
      analysis is expected.
- [ ] The demo seed was never run against this database: no `kovacs-tarsai`, `horvath-legal` or
      `deshpande-advocates` firm and no `…@….example` demo accounts exist.
- [ ] Hungarian templates and AI prompts reviewed by a Hungarian lawyer before real use.
- [ ] For India-profile firms: the starter templates, the India prompts and the Hindi and Marathi interface
      reviewed by an Indian advocate and native speakers before real use (pending; see
      [Translations](translations.md)); the provider region and the DPDP position checked with Indian counsel
      (verify; [§8](#8-choosing-the-ai-provider-claude-api-or-amazon-bedrock)).

## 13. Known gaps

| Gap | Impact | Next step |
|---|---|---|
| ACME on a real public domain not exercised | Automatic certificates are expected to work (standard Caddy behaviour) but were not observed | Test on the target host before go-live |
| Bedrock dependencies missing from the image | `bedrock` with AWS credentials will fail at the first call | Add `anthropic[bedrock]` (or `boto3`/`botocore`) and test |
| No hashed lock file for Python dependencies | The backend image resolves the `pyproject.toml` lower bounds at build time (wheels only), so rebuilds can pick up newer versions | Add a hashed lock file (for example `uv` or `pip-tools`) |
| `VERDICTUM_SEED_PASSWORD` is not passed to the `seed` service | A value in `.env` is ignored; supply the password with `--password-stdin` or `-e VERDICTUM_SEED_PASSWORD` (the public demo password is used only for a localhost `VERDICTUM_PUBLIC_URL`) | Add the variable to the `seed` service's `environment` in `docker-compose.yml` |
| Memory and threads of the PDF export not measured | Up to four LibreOffice processes at once with the defaults may come close to the `api` container's memory and PID limits ([§5.11](#511-pdf-export-of-drafts-libreoffice)) | Measure `docker stats` during parallel PDF exports on the target host; adjust `mem_limit` or `VERDICTUM_PDF_MAX_CONCURRENT` |
| Single host only | No shared file storage, no high availability | Object-storage `StorageBackend`, managed PostgreSQL |
| E-mail sent to a real mail server not exercised | The SMTP code is tested against a fake `smtplib` only; delivery, spam filtering and a provider's STARTTLS or sign-in rules were not observed | Send a test alert through the chosen provider before go-live ([§5.10](#510-outgoing-e-mail-smtp)) |
| `backups/` not in `.gitignore` | Backups written into the repository folder could be committed by mistake | Use a `VERDICTUM_BACKUP_DIR` outside the repository; add `backups/` to `.gitignore` |
| Trivy image scanning runs only in CI | New critical CVEs in base images can appear between builds | Rebuild regularly; Dependabot proposes base-image updates |
| Hindi and Marathi OCR measured on synthetic pages only | Accuracy on real Indian scans (stamps, handwriting, poor photocopies) is unknown, and the confidence threshold does not catch every poor reading | Measure on real scans; switch the vision fallback on for firms with poor scans ([§8.1](#81-scanned-hindi-and-marathi-documents-and-the-vision-fallback)) |
| A missing Tesseract model does not fail ingestion | Outside the image, a Hindi or Marathi scan is read with `eng` alone and stored as low-confidence Latin text | The image build and CI check the models (five in the image); the worker logs `ocr.language_pack_missing`; run the OCR self-test ([Operations §3.1](operations.md#31-ocr-language-packs-and-the-self-test)) |
