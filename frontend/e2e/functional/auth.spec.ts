/**
 * Journey 07: the account switcher across tabs, including the stale tab. (Journey 01, two-step
 * sign-in, is in `mfa.spec.ts`: it needs a file of its own to keep no trace.)
 *
 * One browser, three tabs. Tab 1 (firm A admin) adds firm B's admin with "Add another account" and
 * tab 2 follows by itself. A stale tab without `BroadcastChannel` misses tab 1's switch back to firm
 * A's admin; its next request is refused with `409 account_changed` (it never gets the other
 * account's data), and it moves to the dashboard of the active account with the translated notice.
 * "Sign out of all accounts" in tab 1 ends on the sign-in page in every tab (the stale one on its
 * next request).
 *
 * Data: 07 only signs in and out.
 */
import type { Page } from '@playwright/test';
import { CONTENT_TIMEOUT, demoPassword, ensureLanguage } from '../support/app';
import { DEMO_ADMIN_EMAIL } from '../support/demo';
import { tr } from '../support/i18n';
import {
  api,
  apiJson,
  apiResponse,
  closePage,
  DASHBOARD_URL,
  errorCodeOf,
  expect,
  mainNavigation,
  me,
  newPage,
  newSignedInPage,
  notificationWith,
  openUserMenu,
  pageHeading,
  signInAs,
  test,
  trySignOut,
  type Me,
} from './support';

/** Firm A (Kovács & Társai) and firm B (Horváth Legal) admins of the demo seed (`backend/verdictum/seed/data.py`). */
const ADMIN_A_EMAIL = DEMO_ADMIN_EMAIL.hu;
const ADMIN_B_EMAIL = 'admin@horvath-legal.example';

