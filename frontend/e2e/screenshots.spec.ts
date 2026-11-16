/**
 * README screenshots of the Hungarian demo firm (`E2E_FIRM=hu`, the default; the Indian firm's set
 * is `screenshots-in.spec.ts`): drives the real UI with the demo seed data and writes 1440 px wide
 * PNGs (except 23, a 2× close-up of the header).
 * `E2E_LANG` picks the UI language and the output folder:
 *
 * - `en` (default): `docs/images/screenshots-en/` — 01-login.png … 21-account-security.png,
 *   22-hungarian-ui.png (the app switched to Magyar) and 23-language-menu.png (the open language
 *   dropdown with all four languages, Hindi and Marathi marked "MT"), and three shots of switching
 *   between signed-in accounts: 24-add-account.png ("Add another account"), 25-account-switcher.png
 *   (the user menu with the switch-account section, a 2× close-up) and 26-account-switched.png (the
 *   notice after switching to the Indian demo firm's admin);
 * - `hu`: `docs/images/screenshots/` — 01-login.png … 21-account-security.png and
 *   22-english-ui.png.
 *
 * Run against the local Docker stack (local evaluation profile of `.env.example`, demo LLM
 * provider) after loading the demo seed (`make stack-seed`):
 *
 *   cd frontend
 *   npx playwright install chromium            # once per machine
 *   E2E_BASE_URL=http://localhost:8080 npm run screenshots        # English set
 *   E2E_BASE_URL=http://localhost:8080 E2E_OVERWRITE_HU_SET=1 npm run screenshots:hu   # Hungarian set
 *
 * The Hungarian set is kept as published: without `E2E_OVERWRITE_HU_SET=1` a Hungarian run
 * refuses to write into `docs/images/screenshots/` (see `snap()`).
 *
 * PowerShell: `$env:E2E_BASE_URL='http://localhost:8080'; npm run screenshots`. The npm scripts
 * set `E2E_LANG` themselves (`e2e/run-screenshots.js`); run directly with
 * `npx playwright test --project=screenshots e2e/screenshots.spec.ts` (the `screenshots` project
 * runs only when named; without `--project` Playwright finds no test here), the spec reads it from
 * the environment.
 * Signs in through the login form as admin@kovacs-tarsai.example (password: E2E_PASSWORD, default
 * = the seed's non-production demo password). Every shot is its own test and starts with a full
 * page load, so one failure does not block the others (a failed test restarts the worker, which
 * signs in again). Seed-dependent content is checked with soft assertions: the screenshot is still
 * written and the test is reported as failed. The case data (documents, analyses, answers,
 * drafts) stays Hungarian in both sets: it is the content of a Hungarian case, not UI text.
 *
 * Side effects on the demo account: the UI language is set to the run's language with the header
 * dropdown, switched to the other language for shot 22 and back (saved on the account), and the
 * MFA setup is opened and cancelled (no enrolment). The TOTP QR code and secret are hidden and
 * covered by labelled boxes in the image; they are never captured. Shots 24 to 26 sign in the
 * Indian demo firm's admin (`admin@deshpande-advocates.example`, so the India demo set of the seed
 * must be loaded) as a second account in a browser context of their own, and sign out of both
 * accounts at the end.
 */
import type { Locator, Page } from '@playwright/test';
import { RUN_FIRM } from './support/firm';
import { OTHER_LANGUAGE, RUN_LANGUAGE, escapeRegExp, tr, type Language } from './support/i18n';
import {
  CONTENT_TIMEOUT,
  closeSignedInPage,
  demoPassword,
  ensureLanguage,
  expect,
  newSignedInPage,
  open,
  openLanguageMenu,
  scrollPageToTop,
  scrollToTop,
  snap,
  test,
  waitForScrollIdle,
} from './support/app';
import {
  CONTRACT_FILE,
  DEMO_ADMIN_EMAIL,
  DEMO_IN,
  DEMO_USER_COUNT,
  INVOICE_FILE,
  ISSUES_GUIDANCE,
  SAMPLE_CASE_REFERENCE,
  SAMPLE_CASE_TITLE,
  SEARCH_TERM,
  SEED_ACTOR,
  assertId,
  caseDocuments,
  casePath,
  documentPath,
  draftPath,
  revisedDraftId,
  sampleCaseId,
} from './support/demo';

test.use({ colorScheme: 'light', reducedMotion: 'reduce' });
test.describe.configure({ mode: 'default', timeout: 90_000 });
test.skip(RUN_FIRM !== 'hu', 'Screenshots of the Hungarian demo firm (E2E_FIRM=hu)');

/** The languages of this set (`firm.ts`): English and Hungarian. */
type SetLanguage = 'en' | 'hu';
const inSet = (language: Language): SetLanguage => (language === 'hu' ? 'hu' : 'en');

