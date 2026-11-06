/**
 * Journeys 45 and 46: the application at phone width, each at every size of `PHONE_SIZES` (390 × 844 and
 * the small 360 × 740 CSS pixels; the test title ends with the size), with touch and a mobile viewport where
 * the browser supports one (Firefox has no `isMobile`).
 *
 * - 45 (firm A's admin): the header keeps the burger, the logo, the language (as its code) and the
 *   avatar; the demo badge and the colour scheme switch move into the navigation drawer. The drawer is
 *   off screen until the burger opens it, offers the navigation (Administration included), the account
 *   section (name and firm, *Add another account*, *Account security*, the colour scheme, *Sign out*; no
 *   *Sign out of all accounts* with a single account) and closes when a page is chosen. The colour
 *   scheme switch works from the drawer. The user menu opens from the avatar and fits the screen. None
 *   of the main pages (dashboard, cases, the sample case's tabs, the document viewer, a draft, the
 *   templates and a template, account security and the five administration pages) scrolls sideways.
 * - 46 (firm A's lawyer, then firm B's admin as a second account): the sample case's tabs are reachable,
 *   the documents search works, and the document viewer replaces its page list (hidden at this width)
 *   with a page select and the previous/next buttons. The drawer's account entries: *Add another
 *   account* signs in firm B's admin, the drawer then lists the lawyer under *Switch account* (never the
 *   active account) and offers *Sign out of all accounts*; switching back from the drawer makes the
 *   lawyer active again, and *Sign out of all accounts* ends both sessions (the API has none left).
 *
 * Data: nothing changes but sessions (signed in and out) and the device's colour scheme, which lives in
 * the test's own browser context. No AI request, no upload, no failed sign-in.
 */
import type { Locator, Page } from '@playwright/test';
import { CONTENT_TIMEOUT, demoPassword } from '../support/app';
import { caseDocuments, DEMO_ADMIN_EMAIL, revisedDraftId, SAMPLE_CASE_REFERENCE, sampleCaseId } from '../support/demo';
import { escapeRegExp, tr } from '../support/i18n';
import {
  api,
  apiJson,
  apiResponse,
  expect,
  mainNavigation,
  me,
  type Me,
  notificationWith,
  openCase,
  pageHeading,
  signedInAs,
  signInAs,
  test,
  trySignOut,
} from './support';
import { expectNoHorizontalScroll, openInApp } from './support-g4';

/**
 * The phone screens each journey runs on, in CSS pixels: a common 6.1-inch phone and a small one (the
 * product owner's answer of 2026-11-05, "14b"). Each size runs both journeys; add or remove a size here.
 */
const PHONE_SIZES: readonly { width: number; height: number }[] = [
  { width: 390, height: 844 },
  { width: 360, height: 740 },
];

test.use({
  hasTouch: true,
  // Firefox has no mobile viewport emulation (Playwright refuses `isMobile` there): it runs at the same size.
  isMobile: async ({ browserName }, provide) => provide(browserName !== 'firefox'),
});

/** The size in a test title: `390 × 844`. */
function sizeName(size: { width: number; height: number }): string {
  return `${size.width} × ${size.height}`;
}

const ADMIN_EMAIL = DEMO_ADMIN_EMAIL.hu;
const LAWYER_EMAIL = 'lawyer@kovacs-tarsai.example';
const FIRM_B_ADMIN = 'admin@horvath-legal.example';

/** The contract of the sample case: a text PDF with four pages (`samples/manifest.json`). */
const CONTRACT_FILE = '01_vallalkozasi_szerzodes.pdf';
const CONTRACT_PAGES = 4;

/** The burger that opens and closes the navigation drawer. */
function burger(page: Page): Locator {
  return page.getByRole('button', { name: tr('nav.toggle_navigation'), exact: true });
}

