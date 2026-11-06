# ADR 0017: Several signed-in accounts per browser, with one active account for the whole browser

- **Status:** Accepted
- **Date:** 2026-11-04

## Context

The product owner asked for a *Switch account* section in the profile menu at the top right, so that one browser can
be signed in to several accounts at once, also of different firms (for example the Hungarian and the Indian demo
firm), and move between them without signing out and in again.

Until then a browser held exactly one session ([ADR 0003](0003-server-side-sessions-and-csrf.md)): the opaque token
in `vd_session` and its CSRF token in `vd_csrf`, both cookies of the whole origin, and every sign-in revoked the
session the browser already held. Everything a request does is keyed to that one session: the user, the firm, the
tenant of the database session (`set_tenant`, which feeds PostgreSQL RLS,
[ADR 0004](0004-tenant-isolation-app-level-and-rls.md)), the CSRF token and the MFA state.

The product owner answered four questions on 2026-11-04
([USER_DECISIONS.md](../design/indic/USER_DECISIONS.md#switch-account-2026-11-04)):

1. **Scope: "Whole browser (Recommended)".** One active account per browser; switching moves every tab to it, like
   GitHub. Not one account per tab.
2. **Idle expiry of a background account: "Kept alive by use".** Using any account in the browser keeps the other
   signed-in accounts alive too; the 12-hour absolute limit still applies.
3. **Maximum: "3 accounts"** signed in at once in one browser.
4. **Sign out: "Both options (Recommended)".** *Sign out* ends only the current account and switches to the next
   signed-in one; *Sign out of all accounts* ends every account in the browser.

## Decision

**No new table, no migration.** Every signed-in account is an ordinary `auth_sessions` row. The browser holds one
**active** account in `vd_session` and `vd_csrf`, unchanged, and up to two **background** accounts in one more
cookie (`backend/verdictum/security/accounts.py`):

- `vd_accounts`: the raw tokens of the background sessions, most recently active first, joined with `.`;
  `HttpOnly`, `SameSite=Strict`, `Path=/api` (sent with API requests only, never with the SPA's files), `Secure` per
  `VERDICTUM_COOKIE_SECURE`, browser-session lifetime; deleted when empty. `MAX_ACCOUNTS_PER_BROWSER = 3`.
- **The cookie is never trusted.** A value over 1,024 characters is ignored as a whole; tokens that do not look like
  session tokens, repeats and the active token are dropped; at most two are kept. A token counts only while its
  session is valid, its user is active and still in the session's firm, its second factor is complete and its user is
  not signed in already. Expired sessions and sessions of deactivated users are revoked; whatever was dropped leaves
  the cookie on the next response that rewrites it.

**Endpoints** (`backend/verdictum/api/auth.py`, [API §2.2](../api.md#22-authentication-and-account-apiauth)):

- `POST /api/auth/login` takes `add_account`. With it, the previous active account moves to the front of
  `vd_accounts` (if it is valid, has finished MFA and is another user) instead of being revoked; at the limit the
  request fails with `409 account_limit_reached` **before** the password is checked (no Argon2 verification, no audit
  row, no rate-limit count). Without it, sign-in behaves as before for the active session, and background accounts
  stay. A background session of the user who signs in is revoked, so no user appears twice.
- `GET /api/auth/accounts` lists the browser's accounts (the active one first). Looking is not use: it changes no
  `last_seen_at`.
- `POST /api/auth/accounts/switch` makes one of the browser's valid background sessions active: the cookies swap,
  the tokens are not rotated, the target's `last_seen_at` is set, and `auth.account.switched` is audited in the
  target's firm. Anything else is `404 not_found`.
- `POST /api/auth/logout` ends the active account and promotes the next valid background account (audited as
  `auth.account.switched` with `reason: "sign_out"`); `POST /api/auth/logout-all` ends every account the browser holds,
  with one `auth.logout` per account in its own firm.
- The account list, the switch and sign-out of all accounts have no auth dependency: they act only on the session
  cookies the request carries. The switch and sign-out of all accounts need the `X-CSRF-Token` of the active session
  while it is valid; without a valid active session the Origin check and `SameSite=Strict` protect them, as they
  protect login.

**Whole browser.** All tabs share the cookies, so the active account is the browser's. A tab that still shows the
previous account would otherwise act as the new one. The SPA therefore sends the id of the user it shows in
`X-Verdictum-User` with every request (`frontend/src/api/client.ts`; not on the requests that ask who is signed in),
and `_resolve_auth` (`backend/verdictum/api/deps.py`) answers `409 account_changed` when the header names another
user, before the CSRF check. The document upload with progress (`XMLHttpRequest`, `frontend/src/api/documents.ts`)
takes the same headers and events from the client (`managedHeaders`, `dispatchApiErrorEvents`), and each file of the
upload queue keeps the user it was added as (`frontend/src/features/documents/useUploadQueue.ts`): a file still
waiting when the browser switches is refused, never stored as the other account, and the rest of that queue stops. The
tab then reloads `me`, moves to the dashboard and says who is signed in now; the user it showed is remembered beyond
the layout, so this also happens when the tab passed through the sign-in pages meanwhile (another tab added an account
that still needed its second factor), and the sign-in pages never open the previous account's page (`next`) as another
account. Since 2026-11-05 (the product owner's answers "16a" and "17b", open bugs OB-8 and OB-9) a tab's own sign-out
with nobody left reaches the sign-in page without a `next`, also when Back or Forward later leads into the tab's
earlier pages, and the account the tab showed stays the owner of a `next` for that tab (`sessionStorage`), so a link
typed into the tab after the sign-out takes only that account back to the page. Tabs also tell each other through
`BroadcastChannel('verdictum-auth')` (`frontend/src/api/authBroadcast.ts`) after a switch, a sign-in, an added account
or a sign-out; without `BroadcastChannel` they catch up on their next request. A request without the header is not
checked, so API clients and older SPA builds keep working.

**Kept alive by use.** When `_resolve_auth` refreshes the active session's `last_seen_at` (at most once a minute),
it also refreshes every background session of `vd_accounts` that is still valid at that moment, in one query and the
same commit. An idle-expired or revoked session is never revived, and `expires_at` never moves.

**Tenancy.** Each account keeps its own firm. A request that writes audit rows for several firms (a switch, a
sign-out that promotes the next account, sign-out of all accounts) sets the tenant to each firm before that firm's
row and commits per firm, because RLS rejects an audit row of another firm once a tenant is set. After the request
the tenant is the active account's firm, or unset.

## Consequences

**Easier**

- A user with accounts in two firms, or an administrator who also works as a lawyer, switches in one click; the
  demo can show the Hungarian and the Indian firm side by side.
- Nothing changes for one account per browser: plain sign-in, the cookies and the session rules are the same, and
  existing tests of sessions and CSRF pass unchanged.
- No schema change: revocation, the session list, the admin's *revoke sessions* and deactivation work on background
  accounts as on any other session.

**Harder**

- More bearer tokens per browser: `vd_accounts` holds up to two more session tokens, with the same protection as
  `vd_session` (`HttpOnly`, `SameSite=Strict`, stored server-side only as hashes).
- On a shared computer, *Sign out* leaves the other accounts signed in, and the sign-in page offers them ("Continue
  as"). Users must choose *Sign out of all accounts* to leave nothing behind
  ([security.md, known gaps](../security.md#known-gaps-and-residual-risks)).
- Kept alive by use: a background account does not idle out while another account of the browser is used, up to
  its 12-hour absolute limit, and its sessions list shows the browser's last use, not its own.
- Every tab follows the active account: a tab that still shows the previous account is sent to the new account's
  dashboard, and a request it makes for the previous account is refused (`409 account_changed`), so a switch in one
  tab interrupts work in the others. The stale-tab guard stops the request; it does not keep the tab's account.
- The SPA must keep the expected user in step with every write of its `me` cache; a mistake there shows up as
  needless `409 account_changed` answers.

## Alternatives considered

- **One account per tab** (the account chosen in each tab, sent per request). Rejected by the product owner
  (decision 1). It would also need the session token or an account index in every request instead of a cookie, and
  the CSRF and cache rules per tab.
- **Separate idle expiry per account.** Not chosen (decision 2): a background account would often have expired when
  the user switches back, after 30 minutes in another account.
- **A server-side "browser" row linking the sessions.** Needs a table, an RLS decision and a migration for what one
  cookie holds; the cookie is checked against `auth_sessions` on every use anyway.
- **Rotating the tokens on every switch.** No gain: the tokens never left the browser that signed in with them, and
  rotation would make switching back and forth create and revoke sessions.

## Revisit when

- A firm asks to forbid several accounts per browser (for example on shared computers): a firm setting that refuses
  `add_account` for its users.
- Single sign-on arrives: an identity provider may offer its own account chooser.
- Users need two accounts side by side in two tabs: per-tab accounts would need a new decision.

## References

- `backend/verdictum/security/accounts.py`, `backend/verdictum/api/auth.py`, `backend/verdictum/api/deps.py`,
  `backend/verdictum/schemas/auth.py`; `frontend/src/api/client.ts`, `frontend/src/api/auth.ts`,
  `frontend/src/api/authBroadcast.ts`, `frontend/src/auth/AuthProvider.tsx`, `frontend/src/layout/AppLayout.tsx`,
  `frontend/src/pages/LoginPage.tsx`, `frontend/src/pages/MfaPage.tsx`
- Tests: `backend/tests/test_switch_account.py`, `backend/tests/test_postgres_switch_account.py` (marked
  `postgres`); `frontend/src/api/__tests__/client.test.ts`, `auth.test.tsx`, `authBroadcast.test.ts`,
  `frontend/src/auth/__tests__/AuthProvider.test.tsx`, `frontend/src/layout/__tests__/AppLayout.test.tsx`,
  `frontend/src/pages/__tests__/LoginPage.test.tsx`, `MfaPage.test.tsx`
- [ADR 0003](0003-server-side-sessions-and-csrf.md), [ADR 0004](0004-tenant-isolation-app-level-and-rls.md),
  [security.md](../security.md#several-accounts-in-one-browser),
  [api.md](../api.md#22-authentication-and-account-apiauth)
