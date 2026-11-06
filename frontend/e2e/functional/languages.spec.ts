/**
 * Journeys 43 and 44: the Hindi and Marathi interface (machine-translated, `docs/translations.md`) with
 * the Indian demo firm's own users, each in the UI language the seed gives them.
 *
 * - 43 (the firm's clerk, Hindi interface): the sign-in page is English and nothing Hindi or Marathi has
 *   been downloaded; after sign-in the account's Hindi applies and its eleven interface bundles are
 *   downloaded then (on demand), the Marathi ones not at all. Navigation, page titles, browser tab
 *   titles and `<html lang>` are Hindi; Hindi sentences end with the danda; dates have Devanagari month
 *   names with Latin digits. The language menu lists the four languages, Hindi and Marathi with the
 *   "MT" (machine translation) badge and its translated hint. On the sample case (a viewer there) the
 *   tabs and the read-only notice are Hindi while the case content keeps its own languages. Negative:
 *   an unknown UI language is refused by the API (422) and nothing changes. English and back to Hindi
 *   with the menu: saved on the account each time, and the Hindi bundles are not downloaded again.
 * - 44 (the firm's advocate, Marathi interface): Hindi picked on the sign-in page switches it at once
 *   (its bundles downloaded then, nothing saved while signed out); after sign-in that choice wins over
 *   the account's Marathi and is saved to the account. Marathi picked in the header then downloads the
 *   Marathi bundles and is saved; the Marathi interface ends sentences with a full stop and shows no
 *   danda, and writes dates with Latin digits. Boundary: a reload with Marathi remembered on the device
 *   starts before its bundle is loaded and still ends in Marathi text (not English under `lang="mr"`);
 *   after sign-out the sign-in page stays Marathi.
 *
 * Data: both journeys change their account's UI language for a while and put back the seeded one
 * (the clerk Hindi, the advocate Marathi), kept with `deferCleanup` so the file's `afterEach` restores
 * it after a failure, a timeout or a first Ctrl+C. Nothing else changes. No AI request, no upload, no
 * failed sign-in.
 */
import type { Locator, Page, Response } from '@playwright/test';
import { CONTENT_TIMEOUT, demoPassword, ensureLanguage, openLanguageMenu } from '../support/app';
import { DEMO_IN } from '../support/demo';
import { escapeRegExp, tr, type Language } from '../support/i18n';
import {
  api,
  caseTab,
  deferCleanup,
  documentTitle,
  expect,
  findCase,
  mainNavigation,
  me,
  pageHeading,
  restoreUiLanguage,
  runDeferredCleanups,
  settleCleanup,
  signInAs,
  test,
  trySignOut,
} from './support';
import {
  DANDA,
  DEVANAGARI_DIGIT,
  expectBundlesLoaded,
  hasDevanagari,
  IN_ADVOCATE,
  IN_CLERK,
  seededLocale,
  trackLanguageBundles,
} from './support-g4';

test.afterEach(({ browser }) => runDeferredCleanups(browser));

/** The links every signed-in firm user has in the main navigation. */
const COMMON_NAV_KEYS = ['nav.dashboard', 'nav.cases', 'nav.templates'] as const;

/** The `Intl` locale of each UI language's dates (`INTL_LOCALE` of `src/i18n/format.ts`: Marathi with Latin digits). */
const INTL_LOCALE: Readonly<Record<Language, string>> = { en: 'en-GB', hu: 'hu-HU', hi: 'hi-IN', mr: 'mr-IN-u-nu-latn' };

/** The navigation, the dashboard title, the tab title and `<html lang>` are in `language`. */
async function expectDashboardIn(page: Page, language: Language): Promise<void> {
  await expect(page.locator('html')).toHaveAttribute('lang', language, { timeout: CONTENT_TIMEOUT });
  const title = tr('dashboard.title', {}, language);
  await expect(pageHeading(page, title)).toBeVisible({ timeout: CONTENT_TIMEOUT });
  await expect(page).toHaveTitle(documentTitle(title, language));
  const navigation = mainNavigation(page, language);
  for (const key of COMMON_NAV_KEYS) {
    await expect(navigation.getByRole('link', { name: tr(key, {}, language), exact: true })).toBeVisible();
  }
}

/**
 * The cases list's "last updated" date of the first row as the app formats it in `language`
 * (`formatDate`: day, short month, year in the run's time zone), compared with the browser's own `Intl`.
 * Returns the text.
 */
