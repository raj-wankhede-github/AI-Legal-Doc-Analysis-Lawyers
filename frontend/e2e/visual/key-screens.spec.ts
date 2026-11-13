/**
 * Screenshot baselines of a few key screens (FU-26), in the `visual` project of `playwright.config.ts`
 * (`default: false`): `npm run e2e:visual` compares, `npm run e2e:visual:update` writes new baselines.
 *
 * Each test brings one screen into a state that is the same on every run and on every freshly seeded
 * stack, and compares it with its baseline in `key-screens.spec.ts-snapshots/` (`<name>-<platform>.png`)
 * through `toHaveScreenshot()`:
 *
 * - the sign-in page, light and dark (a fresh browser, signed out);
 * - the dashboard of a fresh firm A lawyer with a fixed name, an editor of one case the test makes with
 *   a fixed title, reference and client (firm A's admin deletes the case, and the lawyer is deactivated,
 *   at the end, also after a failure or a timeout);
 * - the source drawer of the sample case's facts step (its first verified source) and the draft editor
 *   of the sample case's Keresetlevél (v3), both seeded and only read, as firm A's admin.
 *
 * What differs between runs or seeds is masked: every date and time the app writes ({@link DATE_TIME}),
 * the version picker of the draft editor (its options carry the dates) and the dashboard's greeting of
 * the time of day. The project fixes the viewport (1440 × 900), the locale (en-GB) and time zone
 * (Europe/Budapest), the light colour scheme and reduced motion, disables animations and hides the
 * caret; every shot first waits for the page to settle (no spinner, skeleton, toast or tooltip, fonts
 * and images loaded, no scrolling), and Playwright then waits for two identical screenshots in a row.
 * The tolerance is `VISUAL_MAX_DIFF_PIXEL_RATIO` and `VISUAL_THRESHOLD` in `playwright.config.ts`.
 *
 * The stack is the journeys' (e2e/README.md, "The stack"): the demo seed and the demo provider (the
 * header shows its *Demo* badge). The run changes data like a journey (a fresh user, a case), so it
 * runs against a test stack, one run at a time. Baselines belong to one operating system and browser
 * build, with the Chromium of the Playwright version in `package-lock.json`: the committed ones are
 * `win32`, made on Windows, and `linux`, made on the runner of the CI workflow *Browser journeys*, which
 * compares them before its journeys (FU-33); another platform writes its own with
 * `npm run e2e:visual:update`.
 */
import type { Locator, Page } from '@playwright/test';
import { CONTENT_TIMEOUT, settle, waitForScrollIdle } from '../support/app';
import { DEMO_ADMIN_EMAIL, casePath, draftPath, revisedDraftId, sampleCaseId } from '../support/demo';
import { escapeRegExp, tr } from '../support/i18n';
import {
  api,
  apiJson,
  closePage,
  createCaseViaApi,
  createUser,
  deferCleanup,
  deleteCase,
  expect,
  pageHeading,
  runCleanup,
  runDeferredCleanups,
  signInAs,
  test,
  type NewCase,
  type NewUser,
} from '../functional/support';

test.afterEach(({ browser }) => runDeferredCleanups(browser));

const FIRM_A_ADMIN = DEMO_ADMIN_EMAIL.hu;

/** Colour of the masked regions (Mantine gray-3, as in the README screenshots). */
const MASK_COLOR = '#DEE2E6';

/**
 * A date as the English interface writes it (`formatDate` and `formatDateTime` of `src/i18n/format.ts`
 * with en-GB: "12 Nov 2026", "12 Nov 2026, 10:15"; September is "Sept"). `getByText` matches the
 * smallest element that holds it, so the mask covers that line, not its card.
 */
const DATE_TIME = /\b\d{1,2} [A-Z][a-z]{2,3} \d{4}\b/;

/** The fresh lawyer of the dashboard shot: a fixed name, so that the header and the greeting do not change. */
const DASHBOARD_USER = 'Visual Baseline';

/** The dashboard's one case: fixed fields of firm A's taxonomy (`backend/verdictum/legal_content/hu_taxonomy.py`). */
const DASHBOARD_CASE: NewCase = {
  title: 'Minta Kft. kontra Példa Zrt.',
  reference_no: 'VB/2026/0001',
  client_name: 'Minta Kft.',
  opposing_party: 'Példa Zrt.',
  case_type: 'gazdasagi',
  procedural_stage: 'elsofoku',
  content_language: 'hu',
};

/** Every date and time on the page. */
function dates(page: Page): Locator {
  return page.getByText(DATE_TIME);
}

/**
 * Settles the page in English and compares it with the baseline `name` (the viewport, 1440 × 900),
 * with `mask` painted over in {@link MASK_COLOR}.
 */
async function expectScreen(page: Page, name: string, mask: Locator[] = []): Promise<void> {
  await expect(page.locator('html'), 'the baselines are in English').toHaveAttribute('lang', 'en');
  await settle(page);
  await expect(page).toHaveScreenshot(name, { mask, maskColor: MASK_COLOR });
}

