/**
 * Shared helpers of the functional journeys (`e2e/functional/*.spec.ts`), in sections:
 *
 * - unique names per run and sample files;
 * - pages, signing in as any account (with a TOTP code too) and signing out;
 * - clean-ups of firm-wide or account-wide state that outlive a failed test (`deferCleanup`);
 * - page structure, notifications and the user menu;
 * - API calls from the page (JSON and multipart), rate-limit failures, the signed-in user;
 * - TOTP codes;
 * - accounts: invitations (API and page), random passwords, two-step enrolment, admin user lookups and
 *   the best-effort deactivation of a test user;
 * - cases and documents through the API (create, delete, upload, wait until processed), opening a case
 *   by its reference number, and the checks of a scanned page that AI vision read (the demo provider's
 *   simulated text);
 * - downloads and ZIP archives (a DOCX);
 * - firm settings, AI settings and the AI budget through the admin API, each change with its restore.
 *
 * The journeys run in English (`E2E_LANG=en`) against the Hungarian demo firm (`E2E_FIRM=hu`), the
 * defaults. They change data (see e2e/README.md, "Functional journeys"). Nothing here waits with
 * fixed sleeps, and nothing logs a password, a TOTP secret or code, a recovery code or an invitation
 * link: keep it so in every helper and assertion message.
 */