/** The drawer's account section (phone width only). */
function drawerAccount(page: Page): Locator {
  return page.getByRole('group', { name: tr('nav.account'), exact: true });
}

/** Opens the navigation drawer with the burger and waits until it is on screen. */
async function openDrawer(page: Page): Promise<Locator> {
  const navigation = mainNavigation(page);
  await expect(navigation).not.toBeInViewport();
  await burger(page).tap();
  await expect(navigation).toBeInViewport({ timeout: CONTENT_TIMEOUT });
  return navigation;
}

/** Waits until the drawer is off screen again. */
async function expectDrawerClosed(page: Page): Promise<void> {
  await expect(mainNavigation(page)).not.toBeInViewport({ timeout: CONTENT_TIMEOUT });
}

/** A drawer entry that is a button (the colour scheme, the sign-outs, an account to switch to). */
function drawerButton(page: Page, name: string): Locator {
  return drawerAccount(page).getByRole('button', { name, exact: true });
}

/** Shows `path` (inside the app), waits for `heading` and asserts that the page does not scroll sideways. */
async function expectFits(page: Page, path: string, heading: string | RegExp, what: string): Promise<void> {
  await openInApp(page, path);
  await expect(pageHeading(page, heading)).toBeVisible({ timeout: CONTENT_TIMEOUT });
  await expect(page.locator('[aria-busy="true"]')).toHaveCount(0, { timeout: CONTENT_TIMEOUT });
  await expectNoHorizontalScroll(page, what);
}

// ---------------------------------------------------------------------------------------------
// 45 Navigation drawer, user menu and the main pages at phone width
// ---------------------------------------------------------------------------------------------