/** The page title (`PageHeader` renders it as the only level-2 heading). */
// Exact: the Cases page also has the heading of the search across cases (FU-35), *Search the documents of your
// cases*, which a substring match of *Cases* would also find.
const pageTitle = (page: Page, name: string | RegExp) => page.getByRole('heading', { level: 2, name, exact: true });

/** Viewport height of the analysis and Q&A shots: case header, tabs and the first results fit. */
const TALL = 1600;

/** A money amount as the app formats it per UI language (English in rupees "₹4,797.50", hu-HU "50,00 USD"). */
const AMOUNT: Readonly<Record<SetLanguage, RegExp>> = {
  en: /₹\d[\d,]*\.\d{2}/,
  hu: /\d[\d\s\u00a0\u202f]*,\d{2,4}[\s\u00a0\u202f]USD/,
};

/** Labels of the boxes that cover the MFA enrolment secrets in shot 21 (not UI texts). */
const COVER_LABELS: Readonly<Record<SetLanguage, { qr: string; secret: string }>> = {
  en: { qr: 'QR code hidden (demo)', secret: 'Secret hidden' },
  hu: { qr: 'QR-kód elrejtve (demó)', secret: 'Kulcs elrejtve' },
};

/** File name of shot 22, which shows the UI in the other language. */
const OTHER_LANGUAGE_SHOT = OTHER_LANGUAGE === 'hu' ? '22-hungarian-ui.png' : '22-english-ui.png';

/** Whether `target` is fully inside the viewport (vertically). */
async function fullyInViewport(page: Page, target: Locator): Promise<boolean> {
  const box = await target.boundingBox();
  const viewport = page.viewportSize();
  return Boolean(box && viewport && box.y >= 0 && box.y + box.height <= viewport.height);
}

test('01 login page', async ({ page }) => {
  await page.goto('/login');
  await expect(page.locator('input[name="email"]')).toBeVisible({ timeout: CONTENT_TIMEOUT });
  // A new browser starts in English (the app's default); other languages are picked in the dropdown.
  await ensureLanguage(page, RUN_LANGUAGE);
  await expect(page.getByRole('heading', { name: tr('auth:login.title') })).toBeVisible({ timeout: CONTENT_TIMEOUT });
  await expect(page.getByText(tr('auth:brand.value_security_title'))).toBeVisible();
  await expect(page.locator('input[name="email"]')).toBeEditable();
  await snap(page, '01-login.png');
});