/** Opens the sign-in page of a fresh browser in the colour scheme `scheme` (kept on the device, as the app does). */
async function openSignIn(page: Page, scheme: 'light' | 'dark'): Promise<void> {
  await page.addInitScript((value) => window.localStorage.setItem('mantine-color-scheme-value', value), scheme);
  await page.goto('/login');
  await expect(pageHeading(page, tr('auth:login.title'))).toBeVisible({ timeout: CONTENT_TIMEOUT });
  await expect(page.locator('html')).toHaveAttribute('data-mantine-color-scheme', scheme);
  await expect(page.locator('input[name="email"]')).toBeEditable();
}

test('sign-in page', async ({ page }) => {
  await openSignIn(page, 'light');
  await expectScreen(page, 'sign-in.png');
});

test('sign-in page, dark', async ({ page }) => {
  await openSignIn(page, 'dark');
  await expectScreen(page, 'sign-in-dark.png');
});

test('dashboard', async ({ browser, page }) => {
  await signInAs(page, FIRM_A_ADMIN);
  const created = await createCaseViaApi(page, DASHBOARD_CASE);
  const deleteKey = `delete the case ${created.id}`;
  deferCleanup(deleteKey, FIRM_A_ADMIN, deleteKey, (admin) => deleteCase(admin, created.id));
  let lawyer: NewUser | null = null;
  try {
    lawyer = await createUser(browser, page, { prefix: 'e2e-visual', fullName: DASHBOARD_USER });
    const directory = await apiJson<{ id: string; email: string }[]>(page, '/api/users/directory');
    const userId = directory.find((user) => user.email === lawyer?.email)?.id;
    if (!userId) throw new Error('The fresh lawyer is not in the firm directory');
    const added = await api(page, `/api/cases/${created.id}/members`, {
      method: 'POST',
      json: { user_id: userId, role: 'editor' },
    });
    expect(added.status, 'adding the fresh lawyer as an editor of the case').toBe(201);

    const screen = lawyer.page;
    await screen.goto('/');
    await expect(pageHeading(screen, tr('dashboard.title'))).toBeVisible({ timeout: CONTENT_TIMEOUT });
    const cards = screen.getByTestId('case-card');
    await expect(cards).toHaveCount(1, { timeout: CONTENT_TIMEOUT });
    await expect(cards.first()).toContainText(DASHBOARD_CASE.reference_no ?? '');
    const greeting = screen.getByText(
      new RegExp(
        ['greeting_morning', 'greeting_day', 'greeting_evening']
          .map((key) => escapeRegExp(tr(`cases:dashboard.${key}`, { name: DASHBOARD_USER })))
          .join('|'),
      ),
    );
    await expect(greeting).toBeVisible();
    await expectScreen(screen, 'dashboard.png', [dates(screen), greeting]);
  } finally {
    if (lawyer) await closePage(lawyer.page);
  }
  await runCleanup(page, deleteKey);
  if (lawyer) await runCleanup(page, lawyer.cleanupKey);
});

test('source drawer', async ({ page }) => {
  await signInAs(page, FIRM_A_ADMIN);
  const caseId = await sampleCaseId(page);
  await page.goto(`${casePath(caseId, 'analysis')}?step=facts`);
  const result = page.getByTestId('step-panel-facts').getByTestId('facts-result');
  await expect(result).toBeVisible({ timeout: CONTENT_TIMEOUT });
  const source = result.locator('button[data-verified="true"]').first();
  await source.scrollIntoViewIfNeeded();
  await source.click();
  const drawer = page.getByRole('dialog', { name: tr('source.drawer_title') });
  const passage = drawer.getByTestId('passage-text');
  await expect(passage.locator('mark').first()).toBeVisible({ timeout: CONTENT_TIMEOUT });
  // The drawer scrolls the highlighted quote to its centre; back at its top it shows the document, the
  // page and the verification badge, the same on every run.
  await waitForScrollIdle(page);
  await drawer.evaluate((element) => {
    for (const node of [element, ...Array.from(element.querySelectorAll<HTMLElement>('*'))]) {
      if (node.scrollTop > 0) node.scrollTop = 0;
    }
  });
  await waitForScrollIdle(page);
  await expectScreen(page, 'source-drawer.png', [dates(page)]);
});

test('draft editor', async ({ page }) => {
  await signInAs(page, FIRM_A_ADMIN);
  const caseId = await sampleCaseId(page);
  const draftId = await revisedDraftId(page, caseId);
  await page.goto(draftPath(caseId, draftId));
  await expect(page.getByTestId('review-panel')).toBeVisible({ timeout: CONTENT_TIMEOUT });
  await expect(page.getByTestId('draft-section').first()).toBeVisible({ timeout: CONTENT_TIMEOUT });
  await expect(page.getByTestId('generation-banner')).toHaveCount(0);
  await expect(page.getByTestId('older-version-notice')).toHaveCount(0);
  await expect(page.getByTestId('version-item')).toHaveCount(3);
  // The version picker shows the current version's date in its field.
  const versionPicker = page.getByRole('combobox', { name: tr('drafts:version_select.label') });
  await expectScreen(page, 'draft-editor.png', [dates(page), versionPicker]);
});
