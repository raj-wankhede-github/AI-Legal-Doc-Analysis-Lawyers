/**
 * Shared helpers of the functional journeys (`e2e/functional/*.spec.ts`): signing in as any
 * account, unique names per run, sample files, clean-ups that outlive a failed test, the user menu
 * and notifications, API calls from the page, rate-limit failures, TOTP codes and opening a case by
 * its reference number.
 *
 * The journeys run in English (`E2E_LANG=en`) against the Hungarian demo firm (`E2E_FIRM=hu`), the
 * defaults. They change data (see e2e/README.md, "Functional journeys"). Nothing here waits with
 * fixed sleeps, and nothing logs a password, a TOTP secret or a code.
 */
import { expect, test, type Browser, type Locator, type Page, type Response } from '@playwright/test';
import { createHmac } from 'node:crypto';
import { existsSync } from 'node:fs';
import { isAbsolute, relative, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';
import { CONTENT_TIMEOUT, currentLanguage, demoPassword, ensureLanguage } from '../support/app';
import { RUN_FIRM } from '../support/firm';
import { RUN_LANGUAGE, tr, type Language } from '../support/i18n';

export { expect, test };

if (RUN_LANGUAGE !== 'en' || RUN_FIRM !== 'hu') {
  throw new Error(
    `The functional journeys run in English against the Hungarian demo firm: unset E2E_LANG and E2E_FIRM ` +
      `(got E2E_LANG=${RUN_LANGUAGE}, E2E_FIRM=${RUN_FIRM}).`,
  );
}

// ---------------------------------------------------------------------------------------------
// Unique names
// ---------------------------------------------------------------------------------------------

/**
 * Stamp of this test-worker process (base 36 of `Date.now()`, lower-case letters and digits): case
 * titles, e-mail addresses and the like made with it do not clash with those of an earlier run on
 * the same stack. A retry runs in a new worker and so gets a new stamp.
 */
export const RUN_STAMP: string = Date.now().toString(36);

let nameCounter = 0;

/** `<prefix>-<RUN_STAMP>-<n>`: unique within the run and across runs (e.g. `uniqueName('e2e-case')`). */
export function uniqueName(prefix: string): string {
  nameCounter += 1;
  return `${prefix}-${RUN_STAMP}-${nameCounter}`;
}

// ---------------------------------------------------------------------------------------------
// Sample files
// ---------------------------------------------------------------------------------------------

/** `<repo>/samples/` as an absolute path. */
const SAMPLES_DIR = resolve(fileURLToPath(new URL('../../../samples/', import.meta.url)));

/**
 * Absolute path of a file under `<repo>/samples/` (e.g. `samplePath('01_vallalkozasi_szerzodes.pdf')`,
 * `samplePath('in/02_delivery_receipt_hi.docx')`), for `setInputFiles`. Throws for a path outside
 * the folder or a missing file.
 */
export function samplePath(name: string): string {
  const path = resolve(SAMPLES_DIR, name);
  const inside = relative(SAMPLES_DIR, path);
  if (inside === '' || inside.startsWith('..') || isAbsolute(inside)) {
    throw new Error(`Refusing a sample path outside samples/: ${name}`);
  }
  if (!existsSync(path)) throw new Error(`Sample file not found: samples/${name}`);
  return path;
}

// ---------------------------------------------------------------------------------------------
// Pages, sign-in and sign-out
// ---------------------------------------------------------------------------------------------

/** The dashboard (`/`) of the stack under test, as a full URL. */
export const DASHBOARD_URL = /^https?:\/\/[^/]+\/$/;

/** Options of {@link signInAs}. */
export interface SignInOptions {
  /** Password (default: the seed's demo password, {@link demoPassword}). */
  password?: string;
  /**
   * UI language to switch to after signing in (default: the run's language, English). It is saved
   * on the account when it differs. `null` keeps the language the account has.
   */
  language?: Language | null;
}

/**
 * Opens `/login` and submits `email` and `password` without waiting for the outcome (the
 * dashboard, the two-step verification page or an error). The page's context must not hold a
 * session already (use a fresh page or sign out first).
 */
export async function submitLogin(page: Page, email: string, password: string = demoPassword()): Promise<void> {
  await page.goto('/login');
  const emailField = page.locator('input[name="email"]');
  await expect(emailField).toBeVisible({ timeout: CONTENT_TIMEOUT });
  await emailField.fill(email);
  await page.locator('input[name="password"]').fill(password);
  await page.locator('form button[type="submit"]').click();
}

/**
 * Signs in as `email` through the login form and waits for the signed-in app (the user menu);
 * then applies `options.language`. For an account without two-step verification (use
 * {@link submitLogin} for one with it).
 */
export async function signInAs(page: Page, email: string, options: SignInOptions = {}): Promise<void> {
  await submitLogin(page, email, options.password);
  await expect(
    page.getByTestId('user-menu'),
    `Sign-in as ${email} failed: is the demo seed loaded, is the password right and is two-step verification off?`,
  ).toBeVisible({ timeout: CONTENT_TIMEOUT });
  const language = options.language === undefined ? RUN_LANGUAGE : options.language;
  if (language !== null) await ensureLanguage(page, language);
}

/**
 * A page in a new browser context with the project's options (base URL, locale, time zone,
 * viewport), light colour scheme and reduced motion. Call from a test or hook. Close it with
 * {@link closePage}.
 */
export async function newPage(browser: Browser): Promise<Page> {
  const options = test.info().project.use;
  const context = await browser.newContext({
    baseURL: options.baseURL,
    locale: options.locale,
    timezoneId: options.timezoneId,
    viewport: options.viewport ?? { width: 1440, height: 900 },
    userAgent: options.userAgent,
    colorScheme: 'light',
    reducedMotion: 'reduce',
  });
  return context.newPage();
}

/** {@link newPage} signed in as `email` ({@link signInAs}). */
export async function newSignedInPage(browser: Browser, email: string, options: SignInOptions = {}): Promise<Page> {
  const page = await newPage(browser);
  await signInAs(page, email, options);
  return page;
}

/** Signs out of the active account with the user menu and waits for the sign-in page. */
export async function signOut(page: Page): Promise<void> {
  const language = await currentLanguage(page);
  await openUserMenu(page);
  await page.getByRole('menuitem', { name: tr('nav.logout', {}, language), exact: true }).click();
  await expect(page).toHaveURL(/\/login(?:[/?#]|$)/, { timeout: CONTENT_TIMEOUT });
}

/**
 * Signs out when the page shows the signed-in app, best effort (housekeeping that keeps the demo
 * accounts' session lists short: a failure does not fail the test, the session expires on its own).
 * Use it at the end of a test on Playwright's own `page` fixture.
 */
export async function trySignOut(page: Page): Promise<void> {
  try {
    if (!page.isClosed() && (await page.getByTestId('user-menu').isVisible())) await signOut(page);
  } catch {
    // Housekeeping only.
  }
}

/**
 * {@link trySignOut}, then closes the page's browser context (pages from {@link newPage}); a context
 * that Playwright or {@link runDeferredCleanups} closed already is left as it is.
 */
export async function closePage(page: Page): Promise<void> {
  await trySignOut(page);
  await page
    .context()
    .close()
    .catch(() => undefined);
}

// ---------------------------------------------------------------------------------------------
// Clean-ups that outlive a failed, timed-out or interrupted test
// ---------------------------------------------------------------------------------------------

/** A clean-up kept by {@link deferCleanup} until the test settles it or {@link runDeferredCleanups} runs it. */
interface DeferredCleanup {
  /** The account that may undo the change (a firm's admin, the user whose language changed). */
  email: string;
  /** What the clean-up restores, for the failure message (no secrets). */
  what: string;
  run: (page: Page) => Promise<void>;
}

const deferredCleanups = new Map<string, DeferredCleanup>();

/**
 * Keeps the clean-up of firm-wide or account-wide state (a monthly AI budget, a UI language) that
 * other journeys and later runs depend on. Register it right before the change; call
 * {@link settleCleanup} once the test has put the state back itself. Whatever is left is run by
 * {@link runDeferredCleanups} from the file's `test.afterEach`, which Playwright runs after a
 * failure, a timeout and a first Ctrl+C alike, signed in as `email` in a browser context of its own:
 * by the time a timed-out test's `finally` runs, Playwright has closed the test's own page. Only a
 * run killed outright (a second Ctrl+C, a closed terminal) leaves the state changed.
 */
export function deferCleanup(key: string, email: string, what: string, run: (page: Page) => Promise<void>): void {
  deferredCleanups.set(key, { email, what, run });
}

/** The test has put back what the clean-up `key` of {@link deferCleanup} was kept for. */
export function settleCleanup(key: string): void {
  deferredCleanups.delete(key);
}

/**
 * Runs the clean-ups the test left (for `test.afterEach(({ browser }) => runDeferredCleanups(browser))`),
 * each in a new browser context signed in as its account, keeping the account's UI language. A
 * failed clean-up is a soft failure: it marks the test failed without hiding the error that ended it.
 *
 * When one is left, the test's browser contexts are closed first: after a timeout Playwright stops
 * waiting for the test body but does not stop it, and the body could otherwise change the state
 * again after the restore (it registers each clean-up before its change, so the list is read only
 * after the contexts are closed).
 */
export async function runDeferredCleanups(browser: Browser): Promise<void> {
  if (deferredCleanups.size === 0) return;
  await Promise.all(browser.contexts().map((context) => context.close().catch(() => undefined)));
  for (const [key, cleanup] of [...deferredCleanups]) {
    deferredCleanups.delete(key);
    let problem = '';
    let page: Page | null = null;
    try {
      page = await newPage(browser);
      await signInAs(page, cleanup.email, { language: null });
      await cleanup.run(page);
    } catch (error) {
      problem = error instanceof Error ? error.message : String(error);
    } finally {
      if (page) await closePage(page);
    }
    expect.soft(problem, `Clean-up after the test: ${cleanup.what}`).toBe('');
  }
}

// ---------------------------------------------------------------------------------------------
// Page structure
// ---------------------------------------------------------------------------------------------

/** The page title: `PageHeader` and `StatusPage` render it as the level-2 heading (a string matches exactly). */
export function pageHeading(page: Page, name: string | RegExp): Locator {
  return typeof name === 'string'
    ? page.getByRole('heading', { level: 2, name, exact: true })
    : page.getByRole('heading', { level: 2, name });
}

/** The main navigation (left-hand side), named in `language` (default: the run's language). */
export function mainNavigation(page: Page, language: Language = RUN_LANGUAGE): Locator {
  return page.getByRole('navigation', { name: tr('nav.main', {}, language), exact: true }).first();
}

/** The browser tab title the app sets for a page: `<page> – Verdictum` (`useDocumentTitle`). */
export function documentTitle(pageName: string, language: Language = RUN_LANGUAGE): string {
  return `${pageName} – ${tr('app_name', {}, language)}`;
}

/** The notifications (`@mantine/notifications`, top right; they close by themselves after 8 to 10 s). */
export function notifications(page: Page): Locator {
  return page.locator('.mantine-Notification-root');
}

/** The notification with `text` (they close after a few seconds: assert right after the action). */
export function notificationWith(page: Page, text: string): Locator {
  return notifications(page).filter({ hasText: text });
}

/**
 * Closes every notification with its close button, as a user would, and waits until none is left.
 * They sit over the top-right corner of the header, so a click on the user menu under one would wait
 * until it closes by itself. Assert a notification before calling this.
 */
export async function dismissNotifications(page: Page): Promise<void> {
  const shown = notifications(page);
  // Mantine gives the close button no accessible name, hence its class.
  const closeButtons = shown.locator('.mantine-Notification-closeButton');
  await expect(async () => {
    for (const button of (await closeButtons.all()).reverse()) {
      // One may close by itself in the meantime; the count below is what must hold.
      await button.click({ timeout: 2_000 }).catch(() => undefined);
    }
    await expect(shown).toHaveCount(0, { timeout: 2_000 });
  }, 'closing the notifications').toPass({ timeout: CONTENT_TIMEOUT });
}

/** Opens the header's user menu (after closing the notifications over it) and waits until it is open. */
export async function openUserMenu(page: Page): Promise<void> {
  await dismissNotifications(page);
  const button = page.getByTestId('user-menu');
  await button.click();
  await expect(button).toHaveAttribute('aria-expanded', 'true');
}

// ---------------------------------------------------------------------------------------------
// API calls from the page
// ---------------------------------------------------------------------------------------------

export type HttpMethod = 'GET' | 'POST' | 'PUT' | 'PATCH' | 'DELETE';

/** Options of {@link api}. */
export interface ApiOptions {
  /** Default `GET`. Unsafe methods carry `X-CSRF-Token` from the `vd_csrf` cookie, as the app does. */
  method?: HttpMethod;
  /** JSON request body. */
  json?: unknown;
  /** Extra request headers, e.g. `X-Verdictum-User` for the stale-tab check. */
  headers?: Record<string, string>;
}

/** Outcome of an {@link api} call. */
export interface ApiResult<T = unknown> {
  status: number;
  /** Parsed JSON body; `null` without one (e.g. 204) or for a body that is not JSON. */
  body: T | null;
  /** `error.code` of an error body (`forbidden`, `account_changed`, `ai_budget_exceeded`, ...), else `null`. */
  code: string | null;
}

const API_PATH = /^\/api\/[A-Za-z0-9/_.~%?=&,:+-]*$/;

/**
 * Sends a request to the API from inside `page` (same origin, the browser's own session cookies),
 * for reading state or forcing a request the UI never sends. Unsafe methods carry the CSRF header
 * read from the `vd_csrf` cookie; no `X-Verdictum-User` header is sent unless given in `headers`.
 * The page must show an app page (not `about:blank`). Never throws for an HTTP error status.
 */
export async function api<T = unknown>(page: Page, path: string, options: ApiOptions = {}): Promise<ApiResult<T>> {
  if (!API_PATH.test(path) || /(^|\/)\.\.?(\/|$|\?)/.test(path)) throw new Error(`Refusing an unexpected API path: ${path}`);
  if (!/^https?:/.test(page.url())) throw new Error(`api(${path}): open an app page first (the page is at ${page.url()})`);
  const method = options.method ?? 'GET';
  const result = await page.evaluate(
    async ({ url, method, json, headers }) => {
      const requestHeaders: Record<string, string> = { Accept: 'application/json', ...headers };
      if (json !== undefined) requestHeaders['Content-Type'] = 'application/json';
      if (!['GET', 'HEAD', 'OPTIONS'].includes(method)) {
        const csrf = document.cookie
          .split(';')
          .map((part) => part.trim())
          .find((part) => part.startsWith('vd_csrf='));
        if (csrf) requestHeaders['X-CSRF-Token'] = decodeURIComponent(csrf.slice('vd_csrf='.length));
      }
      const response = await fetch(url, {
        method,
        credentials: 'same-origin',
        // The document's `no-referrer` policy would send `Origin: null` on unsafe methods, which the
        // backend's Origin check refuses; the app's client uses the same policy.
        referrerPolicy: 'same-origin',
        headers: requestHeaders,
        body: json === undefined ? undefined : JSON.stringify(json),
      });
      const text = await response.text();
      let body: unknown = null;
      if (text && (response.headers.get('content-type') ?? '').includes('json')) {
        try {
          body = JSON.parse(text) as unknown;
        } catch {
          body = null;
        }
      }
      return { status: response.status, body };
    },
    { url: path, method, json: options.json, headers: options.headers ?? {} },
  );
  return { status: result.status, body: result.body as T | null, code: errorCode(result.body) };
}

/**
 * The next response of `page` to `method` on an API path (exact, or matching the pattern; the query is
 * ignored), for `Promise.all` with the action that sends it.
 */
export function apiResponse(page: Page, method: HttpMethod, path: string | RegExp): Promise<Response> {
  return page.waitForResponse(
    (response) => {
      if (response.request().method() !== method) return false;
      const pathname = new URL(response.url()).pathname;
      return typeof path === 'string' ? pathname === path : path.test(pathname);
    },
    { timeout: CONTENT_TIMEOUT },
  );
}

/** `error.code` of an API error response the page received, else `null`. */
export async function errorCodeOf(response: Response): Promise<string | null> {
  try {
    return errorCode(await response.json());
  } catch {
    return null;
  }
}

/** {@link api}, but throws unless the response is 2xx; returns the parsed body. */
export async function apiJson<T = unknown>(page: Page, path: string, options: ApiOptions = {}): Promise<T> {
  const result = await api<T>(page, path, options);
  if (result.status < 200 || result.status >= 300) {
    throw new Error(`${options.method ?? 'GET'} ${path} failed with HTTP ${result.status} (${result.code ?? 'no code'})`);
  }
  return result.body as T;
}

function errorCode(body: unknown): string | null {
  if (typeof body !== 'object' || body === null) return null;
  const error = (body as Record<string, unknown>)['error'];
  if (typeof error !== 'object' || error === null) return null;
  const code = (error as Record<string, unknown>)['code'];
  return typeof code === 'string' ? code : null;
}

/** The signed-in user as `GET /api/auth/me` returns it (the fields the journeys read). */
export interface Me {
  id: string;
  email: string;
  full_name: string;
  role: 'admin' | 'lawyer' | 'assistant';
  locale: Language;
  firm: { id: string; name: string };
}

/** `GET /api/auth/me` of the page's active account. */
export async function me(page: Page): Promise<Me> {
  return apiJson<Me>(page, '/api/auth/me');
}

/**
 * Limits of the API that repeated runs on one stack use up (`api/analysis.py`, `api/documents.py`,
 * `api/invitations.py`, `services/admin/invitations.py`). Each window starts with its first request;
 * the counters are kept in the database, so restarting the API does not reset them.
 */
const RATE_LIMITS = {
  ai: '30 AI requests per hour and user (analysis, Q&A and drafting together, refused starts included)',
  upload: '100 uploads per hour and user',
  invitation: '30 invitations per hour and admin, 10 acceptances per 15 minutes and IP address',
} as const;

/**
 * Throws a clear error when the API answered `what` with `429` (`rate_limited`): earlier runs on this
 * stack have used up a per-user limit, which none of the journey's own checks would explain.
 * `retryAfter` is the response's `Retry-After` header, when known.
 */
export function failOnRateLimit(
  what: string,
  limit: keyof typeof RATE_LIMITS,
  status: number,
  retryAfter?: string | null,
): void {
  if (status !== 429) return;
  throw new Error(
    `${what} was refused with HTTP 429: the limit of ${RATE_LIMITS[limit]} is used up on this stack` +
      `${retryAfter ? ` (it resets in ${retryAfter} s)` : ''}. Wait for the reset, run against a freshly ` +
      'seeded stack, or start the API with VERDICTUM_RATE_LIMIT_ENABLED=false (a test stack only).',
  );
}

// ---------------------------------------------------------------------------------------------
// TOTP (RFC 6238: HMAC-SHA-1, 30-second steps, 6 digits; the server's `security/mfa.py`)
// ---------------------------------------------------------------------------------------------

/** Length of a TOTP time step in seconds. */
export const TOTP_PERIOD_SECONDS = 30;
const BASE32_ALPHABET = 'ABCDEFGHIJKLMNOPQRSTUVWXYZ234567';

/** Decodes an RFC 4648 base32 secret (case, spaces, dashes and `=` padding are ignored). */
export function base32Decode(secret: string): Buffer {
  const clean = secret.replace(/[\s-]/g, '').replace(/=+$/, '').toUpperCase();
  const bytes: number[] = [];
  let buffer = 0;
  let bits = 0;
  for (const char of clean) {
    const value = BASE32_ALPHABET.indexOf(char);
    if (value < 0) throw new Error('The TOTP secret is not base32'); // the secret itself is never printed
    buffer = ((buffer << 5) | value) & 0xffff;
    bits += 5;
    if (bits >= 8) {
      bits -= 8;
      bytes.push((buffer >> bits) & 0xff);
    }
  }
  return Buffer.from(bytes);
}

/** The TOTP time step of `timeMs` (default: now). */
export function totpStep(timeMs: number = Date.now()): number {
  return Math.floor(timeMs / 1000 / TOTP_PERIOD_SECONDS);
}

/** The 6-digit TOTP code of `secret` (base32) for time step `step` (default: the current one). */
export function totp(secret: string, step: number = totpStep()): string {
  const counter = Buffer.alloc(8);
  counter.writeBigUInt64BE(BigInt(step));
  const digest = createHmac('sha1', base32Decode(secret)).update(counter).digest();
  const offset = (digest[digest.length - 1] ?? 0) & 0x0f;
  const binary = digest.readUInt32BE(offset) & 0x7fffffff;
  return String(binary % 1_000_000).padStart(6, '0');
}

/** A TOTP code and the time step it belongs to. */
export interface TotpCode {
  code: string;
  step: number;
}

/**
 * The code of the current time step, after waiting (polling, up to one step) until the step is
 * later than `usedStep`. The server accepts each step once per user (replay guard, `mfa_last_step`):
 * pass the step of the code used last (e.g. for enrolment) to get one it will accept again.
 */
export async function freshTotp(secret: string, usedStep: number | null = null): Promise<TotpCode> {
  if (usedStep !== null) {
    await expect
      .poll(() => totpStep(), {
        message: 'waiting for the next TOTP time step',
        timeout: (TOTP_PERIOD_SECONDS + 5) * 1000,
        intervals: [250],
      })
      .toBeGreaterThan(usedStep);
  }
  const step = totpStep();
  return { code: totp(secret, step), step };
}

/** A well-formed 6-digit code that the server rejects for `secret` now (no match within ±2 steps). */
export function invalidTotp(secret: string): string {
  const now = totpStep();
  const valid = new Set([-2, -1, 0, 1, 2].map((offset) => totp(secret, now + offset)));
  for (let candidate = 0; ; candidate += 1) {
    const code = String((135_791 + candidate * 7_919) % 1_000_000).padStart(6, '0');
    if (!valid.has(code)) return code;
  }
}

// ---------------------------------------------------------------------------------------------
// Cases
// ---------------------------------------------------------------------------------------------

/** Tabs of the case page (`/cases/:id/:tab`); the overview is `/cases/:id`. */
export type CaseTab = 'documents' | 'analysis' | 'qa' | 'drafts' | 'members';

/** A row of `GET /api/cases` (the fields the journeys read). */
export interface CaseSummary {
  id: string;
  title: string;
  reference_no: string | null;
  /** The signed-in user's case role; `null` when not a member. */
  my_role: string | null;
}

/** The case of the page's active account with reference number `reference` (exact match). */
export async function findCase(page: Page, reference: string): Promise<CaseSummary> {
  const body = await apiJson<{ items?: CaseSummary[] }>(
    page,
    `/api/cases?q=${encodeURIComponent(reference)}&limit=50`,
  );
  const match = (body.items ?? []).find((item) => item.reference_no === reference);
  if (!match) throw new Error(`No case with reference ${reference} is visible to this account`);
  return match;
}

/**
 * Opens the case with reference number `reference` (full page load), on `tab` or the overview, and
 * waits for its title; with a tab, also for that tab to be selected. Returns the case.
 */
export async function openCase(page: Page, reference: string, tab?: CaseTab): Promise<CaseSummary> {
  const found = await findCase(page, reference);
  await page.goto(tab ? `/cases/${found.id}/${tab}` : `/cases/${found.id}`);
  await expect(pageHeading(page, found.title)).toBeVisible({ timeout: CONTENT_TIMEOUT });
  if (tab) {
    await expect(page.getByRole('tab', { selected: true })).toContainText(tr(`cases:tabs.${tab}`));
  }
  return found;
}