async function expectCaseDateIn(page: Page, language: Language): Promise<string> {
  await page.goto('/cases');
  await expect(pageHeading(page, tr('cases:title', {}, language))).toBeVisible({ timeout: CONTENT_TIMEOUT });
  const rows = page.getByTestId('case-row');
  await expect(rows.first()).toBeVisible({ timeout: CONTENT_TIMEOUT });
  const reference = DEMO_IN.caseReference;
  const sample = await findCase(page, reference);
  const detail = (await (await api<{ updated_at: string }>(page, `/api/cases/${sample.id}`)).body) ?? null;
  if (!detail) throw new Error(`GET /api/cases/${sample.id} failed`);
  const expected = await page.evaluate(
    ({ locale, value }) =>
      new Intl.DateTimeFormat(locale, { year: 'numeric', month: 'short', day: 'numeric' }).format(new Date(value)),
    { locale: INTL_LOCALE[language], value: detail.updated_at },
  );
  const row = rows.filter({ hasText: reference });
  await expect(row).toContainText(expected);
  return expected;
}

/** Registers the restore of `email`'s seeded UI language (`deferCleanup`); returns the key. */
function deferLanguageRestore(email: string): string {
  const key = `restore the UI language of ${email}`;
  const seeded = seededLocale(email);
  deferCleanup(key, email, `the UI language of ${email} back to ${seeded}`, (page) => restoreUiLanguage(page, seeded));
  return key;
}

/** The option of `language` in the open language menu (native names; Hindi and Marathi end with the MT badge). */
function languageOption(listbox: Locator, language: Language, uiLanguage: Language): Locator {
  return listbox.getByRole('option', { name: new RegExp(`^${escapeRegExp(tr(`languages.${language}`, {}, uiLanguage))}`) });
}

// ---------------------------------------------------------------------------------------------
// 43 The Hindi interface
// ---------------------------------------------------------------------------------------------