test.describe('signed in as the demo firm admin', () => {
  test('02 dashboard', async ({ app }) => {
    await open(app, '/');
    await expect(pageTitle(app, tr('dashboard.title'))).toBeVisible();
    await expect(app.getByRole('article', { name: SAMPLE_CASE_TITLE })).toBeVisible({ timeout: CONTENT_TIMEOUT });
    await expect(app.getByTestId('ai-cost-tile')).toBeVisible();
    await snap(app, '02-dashboard.png');
  });

  test('03 case list', async ({ app }) => {
    await open(app, '/cases');
    await expect(pageTitle(app, tr('cases:title'))).toBeVisible();
    await expect(app.getByTestId('case-row').filter({ hasText: SAMPLE_CASE_REFERENCE })).toBeVisible({
      timeout: CONTENT_TIMEOUT,
    });
    await snap(app, '03-cases.png');
  });

  test('04 case overview with workflow progress', async ({ app }) => {
    const caseId = await sampleCaseId(app);
    await open(app, casePath(caseId));
    await expect(pageTitle(app, SAMPLE_CASE_TITLE)).toBeVisible({ timeout: CONTENT_TIMEOUT });
    await expect(app.getByTestId('case-details')).toBeVisible();
    const workflow = app.getByTestId('workflow-progress');
    await expect(workflow.locator('[data-step="documents"]')).toHaveAttribute('data-state', 'done');
    for (const step of ['facts', 'issues', 'evidence', 'draft']) {
      await expect.soft(workflow.locator(`[data-step="${step}"]`)).toHaveAttribute('data-state', 'done');
    }
    await snap(app, '04-case-overview.png', { fullPage: true });
  });

  test('05 documents tab', async ({ app }) => {
    const caseId = await sampleCaseId(app);
    await open(app, casePath(caseId, 'documents'));
    const rows = app.getByTestId('document-row');
    await expect(rows.first()).toBeVisible({ timeout: CONTENT_TIMEOUT });
    await expect(app.getByTestId('documents-polling')).toHaveCount(0, { timeout: CONTENT_TIMEOUT });
    await expect.soft(rows).toHaveCount(5);
    await expect.soft(rows.locator('[data-status="ready"]')).toHaveCount(5);
    await expect
      .soft(rows.filter({ hasText: INVOICE_FILE }).getByText(tr('documents:ocr_badge'), { exact: true }))
      .toBeVisible();
    await snap(app, '05-documents.png', { fullPage: true });
  });

  test('06 document viewer with a highlighted passage', async ({ app }) => {
    const caseId = await sampleCaseId(app);
    const documents = await caseDocuments(app, caseId);
    // Prefer the OCR-processed scanned invoice; fall back to the contract (e.g. without Tesseract).
    const target =
      documents.find((doc) => doc.filename === INVOICE_FILE && doc.status === 'ready' && doc.ocr_used) ??
      documents.find((doc) => doc.filename === CONTRACT_FILE && doc.status === 'ready') ??
      documents.find((doc) => doc.status === 'ready');
    if (!target) throw new Error('The sample case has no processed document');
    expect.soft(target.filename, 'the scanned invoice should be OCR-processed').toBe(INVOICE_FILE);

    // Pick the shortest passage with the totals, then open it the way citations do: `?chunk=<id>`.
    await open(app, documentPath(caseId, target.id));
    const chunks = app.getByTestId('page-text').locator('[data-chunk-id]');
    await expect(chunks.first()).toBeVisible({ timeout: CONTENT_TIMEOUT });
    const candidates: { id: string; length: number }[] = [];
    for (const chunk of await chunks.all()) {
      const text = (await chunk.textContent()) ?? '';
      const id = await chunk.getAttribute('data-chunk-id');
      if (id && /fizetend|bruttó összesen|végösszeg|kötbér/i.test(text)) candidates.push({ id, length: text.length });
    }
    candidates.sort((a, b) => a.length - b.length);
    const fallback = await chunks.nth(Math.min(1, (await chunks.count()) - 1)).getAttribute('data-chunk-id');
    const chunkId = assertId(candidates[0]?.id ?? fallback, 'chunk');

    await open(app, `${documentPath(caseId, target.id)}?chunk=${chunkId}`);
    const highlighted = app.locator(`[data-highlighted="true"][data-chunk-id="${chunkId}"]`);
    await expect(highlighted).toBeVisible({ timeout: CONTENT_TIMEOUT });
    await expect(app.getByRole('navigation', { name: tr('documents:viewer.pages_label') })).toBeVisible();
    if (target.ocr_used) await expect.soft(app.getByTestId('ocr-confidence').first()).toBeVisible();
    // The whole (one-page) document: file name, OCR badge, page meta and the highlighted passage.
    await scrollPageToTop(app);
    await snap(app, '06-document-viewer.png', { fullPage: true });
  });

  test('07 document search with highlighted hits', async ({ app }) => {
    const caseId = await sampleCaseId(app);
    await open(app, casePath(caseId, 'documents'));
    const form = app.getByRole('search', { name: tr('documents:search.title') });
    await form.getByRole('textbox', { name: tr('documents:search.label') }).fill(SEARCH_TERM);
    // `exact`: the clear button ("Keresés törlése") also contains the submit label.
    await form.getByRole('button', { name: tr('documents:search.submit'), exact: true }).click();
    const list = app.getByRole('list', { name: tr('documents:search.results_label') });
    const results = list.getByTestId('search-result');
    await expect(results.first()).toBeVisible({ timeout: CONTENT_TIMEOUT });
    await expect.soft(results.first().getByTestId('search-snippet').locator('mark').first()).toBeVisible();
    // From the top of the page (case header and tabs) to the end of the search card.
    await snap(app, '07-search.png', { clipTo: list, clipMargin: 44 });
  });

  for (const [number, step, file] of [
    ['08', 'facts', '08-analysis-facts.png'],
    ['09', 'issues', '09-analysis-issues.png'],
    ['10', 'evidence', '10-analysis-evidence.png'],
  ] as const) {
    test(`${number} analysis: ${step}`, async ({ app }) => {
      const caseId = await sampleCaseId(app);
      await open(app, `${casePath(caseId, 'analysis')}?step=${step}`);
      const panel = app.getByTestId(`step-panel-${step}`);
      await expect(panel.getByTestId(`${step}-result`)).toBeVisible({ timeout: CONTENT_TIMEOUT });
      await expect(app.getByTestId('run-status')).toHaveCount(0);
      await expect(app.getByRole('heading', { level: 3, name: tr('analysis:title') })).toBeVisible();
      if (step === 'facts') await expect.soft(panel.getByTestId('sources-line').first()).toBeVisible();
      if (step === 'issues') {
        await expect.soft(panel.getByTestId('instructions-used')).toContainText(ISSUES_GUIDANCE);
        // The guidance moved the delay-penalty / set-off issue to the front.
        await expect.soft(panel.getByTestId('issue-item').first()).toContainText(/kötbér/i);
      }
      if (step === 'evidence') {
        await expect(panel.getByTestId('missing-evidence')).toBeVisible();
        await expect.soft(panel.getByTestId('missing-item').first()).toBeVisible();
      }
      // Case header, tabs, the three-step stepper, guidance, source check and the first results.
      await scrollPageToTop(app);
      await snap(app, file, { height: TALL });
    });
  }

  test('11 source drawer with the cited passage', async ({ app }) => {
    const caseId = await sampleCaseId(app);
    await open(app, `${casePath(caseId, 'analysis')}?step=facts`);
    const panel = app.getByTestId('step-panel-facts');
    await expect(panel.getByTestId('facts-result')).toBeVisible({ timeout: CONTENT_TIMEOUT });
    await scrollToTop(app, panel.getByTestId('run-result'));
    const chips = panel.getByTestId('facts-result').locator('button[data-verified="true"]');
    await expect(chips.first()).toBeVisible();
    const drawer = app.getByRole('dialog', { name: tr('source.drawer_title') });
    const passage = drawer.getByTestId('passage-text');
    // The drawer scrolls the highlighted quote to its centre; scroll it back to the top so the
    // document name, page and verification badge show, and use the first source whose quote is
    // then still in view.
    const attempts = Math.min(await chips.count(), 8);
    for (let index = 0; index < attempts; index += 1) {
      const chip = chips.nth(index);
      await chip.scrollIntoViewIfNeeded();
      await chip.click();
      await expect(drawer).toBeVisible();
      await expect(passage).toBeVisible({ timeout: CONTENT_TIMEOUT });
      await expect(passage.locator('mark').first()).toBeVisible();
      await waitForScrollIdle(app);
      await drawer.evaluate((element) => {
        for (const node of [element, ...Array.from(element.querySelectorAll<HTMLElement>('*'))]) {
          if (node.scrollTop > 0) node.scrollTop = 0;
        }
      });
      await waitForScrollIdle(app);
      if (await fullyInViewport(app, passage.locator('mark').first())) break;
      if (index < attempts - 1) {
        await app.keyboard.press('Escape');
        await expect(drawer).toBeHidden();
      }
    }
    await expect.soft(passage.locator('mark').first()).toBeInViewport();
    await snap(app, '11-source-drawer.png');
  });

  test('12 questions and answers with citations', async ({ app }) => {
    const caseId = await sampleCaseId(app);
    await open(app, casePath(caseId, 'qa'));
    const history = app.getByTestId('qa-history');
    const exchanges = history.getByTestId('qa-exchange');
    await expect(exchanges.first()).toBeVisible({ timeout: CONTENT_TIMEOUT });
    await expect(app.getByTestId('qa-pending')).toHaveCount(0);
    await expect.soft(exchanges).toHaveCount(3);
    await expect.soft(history.getByTestId('citation-chip').first()).toBeVisible();
    // A typed, unsent follow-up question shows the "ask" half of the feature.
    await app.getByTestId('qa-input').fill('Mikor kapta meg a Megrendelő a végszámlát?');
    // The last two answers and the question box: a viewport just tall enough for them, scrolled so
    // that the earlier answer starts right below the header.
    const first = exchanges.nth(Math.max(0, (await exchanges.count()) - 2));
    const form = app.getByTestId('qa-form');
    const top = await first.evaluate((element) => element.getBoundingClientRect().top + window.scrollY);
    const bottom = await form.evaluate((element) => element.getBoundingClientRect().bottom + window.scrollY);
    await app.setViewportSize({ width: 1440, height: Math.min(TALL + 400, Math.ceil(bottom - top + 76 + 16)) });
    try {
      await scrollToTop(app, first);
      await expect.soft(form).toBeInViewport({ ratio: 1 });
      await snap(app, '12-qa.png');
    } finally {
      await app.setViewportSize({ width: 1440, height: 900 });
    }
  });

  test('13 drafts tab', async ({ app }) => {
    const caseId = await sampleCaseId(app);
    await open(app, casePath(caseId, 'drafts'));
    const rows = app.getByTestId('draft-row');
    await expect(rows.first()).toBeVisible({ timeout: CONTENT_TIMEOUT });
    await expect(app.getByTestId('drafts-polling')).toHaveCount(0, { timeout: CONTENT_TIMEOUT });
    await expect.soft(rows).toHaveCount(2);
    await expect
      .soft(rows.filter({ hasText: /keresetlevél/i }))
      .toContainText(tr('drafts:version_short', { version: 3 }));
    await snap(app, '13-drafts.png', { clipTo: app.locator('table').filter({ has: rows.first() }), clipMargin: 48 });
  });

  test('14 draft editor with review flags', async ({ app }) => {
    const caseId = await sampleCaseId(app);
    const draftId = await revisedDraftId(app, caseId);
    // The current version (v3): editing enabled, and its opening "court" paragraph still carries the
    // [[HIÁNYZÓ: …]] marker with a review flag (the seed's manual edit filled in another marker).
    await open(app, draftPath(caseId, draftId));
    await expect(app.getByTestId('review-panel')).toBeVisible({ timeout: CONTENT_TIMEOUT });
    await expect(app.getByTestId('draft-section').first()).toBeVisible({ timeout: CONTENT_TIMEOUT });
    await expect(app.getByTestId('generation-banner')).toHaveCount(0);
    await expect(app.getByTestId('older-version-notice')).toHaveCount(0);
    await expect.soft(app.getByTestId('version-item')).toHaveCount(3);
    const opening = app.getByTestId('draft-section').first();
    await expect.soft(opening.getByTestId('draft-paragraph').first()).toHaveAttribute('data-flag', /^(review|no_source)$/);
    await expect.soft(opening.locator('mark[data-missing="true"]').first()).toBeInViewport();
    await snap(app, '14-draft-editor.png');
  });

  test('15 version comparison', async ({ app }) => {
    const caseId = await sampleCaseId(app);
    const draftId = await revisedDraftId(app, caseId);
    await open(app, draftPath(caseId, draftId));
    const history = app.getByTestId('version-history');
    await expect(history.getByTestId('version-item').first()).toBeVisible({ timeout: CONTENT_TIMEOUT });
    await history.getByRole('button', { name: tr('drafts:history.compare') }).click();
    const dialog = app.getByRole('dialog', { name: tr('drafts:diff.title') });
    await expect(dialog).toBeVisible();
    // Compare the first AI version with the current one (AI revision + manual edit).
    const from = dialog.getByLabel(tr('drafts:diff.from'));
    const to = dialog.getByLabel(tr('drafts:diff.to'));
    if ((await from.locator('option[value="1"]').count()) > 0 && (await to.inputValue()) !== '1') {
      await from.selectOption('1');
    }
    await expect(dialog.getByTestId('version-diff')).toBeVisible({ timeout: CONTENT_TIMEOUT });
    await expect.soft(dialog.getByTestId('diff-section')).toHaveCount(2); // AI revision + manual edit
    await expect.soft(dialog.locator('ins[data-diff="added"]').first()).toBeAttached();
    // A viewport tall enough for the whole dialog, so both changed sections are in the image.
    const contentHeight = await dialog.evaluate((element) => element.scrollHeight);
    await snap(app, '15-version-diff.png', { height: Math.min(Math.ceil(contentHeight) + 140, 3000) });
  });

  test('16 template list', async ({ app }) => {
    await open(app, '/templates');
    await expect(pageTitle(app, tr('templates:title'))).toBeVisible();
    await expect(app.getByTestId('template-row').first()).toBeVisible({ timeout: CONTENT_TIMEOUT });
    await expect.soft(app.getByTestId('template-row')).toHaveCount(4);
    await snap(app, '16-templates.png');
  });

  test('17 template editor', async ({ app }) => {
    await open(app, '/templates');
    const rows = app.getByTestId('template-row');
    await expect(rows.first()).toBeVisible({ timeout: CONTENT_TIMEOUT });
    const preferred = rows.filter({ hasText: /keresetlevél/i });
    const row = (await preferred.count()) > 0 ? preferred.first() : rows.first();
    const link = row.getByRole('link').first();
    const name = (await link.textContent())?.trim() ?? '';
    await link.click();
    await app.waitForURL(/\/templates\/[0-9a-f-]{36}$/);
    await expect(pageTitle(app, name)).toBeVisible({ timeout: CONTENT_TIMEOUT });
    await expect(app.getByTestId('template-section').first()).toBeVisible();
    await snap(app, '17-template-editor.png');
  });

  test('18 admin: users and invitations', async ({ app }) => {
    await open(app, '/admin/users');
    await expect(pageTitle(app, tr('admin:users.title'))).toBeVisible();
    await expect(app.getByTestId('user-row').first()).toBeVisible({ timeout: CONTENT_TIMEOUT });
    await expect(app.getByTestId('invitations-panel')).toBeVisible();
    await expect.soft(app.getByTestId('user-row')).toHaveCount(DEMO_USER_COUNT);
    await expect.soft(app.getByTestId('user-row').getByText(tr('admin:users.mfa_on'), { exact: true })).toHaveCount(1);
    await expect.soft(app.getByTestId('invitation-row').first()).toBeVisible();
    await snap(app, '18-admin-users.png', { fullPage: true });
  });

  test('19 admin: AI usage and costs', async ({ app }) => {
    await open(app, '/admin/usage');
    await expect(pageTitle(app, tr('admin:usage.title'))).toBeVisible();
    await expect(app.getByTestId('budget-card')).toBeVisible({ timeout: CONTENT_TIMEOUT });
    await expect(app.getByTestId('usage-kpis')).toBeVisible();
    // Amounts in the UI language's format (English: rupees with Indian grouping, "₹4,797.50").
    await expect.soft(app.getByTestId('budget-card')).toContainText(AMOUNT[inSet(RUN_LANGUAGE)]);
    const byDay = app.getByTestId('usage-by-day');
    await expect(byDay).toBeVisible();
    // The seed's illustrative usage history gives the cost chart (the default metric) its bars.
    await expect(
      byDay.getByRole('radiogroup', { name: tr('admin:usage.by_day.metric_label') }).getByRole('radio', {
        name: tr('admin:usage.by_day.metric_cost'),
      }),
    ).toBeChecked();
    await expect.soft(byDay.locator('.recharts-bar-rectangle').filter({ visible: true }).first()).toBeVisible();
    const byPurpose = app.getByTestId('usage-by-purpose');
    await expect(byPurpose).toBeVisible();
    await snap(app, '19-admin-usage.png', { clipTo: byPurpose });
  });

  test('20 admin: audit log', async ({ app }) => {
    await open(app, '/admin/audit');
    await expect(pageTitle(app, tr('admin:audit.title'))).toBeVisible();
    const rows = app.getByTestId('audit-row');
    await expect(rows.first()).toBeVisible({ timeout: CONTENT_TIMEOUT });
    await expect(app.getByTestId('audit-total')).toBeVisible();
    // The lawyer's work on the sample case (uploads, analyses, questions, drafts), not the
    // sign-ins and language switches of the screenshot runs.
    await app.getByRole('combobox', { name: tr('admin:audit.filters.actor'), exact: true }).click();
    // Options read "<name> (<e-mail>)".
    await app.getByRole('option', { name: new RegExp(`^${escapeRegExp(SEED_ACTOR)} \\(`) }).click();
    await expect(rows.first()).toContainText(SEED_ACTOR, { timeout: CONTENT_TIMEOUT });
    await expect.soft(rows.filter({ hasNotText: SEED_ACTOR })).toHaveCount(0);
    await snap(app, '20-admin-audit.png');
  });

  test('21 account security with the MFA setup step', async ({ app }) => {
    await open(app, '/account/security');
    await expect(pageTitle(app, tr('account:security.title'))).toBeVisible();
    const mfa = app.getByTestId('mfa-card');
    await expect(mfa.getByTestId('mfa-status')).toBeVisible({ timeout: CONTENT_TIMEOUT });
    await expect(app.getByTestId('sessions-card').getByTestId('session-row').first()).toBeVisible({
      timeout: CONTENT_TIMEOUT,
    });
    const start = mfa.getByRole('button', { name: tr('account:mfa.start') });
    if ((await start.count()) === 0) {
      // MFA already enabled for the account: the setup step cannot be shown.
      expect.soft(await start.count(), 'MFA should be off for the demo admin').toBe(1);
      await snap(app, '21-account-security.png', { fullPage: true });
      return;
    }
    await start.click();
    const setup = mfa.getByTestId('mfa-setup');
    await expect(setup.getByTestId('mfa-qr')).toBeVisible({ timeout: CONTENT_TIMEOUT });
    await expect(setup.getByTestId('mfa-secret')).toBeVisible();
    try {
      // Never publish an enrolment secret, not even a throw-away one of a demo account: both are
      // hidden and covered while the screenshot is taken.
      await snap(app, '21-account-security.png', {
        fullPage: true,
        cover: [
          { locator: setup.getByTestId('mfa-qr'), label: COVER_LABELS[inSet(RUN_LANGUAGE)].qr },
          { locator: setup.getByTestId('mfa-secret'), label: COVER_LABELS[inSet(RUN_LANGUAGE)].secret },
        ],
      });
    } finally {
      await setup.getByRole('button', { name: tr('account:mfa.cancel'), exact: true }).click();
      await expect(start).toBeVisible();
    }
  });

  test(`22 ${OTHER_LANGUAGE === 'hu' ? 'Hungarian' : 'English'} UI`, async ({ app }) => {
    const other = OTHER_LANGUAGE;
    const navCases = app.getByRole('link', { name: new RegExp(`^${escapeRegExp(tr('nav.cases', {}, other))}`) });
    try {
      if (other === 'hu') {
        // The dashboard after picking "Magyar" in the header dropdown: navigation, tiles and the
        // AI cost tile in Hungarian (number format included).
        await open(app, '/');
        await expect(app.getByRole('article', { name: SAMPLE_CASE_TITLE })).toBeVisible({ timeout: CONTENT_TIMEOUT });
        await ensureLanguage(app, other);
        await expect(pageTitle(app, tr('dashboard.title', {}, other))).toBeVisible();
        await expect(navCases.first()).toBeVisible();
        await expect(app.getByRole('article', { name: SAMPLE_CASE_TITLE })).toBeVisible({ timeout: CONTENT_TIMEOUT });
        await expect(app.getByTestId('ai-cost-tile')).toBeVisible();
        await expect.soft(app.getByTestId('ai-cost-tile')).toContainText(AMOUNT[inSet(other)]);
        await snap(app, OTHER_LANGUAGE_SHOT, { language: other });
      } else {
        // The case overview in English: navigation, case details and the five workflow steps (the
        // case data itself stays in the language of the documents).
        const caseId = await sampleCaseId(app);
        await open(app, casePath(caseId), other);
        await expect(pageTitle(app, SAMPLE_CASE_TITLE)).toBeVisible({ timeout: CONTENT_TIMEOUT });
        await expect(navCases.first()).toBeVisible();
        const workflow = app.getByTestId('workflow-progress');
        await expect(workflow).toBeVisible();
        await snap(app, OTHER_LANGUAGE_SHOT, { language: other, clipTo: workflow });
      }
    } finally {
      await ensureLanguage(app, RUN_LANGUAGE);
    }
  });

  test('23 language menu with the four selectable languages', async ({ browser }, testInfo) => {
    test.skip(RUN_LANGUAGE !== 'en', 'English set only');
    // A small detail shot: captured at 2× in its own browser context (and session), so it stays
    // sharp when a gallery scales it up.
    const page = await newSignedInPage(browser, testInfo.project.use, 2);
    try {
      await open(page, '/');
      await expect(pageTitle(page, tr('dashboard.title'))).toBeVisible();
      await expect(page.getByRole('article', { name: SAMPLE_CASE_TITLE })).toBeVisible({ timeout: CONTENT_TIMEOUT });
      const { listbox } = await openLanguageMenu(page);
      try {
        const option = (code: string): Locator =>
          listbox.getByRole('option', { name: new RegExp(`^${escapeRegExp(tr(`languages.${code}`))}`) });
        await expect(listbox.getByRole('option')).toHaveCount(4);
        await expect(option('en')).toHaveAttribute('aria-selected', 'true');
        await expect(option('hu')).not.toHaveAttribute('aria-disabled', 'true');
        // Hindi and Marathi are selectable, marked as machine-translated (the "MT" badge).
        for (const code of ['hi', 'mr']) {
          await expect(option(code)).not.toHaveAttribute('aria-disabled', 'true');
          await expect(option(code)).toContainText(tr('languages_review_badge'));
        }
        // The right-hand part of the header (demo badge, dropdown, theme toggle, user menu) and the
        // open list. The page content below the header is hidden for the shot: the small crop would
        // otherwise cut through the dashboard cards behind the list.
        const demoBadge = page.getByTestId('demo-badge');
        const anchors = [page.getByTestId('user-menu'), listbox];
        if (await demoBadge.isVisible()) anchors.unshift(demoBadge);
        await snap(page, '23-language-menu.png', {
          region: anchors,
          regionMargin: 16,
          hide: [page.locator('#main-content')],
          scale: 'device',
        });
      } finally {
        await page.keyboard.press('Escape');
        await expect(listbox).toHaveCount(0);
      }
      await expect(page.locator('html')).toHaveAttribute('lang', RUN_LANGUAGE);
    } finally {
      await closeSignedInPage(page);
    }
  });
});

