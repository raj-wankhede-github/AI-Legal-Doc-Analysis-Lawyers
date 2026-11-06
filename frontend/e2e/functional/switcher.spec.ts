/**
 * Journey 18: the account switcher's limit and the way back to a background account. (Journey 07 in
 * `auth.spec.ts` covers two accounts across tabs.)
 *
 * One browser signs in to firm A's lawyer and assistant; adding firm A's lawyer with two-step
 * verification and cancelling the second step hands the browser back to the assistant. With firm A's
 * admin as the third account, *Add another account* is disabled with the limit named, and a fourth sign-in on the add-account page is refused
 * with `409 account_limit_reached` before any password check (it counts as no failed sign-in).
 * *Sign out* ends the active account and hands the browser to the next one, with the notice naming
 * both. When the active account's session ends elsewhere (ended from another browser of the same
 * user), the browser's next request is refused, and the sign-in page offers *Continue as* the account
 * still signed in: one click and no password. *Sign out of all accounts* then ends every account.
 *
 * Data: sign-ins of seeded accounts only (the public demo password), so this file keeps the default
 * trace; one session of firm A's assistant is ended from another browser.
 */
import type { Page } from '@playwright/test';
import { CONTENT_TIMEOUT, demoPassword, ensureLanguage } from '../support/app';
import { DEMO_ADMIN_EMAIL } from '../support/demo';
import { tr } from '../support/i18n';
import {
  addAccount,
  api,
  apiJson,
  apiResponse,
  closePage,
  countRequests,
  DASHBOARD_URL,
  errorCodeOf,
  expectShows,
  me,
  MFA_URL,
  newPage,
  newSignedInPage,
  notificationWith,
  openUserMenu,
  pageHeading,
  signInAs,
  trySignOut,
} from './support';
import {
  ADMIN_B_EMAIL,
  currentSessionId,
  errorBox,
  expect,
  expectSessionEnded,
  LOGIN_URL,
  test,
} from './support-g1';

/** Firm A (Kovács & Társai) accounts of the demo seed (`backend/verdictum/seed/data.py`). */
const ADMIN_A_EMAIL = DEMO_ADMIN_EMAIL.hu;
const LAWYER_A_EMAIL = 'lawyer@kovacs-tarsai.example';
const ASSISTANT_A_EMAIL = 'assistant@kovacs-tarsai.example';
const MFA_LAWYER_A_EMAIL = 'toth.marton@kovacs-tarsai.example';

/** Accounts one browser may hold at once (`MAX_ACCOUNTS_PER_BROWSER` of `security/accounts.py`). */
const MAX_ACCOUNTS = 3;

/** `GET /api/auth/accounts`. */
interface BrowserAccounts {
  accounts: { email: string; active: boolean; full_name: string }[];
  max_accounts: number;
}

/** The e-mail addresses of the browser's accounts, the active one first. */
async function browserAccounts(page: Page): Promise<string[]> {
  return (await apiJson<BrowserAccounts>(page, '/api/auth/accounts')).accounts.map((account) => account.email);
}

