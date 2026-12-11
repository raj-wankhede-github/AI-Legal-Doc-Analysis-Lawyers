# HTTP API reference

This is the reference for the Verdictum backend API: every endpoint, who may call it, what it expects and returns, and which errors it can raise. It was written from the code in `backend/verdictum/api/`, `backend/verdictum/api/deps.py`, `backend/verdictum/errors.py` and the services the routers call.

- **Base path:** `/api`. All bodies are JSON (`application/json`) except the document upload (`multipart/form-data`), the DOCX exports and the audit CSV export.
- **Size:** 78 operations, counted from the OpenAPI schema of `create_app()` on 2026-11-04. The Hindi, Marathi and India
  legal-profile work added two of them, `PATCH /api/documents/{document_id}` and
  `POST /api/admin/settings/install-defaults` (71 before), and new fields on existing ones
  ([1.11](#111-languages-and-legal-profiles)); the firm's AI model settings added `GET` and
  `PATCH /api/admin/ai-settings` on 2026-10-28 ([2.11](#211-administration-apiadmin)); switching between several
  signed-in accounts added `GET /api/auth/accounts`, `POST /api/auth/accounts/switch` and `POST /api/auth/logout-all` on
  2026-11-04 ([2.2](#22-authentication-and-account-apiauth); 75 before).
- **Interactive docs:** Swagger UI at `/api/docs` and the schema at `/api/openapi.json`. Both exist only when `VERDICTUM_ENV` is not `production` (`backend/verdictum/main.py`).
- **Clients:** the React SPA is the only client. Its typed wrappers live in `frontend/src/api/*.ts`, and its request helper (cookies, CSRF header, error parsing) is `frontend/src/api/client.ts`.
- **Same origin only:** the API sends no CORS headers. In development the Vite dev server proxies `/api` to the backend (`frontend/vite.config.ts`); in the Docker deployment Caddy serves the SPA and forwards `/api/*` to the API container (`deploy/Caddyfile`).

Related documents: [Security](security.md) (threat model and controls), [Workflows](workflows.md) (how the endpoints fit together), [Data model](data-model.md) (the JSON shapes behind analysis results and draft versions), [AI pipeline](ai-pipeline.md) (what happens inside the AI endpoints).

---

## Contents

1. [Conventions](#1-conventions)
   - [Authentication and sessions](#11-authentication-and-sessions)
   - [Access levels](#12-access-levels)
   - [CSRF and Origin checks](#13-csrf-and-origin-checks)
   - [Authorization and tenant isolation](#14-authorization-and-tenant-isolation)
   - [Request bodies and size limits](#15-request-bodies-and-size-limits)
   - [Pagination and lists](#16-pagination-and-lists)
   - [Rate limits](#17-rate-limits)
   - [Error envelope](#18-error-envelope)
   - [Response headers](#19-response-headers)
   - [Asynchronous operations](#110-asynchronous-operations)
   - [Languages and legal profiles](#111-languages-and-legal-profiles)
2. [Endpoint reference](#2-endpoint-reference)
   - [Health](#21-health)
   - [Authentication and account](#22-authentication-and-account-apiauth)
   - [Invitations (public)](#23-invitations-public-apiinvitations)
   - [Directory, taxonomy and metadata](#24-directory-taxonomy-and-metadata)
   - [Cases and members](#25-cases-and-members)
   - [Hearing diary and calendar (India profile)](#251-hearing-diary-and-calendar-india-profile)
   - [Documents and search](#26-documents-and-search)
   - [Guided analysis](#27-guided-analysis)
   - [Questions and answers](#28-questions-and-answers)
   - [Templates](#29-templates)
   - [Drafts](#210-drafts)
   - [Administration](#211-administration-apiadmin)
3. [Error code catalogue](#3-error-code-catalogue)
4. [Background error and warning codes](#4-background-error-and-warning-codes)
5. [Audit actions](#5-audit-actions)
6. [Where the API is tested](#6-where-the-api-is-tested)

---

## 1. Conventions

### 1.1 Authentication and sessions

Authentication uses **server-side opaque sessions** carried in cookies. There are no bearer tokens and no JWTs (see `backend/verdictum/security/sessions.py`).

| Cookie | Content | Flags | Purpose |
|---|---|---|---|
| `vd_session` | 256-bit random token. The database stores only `sha256(token)`. | `HttpOnly`, `SameSite=Strict`, `Path=/`, `Secure` when `VERDICTUM_COOKIE_SECURE=true`, browser-session lifetime | Identifies the session |
| `vd_csrf` | `base64url(HMAC-SHA256(csrf_key, session_id))` | readable by JavaScript, `SameSite=Strict`, `Path=/`, `Secure` as above | Echoed in the `X-CSRF-Token` header |
| `vd_accounts` | The raw tokens of up to two **background** accounts, most recently active first, joined with `.`. Set only while the browser holds more than one account; deleted when none is left | `HttpOnly`, `SameSite=Strict`, **`Path=/api`** (sent with API requests only), `Secure` as above, browser-session lifetime | The other accounts signed in in this browser ("Switch account", since 2026-11-04) |

`vd_session` and `vd_csrf` always belong to the browser's **active** account. A browser can be signed in to up to
three accounts at once (`MAX_ACCOUNTS_PER_BROWSER` in `backend/verdictum/security/accounts.py`), also of different
firms, with one active account for the whole browser: switching moves every tab to the other account
([ADR 0017](adr/0017-multiple-signed-in-accounts-per-browser.md)). The server never trusts `vd_accounts`: a value
longer than 1,024 characters is ignored, tokens that do not look like session tokens, repeats and the active token
are dropped, at most two are kept, and a token counts only while its session is valid, its user active and still in
the session's firm, its second factor complete and its user not signed in already. Expired sessions and sessions of
deactivated users found there are revoked; whatever was dropped leaves the cookie the next time a response rewrites
it.

Session lifetime:

| Rule | Default | Setting |
|---|---|---|
| Idle timeout. `last_seen_at` is refreshed at most once a minute. | 30 minutes | `VERDICTUM_SESSION_IDLE_MINUTES` |
| Absolute lifetime, counted from login. Rotation keeps the original expiry. | 12 hours | `VERDICTUM_SESSION_ABSOLUTE_HOURS` |

- **Rotation:** the session token is rotated after MFA verification, after MFA enrolment and after a password change.
- **Other sessions:** MFA enrolment and a password change also revoke every *other* session of the user. Background
  accounts of other users in the same browser are not touched.
- **Expiry response:** an expired session gets `401 session_expired` and is revoked. A missing or unknown session gets `401 not_authenticated`.
- **Kept alive by use:** each background account keeps its own idle and absolute expiry, but whenever a request
  refreshes the active session's `last_seen_at` (at most once a minute), every background session of `vd_accounts` that
  is still valid gets the same `last_seen_at`. An idle-expired or revoked session is never revived, and the absolute
  expiry never moves (the product owner's decision of 2026-11-04). Listing the accounts (`GET /api/auth/accounts`) is
  not use.

### 1.2 Access levels

The *Access* column of the endpoint tables uses these levels. They correspond to the dependencies in `backend/verdictum/api/deps.py`.

| Level | Dependency | Meaning |
|---|---|---|
| **Public** | none | No session needed. |
| **Session (pending ok)** | `get_auth_allow_pending` | Any valid session, even if MFA verification or firm-mandated MFA enrolment is still pending. |
| **Session (enrolment ok)** | `get_auth_allow_enrollment` | Valid session with MFA verified (if the user has MFA). Firm-mandated enrolment may still be pending. |
| **Full** | `get_auth` | Fully authenticated: MFA verified, and enrolled if the firm requires MFA. |

How a **Full** endpoint fails before it runs:

- `401 not_authenticated` / `401 session_expired`: no valid session.
- `403 mfa_required`: the session still needs its second factor.
- `403 mfa_enrollment_required`: the firm requires MFA and the user has not enrolled.

The SPA reacts to these codes: the request helper broadcasts them (`frontend/src/api/client.ts`), the auth provider reloads `GET /api/auth/me`, and `RequireAuth` redirects to `/login`, `/login/mfa` or `/account/security` (`frontend/src/auth/RequireAuth.tsx`).

Each authenticated request (every level except **Public**) also does these things, in this order:

- Scopes the database session to the caller's firm through `set_tenant`, which feeds PostgreSQL row-level security (see [Security](security.md)).
- Records the user id for the access log.
- **Stale-tab guard:** when the request carries `X-Verdictum-User` and its value is not the id of the active account's
  user (a malformed or empty value counts as another user), it fails with `409 account_changed`, before the CSRF check,
  so a tab that still shows an account the browser has switched away from learns why. A request without the header is
  not checked. The SPA sends the id of the user it shows with every request except those that ask who is signed in (`GET
  /api/auth/me`, `GET /api/auth/accounts`); on `409 account_changed` it reloads `me` and the account list and moves the
  tab to the dashboard of the account now signed in. The header is a consistency check for the browser's tabs, not an
  access control: it never grants anything.
- Checks CSRF on unsafe methods (next section).
- Refreshes `last_seen_at` (at most once a minute), and with it the background accounts of `vd_accounts`
  ([1.1](#11-authentication-and-sessions)).

### 1.3 CSRF and Origin checks

Two independent layers protect state-changing requests (`POST`, `PUT`, `PATCH`, `DELETE`):

1. **Origin check (every unsafe request, including public ones such as login).** This runs in `backend/verdictum/security/middleware.py`.
   - The `Origin` header must be in `VERDICTUM_ALLOWED_ORIGINS`.
   - If there is no `Origin`, the `Referer`'s origin must be in the list.
   - Otherwise the request fails with `403 origin_rejected` before it reaches a router.
2. **CSRF token (every unsafe request on an authenticated endpoint).** This runs in `backend/verdictum/api/deps.py` and `backend/verdictum/security/csrf.py`.
   - The `X-CSRF-Token` header must equal the HMAC of the *server-side* session id.
   - Otherwise the request fails with `403 csrf_failed`.
   - A token planted by an attacker, or copied from another session, never validates.
   - A `vd_csrf` cookie that is missing or no longer matches the session (damaged, or signed before a master-key rotation) is set again by `GET /api/auth/me`, so reloading the app repairs `403 csrf_failed` ([2.2](#22-authentication-and-account-apiauth)).

The two public unsafe endpoints, `POST /api/auth/login` and `POST /api/invitations/{token}/accept`, have no session yet.
They rely on the Origin check and on `SameSite=Strict` cookies. `POST /api/auth/accounts/switch` and
`POST /api/auth/logout-all` have no auth dependency either (they act only on the session cookies the request carries):
they require the `X-CSRF-Token` of the active session while that session is valid, and otherwise rely on the Origin
check and `SameSite=Strict`, like login. In the tables below, **CSRF = yes** means the `X-CSRF-Token` header is
required.

### 1.4 Authorization and tenant isolation

**Firm roles** (`users.role`, checked with `require_firm_role`):

| Role | What the role itself allows |
|---|---|
| `admin` | Everything under `/api/admin/*`, template writes, case creation |
| `lawyer` | Case creation |
| `assistant` | Neither of the above |

Case content is governed by case roles. Any firm role can hold any case role.

**Case roles** (`case_members.role`, checked with `get_case_for_user` and `load_case_scoped`) rank `viewer < editor < owner`. "editor+" means editor or owner.

**404 versus 403.** The API never reveals whether an object exists to someone who may not see it:

| Situation | Response |
|---|---|
| Object belongs to another firm | `404 not_found` |
| Object does not exist | `404 not_found` |
| Case content requested without case membership | `404 not_found` |
| Case is visible to the caller but the role is too low | `403 forbidden` |

**Firm admins without membership.** A firm admin sees every case's *metadata*: `GET /api/cases`, `GET /api/cases/{id}`, and member management. They get `404` on case *content* (documents, analyses, Q&A, drafts) until they add themselves as a member. That addition is audited.

**Tenant scope.** Every query filters on `firm_id`. On PostgreSQL, row-level security enforces the same boundary a second time on the tenant tables (cases, members, documents, pages, chunks, analysis runs, Q&A, templates, drafts, versions, taxonomy, AI usage, audit events). The tables that must be read before the tenant is known (`firms`, `users`, `auth_sessions`, `invitations`, `rate_limit_buckets`, `jobs`) are exempt from RLS and rely on the application filter alone (`backend/alembic/versions/`). See [Security](security.md) and the [ADR index](adr/README.md).

### 1.5 Request bodies and size limits

**Request bodies:**

- **Strict bodies.** Request models derive from `StrictRequest` (`backend/verdictum/schemas/common.py`), so unknown fields are rejected with `422 validation_error`. Single-line text fields are cleaned by per-field validators (control characters removed, whitespace trimmed). Multi-line fields keep their newlines.
- **Partial updates.** `PATCH` bodies change only the fields that are present. The meaning of `null` differs per endpoint:
  - `PATCH /api/cases/{id}`: `null` clears an optional field; `null` on `title`, `case_type`, `procedural_stage`, `status` or `content_language` returns `422` with `"must not be null"`.
  - `PATCH /api/admin/settings`: `monthly_ai_budget_usd: null` removes the budget (unlimited); `null` on `name`, `mfa_required`, `legal_profile`, `default_content_language` or `ocr_vision_fallback` returns `422`, and so does an empty body.
  - `PATCH /api/documents/{id}` takes exactly one field, `content_language`, and it is required.
  - `PATCH /api/auth/me` and `PATCH /api/drafts/{id}`: `null` means "leave unchanged"; a body that changes nothing is rejected only by the drafts endpoint (`empty_update`).
  - `PATCH /api/admin/users/{id}` needs at least one of `role`, `is_active` and `email` (`null` = unchanged); `PATCH /api/admin/taxonomy/{id}` needs at least one field and rejects `null` values (`422`).

**Size limits**, enforced on both the declared `Content-Length` and the bytes actually streamed (chunked bodies cannot bypass them):

| Body | Limit | Error |
|---|---|---|
| JSON and any non-multipart body | `VERDICTUM_MAX_JSON_BODY_BYTES` (default 1 MiB) | `413 payload_too_large` |
| `multipart/form-data` (upload) | `VERDICTUM_MAX_UPLOAD_MB` + 1 MiB at the middleware | `413 file_too_large` |
| The uploaded file itself | `VERDICTUM_MAX_UPLOAD_MB` (default 25 MB), exact byte cap while spooling | `413 file_too_large` (`details.max_bytes`) |
| Malformed `Content-Length` | n/a | `400 bad_request` |

In the Docker deployment Caddy enforces its own limits first: uploads up to `VERDICTUM_PROXY_MAX_UPLOAD` (default 30 MB) and other `/api` bodies up to 2 MB. Caddy answers in the same error envelope (`413 file_too_large` or `413 payload_too_large`), and it reports an unreachable API (upstream 502–504) as `503 service_unavailable`. These edge errors carry Caddy's own UUID as `request_id` ([Deployment §6](deployment.md#6-tls-and-the-caddy-edge)).

Field limits for each endpoint are listed in its details below.

### 1.6 Pagination and lists

- **Offset pagination.** Three lists use `?limit=&offset=` (`limit` 1–200, default 50; `offset` ≥ 0) and return `{"items": [...], "total": n}`:
  - `GET /api/cases`
  - `GET /api/admin/audit`
  - `GET /api/admin/jobs`
- **Limit only.** `GET /api/cases/{id}/analyses` and `GET /api/cases/{id}/qa` take `?limit=` (1–200, default 100) without an offset and return a plain array, newest first.
- **Search.** `GET /api/cases/{id}/search` and `GET /api/search` take `?limit=` (1–50, default 20) and return `{"items": [...], "ignored_words": [...]}` without a total. The web client asks for 21 hits of a case and shows 20, so it can say "First 20 results" when more passages match; across the cases it asks for 31 and shows 30.
- **Plain arrays.** All other list endpoints return a plain JSON array without paging.

### 1.7 Rate limits

Rate limits use fixed windows stored in the database (`backend/verdictum/security/rate_limit.py`), so they need no Redis.

- **When counted:** the route-level limits (`ai`, `upload`, `pdf-export`) are counted right after authentication, before the handler runs, so a request that is later rejected (for example with `403` or `409`) still uses up one unit. The other limits are counted inside the handler; the login limits count failed attempts only.
- **When exceeded:** the response is `429` with a `Retry-After` header and `details.retry_after` in seconds.
- **Switch:** `VERDICTUM_RATE_LIMIT_ENABLED=false` disables these counters. The per-account login lockout keeps working, because it is stored on the user row.

| Bucket | Limit | Keyed on | Endpoints | Code |
|---|---|---|---|---|
| `ai` (shared) | 30 per hour | user | `POST /cases/{id}/analyses`, `POST /cases/{id}/qa`, `POST /cases/{id}/drafts`, `POST /drafts/{id}/revise` | `rate_limited` |
| `upload` | 100 per hour | user | `POST /cases/{id}/documents`, `PATCH /documents/{id}` (one shared bucket: a language change processes the document again, OCR included) | `rate_limited` |
| `login:ip` | 20 failed attempts per 15 min | client IP | `POST /auth/login` | `too_many_attempts` |
| `login:unknown` | 5 attempts per 15 min | hash of an e-mail with no active account | `POST /auth/login` | `too_many_attempts` |
| Account lockout (user row) | 5 consecutive failures lock the account for 15 min. Each further failure doubles the lock, up to 4 h. | account | `POST /auth/login` | `too_many_attempts` |
| `mfa:session` | 10 per 15 min | session | `POST /auth/mfa/verify` | `too_many_attempts` |
| `mfa:user` | 20 per 15 min | user | `POST /auth/mfa/verify`; `/mfa/enable`, `/mfa/disable` and `/mfa/recovery-codes` use the same bucket | `too_many_attempts` (verify), `rate_limited` (enable, disable, new recovery codes) |
| `mfa-setup:user` | 10 per 15 min | user | `POST /auth/mfa/setup` | `rate_limited` |
| `password:user` | 5 per 15 min (every request counts, successful changes included) | user | `POST /auth/password` | `rate_limited` |
| `invite-view:ip` | 30 per 15 min | client IP | `GET /invitations/{token}` | `rate_limited` |
| `invite-accept:ip` | 10 per 15 min | client IP | `POST /invitations/{token}/accept` | `rate_limited` |
| `invite-create:user` | 30 per hour | admin | `POST /admin/invitations` | `rate_limited` |
| `calendar-feed:ip` | 120 per 15 min (every fetch counts, unknown tokens included) | client IP | `GET /calendar/{token}.ics` | `rate_limited` |
| `hearing-feed:user` | 10 per hour | user | `POST /hearings/feed` | `rate_limited` |
| `audit-export:user` | 30 per hour | admin | `GET /admin/audit/export.csv` | `rate_limited` |
| `usage-export:user` | 30 per hour | admin | `GET /admin/usage/export.csv` | `rate_limited` |
| `pdf-export` | 60 per hour (since 2026-12-11) | user | `GET /drafts/{id}/versions/{n}/export.pdf`, both modes (each request runs LibreOffice; Word exports are not limited) | `rate_limited` |

`too_many_attempts` is reserved for the sign-in path (login, MFA verification). The SPA words it as a temporary account lock, which matches the per-account lockout and, on purpose, the login limits that must not reveal whether an account exists. Invitation acceptance (no account exists yet) and the limits of the signed-in account actions (password change, MFA setup, enable and disable) lock nothing, so they answer `rate_limited`. The SPA shows `Retry-After` as a duration in the UI language, rounded up: seconds under a minute, minutes under 90 minutes, then hours ("try again in 15 minutes").

The client IP is the socket peer. `X-Forwarded-For` is honoured only when `VERDICTUM_TRUST_PROXY_HEADERS=true`; the client address is then the `VERDICTUM_TRUSTED_PROXY_COUNT`-th entry from the right, because entries further left are supplied by the client (`backend/verdictum/security/request_info.py`).

### 1.8 Error envelope

Every non-2xx response has the same shape (`backend/verdictum/errors.py`):

```json
{
  "error": {
    "code": "version_conflict",
    "message": "The draft has a newer version; reload it and apply your changes again",
    "details": { "current_version_no": 3 }
  },
  "request_id": "9f0c2d4e7a1b4c3d8e5f6a7b8c9d0e1f"
}
```

**Fields:**

- `code` is a stable snake_case identifier. Clients branch on it.
- `message` is English and safe to display. The SPA shows a translated text per `code` instead (`frontend/src/i18n/locales/{en,hu,hi,mr}/errors.json`).
- `details` is either `null` or an object whose shape depends on the code (see the [catalogue](#3-error-code-catalogue)).
- `request_id` matches the `X-Request-ID` response header and the server's log lines.

**Validation errors** (`422 validation_error`) from request parsing carry two keys:

- `details.fields`: field path mapped to a list of messages.
- `details.errors`: a list of `{field, type, msg}` entries.

Service-level validation errors carry only `details.fields`, often with short machine codes such as `["invalid_key"]` or `["no_changes"]`. Input values are never echoed back, because they may contain passwords or document text.

**Unexpected errors** become `500 internal_error` with a generic message. No stack trace, SQL or document text is ever returned.

**Starlette fallbacks.** Errors raised by Starlette itself are mapped to codes as well: `404 not_found` for unknown paths, `405 method_not_allowed`, `415 unsupported_media_type`, and so on.

### 1.9 Response headers

`SecurityMiddleware` adds these headers to every response:

| Header | Value / behaviour |
|---|---|
| `X-Request-ID` | Echoes a well-formed incoming `X-Request-ID` (8–64 characters from `[A-Za-z0-9._-]`), otherwise a new id |
| `Content-Security-Policy` | `default-src 'self'; …; frame-ancestors 'none'; object-src 'none'`. A relaxed policy applies to the dev-only Swagger UI. |
| `X-Content-Type-Options`, `X-Frame-Options`, `Referrer-Policy`, `Permissions-Policy`, `Cross-Origin-Opener-Policy`, `Cross-Origin-Resource-Policy` | Hardened static values |
| `Strict-Transport-Security` | Only when `VERDICTUM_COOKIE_SECURE=true` |
| `Cache-Control: no-store`, `Pragma: no-cache` | On every `/api` response; `Cache-Control: private, no-store` on the calendar subscription feed `/api/calendar/…` |

### 1.10 Asynchronous operations

Long-running work runs in the background worker, using PostgreSQL (or SQLite in development) as the job queue. See [Workflows](workflows.md#3-state-machines) for the state machines.

| Operation | HTTP answer | How to follow progress |
|---|---|---|
| Document upload | `201`, document `status: "uploaded"` | Poll `GET /cases/{id}/documents` or `GET /documents/{id}`. The SPA polls every 2 s until `ready` or `failed`. |
| Document language change (`PATCH /documents/{id}`) | `200`, document `status: "uploaded"` (unchanged when the language is the stored one) | As for an upload |
| Guided analysis step | `202`, run `status: "queued"` | Poll `GET /cases/{id}/analyses` or `GET /analyses/{id}` (SPA: every 2 s while active) |
| Draft generation / revision | `202`, `generation_state: "running"` | Poll `GET /drafts/{id}` for `generation_progress {done,total}` (SPA: every 2 s) |
| Q&A | `200` with the answer | Synchronous: the request waits for the model |

Jobs run only when a worker is running. That can be `python -m verdictum.worker`, the `worker` service in `docker-compose.yml`, or `VERDICTUM_WORKER_EMBEDDED=true` for development.

### 1.11 Languages and legal profiles

Four language terms appear across the API. What each code means lives in code (`backend/verdictum/languages.py`); rows and requests carry only the codes.

| Term | Values | Where it appears |
|---|---|---|
| Legal profile | `hu` (Hungary), `in` (India) | `firm.legal_profile` in `GET /api/auth/me`, `GET`/`PATCH /api/admin/settings` |
| Content language | `hu`, `en`, `hi`, `mr` | Documents (upload field `language`, `content_language`), cases (`content_language`), templates (`language`), search hits (`language`), the firm's `default_content_language` |
| Allowed languages per profile | `hu`: documents `hu`, `en`; output `hu`. `in`: documents and output `en`, `hi`, `mr` (default `en`) | `firm.document_languages` and `firm.output_languages` in `GET /api/auth/me`. Uploads and document language changes must use a document language; cases, templates and the firm default must use an output language |
| Output language | `hu`, `en`, `hi`, `mr` | The language the AI writes in. Not a request field: the server derives it (`languages.output_language_for`). Hungarian-profile firms: always `hu`. India-profile firms: analysis and Q&A use the case language; drafting uses the template language when the profile allows it, else the case language; anything else gives `en`. The offline demo provider is the exception for analyses: it writes those of India-profile firms in English whatever the case language ([AI pipeline §4.4](ai-pipeline.md#44-legal-profiles-and-languages)) |
| UI locale | `en` (default), `hu`, `hi`, `mr` | `locale` of `PATCH /api/auth/me`, the invitation accept and the admin user list. It changes only the interface language, never AI output |

A value outside the four codes fails request parsing (`422 validation_error`). A valid code that the firm's profile does not allow gives `422 validation_error` with the field code `invalid_language` (for example `details.fields.content_language = ["invalid_language"]`). The upload field `language` and the body of `PATCH /api/documents/{document_id}` take any string and answer `invalid_language` for unknown codes too.

---

## 2. Endpoint reference

**Columns of the summary tables:**

- **Access:** the level from [1.2](#12-access-levels), plus any firm or case role requirement.
- **CSRF:** whether `X-CSRF-Token` is required.
- **Limit:** the rate-limit bucket from [1.7](#17-rate-limits).
- **OK:** the success status.

Each table is followed by per-endpoint details: key request fields, the response, notable errors, and the audit action. The auth-level errors from [1.2](#12-access-levels) (`401`, `403 mfa_*`, `403 csrf_failed`, `403 origin_rejected`) and `422 validation_error` can occur on every authenticated endpoint and are not repeated.

### 2.1 Health

Router: `backend/verdictum/api/health.py`

| Method | Path | Access | CSRF | Limit | OK |
|---|---|---|---|---|---|
| GET | `/api/health` | Public | — | — | 200 |
| GET | `/api/ready` | Public | — | — | 200 |

- **`GET /api/health`** is the liveness probe. It returns `{"status": "ok"}` without touching the database.
- **`GET /api/ready`** is the readiness probe. It runs `SELECT 1` and returns `{"status": "ok", "db": "ok"}`, or `503 service_unavailable` when the database is unreachable. It reveals nothing internal.

### 2.2 Authentication and account (`/api/auth`)

Router: `backend/verdictum/api/auth.py` · Schemas: `backend/verdictum/schemas/auth.py`

| Method | Path | Access | CSRF | Limit | OK |
|---|---|---|---|---|---|
| POST | `/api/auth/login` | Public | no (Origin only) | `login:ip`, `login:unknown`, lockout | 200 |
| POST | `/api/auth/mfa/verify` | Session (pending ok) | yes | `mfa:session`, `mfa:user` | 200 |
| POST | `/api/auth/logout` | Session (pending ok) | yes | — | 204 |
| POST | `/api/auth/logout-all` | Public (the browser's session cookies) | while signed in | — | 204 |
| GET | `/api/auth/accounts` | Public (the browser's session cookies) | — | — | 200 |
| POST | `/api/auth/accounts/switch` | Public (the browser's session cookies) | while signed in | — | 200 |
| GET | `/api/auth/me` | Session (pending ok) | — | — | 200 |
| PATCH | `/api/auth/me` | Full | yes | — | 200 |
| GET | `/api/auth/me/advocate-profile` | Full | — | — | 200 |
| PUT | `/api/auth/me/advocate-profile` | Full | yes | — | 200 |
| POST | `/api/auth/password` | Full | yes | `password:user` | 204 |
| POST | `/api/auth/mfa/setup` | Session (enrolment ok) | yes | `mfa-setup:user` | 200 |
| POST | `/api/auth/mfa/enable` | Session (enrolment ok) | yes | `mfa:user` | 200 |
| POST | `/api/auth/mfa/disable` | Full | yes | `mfa:user` | 204 |
| POST | `/api/auth/mfa/recovery-codes` | Full | yes | `mfa:user` | 200 |
| GET | `/api/auth/sessions` | Full | — | — | 200 |
| DELETE | `/api/auth/sessions/{session_id}` | Full | yes | — | 204 |

**`POST /api/auth/login`**

- **Body:** `{email, password, add_account?}`. `add_account` (default `false`) signs in to one more account and keeps
  the current one signed in in the background ("Add another account", since 2026-11-04).
- **Returns:** `{mfa_required: bool, user: Me | null}` and sets `vd_session` and `vd_csrf` for the new account, which
  becomes the browser's active account.
- **The session the browser already held:**
  - without `add_account` (a plain sign-in), it is revoked, as before; background accounts stay signed in;
  - with `add_account`, it moves to the front of `vd_accounts` when it is valid, has finished its second factor and
    belongs to another user; otherwise (MFA still pending, the same user, expired) it is revoked as before;
  - either way, a background session of the user who signs in is revoked and leaves `vd_accounts`, so no user is signed
    in twice in one browser.
- **MFA users:** when the user has MFA, `mfa_required` is `true`, `user` is `null`, and the new session can only call
  the "pending ok" endpoints until `POST /mfa/verify`. With `add_account` the previous account waits in the background
  meanwhile; cancelling the second step (`POST /logout`) makes it active again.
- **Errors:**
  - `409 account_limit_reached` with `details = {max_accounts: 3}`: `add_account` while the browser already holds three
    valid accounts (the active one, MFA-pending or not, plus the background ones). It is checked **before** the
    password: no Argon2 verification, no audit row, no rate-limit or lockout count, so a wrong password gets the same
    answer; it reveals only the browser's own state. Signing out of one account frees a place.
  - `401 invalid_credentials`: unknown e-mail, inactive account or wrong password. The three cases give the same answer, and an Argon2 verification always runs so timing does not reveal accounts.
  - `429 too_many_attempts` with `Retry-After`: account locked, IP limit reached, or unknown-address limit reached.
- **Audit:** `auth.login.success`, `auth.login.failure`, `auth.login.locked`. For an MFA user the correct password is
  recorded as `auth.login.mfa_pending` and does not change `last_login_at`; `auth.login.success` and `last_login_at`
  follow only after `POST /mfa/verify`, so a password used without the second factor never looks like a sign-in.
  With `add_account`, the sign-in's own row (`auth.login.success`, or `auth.login.mfa_pending` for an MFA user) also
  carries `add_account: true` in its details.

**`POST /api/auth/mfa/verify`**

- **Body:** `{code}`. Either a 6-digit TOTP or a recovery code (`xxxx-xxxx`); 6–32 characters.
- **Behaviour:** TOTP steps and recovery codes are single use.
- **Returns:** `{user: Me}` after rotating the session.
- **Errors:** `409 mfa_not_pending`, `400 invalid_mfa_code`, `429 too_many_attempts`.
- **Audit:** `auth.mfa.verified` (with the method and the number of recovery codes left), then `auth.login.success`
  (`{mfa_pending: false, mfa_method}`), which also sets the user's `last_login_at`; `auth.mfa.failure`.

**`POST /api/auth/logout`**

- **Behaviour:** signs out of the **active** account only: revokes its session. Then, if a valid background account is
  left in `vd_accounts`, the first one becomes the active account (`vd_session` and `vd_csrf` are set to it,
  `vd_accounts` is rewritten, and its `last_seen_at` is set to now); otherwise `vd_session`, `vd_csrf` and `vd_accounts`
  are cleared. Background accounts that are no longer valid are skipped and pruned. The answer is `204` either way; the
  SPA asks `GET /api/auth/me` which account, if any, is signed in now.
- **Errors:** `401` when the session had already ended, `403 csrf_failed`, `409 account_changed` when `X-Verdictum-User`
  names a user other than the active account's (a stale tab: nothing is signed out).
- **SPA:** the sign-out is confirmed, and local state cleared, only after `204` or `401`. On `403 csrf_failed` the SPA
  calls `GET /api/auth/me` (which re-issues `vd_csrf`) and repeats the logout once. Any other failure (offline, `5xx`)
  keeps the user signed in and says that sign-out failed, because the session is still valid. When another account took
  over, the SPA stays in the application as that account ("Signed out of {old}. You are now signed in as {new}.");
  otherwise it goes to the sign-in page.
- **Audit:** `auth.logout` in the signed-out account's firm; when the next account takes over, also
  `auth.account.switched` in that account's firm, with `details = {accounts: n, reason: "sign_out"}` (`n` is the number
  of accounts still signed in).

**`POST /api/auth/logout-all`**

- **Behaviour:** "Sign out of all accounts": revokes the active session and every background session the browser holds
  (valid or not yet revoked) and clears `vd_session`, `vd_csrf` and `vd_accounts`. Sessions of the same users in other
  browsers stay. Idempotent: `204` also when the browser held nothing.
- **CSRF:** required while the active session is valid (`403 csrf_failed`); without a valid active session the Origin
  check applies, as for login. No auth dependency, so nothing else can stand in the way of signing out.
- **Audit:** one `auth.logout` per valid session it ends, in that account's own firm, with
  `details = {all_accounts: true}`. An expired session it finds is revoked without an audit row, as the auth dependency
  does.

**`GET /api/auth/accounts`**

- **Returns:** `{accounts: BrowserAccount[], max_accounts: 3}`, where `BrowserAccount` =
  `{session_id, user_id, full_name, email, role, firm: {id, name, legal_profile}, active, mfa_pending}`. The active
  account comes first (also while its second factor is pending, with `mfa_pending: true`), then the background accounts,
  most recently active first. Without session cookies the list is empty (`200`, not `401`).
- **Effects:** revokes the expired sessions, and the sessions of deactivated users, that it finds, and rewrites
  `vd_accounts` when it dropped anything. It changes no `last_seen_at`: looking is not use.
- **Use:** the user menu's *Switch account* entries and the "Continue as" entries of the sign-in page.

**`POST /api/auth/accounts/switch`**

- **Body:** `{session_id}`, the `session_id` of a background account from `GET /api/auth/accounts`.
- **Behaviour:** makes that account the browser's active account, for every tab: `vd_session` gets its token and
  `vd_csrf` its CSRF token (no token rotation), its `last_seen_at` is set to now, and the previous active account moves
  to the front of `vd_accounts`. A previous active session whose second factor is still pending is revoked instead.
- **Returns:** `{user: Me}` of the account switched to. Switching to the active account itself returns its `Me` and
  changes nothing (no audit row).
- **CSRF:** required while the active session is valid (`403 csrf_failed`); without one (the active account was signed
  out or expired, background accounts are left) the Origin check applies, as for login. `X-Verdictum-User` is not
  checked here.
- **Errors:** `404 not_found` for any other `session_id`: an unknown id, a session of another browser, a revoked,
  expired or MFA-pending one. That answer also prunes `vd_accounts`.
- **Audit:** `auth.account.switched` in the target account's firm: actor the target user, `target_type` `session`,
  `target_id` the target session, `details = {accounts: n}` (the number of accounts signed in after the switch). It
  never names the other accounts, which may belong to another firm.

**`GET /api/auth/me`**

- **Returns:** `Me` = `{id, email, full_name, role, locale, mfa_enabled, mfa_verified, mfa_enrollment_required, hearing_reminders, hearing_reminders_morning, firm}`, where `firm` = `{id, name, mfa_required, legal_profile, default_content_language, document_languages, output_languages, ocr_vision_fallback, ai_available, hearing_reminder_times}`. `hearing_reminders` and `hearing_reminders_morning` are the user's switches of the reminder the evening before a hearing and of the one on its morning, and `hearing_reminder_times` = `{timezone, evening_hour, morning_enabled, morning_hour}` says when the firm sends them (its own hours, else the deployment defaults; [2.11](#211-administration-apiadmin), *Hearing reminders*); all three are `null` in a firm without a hearing diary (Hungary). `document_languages` and `output_languages` are what the firm's legal profile allows ([1.11](#111-languages-and-legal-profiles)); `ocr_vision_fallback` is the firm's own vision OCR switch (the deployment switch is in `GET /api/meta`). `ai_available` is `false` once the firm's monthly AI budget is used up, by the rule of the `402 ai_budget_exceeded` check (`budget_exceeded` in `backend/verdictum/services/usage.py`: no budget means unlimited; a month-to-date spend equal to or above the budget means used up). Every role gets it, without amounts (the budget and the spend stay in `GET /api/admin/usage`). It is a hint: the AI endpoints still check the budget themselves. `hearing_reminders` (since 2026-11-16, [FU-46](follow-ups.md#fu-46-let-each-user-choose-whether-and-when-they-get-hearing-reminders)) says whether the user gets the hearing reminder e-mails of the India profile (`true` for every account until they switch them off); it is `null` in a firm whose legal profile keeps no hearing diary (Hungary). The same `Me`, with the flag, is returned by sign-in, MFA verification, `PATCH /api/auth/me` and the invitation acceptance.
- **Use:** the SPA calls it to decide where to route, and takes the language choices of the upload, case and template forms from `firm`. While `firm.ai_available` is `false`, the case screens show a notice and disable *Send question*, *Run analysis* / *Run again*, *Generate draft* and *Start revision* ([ai-costs.md](ai-costs.md#when-the-firms-ai-budget-is-used-up)); a `402 ai_budget_exceeded` from any request makes the SPA reload `me`, so the screens follow without a page reload.
- **CSRF cookie:** when the request's `vd_csrf` cookie is missing or does not match the session (a damaged cookie, or a master-key rotation), the response sets it again, with the attributes it gets at sign-in. Reloading the app therefore repairs `403 csrf_failed`. The token is the HMAC of the server-side session id and the cookie is readable by JavaScript anyway, so this hands out nothing new.

**`PATCH /api/auth/me`**

- **Body:** `{full_name?, locale?: "hu" | "en" | "hi" | "mr", hearing_reminders?: boolean, hearing_reminders_morning?: boolean}`. `hearing_reminders` switches the user's own reminder e-mail of the evening before a hearing off (`false`) or on again (`true`), `hearing_reminders_morning` (since 2026-11-16, [FU-51](follow-ups.md#fu-51-a-reminder-on-the-morning-of-a-hearing-and-reminder-times-per-firm)) the one on the morning of the day; the worker queues no reminder for a user who switched it off and sends none that was queued before ([2.5.1](#251-hearing-diary-and-calendar-india-profile)).
- **Errors:** `422 validation_error`; `fields.hearing_reminders` or `fields.hearing_reminders_morning: ["not_available"]` in a firm without a hearing diary (Hungary), and then nothing of the request is saved.
- **Audit:** `user.updated` (`{fields, self_service: true}`; `fields` names `full_name`, `locale`, `hearing_reminders` or `hearing_reminders_morning`).

**`GET /api/auth/me/advocate-profile`** and **`PUT /api/auth/me/advocate-profile`** (since 2026-12-11)

- **What it is:** the signed-in user's own details for court papers, printed by the `{{advocate.…}}` placeholders of
  fixed template text ([2.9](#29-templates)): the court-paper starter templates of the India profile
  (Vakil Patra, praecipe, service affidavit, undertaking, memorandum of address, docket …) print the details of the
  user who generates the draft. Stored in `users.advocate_profile` (migration `0012`). The SPA shows the form on
  *Account security* in India-profile firms only; the endpoints answer in every firm.
- **Returns:** `AdvocateProfile` = `{name, designation, enrolment_no, phone, email, office_address}`, each a string or
  `null` (not set).
- **`PUT` body:** the same six fields, all optional; a field left out, `null` or blank after trimming is cleared, so
  the body replaces the whole profile. Single-line fields (`name` ≤ 200 characters, `designation` ≤ 120,
  `enrolment_no` ≤ 60, `phone` ≤ 120, `email` ≤ 254) refuse line breaks; `office_address` (≤ 600) keeps them.
  Control characters are removed and the values trimmed, as in every other text field. Unknown fields are refused.
- **In a draft:** `{{advocate.name}}` falls back to the user's `full_name`; every other empty field becomes a
  `[[MISSING: …]]` marker. A change applies to drafts generated after it; existing drafts keep their text.
- **Errors:** `422 validation_error`.
- **Audit:** `user.updated` (`{fields, self_service: true}`, only when something changed; `fields` names the changed
  fields as `advocate_profile.<field>`, never their values).

**`POST /api/auth/password`**

- **Body:** `{current_password, new_password}`.
- **Password policy** (`backend/verdictum/security/passwords.py`, NIST SP 800-63B style, no composition rules): 12–128 characters after NFKC normalisation; must not equal the e-mail address or contain its local part (local parts of 4+ characters); must not be on the bundled common-password list; must not be one repeated character; and must differ from the current password.
- **Effects:** every other session is revoked and the current one is rotated. A calendar subscription link of the user (India profile, [2.5.1](#251-hearing-diary-and-calendar-india-profile)) is revoked too.
- **Errors:**
  - `400 invalid_current_password`.
  - `422 weak_password` with `details = {field, reasons}`. The possible `reasons` are `password_too_short`, `password_too_long`, `password_contains_email`, `password_too_common`, `password_repetitive` and `password_unchanged`.
  - `429 rate_limited` (`password:user`; the account is not locked).
- **Audit:** `auth.password.changed`, `auth.password.failure`.

**`POST /api/auth/mfa/setup`**

- **Behaviour:** generates a TOTP secret and stores it encrypted as *pending*.
- **Returns:** `{secret, otpauth_uri}`. The SPA renders the QR code locally.
- **Errors:** `409 mfa_already_enabled`, `429 rate_limited`.

**`POST /api/auth/mfa/enable`**

- **Body:** `{code}`. The code is checked against the pending secret.
- **Returns:** `{recovery_codes: [10 codes]}`. The codes are shown once; only their hashes are stored.
- **Effects:** every other session is revoked and the current one is rotated.
- **Errors:** `409 mfa_already_enabled`, `409 mfa_setup_required`, `400 invalid_mfa_code`, `429 rate_limited`.
- **Audit:** `auth.mfa.enabled`.

**`POST /api/auth/mfa/disable`**

- **Body:** `{password, code}`. `code` is a current TOTP or an unused recovery code.
- **Effects:** clears the secret and the recovery codes. Sessions are not revoked.
- **Errors:**
  - `400 mfa_required_by_firm`: the firm enforces MFA.
  - `409 mfa_not_enabled`.
  - `400 invalid_password`.
  - `400 invalid_mfa_code`.
  - `429 rate_limited`.
- **Audit:** `auth.mfa.disabled`, `auth.mfa.failure`.

**`POST /api/auth/mfa/recovery-codes`** (since 2026-11-05)

- **Body:** `{password, code}`, as for `mfa/disable`: the current password and a 6-digit TOTP or an unused recovery
  code (`xxxx-xxxx`, any case). No other field is allowed.
- **Returns:** `{recovery_codes: [10 codes]}`, shown once; only their hashes are stored.
- **Effects:** the new set replaces every earlier recovery code at once, the one just used included; a TOTP code
  used here is spent (replay guard). The session is not rotated, and the user's other sessions stay signed in (the
  product owner's answer of 2026-11-05, "18a"): the TOTP secret and every session's second factor are unchanged. A
  user who fears a stolen session ends it in the sessions list or changes the password. `GET /me` is unchanged.
  Allowed when the firm requires MFA (MFA stays on).
- **Errors**, in the order they are checked:
  - `422 validation_error` for a body that is not JSON.
  - As for every full-session call: `401`, `409 account_changed`, `403 csrf_failed`, `403 mfa_required` (a
    password-only session) and `403 mfa_enrollment_required` (the firm requires MFA and the user has not set it up;
    such a user gets this, not `409 mfa_not_enabled`).
  - `422 validation_error` for a JSON body of the wrong shape (a missing or extra field, a malformed code).
  - `409 mfa_not_enabled` (not counted against the limit, no audit row).
  - `429 rate_limited` with `Retry-After`: the per-user MFA bucket (`mfa:user`, 20 per 15 min, shared with
    `mfa/verify`, `mfa/enable` and `mfa/disable`); every request counts, successful or not.
  - `400 invalid_password`.
  - `400 invalid_mfa_code`.
- **Audit:** `auth.mfa.recovery_codes_regenerated` with `{method: "totp" | "recovery_code", new_codes: 10,
  unused_codes_replaced}` (the number of earlier codes still unused after this check); never a code. A refusal is
  `auth.mfa.failure` with `{stage: "recovery_codes", reason: "bad_password" | "bad_code"}`.

**`GET /api/auth/sessions`**

- **Returns:** the caller's active sessions as `[{id, created_at, last_seen_at, ip, user_agent, current}]`. A session counts as active when it is not revoked, not expired and not idle.

**`DELETE /api/auth/sessions/{session_id}`**

- **Behaviour:** revokes one of the caller's own sessions. Revoking the current session also clears `vd_session` and
  `vd_csrf`; `vd_accounts` stays, so the sign-in page offers the accounts still signed in in the browser ("Continue
  as").
- **Errors:** `404 not_found` for sessions of other users or already revoked ones.
- **Audit:** `auth.session.revoked`.

> Wrong MFA codes and wrong current passwords deliberately return **400**, not 401, so the SPA does not mistake them for an expired session.

### 2.3 Invitations (public, `/api/invitations`)

Router: `backend/verdictum/api/invitations.py`

| Method | Path | Access | CSRF | Limit | OK |
|---|---|---|---|---|---|
| GET | `/api/invitations/{token}` | Public | — | `invite-view:ip` | 200 |
| POST | `/api/invitations/{token}/accept` | Public | no (Origin only) | `invite-accept:ip` | 200 |

The token is the 256-bit random value from the invite link `{VERDICTUM_PUBLIC_URL}/invite/{token}`. Only its SHA-256 hash is stored. Unknown, malformed, expired (after 72 h), revoked and already-used tokens all answer `404 not_found`, so the endpoint cannot be used to probe tokens. The access log redacts the token from the path.

**`GET /api/invitations/{token}`**

- **Returns:** `{email, firm_name, role, expires_at}` for the acceptance page.

**`POST /api/invitations/{token}/accept`**

- **Body:** `{full_name, password, locale?}`. The password policy is the same as in [2.2](#22-authentication-and-account-apiauth). `locale` (`en`, `hu`, `hi` or `mr`, optional) is the UI language the invitee used on the invitation page; any other value is `422 validation_error`.
- **Effects:**
  - Creates the user with MFA off and with that locale, or `en` (the default for new accounts) when it is omitted.
  - Claims the invitation with a conditional `UPDATE`, so the token works exactly once even under concurrent requests.
  - Signs the new user in by setting the cookies.
- **Returns:** `{user: Me}`. If the firm requires MFA, the next Full request answers `403 mfa_enrollment_required` and the SPA sends the user to enrolment.
- **Errors:** `404 not_found`, `409 email_taken`, `422 weak_password`, `422 validation_error`, `429 rate_limited`.
- **Audit:** `invitation.accepted`.

### 2.4 Directory, taxonomy and metadata

Router: `backend/verdictum/api/users.py`

| Method | Path | Access | CSRF | Limit | OK |
|---|---|---|---|---|---|
| GET | `/api/users/directory` | Full, any firm role | — | — | 200 |
| GET | `/api/taxonomy` | Full, any firm role | — | — | 200 |
| GET | `/api/meta` | Full, any firm role | — | — | 200 |

- **`GET /api/users/directory`** returns the active users of the caller's firm as `[{id, full_name, email, role}]`. The SPA uses it for the member picker.
- **`GET /api/taxonomy`** returns the firm's *active* taxonomy items as `{case_types, procedural_stages, objectives}`, each a list of `{key, label_hu, label_en, label_hi, label_mr}` (`label_hi` and `label_mr` may be `null`; for items of the India profile `label_hu` mirrors `label_en`). It also returns `inactive`, the deactivated items grouped the same way: an existing case or template keeps such a key, and the SPA shows its label (in an edit form marked "(inactive)"). Pickers offer only the active lists.
- **`GET /api/meta`** returns `{version, llm_provider, model, demo_mode, ocr_engine, max_upload_mb, ocr_content_languages, ocr_vision_fallback, usd_inr_rate, email_enabled, pdf_export}`. `pdf_export` (since 2026-12-11) says whether the server can convert drafts to PDF (LibreOffice found: `VERDICTUM_LIBREOFFICE_PATH`, else `soffice` on the `PATH` or the platform's default install); the export menu of an India-profile firm disables its PDF items otherwise. `email_enabled` (since 2026-11-03) says whether the deployment sends e-mail (`VERDICTUM_SMTP_HOST` set); the notice of a batch draft promises an e-mail only then. The SPA uses it for the demo-mode badge in the header, for the upload size limit and for the hints under the upload language choice. `ocr_content_languages` lists the content languages (`hu`, `en`, `hi`, `mr`) whose primary Tesseract model is in the OCR allow-list `VERDICTUM_OCR_LANGUAGES` (empty unless the OCR engine is Tesseract; an upload hint only, since text-layer PDFs and DOCX need no OCR model). `ocr_vision_fallback` is the deployment-level vision fallback (`VERDICTUM_OCR_VISION_FALLBACK`), whatever the provider: since 2026-11-12 ([FU-30](follow-ups.md#fu-30-the-firms-ai-vision-switch-on-a-test-stack)) the demo provider simulates vision OCR (a fixed demo text per content language, cost $0), so the value is no longer forced to `false` in demo mode; each firm's own switch is `ocr_vision_fallback` of `GET /api/auth/me` and `GET /api/admin/settings`, and AI vision reads a page only while both are on. `usd_inr_rate` (a JSON number, e.g. `95.95`) is the fixed rupees per US$ of `VERDICTUM_USD_INR_RATE`: the English, Hindi and Marathi interface show costs and budgets in rupees at this rate, the Hungarian one in US$. It is display only: every amount of the API (`cost_usd`, `monthly_ai_budget_usd`, the usage report) and of the CSV exports stays in US$.

### 2.5 Cases and members

Router: `backend/verdictum/api/cases.py` · Service: `backend/verdictum/services/cases.py` · Schemas: `backend/verdictum/schemas/cases.py`

| Method | Path | Access | CSRF | Limit | OK |
|---|---|---|---|---|---|
| GET | `/api/cases` | Full; members see their cases, firm admins see all | — | — | 200 |
| POST | `/api/cases` | Full; firm `admin` or `lawyer` | yes | — | 201 |
| GET | `/api/cases/{case_id}` | Full; any case role, or firm admin | — | — | 200 |
| PATCH | `/api/cases/{case_id}` | Full; case `owner` | yes | — | 200 |
| DELETE | `/api/cases/{case_id}` | Full; case `owner` | yes | — | 204 |
| POST | `/api/cases/{case_id}/members` | Full; case `owner` or firm admin | yes | — | 201 |
| PATCH | `/api/cases/{case_id}/members/{user_id}` | Full; case `owner` or firm admin | yes | — | 200 |
| DELETE | `/api/cases/{case_id}/members/{user_id}` | Full; case `owner`, firm admin, or the member themselves | yes | — | 204 |

**`GET /api/cases`**

- **Query:** `status` (`open` | `closed` | `archived`), `q` (≤ 200 characters), `mine` (boolean, default `false`), `case_type` and `stage` (taxonomy keys, `^[a-z0-9][a-z0-9_]*$`, at most 64 characters), `sort` (`updated` (default), `title`, `reference_no`, `client`, `case_type`, `stage`, `next_hearing`), `order` (`asc` | `desc`), `limit`, `offset`. Other values give `422 validation_error`.
- **Visibility:** a firm admin sees every case of the firm; everybody else sees the cases they are a member of. `mine=true` limits a firm admin to their own cases as well, so `total` counts them (the dashboard's tiles read every page of `?status=open&mine=true&limit=200`).
- **Search:** `q` is a case-insensitive substring match on title, reference number (`ügyszám`), client and opposing party.
- **Filters:** `case_type` and `stage` filter by the case's case type and procedural stage key, a deactivated category too; a key no case has finds nothing (no error).
- **Order:** by default most recently updated first, as before the sort existed. `sort` picks the column and `order` the direction; without `order`, `updated` is newest first and every other column ascending. Text columns (`title`, `reference_no`, `client` = the client name) compare lower-cased with the database's `lower()` (SQLite folds ASCII letters only, so a title starting with an accented letter sorts after the ASCII ones there); `case_type` and `stage` follow the order the administrator gave the firm's categories (`taxonomy_items.sort_order`, then the key); `next_hearing` sorts by the day of the case's first hearing from today on and exists only in firms with a hearing diary (India; elsewhere `422 validation_error` with `fields.sort = ["not_available"]`). Empty values (no case number, no client, no next hearing) come last in both directions; ties fall back to the most recent change, then the id.
- **Returns:** `{items: [CaseSummary], total}`. `CaseSummary` is `{id, title, reference_no, case_type, procedural_stage, status, client_name, content_language, my_role, document_count, next_hearing, created_at, updated_at}`. `content_language` is the case language (`hu`, `en`, `hi`, `mr`). `my_role` is `null` for an admin who is not a member. `next_hearing` is `{id, hearing_date, hearing_time}` of the case's first hearing from today on (the firm's timezone; `hearing_time` `HH:MM` or `null`), or `null`: always `null` in a firm without a hearing diary (Hungarian firms), where no hearing query runs.

**`POST /api/cases`**

- **Body:**

  | Field | Rule |
  |---|---|
  | `title` | Required, ≤ 300 characters |
  | `case_type`, `procedural_stage` | Required; must be **active** taxonomy keys of the firm |
  | `reference_no` | Optional, ≤ 100 characters |
  | `client_name`, `opposing_party` | Optional, ≤ 300 characters each |
  | `description` | Optional, ≤ 20,000 characters |
  | `content_language` | Optional; one of the output languages of the firm's legal profile (Hungarian firms: `hu`; India firms: `en`, `hi`, `mr`). Omitted: the firm's default language |
  | `court_name`, `judge_name`, `opposing_advocate` | Optional, ≤ 300 characters each; **India profile only** |
  | `court_case_number`, `court_hall` | Optional, ≤ 100 characters each; India profile only |
  | `cnr_number` | Optional; India profile only. The 16-character CNR number of eCourts: spaces, hyphens and slashes are removed and letters capitalised, then it must be 16 Latin letters and digits (`MHPU010012342026`). The API checks its form only and asks no eCourts service; the interface's *Check on eCourts* next to it is a manual lookup aid in the browser ([FU-47](follow-ups.md#fu-47-fill-in-the-court-details-and-the-next-date-from-ecourts-by-cnr-number)) |
  | `filing_date` | Optional `YYYY-MM-DD`, 1950-01-01 to today in the firm's timezone; India profile only |

- **Effects:** the creator becomes `owner`.
- **Returns:** `CaseDetail` (the summary plus `opposing_party`, `description`, the seven court details, `created_by`, `members`, and `counts {documents, analyses, drafts, questions}`). The court details are `null` in Hungarian firms.
- **Errors:** `403 forbidden` for assistants, `422 validation_error` (`fields.case_type: ["invalid_key"]`, `fields.content_language: ["invalid_language"]`, `fields.cnr_number: ["Value error, invalid_cnr"]`, `fields.filing_date: ["in_future"]`, and `fields.<court field>: ["not_available"]` for a court detail in a firm without a hearing diary).
- **Audit:** `case.created` (with `content_language`).

**`GET /api/cases/{case_id}`**

- **Returns:** `CaseDetail`. This is metadata only and contains no document content, which is why firm admins may read it without membership.

**`PATCH /api/cases/{case_id}`**

- **Body:** a partial `CaseDetail` field set, including `status`.
- **Rules:** `title`, `case_type`, `procedural_stage`, `status` and `content_language` cannot be set to `null`. A *changed* `case_type` or `procedural_stage` must be an active taxonomy key; an unchanged key stays valid even if its taxonomy item was deactivated later. A changed `content_language` must be an output language of the firm's profile; resending the stored one is always accepted (after a profile switch). The court details follow the rules of `POST`; `null` clears one, which a firm without a hearing diary may also send (nothing to clear).
- **Errors:** `403 forbidden` for editors, viewers and non-owner admins.
- **Audit:** `case.updated` (with `content_language` when it changed).

**`DELETE /api/cases/{case_id}`**

- **Effects:** permanently purges the case together with its members, documents, pages, chunks, Q&A, analysis runs, drafts, versions, hearings and jobs. The encrypted blobs are removed *after* the commit.
- **Kept:** the audit trail and the AI-usage records.
- **Audit:** `case.deleted`.

**`POST /api/cases/{case_id}/members`**

- **Body:** `{user_id, role: owner | editor | viewer}`.
- **Self-adding:** an admin may add themselves. The audit event then records `self_added: true`.
- **Errors:** `422 validation_error` (`fields.user_id: ["unknown_user"]`), `409 user_inactive`, `409 already_member`.
- **Audit:** `case.member.added`.

**`PATCH /api/cases/{case_id}/members/{user_id}`**

- **Body:** `{role}`.
- **Errors:** `404` if the user is not a member, `409 last_owner` when demoting the only owner.
- **Audit:** `case.member.updated`.

**`DELETE /api/cases/{case_id}/members/{user_id}`**

- **Errors:** `409 last_owner`.
- **Audit:** `case.member.removed`.

> Case `status` (`open` / `closed` / `archived`) is informational in v1. It filters the case list but does not block uploads, analysis or drafting. A closed or archived case gets no hearing reminders.

### 2.5.1 Hearing diary and calendar (India profile)

Router: `backend/verdictum/api/hearings.py` · Services: `backend/verdictum/services/hearings.py`, `hearing_calendar.py` (`.ics`), `hearing_reminders.py` (e-mails) · Schemas: `backend/verdictum/schemas/hearings.py`

Only firms whose legal profile keeps a hearing diary (India, `ProfileSpec.hearing_diary`) have these endpoints; in any other firm **every one answers `404 not_found`** (the owner's decision of 2026-11-16). Days and times are the court's local ones (the profile's timezone, Asia/Kolkata).

| Method | Path | Access | CSRF | Limit | OK |
|---|---|---|---|---|---|
| GET | `/api/cases/{case_id}/hearings` | Full; any case role | — | — | 200 |
| POST | `/api/cases/{case_id}/hearings` | Full; case `editor` or `owner` | yes | — | 201 |
| PATCH | `/api/cases/{case_id}/hearings/{hearing_id}` | Full; case `editor` or `owner` | yes | — | 200 |
| DELETE | `/api/cases/{case_id}/hearings/{hearing_id}` | Full; case `editor` or `owner` | yes | — | 204 |
| GET | `/api/cases/{case_id}/hearings/{hearing_id}/calendar.ics` | Full; any case role | — | — | 200 |
| PUT | `/api/cases/{case_id}/calendar` | Full; any case role (the caller's own calendar) | yes | — | 204 |
| DELETE | `/api/cases/{case_id}/calendar` | Full; any case role (the caller's own calendar) | yes | — | 204 |
| GET | `/api/hearings` | Full; the cases in the caller's own calendar | — | — | 200 |
| GET | `/api/hearings/upcoming.ics` | Full; the cases in the caller's own calendar | — | — | 200 |
| GET | `/api/hearings/feed` | Full; the caller's own link | — | — | 200 |
| POST | `/api/hearings/feed` | Full; the caller's own link | yes | `hearing-feed:user` | 201 |
| DELETE | `/api/hearings/feed` | Full; the caller's own link | yes | — | 204 |
| GET | `/api/calendar/{token}.ics` | Public (the secret token) | — | `calendar-feed:ip` | 200 |

A firm admin who is not a member of the case gets `404` (purposes and outcomes are case content, as documents are); the next hearing's day and time are in the case metadata (`next_hearing`) that they can read.

**Each user's own calendar** (since 2026-11-16, [FU-50](follow-ups.md#fu-50-each-user-keeps-their-own-calendar-of-hearings); the owner: "individual login should store in its own calendar. if another lawyer needs same case, he/she has to add it."): the Calendar page (`GET /api/hearings`), the file of upcoming hearings (`GET /api/hearings/upcoming.ics`), the subscription link (`GET /api/calendar/{token}.ics`) and the reminder e-mails hold the hearings of the cases the user put into their own calendar (`case_members.in_calendar`), not of every case they are a member of. Adding a hearing puts its case into the calendar of the member who added it; any member adds or removes a case with `PUT`/`DELETE /api/cases/{case_id}/calendar`. The flag belongs to the membership: leaving a case drops it, and someone added back starts without it. The case's own views (its hearings, `next_hearing` in the case list and detail) are the same for every member.

**`GET /api/cases/{case_id}/hearings`**

- **Returns:** `{items: [Hearing], today, next_hearing_id, in_my_calendar}`, latest day first. `Hearing` is `{id, case_id, hearing_date, hearing_time, purpose, outcome, created_by, created_at, updated_at}`; `hearing_time` is `HH:MM` or `null`. `today` is the day in the firm's timezone, so the interface splits upcoming (from `today` on) and past hearings as the server does; `next_hearing_id` is the first upcoming one (on one day, a hearing without a time comes first). `in_my_calendar` says whether the caller put the case into their own calendar.

**`POST /api/cases/{case_id}/hearings`**

- **Body:** `hearing_date` (required, `YYYY-MM-DD`, 1950-01-01 to 2999-12-31), `hearing_time` (optional `HH:MM`, seconds dropped, no timezone), `purpose` (optional, one line, ≤ 300 characters), `outcome` (optional, ≤ 5,000 characters, newlines kept).
- **Returns:** `Hearing`. The case's `updated_at` moves. The case goes into the caller's own calendar.
- **Errors:** `403 forbidden` for viewers, `422 validation_error`.
- **Audit:** `case.hearing.added` (`{hearing_date}`; never the purpose or outcome text), and `hearing.calendar_added` (`{via: "hearing_added"}`) when the case was not in the caller's calendar yet.

**`PATCH /api/cases/{case_id}/hearings/{hearing_id}`**

- **Body:** any of the `POST` fields; `null` clears `hearing_time`, `purpose` or `outcome`, `hearing_date` cannot be `null`. Moving the hearing to another day or time clears its reminder claims, so the new day gets its own e-mail reminders: the evening before and, since 2026-11-16 ([FU-51](follow-ups.md#fu-51-a-reminder-on-the-morning-of-a-hearing-and-reminder-times-per-firm)), on the morning of the day (from the firm's hours, [2.11](#211-administration-apiadmin); the morning one only while the hearing has not started). Each goes to every active member of the open case who has the case in their own calendar and has not switched that reminder off (`hearing_reminders` and `hearing_reminders_morning` of `PATCH /api/auth/me`).
- **Errors:** `404` for a hearing of another case or firm.
- **Audit:** `case.hearing.updated` (`{fields, hearing_date, old_hearing_date?}`); no event when nothing changed.

**`DELETE /api/cases/{case_id}/hearings/{hearing_id}`**

- **Audit:** `case.hearing.deleted` (`{hearing_date}`).

**`PUT /api/cases/{case_id}/calendar` and `DELETE /api/cases/{case_id}/calendar`**

- **Effects:** put the case into the caller's own calendar, or take it out (`204`, no body). Only the caller's calendar changes; every member, viewers included, decides for themselves. Repeating a request changes nothing.
- **Errors:** `404 not_found` for a firm admin who is not a member, a case of another firm and a firm without a hearing diary.
- **Audit:** `hearing.calendar_added` or `hearing.calendar_removed` (target the case, `{via: "user"}`), only when the calendar changes.

**`GET /api/hearings`**

- **Query:** `date_from`, `date_to` (both required `YYYY-MM-DD`; `date_to` not before `date_from`, at most 366 days).
- **Returns:** `{items: [CalendarHearing], today, date_from, date_to, calendar_cases}` by day and time. `CalendarHearing` is `{id, hearing_date, hearing_time, purpose, outcome, case: {id, title, reference_no, status, court_name, court_case_number, court_hall}}`. Only the cases in the caller's own calendar, for firm admins too. `calendar_cases` is how many cases the caller put into their calendar (of any status), so that an empty calendar and an empty month read differently.
- **Errors:** `422 validation_error` (`fields.date_to: ["before_date_from"]` or `["range_too_long"]`).

**`GET …/calendar.ics` and `GET /api/hearings/upcoming.ics`**

- **Returns:** `text/calendar; charset=utf-8` as an attachment (`hearing-<day>.ics`, `verdictum-hearings.ics`): one hearing (of any case the caller is a member of), or every hearing of the cases in the caller's own calendar from today on. Each event is in the caller's interface language: *Hearing: <case title>*, the court and court hall as the location, the purpose, case number, CNR number, judge and a link to the case's hearings in the description, a one-hour slot at the court's time (in UTC) or an all-day event without a time, a display reminder one day before, and the stable `UID` `<hearing id>@verdictum`. The file names the case: the user decides where to import it.
- **Audit:** `hearing.calendar_downloaded` (`{scope: "hearing" | "upcoming", hearings}`).

**The calendar subscription link** (since 2026-11-16,
[FU-48](follow-ups.md#fu-48-a-private-calendar-subscription-link-that-stays-up-to-date);
`backend/verdictum/services/hearing_feed.py`)

One private link per user, `<VERDICTUM_PUBLIC_URL>/api/calendar/<token>.ics`, that Google Calendar, Outlook or a phone
subscribes to and fetches by itself, so hearings added, moved or deleted later reach it without a new download.

- **`GET /api/hearings/feed`** returns `{active, created_at, last_used_at}`: whether the caller has a link, since when,
  and when a calendar last fetched it. Never the link.
- **`POST /api/hearings/feed`** makes a new link and returns `201 {url, created_at}`, the only time the link is shown.
  The token is `secrets.token_urlsafe(32)` (43 characters, 256 bits); only its SHA-256 is stored
  (`users.calendar_feed_token_hash`, unique). An earlier link is replaced and stops working at once. Audit:
  `hearing.feed_created` (`{replaced}`).
- **`DELETE /api/hearings/feed`** revokes the link (`204`; without a link nothing happens). Audit:
  `hearing.feed_revoked` (`{reason: "user"}`). A password change (`POST /api/auth/password`), an administrator's
  `POST /api/admin/users/{id}/revoke-sessions` and deactivation revoke it as well (`reason` `password_changed`,
  `signed_out_everywhere`, `deactivated`).
- **`GET /api/calendar/{token}.ics`** (public: no session cookie, no CSRF token) returns `text/calendar; charset=utf-8`
  inline (`verdictum-hearings.ics`) with the events of `GET /api/hearings/upcoming.ics` for the link's user, in their
  interface language, plus `REFRESH-INTERVAL` and `X-PUBLISHED-TTL` of six hours (calendars may keep their own pace),
  and `Cache-Control: private, no-store`. An unknown, malformed, replaced or revoked token, a deactivated user and a
  firm without a hearing diary all answer the same `404 not_found`. Fetches are not audited (a calendar fetches every
  few hours); `last_used_at` records the last one. The access logs of the API and of Caddy write the path as
  `/api/calendar/[redacted]`.

### 2.6 Documents and search

Router: `backend/verdictum/api/documents.py` · Pipeline: `backend/verdictum/services/ingestion/` · Search: `backend/verdictum/services/search.py`

| Method | Path | Access | CSRF | Limit | OK |
|---|---|---|---|---|---|
| POST | `/api/cases/{case_id}/documents` | Full; case `editor+` | yes | `upload` | 201 |
| GET | `/api/cases/{case_id}/documents` | Full; case `viewer+` | — | — | 200 |
| GET | `/api/documents/{document_id}` | Full; case `viewer+` | — | — | 200 |
| GET | `/api/documents/{document_id}/pages/{page_no}` | Full; case `viewer+` | — | — | 200 |
| GET | `/api/documents/{document_id}/file` | Full; case `viewer+` | — | — | 200 |
| PATCH | `/api/documents/{document_id}` | Full; case `editor+` | yes | `upload` | 200 |
| DELETE | `/api/documents/{document_id}` | Full; case `owner` | yes | — | 204 |
| GET | `/api/chunks/{chunk_id}` | Full; case `viewer+` | — | — | 200 |
| GET | `/api/cases/{case_id}/search` | Full; case `viewer+` | — | — | 200 |
| GET | `/api/search` | Full; the caller's member cases (`viewer+`) | — | — | 200 |

**`POST /api/cases/{case_id}/documents`**

- **Body:** `multipart/form-data` with exactly one `file` field, PDF or DOCX, and an optional `language` field (the content language: `hu`, `en`, `hi` or `mr`, one the firm's legal profile allows for documents). Without it the case's language is used, then the firm's default. The body is parsed only after authentication, CSRF, the rate limit and the case-role check have passed, so unauthorised clients never make the server spool a file.
- **Validation:** the file is checked by magic bytes, extension, PDF structure (pypdfium2) and DOCX ZIP safety rules (`backend/verdictum/services/ingestion/validate.py`).
- **Storage:** the file is encrypted at rest. The `document.ingest` job is enqueued in the same transaction.
- **Returns:** `DocumentOut` = `{id, case_id, filename, mime_type, size_bytes, status: "uploaded", error_code, warnings, page_count, ocr_used, created_at, processed_at, uploaded_by, content_language, detected_language}`. The content language selects the OCR models, the page labels (`N. oldal`, `Page N`, `पृष्ठ N`) and the search configuration; `detected_language` is the heuristic result after ingestion (or `null`). Ingestion never changes the content language; a clear disagreement adds the warning `language_mismatch`. After ingestion `page_count` is the number of stored pages: PDF pages, or for a DOCX its paragraph blocks (the web client shows those as *Blocks*, not pages).
- **Duplicates:** a file byte-identical to one already in the same case (same SHA-256) is accepted with the warning `duplicate_document`. While the original is in the case, analyses, answers and drafts leave the copy out of the AI context and count it in `context_info.excluded_duplicates` ([AI pipeline §6](ai-pipeline.md#6-context-selection-and-token-budget)).
- **Errors:**

  | Code | Status | Cause |
  |---|---|---|
  | `file_too_large` | 413 | File exceeds the upload limit |
  | `unsupported_file_type` | 415 | `details.reason`: `filename`, `extension`, `empty_file`, `content_mismatch`, `pdf_unreadable`, `pdf_no_pages`, `docx_unreadable` or `not_docx` |
  | `pdf_encrypted` | 422 | Password-protected PDF |
  | `too_many_pages` | 422 | More than `VERDICTUM_MAX_PAGES` (default 500); `details.page_count`, `details.max_pages` |
  | `macro_not_allowed` | 422 | Macro-enabled extension (`.docm`, `.dotm`), VBA project, macro content type or remote template in a DOCX. (JavaScript or embedded files in a PDF only add the warning `pdf_active_content`.) |
  | `archive_suspicious` | 422 | DOCX ZIP fails the safety rules (ratios, sizes, entry names, encrypted entries) |
  | `validation_error` | 422 | Not multipart, or no `file` field; `fields.language = ["invalid_language"]` for an unknown language or one the firm's profile does not allow |

- **Audit:** `document.uploaded` (with the SHA-256, `duplicate_of` and `content_language`).

**`GET /api/cases/{case_id}/documents`**

- **Returns:** `[DocumentOut]`, oldest first.

**`GET /api/documents/{document_id}`**

- **Returns:** `DocumentOut` plus `pages: [{page_no, label, method, ocr_confidence, char_count}]`. `method` is `text`, `ocr`, `vision` or `docx`.

**`GET /api/documents/{document_id}/pages/{page_no}`**

- **Path:** `page_no` ≥ 1.
- **Query:** `q` (optional, at most 200 characters, the search syntax): the query of a search hit the page was opened from. A blank `q` counts as none.
- **Returns:** `{page_no, label, method, ocr_confidence, text, chunks: [{id, chunk_index, char_start, char_end}]}`. With `q` every chunk also has `matches: [[start, end]]`: the words the search matches in that passage, as offsets into the page `text`, computed with the search's own matching (`services/search.py::match_ranges`: the include terms of every alternative by the passage language's profile, so stems, accents kept, Devanagari folding and both digit forms, and on PostgreSQL also the Snowball lexemes, as the hits' `highlights`; excluded words and stopwords are not marked). Without `q` the response is exactly as before (no `matches` key). The document viewer marks them (since 2026-11-16, FU-44).
- **Errors:** `404 not_found` ("Page not found"); `422 validation_error` for a `q` over 200 characters.

**`GET /api/documents/{document_id}/file`**

- **Returns:** the original bytes, decrypted, as an attachment with a safe `Content-Disposition` header (ASCII fallback plus RFC 5987 UTF-8 name).
- **Errors:** `404` if the blob is missing, `500 internal_error` if the integrity check (AES-GCM) fails.
- **Audit:** every download is recorded as `document.downloaded`.

**`PATCH /api/documents/{document_id}`**

- **Body:** `{content_language}`. Processes the document again in another language (the "re-run OCR as …" action for a `language_mismatch` warning).
- **Effects:** one atomic update of a `ready` or `failed` document: the language is set and the warnings of the previous processing run are dropped (the new run sets its own; the upload warnings `duplicate_document` and `pdf_active_content` stay), its queued and failed ingest jobs are dropped and one new `document.ingest` job is queued. The same language again returns 200 without a change. Page and chunk ids change on re-ingestion, so stored citations of the document no longer resolve to their passage (`GET /api/chunks/{id}` returns 404): the frontend then checks with `GET /api/documents/{id}` that the document still exists and shows the stored quote and a link to the cited page. A deleted document takes its chunks with it; for its citations the drawer says that the document was deleted and shows the stored file name, page and quote, with no error and nothing to retry (a Q&A, analysis or draft source chip whose document is no longer in the case's document list is grey and opens that view without a request).
- **Returns:** `DocumentOut`. After a change its `status` is `uploaded` and polling works as after an upload ([1.10](#110-asynchronous-operations)).
- **Errors:**
  - `409 conflict` while the document is `uploaded` or `processing` (checked first, so this also applies to the stored language), or when a concurrent request changed it first: the change is one conditional `UPDATE`, so a double click queues one job.
  - `422 validation_error` with `fields.content_language = ["invalid_language"]` for an unknown language or one the firm's profile does not allow for documents.
  - `429 rate_limited` from the shared `upload` bucket (100 per hour per user).
- **Audit:** `document.language_changed` (`{filename, from, to}`).

**`DELETE /api/documents/{document_id}`**

- **Effects:** deletes the pages, the chunks, any queued or failed ingest job for the document, and the row. The blob is removed after the commit.
- **Audit:** `document.deleted`.

**`GET /api/chunks/{chunk_id}`**

- **Returns:** `{id, document_id, filename, page_no, label, text, char_start, char_end}`. The source drawer behind every citation chip uses it.

**`GET /api/cases/{case_id}/search`**

- **Query:** `q` (required, 1–200 characters; supports `"exact phrase"`, `-excluded` and `a or b`), `limit` (1–50, default 20).
- **Returns:** `{items: [{chunk_id, document_id, filename, page_no, label, snippet, highlights: [[start, end]], score, language}], ignored_words: [...]}`. `language` is the passage's content language (`hu`, `en`, `hi` or `mr`). Only `ready` documents are searched. The snippet is plain text (~240 characters); `highlights` are offsets into it and mark every word the search matched, also by stem. `ignored_words` lists the words of the query (as typed) that were not searched because they are stopwords of a language of the case's documents (`mint`, `the`, `आहे`); the web client then says that the word is too common instead of only "No results".
- **Engine:** each passage is searched in its own language. Every query is NFC-normalised and stripped of invisible characters first.
  - **Hungarian and English passages:** PostgreSQL matches a word by the Snowball stemmer of the `hungarian` or `english` configuration (`websearch_to_tsquery`) or, since 2026-10-27, by the stem prefix that SQLite uses, on the `simple` vector (`kötbér` also finds `kötbért` and `kötbérigény`, which the stemmer reduces differently; the phrase `"műszaki átadás"` finds `műszaki átadás-átvételi`; `987654` finds the last group of `01-09-987654`). A passage is ranked by the better of the two. An exclusion applies to the whole query (`a or b -c` = `(a | b) & !c`) and excludes a passage by either rule (`-beszámítás` also excludes `beszámítja`). A case whose ready documents are all Hungarian runs this without a language predicate.
  - **Hindi and Marathi passages:** the `simple` configuration over a Devanagari-folded text (digits, danda, nukta, chandrabindu): words match by stem prefix, short or numeric words exactly, identifiers such as `14.09.2026` as one unit, and Hindi/Marathi stopwords are dropped. An exclusion applies to the whole query there.
  - **Exclusions only:** a query of exclusions only (`-memo`) finds nothing; only on PostgreSQL, a case whose ready documents are all Hungarian keeps the earlier statement, which returns the passages without the word.
  - **Digits are script-neutral:** in English and Hungarian passages a query with Devanagari digits (`००४५१२`) is searched in both digit forms, as typed (Devanagari digits written in such a passage, as before) and with Latin digits (`004512`), and a passage is ranked by the better of the two; an excluded number (`-००४५१२`) is excluded in both forms. Hindi and Marathi passages match either form, as the folding covers both sides there. A query without Devanagari digits is unchanged: `004512` finds Latin digits only in English and Hungarian passages. This is query-side only (no migration, no re-index).
  - **Indexes:** the migrations create one GIN index per configuration (`hungarian` for all chunks, partial ones for English and for Hindi/Marathi chunks) and one on the `simple` vector of all chunks for the prefix match (migration `0003`), but under row-level security the planner filters through the case index `ix_chunks_case_id` instead ([Data model §6](data-model.md#6-postgresql-only-objects-created-by-the-migration)).
  - **SQLite** uses a Python fallback with prefix matching, with each passage's language.
- **Errors:** `422` for an empty query.

**`GET /api/search`**

- **Query:** as for `GET /api/cases/{case_id}/search`: `q` (required, 1–200 characters, the same syntax) and `limit` (1–50, default 20).
- **Scope:** the `ready` documents of every case the caller is a member of, with any case role and in any case status (open, closed, archived). A firm administrator's search leaves out the cases they are not a member of, as for every document read; there is no case id to check, so the statement itself filters the chunks and documents by the caller's firm and their own case memberships (RLS underneath on PostgreSQL). Not rate limited, like the case search.
- **Returns:** `{items: [{chunk_id, document_id, filename, page_no, label, snippet, highlights, score, language, case: {id, title, reference_no, status}}], ignored_words: [...]}`: the best `limit` hits over all those cases, best first. Every passage is matched and ranked exactly as in its own case's search (the same statements, with the scope of the caller's cases instead of one case, and the languages of all those cases' documents), so a hit has the snippet, highlights and score of the case search. `ignored_words` lists the stopwords of a language of any of those cases' documents. The web client groups the hits by case (`frontend/src/features/documents/SearchAllCases.tsx`).
- **Performance:** under row-level security the planner reaches the chunks through the case and firm indexes, as for a case search, so one search costs about as much as searching each of the caller's cases once.
- **Errors:** `422` for an empty or too long query or a `limit` outside 1–50.

### 2.7 Guided analysis

Router: `backend/verdictum/api/analysis.py` · Service and job: `backend/verdictum/services/analysis.py` · Export: `backend/verdictum/services/docx_export_results.py`

| Method | Path | Access | CSRF | Limit | OK |
|---|---|---|---|---|---|
| POST | `/api/cases/{case_id}/analyses` | Full; case `editor+` | yes | `ai` | 202 |
| GET | `/api/cases/{case_id}/analyses` | Full; case `viewer+` | — | — | 200 |
| GET | `/api/analyses/{analysis_id}` | Full; case `viewer+` | — | — | 200 |
| GET | `/api/analyses/{analysis_id}/export.docx` | Full; case `viewer+` | — | — | 200 |

**`POST /api/cases/{case_id}/analyses`**

- **Body:** `{step: "facts" | "issues" | "evidence", instructions?: string ≤ 4000}`. `instructions` is optional guidance from the lawyer.
- **Effects:** creates an `AnalysisRun` (`queued`) and its `analysis.run` job in one transaction.
- **Order of steps:** steps are *soft* prerequisites. The API does not require earlier steps, but later steps include the latest *succeeded* results of earlier ones, and the SPA suggests running them in order.
- **Returns:** `AnalysisRunDetail`.
- **Errors:**
  - `402 ai_budget_exceeded`: the firm's monthly AI budget is used up.
  - `409 no_documents_ready`: the case has no `ready` document with extracted text (chunks).
  - `409 analysis_in_progress`: a run of the same step, created within the last 2 hours, is still queued or running. Older stuck runs no longer block a new request (`IN_PROGRESS_WINDOW` in `backend/verdictum/services/analysis.py`).
- **Audit:** `analysis.requested`. Only the step and the length of the instructions are recorded.

**`GET /api/cases/{case_id}/analyses`**

- **Query:** `step?`, `limit` (1–200, default 100).
- **Returns:** `[{id, step, status, created_at, completed_at, created_by, error_code}]`, newest first.

**`GET /api/analyses/{analysis_id}`**

- **Returns:** the summary plus:
  - `case_id`, `instructions`
  - `result`: the *verified* model output, whose shape depends on the step (see [Data model](data-model.md) and [AI pipeline](ai-pipeline.md))
  - `context_info {included_passages, total_passages, truncated, estimated_tokens, excluded_duplicates}` (`excluded_duplicates`: the documents left out as possible duplicates of a document still in the case; 0 in runs from before 2026-11-16)
  - `model`, `prompt_version`
  - `usage {input_tokens, output_tokens, cost_usd}`
  - `error_message`, `started_at`

**`GET /api/analyses/{analysis_id}/export.docx`**

- **Returns:** an editable A4 Word document (`application/vnd.openxmlformats-officedocument.wordprocessingml.document`) of one succeeded run, as an attachment named `<case title>_<step name>.docx` (UTF-8 in `filename*`; when nothing of a title is left for the ASCII `filename`, as with a Devanagari title, the step's English name: `facts`, `legal_issues` or `evidence`).
- **Content:** the firm name in the page header; the step's name as the title; the case and its reference number, who ran the step and when (in the firm's timezone), the model, the prompt version and the export date; the notice "AI-generated content must be reviewed by a lawyer" (also in the footer, with the page number); the lawyer's guidance of the run, the source-verification counts, a note when the analysis saw only part of the passages, and the number of statements that cite a document deleted since the run. Then every section of the step in the order of the screen. Each statement with sources is followed by its support status (*supported by source*, *quote to verify*, *no source*) and one line per source: file name, location, the quote, whether it was verified, and *Document deleted* when the document is no longer in the case. Everything from the model and the documents is written as plain text (`backend/verdictum/services/docx_export_results.py`).
- **Languages:** the language of the result, as the pipeline chooses it: Hungarian for a Hungarian-profile firm, the case language for an India-profile firm (English when the profile does not offer it). The labels are the interface's own texts of the analysis tab in that language; Word language and fonts as for drafts.
- **Errors:** `409 analysis_not_succeeded` for a queued, running or failed run.
- **Audit:** `analysis.exported` with `{step, format, bytes}`.

### 2.8 Questions and answers

Router: `backend/verdictum/api/qa.py` · Service: `backend/verdictum/services/qa.py`

| Method | Path | Access | CSRF | Limit | OK |
|---|---|---|---|---|---|
| POST | `/api/cases/{case_id}/qa` | Full; case `editor+` | yes | `ai` | 200 |
| GET | `/api/cases/{case_id}/qa` | Full; case `viewer+` | — | — | 200 |
| GET | `/api/cases/{case_id}/qa/export.docx` | Full; case `viewer+` | — | — | 200 |

**`POST /api/cases/{case_id}/qa`** (synchronous)

- **Body:** `{question: 1–2000 characters}`.
- **Returns:** `QAExchangeOut` = `{id, question, answer: {blocks: [{text, citations: [{chunk_id, document_id, filename, page_no, label, cited_text}]}], context_info}, has_uncited_content, created_at, created_by, model}`.
- **Citations:** they come from the Claude citations API and are mapped back to chunks on the server. The model never sees database ids.
- **Uncited content:** `has_uncited_content` flags answers that contain factual-looking text without a citation.
- **Errors:**

  | Code | Status | Cause |
  |---|---|---|
  | `ai_budget_exceeded` | 402 | Monthly AI budget used up |
  | `no_documents_ready` | 409 | No `ready` document with extracted text in the case |
  | `ai_unavailable` | 503 | Transient provider error |
  | `ai_refused` | 422 | The model declined to answer |
  | `ai_output_truncated` | 502 | The answer hit the output limit |
  | `ai_misconfigured` | 503 | Wrong credentials, model or provider setup |
  | `ai_request_failed` | 502 | The provider rejected the request, or the response was unusable |
  | `internal_error` | 500 | The answer could not be processed |

- **Usage records:** a usage row is stored for failed calls too.
- **Timeout:** the SPA waits up to 300 s for the answer (`QA_REQUEST_TIMEOUT_MS` in `frontend/src/api/qa.ts`).
- **Audit:** `qa.asked`. Only the length of the question, the citation count and the `has_uncited_content` flag are recorded.

**`GET /api/cases/{case_id}/qa`**

- **Query:** `limit` (1–200, default 100).
- **Returns:** the exchanges, newest first.

**`GET /api/cases/{case_id}/qa/export.docx`**

- **Returns:** an editable A4 Word document of every exchange of the case, oldest first, as an attachment named `<case title>_<Q&A title>.docx` (`questions_and_answers` when nothing of a title is left for the ASCII `filename`). A case without questions gives a document that says so.
- **Content:** the firm name in the page header; the case, its reference number and the export date; the AI-review notice; per exchange the question with who asked it and when, the answer with superscript citation numbers (numbered as on the screen; parts without a citation are underlined with dots, with the notice of the screen, when the answer has uncited content), its numbered sources "1. file · location" (*Document deleted* for a document no longer in the case) and the model (`backend/verdictum/services/docx_export_results.py`).
- **Languages:** as for the analysis export: Hungarian for a Hungarian-profile firm, the case language for an India-profile firm.
- **Audit:** `qa.exported` with `{exchanges, format, bytes}`, target the case.

### 2.9 Templates

Router: `backend/verdictum/api/templates.py` · Service: `backend/verdictum/services/templates.py` · Schemas: `backend/verdictum/schemas/templates.py`

| Method | Path | Access | CSRF | Limit | OK |
|---|---|---|---|---|---|
| GET | `/api/templates` | Full, any firm role | — | — | 200 |
| GET | `/api/templates/{template_id}` | Full, any firm role | — | — | 200 |
| POST | `/api/templates` | Full; firm `admin` | yes | — | 201 |
| PUT | `/api/templates/{template_id}` | Full; firm `admin` | yes | — | 200 |
| POST | `/api/templates/{template_id}/copy` | Full; firm `admin` | yes | — | 201 |
| DELETE | `/api/templates/{template_id}` (`?permanent=true`: for good) | Full; firm `admin` | yes | — | 204 |

**`GET /api/templates`**

- **Query:** `case_type?`, `procedural_stage?`, `objective?`, `language?`, `include_inactive` (honoured for firm admins only).
- **Filters:** a taxonomy filter also matches templates that leave that field unrestricted (`null`); `language` matches exactly.
- **Returns:** `[TemplateOut]` = `{id, name, description, case_type, procedural_stage, objective, language, is_active, is_starter, version, sections: [{key, title, kind, instructions, fixed_text, required}], updated_at, draft_count}`. `is_starter` marks a template shipped with a legal profile. `draft_count` (since 2026-11-12, [FU-25](follow-ups.md#fu-25-delete-a-template-that-no-draft-uses)) is the number of drafts of the firm made from the template, all cases included, for firm admins (the editor offers the permanent delete at 0); lawyers and assistants get `null`.

**`GET /api/templates/{template_id}`**

- **Returns:** one `TemplateOut`, active or not, for any firm role, with `draft_count` as in the list. Only the list endpoint hides inactive templates from non-admins.

**`POST /api/templates`**

- **Body:**

  | Field | Rule |
  |---|---|
  | `name` | Required, non-blank, ≤ 200 characters |
  | `description` | Optional, ≤ 2000 characters |
  | `case_type`, `procedural_stage`, `objective` | Active taxonomy keys of the firm, or `null` (= not restricted) |
  | `language` | The language of the drafted document: an output language of the firm's legal profile (Hungarian firms: `hu`; India firms: `en`, `hi`, `mr`), otherwise `422 validation_error` (`fields.language: ["invalid_language"]`). Omitted: the firm's default language |
  | `is_active` | Boolean, default `true` |
  | `is_starter` | Boolean, default `false` (a template shipped with a legal profile) |
  | `sections` | 1–20 items |
  | `sections[].key` | Unique; lowercase letters, digits and `_`; 2–40 characters |
  | `sections[].title` | Non-blank, ≤ 200 characters |
  | `sections[].kind` | `ai` or `fixed` |
  | `sections[].instructions` | ≤ 4000 characters; required for `ai` sections |
  | `sections[].fixed_text` | ≤ 8000 characters; required for `fixed` sections |
  | `sections[].required` | Boolean, default `true`. An `ai` section with `required: false` becomes a flagged `[[HIÁNYZÓ: …]]` paragraph (`[[MISSING: …]]` in English, Hindi and Marathi drafts) instead of failing the draft when the model refuses, truncates or returns unusable output. |

- **Placeholders in `fixed_text`:** only the 18 allowlisted placeholders are replaced, by single-pass string replacement (no template engine): `{{case.title}}`, `{{case.reference_no}}`, `{{case.client_name}}`, `{{case.opposing_party}}`, `{{today}}` and `{{firm.name}}`; since 2026-12-11 also the court details of the case, `{{case.court_name}}`, `{{case.court_case_number}}`, `{{case.cnr_number}}`, `{{case.judge_name}}`, `{{case.filing_date}}` and `{{case.opposing_advocate}}` (`{{case.filing_date}}` is written as a date in the template's language, like `{{today}}`), and the details of the user who generates the draft, `{{advocate.name}}`, `{{advocate.designation}}`, `{{advocate.enrolment_no}}`, `{{advocate.phone}}`, `{{advocate.email}}` and `{{advocate.office_address}}` (`GET`/`PUT /api/auth/me/advocate-profile`, [2.2](#22-authentication-and-account-apiauth); the name falls back to the user's full name). Other `{{…}}` text is **not rejected** when the template is saved; it is kept verbatim in the draft and the paragraph is flagged for review. A placeholder whose case field or advocate detail is empty becomes a `[[HIÁNYZÓ: …]]` marker, or `[[MISSING: …]]` in an English, Hindi or Marathi template (`backend/verdictum/services/templates.py`).
- **Errors:** `422 duplicate_section_key`, `422 invalid_template` (`fields.<field>: ["unknown_taxonomy_key"]`), `422 validation_error` (`required_for_ai_section`, `required_for_fixed_section`).
- **Audit:** `template.created` (with `language` and `is_starter`).

**`PUT /api/templates/{template_id}`**

- **Behaviour:** replaces the whole template and increments `version`. All taxonomy keys are validated again, so a key whose item was deactivated must be changed before the template can be saved. `language` and `is_starter` left out keep their stored values; the stored language is accepted even when the profile no longer allows it. Clearing the starter flag (`is_starter: false` on a starter template, *Mark as reviewed*) also removes the starter notice ("Starter template – must be reviewed by an advocate before use…", in the template's language) from the start of the description.
- **Existing drafts:** stored draft versions never change. `drafts.template_version` records the template version a draft was generated from. A later AI revision of a section reads that section's *current* template instructions.
- **Audit:** `template.updated` (with `language` and `is_starter`).

**`POST /api/templates/{template_id}/copy`**

- **Body** (optional, since 2026-11-16, [FU-38](follow-ups.md#fu-38-copy-a-template)): `{name?}`, non-blank, at most 400 characters; no other field.
- **Behaviour:** creates a new template of the firm with the source's description, `case_type`, `procedural_stage`, `objective`, `language`, `is_starter` and sections, at `version` 1 and **inactive** (`is_active: false`), so it is not offered for new drafts until an administrator switches it on and saves it. The copy shares nothing with the source: later changes of either leave the other as it is. `name` is cut to 200 characters; without it the copy keeps the source's name. The editor sends the source's name with a suffix in the user's interface language ("(copy)", "(másolat)", "(प्रति)", "(प्रत)"), shortening the source's name so that the whole name fits. Nothing is validated again: a taxonomy key deactivated since, or a stored language the profile no longer allows, is copied as it is, and the next `PUT` of the copy validates as usual. The source may be active or inactive.
- **Returns:** `201` with the copy's `TemplateOut` (`draft_count` 0).
- **Errors:** `404 not_found` for another firm's template, as for an unknown id; `403 forbidden` for lawyers and assistants; `422 validation_error` for a blank or too long `name` or an unknown field.
- **Audit:** `template.created` with `{version: 1, sections, is_active: false, language, is_starter, source_template_id, source_version}`.

**`DELETE /api/templates/{template_id}`**

- **Behaviour:** *deactivates* the template (soft delete, idempotent), so existing drafts keep it. Deactivated templates cannot start new drafts (`409 template_inactive`). The permanent delete (`?permanent=true`) follows below.
- **Audit:** `template.updated` (`change: "deactivated"`), only when the template was active.

**`DELETE /api/templates/{template_id}?permanent=true`**

- **Behaviour** (since 2026-11-12, [FU-25](follow-ups.md#fu-25-delete-a-template-that-no-draft-uses)): deletes the template for good, active or inactive, when no draft of the firm was made from it (`draft_count` 0): the row is gone, and the id answers `404 not_found` afterwards. A default or starter template of the legal profile deleted this way comes back with `POST /api/admin/settings/install-defaults` (*Install missing defaults*), which matches templates by name. The foreign key `drafts.template_id` refuses the delete in the database as well, also for a draft created at the same moment (the same `409`); a draft that the delete beats is refused with `422 invalid_template` (§2.10). Of two permanent deletes at the same moment, the one that comes second finds no row and answers `404`, so the template is deleted and audited once.
- **Errors:** `409 template_in_use` (`details.draft_count`) while a draft of the firm refers to the template, which stays unchanged (it can still be deactivated); `404 not_found` for another firm's template, as for an unknown id, and for a template deleted in the meantime; `403 forbidden` for lawyers and assistants.
- **Audit:** `template.deleted` with `{name, language, is_starter, version}`.

### 2.10 Drafts

Router: `backend/verdictum/api/drafts.py` · Service and jobs: `backend/verdictum/services/drafting.py` · Export: `backend/verdictum/services/docx_export.py` (review copy), `docx_filing.py` (filing copy), `pdf_export.py` (PDF)

| Method | Path | Access | CSRF | Limit | OK |
|---|---|---|---|---|---|
| POST | `/api/cases/{case_id}/drafts` | Full; case `editor+` | yes | `ai` | 202 |
| GET | `/api/cases/{case_id}/drafts` | Full; case `viewer+` | — | — | 200 |
| GET | `/api/drafts/{draft_id}` | Full; case `viewer+` | — | — | 200 |
| GET | `/api/drafts/{draft_id}/versions/{version_no}` | Full; case `viewer+` | — | — | 200 |
| POST | `/api/drafts/{draft_id}/revise` | Full; case `editor+` | yes | `ai` | 202 |
| POST | `/api/drafts/{draft_id}/versions` | Full; case `editor+` | yes | — | 201 |
| PATCH | `/api/drafts/{draft_id}` | Full; case `editor+`; finalising or reopening needs `owner` | yes | — | 200 |
| DELETE | `/api/drafts/{draft_id}` | Full; case `owner` | yes | — | 204 |
| GET | `/api/drafts/{draft_id}/versions/{version_no}/export.docx` | Full; case `editor+` | — | — | 200 |
| GET | `/api/drafts/{draft_id}/versions/{version_no}/export.pdf` | Full; case `editor+` | — | `pdf-export` | 200 |

**`POST /api/cases/{case_id}/drafts`**

- **Body:** `{template_id, title?: ≤ 300 (defaults to the template name), instructions?: ≤ 4000}`.
- **Effects:** creates the draft with `status: "draft"`, `current_version_no: 0` and `generation_state: "running"`, and enqueues `draft.generate`. Where the firm's administrator switched batch drafting on and the deployment allows it (not on Bedrock, not with `VERDICTUM_AI_BATCH_ENABLED=false`), the draft is generated through the Message Batches API at half price (`generation_mode: "batch"`; ready within 24 hours; the lawyer gets an e-mail when it is ready or failed, [ai-costs.md §5.6](ai-costs.md#56-batch-drafting)).
- **Returns:** `DraftSummary` = `{id, case_id, title, template {id, name}, status, current_version_no, generation_state, generation_progress {done, total}, generation_error_code, generation_mode, created_at, updated_at}`. `generation_mode` (since 2026-11-03) is `batch` while the pending generation runs in batch mode and `standard` otherwise, also when the draft is idle.
- **Errors:** `402 ai_budget_exceeded`, `422 invalid_template` (`fields.template_id: ["unknown_template"]`: unknown template or no sections, also when a permanent delete of the template commits while the draft is being created), `409 template_inactive`, `409 no_documents_ready`.
- **Note:** the drafting endpoints check for at least one `ready` document (`drafting.ensure_documents_ready`), while analysis and Q&A require a ready document *with extracted text*. If the only ready documents have no text, the request is accepted and the job then fails with `no_documents_ready`.
- **Audit:** `draft.created` (template id and version, whether instructions were given, and `batch`: whether it is generated in batch mode).

**`GET /api/cases/{case_id}/drafts`**

- **Returns:** `[DraftSummary]`, newest first.

**`GET /api/drafts/{draft_id}`**

- **Returns:** `DraftSummary` plus `versions: [{version_no, source, feedback, created_at, created_by}]` (newest first) and `current: DraftVersionOut | null`.
- **Version content:** see [Data model](data-model.md) for the shape of `content` (sections → paragraphs with `sources`, `support`, `needs_review`, plus a `review` summary).

**`GET /api/drafts/{draft_id}/versions/{version_no}`**

- **Returns:** one version with its `content`. `source` is `ai_generate`, `ai_revise` or `manual_edit`.

**`POST /api/drafts/{draft_id}/revise`**

- **Body:** `{feedback: 1–4000, section_keys?: [≤ 20 keys]}`. When `section_keys` is omitted, every AI section is revised.
- **Effects:** enqueues `draft.revise`. The job regenerates only the targeted AI sections of the current version and copies every other section verbatim.
- **Errors:**
  - `402 ai_budget_exceeded`.
  - `409 generation_in_progress`, `409 draft_final`, `409 no_documents_ready`.
  - `409 conflict`: the draft has no version yet.
  - `422 validation_error`: `unknown_section`, `not_ai_section` or `no_ai_sections`.
- **Audit:** `draft.revised`.

**`POST /api/drafts/{draft_id}/versions`** (manual edit)

- **Body:**
  - `base_version_no` (≥ 1).
  - `sections`: 1–50 items, each `{key, paragraphs}`.
  - `paragraphs`: up to 500 items, each `{id: "p-xxxxxxxx", text: ≤ 20,000, needs_review?: bool}`.
- **Rules:**
  - Listed paragraphs get the new text. Empty text removes the paragraph. Unlisted paragraphs are copied unchanged.
  - `needs_review: false` marks a paragraph as reviewed. It has no effect while a `[[HIÁNYZÓ: …]]` or `[[MISSING: …]]` marker is still in the text.
  - `needs_review: true` flags a paragraph for review; without a review note it gets "Flagged for review by the advocate" in the draft language.
  - A paragraph whose new text no longer has the marker its old text had is cleared automatically when the marker was the only reason for the flag: no review note, the generic marker note, or the note of template text that lists empty case fields ("Missing from the case data: reference number."). Any other note (an unknown placeholder, the lawyer's or the model's) keeps the flag.
- **Concurrency:** optimistic. `base_version_no` must equal `current_version_no`.
- **Returns:** the new `manual_edit` version.
- **Errors:**
  - `409 version_conflict` (`details.current_version_no`), `409 generation_in_progress`, `409 draft_final`.
  - `422 unknown_paragraph` (`details.section_key`, `details.paragraph_id`).
  - `422 validation_error`: `no_changes` or `duplicate_paragraph_id`.
- **Audit:** `draft.edited`.

**`PATCH /api/drafts/{draft_id}`**

- **Body:** `{title?, status?: "draft" | "in_review" | "final"}`. A body without `title` and `status` returns `422` (`body: ["empty_update"]`).
- **Status rules** (`drafting.change_status`):
  - Editors may switch between `draft` and `in_review`.
  - Only an `owner` may set `final` or move a draft out of `final` (`403 forbidden` otherwise).
  - Moving to `in_review` or `final` requires at least one version and no running generation (`409 invalid_status_transition`).
  - Setting the current status again is a no-op (not audited).
- **Title:** an editor can rename a draft in any status, including `final` (there is no `draft_final` check on the title).
- **Audit:** `draft.updated` (title), `draft.status_changed`.

**`DELETE /api/drafts/{draft_id}`**

- **Effects:** deletes the draft and all of its versions, in any status. A job still queued or running for it becomes a no-op.
- **Audit:** `draft.deleted`.

**`GET /api/drafts/{draft_id}/versions/{version_no}/export.docx`**

- **Query:** `mode`: `review` (the default: the review copy described below) or, since 2026-12-11, `filing` (the clean copy for the court, below). Any other value, an empty one included, is `422 validation_error`. The SPA of a Hungarian firm asks for the review copy without `mode`, as before; the export menu of an India-profile firm offers both copies ([Workflows §2.11](workflows.md#211-export-to-word-and-pdf)). The API accepts `mode=filing` for every firm.
- **Returns:** an editable A4 Word document (`application/vnd.openxmlformats-officedocument.wordprocessingml.document`) of any version, whatever the draft's status, as an attachment.
- **Content:** the firm name in the page header, the review notice "MI által támogatott tervezet – ügyvédi felülvizsgálat szükséges", superscript citation markers with a closing "Források" (sources) list (quote plus verified or not), yellow-highlighted flagged paragraphs with a Word comment explaining the flag, and bold red `[[HIÁNYZÓ: …]]` (missing information) placeholders (`backend/verdictum/services/docx_export.py`).
- **Languages:** the labels, the notice, dates and page labels follow the draft's language (`content.generation.output_language`; a version without it is Hungarian and exported exactly as above). English, Hindi and Marathi drafts get English, Hindi or Marathi labels (for example "Sources"), the Word language `en-IN` (plus `hi-IN` or `mr-IN`) and Nirmala UI as the complex-script font (named, not embedded); a draft from a starter template carries an extra notice that an advocate must review it. The file is named `<title>_v<n>.docx` (UTF-8 in `filename*`); when the title has nothing usable for the ASCII `filename` (a Devanagari title), that name falls back to `tervezet` for Hungarian drafts and `draft` for the others.
- **Filing copy (`mode=filing`):** the same version without the parts of the review copy: no title block, AI notice, header or footer text, page numbers, sources list, missing-information list, Word comments or highlights; `[[MISSING: …]]` markers stay visible in bold red. A4 with the court's margins, Times New Roman 14 pt, the cause title, signature, verification and docket laid out from the section keys, and typed paragraph numbers turned into Word numbering ([Workflows §2.11.1](workflows.md#2111-the-filing-copy-india-profile); `backend/verdictum/services/docx_filing.py`). The file is named `<title>_v<n>_filing.docx`.
- **Errors:** `403 forbidden` for a case viewer (viewers read drafts but export nothing); `404 not_found` for a draft of another firm, an unknown draft or version, and a caller who is not a member of the case (a firm administrator too); `422 validation_error` for an unknown `mode`.
- **Audit:** `draft.exported` with `{version_no, format: "docx", mode, bytes}` (`mode` since 2026-12-11; an export without `mode`, such as every export of a Hungarian firm, is recorded as `review`).

**`GET /api/drafts/{draft_id}/versions/{version_no}/export.pdf`** (since 2026-12-11)

- **Query:** `mode`, as for `export.docx`: `review` (the default) or `filing`.
- **Returns:** that Word export converted to PDF (`application/pdf`, an attachment with `nosniff`) by LibreOffice without a GUI (`backend/verdictum/services/pdf_export.py`): the page size and margins of the Word file, fonts embedded (in the api image metric-compatible substitutes: Liberation Serif for Times New Roman, Carlito and Caladea for Calibri and Cambria, and Noto Sans Devanagari, which is not metric-compatible, for Nirmala UI). Named `<title>_v<n>.pdf` or `<title>_v<n>_filing.pdf`. The read transaction ends before the conversion starts, so no database connection is held while LibreOffice runs.
- **Limits:** `pdf-export`, 60 per hour per user ([1.7](#17-rate-limits)); at most `VERDICTUM_PDF_MAX_CONCURRENT` conversions at once per API process, each stopped after `VERDICTUM_PDF_TIMEOUT_SECONDS` ([Deployment §5.11](deployment.md#511-pdf-export-of-drafts-libreoffice)).
- **Errors:** those of `export.docx`, plus `503 pdf_unavailable` when the server has no LibreOffice (`pdf_export: false` in `GET /api/meta`) and `503 pdf_failed` when the conversion fails, takes longer than the timeout, or finds no free conversion slot within it. A failed conversion is not audited.
- **Audit:** `draft.exported` with `{version_no, format: "pdf", mode, bytes}` (the size of the PDF).

### 2.11 Administration (`/api/admin`)

Router: `backend/verdictum/api/admin.py` · Service: `backend/verdictum/services/admin/` (one module per area) · Schemas: `backend/verdictum/schemas/admin.py`

**Access:** every route needs **Full** access with firm role `admin`. The router enforces this with a router-level dependency, so a new route cannot forget it. Other roles get `403 forbidden`, and objects of other firms answer `404`.

| Method | Path | CSRF | Limit | OK |
|---|---|---|---|---|
| GET | `/api/admin/users` | — | — | 200 |
| PATCH | `/api/admin/users/{user_id}` | yes | — | 200 |
| POST | `/api/admin/users/{user_id}/reset-mfa` | yes | — | 200 |
| POST | `/api/admin/users/{user_id}/revoke-sessions` | yes | — | 200 |
| POST | `/api/admin/users/{user_id}/unlock` | yes | — | 200 |
| POST | `/api/admin/invitations` | yes | `invite-create:user` | 201 |
| GET | `/api/admin/invitations` | — | — | 200 |
| DELETE | `/api/admin/invitations/{invitation_id}` | yes | — | 204 |
| GET | `/api/admin/settings` | — | — | 200 |
| PATCH | `/api/admin/settings` | yes | — | 200 |
| POST | `/api/admin/settings/install-defaults` | yes | — | 200 |
| GET | `/api/admin/ai-settings` | — | — | 200 |
| PATCH | `/api/admin/ai-settings` | yes | — | 200 |
| GET | `/api/admin/hearing-reminders` | — | — | 200 |
| PATCH | `/api/admin/hearing-reminders` | yes | — | 200 |
| GET | `/api/admin/usage` | — | — | 200 |
| GET | `/api/admin/usage/export.csv` | — | `usage-export:user` | 200 |
| GET | `/api/admin/audit` | — | — | 200 |
| GET | `/api/admin/audit/export.csv` | — | `audit-export:user` | 200 |
| GET | `/api/admin/jobs` | — | — | 200 |
| POST | `/api/admin/jobs/{job_id}/retry` | yes | — | 202 |
| GET | `/api/admin/taxonomy` | — | — | 200 |
| POST | `/api/admin/taxonomy` | yes | — | 201 |
| PATCH | `/api/admin/taxonomy/{item_id}` | yes | — | 200 |

**Users**

- **`GET /admin/users`**
  - **Returns:** `[{id, email, full_name, role, locale, is_active, mfa_enabled, locked_until, failed_login_count, active_sessions, last_login_at, created_at}]`, covering active and inactive users.
- **`PATCH /admin/users/{id}`**
  - **Body:** `{role?, is_active?, email?}`, at least one of them. `email` (since 2026-11-16, [FU-41](follow-ups.md#fu-41-let-an-administrator-change-a-users-e-mail-address)) is the new sign-in address, trimmed, lower-cased and checked like an invitation's (`422 validation_error` otherwise).
  - **Effects:** deactivating a user revokes all of their sessions and their calendar subscription link (India profile). Users are deactivated, never deleted. An admin may change their own role as long as another active admin remains. A new `email` replaces the address the user signs in with (the same address in another case is no change); it revokes all of the user's sessions, except the caller's current session when admins change their own address (as *Revoke sessions* does), and leaves the password, two-step verification, cases and work as they are. An open invitation to the address does not block it (as for invitations, only accounts count), but that invitation can then no longer be accepted (`409 email_taken`). When e-mail is configured (`VERDICTUM_SMTP_HOST`), two `email_change.notice` jobs are queued in the same transaction: a short notice in the user's interface language to the previous and to the new address ([Deployment §5.10](deployment.md#510-outgoing-e-mail-smtp)); a notice that cannot be sent never undoes the change. All fields of one request are applied together or not at all.
  - **Errors:** `409 cannot_modify_self` (deactivating yourself), `409 last_admin` (the change would leave the firm without an active admin), `409 email_in_use` (the address belongs to another account in *any* firm; the firm is not disclosed).
  - **Audit:** `user.updated`, `user.deactivated`, `user.reactivated`, `user.email_changed` (`{old_email, new_email, revoked_sessions, kept_current}`).
- **`POST /admin/users/{id}/reset-mfa`**
  - **Effects:** clears the user's MFA secret, pending secret and recovery codes, and revokes their sessions.
  - **Errors:** `409 cannot_modify_self`.
  - **Audit:** `user.mfa_reset`.
- **`POST /admin/users/{id}/revoke-sessions`**
  - **Effects:** signs the user out everywhere and revokes their calendar subscription link (India profile). For your own account, the current session is kept.
  - **Audit:** `auth.session.revoked`, and `hearing.feed_revoked` when a link existed.
- **`POST /admin/users/{id}/unlock`**
  - **Effects:** clears `locked_until` and the failed-login counter.
  - **Audit:** `user.unlocked`.

**Invitations**

- **`POST /admin/invitations`**
  - **Body:** `{email, role}`.
  - **Returns:** `{id, email, role, expires_at, invite_url}`. This response is the **only** place the token appears; the admin copies the link to the invitee (e-mail delivery is not implemented).
  - **Effects:** the invitation expires after 72 hours. Re-inviting the same address revokes the firm's earlier pending invitations for it.
  - **Errors:** `409 email_in_use` (the address already has an account in *any* firm; the firm is not disclosed).
  - **Audit:** `user.invited`.
- **`GET /admin/invitations`**
  - **Returns:** pending invitations only. Tokens are never returned.
- **`DELETE /admin/invitations/{id}`**
  - **Behaviour:** idempotent for already revoked or expired invitations.
  - **Errors:** `409 invitation_invalid` once the invitation has been accepted.
  - **Audit:** `invitation.revoked`.

**Firm settings**

- **`GET /admin/settings`**
  - **Returns:** `{name, mfa_required, monthly_ai_budget_usd, legal_profile, default_content_language, ocr_vision_fallback}`.
- **`PATCH /admin/settings`**
  - **Body:** a partial update.
    - `monthly_ai_budget_usd`: 0–100,000 with 2 decimal places. `null` means unlimited; `0` disables AI. Always US$: the English, Hindi and Marathi interface take the budget in whole rupees and send `round(rupees / usd_inr_rate, 2)` ([`GET /api/meta`](#24-directory-taxonomy-and-metadata)).
    - `mfa_required`: enabling it does not end any session. Users without MFA are limited to enrolment from their next request on.
    - `legal_profile` (`hu`, `in`), `default_content_language` (one of the output languages of the new or current profile, otherwise `422 validation_error` with `fields.default_content_language = ["invalid_language"]`; the stored value is accepted while the profile stays the same) and `ocr_vision_fallback` (the firm's switch for vision OCR; vision also needs the deployment switch `VERDICTUM_OCR_VISION_FALLBACK`); none of them may be `null`.
  - **Profile switch:** non-destructive. A default language the new profile does not allow is corrected, vision OCR is switched off on `hu` → `in` unless the same request sets it (a switch never turns it on), and the new profile's missing taxonomy items and starter templates are installed.
  - **Returns:** the updated settings, as `GET`.
  - **Concurrency:** the firm row is locked, so a profile switch and a concurrent `install-defaults` run one after the other and install nothing twice.
  - **Audit:** `settings.updated`, with before and after values (`{changes: {field: {from, to}}}`, also for `default_content_language` and `ocr_vision_fallback`); a profile switch is recorded as `firm.legal_profile_changed` instead (`from`, `to`, the installed `taxonomy_keys` and `template_names`, and any automatic correction: `default_content_language {from, to}`, `ocr_vision_fallback {from: true, to: false}`), and the other fields of the same request go into `settings.updated`.
- **`POST /admin/settings/install-defaults`**
  - **Effects:** installs the firm's legal-profile taxonomy items and default (starter) templates that are missing; nothing existing is changed. A category the firm deactivated stays inactive and does not block the template that refers to it. New categories are sorted after the firm's existing ones.
  - **Returns:** `{taxonomy_keys: ["kind:key", …], template_names: [...]}` (what was added; empty lists when everything was already there, so the call is idempotent). Hungarian profile: 14 taxonomy items and the four default Hungarian templates. India profile: 37 taxonomy items and 25 starter templates (`is_starter: true`: nine general ones and, since 2026-12-11, sixteen English court papers for the Debts Recovery Tribunal, which an India firm created earlier gets from this call), whose statutory references are marked "verify" and whose Hindi and Marathi text is machine-written; an advocate must review them before use.
  - **Audit:** `firm.defaults_installed` (`{legal_profile, taxonomy_keys, template_names}`) when something was added. `python -m verdictum.cli create-admin --install-defaults` writes the same event with `via: "cli"`, and the demo seed writes it for the India demo firm with `via: "seed"`.

**AI model and effort per feature**

The Claude model and effort of each AI feature for the whole firm (`backend/verdictum/ai/model_choice.py`). Features: `analysis` (the three analysis steps), `draft` (draft generation), `revise` (*Revise with AI*), `qa` and `ocr` (vision OCR of low-confidence scans). Without a firm choice a feature runs on the deployment default: model `VERDICTUM_AI_MODEL_<FEATURE>`, else `VERDICTUM_ANTHROPIC_MODEL`; effort `VERDICTUM_AI_EFFORT_<FEATURE>`. Nothing of this reaches other roles: `/api/auth/me` and `/api/meta` carry no firm choice (`/api/meta.model` stays the deployment's `VERDICTUM_ANTHROPIC_MODEL`), and the model that answered stays visible on analysis runs, Q&A answers and drafts as before.

- **`GET /admin/ai-settings`**
  - **Returns:** `{llm_provider, features: [{feature, override, default, effective, server_fallback, max_output_tokens}], models: [{model, efforts, server_fallback}], batch_drafting: {enabled, available, unavailable_reason, poll_seconds, email_enabled}}`, the features in the order above. `override` is the firm's `{model, effort}` or `null`, `default` the deployment default, `effective` what new AI work runs with. `features[].server_fallback` says whether a refusal of the feature's effective model is retried server-side on another model (Claude API with `VERDICTUM_AI_FALLBACKS` only; never for Claude Haiku 5.5). `max_output_tokens` is the feature's output cap, thinking included (`VERDICTUM_AI_MAX_OUTPUT_TOKENS_<FEATURE>`, else `VERDICTUM_AI_MAX_OUTPUT_TOKENS`; set by the deployment, not by the firm; since 2026-11-02). `models` lists what a firm may choose: `claude-opus-5-5`, `claude-sonnet-5-5` and `claude-haiku-5-5`, each with the efforts `low`, `medium`, `high`, `xhigh`, `max` (Anthropic's effort documentation, read 2026-10-28). `models[].server_fallback` applies the same check to that model in this deployment (since 2026-11-02; before, it only said whether the model has a fallback at all): `true` only on the Claude API with `VERDICTUM_AI_FALLBACKS` on and for a model that has the fallback, so it is `false` for every model with the demo provider, on Bedrock, with fallbacks off, and always for Claude Haiku 5.5. Model ids are Claude API ids; on Bedrock the provider adds `anthropic.`. `batch_drafting` (since 2026-11-03, [FU-8](follow-ups.md#fu-8-use-the-batch-api-for-analysis-and-drafting-at-half-price)): `enabled` is the firm's setting (`firms.ai_batch_drafting`, off by default); `available` is `false` with `unavailable_reason` `bedrock` (Amazon Bedrock has no Message Batches API) or `disabled_by_deployment` (`VERDICTUM_AI_BATCH_ENABLED=false`); `poll_seconds` is `VERDICTUM_AI_BATCH_POLL_SECONDS`; `email_enabled` says whether the deployment sends e-mail.
- **`PATCH /admin/ai-settings`**
  - **Body:** `{features?: {<feature>: {model, effort} | null, …}, batch_drafting?: boolean}` with at least one of the two, and at least one feature when `features` is given. `null` returns the feature to the deployment default; features not listed keep their setting. `batch_drafting` switches batch drafting on or off for new drafts of the firm (drafts already started keep their mode).
  - **Errors:** `422 validation_error` with `fields`: `features.<feature>` = `["unknown_feature"]`, `features.<feature>.model` = `["unknown_model"]` (not one of the three models), `features.<feature>.effort` = `["unsupported_effort"]` (not an effort that model accepts). Nothing is stored when any feature is invalid. A malformed body (missing `effort`, unknown keys, an empty `features`, neither `features` nor `batch_drafting`) is a plain `422 validation_error`. `409 ai_batch_unavailable` (`details.reason`: `bedrock` or `disabled_by_deployment`) when `batch_drafting: true` is asked where the deployment cannot use it; nothing is stored then. Switching it off is always possible.
  - **Effects:** stored in `firms.ai_model_settings` (the firm row is locked). New AI work of every user of the firm uses it: analysis steps, Q&A, draft generation, revision and vision OCR resolve the model and effort once when they start, so a job that is already running keeps its model and all sections of one draft use one model (a draft job keeps its choice through automatic retries; an administrator's retry of a failed job takes the current one).
  - **Returns:** the new state, as `GET`.
  - **Audit:** one `firm.ai_model_settings_changed` per feature whose stored choice changed, with `{feature, previous_model, previous_effort, previous_is_default, new_model, new_effort, new_is_default}` (`*_is_default`: that side is the deployment default); `firm.ai_batch_drafting_changed` with `{previous, new}` when batch drafting changed. Saving the same values again writes nothing.

**Hearing reminders** (India profile, since 2026-11-16,
[FU-51](follow-ups.md#fu-51-a-reminder-on-the-morning-of-a-hearing-and-reminder-times-per-firm);
`backend/verdictum/services/admin/hearing_reminders.py`)

When the firm's hearing reminders are sent ([2.5.1](#251-hearing-diary-and-calendar-india-profile)): the e-mail the evening before a hearing and the one on its morning, each at a whole local hour in the profile's timezone (Asia/Kolkata). A firm without a hearing diary (Hungary) gets `404 not_found`.

- **`GET /admin/hearing-reminders`**
  - **Returns:** `{timezone, deployment_enabled, email_enabled, evening: HearingReminderTime, morning_enabled, morning: HearingReminderTime}` with `HearingReminderTime` = `{hour, default_hour, override, min_hour, max_hour}`: the hour in use, the deployment default (`VERDICTUM_HEARING_REMINDER_HOUR`, 18, and `VERDICTUM_HEARING_MORNING_REMINDER_HOUR`, 8), the firm's own hour or `null`, and the bounds a firm may choose (evening 14 to 22, morning 5 to 11). `deployment_enabled` is `VERDICTUM_HEARING_REMINDERS_ENABLED`, `email_enabled` whether the deployment sends e-mail at all.
- **`PATCH /admin/hearing-reminders`**
  - **Body:** `{evening_hour?: integer | null, morning_enabled?: boolean, morning_hour?: integer | null}`, at least one; an hour is a whole number within its bounds, `null` returns it to the deployment default.
  - **Errors:** `422 validation_error` with `fields.evening_hour` or `fields.morning_hour` = `["out_of_range"]`, and then nothing is stored; a malformed body (an empty one, a string or fractional hour, `morning_enabled: null`, unknown keys) is a plain `422 validation_error`.
  - **Effects:** stored in `firms.hearing_reminder_hour`, `hearing_morning_reminder_hour` and `hearing_morning_reminders` (the firm row is locked). The worker's next pass uses them; a hearing already claimed is not claimed again. Every user of the firm sees the times on *Account security* (`firm.hearing_reminder_times` of `GET /api/auth/me`).
  - **Returns:** the new state, as `GET`.
  - **Audit:** `firm.hearing_reminders_changed` with `{fields, …}` and per changed field its `{previous, new}` (hours as the hour in use, with `previous_is_default` and `new_is_default`); saving the same values again writes nothing.

**Usage and costs**

- **`GET /admin/usage?from=YYYY-MM-DD&to=YYYY-MM-DD`**
  - **Period:** inclusive UTC days. The default is the current UTC month. With only `from`, the period runs to the end of that month; with only `to`, it starts on the first of that month. The maximum is 366 days.
  - **Returns:** `{period, totals, budget {monthly_usd, spent_this_month_usd, remaining_usd, exceeded}, by_day, by_user, by_case (top 100), by_purpose, by_feature, recent (last 50 calls)}`. `by_feature` (since 2026-11-02) lists `{feature, runs, truncated}` per AI feature (`analysis`, `draft`, `revise`, `qa`, `ocr`, in that order; only features with calls in the period): `truncated` counts the calls cut off at the feature's output cap (status `truncated`). Each call of `recent` carries `batch` (since 2026-11-03): `true` for a call through the Message Batches API (batch drafting), whose `cost_usd` is already the halved price and whose `latency_ms` is the time from submission to result.
  - **Errors:** `422 invalid_period`.
- **`GET /admin/usage/export.csv?from=YYYY-MM-DD&to=YYYY-MM-DD`** (since 2026-11-16, [FU-37](follow-ups.md#fu-37-export-ai-usage-and-costs-per-case-as-csv))
  - **Period:** as for `GET /admin/usage`; the usage page sends the period it shows.
  - **Returns:** a streamed UTF-8 CSV (with BOM, CRLF line ends), one row per AI call of the period, oldest first, of at most 100,000 rows, as of the moment of the request, named `verdictum-ai-usage-YYYYMMDD-YYYYMMDD.csv` after the period. Columns: `created_at` (UTC, ISO 8601), `case_id, case_reference_no, case_title, client_name, user_name, user_email, purpose, feature` (`analysis`, `draft`, `revise`, `qa` or `ocr`), `model, batch` (`yes` for a call through the Message Batches API, else `no`), `status, input_tokens, output_tokens, cache_read_input_tokens, cache_creation_input_tokens, cost_usd`. `cost_usd` is in US$ with six decimals and a dot, in every interface language (the page's rupee display is not exported). The case and the user are looked up in the caller's firm: a call without a case, or of a deleted case, leaves the case cells empty and keeps its cost. Headers: `X-Total-Count` (all calls of the period) and `X-Export-Truncated` (`true` when more than 100,000 matched).
  - **Safety:** cells a spreadsheet would evaluate as a formula are prefixed with `'`.
  - **Errors:** `422 invalid_period` (nothing is exported or audited), `429 rate_limited` (`usage-export:user`).
  - **Audit:** `usage.exported` with `{period: {from, to}, rows}`.

**Audit log**

- **`GET /admin/audit`**
  - **Query:** `action` (a prefix such as `auth.`), `actor_id`, `from`, `to`, `limit`, `offset`.
  - **Returns:** `{items: [{id, created_at, action, actor, target_type, target_id, case_id, ip, details}], total}`.
  - **Errors:** `422 invalid_period`, `422 validation_error` (`invalid_action`).
- **`GET /admin/audit/export.csv`**
  - **Query:** the same filters as above.
  - **Returns:** a streamed UTF-8 CSV (with BOM, CRLF line ends), newest first, of at most 100,000 rows, as of the moment of the request. Columns: `created_at, action, actor_email, target_type, target_id, case_id, ip, details_json`. Headers: `X-Total-Count` (all matching rows) and `X-Export-Truncated` (`true` when more than 100,000 rows matched).
  - **Safety:** cells a spreadsheet would evaluate as a formula are prefixed with `'`.
  - **Audit:** `audit.exported`. The export itself does not contain its own event.

**Jobs**

- **`GET /admin/jobs`**
  - **Query:** `status` (`queued` | `running` | `succeeded` | `failed`), `kind` (`document.ingest`, `analysis.run`, `draft.generate`, `draft.revise`, `budget_alert.email`, `draft.email` or `email_change.notice`, `hearing.reminder`; a malformed value gives `422 validation_error` with `invalid_kind`), `limit`, `offset`. Newest first.
  - **Returns:** `{items: [{id, kind, status, attempts, max_attempts, last_error, case_id, run_after, created_at, finished_at, case_title, subject, started_by}], total}`. `last_error` is a code plus a short message that never contains document text. Since 2026-11-16 ([FU-40](follow-ups.md#fu-40-name-the-case-the-document-or-draft-and-the-user-in-the-jobs-list)) each job also names, looked up in the admin's firm only: `case_title` (`null` without a case); `subject` = `{kind, id, label, deleted}` from the job's payload, `kind` `document` (`label` the file name; `document.ingest`), `analysis` (`label` the step `facts`, `issues` or `evidence`; `analysis.run`) or `draft` (`label` the title; `draft.generate`, `draft.revise`, `draft.email`), with `deleted: true` and `label: null` when the object no longer exists in the firm, and `subject: null` for a job without one (`budget_alert.email`); `started_by` = `{id, full_name, email}` or `null`: the document's uploader (also when a language change processes it again), the analysis run's or the draft's creator, the user of a revision while the draft's pending request is the job's, the lawyer a batch-draft e-mail goes to; `null` for a budget alert, a finished revision or a user who is not in the firm. Nothing of another firm is ever named.
- **`POST /admin/jobs/{id}/retry`** (returns the job as in the list, with its names)
  - **Effects:** re-queues a *failed* job (attempts reset, due now) and resets its domain object:
    - document → `processing`
    - analysis run → `queued`
    - draft → `generation_state: running`, resuming after the last finished section (a pending batch is collected,
      not submitted again); the model, effort and batch mode the job had pinned are dropped, so the retry takes
      the firm's current ones ([OB-7](open-bugs.md#ob-7-an-administrators-retry-of-a-failed-draft-job-kept-the-model-the-job-had-pinned))
    - AI budget alert e-mail (`budget_alert.email`) → nothing to reset; the job e-mails only the administrators
      who have not got the e-mail yet
    - batch-draft e-mail (`draft.email`) → nothing to reset; the job sends the e-mail about the draft again
    - address-change notice (`email_change.notice`, since 2026-11-16) → nothing to reset; the job sends its one
      notice again
    - hearing reminder (`hearing.reminder`, India profile) → nothing to reset; the job sends the member the reminder
      of the hearings of its day that are still due, unless the member switched that reminder off meanwhile; a
      morning reminder leaves out the hearings that have started by then and sends nothing once its day is over
  - **Errors:** `409 job_not_retryable` with `details.reason`:

    | Reason | Meaning |
    |---|---|
    | `not_failed` | Only failed jobs can be retried |
    | `target_missing` | The job's document, run or draft no longer exists |
    | `already_completed` | The object has already been processed |
    | `busy` | Another job is already working on the object |
    | `stale` | The draft request was superseded, or the revision base is outdated |

  - **Audit:** `job.retried`.

**Taxonomy** (case types, procedural stages, objectives)

- **`GET /admin/taxonomy?kind=`**
  - **Returns:** all items, inactive ones included, as `[{id, kind, key, label_hu, label_en, label_hi, label_mr, sort_order, is_active}]`, ordered by kind, sort order and key.
- **`POST /admin/taxonomy`**
  - **Body:** `{kind: "case_type" | "procedural_stage" | "objective", key, label_hu?, label_en, label_hi?, label_mr?, sort_order?: 0–100,000}`. Hungarian-profile firms need `label_hu`; in India-profile firms it is ignored and mirrors `label_en`. `label_hi` and `label_mr` are optional.
  - **Key rule:** 2–40 characters of lowercase letters, digits and `_`, starting with a letter or digit (`TAXONOMY_KEY_RE` in `backend/verdictum/services/admin/taxonomy.py`, plus `KEY_RE` in `backend/verdictum/services/taxonomy.py`).
  - **Labels:** 1–100 characters after trimming.
  - **Errors:** `409 taxonomy_key_exists`, `422 validation_error` (`fields.key: ["invalid_key"]`, `fields.label_hu` / `fields.label_en: ["invalid_label"]`; an unknown `kind` fails schema validation).
  - **Audit:** `taxonomy.created`.
- **`PATCH /admin/taxonomy/{id}`**
  - **Body:** `{label_hu?, label_en?, label_hi?, label_mr?, sort_order?, is_active?}`. `kind` and `key` cannot be changed. `label_hi` or `label_mr` set to `null` or blank removes the label. In India-profile firms `label_hu` is ignored: it follows `label_en` for items whose `label_hu` mirrors it, and a Hungarian item kept from an earlier `hu` profile keeps its Hungarian label.
  - **Effects:** an inactive item moves to the `inactive` lists of `GET /api/taxonomy` and cannot be used for new cases or templates. Existing cases and templates keep their key and show its label.
  - **Audit:** `taxonomy.updated` (before and after values).

---

## 3. Error code catalogue

Every code that the backend raises in an HTTP response, grouped by area. Unless stated otherwise, `details` is `null`.

### 3.1 Transport, authentication and generic

| Code | HTTP | Meaning | Raised by |
|---|---|---|---|
| `bad_request` | 400 | Malformed request, e.g. an invalid `Content-Length` | middleware |
| `not_authenticated` | 401 | No session, unknown token, revoked session or deactivated user | `deps._resolve_auth` |
| `session_expired` | 401 | Idle timeout or absolute lifetime reached; the session is revoked | `deps._resolve_auth` |
| `invalid_credentials` | 401 | Login failed. The same answer covers unknown accounts, inactive accounts and wrong passwords. | `POST /auth/login` |
| `forbidden` | 403 | Accessible object, but the firm or case role is too low | `require_firm_role`, `get_case_for_user`, draft finalisation |
| `csrf_failed` | 403 | `X-CSRF-Token` missing or wrong | `deps._resolve_auth` |
| `origin_rejected` | 403 | Unsafe request from an origin outside `VERDICTUM_ALLOWED_ORIGINS` | middleware |
| `mfa_required` | 403 | Session still needs the second factor | `deps._resolve_auth` |
| `mfa_enrollment_required` | 403 | The firm requires MFA and the user has not enrolled | `deps._resolve_auth` |
| `not_found` | 404 | Missing object, object of another firm, case content without membership, invalid invitation token or unknown route | everywhere |
| `method_not_allowed` | 405 | Unsupported HTTP method | framework |
| `account_changed` | 409 | The request names a user in `X-Verdictum-User` that is not the browser's active account (a tab still showing an account the browser has switched away from; a malformed value counts as another user). Checked before the CSRF token | `deps._resolve_auth` |
| `conflict` | 409 | Generic conflict, e.g. revising a draft that has no version yet, or changing the language of a document that is `uploaded` or `processing` (or that a concurrent request changed first) | drafting, `PATCH /documents/{id}` |
| `payload_too_large` | 413 | JSON or other body over `VERDICTUM_MAX_JSON_BODY_BYTES` | middleware |
| `unsupported_media_type` | 415 | Framework-level media type rejection | framework |
| `validation_error` | 422 | Request or field validation failed; `details.fields` (and `details.errors` from request parsing). Service-level field codes include `invalid_key` and `invalid_language` (a language the firm's legal profile does not allow, [1.11](#111-languages-and-legal-profiles)) | framework, services |
| `weak_password` | 422 | Password policy failed; `details = {field, reasons}` | password change, invitation accept |
| `rate_limited` | 429 | Rate limit reached, including the password-change, MFA setup, enable, disable and new-recovery-code, and invitation-accept limits; `details.retry_after` and a `Retry-After` header | `rate_limit` / `enforce_rate_limit` |
| `too_many_attempts` | 429 | Brute-force protection on the sign-in path (login lockout and limits, MFA verification); `details.retry_after` and `Retry-After` | auth |
| `internal_error` | 500 | Unexpected error, or a stored file that fails its integrity check; internals are never exposed | error handlers, document download, Q&A |
| `service_unavailable` | 503 | Database unavailable (readiness probe), or the API is unreachable behind Caddy (upstream 502–504) | `GET /ready`; Caddy edge |

### 3.2 Account and MFA

| Code | HTTP | Meaning |
|---|---|---|
| `invalid_mfa_code` | 400 | Wrong, reused or malformed TOTP or recovery code |
| `invalid_current_password` | 400 | Current password wrong (password change) |
| `invalid_password` | 400 | Password wrong (MFA disable, new recovery codes) |
| `mfa_required_by_firm` | 400 | MFA cannot be disabled because the firm enforces it |
| `mfa_already_enabled` | 409 | Setup or enable called while MFA is already active |
| `mfa_not_enabled` | 409 | Disable or new recovery codes called without MFA |
| `mfa_not_pending` | 409 | Verify called on a session that does not need it |
| `mfa_setup_required` | 409 | Enable called without a (valid) pending secret; start setup again |
| `account_limit_reached` | 409 | Login with `add_account` while the browser already holds the most accounts allowed at once; `details.max_accounts` (3). Checked before the password |

### 3.3 Users, invitations and cases

| Code | HTTP | Meaning |
|---|---|---|
| `email_taken` | 409 | An account with the invited e-mail already exists (invitation accept) |
| `email_in_use` | 409 | The address cannot be invited; it already has an account |
| `invitation_invalid` | 409 | The invitation was already accepted (revoke) |
| `cannot_modify_self` | 409 | Admin tried to deactivate themselves or reset their own MFA |
| `last_admin` | 409 | The change would leave the firm without an active admin |
| `already_member` | 409 | The user is already a member of the case |
| `user_inactive` | 409 | A deactivated user cannot be added to a case |
| `last_owner` | 409 | A case must keep at least one owner |
| `taxonomy_key_exists` | 409 | Duplicate `(firm, kind, key)` |
| `invalid_period` | 422 | Bad `from` / `to` date, `from` after `to`, or a period longer than 366 days |
| `job_not_retryable` | 409 | Job retry refused; `details.reason` is `not_failed`, `target_missing`, `already_completed`, `busy` or `stale` |

### 3.4 Upload validation

| Code | HTTP | Meaning / `details` |
|---|---|---|
| `file_too_large` | 413 | Over `VERDICTUM_MAX_UPLOAD_MB`; `details.max_bytes` when raised while spooling |
| `unsupported_file_type` | 415 | Not a valid PDF or DOCX; `details.reason` is `filename`, `extension`, `empty_file`, `content_mismatch`, `pdf_unreadable`, `pdf_no_pages`, `docx_unreadable` or `not_docx` |
| `pdf_encrypted` | 422 | Password-protected PDF |
| `too_many_pages` | 422 | More than `VERDICTUM_MAX_PAGES`; `details.page_count`, `details.max_pages` |
| `macro_not_allowed` | 422 | Macro-enabled extension, VBA project, macro content type or remote template; `details.reason` |
| `archive_suspicious` | 422 | DOCX ZIP fails the safety rules (too many entries, unsafe or duplicate names, encrypted entries, compression ratio, sizes); `details.reason` |

### 3.5 AI features (analysis, Q&A, drafting)

| Code | HTTP | Meaning |
|---|---|---|
| `ai_budget_exceeded` | 402 | The firm's monthly AI budget is used up. A firm admin can raise it under Settings. `firm.ai_available` of `GET /api/auth/me` is `false` in the same state, and the SPA reloads `me` after this code. |
| `no_documents_ready` | 409 | Analysis and Q&A: no `ready` document with extracted text. Drafting: no `ready` document at all. |
| `analysis_in_progress` | 409 | A run of this step, created in the last 2 hours, is still queued or running |
| `analysis_not_succeeded` | 409 | `GET /api/analyses/{analysis_id}/export.docx` of a run that is queued, running or failed: only a succeeded run exports |
| `ai_unavailable` | 503 | Provider temporarily unavailable (rate limit, overload, timeout). Q&A only; background jobs retry instead. |
| `ai_refused` | 422 | The model declined the request |
| `ai_output_truncated` | 502 | Output exceeded the maximum length and was discarded |
| `ai_misconfigured` | 503 | Provider credentials, permissions or model id are wrong |
| `ai_request_failed` | 502 | The provider rejected the request, or the response was unusable |
| `ai_batch_unavailable` | 409 | `PATCH /api/admin/ai-settings` with `batch_drafting: true` where the deployment cannot draft in batch mode; `details.reason`: `bedrock` or `disabled_by_deployment` |

### 3.6 Templates and drafts

| Code | HTTP | Meaning / `details` |
|---|---|---|
| `invalid_template` | 422 | Unknown template, template without sections, or a taxonomy key that does not exist |
| `duplicate_section_key` | 422 | Section keys must be unique; `details.fields` and `details.key` |
| `template_inactive` | 409 | The chosen template has been deactivated |
| `template_in_use` | 409 | `DELETE /api/templates/{template_id}?permanent=true` while drafts of the firm were made from the template; `details.draft_count` |
| `generation_in_progress` | 409 | The draft is being generated or revised; try again later |
| `draft_final` | 409 | Final drafts cannot be edited or revised; an owner must reopen the draft first |
| `version_conflict` | 409 | `base_version_no` is stale; `details.current_version_no` |
| `invalid_status_transition` | 409 | Unknown status, or no version yet, or generation running |
| `unknown_paragraph` | 422 | Paragraph or section id not in the base version; `details.section_key`, `details.paragraph_id` |
| `pdf_unavailable` | 503 | `GET /api/drafts/{draft_id}/versions/{version_no}/export.pdf` on a server without LibreOffice (`pdf_export: false` in `GET /api/meta`); the Word export still works |
| `pdf_failed` | 503 | The PDF conversion failed, took longer than `VERDICTUM_PDF_TIMEOUT_SECONDS`, or found no free conversion slot within that time; try again or export the Word file. Not audited |

---

## 4. Background error and warning codes

Background jobs do not answer HTTP requests. Their outcome is stored on the domain row and surfaced in the UI and the admin job list:

- `documents.error_code`
- `analysis_runs.error_code` and `error_message`
- `drafts.generation_error_code`
- `jobs.last_error`, formatted as `code: short message`

| Code | Where | Meaning |
|---|---|---|
| `pdf_encrypted`, `pdf_unreadable`, `docx_unreadable`, `too_many_pages`, `unsupported_file_type`, `archive_suspicious`, `macro_not_allowed` | document | Re-validation or extraction of the stored file failed |
| `file_missing`, `file_corrupted` | document | The encrypted blob is missing or fails its integrity check |
| `storage_unavailable`, `database_unavailable` | document (retryable) | Transient I/O problem; the job is retried with backoff |
| `no_documents_ready` | analysis, draft | No passages to work from |
| `ai_unavailable` | analysis, draft (retryable) | Retried with backoff; when the retries run out, the job fails with this code |
| `ai_batch_expired` | draft (retryable) | Batch drafting: a section's batch request expired (24 hours) or its batch was gone, or it had no result 25 hours after submission; nothing is billed. The section is submitted again as a retry of the job; when the retries run out, the draft fails with this code |
| `ai_batch_canceled` | draft | Batch drafting: a section's batch request was canceled outside Verdictum (for example in the Claude Console); not retried |
| `ai_refused`, `ai_output_truncated`, `ai_misconfigured`, `ai_request_failed` | analysis, draft | Permanent AI failure. Optional (`required: false`) template sections tolerate refusals, truncation and unusable output: they get a flagged `[[HIÁNYZÓ: …]]` (or `[[MISSING: …]]`) paragraph instead of failing the draft. |
| `invalid_template` | draft | The draft's template is missing or has no sections |
| `version_conflict` | draft revision | A newer version exists than the revision's base |
| `stale_lock` | any job | A worker held the job for more than 15 minutes without finishing and no attempts are left. Documents and drafts store this code; analysis runs store `internal_error`. |
| `invalid_payload`, `unknown_job_kind`, `not_found`, `internal_error` | any job | Defensive codes; they should not occur in normal operation |

Analysis runs map any code they do not know to `internal_error`, with a fixed English `error_message` (`backend/verdictum/services/analysis.py`).

**Document warnings** (`documents.warnings`, non-fatal):

| Warning | Meaning |
|---|---|
| `duplicate_document` | A byte-identical file already exists in the case |
| `ocr_unavailable` | A page without a usable text layer could not be OCR'd: Tesseract is missing (or `VERDICTUM_OCR_ENGINE=none`) and the vision fallback is off (the deployment switch or the firm's switch), out of budget, or failed (with the demo provider it is simulated and does not fail) |
| `ocr_low_confidence` | The Tesseract confidence was below the language's threshold (60; 83 for Hindi and Marathi) and no vision fallback replaced it |
| `ocr_failed` | Tesseract raised an error on a page and no vision fallback replaced it |
| `no_text` | No text could be extracted at all |
| `ocr_language_unavailable` | Scanned pages of a language whose main Tesseract model is not in `VERDICTUM_OCR_LANGUAGES` (no Tesseract for the document) |
| `language_mismatch` | The text looks like another language than the chosen content language (Hindi versus Marathi only on strong evidence; a bilingual page keeps no warning while the chosen language's script is at least 20% of its letters). The language is never changed automatically; `PATCH /api/documents/{id}` re-runs ingestion in another language |
| `text_layer_suspect` | A Hindi or Marathi PDF page has a broken text layer (words split by spaces, or a legacy Latin-mapped font such as Shree-Lipi or Kruti Dev) that a Tesseract-only re-read (never vision) could not replace |
| `pdf_active_content` | The PDF contains JavaScript actions or embedded files. They are never executed or extracted; only the text is used. |

---

## 5. Audit actions

State-changing requests that actually change something write an `audit_events` row, in the same transaction as the change (`backend/verdictum/services/audit.py`). So do every download of an original document and every DOCX or audit export. Exceptions: `POST /auth/mfa/setup` (it only stores a pending secret) and updates that change nothing are not audited.

Details hold ids, counts, lengths and short metadata such as file names, case titles, invited e-mail addresses and roles. They never hold document text, questions, analysis instructions or drafting feedback; sensitive-looking keys are redacted and long strings truncated as a safety net.

The audit log is append-only. The API has no update or delete endpoint, and on PostgreSQL a trigger rejects `UPDATE`, `DELETE` and `TRUNCATE` on `audit_events`. Deleting a case keeps its audit events.

| Area | Actions |
|---|---|
| Authentication | `auth.login.success`, `auth.login.mfa_pending`, `auth.login.failure`, `auth.login.locked`, `auth.logout`, `auth.account.switched`, `auth.mfa.verified`, `auth.mfa.failure`, `auth.mfa.enabled`, `auth.mfa.disabled`, `auth.mfa.recovery_codes_regenerated`, `auth.password.changed`, `auth.password.failure`, `auth.session.revoked` |
| Users and invitations | `user.created` (CLI), `user.invited`, `invitation.accepted`, `invitation.revoked`, `invitation.expired` (the test-only CLI command `expire-invitation`, no actor), `user.lock_expired` (the test-only CLI command `expire-lock`, no actor; since 2026-11-12), `user.updated`, `user.deactivated`, `user.reactivated`, `user.mfa_reset`, `user.unlocked`, `user.email_changed` (since 2026-11-16: the old and the new address) |
| Cases | `case.created`, `case.updated`, `case.deleted`, `case.member.added`, `case.member.updated`, `case.member.removed`, `case.hearing.added`, `case.hearing.updated`, `case.hearing.deleted`, `hearing.calendar_added`, `hearing.calendar_removed`, `hearing.calendar_downloaded`, `hearing.feed_created`, `hearing.feed_revoked` (India profile) |
| Documents | `document.uploaded`, `document.downloaded`, `document.deleted`, `document.language_changed` |
| AI features | `analysis.requested`, `analysis.exported`, `qa.asked`, `qa.exported` |
| Drafting | `template.created`, `template.updated`, `template.deleted`, `draft.created`, `draft.revised`, `draft.edited`, `draft.updated`, `draft.status_changed`, `draft.exported` (details `{version_no, format, mode, bytes}`: `docx` or `pdf`, `review` or `filing`; the audit page labels each by format and copy, e.g. "Filing copy exported (PDF)"; without `format` and `mode`, as before 2026-12-11, it is the Word file of the review copy, [OB-32](open-bugs.md#ob-32-the-audit-log-calls-every-draft-export-draft-exported-docx-also-a-pdf-and-a-filing-copy)), `draft.deleted` |
| Administration | `settings.updated`, `firm.legal_profile_changed`, `firm.defaults_installed`, `firm.ai_model_settings_changed`, `firm.ai_batch_drafting_changed`, `firm.hearing_reminders_changed` (India profile), `taxonomy.created`, `taxonomy.updated`, `job.retried`, `audit.exported`, `usage.exported` |
| System (no actor) | `firm.ai_budget_threshold_reached` |

The language, legal-profile, AI-model and AI-budget actions and their `details`:

| Action | Written by | `details` |
|---|---|---|
| `document.language_changed` | `PATCH /api/documents/{id}` with a new language | `{filename, from, to}` |
| `firm.legal_profile_changed` | `PATCH /api/admin/settings` with a new `legal_profile` | `{from, to, taxonomy_keys, template_names}`, plus `default_content_language {from, to}` and `ocr_vision_fallback {from: true, to: false}` when the switch changed them |
| `firm.defaults_installed` | `POST /api/admin/settings/install-defaults`, `create-admin --install-defaults` and the demo seed (India demo firm), only when something was added | `{legal_profile, taxonomy_keys, template_names}`, plus `via` (`"cli"` from the CLI, `"seed"` from the demo seed) |
| `firm.ai_model_settings_changed` | `PATCH /api/admin/ai-settings`, once per feature whose stored model or effort changed | `{feature, previous_model, previous_effort, previous_is_default, new_model, new_effort, new_is_default}` |
| `firm.ai_batch_drafting_changed` | `PATCH /api/admin/ai-settings` when `batch_drafting` changed | `{previous, new}` (booleans) |
| `firm.hearing_reminders_changed` | `PATCH /api/admin/hearing-reminders` when something changed (since 2026-11-16, FU-51) | `{fields, evening_hour?, morning_enabled?, morning_hour?}`: per changed field `{previous, new}`, for an hour also `previous_is_default` and `new_is_default` |
| `firm.ai_budget_threshold_reached` | No request of its own: the charged AI call (Q&A, analysis, drafting, revision, vision OCR) whose usage row first takes the firm's spend in a UTC month to 90% or 100% of a monthly budget above 0, once per threshold and month, in the same transaction as the usage row. `actor` is `null`, `target_type` `firm`. It also queues the job `budget_alert.email`, which e-mails the firm's active administrators when e-mail is configured | `{threshold, month, budget_usd, spent_usd, alert_id, usage_id}`: `threshold` 90 or 100, `month` `YYYY-MM` (UTC), amounts as decimal strings in US$ |

Several accounts in one browser (since 2026-11-04, [2.2](#22-authentication-and-account-apiauth)). A request that ends
or activates accounts of several firms writes each firm's row with the tenant set to that firm, and commits per firm
(RLS):

| Action | Written by | `details` |
|---|---|---|
| `auth.account.switched` | `POST /api/auth/accounts/switch`, and `POST /api/auth/logout` when the next account takes over. Written in the firm of the account switched to; actor its user, `target_type` `session`, `target_id` its session | `{accounts}`, the number of accounts signed in after the change; plus `reason: "sign_out"` from the logout. Never the other accounts' ids, e-mails or firms |
| `auth.login.success`, `auth.login.mfa_pending` | `POST /api/auth/login` with `add_account` | `{mfa_pending, add_account: true}` |
| `auth.logout` | `POST /api/auth/logout-all`, once per account it signs out, in that account's firm | `{all_accounts: true}` |

New recovery codes and the test-only CLI command (since 2026-11-05):

| Action | Written by | `details` |
|---|---|---|
| `auth.mfa.recovery_codes_regenerated` | `POST /api/auth/mfa/recovery-codes`; actor and target the user | `{method, new_codes, unused_codes_replaced}`: the second factor used (`totp` or `recovery_code`), the number of new codes (10) and of earlier codes still unused; never a code (a key named `recovery_codes` would be redacted) |
| `invitation.expired` | `python -m verdictum.cli expire-invitation`, a testing aid for the browser journeys ([Development §7.2](development.md#72-testing-aid-expire-an-invitation)); `actor` is `null`, `target_type` `invitation`, written in the invitation's firm | `{email, role, via: "cli"}` |
| `user.lock_expired` | Since 2026-11-12: `python -m verdictum.cli expire-lock`, the second testing aid ([Development §7.3](development.md#73-testing-aid-end-a-sign-in-lock)), which ends a running sign-in lock now and keeps the count of failed sign-ins; `actor` is `null`, `target_type` `user`, written in the user's firm | `{failed_count, via: "cli"}`: the count kept |

The permanent delete of a template (since 2026-11-12,
[FU-25](follow-ups.md#fu-25-delete-a-template-that-no-draft-uses)):

| Action | Written by | `details` |
|---|---|---|
| `template.deleted` | `DELETE /api/templates/{template_id}?permanent=true`; actor the administrator, `target_type` `template`, `target_id` the deleted template's id | `{name, language, is_starter, version}` |

The hearing diary (since 2026-11-16, India profile, [2.5.1](#251-hearing-diary-and-calendar-india-profile)); none
holds the purpose or outcome text:

| Action | Written by | `details` |
|---|---|---|
| `case.hearing.added` | `POST /api/cases/{case_id}/hearings`; `target_type` `hearing` | `{hearing_date}` |
| `case.hearing.updated` | `PATCH /api/cases/{case_id}/hearings/{hearing_id}` when something changed | `{fields, hearing_date}`, plus `old_hearing_date` when the day changed |
| `case.hearing.deleted` | `DELETE /api/cases/{case_id}/hearings/{hearing_id}` | `{hearing_date}` |
| `hearing.calendar_added`, `hearing.calendar_removed` | `PUT` and `DELETE /api/cases/{case_id}/calendar`, and `POST /api/cases/{case_id}/hearings` for its author (`calendar_added` only); target the case | `{via}`: `user` (the endpoints) or `hearing_added` (adding a hearing put the case into its author's calendar); only when the calendar changes |
| `hearing.calendar_downloaded` | `GET …/hearings/{hearing_id}/calendar.ics` (`target_type` `hearing`, with the case) and `GET /api/hearings/upcoming.ics` (no target, no case) | `{scope, hearings}`: `hearing` or `upcoming`, and the number of events in the file |
| `hearing.feed_created` | `POST /api/hearings/feed`; actor and target (`user`) the caller | `{replaced}`: whether an earlier link was replaced. Never the token or its hash |
| `hearing.feed_revoked` | `DELETE /api/hearings/feed`, `POST /api/auth/password`, `POST /api/admin/users/{id}/revoke-sessions` and a deactivation through `PATCH /api/admin/users/{id}`, each only when the user had a link; target the user, actor the caller | `{reason}`: `user`, `password_changed`, `signed_out_everywhere` or `deactivated` |

`case.updated` lists the court details among its `fields` when they change.

Existing actions gained language fields: `document.uploaded` and `case.created` carry `content_language` (`case.updated` when it changed), `template.created` and `template.updated` from `POST /api/templates` and `PUT /api/templates/{template_id}` carry `language` and `is_starter` (`template.created` of a copy, `POST /api/templates/{template_id}/copy`, also `source_template_id` and `source_version`), `settings.updated` records changes of `default_content_language` and `ocr_vision_fallback`, and `taxonomy.created` / `taxonomy.updated` include the Hindi and Marathi labels when they are set or changed.

---

## 6. Where the API is tested

All tests live in `backend/tests/`. See [Testing](testing.md) for how to run them and for the current counts.

| Area | Test files |
|---|---|
| Middleware (Origin, body limits, headers, request id) | `test_middleware.py` |
| Sessions, CSRF, auth dependencies | `test_sessions_csrf.py`, `test_deps.py` |
| Login, lockout, MFA, account | `test_auth_login.py`, `test_mfa.py`, `test_account.py`, `test_passwords.py`, `test_advocate_profile.py` (the advocate's details for court papers) |
| Several accounts in one browser: add, list, switch, sign out with promotion, sign out of all, the 3-account limit, the tampered `vd_accounts` cookie, the stale-tab guard (`409 account_changed`), kept alive by use | `test_switch_account.py`; `test_postgres_switch_account.py` (marked `postgres`: switch, keep-alive, sign-out and sign-out of all across two firms as the RLS-bound application role) |
| Invitations | `test_invitations.py`, `test_admin_invitations.py` |
| Directory, taxonomy, meta | `test_users_api.py`, `test_admin_taxonomy.py`, `test_taxonomy_service.py` |
| Cases and members | `test_cases_api.py`, `test_cases_list_sort.py` |
| Documents, upload validation, ingestion, search | `test_documents_api.py`, `test_page_search_marks.py`, `test_ingestion_validate.py`, `test_ingestion_pipeline.py`, `test_search_service.py`, `test_search_all.py`, `test_search_language_field.py` |
| Changing a document's language under concurrency (one winner, one job, the loser gets 409) | `test_postgres_document_language.py` (marked `postgres`) |
| Analysis | `test_analysis_api.py`, `test_analysis_job.py`, `test_docx_export_results.py` (Word export) |
| Q&A | `test_qa_api.py`, `test_qa_citations.py`, `test_docx_export_results.py` (Word export) |
| Templates and drafts | `test_templates_api.py`, `test_drafts_api.py`, `test_drafts_lifecycle.py`, `test_drafts_jobs.py`, `test_docx_export.py`, `test_in_drt_templates.py` (the DRT starter templates), `test_docx_filing.py` (the filing copy), `test_pdf_export.py` (the LibreOffice conversion), `test_drafts_export_api.py` (both export routes: modes, roles, `503` codes, the rate limit, the audit details) |
| Administration | `test_admin_access.py`, `test_admin_users.py`, `test_admin_settings.py`, `test_admin_ai_settings.py`, `test_admin_usage.py`, `test_admin_usage_export.py`, `test_admin_audit.py`, `test_admin_jobs.py` (shared fixtures in `test_admin_support.py`) |
| Legal profiles: switch, default installation, idempotence, tenant guard | `test_admin_settings.py`, `test_legal_profiles.py`, `test_postgres_profiles.py` (marked `postgres`: the CLI and a concurrent switch plus install as the RLS-bound application role) |
| Job queue (claim, retry with backoff, stale locks, the lock heartbeat during long AI calls) | `test_jobs.py`, `test_postgres_job_heartbeat.py` (marked `postgres`) |
| Audit log records and redaction | `test_audit.py` |
| Fixed-text placeholders and the default template library | `test_templates_render.py` |
| Bootstrap CLI (`create-admin`, the testing aids `expire-invitation`, `expire-lock` and `queue-hearing-reminders`) and worker | `test_cli_worker.py`, `test_hearing_reminders.py` (`queue-hearing-reminders`); `test_postgres_rls.py` (`expire-invitation` and `expire-lock` as the application role) |
| Tenant isolation on PostgreSQL (RLS) | `test_postgres_rls.py` (marked `postgres`; skipped without `VERDICTUM_TEST_DATABASE_URL`) |
| Migrations | `test_migrations.py` (SQLite and offline-SQL tests always run; the `postgres`-marked ones need PostgreSQL) |
