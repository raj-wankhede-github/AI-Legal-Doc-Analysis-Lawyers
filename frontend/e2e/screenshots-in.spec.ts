/**
 * Screenshots of the Indian demo firm (`E2E_FIRM=in`; Deshpande & Associates, India legal profile,
 * the cheque dishonour case DA/2026/0138 with English, Hindi and Marathi documents). Drives the
 * real UI with the demo seed data and writes 1440 px wide PNGs (13: a 2× close-up of the header)
 * into `docs/images/screenshots-in/<lang>/`:
 *
 * - `en`: the full set 01-cases-list … 15-calendar;
 * - `hi`: 01-cases-list, 09-qa, 13-language-menu, 15-calendar;
 * - `mr`: 04-document-viewer-marathi, 06-search-devanagari, 11-draft-marathi, 14-hearings.
 *
 * 14 and 15 (2026-11-16, FU-45) show the hearing diary of the seeded bail application DA/2026/0129 (court
 * details and three hearings around the seed day; the admin owns it) and the Calendar page of the month.
 *
 * Tests outside the run language's set are not registered, so `--list` shows exactly the set.
 * Run against the local Docker stack (demo LLM provider, Tesseract with `hin` and `mar`) after
 * loading the demo seed:
 *
 *   cd frontend
 *   E2E_BASE_URL=http://localhost:8080 npm run screenshots:in         # English, full set
 *   E2E_BASE_URL=http://localhost:8080 npm run screenshots:in:hi      # Hindi subset
 *   E2E_BASE_URL=http://localhost:8080 npm run screenshots:in:mr      # Marathi subset
 *
 * Signs in through the login form as admin@deshpande-advocates.example (password: E2E_PASSWORD,
 * default = the seed's non-production demo password); the account must be a member of the sample
 * case. Every shot is its own test and starts with a full page load. Seed-dependent content is
 * checked with soft assertions: the screenshot is still written and the test is reported as failed.
 * The case data (documents, analyses, answers, drafts) keeps its own language in every set: it is
 * content, not UI text.
 *
 * Side effect on the demo account: the UI language is set to the run's language with the header
 * dropdown (saved on the account).
 */
import type { Page, TestDetails } from '@playwright/test';
import { RUN_FIRM } from './support/firm';
import { RUN_LANGUAGE, escapeRegExp, tr, type Language } from './support/i18n';
import {
  CONTENT_TIMEOUT,
  closeSignedInPage,
  expect,
  newSignedInPage,
  open,
  openLanguageMenu,
  scrollPageToTop,
  scrollToTop,
  snap,
  test,
} from './support/app';
import {
  DEMO_IN,
  caseDocuments,
  casePath,
  documentPath,
  draftPath,
  revisedDraftId,
  sampleCaseId,
  type DocumentRow,
  type SampleCaseRef,
} from './support/demo';

test.use({ colorScheme: 'light', reducedMotion: 'reduce' });
test.describe.configure({ mode: 'default', timeout: 90_000 });
test.skip(RUN_FIRM !== 'in', 'Screenshots of the Indian demo firm (E2E_FIRM=in)');

const SAMPLE: SampleCaseRef = { reference: DEMO_IN.caseReference, title: DEMO_IN.caseTitle };

/** The screenshots each language's set contains (design 6.2); `all` = 01 to 15. */
const SET: Readonly<Record<Language, readonly string[] | 'all'>> = {
  en: 'all',
  hi: ['01', '09', '13', '15'],
  mr: ['04', '06', '11', '14'],
  hu: [],
};

/** The bail application of the seed (`FIRM_C` of `backend/verdictum/seed/data.py`): court details and hearings. */
const DIARY_CASE: SampleCaseRef = { reference: 'DA/2026/0129', title: /^State v\. Amit Pawar/ };

type Body = Parameters<typeof test>[2];

/** Registers screenshot `id` ("04") only when it belongs to the run language's set. */
function shot(id: string, title: string, body: Body, details: TestDetails = {}): void {
  const set = SET[RUN_LANGUAGE];
  if (set !== 'all' && !set.includes(id)) return;
  test(`${id} ${title}`, details, body);
}

/** The page title (`PageHeader` renders it as the only level-2 heading). */
// Exact: the Cases page also has the heading of the search across cases (FU-35), *Search the documents of your
// cases*, which a substring match of *Cases* would also find.
const pageTitle = (page: Page, name: string | RegExp) => page.getByRole('heading', { level: 2, name, exact: true });

/** Viewport height of the analysis and Q&A shots: case header, tabs and the first results fit. */
const TALL = 1600;