/** Journey 45 at `size`. */
async function phoneNavigation(page: Page, size: { width: number; height: number }): Promise<void> {
  await signInAs(page, ADMIN_EMAIL);
  try {
    const account = await me(page);

    await test.step('the header at phone width', async () => {
      await expect(pageHeading(page, tr('dashboard.title'))).toBeVisible({ timeout: CONTENT_TIMEOUT });
      await expect(burger(page)).toBeVisible();
      await expect(page.getByTestId('language-switch')).toHaveValue('EN');
      await expect(page.getByTestId('user-menu')).toBeVisible();
      // The name and firm stay in the menu; the badge and the colour switch moved into the drawer.
      await expect(page.getByTestId('user-menu').getByText(account.full_name, { exact: true })).toBeHidden();
      await expect(page.getByTestId('demo-badge')).toBeHidden();
      await expect(page.getByTestId('header-color-scheme')).toBeHidden();
      await expectNoHorizontalScroll(page, 'the dashboard');
    });

    await test.step('the drawer: navigation and the account section', async () => {
      const navigation = await openDrawer(page);
      for (const key of ['nav.dashboard', 'nav.cases', 'nav.templates', 'nav.admin_users', 'nav.admin_usage',
        'nav.admin_audit', 'nav.admin_jobs', 'nav.admin_settings'] as const) {
        await expect(navigation.getByRole('link', { name: tr(key), exact: true })).toBeVisible();
      }
      const section = drawerAccount(page);
      await expect(section).toBeVisible();
      await expect(section).toContainText(`${account.full_name} · ${account.firm.name}`);
      await expect(section.getByRole('link', { name: tr('nav.add_account'), exact: true })).toBeVisible();
      await expect(section.getByRole('link', { name: tr('nav.account_security'), exact: true })).toBeVisible();
      await expect(drawerButton(page, tr('nav.dark_mode'))).toBeVisible();
      await expect(drawerButton(page, tr('nav.logout'))).toBeVisible();
      // One account only: nothing to switch to, no "Sign out of all accounts".
      await expect(page.getByTestId('drawer-switch-account-item')).toHaveCount(0);
      await expect(drawerButton(page, tr('nav.logout_all'))).toHaveCount(0);
      const meta = await apiJson<{ demo_mode: boolean }>(page, '/api/meta');
      await expect(page.getByTestId('drawer-demo-mode')).toHaveCount(meta.demo_mode ? 1 : 0);

      // The colour scheme from the drawer (this browser only).
      await drawerButton(page, tr('nav.dark_mode')).tap();
      await expect(page.locator('html')).toHaveAttribute('data-mantine-color-scheme', 'dark');
      await drawerButton(page, tr('nav.light_mode')).tap();
      await expect(page.locator('html')).toHaveAttribute('data-mantine-color-scheme', 'light');

      // Choosing a page closes the drawer.
      await navigation.getByRole('link', { name: tr('nav.cases'), exact: true }).tap();
      await expect(page).toHaveURL(/\/cases$/);
      await expect(pageHeading(page, tr('cases:title'))).toBeVisible({ timeout: CONTENT_TIMEOUT });
      await expectDrawerClosed(page);
      await expectNoHorizontalScroll(page, 'the cases list');
    });

    await test.step('the user menu from the avatar fits the screen', async () => {
      const button = page.getByTestId('user-menu');
      await button.tap();
      await expect(button).toHaveAttribute('aria-expanded', 'true');
      const menu = page.getByRole('menu');
      await expect(menu).toBeVisible();
      await expect(menu).toContainText(account.email);
      await expect(menu.getByRole('menuitem', { name: tr('nav.account_security'), exact: true })).toBeVisible();
      await expect(menu.getByRole('menuitem', { name: tr('nav.logout'), exact: true })).toBeVisible();
      const box = await menu.boundingBox();
      expect(box, 'the user menu is laid out').not.toBeNull();
      expect(box!.x, 'the menu starts on screen').toBeGreaterThanOrEqual(0);
      expect(box!.x + box!.width, 'the menu ends on screen').toBeLessThanOrEqual(size.width);
      await page.keyboard.press('Escape');
      await expect(menu).toHaveCount(0);
    });

    await test.step('the main pages do not scroll sideways', async () => {
      const caseId = await sampleCaseId(page);
      const contract = (await caseDocuments(page, caseId)).find((document) => document.filename === CONTRACT_FILE);
      if (!contract) throw new Error(`${CONTRACT_FILE} is not a document of the sample case`);
      const draftId = await revisedDraftId(page, caseId);
      const sample = await openCase(page, SAMPLE_CASE_REFERENCE);
      await expectNoHorizontalScroll(page, 'the case overview');
      for (const tab of ['documents', 'analysis', 'qa', 'drafts', 'members'] as const) {
        await expectFits(page, `/cases/${caseId}/${tab}`, sample.title, `the case tab ${tab}`);
      }
      await expectFits(page, `/cases/${caseId}/documents/${contract.id}`, CONTRACT_FILE, 'the document viewer');
      await openInApp(page, `/cases/${caseId}/drafts/${draftId}`);
      await expect(page.getByTestId('draft-section').first()).toBeVisible({ timeout: CONTENT_TIMEOUT });
      await expectNoHorizontalScroll(page, 'the draft editor');
      await expectFits(page, '/templates', tr('templates:title'), 'the templates list');
      const templates = await apiJson<{ id: string; name: string }[]>(page, '/api/templates');
      const template = templates[0];
      if (!template) throw new Error('Firm A has no template');
      await expectFits(page, `/templates/${template.id}`, template.name, 'a template');
      await expectFits(page, '/account/security', tr('account:security.title'), 'account security');
      for (const [path, key] of [
        ['/admin/users', 'admin:users.title'],
        ['/admin/usage', 'admin:usage.title'],
        ['/admin/audit', 'admin:audit.title'],
        ['/admin/jobs', 'admin:jobs.title'],
        ['/admin/settings', 'admin:settings.title'],
      ] as const) {
        await expectFits(page, path, tr(key), path);
      }
    });
  } finally {
    await trySignOut(page);
  }
}