test('18 continue as and the three-account limit', async ({ browser }) => {
  const page = await newPage(browser);
  const context = page.context();
  let completed = false;
  try {
    await signInAs(page, LAWYER_A_EMAIL);
    const lawyer = await me(page);
    const assistant = await addAccount(page, ASSISTANT_A_EMAIL, lawyer);
    await ensureLanguage(page, 'en');

    await test.step('an added account whose second step is cancelled hands the browser back', async () => {
      // Firm A's lawyer with two-step verification, whose key nobody knows (the seed discards it).
      await openUserMenu(page);
      await page.getByRole('menuitem', { name: tr('nav.add_account'), exact: true }).click();
      await expect(pageHeading(page, tr('auth:login.add_title'))).toBeVisible({ timeout: CONTENT_TIMEOUT });
      await page.locator('input[name="email"]').fill(MFA_LAWYER_A_EMAIL);
      await page.locator('input[name="password"]').fill(demoPassword());
      const [login] = await Promise.all([
        apiResponse(page, 'POST', '/api/auth/login'),
        page.locator('form button[type="submit"]').click(),
      ]);
      expect(login.status(), 'adding an account with two-step verification').toBe(200);
      expect(((await login.json()) as { mfa_required?: boolean }).mfa_required).toBe(true);
      await expect(page).toHaveURL(MFA_URL, { timeout: CONTENT_TIMEOUT });
      const [loggedOut] = await Promise.all([
        apiResponse(page, 'POST', '/api/auth/logout'),
        page.getByRole('button', { name: tr('auth:mfa.cancel'), exact: true }).click(),
      ]);
      expect(loggedOut.status(), 'cancelling the second step').toBe(204);
      await expect(page).toHaveURL(DASHBOARD_URL, { timeout: CONTENT_TIMEOUT });
      await expectShows(page, assistant);
      expect(await browserAccounts(page)).toEqual([ASSISTANT_A_EMAIL, LAWYER_A_EMAIL]);
    });

    const adminA = await addAccount(page, ADMIN_A_EMAIL, assistant);
    await ensureLanguage(page, 'en');
    await expectShows(page, adminA);

    await test.step(`with ${MAX_ACCOUNTS} accounts "Add another account" is disabled`, async () => {
      const listed = await apiJson<BrowserAccounts>(page, '/api/auth/accounts');
      expect(listed.max_accounts).toBe(MAX_ACCOUNTS);
      expect(listed.accounts.map((account) => account.email)).toEqual([ADMIN_A_EMAIL, ASSISTANT_A_EMAIL, LAWYER_A_EMAIL]);
      await openUserMenu(page);
      const disabled = page.getByTestId('add-account-disabled');
      await expect(disabled).toBeVisible();
      await expect(disabled).toBeDisabled();
      await expect(disabled).toContainText(tr('nav.add_account'));
      await expect(disabled).toContainText(tr('nav.add_account_limit', { max: MAX_ACCOUNTS }));
      await expect(page.getByRole('menuitem', { name: tr('nav.add_account'), exact: true })).toHaveCount(0);
      // The two other accounts to switch to, and "Sign out of all accounts".
      await expect(page.getByTestId('switch-account-item')).toHaveCount(MAX_ACCOUNTS - 1);
      await expect(page.getByRole('menuitem', { name: tr('nav.logout_all'), exact: true })).toBeVisible();
      await page.keyboard.press('Escape');
    });

    await test.step('a fourth sign-in is refused with 409 account_limit_reached', async () => {
      // The add-account page itself is still reachable by its address; the server refuses the sign-in.
      await page.goto('/login/add');
      await expect(pageHeading(page, tr('auth:login.add_title'))).toBeVisible({ timeout: CONTENT_TIMEOUT });
      await page.locator('input[name="email"]').fill(ADMIN_B_EMAIL);
      await page.locator('input[name="password"]').fill(demoPassword());
      const [refused] = await Promise.all([
        apiResponse(page, 'POST', '/api/auth/login'),
        page.locator('form button[type="submit"]').click(),
      ]);
      expect(refused.status(), 'a fourth account').toBe(409);
      expect(await errorCodeOf(refused)).toBe('account_limit_reached');
      await expect(errorBox(page, 'account_limit_reached')).toContainText(
        tr('errors:account_limit_reached', { max: MAX_ACCOUNTS }),
      );
      expect((await me(page)).email, 'the active account after the refusal').toBe(ADMIN_A_EMAIL);
      expect(await browserAccounts(page)).toHaveLength(MAX_ACCOUNTS);
      await page.getByRole('link', { name: tr('auth:login.add_cancel'), exact: true }).click();
      await expect(page).toHaveURL(DASHBOARD_URL, { timeout: CONTENT_TIMEOUT });
      await expectShows(page, adminA);
    });

    await test.step('Sign out ends the active account and hands over to the next one', async () => {
      await openUserMenu(page);
      const [loggedOut] = await Promise.all([
        apiResponse(page, 'POST', '/api/auth/logout'),
        page.getByRole('menuitem', { name: tr('nav.logout'), exact: true }).click(),
      ]);
      expect(loggedOut.status(), 'POST /api/auth/logout').toBe(204);
      await expect(
        notificationWith(page, tr('auth:logged_out_switched', { previous: adminA.full_name, next: assistant.full_name })),
      ).toBeVisible({ timeout: CONTENT_TIMEOUT });
      await expectShows(page, assistant);
      await expect(page).toHaveURL(DASHBOARD_URL);
      expect(await browserAccounts(page)).toEqual([ASSISTANT_A_EMAIL, LAWYER_A_EMAIL]);
    });

    await test.step('the active account ends elsewhere: the sign-in page offers "Continue as"', async () => {
      // Another browser of the assistant ends this browser's session (as its sessions list would).
      const sessionId = await currentSessionId(page);
      const elsewhere = await newSignedInPage(browser, ASSISTANT_A_EMAIL);
      try {
        const ended = await api(elsewhere, `/api/auth/sessions/${sessionId}`, { method: 'DELETE' });
        expect(ended.status, "ending the browser's session from another browser").toBe(204);
      } finally {
        await closePage(elsewhere);
      }
      await expectSessionEnded(page);
      const group = page.getByRole('group', { name: tr('auth:login.continue_as'), exact: true });
      await expect(group).toBeVisible({ timeout: CONTENT_TIMEOUT });
      const items = group.getByTestId('continue-as-item');
      await expect(items).toHaveCount(1);
      await expect(items).toContainText(lawyer.full_name);
      await expect(items).toContainText(lawyer.firm.name);
      await expect(page.getByText(tr('auth:login.other_account'), { exact: true })).toBeVisible();
      // One click, no password.
      const logins = countRequests(page, 'POST', '/api/auth/login');
      const [switched] = await Promise.all([apiResponse(page, 'POST', '/api/auth/accounts/switch'), items.click()]);
      expect(switched.status(), 'POST /api/auth/accounts/switch').toBe(200);
      await expect(page).toHaveURL(DASHBOARD_URL, { timeout: CONTENT_TIMEOUT });
      await expectShows(page, lawyer);
      expect((await me(page)).id).toBe(lawyer.id);
      expect(logins.count(), 'sign-ins sent for "Continue as"').toBe(0);
      expect(await browserAccounts(page)).toEqual([LAWYER_A_EMAIL]);
    });

    await test.step('"Sign out of all accounts" ends every account of the browser', async () => {
      // Below the limit again, so another account can be added.
      const added = await addAccount(page, ADMIN_A_EMAIL, lawyer);
      await ensureLanguage(page, 'en');
      expect(added.email).toBe(ADMIN_A_EMAIL);
      await openUserMenu(page);
      const [loggedOut] = await Promise.all([
        apiResponse(page, 'POST', '/api/auth/logout-all'),
        page.getByRole('menuitem', { name: tr('nav.logout_all'), exact: true }).click(),
      ]);
      expect(loggedOut.status(), 'POST /api/auth/logout-all').toBe(204);
      await expect(notificationWith(page, tr('auth:logged_out_all'))).toBeVisible({ timeout: CONTENT_TIMEOUT });
      await expect(page).toHaveURL(LOGIN_URL, { timeout: CONTENT_TIMEOUT });
      await expect(pageHeading(page, tr('auth:login.title'))).toBeVisible({ timeout: CONTENT_TIMEOUT });
      await expect(page.getByTestId('continue-as-item')).toHaveCount(0);
      expect(await browserAccounts(page)).toEqual([]);
    });
    completed = true;
  } finally {
    if (!completed) {
      // Best effort: end every account of this browser (idempotent).
      try {
        if (!page.isClosed() && /^https?:/.test(page.url())) await api(page, '/api/auth/logout-all', { method: 'POST' });
      } catch {
        await trySignOut(page);
      }
    }
    await context.close();
  }
});