/**
 * The second account of shots 24 to 26: the Indian demo firm's admin (English UI), signed in with
 * "Add another account". Name as seeded (`backend/verdictum/seed/data.py`, `ADMIN_C`).
 */
const SECOND_ACCOUNT = { email: DEMO_ADMIN_EMAIL.in, name: 'Adv. Meera Deshpande', firm: DEMO_IN.firmName };

test.describe('switching between signed-in accounts', () => {
  // One browser context and session for the three shots, in order: the second account is added in
  // `beforeAll`, so `--only 25` works as well, and the worker's signed-in page (shots 02 to 22)
  // never holds two accounts. At 2×, for the close-up of shot 25; shots 24 and 26 are taken at 1×.
  test.describe.configure({ mode: 'serial' });
  test.skip(RUN_LANGUAGE !== 'en', 'English set only');

  let page: Page;
  let adminName = '';

  test.beforeAll(async ({ browser }, testInfo) => {
    page = await newSignedInPage(browser, testInfo.project.use, 2);
    adminName = await page.evaluate(async () => {
      const me = (await (await fetch('/api/auth/me')).json()) as { full_name: string };
      return me.full_name;
    });
    expect(adminName, 'the demo admin has no name').not.toBe('');
    // "Add another account" with the Indian firm's admin (the India demo set of the seed must be loaded).
    await page.goto('/login/add');
    await expect(page.getByRole('heading', { name: tr('auth:login.add_title') })).toBeVisible({
      timeout: CONTENT_TIMEOUT,
    });
    await page.locator('input[name="email"]').fill(SECOND_ACCOUNT.email);
    await page.locator('input[name="password"]').fill(demoPassword());
    await page.locator('form button[type="submit"]').click();
    await expect(
      page.getByTestId('user-menu'),
      `Adding ${SECOND_ACCOUNT.email} failed: is the India demo set of the seed loaded?`,
    ).toContainText(SECOND_ACCOUNT.name, { timeout: CONTENT_TIMEOUT });
    // Back to the demo admin: the menu of shot 25 then offers the Indian firm's admin.
    await page.getByTestId('user-menu').click();
    await page.getByTestId('switch-account-item').filter({ hasText: adminName }).click();
    await expect(page.getByTestId('user-menu')).toContainText(adminName, { timeout: CONTENT_TIMEOUT });
  });

  test.afterAll(async () => {
    if (!page) return;
    // Sign out of both accounts; the context then closes (best effort, like every sign-out here).
    try {
      await page.goto('/');
      await page.getByTestId('user-menu').click({ timeout: 5_000 });
      await page.getByRole('menuitem', { name: tr('nav.logout_all') }).click({ timeout: 5_000 });
      await page.waitForURL(/\/login/, { timeout: 10_000 });
    } catch {
      // The sessions expire on their own.
    }
    await closeSignedInPage(page);
  });

  test('24 add another account page', async () => {
    await page.goto('/login/add');
    await expect(page.getByRole('heading', { name: tr('auth:login.add_title') })).toBeVisible({
      timeout: CONTENT_TIMEOUT,
    });
    await expect(page.getByText(tr('auth:login.add_subtitle', { name: adminName }))).toBeVisible();
    await expect(page.locator('input[name="email"]')).toBeEditable();
    await snap(page, '24-add-account.png');
  });

  test('25 user menu with the switch-account section', async () => {
    await open(page, '/');
    await expect(page.getByRole('article', { name: SAMPLE_CASE_TITLE })).toBeVisible({ timeout: CONTENT_TIMEOUT });
    await page.getByTestId('user-menu').click();
    const menu = page.getByRole('menu');
    try {
      await expect(menu.getByText(tr('nav.switch_account'))).toBeVisible();
      const other = menu.getByTestId('switch-account-item');
      await expect(other).toHaveCount(1);
      await expect(other).toContainText(SECOND_ACCOUNT.name);
      await expect(other).toContainText(SECOND_ACCOUNT.firm);
      await expect(menu.getByRole('menuitem', { name: tr('nav.add_account') })).toBeVisible();
      await expect(menu.getByRole('menuitem', { name: tr('nav.logout_all') })).toBeVisible();
      // The right-hand part of the header (demo badge, language dropdown, theme toggle, user menu) with
      // the open menu; the page content behind it is hidden, as in shot 23.
      const demoBadge = page.getByTestId('demo-badge');
      const anchors = [page.getByTestId('language-switch'), page.getByTestId('user-menu'), menu];
      if (await demoBadge.isVisible()) anchors.unshift(demoBadge);
      await snap(page, '25-account-switcher.png', {
        region: anchors,
        regionMargin: 16,
        hide: [page.locator('#main-content')],
        scale: 'device',
      });
    } finally {
      await page.keyboard.press('Escape');
      await expect(menu).toHaveCount(0);
    }
  });

  test('26 switched to the account of another firm', async () => {
    await open(page, '/');
    await page.getByTestId('user-menu').click();
    await page.getByTestId('switch-account-item').filter({ hasText: SECOND_ACCOUNT.name }).click();
    const notice = page
      .locator('.mantine-Notification-root')
      .filter({ hasText: tr('nav.signed_in_as', { name: SECOND_ACCOUNT.name, firm: SECOND_ACCOUNT.firm }) });
    await expect(notice).toBeVisible({ timeout: CONTENT_TIMEOUT });
    // The pointer rests on the notice (not on its close button), which pauses its auto-close timer.
    await notice.hover({ position: { x: 24, y: 16 } });
    await expect(page.getByTestId('user-menu')).toContainText(SECOND_ACCOUNT.name);
    await expect(page.getByRole('article', { name: DEMO_IN.caseTitle })).toBeVisible({ timeout: CONTENT_TIMEOUT });
    await snap(page, '26-account-switched.png', { keepNotifications: true });
    await expect(notice, 'the notice closed before the screenshot').toBeVisible();
  });
});
