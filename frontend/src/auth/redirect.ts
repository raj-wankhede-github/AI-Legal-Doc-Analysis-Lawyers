/**
 * Post-login return-path handling. The `next` query parameter is attacker-controllable
 * (e.g. a phishing link `/login?next=https://evil.example`), so only same-origin, absolute
 * application paths are accepted; everything else falls back to the dashboard.
 */

export const DEFAULT_AFTER_LOGIN = '/';
/** Sign-in page in "add another account" mode: the current account stays signed in (an auth page: never a `next`). */
export const ADD_ACCOUNT_PATH = '/login/add';
const MAX_NEXT_LENGTH = 2048;
const PROBE_ORIGIN = 'https://verdictum.invalid';

/**
 * Returns `raw` if it is a safe in-app path (`/cases/123?tab=x#y`), otherwise `fallback`.
 * Rejects protocol-relative URLs (`//host`), backslash tricks (`/\host`), absolute URLs,
 * control characters (browsers strip tabs/newlines, turning `/\t/host` into `//host`) and
 * auth pages.
 */
export function safeNextPath(raw: string | null | undefined, fallback: string = DEFAULT_AFTER_LOGIN): string {
  if (!raw || raw.length > MAX_NEXT_LENGTH) return fallback;
  if (!raw.startsWith('/') || raw.startsWith('//')) return fallback;
  // eslint-disable-next-line no-control-regex
  if (/[\u0000-\u001f\u007f\\]/.test(raw)) return fallback;
  let url: URL;
  try {
    url = new URL(raw, PROBE_ORIGIN);
  } catch {
    return fallback;
  }
  if (url.origin !== PROBE_ORIGIN) return fallback;
  if (isAuthPath(url.pathname)) return fallback;
  return `${url.pathname}${url.search}${url.hash}`;
}

/**
 * Where the sign-in pages send `userId` once signed in: `next`, unless this tab last showed another user's pages or
 * signed out of another user (`shownUserId`, `returnPathOwner` in `api/auth.ts`); then the dashboard. A return path
 * is captured for the account the tab showed (the page it was on when its session ended or the browser changed
 * account), and the next account may not see that page at all: it is never opened as another account.
 */
export function returnPathFor(next: string, userId: string | null | undefined, shownUserId: string | null): string {
  return shownUserId !== null && !!userId && userId !== shownUserId ? DEFAULT_AFTER_LOGIN : next;
}

/** Auth pages are never valid return targets (prevents redirect loops). */
function isAuthPath(pathname: string): boolean {
  return pathname === '/login' || pathname.startsWith('/login/') || pathname.startsWith('/invite/');
}

function withNext(base: string, returnTo: string | null | undefined): string {
  const next = safeNextPath(returnTo, '');
  return next && next !== DEFAULT_AFTER_LOGIN ? `${base}?next=${encodeURIComponent(next)}` : base;
}

/** `/login` with an encoded, validated `next` parameter. */
export function loginPath(returnTo?: string | null): string {
  return withNext('/login', returnTo);
}

/** `/login/mfa` with an encoded, validated `next` parameter. */
export function mfaPath(returnTo?: string | null): string {
  return withNext('/login/mfa', returnTo);
}