/** The sign-in page, with or without a return path. */
const LOGIN_URL = /\/login(?:[?#]|$)/;

// ---------------------------------------------------------------------------------------------
// Helpers of this file
// ---------------------------------------------------------------------------------------------

/** The identity notice of the layout after the tab's account changed (`AppLayout`, `nav.signed_in_as`). */
function signedInAs(account: Pick<Me, 'full_name' | 'firm'>): string {
  return tr('nav.signed_in_as', { name: account.full_name, firm: account.firm.name });
}

/** The header's user menu names `account` (its name and firm). */
async function expectShows(page: Page, account: Pick<Me, 'full_name' | 'firm'>): Promise<void> {
  const menu = page.getByTestId('user-menu');
  await expect(menu).toContainText(account.full_name, { timeout: CONTENT_TIMEOUT });
  await expect(menu).toContainText(account.firm.name);
}

/** The tab shows the sign-in page, signed out of every account (no "Continue as" entries, no user menu). */
async function expectSignInPage(page: Page): Promise<void> {
  await expect(page).toHaveURL(LOGIN_URL, { timeout: CONTENT_TIMEOUT });
  await expect(pageHeading(page, tr('auth:login.title'))).toBeVisible({ timeout: CONTENT_TIMEOUT });
  await expect(page.locator('input[name="email"]')).toBeVisible();
  await expect(page.getByTestId('continue-as-item')).toHaveCount(0);
  await expect(page.getByTestId('user-menu')).toHaveCount(0);
}

// ---------------------------------------------------------------------------------------------
// 07 The switcher across two tabs, including the stale tab
// ---------------------------------------------------------------------------------------------

/** An API response the stale tab received: the user its request named (`X-Verdictum-User`) and the status. */
interface SeenResponse {
  method: string;
  path: string;
  user: string | null;
  status: number;
}

/** Opens "Add another account" in the user menu and signs in as `email`; returns the added account. */
async function addAccount(page: Page, email: string, current: Me): Promise<Me> {
  await openUserMenu(page);
  await page.getByRole('menuitem', { name: tr('nav.add_account'), exact: true }).click();
  await expect(page).toHaveURL(/\/login\/add$/, { timeout: CONTENT_TIMEOUT });
  await expect(pageHeading(page, tr('auth:login.add_title'))).toBeVisible({ timeout: CONTENT_TIMEOUT });
  await expect(page.getByText(tr('auth:login.add_subtitle', { name: current.full_name }), { exact: true })).toBeVisible();
  await page.locator('input[name="email"]').fill(email);
  await page.locator('input[name="password"]').fill(demoPassword());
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

test('07 switcher across two tabs, including the stale tab', async ({ browser }) => {
  // Firm B's admin opens in English (signInAs saves the run's language on the account if it differs),
  // so the tabs that follow it stay in English.
  await closePage(await newSignedInPage(browser, ADMIN_B_EMAIL));

  const first = await newPage(browser);
  const context = first.context();
  let completed = false;
  try {
    await signInAs(first, ADMIN_A_EMAIL);
    const accountA = await me(first);

    // Tab 2 of the same browser shows firm A's templates.
    const second = await context.newPage();
    await second.goto('/templates');
    await expect(pageHeading(second, tr('templates:title'))).toBeVisible({ timeout: CONTENT_TIMEOUT });
    await expectShows(second, accountA);

    const accountB = await test.step('tab 1 adds firm B admin; tab 2 follows without a reload', async () => {
      const added = await addAccount(first, ADMIN_B_EMAIL, accountA);
      // Tab 2 learns of it through BroadcastChannel and leaves the page of the previous account (the
      // notice first: it closes after a few seconds).
      await expect(notificationWith(second, signedInAs(added))).toBeVisible({ timeout: CONTENT_TIMEOUT });
      expect(added.email).toBe(ADMIN_B_EMAIL);
      expect(added.firm.id, 'the second account belongs to another firm').not.toBe(accountA.firm.id);
      await expectShows(first, added);
      await ensureLanguage(first, 'en');
      await expectShows(second, added);
      await expect(second).toHaveURL(DASHBOARD_URL);
      await expect(pageHeading(second, tr('dashboard.title'))).toBeVisible();
      return added;
    });

    // The stale tab: same browser, no BroadcastChannel, so it hears of no account change.
    const stale = await context.newPage();
    await stale.addInitScript(() => {
      Object.defineProperty(window, 'BroadcastChannel', { value: undefined, configurable: true, writable: true });
    });
    await stale.goto('/');
    await expect(pageHeading(stale, tr('dashboard.title'))).toBeVisible({ timeout: CONTENT_TIMEOUT });
    await expectShows(stale, accountB);
    expect(await stale.evaluate(() => typeof window.BroadcastChannel), 'BroadcastChannel is off in the stale tab').toBe(
      'undefined',
    );
    // The dashboard's own requests (dependent ones included) are answered before the recording starts:
    // one still open at the switch would be answered under the other account and read as catching up.
    await stale.waitForLoadState('networkidle');
    const seen: SeenResponse[] = [];
    let recording = false;
    stale.on('response', (response) => {
      const url = new URL(response.url());
      if (!recording || !url.pathname.startsWith('/api/')) return;
      seen.push({
        method: response.request().method(),
        path: url.pathname,
        user: response.request().headers()['x-verdictum-user'] ?? null,
        status: response.status(),
      });
    });

    await test.step('tab 1 switches back to firm A admin; tab 2 follows, the stale tab does not', async () => {
      recording = true;
      await openUserMenu(first);
      const item = first.getByTestId('switch-account-item').filter({ hasText: accountA.email });
      await expect(item).toHaveCount(1);
      await expect(item).toContainText(accountA.firm.name);
      const [switched] = await Promise.all([apiResponse(first, 'POST', '/api/auth/accounts/switch'), item.click()]);
      expect(switched.status(), 'POST /api/auth/accounts/switch').toBe(200);
      await expect(notificationWith(first, signedInAs(accountA))).toBeVisible({ timeout: CONTENT_TIMEOUT });
      await expectShows(first, accountA);
      await expect(notificationWith(second, signedInAs(accountA))).toBeVisible({ timeout: CONTENT_TIMEOUT });
      await expectShows(second, accountA);
      // Tab 2 has the message; the stale tab still shows firm B admin and has asked nothing.
      await expectShows(stale, accountB);
      expect(seen, 'the stale tab caught up on its own').toEqual([]);
    });

    await test.step('the stale tab acts: 409 account_changed, then it shows the active account', async () => {
      const [refused] = await Promise.all([
        apiResponse(stale, 'GET', '/api/templates'),
        mainNavigation(stale).getByRole('link', { name: tr('nav.templates'), exact: true }).click(),
      ]);
      expect(refused.status(), 'GET /api/templates from the stale tab').toBe(409);
      expect(await errorCodeOf(refused)).toBe('account_changed');
      expect(refused.request().headers()['x-verdictum-user'], 'the request named the account the tab showed').toBe(
        accountB.id,
      );
      await expect(notificationWith(stale, signedInAs(accountA))).toBeVisible({ timeout: CONTENT_TIMEOUT });
      await expectShows(stale, accountA);
      await expect(stale).toHaveURL(DASHBOARD_URL);
      await expect(pageHeading(stale, tr('dashboard.title'))).toBeVisible();
      expect((await me(stale)).id).toBe(accountA.id);
      // No request that named firm B admin was answered after the switch (no data of the active account
      // under the other account's name), and every answered one named the active account.
      expect(seen.some((entry) => entry.user === accountB.id && entry.status === 409)).toBe(true);
      expect(seen.filter((entry) => entry.user === accountB.id && entry.status < 400)).toEqual([]);
      expect(seen.filter((entry) => entry.status < 300 && entry.user !== null && entry.user !== accountA.id)).toEqual(
        [],
      );
    });

    await test.step('"Sign out of all accounts" ends on the sign-in page in every tab', async () => {
      await openUserMenu(first);
      const [loggedOut] = await Promise.all([
        apiResponse(first, 'POST', '/api/auth/logout-all'),
        first.getByRole('menuitem', { name: tr('nav.logout_all'), exact: true }).click(),
      ]);
      expect(loggedOut.status(), 'POST /api/auth/logout-all').toBe(204);
      await expect(notificationWith(first, tr('auth:logged_out_all'))).toBeVisible({ timeout: CONTENT_TIMEOUT });
      await expectSignInPage(first);
      // Tab 2 follows through BroadcastChannel.
      await expectSignInPage(second);
      // The stale tab learns it on its next request: the session is gone (401).
      const [expired] = await Promise.all([
        apiResponse(stale, 'GET', '/api/cases'),
        mainNavigation(stale).getByRole('link', { name: tr('nav.cases'), exact: true }).click(),
      ]);
      expect(expired.status(), 'GET /api/cases from the stale tab after signing out').toBe(401);
      await expect(notificationWith(stale, tr('auth:session_expired_notice'))).toBeVisible({ timeout: CONTENT_TIMEOUT });
      await expectSignInPage(stale);
      const accounts = await apiJson<{ accounts: unknown[] }>(stale, '/api/auth/accounts');
      expect(accounts.accounts, 'accounts still signed in to the browser').toHaveLength(0);
    });
    completed = true;
  } finally {
    if (!completed) {
      // Best effort: end both accounts of this browser (idempotent), then close every tab.
      try {
        if (!first.isClosed() && /^https?:/.test(first.url())) {
          await api(first, '/api/auth/logout-all', { method: 'POST' });
        }
      } catch {
        await trySignOut(first);
      }
    }
    await context.close();
  }
});