/** A typed, unsent follow-up question in the run language (case content, not UI text). */
const FOLLOW_UP: Readonly<Record<Language, string>> = {
  en: 'Did the drawer reply to the notice within 15 days?',
  hi: 'क्या चेक जारी करने वाले ने 15 दिनों के भीतर नोटिस का उत्तर दिया?',
  mr: 'धनादेश देणाऱ्या व्यक्तीने 15 दिवसांत नोटिशीला उत्तर दिले का?',
  hu: '',
};

/** The document languages of the sample case (`samples/in/manifest.json`). */
const DOCUMENT_LANGUAGES: readonly [string, string][] = [
  [DEMO_IN.files.notice, 'en'],
  [DEMO_IN.files.receipt, 'hi'],
  [DEMO_IN.files.memo, 'mr'],
  [DEMO_IN.files.reply, 'mr'],
  [DEMO_IN.files.statement, 'en'],
];

function processed(documents: readonly DocumentRow[], filename: string): DocumentRow {
  const document = documents.find((candidate) => candidate.filename === filename && candidate.status === 'ready');
  if (!document) throw new Error(`${filename} is not a processed document of the sample case: run the demo seed`);
  return document;
}

test.describe('signed in as the admin of the Indian demo firm', () => {
  shot('01', 'cases list', async ({ app }) => {
    await open(app, '/cases');
    await expect(pageTitle(app, tr('cases:title'))).toBeVisible();
    await expect(app.getByTestId('case-row').filter({ hasText: DEMO_IN.caseReference })).toBeVisible({
      timeout: CONTENT_TIMEOUT,
    });
    await snap(app, '01-cases-list.png');
  });

  shot('02', 'case overview with the case language', async ({ app }) => {
    const caseId = await sampleCaseId(app, SAMPLE);
    await open(app, casePath(caseId));
    await expect(pageTitle(app, DEMO_IN.caseTitle)).toBeVisible({ timeout: CONTENT_TIMEOUT });
    await expect(app.getByTestId('case-details')).toBeVisible();
    await expect.soft(app.getByTestId('case-language-row')).toContainText(tr('common:content_languages.en'));
    await snap(app, '02-case-overview.png', { fullPage: true });
  });

  shot('03', 'documents with language badges and the OCR badge on the scan', async ({ app }) => {
    const caseId = await sampleCaseId(app, SAMPLE);
    await open(app, casePath(caseId, 'documents'));
    const rows = app.getByTestId('document-row');
    await expect(rows.first()).toBeVisible({ timeout: CONTENT_TIMEOUT });
    await expect(app.getByTestId('documents-polling')).toHaveCount(0, { timeout: CONTENT_TIMEOUT });
    await expect.soft(rows).toHaveCount(DEMO_IN.documentCount);
    await expect.soft(rows.locator('[data-status="ready"]')).toHaveCount(DEMO_IN.documentCount);
    for (const [filename, language] of DOCUMENT_LANGUAGES) {
      await expect
        .soft(rows.filter({ hasText: filename }).getByTestId('language-badge'))
        .toHaveAttribute('data-language', language);
    }
    await expect
      .soft(rows.filter({ hasText: DEMO_IN.files.memo }).getByText(tr('documents:ocr_badge'), { exact: true }))
      .toBeVisible();
    await snap(app, '03-documents.png', { fullPage: true });
  });

  shot('04', 'document viewer: the Marathi reply', async ({ app }) => {
    const caseId = await sampleCaseId(app, SAMPLE);
    const reply = processed(await caseDocuments(app, caseId), DEMO_IN.files.reply);
    // The reply's last block page: the signature and the full fictional-data notice, which every shot of a
    // document shows (design 5, WP11 step 6). Page 1 has only the "(काल्पनिक)" sender line.
    await open(app, `${documentPath(caseId, reply.id)}?page=${DEMO_IN.replyNotice.page}`);
    const text = app.getByTestId('page-text');
    await expect(text).toBeVisible({ timeout: CONTENT_TIMEOUT });
    await expect(text).toHaveAttribute('lang', 'mr');
    await expect.soft(text).toContainText(DEMO_IN.replyNotice.text);
    await expect
      .soft(app.getByTestId('document-language-bar').getByTestId('language-badge'))
      .toHaveAttribute('data-language', 'mr');
    await scrollPageToTop(app);
    await snap(app, '04-document-viewer-marathi.png', { fullPage: true });
  });

  shot('05', 'document viewer: the scanned Marathi return memo', async ({ app }) => {
    const caseId = await sampleCaseId(app, SAMPLE);
    const memo = processed(await caseDocuments(app, caseId), DEMO_IN.files.memo);
    expect.soft(memo.ocr_used, 'the memo should be read by Tesseract (mar+eng)').toBe(true);
    await open(app, documentPath(caseId, memo.id));
    await expect(app.getByRole('navigation', { name: tr('documents:viewer.pages_label') })).toBeVisible({
      timeout: CONTENT_TIMEOUT,
    });
    if (memo.ocr_used) {
      await expect.soft(app.getByTestId('ocr-confidence').first()).toBeVisible();
      // The cheque number, in the scan's English part (ocr_markers_all of the demo fixture).
      await expect.soft(app.getByTestId('page-text')).toContainText('004512');
    }
    await scrollPageToTop(app);
    await snap(app, '05-document-viewer-scan.png', { fullPage: true });
  });

  shot('06', 'search for a Devanagari term', async ({ app }) => {
    const caseId = await sampleCaseId(app, SAMPLE);
    await open(app, casePath(caseId, 'documents'));
    const form = app.getByRole('search', { name: tr('documents:search.title') });
    await form.getByRole('textbox', { name: tr('documents:search.label') }).fill(DEMO_IN.searchTerm);
    // `exact`: the clear button also contains the submit label.
    await form.getByRole('button', { name: tr('documents:search.submit'), exact: true }).click();
    const list = app.getByRole('list', { name: tr('documents:search.results_label') });
    const results = list.getByTestId('search-result');
    await expect(results.first()).toBeVisible({ timeout: CONTENT_TIMEOUT });
    await expect.soft(results.filter({ hasText: DEMO_IN.files.reply })).not.toHaveCount(0);
    const snippet = results.first().getByTestId('search-snippet');
    await expect.soft(snippet.locator('mark').first()).toBeVisible();
    await expect.soft(snippet).toHaveAttribute('lang', /^(mr|hi)$/);
    // From the top of the page (case header and tabs) to the end of the results.
    await snap(app, '06-search-devanagari.png', { clipTo: list, clipMargin: 44 });
  });

  for (const [number, step, file] of [
    ['07', 'facts', '07-analysis-facts.png'],
    ['08', 'evidence', '08-analysis-evidence.png'],
  ] as const) {
    shot(number, `analysis: ${step}`, async ({ app }) => {
      const caseId = await sampleCaseId(app, SAMPLE);
      await open(app, `${casePath(caseId, 'analysis')}?step=${step}`);
      const panel = app.getByTestId(`step-panel-${step}`);
      await expect(panel.getByTestId(`${step}-result`)).toBeVisible({ timeout: CONTENT_TIMEOUT });
      await expect(app.getByTestId('run-status')).toHaveCount(0);
      if (step === 'facts') await expect.soft(panel.getByTestId('sources-line').first()).toBeVisible();
      if (step === 'evidence') {
        // Tracking report, original memo, invoices, the supervisor's authority (design 5.5).
        await expect(panel.getByTestId('missing-evidence')).toBeVisible();
        await expect.soft(panel.getByTestId('missing-item').first()).toBeVisible();
      }
      await scrollPageToTop(app);
      await snap(app, file, { height: TALL });
    });
  }

  shot('09', 'questions and answers', async ({ app }) => {
    const caseId = await sampleCaseId(app, SAMPLE);
    await open(app, casePath(caseId, 'qa'));
    const history = app.getByTestId('qa-history');
    const exchanges = history.getByTestId('qa-exchange');
    await expect(exchanges.first()).toBeVisible({ timeout: CONTENT_TIMEOUT });
    await expect(app.getByTestId('qa-pending')).toHaveCount(0);
    await expect.soft(exchanges).toHaveCount(DEMO_IN.questionCount);
    await expect.soft(history.getByTestId('citation-chip').first()).toBeVisible();
    await app.getByTestId('qa-input').fill(FOLLOW_UP[RUN_LANGUAGE]);
    // The last two answers (the Marathi question among them) and the question box.
    const first = exchanges.nth(Math.max(0, (await exchanges.count()) - 2));
    const form = app.getByTestId('qa-form');
    const top = await first.evaluate((element) => element.getBoundingClientRect().top + window.scrollY);
    const bottom = await form.evaluate((element) => element.getBoundingClientRect().bottom + window.scrollY);
    await app.setViewportSize({ width: 1440, height: Math.min(TALL + 400, Math.ceil(bottom - top + 76 + 16)) });
    try {
      await scrollToTop(app, first);
      await expect.soft(form).toBeInViewport({ ratio: 1 });
      await snap(app, '09-qa.png');
    } finally {
      await app.setViewportSize({ width: 1440, height: 900 });
    }
  });

  shot('10', 'templates with starter templates and languages', async ({ app }) => {
    await open(app, '/templates');
    await expect(pageTitle(app, tr('templates:title'))).toBeVisible();
    const rows = app.getByTestId('template-row');
    await expect(rows.first()).toBeVisible({ timeout: CONTENT_TIMEOUT });
    await expect.soft(rows.getByTestId('starter-badge').first()).toBeVisible();
    await expect.soft(rows.locator('[data-testid="template-language"][data-language="mr"]').first()).toBeVisible();
    await snap(app, '10-templates-starter.png', { fullPage: true });
  });

  shot('11', 'the Marathi complaint draft', async ({ app }) => {
    const caseId = await sampleCaseId(app, SAMPLE);
    const draftId = await revisedDraftId(app, caseId, DEMO_IN.marathiDraft);
    await open(app, draftPath(caseId, draftId));
    await expect(app.getByTestId('review-panel')).toBeVisible({ timeout: CONTENT_TIMEOUT });
    await expect(app.getByTestId('draft-section').first()).toBeVisible({ timeout: CONTENT_TIMEOUT });
    await expect(app.getByTestId('generation-banner')).toHaveCount(0);
    await expect.soft(pageTitle(app, DEMO_IN.marathiDraft)).toBeVisible();
    await snap(app, '11-draft-marathi.png');
  });

  shot('12', 'firm settings with the legal profile', async ({ app }) => {
    await open(app, '/admin/settings');
    await expect(pageTitle(app, tr('admin:settings.title'))).toBeVisible();
    const profile = app.getByTestId('legal-profile-settings');
    await expect(profile).toBeVisible({ timeout: CONTENT_TIMEOUT });
    await expect
      .soft(profile.getByRole('combobox', { name: new RegExp(`^${escapeRegExp(tr('admin:settings.profile'))}`) }))
      .toHaveValue('in');
    await expect.soft(app.getByTestId('default-language')).toHaveValue('en');
    await snap(app, '12-firm-settings-profile.png', { clipTo: app.getByTestId('firm-settings') });
  });

  shot('13', 'language menu with the four selectable languages', async ({ browser }, testInfo) => {
    // A small detail shot: captured at 2× in its own browser context (and session).
    const page = await newSignedInPage(browser, testInfo.project.use, 2);
    try {
      await open(page, '/');
      await expect(pageTitle(page, tr('dashboard.title'))).toBeVisible();
      const { listbox } = await openLanguageMenu(page);
      try {
        const option = (code: string) =>
          listbox.getByRole('option', { name: new RegExp(`^${escapeRegExp(tr(`languages.${code}`))}`) });
        await expect(listbox.getByRole('option')).toHaveCount(4);
        await expect(option(RUN_LANGUAGE)).toHaveAttribute('aria-selected', 'true');
        for (const code of ['hi', 'mr']) {
          await expect(option(code)).not.toHaveAttribute('aria-disabled', 'true');
          await expect(option(code)).toContainText(tr('languages_review_badge'));
        }
        const demoBadge = page.getByTestId('demo-badge');
        const anchors = [page.getByTestId('user-menu'), listbox];
        if (await demoBadge.isVisible()) anchors.unshift(demoBadge);
        await snap(page, '13-language-menu.png', {
          region: anchors,
          regionMargin: 16,
          hide: [page.locator('#main-content')],
          scale: 'device',
        });
      } finally {
        await page.keyboard.press('Escape');
        await expect(listbox).toHaveCount(0);
      }
    } finally {
      await closeSignedInPage(page);
    }
  });

  shot('14', 'hearing diary of a case', async ({ app }) => {
    const caseId = await sampleCaseId(app, DIARY_CASE);
    await open(app, casePath(caseId, 'hearings'));
    await expect(app.getByTestId('next-hearing')).toBeVisible({ timeout: CONTENT_TIMEOUT });
    // The seed's three hearings: one past with its outcome, two coming (the next one with a time).
    await expect.soft(app.getByTestId('hearing-row')).toHaveCount(3);
    await expect.soft(app.getByTestId('hearing-outcome-text')).toHaveCount(1);
    await snap(app, '14-hearings.png', { fullPage: true });
  });

  shot('15', 'calendar of the month', async ({ app }) => {
    await open(app, '/calendar');
    await expect(app.getByRole('heading', { level: 2, name: tr('cases:calendar.title'), exact: true })).toBeVisible();
    await expect(app.getByTestId('calendar-month-label')).toBeVisible();
    // The seeded hearings lie around the seed day: most of them in this month.
    await expect.soft(app.getByTestId('agenda-item').first()).toBeVisible({ timeout: CONTENT_TIMEOUT });
    await snap(app, '15-calendar.png', { fullPage: true });
  });
});
