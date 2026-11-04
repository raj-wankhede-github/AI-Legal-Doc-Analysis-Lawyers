# ADR 0003: Server-side opaque sessions with signed CSRF tokens instead of JWTs

- **Status:** Accepted (amended 2026-11-04, [ADR 0017](0017-multiple-signed-in-accounts-per-browser.md))
- **Date:** 2026-10-17

## Context

Users are lawyers working with privileged documents in a browser. The firm needs:

- **immediate revocation**: logout everywhere, deactivation of a departing employee, password change, MFA reset
  by an administrator;
- idle and absolute session timeouts;
- MFA (TOTP) as a second step of login, with the possibility that a firm requires it for everyone;
- a list of active sessions per user.

The SPA and the API are served from **one origin** (Caddy in production, the Vite dev proxy in development),
so browser cookies with `SameSite=Strict` work without cross-site configuration.

## Decision

**Sessions** (`backend/verdictum/security/sessions.py`)

- A 256-bit random token (`secrets.token_urlsafe(32)`) in the `vd_session` cookie: `HttpOnly`,
  `SameSite=Strict`, `Path=/`, `Secure` when `VERDICTUM_COOKIE_SECURE=true` (mandatory in production), no
  `Max-Age` (expiry is enforced on the server).
- The database (`auth_sessions`) stores only the SHA-256 of the token, plus `mfa_verified`, IP, user agent and
  timestamps.
- Idle timeout `VERDICTUM_SESSION_IDLE_MINUTES` (default 30), absolute lifetime
  `VERDICTUM_SESSION_ABSOLUTE_HOURS` (default 12). `last_seen_at` is refreshed at most once a minute.
- The session is **rotated** (new token, same absolute expiry) after MFA verification, password change and MFA
  enrolment; password change and MFA enrolment also revoke the user's other sessions.

**CSRF** (`backend/verdictum/security/csrf.py`)

- The `vd_csrf` cookie (readable by JavaScript, `SameSite=Strict`) holds
  `base64url(HMAC-SHA256(csrf_key, session_id))`; the SPA copies it into the `X-CSRF-Token` header on every
  `POST`, `PUT`, `PATCH` and `DELETE` (`frontend/src/api/client.ts`).
- The server recomputes the expected value from the **server-side** session id, so a token planted by an
  attacker or taken from another session never validates (`403 csrf_failed`).
- Since 2026-10-27 `GET /api/auth/me` sets the cookie again, with the same attributes, when the browser's copy is
  missing or does not match the session, so reloading the app repairs a damaged cookie. The value is derived from
  the session id and readable by JavaScript anyway, so this hands out nothing new.
- Independently, `SecurityMiddleware` rejects unsafe requests whose `Origin` (or, without `Origin`, `Referer`)
  is not in `VERDICTUM_ALLOWED_ORIGINS` (`403 origin_rejected`). This also covers unauthenticated endpoints such
  as login.

**MFA states** are part of the session: `get_auth` requires a completed second factor and, when the firm sets
`mfa_required`, completed enrolment; `get_auth_allow_pending` and `get_auth_allow_enrollment` admit only the
endpoints needed to finish those steps (`backend/verdictum/api/deps.py`).

## Consequences

**Easier**

- Revocation takes effect on the next request: revoked sessions fail the lookup.
- No credential is ever readable by JavaScript, so an XSS bug cannot exfiltrate the session.
- Users can see and end their own sessions (`GET /api/auth/sessions`); admins can revoke all sessions of a user.
- The CSRF key is derived from the master key (HKDF purpose `csrf`); no separate secret to manage.

**Harder**

- One indexed database lookup per authenticated request, and an occasional `UPDATE` of `last_seen_at`.
- The SPA and API must share an origin (they do, by deployment design).
- Not suitable as-is for third-party API clients or native mobile apps.
- Expired sessions accumulate until the worker's housekeeping (every 10 minutes) deletes those whose absolute
  expiry or revocation lies more than 30 days in the past.
- The CSRF key is derived from the *active* master key, so a master-key rotation invalidates the `vd_csrf`
  cookies of existing sessions: their write requests fail with `403 csrf_failed` until the app is reloaded
  (`GET /api/auth/me` re-issues a `vd_csrf` cookie that does not match the session; added after the UI audit of
  2026-10-27) or the user signs in again ([ADR 0008](0008-aes-gcm-encryption-at-rest-hkdf-keys.md)).

## Alternatives considered

- **JWT in `localStorage` with a bearer header.** Readable by any injected script; revocation needs a denylist,
  which brings back server state. Rejected.
- **JWT in an HttpOnly cookie.** Removes the XSS read risk but still needs a denylist for revocation and adds
  key management for signing; no benefit over an opaque token for a same-origin SPA.
- **An external identity provider (Keycloak or a cloud IdP) from day one.** Valuable for SSO, but one more
  critical service to run and secure in v1. The session model is compatible with adding OIDC or SAML later.
- **Synchronizer tokens stored in the session row.** Equivalent protection; the HMAC design needs no extra
  column, and a rotated session gets a fresh token automatically because the token is derived from the new
  session id.

## Revisit when

- A firm requires single sign-on: add OIDC or SAML login that ends in the same server-side session.
- Native or third-party API clients are planned: issue scoped OAuth2 tokens for them, keep cookies for the
  browser.

## Amendment (2026-11-04, ADR 0017): several signed-in accounts per browser

The decision above assumed one session per browser, and a new sign-in revoked the session the browser already
held. Since 2026-11-04 a browser can be signed in to up to three accounts
([ADR 0017](0017-multiple-signed-in-accounts-per-browser.md)): `vd_session` and `vd_csrf` stay as described above for
the **active** account, and the tokens of up to two **background** accounts travel in a third cookie, `vd_accounts`
(`HttpOnly`, `SameSite=Strict`, `Path=/api`). A sign-in with `add_account` keeps the previous account in the
background instead of revoking it; a plain sign-in still revokes the active session. Switching makes a background
session active without rotating its token. Each background session keeps its own idle and absolute expiry, but is
refreshed whenever the browser's active session is (kept alive by use, never past its absolute expiry). A request
whose `X-Verdictum-User` header names a user other than the active account's gets `409 account_changed`, before the
CSRF check. Revocation, rotation and the CSRF rules above are unchanged.

## References

- `backend/verdictum/security/sessions.py`, `security/csrf.py`, `security/middleware.py`,
  `backend/verdictum/api/auth.py`, `backend/verdictum/api/deps.py`, `frontend/src/api/client.ts`
- Tests: `backend/tests/test_sessions_csrf.py`, `test_auth_login.py`, `test_mfa.py`, `test_middleware.py`,
  `frontend/src/api/__tests__/client.test.ts`
- [security.md](../security.md)