test('43 Hindi interface loaded on demand with the MT badge and Devanagari titles', async ({ page }) => {
  const bundles = trackLanguageBundles(page);
  try {
    await test.step('the English sign-in page has downloaded no Hindi or Marathi bundle', async () => {
      await page.goto('/login');
      await expect(page.locator('html')).toHaveAttribute('lang', 'en');
      await expect(page.getByRole('heading', { level: 2, name: tr('auth:login.title') })).toBeVisible({
        timeout: CONTENT_TIMEOUT,
      });
      expect(await bundles.loaded('hi')).toEqual([]);
      expect(await bundles.loaded('mr')).toEqual([]);
    });

    await test.step("after sign-in, the account's Hindi: its bundles downloaded on demand", async () => {
      await signInAs(page, IN_CLERK, { language: null });
      expect((await me(page)).locale, 'the seeded UI language of the clerk').toBe('hi');
      await expectDashboardIn(page, 'hi');
      await expectBundlesLoaded(bundles, 'hi');
      expect(await bundles.loaded('mr'), 'Marathi was never chosen').toEqual([]);
      // Navigation landmark and skip link in Hindi; no English navigation label left.
      await expect(mainNavigation(page, 'hi')).toBeVisible();
      await expect(mainNavigation(page, 'hi').getByRole('link', { name: tr('nav.dashboard', {}, 'en'), exact: true })).toHaveCount(0);
      await expect(page.getByRole('link', { name: tr('nav.skip_to_content', {}, 'hi'), exact: true })).toBeAttached();
    });

    await test.step('Hindi dates: Devanagari month names, Latin digits', async () => {
      const date = await expectCaseDateIn(page, 'hi');
      expect(hasDevanagari(date), `a Hindi month name in ${date}`).toBe(true);
      expect(DEVANAGARI_DIGIT.test(date), `Latin digits in ${date}`).toBe(false);
      await expect(page).toHaveTitle(documentTitle(tr('cases:title', {}, 'hi'), 'hi'));
    });

    await test.step('the language menu: four languages, Hindi and Marathi with the MT badge', async () => {
      const { listbox } = await openLanguageMenu(page);
      try {
        await expect(listbox.getByRole('option')).toHaveCount(4);
        await expect(languageOption(listbox, 'hi', 'hi')).toHaveAttribute('aria-selected', 'true');
        for (const language of ['hi', 'mr'] as const) {
          await expect(languageOption(listbox, language, 'hi').getByTestId('language-review-badge')).toHaveText(
            tr('languages_review_badge', {}, 'hi'),
          );
        }
        for (const language of ['en', 'hu'] as const) {
          await expect(languageOption(listbox, language, 'hi').getByTestId('language-review-badge')).toHaveCount(0);
        }
        await languageOption(listbox, 'mr', 'hi').getByTestId('language-review-badge').hover();
        await expect(page.getByRole('tooltip')).toHaveText(tr('languages_review_hint', {}, 'hi'));
      } finally {
        await page.keyboard.press('Escape');
        await expect(listbox).toHaveCount(0);
      }
      // Looking at the menu loaded nothing more.
      expect(await bundles.loaded('mr')).toEqual([]);
    });

    await test.step('the sample case: Hindi tabs and notices, the content in its own languages', async () => {
      const sample = await findCase(page, DEMO_IN.caseReference);
      expect(sample.my_role, 'the clerk is a viewer of the sample case').toBe('viewer');
      await page.goto(`/cases/${sample.id}/documents`);
      await expect(pageHeading(page, sample.title)).toBeVisible({ timeout: CONTENT_TIMEOUT });
      await expect(page).toHaveTitle(documentTitle(tr('cases:detail_title', {}, 'hi'), 'hi'));
      for (const tab of ['overview', 'documents', 'analysis', 'qa', 'drafts', 'members'] as const) {
        await expect(caseTab(page, tab, 'hi')).toBeVisible();
      }
      await expect(caseTab(page, 'documents', 'hi')).toHaveAttribute('aria-selected', 'true');
      // File names and the case title are content: unchanged. The document languages are named in Hindi.
      const reply = page.getByTestId('document-row').filter({ hasText: DEMO_IN.files.reply });
      await expect(reply.getByTestId('language-badge')).toHaveText(tr('common:content_languages.mr', {}, 'hi'), {
        timeout: CONTENT_TIMEOUT,
      });
      // A viewer may not ask: the read-only notice, a Hindi sentence ending with the danda.
      await caseTab(page, 'qa', 'hi').click();
      const readOnly = page.getByTestId('qa-read-only');
      const notice = tr('qa:read_only', {}, 'hi');
      expect(notice.endsWith(DANDA), 'a Hindi sentence ends with the danda').toBe(true);
      await expect(readOnly).toHaveText(notice, { timeout: CONTENT_TIMEOUT });
      // The seeded Marathi question keeps its own language in the Hindi interface.
      await expect(page.getByTestId('qa-question').filter({ hasText: 'उत्तर नोटिशीत' })).toBeVisible();
    });

    await test.step('negative: an unknown UI language is refused and nothing changes', async () => {
      const refused = await api(page, '/api/auth/me', { method: 'PATCH', json: { locale: 'xx' } });
      expect(refused.status, 'PATCH /api/auth/me with locale xx').toBe(422);
      expect(refused.code).toBe('validation_error');
      expect((await me(page)).locale).toBe('hi');
      await expect(page.locator('html')).toHaveAttribute('lang', 'hi');
    });

    await test.step('English and back to Hindi: saved each time, the bundles not downloaded again', async () => {
      const downloads = await bundles.downloads('hi');
      const restoreKey = deferLanguageRestore(IN_CLERK);
      // To the dashboard within the app: a page load would read the bundles again (see `trackLanguageBundles`).
      await mainNavigation(page, 'hi').getByRole('link', { name: tr('nav.dashboard', {}, 'hi'), exact: true }).click();
      await expectDashboardIn(page, 'hi');
      await ensureLanguage(page, 'en');
      await expectDashboardIn(page, 'en');
      expect((await me(page)).locale).toBe('en');
      await ensureLanguage(page, 'hi');
      await expectDashboardIn(page, 'hi');
      expect((await me(page)).locale).toBe('hi');
      expect(await bundles.downloads('hi'), 'the Hindi bundles were downloaded again').toBe(downloads);
      settleCleanup(restoreKey);
    });
  } finally {
    bundles.stop();
    await trySignOut(page);
  }
});

// ---------------------------------------------------------------------------------------------
// 44 The Marathi interface and a language picked before sign-in
// ---------------------------------------------------------------------------------------------