import {
  expect,
  test,
  type Browser,
  type Download,
  type Locator,
  type Page,
  type Request,
  type Response,
} from '@playwright/test';
import { createHmac, randomBytes } from 'node:crypto';
import { existsSync, readFileSync } from 'node:fs';
import { readFile } from 'node:fs/promises';
import { basename, extname, isAbsolute, relative, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';
import { inflateRawSync } from 'node:zlib';
import { CONTENT_TIMEOUT, currentLanguage, demoPassword, ensureLanguage } from '../support/app';
import { RUN_FIRM } from '../support/firm';
import { escapeRegExp, RUN_LANGUAGE, tr, type Language } from '../support/i18n';

export { expect, test };

if (RUN_LANGUAGE !== 'en' || RUN_FIRM !== 'hu') {
  throw new Error(
    `The functional journeys run in English against the Hungarian demo firm: unset E2E_LANG and E2E_FIRM ` +
      `(got E2E_LANG=${RUN_LANGUAGE}, E2E_FIRM=${RUN_FIRM}).`,
  );
}

/** Firm roles (`users.role`). */
export type FirmRole = 'admin' | 'lawyer' | 'assistant';
/** Case roles (`case_members.role`). */
export type CaseRole = 'owner' | 'editor' | 'viewer';
/** Content language of a case or document (`hu`, `en`, `hi`, `mr`; not the UI language). */
export type ContentLanguage = 'hu' | 'en' | 'hi' | 'mr';
/** Legal profile of a firm (`firms.legal_profile`). */
export type LegalProfile = 'hu' | 'in';

/** Upper bound for a background job (ingestion, analysis) on a cold stack. */
export const JOB_TIMEOUT = 120_000;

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

/** The two-step verification page of the sign-in (`/login/mfa`). */
export const MFA_URL = /\/login\/mfa(?:[?#]|$)/;

/** Options of {@link signInAs}. */
export interface SignInOptions {
  /** Password (default: the seed's demo password, {@link demoPassword}). */
  password?: string;
  /**
   * The account's TOTP key (base32), for an account with two-step verification: the code of a time
   * step this run has not used for the account yet is typed on the two-step page ({@link completeMfa}).
   */
  totpSecret?: string;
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
 * Signs in as `email` through the login form, with a TOTP code on the two-step page when
 * `options.totpSecret` is given, and waits for the signed-in app (the user menu); then applies
 * `options.language`. Without `totpSecret` the account must not have two-step verification (use
 * {@link submitLogin} to stop at the two-step page).
 */
export async function signInAs(page: Page, email: string, options: SignInOptions = {}): Promise<void> {
  await submitLogin(page, email, options.password);
  if (options.totpSecret !== undefined) await completeMfa(page, email, options.totpSecret);
  const hint =
    options.totpSecret === undefined ? 'is two-step verification off?' : 'is two-step verification on with this key?';
  await expect(
    page.getByTestId('user-menu'),
    `Sign-in as ${email} failed: is the demo seed loaded, is the password right and ${hint}`,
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

/** {@link newPage} signed in as `email` ({@link signInAs}, with a TOTP code when `options.totpSecret` is set). */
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

/**
 * Opens *Add another account* in the user menu of a page signed in as `current` and signs in as
 * `email` (an account without two-step verification; default: the demo password); expects the
 * add-account page, then `200` without a second step. Returns the added account, now the active one.
 */
export async function addAccount(page: Page, email: string, current: Me, password: string = demoPassword()): Promise<Me> {
  await openUserMenu(page);
  await page.getByRole('menuitem', { name: tr('nav.add_account'), exact: true }).click();
  await expect(page).toHaveURL(/\/login\/add$/, { timeout: CONTENT_TIMEOUT });
  await expect(pageHeading(page, tr('auth:login.add_title'))).toBeVisible({ timeout: CONTENT_TIMEOUT });
  await expect(page.getByText(tr('auth:login.add_subtitle', { name: current.full_name }), { exact: true })).toBeVisible();
  await page.locator('input[name="email"]').fill(email);
  await page.locator('input[name="password"]').fill(password);
  const [login] = await Promise.all([
    apiResponse(page, 'POST', '/api/auth/login'),
    page.locator('form button[type="submit"]').click(),
  ]);
  expect(login.status(), `adding ${email}`).toBe(200);
  const body = (await login.json()) as { user?: Me | null; mfa_required?: boolean };
  expect(body.mfa_required, `${email} must not need two-step verification`).toBe(false);
  if (!body.user) throw new Error(`Adding ${email} returned no user`);
  return body.user;
}

// ---------------------------------------------------------------------------------------------
// Clean-ups that outlive a failed, timed-out or interrupted test
// ---------------------------------------------------------------------------------------------

/**
 * The account a deferred clean-up signs in as: a seeded account (the demo password) or a test user
 * of the run (its password and, with two-step verification, its TOTP key). Kept in memory only.
 */
export interface CleanupAccount {
  email: string;
  /** Default: the seed's demo password. */
  password?: string;
  /** The account's TOTP key, when it has two-step verification. */
  totpSecret?: string;
}

/** A clean-up kept by {@link deferCleanup} until the test settles it or {@link runDeferredCleanups} runs it. */
interface DeferredCleanup {
  /** The account that may undo the change (a firm's admin, the user whose language changed). */
  account: CleanupAccount;
  /** What the clean-up restores, for the failure message (no secrets). */
  what: string;
  run: (page: Page) => Promise<void>;
}

const deferredCleanups = new Map<string, DeferredCleanup>();

/**
 * Keeps the clean-up of firm-wide or account-wide state (a monthly AI budget, a UI language, a test
 * user to deactivate) that other journeys and later runs depend on. Register it right before the
 * change; call {@link settleCleanup} once the test has put the state back itself (or
 * {@link runCleanup} to put it back with this very clean-up). Whatever is left is run by
 * {@link runDeferredCleanups} from the file's `test.afterEach`, which Playwright runs after a
 * failure, a timeout and a first Ctrl+C alike, signed in as `account` (an e-mail address: a seeded
 * account with the demo password) in a browser context of its own: by the time a timed-out test's
 * `finally` runs, Playwright has closed the test's own page. Only a run killed outright (a second
 * Ctrl+C, a closed terminal) leaves the state changed. A second registration under the same `key`
 * replaces the first; the clean-ups run in the order of their first registration.
 */
export function deferCleanup(
  key: string,
  account: string | CleanupAccount,
  what: string,
  run: (page: Page) => Promise<void>,
): void {
  deferredCleanups.set(key, { account: typeof account === 'string' ? { email: account } : account, what, run });
}

/** The test has put back what the clean-up `key` of {@link deferCleanup} was kept for. */
export function settleCleanup(key: string): void {
  deferredCleanups.delete(key);
}

/** Whether the clean-up `key` of {@link deferCleanup} is still waiting. */
export function cleanupPending(key: string): boolean {
  return deferredCleanups.has(key);
}

/**
 * Runs the clean-up `key` of {@link deferCleanup} now, on `page` (signed in as the clean-up's
 * account), and settles it; a no-op when nothing is waiting under `key`. When it throws, it stays
 * registered, so the file's `afterEach` tries again in a browser of its own.
 */
export async function runCleanup(page: Page, key: string): Promise<void> {
  const cleanup = deferredCleanups.get(key);
  if (!cleanup) return;
  await cleanup.run(page);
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
      const { email, password, totpSecret } = cleanup.account;
      await signInAs(page, email, { language: null, password, totpSecret });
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

/**
 * The form field labelled `label` (exactly; a required field's label ends with Mantine's asterisk,
 * which is matched too).
 */
export function formField(page: Page | Locator, label: string): Locator {
  return page.getByLabel(new RegExp(`^${escapeRegExp(label)}(?:\\s*\\*)?$`));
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

/** Waits two animation frames: React has rendered (and sent) whatever the last event caused. */
export async function nextFrames(page: Page): Promise<void> {
  await page.evaluate(
    () => new Promise<void>((resolve) => requestAnimationFrame(() => requestAnimationFrame(() => resolve()))),
  );
}

/**
 * Toggles a Mantine switch with the keyboard (its input lies over the label and the track, so a click
 * can land on the fixed header after scrolling), as a keyboard user does.
 */
export async function flipSwitch(page: Page, toggle: Locator): Promise<void> {
  await toggle.focus();
  await page.keyboard.press('Space');
}

/** Devanagari digits as ASCII digits (`००४५१२` → `004512`), as the search folds them. */
export function asciiDigits(text: string): string {
  return text.replace(/[०-९]/gu, (digit) => String(digit.charCodeAt(0) - 0x0966));
}

/**
 * A page label as the UI shows it in `language` (default: the run's language; `src/i18n/pageLabel.ts`): a
 * stored PDF page label in any content language ("3. oldal", "Page 3", "पृष्ठ 3") in the UI language
 * ("Page 3"); any other label, such as a Word file's paragraph block ("¶ 1–12"), as stored.
 */
export function displayPageLabel(label: string, language: Language = RUN_LANGUAGE): string {
  const match = /^(\d{1,6})\. oldal$|^Page (\d{1,6})$|^पृष्ठ ([0-9०-९]{1,6})$/u.exec(label);
  const page = match?.[1] ?? match?.[2] ?? match?.[3];
  return page ? tr('documents:page_label', { page: Number(asciiDigits(page)) }, language) : label;
}

// ---------------------------------------------------------------------------------------------
// API calls from the page
// ---------------------------------------------------------------------------------------------

export type HttpMethod = 'GET' | 'POST' | 'PUT' | 'PATCH' | 'DELETE';

/** A file of a multipart request body ({@link ApiForm}). */
export interface ApiFile {
  /** File name as the browser sends it. */
  name: string;
  bytes: Uint8Array;
  /** Media type of the part (default `application/octet-stream`). */
  type?: string;
}

/** A multipart (`FormData`) request body: files first, then the text fields, as the app sends an upload. */
export interface ApiForm {
  files?: Record<string, ApiFile>;
  fields?: Record<string, string>;
}

/** Options of {@link api}. */
export interface ApiOptions {
  /** Default `GET`. Unsafe methods carry `X-CSRF-Token` from the `vd_csrf` cookie, as the app does. */
  method?: HttpMethod;
  /** JSON request body. */
  json?: unknown;
  /** Multipart request body (not together with `json`). */
  form?: ApiForm;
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
  /** The `Retry-After` header (a `429`), else `null`. */
  retryAfter: string | null;
}

const API_PATH = /^\/api\/[A-Za-z0-9/_.~%?=&,:+-]*$/;

/**
 * Sends a request to the API from inside `page` (same origin, the browser's own session cookies),
 * for reading state or forcing a request the UI never sends. Unsafe methods carry the CSRF header
 * read from the `vd_csrf` cookie; no `X-Verdictum-User` header is sent unless given in `headers`.
 * A multipart body (`form`) is built in the page as `FormData`. The page must show an app page (not
 * `about:blank`). Never throws for an HTTP error status.
 */
export async function api<T = unknown>(page: Page, path: string, options: ApiOptions = {}): Promise<ApiResult<T>> {
  if (!API_PATH.test(path) || /(^|\/)\.\.?(\/|$|\?)/.test(path)) throw new Error(`Refusing an unexpected API path: ${path}`);
  if (!/^https?:/.test(page.url())) throw new Error(`api(${path}): open an app page first (the page is at ${page.url()})`);
  if (options.json !== undefined && options.form !== undefined) throw new Error(`api(${path}): json or form, not both`);
  const method = options.method ?? 'GET';
  const form = options.form
    ? {
        files: Object.entries(options.form.files ?? {}).map(([field, file]) => ({
          field,
          name: file.name,
          type: file.type ?? 'application/octet-stream',
          base64: Buffer.from(file.bytes).toString('base64'),
        })),
        fields: Object.entries(options.form.fields ?? {}),
      }
    : null;
  const result = await page.evaluate(
    async ({ url, method, json, form, headers }) => {
      const requestHeaders: Record<string, string> = { Accept: 'application/json', ...headers };
      let body: BodyInit | undefined;
      if (form) {
        // The browser sets the multipart Content-Type with its boundary.
        const data = new FormData();
        for (const file of form.files) {
          const binary = atob(file.base64);
          const bytes = new Uint8Array(binary.length);
          for (let index = 0; index < binary.length; index += 1) bytes[index] = binary.charCodeAt(index);
          data.append(file.field, new File([bytes], file.name, { type: file.type }));
        }
        for (const [name, value] of form.fields) data.append(name, value);
        body = data;
      } else if (json !== undefined) {
        requestHeaders['Content-Type'] = 'application/json';
        body = JSON.stringify(json);
      }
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
        body,
      });
      const text = await response.text();
      let parsed: unknown = null;
      if (text && (response.headers.get('content-type') ?? '').includes('json')) {
        try {
          parsed = JSON.parse(text) as unknown;
        } catch {
          parsed = null;
        }
      }
      return { status: response.status, body: parsed, retryAfter: response.headers.get('retry-after') };
    },
    { url: path, method, json: options.json, form, headers: options.headers ?? {} },
  );
  return {
    status: result.status,
    body: result.body as T | null,
    code: errorCode(result.body),
    retryAfter: result.retryAfter,
  };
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

/** Whether `response` answers `method path` (path without query). */
export function answers(response: Response, method: HttpMethod, path: string): boolean {
  return response.request().method() === method && new URL(response.url()).pathname === path;
}

/**
 * Collects the `method` requests to `path` (exact, or matching; the query is ignored) that `page` sends
 * from now on (to prove that none, or how many, were sent).
 */
export function recordRequests(page: Page, method: HttpMethod, path: string | RegExp): string[] {
  const sent: string[] = [];
  page.on('request', (request: Request) => {
    if (request.method() !== method) return;
    const pathname = new URL(request.url()).pathname;
    if (typeof path === 'string' ? pathname === path : path.test(pathname)) sent.push(request.url());
  });
  return sent;
}

/** Counts the `method` requests to `path` that `page` sends from now on ({@link recordRequests}). */
export function countRequests(page: Page, method: HttpMethod, path: string | RegExp): { count: () => number } {
  const sent = recordRequests(page, method, path);
  return { count: () => sent.length };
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
  role: FirmRole;
  locale: Language;
  mfa_enabled: boolean;
  /** Whether this session completed the second step. */
  mfa_verified: boolean;
  /** The firm requires two-step verification and the user has not set it up (held on Account security). */
  mfa_enrollment_required: boolean;
  firm: {
    id: string;
    name: string;
    mfa_required: boolean;
    legal_profile: LegalProfile;
    default_content_language: ContentLanguage;
    /** The firm's own switch of AI vision for low-confidence scans (the upload hints follow it). */
    ocr_vision_fallback: boolean;
    /** `false` once the monthly AI budget is used up or 0 (new AI work gets `402 ai_budget_exceeded`). */
    ai_available: boolean;
  };
}

/** The identity notice of the layout after the tab's account changed (`AppLayout`, `nav.signed_in_as`). */
export function signedInAs(account: Pick<Me, 'full_name' | 'firm'>): string {
  return tr('nav.signed_in_as', { name: account.full_name, firm: account.firm.name });
}

/** The header's user menu names `account` (its name and firm). */
export async function expectShows(page: Page, account: Pick<Me, 'full_name' | 'firm'>): Promise<void> {
  const menu = page.getByTestId('user-menu');
  await expect(menu).toContainText(account.full_name, { timeout: CONTENT_TIMEOUT });
  await expect(menu).toContainText(account.firm.name);
}

/** `GET /api/auth/me` of the page's active account. */
export async function me(page: Page): Promise<Me> {
  return apiJson<Me>(page, '/api/auth/me');
}

/**
 * Sets the UI language saved on the page's account (`users.locale`) back to `language` through the
 * API when it differs, and reads it back; throws when that fails. For a clean-up: restore a seeded
 * account's own language (firm C's advocate `mr`, its clerk `hi`), not English.
 */
export async function restoreUiLanguage(page: Page, language: Language): Promise<void> {
  if ((await me(page)).locale === language) return;
  const restored = await api(page, '/api/auth/me', { method: 'PATCH', json: { locale: language } });
  if (restored.status !== 200) throw new Error(`PATCH /api/auth/me answered HTTP ${restored.status}`);
  const after = (await me(page)).locale;
  if (after !== language) throw new Error(`the UI language reads back as ${after}`);
}

/**
 * Limits of the API that repeated runs on one stack use up (`api/analysis.py`, `api/documents.py`,
 * `api/invitations.py`, `services/admin/invitations.py`, `api/auth.py`). Each window starts with its
 * first request; the counters are kept in the database, so restarting the API does not reset them.
 * Two full runs in a row must fit, so a run may use at most half of each (and of the failed password
 * sign-ins: 20 per 15 minutes and IP address, at most 15 per run for the whole suite since journey 15's
 * `expire-lock` step of 2026-11-12, which fits one run per 15 minutes, as the invitation acceptances do).
 */
const RATE_LIMITS = {
  ai: '30 AI requests per hour and user (analysis, Q&A and drafting together, refused starts included)',
  upload: '100 uploads per hour and user',
  invitation:
    '30 invitations per hour and admin; 10 acceptances (refused ones included) and 30 invitation page views ' +
    'per 15 minutes and IP address',
  mfa: '10 two-step attempts per session and 20 per user per 15 minutes',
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

/** The latest TOTP time step each account used in this worker (lower-case e-mail → step). */
const usedTotpSteps = new Map<string, number>();

/**
 * Records that the server accepted (or saw) `email`'s code of time step `step`, so that
 * {@link signInAs} with `totpSecret` and {@link enrolMfa} wait for a later step (the replay guard).
 * Call it after typing a code by hand that the server accepted.
 */
export function rememberTotpStep(email: string, step: number): void {
  const key = email.toLowerCase();
  usedTotpSteps.set(key, Math.max(step, usedTotpSteps.get(key) ?? step));
}

/** The latest time step recorded for `email` with {@link rememberTotpStep}, or `null`. */
export function lastTotpStep(email: string): number | null {
  return usedTotpSteps.get(email.toLowerCase()) ?? null;
}

/** The six fields of the two-step page's code (`PinInput`), named in `language` (default: the run's). */
export function mfaCodeFields(page: Page, language: Language = RUN_LANGUAGE): Locator {
  return page.getByLabel(tr('auth:mfa.code_label', {}, language), { exact: true });
}

/**
 * Types `code` into the two-step page's six fields (typing a digit moves to the next, the sixth
 * submits) and returns the answer to `POST /api/auth/mfa/verify`, whatever its status.
 */
export async function enterMfaCode(page: Page, code: string): Promise<Response> {
  await mfaCodeFields(page, await currentLanguage(page)).first().click();
  const [response] = await Promise.all([
    apiResponse(page, 'POST', '/api/auth/mfa/verify'),
    page.keyboard.type(code),
  ]);
  return response;
}

/**
 * The second sign-in step for `email` on the two-step page the login form led to: types the code of
 * a time step later than the last one recorded for the account ({@link rememberTotpStep}), and once
 * more with the next step if the server refuses it (a step it saw elsewhere); records the step used.
 * Throws unless the server accepts a code. Uses up to two of the account's two-step attempts.
 */
export async function completeMfa(page: Page, email: string, secret: string): Promise<TotpCode> {
  await expect(page, `${email} was not asked for a two-step code`).toHaveURL(MFA_URL, { timeout: CONTENT_TIMEOUT });
  for (let attempt = 1; ; attempt += 1) {
    const code = await freshTotp(secret, lastTotpStep(email));
    const response = await enterMfaCode(page, code.code);
    failOnRateLimit(`The two-step code of ${email}`, 'mfa', response.status(), response.headers()['retry-after']);
    rememberTotpStep(email, code.step);
    if (response.status() === 200) return code;
    if (response.status() !== 400 || attempt >= 2) {
      const reason = (await errorCodeOf(response)) ?? 'no code';
      throw new Error(`The two-step code of ${email} was refused with HTTP ${response.status()} (${reason})`);
    }
  }
}

// ---------------------------------------------------------------------------------------------
// Accounts: invitations, passwords, two-step enrolment, user administration
// ---------------------------------------------------------------------------------------------

/** The one-time invitation link's path (`services/admin/invitations.py`: `<public URL>/invite/<token>`). */
export const INVITE_PATH = /^\/invite\/[A-Za-z0-9_-]{16,512}$/;

/** A recovery code as Account security shows it. */
export const RECOVERY_CODE = /^[a-z0-9]{4}-[a-z0-9]{4}$/i;

/**
 * A strong, random password (never print it): `Vd-` and 20 base64url characters, 23 in all. It meets
 * the password policy (12 to 128 characters, not the e-mail address, not a common password).
 */
export function randomPassword(): string {
  return `Vd-${randomBytes(15).toString('base64url')}`;
}

/** The domain of an e-mail address (`admin@horvath-legal.example` → `horvath-legal.example`). */
export function emailDomain(email: string): string {
  return email.slice(email.lastIndexOf('@') + 1);
}

/** An invitation made with {@link inviteUser}. */
export interface Invitation {
  id: string;
  email: string;
  role: FirmRole;
  /** `/invite/<token>`, to open on the stack under test. A secret: never print it. */
  path: string;
}

/**
 * Invites `email` as `role` into the admin's firm through `POST /api/admin/invitations` (the admin
 * page must be signed in as a firm admin) and returns the one-time link's path. Throws unless 201;
 * a `429` names the invitation limit (30 per hour and admin).
 */
export async function inviteUser(admin: Page, email: string, role: FirmRole = 'lawyer'): Promise<Invitation> {
  const result = await api<{ id: string; email: string; role: FirmRole; invite_url: string }>(
    admin,
    '/api/admin/invitations',
    { method: 'POST', json: { email, role } },
  );
  failOnRateLimit(`The invitation of ${email}`, 'invitation', result.status, result.retryAfter);
  if (result.status !== 201 || !result.body) {
    throw new Error(`POST /api/admin/invitations for ${email} answered HTTP ${result.status} (${result.code ?? 'no code'})`);
  }
  const path = new URL(result.body.invite_url).pathname;
  // The link's own origin is the deployment's public URL; the path is opened on the stack under test.
  if (!INVITE_PATH.test(path)) throw new Error('The invitation link does not have the form <public URL>/invite/<token>');
  return { id: result.body.id, email: result.body.email, role: result.body.role, path };
}

/** Revokes a pending invitation (`DELETE /api/admin/invitations/{id}`); throws unless 204. */
export async function revokeInvitation(admin: Page, invitationId: string): Promise<void> {
  const result = await api(admin, `/api/admin/invitations/${encodeURIComponent(invitationId)}`, { method: 'DELETE' });
  if (result.status !== 204) {
    throw new Error(`Revoking the invitation ${invitationId} answered HTTP ${result.status} (${result.code ?? 'no code'})`);
  }
}

/**
 * Opens the invitation page `path` (a fresh browser context: nobody signed in) and waits for its
 * title in `language` (default: the run's language, which a fresh context shows). An invalid,
 * revoked, used or expired link shows the invalid-invitation page instead: open that with `page.goto`.
 */
export async function openInvitation(page: Page, path: string, language: Language = RUN_LANGUAGE): Promise<void> {
  await page.goto(path);
  await expect(pageHeading(page, tr('auth:invite.title', {}, language))).toBeVisible({ timeout: CONTENT_TIMEOUT });
}

/** What {@link fillInvitation} types on the invitation page. */
export interface InvitationForm {
  fullName: string;
  password: string;
  /** The repeated password (default: `password`). */
  confirmation?: string;
}

/** Fills name, password and its confirmation on the open invitation page, in the page's UI language. */
export async function fillInvitation(page: Page, form: InvitationForm): Promise<void> {
  const language = await currentLanguage(page);
  await formField(page, tr('auth:invite.full_name', {}, language)).fill(form.fullName);
  await formField(page, tr('auth:invite.password', {}, language)).fill(form.password);
  await formField(page, tr('auth:invite.password_confirm', {}, language)).fill(form.confirmation ?? form.password);
}

/**
 * Clicks the invitation page's submit button and returns the answer to
 * `POST /api/invitations/{token}/accept`, whatever its status (a `429` throws, naming the limit).
 * The page sends nothing while its own checks fail (empty name, too short, not repeated): then wait
 * for the field error instead.
 */
export async function submitInvitation(page: Page): Promise<Response> {
  const language = await currentLanguage(page);
  const [accepted] = await Promise.all([
    apiResponse(page, 'POST', /^\/api\/invitations\/[^/]+\/accept$/),
    page.getByRole('button', { name: tr('auth:invite.submit', {}, language), exact: true }).click(),
  ]);
  failOnRateLimit('Accepting the invitation', 'invitation', accepted.status(), accepted.headers()['retry-after']);
  return accepted;
}

/** Options of {@link acceptInvitation}. */
export interface AcceptInvitationOptions extends InvitationForm {
  /** UI language picked on the invitation page before submitting; the new account keeps it. */
  language?: Language;
}

/**
 * Accepts the invitation `path` in `page` (a browser context of the invitee's own): opens it, picks
 * `options.language` if given, sets name and password and submits; expects the answer to be 2xx and
 * the dashboard signed in as the new user. Returns the new account. Counts against the 10 acceptances
 * per 15 minutes and IP address.
 */
export async function acceptInvitation(page: Page, path: string, options: AcceptInvitationOptions): Promise<Me> {
  await openInvitation(page, path);
  if (options.language) await ensureLanguage(page, options.language);
  await fillInvitation(page, options);
  const accepted = await submitInvitation(page);
  if (!accepted.ok()) {
    throw new Error(`Accepting the invitation answered HTTP ${accepted.status()} (${(await errorCodeOf(accepted)) ?? 'no code'})`);
  }
  const language = await currentLanguage(page);
  await expect(pageHeading(page, tr('dashboard.title', {}, language))).toBeVisible({ timeout: CONTENT_TIMEOUT });
  await expect(page.getByTestId('user-menu')).toContainText(options.fullName);
  return me(page);
}

/** Opens *Account security* with the user menu (unless the page shows it already) and waits for its title. */
export async function openAccountSecurity(page: Page): Promise<void> {
  const language = await currentLanguage(page);
  if (new URL(page.url()).pathname !== '/account/security') {
    await openUserMenu(page);
    await page.getByRole('menuitem', { name: tr('nav.account_security', {}, language), exact: true }).click();
  }
  await expect(pageHeading(page, tr('account:security.title', {}, language))).toBeVisible({ timeout: CONTENT_TIMEOUT });
}

/** What {@link enrolMfa} returns. Secrets: never print them. */
export interface MfaEnrolment {
  /** The TOTP key (base32) the setup step showed. */
  secret: string;
  /** The ten single-use recovery codes (`xxxx-xxxx`), shown once. */
  recoveryCodes: string[];
  /** The time step of the code that enabled two-step verification (the server will not take it again). */
  step: number;
}

/**
 * Enables two-step verification for the page's account on *Account security*, as a user does: the
 * status is off, *Set up* shows the QR code and the key, the code computed from the key enables it
 * (`200`, the success notification), the ten recovery codes are shown once with the warning, the
 * status turns on, *Done* hides the codes, and `GET /api/auth/me` says `mfa_enabled`. Records the
 * code's time step ({@link rememberTotpStep}). Works in the page's UI language.
 */
export async function enrolMfa(page: Page): Promise<MfaEnrolment> {
  const account = await me(page);
  await openAccountSecurity(page);
  const language = await currentLanguage(page);
  const text = (key: string): string => tr(key, {}, language);
  const card = page.getByTestId('mfa-card');
  await expect(card.getByTestId('mfa-status')).toHaveText(text('account:mfa.status_off'));
  await card.getByRole('button', { name: text('account:mfa.start'), exact: true }).click();

  // The setup step: QR code and the key for manual entry, from which the code is computed.
  const setup = card.getByTestId('mfa-setup');
  await expect(setup.getByTestId('mfa-qr')).toBeVisible({ timeout: CONTENT_TIMEOUT });
  const secret = ((await setup.getByTestId('mfa-secret').textContent()) ?? '').replace(/\s/g, '');
  expect(/^[A-Z2-7]{16,}$/.test(secret), 'the setup step shows a base32 key').toBe(true);
  const first = await freshTotp(secret, lastTotpStep(account.email));
  await setup.getByLabel(text('account:mfa.code_label'), { exact: true }).fill(first.code);
  const [enabled] = await Promise.all([
    apiResponse(page, 'POST', '/api/auth/mfa/enable'),
    setup.getByRole('button', { name: text('account:mfa.confirm'), exact: true }).click(),
  ]);
  expect(enabled.status(), 'POST /api/auth/mfa/enable with the computed code').toBe(200);
  rememberTotpStep(account.email, first.step);
  await expect(notificationWith(page, text('account:mfa.enabled_success'))).toBeVisible({ timeout: CONTENT_TIMEOUT });

  // The recovery codes, shown once: ten codes of the form xxxx-xxxx (checked here, never printed).
  const recovery = card.getByTestId('mfa-recovery-codes');
  await expect(recovery.getByRole('alert')).toContainText(text('account:mfa.recovery_title'));
  await expect(recovery.getByRole('alert')).toContainText(text('account:mfa.recovery_warning'));
  const codes = recovery
    .getByRole('list', { name: text('account:mfa.recovery_list_label'), exact: true })
    .getByRole('listitem');
  await expect(codes).toHaveCount(10);
  const recoveryCodes = (await codes.allTextContents()).map((code) => code.trim());
  expect(
    recoveryCodes.every((code) => RECOVERY_CODE.test(code)),
    'every recovery code has the form xxxx-xxxx',
  ).toBe(true);
  await expect(card.getByTestId('mfa-status')).toHaveText(text('account:mfa.status_on'));
  await recovery.getByRole('button', { name: text('account:mfa.recovery_done'), exact: true }).click();
  await expect(recovery).toHaveCount(0);
  await expect(card).toContainText(text('account:mfa.enabled_text'));
  expect((await me(page)).mfa_enabled, 'GET /api/auth/me after the enrolment').toBe(true);
  return { secret, recoveryCodes, step: first.step };
}

/** A row of `GET /api/admin/users`. */
export interface AdminUser {
  id: string;
  email: string;
  full_name: string;
  role: FirmRole;
  locale: Language;
  is_active: boolean;
  mfa_enabled: boolean;
  /** Set while the account is locked after failed sign-ins. */
  locked_until: string | null;
  failed_login_count: number;
  active_sessions: number;
  last_login_at: string | null;
  created_at: string;
}

/** The users of the admin's firm, active and inactive (`GET /api/admin/users`). */
export async function adminUsers(admin: Page): Promise<AdminUser[]> {
  return apiJson<AdminUser[]>(admin, '/api/admin/users');
}

/** The user `email` of the admin's firm (any case), or `null`. */
export async function findUser(admin: Page, email: string): Promise<AdminUser | null> {
  const wanted = email.toLowerCase();
  return (await adminUsers(admin)).find((user) => user.email.toLowerCase() === wanted) ?? null;
}

/**
 * Housekeeping of a test user, through the API and best effort (never throws; the admin page must be
 * signed in as an admin of the user's firm): deactivates the account `email` if it exists and is
 * active, else revokes the invitation `invitationId` when given (it was never accepted). Returns
 * whether the account is inactive or the invitation revoked now.
 */
export async function deactivateUserByEmail(
  admin: Page,
  email: string,
  invitationId: string | null = null,
): Promise<boolean> {
  try {
    if (admin.isClosed()) return false;
    const user = await findUser(admin, email);
    if (user) {
      if (!user.is_active) return true;
      const updated = await api(admin, `/api/admin/users/${encodeURIComponent(user.id)}`, {
        method: 'PATCH',
        json: { is_active: false },
      });
      return updated.status === 200;
    }
    if (invitationId === null) return false;
    const revoked = await api(admin, `/api/admin/invitations/${encodeURIComponent(invitationId)}`, { method: 'DELETE' });
    return revoked.status === 204;
  } catch {
    return false;
  }
}

/** Options of {@link createUser}. */
export interface NewUserOptions {
  /** Default `lawyer`. */
  role?: FirmRole;
  /** Start of the e-mail address's local part (default `e2e-user`); made unique with {@link uniqueName}. */
  prefix?: string;
  /** Default: `E2E <the e-mail's local part>`. */
  fullName?: string;
  /** Default: {@link randomPassword}. */
  password?: string;
  /** UI language picked on the invitation page (the account keeps it). Default: none (English). */
  language?: Language;
  /** Enable two-step verification after accepting ({@link enrolMfa}). Default `false`. */
  mfa?: boolean;
  /** The account the deferred deactivation signs in as (default: the admin page's account, demo password). */
  cleanupAccount?: CleanupAccount;
}

/** A fresh user made by {@link createUser}. Its password, TOTP key and recovery codes are secrets. */
export interface NewUser {
  email: string;
  fullName: string;
  password: string;
  role: FirmRole;
  invitationId: string;
  /** Signed in as the new user, in a browser context of its own; close it with {@link closePage}. */
  page: Page;
  /** The enrolment, with `options.mfa`; else `null`. */
  mfa: MfaEnrolment | null;
  /**
   * Key of the deferred deactivation ({@link deferCleanup}) registered for the user: the file's
   * `afterEach` with {@link runDeferredCleanups} deactivates it (or revokes the invitation). Leave it
   * to that, or {@link settleCleanup} it after the journey deactivated the user itself.
   */
  cleanupKey: string;
}

/**
 * A fresh user in the firm of `admin` (a page signed in as a firm admin): invited through the API as
 * `options.role`, the invitation accepted in a new browser context ({@link acceptInvitation}), and
 * two-step verification enabled with `options.mfa`. Registers the user's deactivation with
 * {@link deferCleanup} as soon as the invitation exists. Costs one invitation and one acceptance (10
 * per 15 minutes and IP address for the whole suite, two runs in a row included).
 */
export async function createUser(browser: Browser, admin: Page, options: NewUserOptions = {}): Promise<NewUser> {
  const adminAccount = await me(admin);
  if (adminAccount.role !== 'admin') throw new Error(`createUser needs a firm admin, not ${adminAccount.email}`);
  const localPart = uniqueName(options.prefix ?? 'e2e-user');
  const email = `${localPart}@${emailDomain(adminAccount.email)}`;
  const fullName = options.fullName ?? `E2E ${localPart}`;
  const password = options.password ?? randomPassword();
  const role = options.role ?? 'lawyer';
  const invitation = await inviteUser(admin, email, role);
  const cleanupKey = `deactivate ${email}`;
  deferCleanup(cleanupKey, options.cleanupAccount ?? adminAccount.email, `deactivate the test user ${email}`, async (page) => {
    if (!(await deactivateUserByEmail(page, email, invitation.id))) throw new Error(`${email} could not be deactivated`);
  });
  const page = await newPage(browser);
  try {
    await acceptInvitation(page, invitation.path, { fullName, password, language: options.language });
    const mfa = options.mfa ? await enrolMfa(page) : null;
    return { email, fullName, password, role, invitationId: invitation.id, page, mfa, cleanupKey };
  } catch (error) {
    await closePage(page);
    throw error;
  }
}

// ---------------------------------------------------------------------------------------------
// Cases
// ---------------------------------------------------------------------------------------------

/** Tabs of the case page (`/cases/:id/:tab`); the overview is `/cases/:id`. */
export type CaseTab = 'documents' | 'analysis' | 'qa' | 'drafts' | 'members' | 'hearings';

/**
 * The case tab `tab`, named in `language` (default: the run's language; its accessible name may end with a
 * count badge, e.g. "Documents 3").
 */
export function caseTab(page: Page, tab: CaseTab | 'overview', language: Language = RUN_LANGUAGE): Locator {
  return page.getByRole('tab', { name: new RegExp(`^${escapeRegExp(tr(`cases:tabs.${tab}`, {}, language))}\\s*\\d*$`) });
}

/**
 * Clicks the case tab `tab` (named in `language`) and waits until it is selected and in the address (the
 * overview: the case's own address, `/cases/:id`).
 */
export async function selectCaseTab(
  page: Page,
  tab: CaseTab | 'overview',
  language: Language = RUN_LANGUAGE,
): Promise<void> {
  await caseTab(page, tab, language).click();
  await expect(caseTab(page, tab, language)).toHaveAttribute('aria-selected', 'true', { timeout: CONTENT_TIMEOUT });
  await expect(page).toHaveURL(tab === 'overview' ? /\/cases\/[^/?#]+(\?.*)?$/ : new RegExp(`/${tab}(\\?.*)?$`));
}

/** A row of `GET /api/cases` (the fields the journeys read). */
export interface CaseSummary {
  id: string;
  title: string;
  reference_no: string | null;
  /** The signed-in user's case role; `null` when not a member. */
  my_role: string | null;
}

/** `GET /api/cases/{id}` and the answer to `POST /api/cases` (the fields the journeys read). */
export interface CaseDetail extends CaseSummary {
  case_type: string;
  procedural_stage: string;
  status: 'open' | 'closed' | 'archived';
  content_language: ContentLanguage;
  client_name: string | null;
  opposing_party: string | null;
  description: string | null;
  document_count: number;
  members: { user: { id: string; full_name: string; email: string }; role: CaseRole }[];
}

/** An item of `GET /api/taxonomy`. */
export interface TaxonomyItem {
  key: string;
  label_hu: string;
  label_en: string;
  label_hi: string | null;
  label_mr: string | null;
}

/** `GET /api/taxonomy`: the firm's active case types, procedural stages and objectives. */
export interface Taxonomy {
  case_types: TaxonomyItem[];
  procedural_stages: TaxonomyItem[];
  objectives: TaxonomyItem[];
}

/** The firm's active taxonomy (`GET /api/taxonomy`). */
export async function taxonomy(page: Page): Promise<Taxonomy> {
  return apiJson<Taxonomy>(page, '/api/taxonomy');
}

/** The English label of a taxonomy item, as the English interface shows it (`taxonomyLabel` of the app). */
export function taxonomyLabel(item: TaxonomyItem): string {
  return item.label_en || item.label_hu;
}

/** Fields of {@link createCaseViaApi} (`CaseCreate` of `schemas/cases.py`); all optional here. */
export interface NewCase {
  /** Default: `uniqueName('E2E case')`. */
  title?: string;
  reference_no?: string | null;
  /** Default: the first active case type of the firm. */
  case_type?: string;
  /** Default: the first active procedural stage of the firm. */
  procedural_stage?: string;
  client_name?: string | null;
  opposing_party?: string | null;
  description?: string | null;
  /** Default: the firm's default content language. */
  content_language?: ContentLanguage;
  /** Court details (India profile only; FU-47's step of journey 51). */
  cnr_number?: string | null;
  court_name?: string | null;
  judge_name?: string | null;
}

/**
 * Creates a case through `POST /api/cases` (an admin or lawyer; the creator becomes its owner) and
 * returns it. A missing case type or stage is the first active one of the firm's taxonomy. Throws
 * unless 201.
 */
export async function createCaseViaApi(page: Page, fields: NewCase = {}): Promise<CaseDetail> {
  let caseType = fields.case_type;
  let stage = fields.procedural_stage;
  if (caseType === undefined || stage === undefined) {
    const items = await taxonomy(page);
    caseType ??= items.case_types[0]?.key;
    stage ??= items.procedural_stages[0]?.key;
    if (caseType === undefined || stage === undefined) throw new Error('The firm has no active case type or stage');
  }
  return apiJson<CaseDetail>(page, '/api/cases', {
    method: 'POST',
    json: { ...fields, title: fields.title ?? uniqueName('E2E case'), case_type: caseType, procedural_stage: stage },
  });
}

/** Deletes a case (its owner may) with its documents, runs and drafts; throws unless the API answers 204. */
export async function deleteCase(page: Page, caseId: string): Promise<void> {
  const removed = await api(page, `/api/cases/${caseId}`, { method: 'DELETE' });
  if (removed.status !== 204) throw new Error(`DELETE /api/cases/${caseId} answered HTTP ${removed.status}`);
}

/**
 * Deletes a case made by a journey, with its documents and runs, for a `finally`: best effort, a
 * failure is a soft failure, so the error that ended the test stays the one reported. A `null` id or
 * a closed page does nothing.
 */
export async function cleanUpCase(page: Page, caseId: string | null): Promise<void> {
  if (caseId === null || page.isClosed() || !/^https?:/.test(page.url())) return;
  let problem = '';
  try {
    const result = await api(page, `/api/cases/${caseId}`, { method: 'DELETE' });
    if (result.status !== 204) {
      problem = `DELETE /api/cases/${caseId} answered HTTP ${result.status} (${result.code ?? 'no code'})`;
    }
  } catch (error) {
    problem = error instanceof Error ? error.message : String(error);
  }
  expect.soft(problem, 'Deleting the case made by the journey failed').toBe('');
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

// ---------------------------------------------------------------------------------------------
// Documents
// ---------------------------------------------------------------------------------------------

/** The documents table row of `filename` (its link named in `language`; default: the run's language). */
export function documentRow(page: Page, filename: string, language: Language = RUN_LANGUAGE): Locator {
  return page.getByTestId('document-row').filter({
    has: page.getByRole('link', { name: tr('documents:list.open', { name: filename }, language), exact: true }),
  });
}

/** A row of `GET /api/cases/{id}/documents` and the answer to an upload. */
export interface CaseDocument {
  id: string;
  case_id: string;
  filename: string;
  mime_type: string;
  size_bytes: number;
  status: 'uploaded' | 'processing' | 'ready' | 'failed';
  error_code: string | null;
  warnings: string[];
  page_count: number | null;
  ocr_used: boolean;
  content_language: ContentLanguage;
  /** What ingestion detected (`null`: unsure); a clear disagreement adds the warning `language_mismatch`. */
  detected_language: ContentLanguage | null;
}

/** The documents of a case (`GET /api/cases/{id}/documents`), oldest first. */
export async function listDocuments(page: Page, caseId: string): Promise<CaseDocument[]> {
  return apiJson<CaseDocument[]>(page, `/api/cases/${caseId}/documents`);
}

/**
 * What {@link uploadDocument} sends: a path (absolute, or a name under `<repo>/samples/`, see
 * {@link samplePath}), or a file made in the test (name, bytes and optionally its media type).
 */
export type UploadSource = string | ApiFile;

/** Media types by file extension (the app's file input sends the browser's; the server checks the content). */
const MEDIA_TYPES: Readonly<Record<string, string>> = {
  '.pdf': 'application/pdf',
  '.docx': 'application/vnd.openxmlformats-officedocument.wordprocessingml.document',
  '.docm': 'application/vnd.ms-word.document.macroEnabled.12',
  '.doc': 'application/msword',
  '.txt': 'text/plain',
  '.png': 'image/png',
  '.jpg': 'image/jpeg',
};

async function uploadFile(source: UploadSource): Promise<ApiFile> {
  if (typeof source !== 'string') {
    return { ...source, type: source.type ?? MEDIA_TYPES[extname(source.name).toLowerCase()] };
  }
  const path = isAbsolute(source) ? source : samplePath(source);
  return {
    name: basename(path),
    bytes: await readFile(path),
    type: MEDIA_TYPES[extname(path).toLowerCase()],
  };
}

/** Options of {@link uploadDocument}. */
export interface UploadOptions {
  /** The document's content language (multipart field `language`); default: the case's. */
  language?: ContentLanguage;
}

/**
 * Uploads one file to a case through `POST /api/cases/{id}/documents` from the page, as the app does
 * (multipart field `file`, optional `language`, the CSRF header), and returns the answer whatever its
 * status (`201` with the document, `uploaded`; or a refusal such as `415`/`422` with its code). A
 * `429` throws, naming the upload limit (100 per hour and user).
 */
export async function uploadDocument(
  page: Page,
  caseId: string,
  source: UploadSource,
  options: UploadOptions = {},
): Promise<ApiResult<CaseDocument>> {
  const file = await uploadFile(source);
  const result = await api<CaseDocument>(page, `/api/cases/${caseId}/documents`, {
    method: 'POST',
    form: { files: { file }, fields: options.language ? { language: options.language } : {} },
  });
  failOnRateLimit(`The upload of ${file.name}`, 'upload', result.status, result.retryAfter);
  return result;
}

/** {@link uploadDocument} for each source in turn; throws unless each answers 201. Returns the documents. */
export async function uploadDocuments(
  page: Page,
  caseId: string,
  sources: readonly UploadSource[],
  options: UploadOptions = {},
): Promise<CaseDocument[]> {
  const documents: CaseDocument[] = [];
  for (const source of sources) {
    const result = await uploadDocument(page, caseId, source, options);
    const name = typeof source === 'string' ? basename(source) : source.name;
    if (result.status !== 201 || !result.body) {
      throw new Error(`The upload of ${name} answered HTTP ${result.status} (${result.code ?? 'no code'})`);
    }
    documents.push(result.body);
  }
  return documents;
}

/** Options of {@link waitForDocuments}. */
export interface WaitForDocumentsOptions {
  /** Default {@link JOB_TIMEOUT}. */
  timeout?: number;
  /** Return failed documents too (default: each must be `ready`, else the error names its `error_code`). */
  allowFailed?: boolean;
}

/**
 * Waits until each document of the case named in `keys` (a file name or a document id) is processed
 * (`ready` or `failed`), polling the API, and returns them in the order of `keys`. By default each
 * must be `ready`: a failed one fails with its error code.
 */
export async function waitForDocuments(
  page: Page,
  caseId: string,
  keys: readonly string[],
  options: WaitForDocumentsOptions = {},
): Promise<CaseDocument[]> {
  let documents: CaseDocument[] = [];
  const find = (key: string): CaseDocument | undefined =>
    documents.find((document) => document.id === key || document.filename === key);
  await expect
    .poll(
      async () => {
        documents = await listDocuments(page, caseId);
        return keys.map((key) => find(key)?.status ?? 'missing');
      },
      {
        message: `waiting until ${keys.join(', ')} are processed`,
        timeout: options.timeout ?? JOB_TIMEOUT,
        intervals: [1_000, 2_000],
      },
    )
    .toEqual(keys.map(() => expect.stringMatching(/^(ready|failed)$/)));
  return keys.map((key) => {
    const document = find(key);
    if (!document) throw new Error(`${key} is not among the case documents`);
    if (!options.allowFailed) {
      expect(document.status, `${document.filename} failed to process (${document.error_code ?? 'no error code'})`).toBe(
        'ready',
      );
    }
    return document;
  });
}

/** `<repo>/backend/verdictum/ai/demo/vision_texts.json`, the demo provider's simulated vision readings. */
const DEMO_VISION_TEXTS = resolve(
  fileURLToPath(new URL('../../../backend/verdictum/ai/demo/vision_texts.json', import.meta.url)),
);

/**
 * The page text the demo provider's simulated AI vision gives every scanned page of a `language` document
 * (`texts` of `backend/verdictum/ai/demo/vision_texts.json`,
 * [FU-30](../../../docs/follow-ups.md#fu-30-the-firms-ai-vision-switch-on-a-test-stack)), read from the
 * backend's own file as `tr()` reads the locale bundles. Its first line marks it as demo output.
 */
export function demoVisionText(language: ContentLanguage): string {
  const parsed = JSON.parse(readFileSync(DEMO_VISION_TEXTS, 'utf8')) as { texts?: Record<string, unknown> };
  const text = parsed.texts?.[language];
  if (typeof text !== 'string' || text.trim() === '') throw new Error(`vision_texts.json: no text for "${language}"`);
  return text;
}

/** What {@link expectVisionPage} checks a scanned page against. */
export interface VisionPageCheck {
  /** The document's content language. */
  language: ContentLanguage;
  /** The stored text of the page (`GET /api/documents/{id}/pages/{n}`). */
  text: string;
  /** `demo_mode` of `/api/meta`: the demo provider's reading is known exactly ({@link demoVisionText}). */
  demoMode: boolean;
}

/**
 * The checks of a scanned page that AI vision read (method `vision`), on the document viewer showing it:
 * with the demo provider the stored text is exactly {@link demoVisionText}, otherwise not empty; the page
 * text carries the document's language (`lang`) and shows that text; the page's extraction method reads
 * *AI transcription* (the vision badge) without an OCR confidence (vision gives none) and without the
 * "unreadable page" explanation; the language bar shows the *OCR* badge and no "Text recognition
 * unavailable" warning.
 */
export async function expectVisionPage(page: Page, check: VisionPageCheck): Promise<void> {
  if (check.demoMode) {
    expect(check.text, "the demo provider's simulated vision text").toBe(demoVisionText(check.language));
  } else {
    expect(check.text.trim(), 'the text AI vision read').not.toBe('');
  }
  const firstLine = check.text.split('\n', 1)[0] ?? '';
  const text = page.getByTestId('page-text');
  await expect(text).toHaveAttribute('lang', check.language, { timeout: CONTENT_TIMEOUT });
  await expect(text).toContainText(firstLine);
  await expect(page.getByText(tr('documents:viewer.method.vision'), { exact: true }).first()).toBeVisible();
  await expect(page.getByTestId('ocr-confidence')).toHaveCount(0);
  await expect(page.getByText(tr('documents:viewer.empty_page_ocr'), { exact: true })).toHaveCount(0);
  const languageBar = page.getByTestId('document-language-bar');
  await expect(languageBar.getByText(tr('documents:ocr_badge'), { exact: true })).toBeVisible();
  await expect(languageBar.locator('[data-warning="ocr_unavailable"]')).toHaveCount(0);
}

// ---------------------------------------------------------------------------------------------
// Downloads and ZIP archives
// ---------------------------------------------------------------------------------------------

/** Runs `trigger` (e.g. a click) and returns the download it starts. */
export async function waitForDownload(page: Page, trigger: () => Promise<unknown>): Promise<Download> {
  const [download] = await Promise.all([page.waitForEvent('download', { timeout: CONTENT_TIMEOUT }), trigger()]);
  return download;
}

/** The bytes of a finished download; throws when the download failed. */
export async function downloadBytes(download: Download): Promise<Buffer> {
  const failure = await download.failure();
  if (failure !== null) throw new Error(`The download of ${download.suggestedFilename()} failed: ${failure}`);
  return readFile(await download.path());
}

/** A file of a ZIP archive as its central directory lists it. */
export interface ZipEntry {
  name: string;
  method: number;
  compressedSize: number;
  localHeaderOffset: number;
}

/** The files of a ZIP archive (no ZIP64; a DOCX is far below its limits), from its central directory. */
export function zipEntries(zip: Buffer): ZipEntry[] {
  const END_OF_DIRECTORY = 0x06054b50;
  let end = -1;
  for (let offset = zip.length - 22; offset >= Math.max(0, zip.length - 22 - 0xffff); offset -= 1) {
    if (zip.readUInt32LE(offset) === END_OF_DIRECTORY) {
      end = offset;
      break;
    }
  }
  if (end < 0) throw new Error('Not a ZIP archive: no end of central directory record');
  const entries: ZipEntry[] = [];
  let offset = zip.readUInt32LE(end + 16);
  for (let index = zip.readUInt16LE(end + 10); index > 0; index -= 1) {
    if (zip.readUInt32LE(offset) !== 0x02014b50) throw new Error('Broken ZIP central directory');
    const nameLength = zip.readUInt16LE(offset + 28);
    entries.push({
      name: zip.toString('utf8', offset + 46, offset + 46 + nameLength),
      method: zip.readUInt16LE(offset + 10),
      compressedSize: zip.readUInt32LE(offset + 20),
      localHeaderOffset: zip.readUInt32LE(offset + 42),
    });
    offset += 46 + nameLength + zip.readUInt16LE(offset + 30) + zip.readUInt16LE(offset + 32);
  }
  return entries;
}

/** The names of the files of a ZIP archive (e.g. `word/document.xml` of a DOCX). */
export function zipEntryNames(zip: Buffer): string[] {
  return zipEntries(zip).map((entry) => entry.name);
}

/** The text of one file of a ZIP archive (stored or deflated). */
export function zipText(zip: Buffer, entry: ZipEntry): string {
  const header = entry.localHeaderOffset;
  if (zip.readUInt32LE(header) !== 0x04034b50) throw new Error(`Broken ZIP local header of ${entry.name}`);
  const start = header + 30 + zip.readUInt16LE(header + 26) + zip.readUInt16LE(header + 28);
  const data = zip.subarray(start, start + entry.compressedSize);
  if (entry.method === 0) return data.toString('utf8');
  if (entry.method === 8) return inflateRawSync(data).toString('utf8');
  throw new Error(`Unsupported ZIP compression method ${entry.method} of ${entry.name}`);
}

// ---------------------------------------------------------------------------------------------
// Firm settings, AI settings and the AI budget (Admin; `api/admin.py`)
// ---------------------------------------------------------------------------------------------

/** `GET /api/admin/settings`. */
export interface FirmSettings {
  name: string;
  mfa_required: boolean;
  /** US$ (a decimal, possibly sent as a string); `null` = unlimited, `0` = AI switched off. */
  monthly_ai_budget_usd: number | string | null;
  legal_profile: LegalProfile;
  default_content_language: ContentLanguage;
  ocr_vision_fallback: boolean;
}

/** A partial `PATCH /api/admin/settings` (`monthly_ai_budget_usd: null` removes the budget). */
export interface FirmSettingsUpdate {
  name?: string;
  mfa_required?: boolean;
  monthly_ai_budget_usd?: number | null;
  legal_profile?: LegalProfile;
  default_content_language?: ContentLanguage;
  ocr_vision_fallback?: boolean;
}

/** A budget as a number (`null`: unlimited). */
export function budgetValue(value: number | string | null | undefined): number | null {
  return value === null || value === undefined || value === '' ? null : Number(value);
}

/** The firm's settings (`GET /api/admin/settings`; a firm admin). */
export async function firmSettings(page: Page): Promise<FirmSettings> {
  return apiJson<FirmSettings>(page, '/api/admin/settings');
}

/** The firm's monthly AI budget in US$ (`null`: unlimited). */
export async function monthlyBudget(page: Page): Promise<number | null> {
  return budgetValue((await firmSettings(page)).monthly_ai_budget_usd);
}

/** Changes firm settings through `PATCH /api/admin/settings`; throws unless 200. Returns the new settings. */
export async function updateFirmSettings(page: Page, changes: FirmSettingsUpdate): Promise<FirmSettings> {
  return apiJson<FirmSettings>(page, '/api/admin/settings', { method: 'PATCH', json: changes });
}

/** The fields of `wanted` whose value differs in `current` (budgets compared as numbers). */
function firmSettingsDifferences(current: FirmSettings, wanted: FirmSettingsUpdate): FirmSettingsUpdate {
  const differences: FirmSettingsUpdate = {};
  if (wanted.name !== undefined && wanted.name !== current.name) differences.name = wanted.name;
  if (wanted.mfa_required !== undefined && wanted.mfa_required !== current.mfa_required) {
    differences.mfa_required = wanted.mfa_required;
  }
  if (
    wanted.monthly_ai_budget_usd !== undefined &&
    budgetValue(wanted.monthly_ai_budget_usd) !== budgetValue(current.monthly_ai_budget_usd)
  ) {
    differences.monthly_ai_budget_usd = wanted.monthly_ai_budget_usd;
  }
  if (wanted.legal_profile !== undefined && wanted.legal_profile !== current.legal_profile) {
    differences.legal_profile = wanted.legal_profile;
  }
  if (
    wanted.default_content_language !== undefined &&
    wanted.default_content_language !== current.default_content_language
  ) {
    differences.default_content_language = wanted.default_content_language;
  }
  if (wanted.ocr_vision_fallback !== undefined && wanted.ocr_vision_fallback !== current.ocr_vision_fallback) {
    differences.ocr_vision_fallback = wanted.ocr_vision_fallback;
  }
  return differences;
}

/**
 * The current values of what `changes` changes, to restore later. A legal profile switch can also
 * move the default content language and switch vision OCR off, so both are kept with it.
 */
function firmSettingsSnapshot(current: FirmSettings, changes: FirmSettingsUpdate): FirmSettingsUpdate {
  const snapshot: FirmSettingsUpdate = {};
  const profile = changes.legal_profile !== undefined;
  if (changes.name !== undefined) snapshot.name = current.name;
  if (changes.mfa_required !== undefined) snapshot.mfa_required = current.mfa_required;
  if (changes.monthly_ai_budget_usd !== undefined) {
    snapshot.monthly_ai_budget_usd = budgetValue(current.monthly_ai_budget_usd);
  }
  if (profile) snapshot.legal_profile = current.legal_profile;
  if (profile || changes.default_content_language !== undefined) {
    snapshot.default_content_language = current.default_content_language;
  }
  if (profile || changes.ocr_vision_fallback !== undefined) snapshot.ocr_vision_fallback = current.ocr_vision_fallback;
  return snapshot;
}

/**
 * Sets the firm settings named in `previous` back to its values, only those that differ, in one
 * `PATCH`, and reads them back; throws when that fails. Settings that a change installed (a legal
 * profile's categories and starter templates) stay: the API never deletes them.
 */
export async function restoreFirmSettings(page: Page, previous: FirmSettingsUpdate): Promise<void> {
  const changes = firmSettingsDifferences(await firmSettings(page), previous);
  if (Object.keys(changes).length === 0) return;
  await updateFirmSettings(page, changes);
  const left = firmSettingsDifferences(await firmSettings(page), previous);
  if (Object.keys(left).length > 0) {
    throw new Error(`the firm settings do not read back as ${JSON.stringify(previous)}: ${JSON.stringify(left)} differ`);
  }
}

/** Snapshots of pending firm-settings restores, by clean-up key. */
const firmSettingsSnapshots = new Map<string, FirmSettingsUpdate>();

/**
 * Registers the restore of the firm settings `previous` ({@link restoreFirmSettings}) with
 * {@link deferCleanup} under `key`, signed in as `account` (an admin of the firm), for a change the
 * journey is about to make (e.g. through the settings page). While a restore is still waiting under
 * `key`, its earlier values win, so a second change of the same setting is restored to the first
 * value.
 */
export function deferFirmSettingsRestore(
  key: string,
  account: string | CleanupAccount,
  previous: FirmSettingsUpdate,
  what?: string,
): void {
  const pending = cleanupPending(key) ? firmSettingsSnapshots.get(key) : undefined;
  const snapshot: FirmSettingsUpdate = { ...previous, ...pending };
  firmSettingsSnapshots.set(key, snapshot);
  deferCleanup(key, account, what ?? `the firm settings back to ${JSON.stringify(snapshot)}`, (page) =>
    restoreFirmSettings(page, snapshot),
  );
}

/** Options of {@link changeFirmSettings} and {@link changeAiSettings}. */
export interface RestoreOptions {
  /** The account the restore signs in as (default: the page's account, with the demo password). */
  account?: string | CleanupAccount;
  /** What the restore puts back, for its failure message (default: the values). */
  what?: string;
}

/**
 * Changes firm settings through the API (a firm admin's page) after registering their restore under
 * `key` ({@link deferFirmSettingsRestore}); put them back with {@link runCleanup}`(page, key)`, or leave
 * it to the file's `afterEach`. Returns the settings before the change.
 */
export async function changeFirmSettings(
  page: Page,
  key: string,
  changes: FirmSettingsUpdate,
  options: RestoreOptions = {},
): Promise<FirmSettings> {
  const before = await firmSettings(page);
  const account = options.account ?? (await me(page)).email;
  deferFirmSettingsRestore(key, account, firmSettingsSnapshot(before, changes), options.what);
  await updateFirmSettings(page, changes);
  return before;
}

/** AI features with their own model and effort (`ai/model_choice.py`). */
export type AiFeature = 'analysis' | 'draft' | 'revise' | 'qa' | 'ocr';

/** A model and its effort. */
export interface AiChoice {
  model: string;
  effort: string;
}

/** `GET /api/admin/ai-settings`. */
export interface AiSettings {
  /** `demo`, `anthropic` or `bedrock`; the demo provider never calls Claude. */
  llm_provider: string;
  features: {
    feature: AiFeature;
    /** The firm's override; `null`: the deployment default. */
    override: AiChoice | null;
    default: AiChoice;
    effective: AiChoice;
    server_fallback: boolean;
    max_output_tokens: number;
  }[];
  /** The models a firm may choose, with their effort levels. */
  models: { model: string; efforts: string[]; server_fallback: boolean }[];
  batch_drafting: {
    enabled: boolean;
    available: boolean;
    unavailable_reason: 'bedrock' | 'disabled_by_deployment' | null;
    poll_seconds: number;
    email_enabled: boolean;
  };
}

/** A partial `PATCH /api/admin/ai-settings`: a feature's `{model, effort}`, or `null` for the deployment default. */
export interface AiSettingsUpdate {
  features?: Partial<Record<AiFeature, AiChoice | null>>;
  batch_drafting?: boolean;
}

/** The firm's AI model settings (`GET /api/admin/ai-settings`; a firm admin). */
export async function aiSettings(page: Page): Promise<AiSettings> {
  return apiJson<AiSettings>(page, '/api/admin/ai-settings');
}

/** Changes AI settings through `PATCH /api/admin/ai-settings`; throws unless 200. Returns the new settings. */
export async function updateAiSettings(page: Page, update: AiSettingsUpdate): Promise<AiSettings> {
  return apiJson<AiSettings>(page, '/api/admin/ai-settings', { method: 'PATCH', json: update });
}

function sameChoice(a: AiChoice | null, b: AiChoice | null): boolean {
  return a === null || b === null ? a === b : a.model === b.model && a.effort === b.effort;
}

/** The overrides (and batch switch) of `wanted` that differ in `current`. */
function aiSettingsDifferences(current: AiSettings, wanted: AiSettingsUpdate): AiSettingsUpdate {
  const differences: AiSettingsUpdate = {};
  for (const [feature, choice] of Object.entries(wanted.features ?? {}) as [AiFeature, AiChoice | null | undefined][]) {
    if (choice === undefined) continue;
    const override = current.features.find((item) => item.feature === feature)?.override ?? null;
    if (!sameChoice(override, choice)) differences.features = { ...differences.features, [feature]: choice };
  }
  if (wanted.batch_drafting !== undefined && wanted.batch_drafting !== current.batch_drafting.enabled) {
    differences.batch_drafting = wanted.batch_drafting;
  }
  return differences;
}

/** The current overrides (and batch switch) of what `update` changes, to restore later. */
function aiSettingsSnapshot(current: AiSettings, update: AiSettingsUpdate): AiSettingsUpdate {
  const snapshot: AiSettingsUpdate = {};
  for (const feature of Object.keys(update.features ?? {}) as AiFeature[]) {
    const item = current.features.find((candidate) => candidate.feature === feature);
    if (!item) throw new Error(`Unknown AI feature: ${feature}`);
    snapshot.features = { ...snapshot.features, [feature]: item.override };
  }
  if (update.batch_drafting !== undefined) snapshot.batch_drafting = current.batch_drafting.enabled;
  return snapshot;
}

/**
 * Sets the AI overrides (and the batch switch) named in `previous` back, only those that differ, and
 * reads them back; throws when that fails.
 */
export async function restoreAiSettings(page: Page, previous: AiSettingsUpdate): Promise<void> {
  const changes = aiSettingsDifferences(await aiSettings(page), previous);
  if (Object.keys(changes).length === 0) return;
  await updateAiSettings(page, changes);
  const left = aiSettingsDifferences(await aiSettings(page), previous);
  if (Object.keys(left).length > 0) {
    throw new Error(`the AI settings do not read back as ${JSON.stringify(previous)}: ${JSON.stringify(left)} differ`);
  }
}

/** Snapshots of pending AI-settings restores, by clean-up key. */
const aiSettingsSnapshots = new Map<string, AiSettingsUpdate>();

/**
 * Registers the restore of the AI settings `previous` ({@link restoreAiSettings}) with
 * {@link deferCleanup} under `key`, signed in as `account`, for a change the journey is about to
 * make (e.g. on the settings page). Earlier values of a restore still waiting under `key` win.
 */
export function deferAiSettingsRestore(
  key: string,
  account: string | CleanupAccount,
  previous: AiSettingsUpdate,
  what?: string,
): void {
  const pending = cleanupPending(key) ? aiSettingsSnapshots.get(key) : undefined;
  const snapshot: AiSettingsUpdate = {
    features: { ...previous.features, ...pending?.features },
    batch_drafting: pending?.batch_drafting ?? previous.batch_drafting,
  };
  aiSettingsSnapshots.set(key, snapshot);
  deferCleanup(key, account, what ?? `the AI settings back to ${JSON.stringify(snapshot)}`, (page) =>
    restoreAiSettings(page, snapshot),
  );
}

/**
 * Changes AI settings through the API (a firm admin's page) after registering their restore under
 * `key` ({@link deferAiSettingsRestore}); put them back with {@link runCleanup}`(page, key)`, or leave
 * it to the file's `afterEach`. Returns the settings before the change.
 */
export async function changeAiSettings(
  page: Page,
  key: string,
  update: AiSettingsUpdate,
  options: RestoreOptions = {},
): Promise<AiSettings> {
  const before = await aiSettings(page);
  const account = options.account ?? (await me(page)).email;
  deferAiSettingsRestore(key, account, aiSettingsSnapshot(before, update), options.what);
  await updateAiSettings(page, update);
  return before;
}

/** `GET /api/admin/usage` (the fields the journeys read; amounts in US$, decimals possibly as strings). */
export interface UsageReport {
  period: { from: string; to: string; days: number };
  totals: { cost_usd: number | string; runs: number; errors: number; input_tokens: number; output_tokens: number };
  budget: {
    monthly_usd: number | string | null;
    spent_this_month_usd: number | string;
    remaining_usd: number | string | null;
    exceeded: boolean;
  };
  by_user: { user: { id: string; full_name: string; email: string } | null; cost_usd: number | string; runs: number }[];
  by_case: { case: { id: string; title: string } | null; cost_usd: number | string; runs: number }[];
  by_purpose: { purpose: string; cost_usd: number | string; runs: number }[];
  by_feature: { feature: string; runs: number; truncated: number }[];
}

/** The firm's AI usage report (`GET /api/admin/usage`; default period: the current UTC month). */
export async function usageReport(page: Page, period: { from?: string; to?: string } = {}): Promise<UsageReport> {
  const query = new URLSearchParams();
  if (period.from) query.set('from', period.from);
  if (period.to) query.set('to', period.to);
  const search = query.toString();
  return apiJson<UsageReport>(page, search ? `/api/admin/usage?${search}` : '/api/admin/usage');
}

/** The firm's AI spend of the current UTC month in US$ (the seed's illustrative usage counts). */
export async function monthToDateSpend(page: Page): Promise<number> {
  return Number((await usageReport(page)).budget.spent_this_month_usd);
}

/** Whether new AI work may start in the page account's firm (`me.firm.ai_available`). */
export async function aiAvailable(page: Page): Promise<boolean> {
  return (await me(page)).firm.ai_available;
}