// ---------------------------------------------------------------------------------------------
// 46 A case and the document viewer; the drawer's account entries
// ---------------------------------------------------------------------------------------------

/** Journey 46 (the same at every size). */
async function phoneCase(page: Page): Promise<void> {
  await signInAs(page, LAWYER_EMAIL);
  let signedOutAll = false;
  try {
    const lawyer = await me(page);
    await openCase(page, SAMPLE_CASE_REFERENCE, 'documents');

    await test.step('the case tabs and the documents search', async () => {
      // The tab list scrolls inside itself; every tab is reachable.
      for (const tab of ['overview', 'qa', 'drafts', 'members', 'documents'] as const) {
        const item = page.getByRole('tab', { name: new RegExp(`^${escapeRegExp(tr(`cases:tabs.${tab}`))}\\s*\\d*$`) });
        await item.tap();
        await expect(item).toHaveAttribute('aria-selected', 'true', { timeout: CONTENT_TIMEOUT });
      }
      await expectNoHorizontalScroll(page, 'the documents tab');
      const form = page.getByRole('search', { name: tr('documents:search.title') });
      await form.getByRole('textbox', { name: tr('documents:search.label') }).fill('kötbér');
      await form.getByRole('button', { name: tr('documents:search.submit'), exact: true }).tap();
      const results = page.getByRole('list', { name: tr('documents:search.results_label') }).getByTestId('search-result');
      await expect(results.first()).toBeVisible({ timeout: CONTENT_TIMEOUT });
      await expectNoHorizontalScroll(page, 'the search results');
    });

    await test.step('the document viewer: a page select instead of the page list', async () => {
      await page.getByRole('link', { name: tr('documents:list.open', { name: CONTRACT_FILE }), exact: true }).tap();
      await expect(pageHeading(page, CONTRACT_FILE)).toBeVisible({ timeout: CONTENT_TIMEOUT });
      await expect(page.getByRole('navigation', { name: tr('documents:viewer.pages_label') })).toBeHidden();
      const select = page.getByRole('combobox', { name: tr('documents:viewer.page_select'), exact: true });
      await expect(select).toBeVisible();
      expect(await select.locator('option').count()).toBe(CONTRACT_PAGES);
      await select.selectOption('2');
      await expect(page.getByRole('heading', { level: 3, name: tr('documents:page_label', { page: 2 }) })).toBeVisible();
      await expect(page).toHaveURL(/[?&]page=2(&|$)/);
      await page.getByRole('button', { name: tr('documents:viewer.next'), exact: true }).tap();
      await expect(page.getByRole('heading', { level: 3, name: tr('documents:page_label', { page: 3 }) })).toBeVisible();
      await expect(page.getByText(tr('documents:viewer.position', { current: 3, total: CONTRACT_PAGES }), { exact: true })).toBeVisible();
      await expect(select).toHaveValue('3');
      await expect(page.getByTestId('page-text')).toBeVisible({ timeout: CONTENT_TIMEOUT });
      // Boundary: on the last page "Next" is disabled.
      await page.getByRole('button', { name: tr('documents:viewer.next'), exact: true }).tap();
      await expect(page.getByRole('heading', { level: 3, name: tr('documents:page_label', { page: CONTRACT_PAGES }) })).toBeVisible();
      await expect(page.getByRole('button', { name: tr('documents:viewer.next'), exact: true })).toBeDisabled();
      await expectNoHorizontalScroll(page, 'the document viewer');
    });

    let firmB: Me | null = null;
    await test.step("the drawer's Add another account signs in a second account", async () => {
      await openDrawer(page);
      await drawerAccount(page).getByRole('link', { name: tr('nav.add_account'), exact: true }).tap();
      await expect(page).toHaveURL(/\/login\/add$/, { timeout: CONTENT_TIMEOUT });
      await expect(pageHeading(page, tr('auth:login.add_title'))).toBeVisible({ timeout: CONTENT_TIMEOUT });
      await page.locator('input[name="email"]').fill(FIRM_B_ADMIN);
      await page.locator('input[name="password"]').fill(demoPassword());
      const [login] = await Promise.all([
        apiResponse(page, 'POST', '/api/auth/login'),
        page.locator('form button[type="submit"]').tap(),
      ]);
      expect(login.status(), 'adding firm B admin').toBe(200);
      await expect(pageHeading(page, tr('dashboard.title'))).toBeVisible({ timeout: CONTENT_TIMEOUT });
      firmB = await me(page);
      expect(firmB.email).toBe(FIRM_B_ADMIN);
      await expectNoHorizontalScroll(page, 'the dashboard of the second account');
    });
    if (!firmB) throw new Error('The second account was not added');
    const second: Me = firmB;

    await test.step('the drawer lists the other account and switches back to it', async () => {
      await openDrawer(page);
      const section = drawerAccount(page);
      await expect(section).toContainText(`${second.full_name} · ${second.firm.name}`);
      await expect(section).toContainText(tr('nav.switch_account'));
      const entries = page.getByTestId('drawer-switch-account-item');
      // The other account only, never the active one.
      await expect(entries).toHaveCount(1);
      await expect(entries).toContainText(lawyer.full_name);
      await expect(entries.filter({ hasText: second.full_name })).toHaveCount(0);
      await expect(drawerButton(page, tr('nav.logout_all'))).toBeVisible();
      const [switched] = await Promise.all([apiResponse(page, 'POST', '/api/auth/accounts/switch'), entries.first().tap()]);
      expect(switched.status(), 'POST /api/auth/accounts/switch').toBe(200);
      await expectDrawerClosed(page);
      await expect(notificationWith(page, signedInAs(lawyer))).toBeVisible({ timeout: CONTENT_TIMEOUT });
      expect((await me(page)).id).toBe(lawyer.id);
      await openDrawer(page);
      await expect(page.getByTestId('drawer-switch-account-item')).toContainText(second.full_name);
    });

    await test.step("the drawer's Sign out of all accounts ends both sessions", async () => {
      const [loggedOut] = await Promise.all([
        apiResponse(page, 'POST', '/api/auth/logout-all'),
        drawerButton(page, tr('nav.logout_all')).tap(),
      ]);
      expect(loggedOut.status(), 'POST /api/auth/logout-all').toBe(204);
      signedOutAll = true;
      await expect(page).toHaveURL(/\/login(?:[?#]|$)/, { timeout: CONTENT_TIMEOUT });
      await expect(notificationWith(page, tr('auth:logged_out_all'))).toBeVisible({ timeout: CONTENT_TIMEOUT });
      const accounts = await apiJson<{ accounts: unknown[] }>(page, '/api/auth/accounts');
      expect(accounts.accounts, 'accounts still signed in to the browser').toHaveLength(0);
      expect((await api(page, '/api/auth/me')).status).toBe(401);
    });
  } finally {
    if (!signedOutAll && !page.isClosed() && /^https?:/.test(page.url())) {
      // Best effort: end every account of this browser (idempotent).
      await api(page, '/api/auth/logout-all', { method: 'POST' }).catch(() => undefined);
    }
    await trySignOut(page);
  }
}

// ---------------------------------------------------------------------------------------------
// Both journeys at every size of PHONE_SIZES (the title keeps the number and adds the size)
// ---------------------------------------------------------------------------------------------

for (const size of PHONE_SIZES) {
  test.describe(() => {
    test.use({ viewport: size });

    const at = sizeName(size);
    test(`45 phone navigation drawer, user menu and main pages without sideways scrolling, ${at}`, ({ page }) =>
      phoneNavigation(page, size),
    );
    test(`46 phone case, document viewer and the drawer account entries, ${at}`, ({ page }) => phoneCase(page));
  });
}