test('44 Marathi interface and the language picked on the sign-in page', async ({ page }) => {
  const bundles = trackLanguageBundles(page);
  // Every save of the UI language (PATCH /api/auth/me) the page sends.
  const saves: Promise<string>[] = [];
  page.on('response', (response: Response) => {
    if (response.request().method() === 'PATCH' && new URL(response.url()).pathname === '/api/auth/me') {
      saves.push(response.json().then((body: { locale?: string }) => `${response.status()} ${body.locale ?? '?'}`, () => `${response.status()}`));
    }
  });
  // Kept until the header's Marathi is saved again; the file's afterEach restores it otherwise.
  let restoreKey = '';
  try {
    await test.step('Hindi picked on the sign-in page: switched at once, nothing saved', async () => {
      await page.goto('/login');
      await expect(page.getByRole('heading', { level: 2, name: tr('auth:login.title') })).toBeVisible({
        timeout: CONTENT_TIMEOUT,
      });
      expect(await bundles.loaded('hi')).toEqual([]);
      // The sign-in page's menu has the MT badges too.
      const { listbox } = await openLanguageMenu(page);
      await expect(languageOption(listbox, 'mr', 'en').getByTestId('language-review-badge')).toHaveText(
        tr('languages_review_badge'),
      );
      await page.keyboard.press('Escape');
      await expect(listbox).toHaveCount(0);
      await ensureLanguage(page, 'hi');
      await expect(page.getByRole('heading', { level: 2, name: tr('auth:login.title', {}, 'hi') })).toBeVisible();
      await expect(page).toHaveTitle(documentTitle(tr('auth:login.title', {}, 'hi'), 'hi'));
      const subtitle = tr('auth:login.subtitle', {}, 'hi');
      await expect(page.getByText(subtitle, { exact: true })).toBeVisible();
      expect(subtitle.endsWith(DANDA)).toBe(true);
      await expectBundlesLoaded(bundles, 'hi');
      expect(await bundles.loaded('mr')).toEqual([]);
      expect(await Promise.all(saves), 'a language saved while signed out').toEqual([]);
    });

    await test.step("after sign-in the sign-in page's Hindi wins over the account's Marathi and is saved", async () => {
      restoreKey = deferLanguageRestore(IN_ADVOCATE);
      // The page's own sign-in form, in Hindi (`name` attributes: language independent).
      await page.locator('input[name="email"]').fill(IN_ADVOCATE);
      const [saved] = await Promise.all([
        page.waitForResponse(
          (response) => response.request().method() === 'PATCH' && new URL(response.url()).pathname === '/api/auth/me',
          { timeout: CONTENT_TIMEOUT },
        ),
        (async () => {
          await page.locator('input[name="password"]').fill(demoPassword());
          await page.locator('form button[type="submit"]').click();
        })(),
      ]);
      expect(saved.status(), 'saving the sign-in page language to the account').toBe(200);
      await expectDashboardIn(page, 'hi');
      expect((await me(page)).locale).toBe('hi');
    });

    await test.step('Marathi picked in the header: its bundles downloaded now, saved', async () => {
      await ensureLanguage(page, 'mr');
      await expectDashboardIn(page, 'mr');
      await expectBundlesLoaded(bundles, 'mr');
      expect((await me(page)).locale).toBe('mr');
      // Marathi ends sentences with a full stop: no danda anywhere in the Marathi interface.
      const body = await page.locator('body').innerText();
      expect(body.includes(DANDA), 'a danda in the Marathi interface').toBe(false);
      const date = await expectCaseDateIn(page, 'mr');
      expect(hasDevanagari(date), `a Marathi month name in ${date}`).toBe(true);
      expect(DEVANAGARI_DIGIT.test(date), `Latin digits in ${date}`).toBe(false);
      settleCleanup(restoreKey);
    });

    await test.step('boundary: a reload starts before the Marathi bundle is loaded and ends in Marathi', async () => {
      expect(await page.evaluate(() => window.localStorage.getItem('verdictum.lang'))).toBe('mr');
      await page.goto('/');
      await expectDashboardIn(page, 'mr');
      await page.reload();
      await expectDashboardIn(page, 'mr');
      await expect(mainNavigation(page, 'mr').getByRole('link', { name: tr('nav.cases', {}, 'en'), exact: true })).toHaveCount(0);
    });

    await test.step('after sign-out the sign-in page stays Marathi (remembered on the device)', async () => {
      await trySignOut(page);
      await expect(page).toHaveURL(/\/login(?:[/?#]|$)/);
      await expect(page.getByRole('heading', { level: 2, name: tr('auth:login.title', {}, 'mr') })).toBeVisible({
        timeout: CONTENT_TIMEOUT,
      });
      const subtitle = tr('auth:login.subtitle', {}, 'mr');
      await expect(page.getByText(subtitle, { exact: true })).toBeVisible();
      expect(subtitle.endsWith('.') && !subtitle.includes(DANDA)).toBe(true);
      await expect(page.locator('html')).toHaveAttribute('lang', 'mr');
      // Saved: the sign-in page's Hindi, then the header's Marathi.
      expect(await Promise.all(saves)).toEqual(['200 hi', '200 mr']);
    });
  } finally {
    bundles.stop();
    await trySignOut(page);
  }
});
