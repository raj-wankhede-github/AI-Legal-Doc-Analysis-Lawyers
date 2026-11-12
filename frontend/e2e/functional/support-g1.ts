/**
 * Helpers of the accounts and sign-in journeys 11 to 19 (`accounts.spec.ts`, `users.spec.ts`,
 * `switcher.spec.ts`), on top of `./support`:
 *
 * - `test` with the worker fixture `accountUser`: the fresh firm B lawyer that journeys 12 to 17 and
 *   19 change (password, sessions, two-step verification, lockout, role, active state, profile);
 * - firm B's admin and the Admin > Users page: a user's row, its actions menu, the confirmation dialog;
 * - the audit log through the API, from a mark taken before the journey's actions;
 * - sign-in attempts and the sign-in page's error;
 * - a browser whose session the server has ended;
 * - counting the requests a page sends (to prove that a form sent nothing).
 *
 * Like `./support`, nothing here prints a password, a TOTP key or code, a recovery code or an
 * invitation link.
 */
import type { Browser, Locator, Page, Response } from '@playwright/test';
import { CONTENT_TIMEOUT } from '../support/app';
import { escapeRegExp, tr } from '../support/i18n';
import {
  api,
  apiJson,
  apiResponse,
  closePage,
  createUser,
  deactivateUserByEmail,
  expect,
  findUser,
  mainNavigation,
  me,
  notificationWith,
  pageHeading,
  settleCleanup,
  signInAs,
  submitLogin,
  test as base,
  type AdminUser,
  type HttpMethod,
} from './support';

export { expect };

/** Firm B (Horváth Legal) of the demo seed (`backend/verdictum/seed/data.py`): its admin and its domain. */
export const ADMIN_B_EMAIL = 'admin@horvath-legal.example';
export const FIRM_B_DOMAIN = 'horvath-legal.example';

