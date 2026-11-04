/**
 * Journeys 09 and 10: what a firm role may see, and the UI language saved on the account.
 *
 * - 09: firm A's lawyer has no Administration section in the navigation, gets the "access denied"
 *   page for an admin URL opened directly (the app never asks the admin API for it), and the API
 *   refuses the admin endpoints with 403 `forbidden`, a forced write included.
 * - 10: firm A's assistant picks Magyar in the header dropdown: navigation, page title, browser tab
 *   title and `<html lang>` switch to Hungarian, stay Hungarian after a reload (the language is
 *   saved on the account, not only on the device), and switch back to English. Should the journey
 *   stop before, the file's `afterEach` sets the account's language back to English in a browser of
 *   its own (`deferCleanup`), also after a timeout or a first Ctrl+C.
 *
 * Data: 09 changes nothing (the forced write is refused); 10 changes the assistant's UI language and
 * restores it. Both sign out at the end.
 */
import type { Page, Response } from '@playwright/test';
import { CONTENT_TIMEOUT, ensureLanguage, openLanguageMenu } from '../support/app';
import { escapeRegExp, tr, type Language } from '../support/i18n';
import {
  api,
  deferCleanup,
  documentTitle,
  expect,
  mainNavigation,
  me,
  pageHeading,
  runDeferredCleanups,
  settleCleanup,
  signInAs,
  test,
  trySignOut,
  uniqueName,
} from './support';

/** Firm A (Kovács & Társai) accounts of the demo seed (`backend/verdictum/seed/data.py`). */
const LAWYER_EMAIL = 'lawyer@kovacs-tarsai.example';
const ASSISTANT_EMAIL = 'assistant@kovacs-tarsai.example';

/** The links every signed-in firm user has in the main navigation. */
const COMMON_NAV_KEYS = ['nav.dashboard', 'nav.cases', 'nav.templates'] as const;

/** The administration pages and their navigation labels (`AppLayout`, `router.tsx`). */
const ADMIN_NAV_KEYS = ['nav.admin_users', 'nav.admin_usage', 'nav.admin_audit', 'nav.admin_jobs', 'nav.admin_settings'];

test('09 admin-only page refused to a lawyer', async ({ page }) => {
  await signInAs(page, LAWYER_EMAIL);
  try {
    expect((await me(page)).role, 'the seed account is not a lawyer').toBe('lawyer');

    // The navigation shows the lawyer's pages and no Administration section.
    const navigation = mainNavigation(page);
    for (const key of COMMON_NAV_KEYS) {
      await expect(navigation.getByRole('link', { name: tr(key), exact: true })).toBeVisible();
    }
    await expect(navigation.getByText(tr('nav.admin'), { exact: true })).toHaveCount(0);
    for (const key of ADMIN_NAV_KEYS) {
      await expect(navigation.getByRole('link', { name: tr(key), exact: true })).toHaveCount(0);
    }
    await expect(navigation.locator('a[href^="/admin"]')).toHaveCount(0);

    // Opened directly, an admin URL shows the "access denied" page in place of the user list (no
    // redirect), and the app does not even ask the admin API.
    const adminRequests: string[] = [];
    page.on('request', (request) => {
      const path = new URL(request.url()).pathname;
      if (path.startsWith('/api/admin/')) adminRequests.push(`${request.method()} ${path}`);
    });
    await page.goto('/admin/users');
    await expect(pageHeading(page, tr('error_pages.forbidden_title'))).toBeVisible({ timeout: CONTENT_TIMEOUT });
    await expect(page.getByText(tr('error_pages.forbidden_text'), { exact: true })).toBeVisible();
    await expect(page.getByText('403', { exact: true })).toBeVisible();
    await expect(page).toHaveTitle(documentTitle(tr('error_pages.forbidden_title')));
    await expect(page).toHaveURL(/\/admin\/users$/);
    await expect(pageHeading(page, tr('admin:users.title'))).toHaveCount(0);
    await expect(mainNavigation(page).getByText(tr('nav.admin'), { exact: true })).toHaveCount(0);
    expect(adminRequests, 'the access-denied page called the admin API').toEqual([]);

    // The API refuses the lawyer as well: reading the user list ...
    const users = await api(page, '/api/admin/users');
    expect(users.status, 'GET /api/admin/users as a lawyer').toBe(403);
    expect(users.code).toBe('forbidden');
    // ... and a write the UI never offers a lawyer. `forbidden`, not `csrf_failed`: the request passed
    // the CSRF check and was refused for the role.
    const invitation = await api(page, '/api/admin/invitations', {
      method: 'POST',
      json: { email: `${uniqueName('e2e-refused')}@kovacs-tarsai.example`, role: 'lawyer' },
    });
    expect(invitation.status, 'POST /api/admin/invitations as a lawyer').toBe(403);
    expect(invitation.code).toBe('forbidden');

    // The way out of the access-denied page.
    await page.getByRole('link', { name: tr('error_pages.go_home'), exact: true }).click();
    await expect(pageHeading(page, tr('dashboard.title'))).toBeVisible({ timeout: CONTENT_TIMEOUT });
    await expect(page).toHaveURL(/\/$/);
  } finally {
    await trySignOut(page);
  }
});

/** The dashboard is shown in `language`: `<html lang>`, navigation, page title, tab title, the dropdown's label. */
async function expectDashboardIn(page: Page, language: Language): Promise<void> {
  await expect(page.locator('html')).toHaveAttribute('lang', language, { timeout: CONTENT_TIMEOUT });
  const title = tr('dashboard.title', {}, language);
  await expect(pageHeading(page, title)).toBeVisible({ timeout: CONTENT_TIMEOUT });
  await expect(page).toHaveTitle(documentTitle(title, language));
  const navigation = mainNavigation(page, language);
  for (const key of COMMON_NAV_KEYS) {
    await expect(navigation.getByRole('link', { name: tr(key, {}, language), exact: true })).toBeVisible();
  }
  await expect(
    page
      .getByTestId('language-switch')
      .and(page.getByRole('combobox', { name: tr('nav.language', {}, language), exact: true })),
  ).toBeVisible();
}

/** Key of the deferred language restore (`deferCleanup`). */
const RESTORE_ASSISTANT_LANGUAGE = '10 assistant language';

/** Sets the signed-in account's UI language back to English through the API; throws when that fails. */
async function restoreEnglish(page: Page): Promise<void> {
  if ((await me(page)).locale === 'en') return;
  const restored = await api(page, '/api/auth/me', { method: 'PATCH', json: { locale: 'en' } });
  if (restored.status !== 200) throw new Error(`PATCH /api/auth/me answered HTTP ${restored.status}`);
  const after = (await me(page)).locale;
  if (after !== 'en') throw new Error(`the UI language reads back as ${after}`);
}

// Every test of this file: a failed, timed-out or interrupted journey 10 still gets the assistant's
// language back (see `deferCleanup`); for 09 there is nothing to do.
test.afterEach(({ browser }) => runDeferredCleanups(browser));

test('10 language switch', async ({ page }) => {
  // Signs in in English (and resets the account to English should an earlier run have left it otherwise).
  await signInAs(page, ASSISTANT_EMAIL);
  try {
    await expectDashboardIn(page, 'en');

    // Pick "Magyar" in the header dropdown: the UI switches and the choice is saved on the account.
    deferCleanup(
      RESTORE_ASSISTANT_LANGUAGE,
      ASSISTANT_EMAIL,
      `the UI language of ${ASSISTANT_EMAIL} back to English`,
      restoreEnglish,
    );
    const { listbox } = await openLanguageMenu(page);
    const hungarian = listbox.getByRole('option', { name: new RegExp(`^${escapeRegExp(tr('languages.hu'))}`) });
    const [saved] = await Promise.all([
      page.waitForResponse(
        (response: Response) =>
          response.request().method() === 'PATCH' && new URL(response.url()).pathname === '/api/auth/me',
      ),
      hungarian.click(),
    ]);
    expect(saved.status(), 'saving the UI language on the account').toBe(200);
    await expect(listbox).toHaveCount(0);
    await expectDashboardIn(page, 'hu');
    expect((await me(page)).locale).toBe('hu');

    // Reload with the device's remembered language set back to English: the account's language wins.
    await page.evaluate(() => window.localStorage.setItem('verdictum.lang', 'en'));
    await page.reload();
    await expectDashboardIn(page, 'hu');

    // Back to English with the same dropdown (now labelled in Hungarian).
    await ensureLanguage(page, 'en');
    await expectDashboardIn(page, 'en');
    expect((await me(page)).locale).toBe('en');
    settleCleanup(RESTORE_ASSISTANT_LANGUAGE);
  } finally {
    await trySignOut(page);
  }
});