/** The sign-in page, with or without a return path. */
export const LOGIN_URL = /\/login(?:[?#]|$)/;

// ---------------------------------------------------------------------------------------------
// The account user (one fresh firm B lawyer per worker process)
// ---------------------------------------------------------------------------------------------

/**
 * Whether journeys 12 to 17 and 19 share one fresh user per worker process (`true`) or each make
 * their own (`false`, the default: the product owner's answer of 2026-11-05, "6b", in
 * `docs/design/indic/USER_DECISIONS.md`).
 *
 * The invitation acceptances are limited to 10 per 15 minutes and IP address for the whole stack,
 * refused ones included (`api/invitations.py`). Journey 01 accepts one invitation per run, journey 11
 * three (one refused, one accepted, one expired link tried), journey 21 one (its fresh administrator, made
 * whatever this switch says), and a user of its own for each of the seven journeys here takes seven
 * more, so with `false` a run needs a stack whose API runs with `VERDICTUM_RATE_LIMIT_ENABLED=false` (a
 * test stack only; the per-account lockout of journey 15 stays on). Set `true` to run against a stack
 * with the limits on (checked on 2026-11-05: journeys 11 to 19 in one run): the seven journeys then
 * share one user, which takes one acceptance, and journey 14 tries two of the old recovery codes instead
 * of seven (`OLD_CODES_TRIED_AT_SIGN_IN` in `accounts.spec.ts`). Each journey that uses a shared
 * user finds it at its baseline (an active lawyer without two-step verification, not locked, under
 * its own name, in English; {@link AccountUsers.get} replaces a user that is not) and leaves it so
 * ({@link expectAtBaseline}). A failed test ends the worker process: the fixture's teardown
 * deactivates the user and the next worker makes a new one. Use it only from spec files with
 * `test.use({ trace: 'off', screenshot: 'off' })`: its password is typed.
 */
export const SHARE_ACCOUNT_USER = false;

/** The fresh firm B lawyer of {@link AccountUsers}. `password` is a secret (and journey 12 changes it). */
export interface AccountUser {
  id: string;
  email: string;
  fullName: string;
  password: string;
  invitationId: string;
}

/** Whether the admin's row of `user` shows it at its baseline. */
function atBaseline(row: AdminUser, user: AccountUser): boolean {
  return (
    row.is_active &&
    row.role === 'lawyer' &&
    !row.mfa_enabled &&
    row.locked_until === null &&
    row.failed_login_count === 0 &&
    row.full_name === user.fullName &&
    row.locale === 'en'
  );
}

/**
 * The account user of a worker process (see {@link SHARE_ACCOUNT_USER}): made on first use by
 * firm B's admin (invited and accepted, {@link createUser}), kept while it is at its baseline, and
 * deactivated by the worker fixture's teardown. With `SHARE_ACCOUNT_USER = false` every call makes a
 * new one, deactivated by the file's `afterEach` like any `createUser` user.
 */
export class AccountUsers {
  private user: AccountUser | null = null;

  /** The account user, signed out; `admin` is a page signed in as firm B's admin. */
  async get(browser: Browser, admin: Page): Promise<AccountUser> {
    if (this.user !== null && SHARE_ACCOUNT_USER) {
      const row = await findUser(admin, this.user.email);
      if (row !== null && atBaseline(row, this.user)) return this.user;
      base.info().annotations.push({
        type: 'account-user',
        description: `${this.user.email} was not at its baseline (an earlier journey left it changed): replaced`,
      });
      await deactivateUserByEmail(admin, this.user.email, this.user.invitationId);
      this.user = null;
    }
    const made = await createUser(browser, admin, { prefix: 'e2e-account' });
    await closePage(made.page);
    const row = await findUser(admin, made.email);
    if (row === null) throw new Error(`${made.email} is missing from Admin > Users after accepting the invitation`);
    const user: AccountUser = {
      id: row.id,
      email: made.email,
      fullName: made.fullName,
      password: made.password,
      invitationId: made.invitationId,
    };
    if (SHARE_ACCOUNT_USER) {
      // From now on the worker's teardown deactivates it, not the file's afterEach.
      settleCleanup(made.cleanupKey);
      this.user = user;
    }
    return user;
  }

  /** The worker's teardown: deactivates the shared user, best effort (a warning when that fails). */
  async retire(browser: Browser, options: { baseURL?: string; locale?: string; timezoneId?: string }): Promise<void> {
    const user = this.user;
    this.user = null;
    if (user === null) return;
    let page: Page | null = null;
    let done: boolean;
    try {
      const context = await browser.newContext({
        baseURL: options.baseURL,
        locale: options.locale,
        timezoneId: options.timezoneId,
        viewport: { width: 1440, height: 900 },
      });
      page = await context.newPage();
      await signInAs(page, ADMIN_B_EMAIL, { language: null });
      done = await deactivateUserByEmail(page, user.email, user.invitationId);
    } catch {
      done = false;
    } finally {
      if (page) await closePage(page);
    }
    if (!done) console.warn(`The account user ${user.email} could not be deactivated after the run.`);
  }
}

/** `test` of `./support` with the worker fixture `accountUser` ({@link AccountUsers}). */
export const test = base.extend<Record<never, never>, { accountUser: AccountUsers }>({
  accountUser: [
    async ({ browser }, use, workerInfo) => {
      const users = new AccountUsers();
      await use(users);
      await users.retire(browser, workerInfo.project.use);
    },
    { scope: 'worker' },
  ],
});

/** Expects the admin's row of `user` to be at its baseline (the state the next journey needs). */
export async function expectAtBaseline(admin: Page, user: AccountUser): Promise<void> {
  const row = await findUser(admin, user.email);
  expect(row, `${user.email} in Admin > Users`).not.toBeNull();
  if (row === null) return;
  expect(
    {
      active: row.is_active,
      role: row.role,
      mfa: row.mfa_enabled,
      locked: row.locked_until !== null,
      failures: row.failed_login_count,
      name: row.full_name,
      locale: row.locale,
    },
    `${user.email} is back at its baseline`,
  ).toEqual({ active: true, role: 'lawyer', mfa: false, locked: false, failures: 0, name: user.fullName, locale: 'en' });
}

// ---------------------------------------------------------------------------------------------
// Admin > Users
// ---------------------------------------------------------------------------------------------

/** Opens Admin > Users (a full page load, so the lists are fresh) and waits for its title. */
export async function openAdminUsers(admin: Page): Promise<void> {
  await admin.goto('/admin/users');
  await expect(pageHeading(admin, tr('admin:users.title'))).toBeVisible({ timeout: CONTENT_TIMEOUT });
  await expect(admin.getByTestId('users-panel').getByTestId('user-row').first()).toBeVisible({
    timeout: CONTENT_TIMEOUT,
  });
}

/** The row of `email` in the firm users table. */
export function userRow(admin: Page, email: string): Locator {
  return admin.getByTestId('user-row').filter({ hasText: email });
}

/** Opens the actions menu of the user `fullName` (`email`) and returns the open menu. */
export async function openUserActions(admin: Page, email: string, fullName: string): Promise<Locator> {
  const row = userRow(admin, email);
  await expect(row).toHaveCount(1, { timeout: CONTENT_TIMEOUT });
  const button = row.getByRole('button', { name: tr('admin:users.actions_menu', { name: fullName }), exact: true });
  await button.click();
  await expect(button).toHaveAttribute('aria-expanded', 'true');
  const menu = admin.getByRole('menu').filter({ visible: true });
  await expect(menu).toHaveCount(1);
  return menu;
}

/** The confirmation actions of Admin > Users (`UserActionModal`, `data-action`). */
export type UserActionType = 'role' | 'deactivate' | 'activate' | 'reset_mfa' | 'revoke_sessions' | 'unlock';

/** The confirmation dialog of Admin > Users, showing `action`. */
export async function userActionDialog(admin: Page, action: UserActionType): Promise<Locator> {
  const dialog = admin.getByTestId('user-action-modal');
  await expect(dialog).toHaveAttribute('data-action', action);
  return dialog;
}

/** Clicks the dialog's confirm button for `action` and returns the API's answer to `method` `path`. */
export async function confirmUserAction(
  admin: Page,
  action: UserActionType,
  method: HttpMethod,
  path: RegExp,
): Promise<Response> {
  const dialog = await userActionDialog(admin, action);
  const [response] = await Promise.all([
    apiResponse(admin, method, path),
    dialog.getByRole('button', { name: tr(`admin:users.action.${action}.confirm`), exact: true }).click(),
  ]);
  return response;
}

/** The path of the user `id`'s admin endpoint (`/api/admin/users/{id}` or `/api/admin/users/{id}/<what>`). */
export function adminUserPath(id: string, what?: 'reset-mfa' | 'revoke-sessions' | 'unlock'): RegExp {
  return new RegExp(`^/api/admin/users/${escapeRegExp(id)}${what ? `/${what}` : ''}$`);
}

// ---------------------------------------------------------------------------------------------
// Audit log
// ---------------------------------------------------------------------------------------------

/** An entry of `GET /api/admin/audit`. */
export interface AuditEntry {
  id: string;
  created_at: string;
  action: string;
  actor: { id: string; full_name: string } | null;
  target_type: string | null;
  target_id: string | null;
  details: Record<string, unknown> | null;
}

/** Where the audit log of the admin's firm stood: the newest entry's time (`''` for none). */
export type AuditMark = string;

/** Marks the audit log of the admin's firm before the journey's actions ({@link auditSince}). */
export async function auditMark(admin: Page): Promise<AuditMark> {
  const page = await apiJson<{ items: AuditEntry[] }>(admin, '/api/admin/audit?limit=1');
  return page.items[0]?.created_at ?? '';
}

/**
 * The entries of `action` (exactly) about `targetId` written after `mark`, newest first (the API's
 * order). Both times come from the same API, so comparing them is safe.
 */
export async function auditSince(
  admin: Page,
  mark: AuditMark,
  action: string,
  targetId: string,
): Promise<AuditEntry[]> {
  const page = await apiJson<{ items: AuditEntry[] }>(
    admin,
    `/api/admin/audit?action=${encodeURIComponent(action)}&limit=200`,
  );
  const after = mark === '' ? Number.NEGATIVE_INFINITY : Date.parse(mark);
  return page.items.filter(
    (entry) => entry.action === action && entry.target_id === targetId && Date.parse(entry.created_at) > after,
  );
}

// ---------------------------------------------------------------------------------------------
// Sign-in attempts
// ---------------------------------------------------------------------------------------------

/**
 * Opens `/login`, submits `email` and `password` and returns the answer to `POST /api/auth/login`,
 * whatever its status. A refused one counts against the 20 failed sign-ins per 15 minutes and IP
 * address of the whole stack (`LOGIN_IP_LIMIT`).
 */
export async function attemptSignIn(page: Page, email: string, password: string): Promise<Response> {
  const [response] = await Promise.all([apiResponse(page, 'POST', '/api/auth/login'), submitLogin(page, email, password)]);
  return response;
}

/** The sign-in form's error box for the API error `code` (`ErrorAlert`, `data-error-code`). */
export function errorBox(scope: Page | Locator, code: string): Locator {
  return scope.locator(`[role="alert"][data-error-code="${code}"]`);
}

/**
 * The sentence `errors:alert.retry_after` with the wait of a `Retry-After` header in English, as the
 * app formats it (`waitDuration` and `formatWaitDuration` of `src/i18n/format.ts`: seconds under a
 * minute, whole minutes under 90 minutes, else hours to the half hour, always rounded up), e.g.
 * "Please try again in 30 minutes." or "Please try again in 4 hours.".
 */
export function retryAfterHint(retryAfterSeconds: number): string {
  const whole = Math.max(1, Math.ceil(retryAfterSeconds));
  const minutes = Math.ceil(whole / 60);
  const [value, unit] =
    whole < 60 ? [whole, 'second'] : minutes < 90 ? [minutes, 'minute'] : [Math.ceil(minutes / 30) / 2, 'hour'];
  const duration = new Intl.NumberFormat('en-GB', {
    style: 'unit',
    unit,
    unitDisplay: 'long',
    maximumFractionDigits: 1,
  }).format(value);
  return tr('errors:alert.retry_after', { duration });
}

/** The id of the page's current session (`GET /api/auth/sessions`, the entry marked `current`). */
export async function currentSessionId(page: Page): Promise<string> {
  const sessions = await apiJson<{ id: string; current: boolean }[]>(page, '/api/auth/sessions');
  const current = sessions.find((session) => session.current);
  if (!current) throw new Error('GET /api/auth/sessions lists no current session');
  return current.id;
}

/**
 * The page showed the signed-in app, and the server has ended its session elsewhere: its next
 * request (opening *Templates*, which nothing has loaded yet) is refused with `401`, the app says the
 * session expired and shows the sign-in page, and `GET /api/auth/me` answers `401`.
 */
export async function expectSessionEnded(page: Page): Promise<void> {
  if (await page.getByTestId('user-menu').isVisible()) {
    const refused = page.waitForResponse(
      (response) => new URL(response.url()).pathname.startsWith('/api/') && response.status() === 401,
      { timeout: CONTENT_TIMEOUT },
    );
    await mainNavigation(page).getByRole('link', { name: tr('nav.templates'), exact: true }).click();
    await refused;
  }
  await expect(notificationWith(page, tr('auth:session_expired_notice'))).toBeVisible({ timeout: CONTENT_TIMEOUT });
  await expect(page).toHaveURL(LOGIN_URL, { timeout: CONTENT_TIMEOUT });
  await expect(page.getByTestId('user-menu')).toHaveCount(0);
  expect((await api(page, '/api/auth/me')).status, 'GET /api/auth/me after the session ended').toBe(401);
}

/** The page is signed in as `email` (the user menu and `GET /api/auth/me`). */
export async function expectSignedInAs(page: Page, email: string): Promise<void> {
  await expect(page.getByTestId('user-menu')).toBeVisible({ timeout: CONTENT_TIMEOUT });
  expect((await me(page)).email).toBe(email);
}

/** Closes every page of `pages` and empties the list (each signed out first, best effort). */
export async function closePages(pages: Page[]): Promise<void> {
  for (const page of pages.splice(0)) await closePage(page);
}

// ---------------------------------------------------------------------------------------------
// Requests a page sends
// ---------------------------------------------------------------------------------------------
