/**
 * Journeys 24 to 27: what firm A's administrator (Kovács & Társai) watches: the AI budget, the audit
 * log, the usage report and the background jobs. Each journey makes its own case (and deletes it),
 * so the sample case and journeys 02 to 06 are untouched.
 *
 * - 24: the "nearly used" budget notice. Below 90 % of the budget (85 %) the usage card warns
 *   ("Above 75%") and no page shows a notice; at 95 % (a budget just above the month's spend, the
 *   seed's illustrative usage) every page of the administrator shows "The monthly AI budget is nearly
 *   used up" with the spend in rupees and the links to the usage page and the budget, the usage card
 *   turns red ("Above 90%"), and AI work still runs: firm A's lawyer, who never sees the notice, gets
 *   an answer to a question on a case of their own. The budget is restored (read first). Without
 *   enough spend this month the notice cannot be reached: the journey is then reported as skipped,
 *   with the spend in the reason (the annotation `budget` records the spend it was checked with).
 * - 25: the audit log: its second page; narrowed by action, person and days (kept in the URL; each
 *   filter applied before the next is chosen), the journey's own entry with the way to its case; a
 *   range that ends before it starts refused (no request, the export disabled, `422` past the UI), a
 *   day without entries; *Export CSV* downloads exactly the filtered rows with the header row, and
 *   the export is audited with its filters and row count; *Clear filters*.
 * - 26: the usage report: firm A's lawyer asks one question on a new case, and the report lists it
 *   per user, case and purpose and among the recent calls at no cost (the demo provider), in
 *   rupees; the period picker (last month without it, a custom range refused when it ends before it
 *   starts, then today with it); the same amounts in US$ in Hungarian.
 * - 27: the job monitor: a Word file that passes the upload checks but cannot be read fails its
 *   processing job (`docx_unreadable`); the monitor lists it under *Failed* with its translated
 *   error, attempts and case, and lists the job of a readable file under *Succeeded* without a
 *   retry; *Retry* re-runs the failed job (audited) and it fails again for the same reason; the job
 *   that succeeded cannot be retried (`409 job_not_retryable`, `not_failed`); deleting the document
 *   removes its failed job, and a retry from a page that still lists it gets `404`: a notice says the
 *   job no longer exists and the row leaves the list.
 *
 * Limits per run: 24 and 26 send one AI request each as firm A's lawyer and upload one file each;
 * 27 uploads two files as firm A's admin; 25 exports the audit log once (30 per hour and user).
 */
import type { Page } from '@playwright/test';
import { CONTENT_TIMEOUT, ensureLanguage } from '../support/app';
import { SAMPLE_CASE_REFERENCE } from '../support/demo';
import { escapeRegExp, tr } from '../support/i18n';
import {
  api,
  apiJson,
  apiResponse,
  cleanUpCase,
  closePage,
  createCaseViaApi,
  deferCleanup,
  deferFirmSettingsRestore,
  dismissNotifications,
  downloadBytes,
  errorCodeOf,
  expect,
  failOnRateLimit,
  findCase,
  formField,
  me,
  monthlyBudget,
  monthToDateSpend,
  newSignedInPage,
  nextFrames,
  notificationWith,
  openCase,
  pageHeading,
  recordRequests,
  restoreUiLanguage,
  runCleanup,
  runDeferredCleanups,
  settleCleanup,
  signInAs,
  test,
  trySignOut,
  uniqueName,
  updateFirmSettings,
  uploadDocument,
  uploadDocuments,
  usageReport,
  waitForDocuments,
  waitForDownload,
} from './support';
import {
  auditIds,
  auditLog,
  cents,
  dayText,
  FIRM_A_ADMIN,
  FIRM_A_LAWYER,
  firstOfPreviousMonth,
  hungarianUsdText,
  newAuditEntries,
  openAdminPage,
  parseCsv,
  pickDay,
  rateText,
  rupeesText,
  SEEDED_LOCALE,
  shiftDay,
  unreadableDocx,
  usdInrRate,
  utcDay,
} from './support-g2';

// A failed, timed-out or interrupted journey still gets the budget and the UI language back (see
// `deferCleanup`); the cases are deleted in each test's `finally`.
test.afterEach(({ browser }) => runDeferredCleanups(browser));

/** A small Word file of the Hungarian sample case (no OCR), for a case that needs a processed document. */
const SMALL_DOCUMENT = '02_atadas_atveteli_jegyzokonyv.docx';

/** Background AI work with the demo provider (a Q&A answer on a cold stack). */
const AI_TIMEOUT = 120_000;

/**
 * Asks `question` on the Q&A tab of the open case and waits for the answer (`200`, the new exchange
 * shown). One AI request (30 per hour and user).
 */
async function askQuestion(page: Page, caseId: string, question: string): Promise<void> {
  const tab = page.getByTestId('qa-tab');
  const field = tab.getByRole('textbox', { name: tr('qa:question_label'), exact: true });
  await expect(field).toBeVisible({ timeout: CONTENT_TIMEOUT });
  await field.fill(question);
  const [answered] = await Promise.all([
    page.waitForResponse(
      (response) =>
        response.request().method() === 'POST' && new URL(response.url()).pathname === `/api/cases/${caseId}/qa`,
      { timeout: AI_TIMEOUT },
    ),
    tab.getByRole('button', { name: tr('qa:ask'), exact: true }).click(),
  ]);
  failOnRateLimit('The question', 'ai', answered.status(), answered.headers()['retry-after']);
  expect(answered.status(), 'POST /qa').toBe(200);
  const { id } = (await answered.json()) as { id: string };
  await expect(page.locator(`[data-testid="qa-exchange"][data-exchange-id="${id}"]`)).toBeVisible({
    timeout: CONTENT_TIMEOUT,
  });
}

/** A case of `page`'s account with a reference number and one processed document (the sample Word file). */
async function caseWithDocument(page: Page, prefix: string): Promise<{ id: string; title: string; reference: string }> {
  const reference = uniqueName(prefix);
  const created = await createCaseViaApi(page, { title: `End-to-end ${reference}`, reference_no: reference });
  await uploadDocuments(page, created.id, [SMALL_DOCUMENT]);
  await waitForDocuments(page, created.id, [SMALL_DOCUMENT]);
  return { id: created.id, title: created.title, reference };
}

/**
 * Opens `path` with a full page load and waits until the administrators' current-month usage (which
 * the budget notice reads) has arrived and rendered.
 */
async function openWithBudget(page: Page, path: string): Promise<void> {
  await Promise.all([
    page.waitForResponse(
      (response) =>
        response.request().method() === 'GET' &&
        new URL(response.url()).pathname === '/api/admin/usage' &&
        new URL(response.url()).search === '',
      { timeout: CONTENT_TIMEOUT },
    ),
    page.goto(path),
  ]);
  await expect(page.getByTestId('user-menu')).toBeVisible({ timeout: CONTENT_TIMEOUT });
  await nextFrames(page);
}

// ---------------------------------------------------------------------------------------------
// 24 The "nearly used" budget notice
// ---------------------------------------------------------------------------------------------

/** The smallest month-to-date spend (US$) at which a budget in whole cents reaches 90 % but not 100 %. */
const MIN_SPEND_USD = 0.5;
/** Firm A's monthly AI budget in the seed (`FIRM_A` of `backend/verdictum/seed/data.py`): US$50.00. */
const FIRM_A_SEED_BUDGET = 50;
const RESTORE_BUDGET_24 = '24 firm A budget';

test('24 nearly used AI budget notice', async ({ page, browser }) => {
  await signInAs(page, FIRM_A_ADMIN);
  // Set inside a step: kept in an object so that the `finally` sees the assignment.
  const opened: { lawyer: Page | null; caseId: string | null } = { lawyer: null, caseId: null };
  try {
    const spent = await monthToDateSpend(page);
    const warningBudget = cents(spent / 0.85);
    const nearlyUsedBudget = Math.ceil((spent / 0.95) * 100) / 100;
    let previous = await monthlyBudget(page);
    if (spent > 0 && (previous === warningBudget || previous === nearlyUsedBudget)) {
      // Left by a run killed outright: back to the seed's budget first.
      test.info().annotations.push({ type: 'cleanup', description: `firm A's budget was US$${previous}; reset first` });
      await updateFirmSettings(page, { monthly_ai_budget_usd: FIRM_A_SEED_BUDGET });
      previous = FIRM_A_SEED_BUDGET;
    }
    // Without enough spend this month (the seed's illustrative usage lies in an earlier month, as on the first
    // working day of a UTC month, or the seed ran with --no-history) the notice cannot be reached: reported as
    // skipped, not passed.
    test.skip(
      spent < MIN_SPEND_USD,
      `the nearly-used notice needs a month-to-date spend of US$${MIN_SPEND_USD.toFixed(2)}; firm A spent only ` +
        `US$${spent.toFixed(2)} this month`,
    );
    test.info().annotations.push({ type: 'budget', description: `checked with firm A's spend of US$${spent.toFixed(2)}` });
    const rate = await usdInrRate(page);
    const sample = await findCase(page, SAMPLE_CASE_REFERENCE);
    const notice = page.getByTestId('admin-budget-notice');
    const card = page.getByTestId('budget-card');
    deferFirmSettingsRestore(
      RESTORE_BUDGET_24,
      FIRM_A_ADMIN,
      { monthly_ai_budget_usd: previous },
      `firm A's budget back to ${String(previous)}`,
    );

    await test.step('at 85 % the usage card warns, and no page shows a notice', async () => {
      const budget = warningBudget;
      await updateFirmSettings(page, { monthly_ai_budget_usd: budget });
      await openWithBudget(page, '/admin/usage');
      await expect(card).toHaveAttribute('data-level', 'warning', { timeout: CONTENT_TIMEOUT });
      await expect(card.getByTestId('budget-level')).toHaveText(tr('admin:usage.budget.level.warning'));
      await expect(card).toContainText(tr('admin:usage.budget.percent', { percent: Math.round((spent / budget) * 100) }));
      await expect(notice).toHaveCount(0);
      await openWithBudget(page, '/');
      await expect(pageHeading(page, tr('dashboard.title'))).toBeVisible();
      await expect(notice).toHaveCount(0);
    });

    await test.step('at 95 % the administrators see the notice on every page', async () => {
      const budget = nearlyUsedBudget;
      const percent = (spent / budget) * 100;
      expect(percent, 'the share of the budget used').toBeGreaterThanOrEqual(90);
      expect(percent).toBeLessThan(100);
      await updateFirmSettings(page, { monthly_ai_budget_usd: budget });
      const text = tr('admin:usage.budget.notice.nearly_used_text', {
        percent: Math.floor(percent),
        spent: await rupeesText(page, spent, rate),
        limit: await rupeesText(page, budget, rate),
      });
      for (const path of ['/', `/cases/${sample.id}`, '/admin/usage']) {
        await openWithBudget(page, path);
        await expect(notice, `the notice on ${path}`).toHaveAttribute('data-notice', 'nearly_used');
        // A status, not an alert: AI work still runs.
        await expect(notice).toHaveAttribute('role', 'status');
        await expect(notice).toContainText(tr('admin:usage.budget.notice.nearly_used_title'));
        await expect(notice).toContainText(text);
        await expect(notice.getByRole('link', { name: tr('nav.admin_usage'), exact: true })).toHaveAttribute(
          'href',
          '/admin/usage',
        );
      }
      await expect(card).toHaveAttribute('data-level', 'critical');
      await expect(card.getByTestId('budget-level')).toHaveText(tr('admin:usage.budget.level.critical'));
      await expect(card).not.toContainText(tr('admin:usage.budget.exceeded'));
      expect((await me(page)).firm.ai_available, 'AI work is still available').toBe(true);
      // The notice leads to the budget.
      await notice.getByRole('link', { name: tr('admin:usage.budget.manage'), exact: true }).click();
      await expect(pageHeading(page, tr('admin:settings.title'))).toBeVisible({ timeout: CONTENT_TIMEOUT });
    });

    await test.step('a lawyer sees no notice, and AI work still runs', async () => {
      const lawyer = await newSignedInPage(browser, FIRM_A_LAWYER);
      opened.lawyer = lawyer;
      const usageRequests = recordRequests(lawyer, 'GET', '/api/admin/usage');
      const created = await caseWithDocument(lawyer, 'E2E-NOTICE');
      opened.caseId = created.id;
      await openCase(lawyer, created.reference, 'qa');
      await expect(lawyer.getByTestId('qa-tab').getByTestId('ai-paused-notice')).toHaveCount(0);
      await askQuestion(lawyer, created.id, tr('qa:examples.handover'));
      await expect(lawyer.getByTestId('admin-budget-notice')).toHaveCount(0);
      expect(usageRequests, "a lawyer's pages asked for the firm's usage").toEqual([]);
    });

    await test.step('the budget restored: the notice is gone', async () => {
      await runCleanup(page, RESTORE_BUDGET_24);
      expect(await monthlyBudget(page)).toBe(previous);
      await openWithBudget(page, '/');
      await expect(pageHeading(page, tr('dashboard.title'))).toBeVisible();
      await expect(page.locator('[data-testid="admin-budget-notice"][data-notice="nearly_used"]')).toHaveCount(0);
    });
  } finally {
    if (opened.lawyer) {
      await cleanUpCase(opened.lawyer, opened.caseId);
      await closePage(opened.lawyer);
    }
    await trySignOut(page);
  }
});

// ---------------------------------------------------------------------------------------------
// 25 Audit log: filters and the CSV export
// ---------------------------------------------------------------------------------------------

/**
 * Runs `action` (choosing a filter) and waits for the audit page's request of the log with exactly
 * `filters` (the page has applied them; a second filter chosen while the first is still being applied
 * would be chosen on the old filters).
 */
async function auditListed(
  page: Page,
  filters: Record<string, string>,
  action: () => Promise<unknown>,
  offset = 0,
): Promise<void> {
  const wanted = JSON.stringify(Object.entries(filters).sort());
  await Promise.all([
    page.waitForResponse(
      (response) => {
        const url = new URL(response.url());
        if (response.request().method() !== 'GET' || url.pathname !== '/api/admin/audit') return false;
        if (url.searchParams.get('offset') !== String(offset)) return false;
        const params = [...url.searchParams.entries()].filter(([name]) => name !== 'limit' && name !== 'offset');
        return JSON.stringify(params.sort()) === wanted;
      },
      { timeout: CONTENT_TIMEOUT },
    ),
    action(),
  ]);
}

/** The columns of the CSV export (`CSV_COLUMNS` of `services/admin/audit.py`). */
const AUDIT_CSV_COLUMNS = [
  'created_at',
  'action',
  'actor_email',
  'target_type',
  'target_id',
  'case_id',
  'ip',
  'details_json',
];

test('25 audit log filters and CSV export', async ({ page }) => {
  await signInAs(page, FIRM_A_ADMIN);
  let caseId: string | null = null;
  try {
    const account = await me(page);
    // An entry of the journey's own: the case it creates (case.created by the admin).
    const created = await createCaseViaApi(page, { title: uniqueName('E2E audit case') });
    caseId = created.id;
    const entry = (await auditLog(page, { action: 'case.created', actor_id: account.id, limit: 20 })).items.find(
      (item) => item.target_id === created.id,
    );
    if (!entry) throw new Error('No case.created entry for the case the journey created');
    const day = utcDay(entry.created_at);
    const filters = page.getByTestId('audit-filters');
    const actionField = formField(filters, tr('admin:audit.filters.action'));
    const actorField = formField(filters, tr('admin:audit.filters.actor'));
    const actorOption = `${account.full_name} (${account.email})`;
    let expectedTotal = 0;

    await test.step('narrowed by action, person and days; the URL keeps the filters', async () => {
      const unfiltered = (await auditLog(page, { limit: 1 })).total;
      await openAdminPage(page, 'audit');
      await expect(page.getByTestId('audit-total')).toHaveText(tr('pagination.total', { count: unfiltered }), {
        timeout: CONTENT_TIMEOUT,
      });
      // 50 entries per page: the second page has the rest (the demo seed and the run give more than 50).
      if (unfiltered > 50) {
        const pages = page.getByRole('navigation', { name: tr('admin:audit.pagination'), exact: true });
        await auditListed(page, {}, () => pages.getByRole('button', { name: '2', exact: true }).click(), 50);
        await expect(page).toHaveURL(/[?&]page=2(&|$)/);
        await expect(page.getByTestId('audit-row')).toHaveCount(Math.min(50, unfiltered - 50));
        await pages.getByRole('button', { name: '1', exact: true }).click();
        await expect(page).not.toHaveURL(/[?&]page=/);
        await expect(page.getByTestId('audit-row')).toHaveCount(50);
      }
      // Each filter is applied (the page asks for the narrower log) before the next one is chosen.
      await actionField.click();
      await auditListed(page, { action: 'case.' }, () =>
        page.getByRole('option', { name: `${tr('admin:audit.prefixes.case')} (case.)`, exact: true }).click(),
      );
      await expect(page).toHaveURL(/[?&]action=case\.(&|$)/);
      await expect(actionField).toHaveValue(`${tr('admin:audit.prefixes.case')} (case.)`);
      await actorField.fill(account.full_name.split(' ').pop() ?? account.full_name);
      await auditListed(page, { action: 'case.', actor_id: account.id }, () =>
        page.getByRole('option', { name: actorOption, exact: true }).click(),
      );
      await expect(page).toHaveURL(new RegExp(`[?&]actor=${account.id}(&|$)`));
      await auditListed(page, { action: 'case.', actor_id: account.id, from: day }, () =>
        pickDay(page, formField(filters, tr('admin:audit.filters.from')), tr('admin:audit.filters.from'), day),
      );
      await auditListed(page, { action: 'case.', actor_id: account.id, from: day, to: day }, () =>
        pickDay(page, formField(filters, tr('admin:audit.filters.to')), tr('admin:audit.filters.to'), day),
      );
      await expect(page).toHaveURL(new RegExp(`[?]action=case[.]&actor=${account.id}&from=${day}&to=${day}$`));
      await expect(filters.getByText(tr('admin:audit.filters.utc_hint'), { exact: true })).toBeVisible();

      const expected = await auditLog(page, { action: 'case.', actor_id: account.id, from: day, to: day, limit: 50 });
      expectedTotal = expected.total;
      expect(expectedTotal, 'the filtered log is smaller than the whole log').toBeLessThan(unfiltered);
      await expect(page.getByTestId('audit-total')).toHaveText(tr('pagination.total', { count: expectedTotal }));
      const rows = page.getByTestId('audit-row');
      await expect(rows).toHaveCount(Math.min(50, expectedTotal));
      for (const action of await rows.evaluateAll((items) => items.map((item) => item.getAttribute('data-action') ?? ''))) {
        expect(action, 'a row outside the action filter').toMatch(/^case\./);
      }
      for (const text of await rows.allInnerTexts()) expect(text, 'a row of another person').toContain(account.email);
      // The journey's own entry, with its details and the way to the case.
      const own = page
        .locator('[data-testid="audit-row"][data-action="case.created"]')
        .filter({ hasText: created.id.slice(0, 8) });
      await expect(own).toHaveCount(1);
      await expect(own).toContainText(tr('admin:audit.actions.case_created'));
      await own.getByRole('button', { name: tr('admin:audit.show_details'), exact: true }).click();
      const details = page.getByTestId('audit-details-row');
      await expect(details.getByRole('link', { name: tr('admin:audit.open_case'), exact: true })).toHaveAttribute(
        'href',
        `/cases/${created.id}`,
      );
    });

    await test.step('a range that ends before it starts, and a day without entries', async () => {
      const audits = recordRequests(page, 'GET', '/api/admin/audit');
      await page.goto(`/admin/audit?action=case.&from=${shiftDay(day, 1)}&to=${day}`);
      await expect(filters.getByRole('alert')).toHaveText(tr('admin:audit.filters.range_errors.after_to'), {
        timeout: CONTENT_TIMEOUT,
      });
      await expect(page.getByTestId('audit-export-link')).toHaveAttribute('aria-disabled', 'true');
      await expect(page.getByTestId('audit-row')).toHaveCount(0);
      await nextFrames(page);
      expect(audits, 'the page asked for an invalid range').toEqual([]);
      const refused = await api(page, `/api/admin/audit?from=${shiftDay(day, 1)}&to=${day}`);
      expect(refused.status, 'GET /api/admin/audit with from after to').toBe(422);

      await page.goto('/admin/audit?action=case.&from=2999-12-31&to=2999-12-31');
      await expect(page.getByText(tr('admin:audit.empty'), { exact: true })).toBeVisible({ timeout: CONTENT_TIMEOUT });
    });

    await test.step('Export CSV: the filtered rows with the header row', async () => {
      await page.goto(`/admin/audit?action=case.&actor=${account.id}&from=${day}&to=${day}`);
      await expect(page.getByTestId('audit-total')).toHaveText(tr('pagination.total', { count: expectedTotal }), {
        timeout: CONTENT_TIMEOUT,
      });
      const exportsBefore = await auditIds(page, 'audit.exported');
      const link = page.getByTestId('audit-export-link');
      await expect(link).toHaveAttribute('aria-disabled', 'false');
      await dismissNotifications(page);
      const download = await waitForDownload(page, () => link.click());
      expect(download.suggestedFilename()).toMatch(/^verdictum-audit-\d{8}-\d{6}\.csv$/);
      const text = (await downloadBytes(download)).toString('utf8');
      expect(text.startsWith('﻿'), 'the CSV starts with a byte order mark (UTF-8 for spreadsheets)').toBe(true);
      const [header, ...rows] = parseCsv(text);
      expect(header).toEqual(AUDIT_CSV_COLUMNS);
      expect(rows, 'the export has the filtered rows, no more').toHaveLength(expectedTotal);
      for (const row of rows) {
        expect(row[1], 'action').toMatch(/^case\./);
        expect(row[2], 'actor_email').toBe(account.email);
        expect(row[0]?.slice(0, 10), 'created_at').toBe(day);
      }
      const ownRows = rows.filter((row) => row[1] === 'case.created' && row[4] === created.id && row[5] === created.id);
      expect(ownRows, "the journey's own entry").toHaveLength(1);
      await expect(notificationWith(page, tr('admin:audit.export_done'))).toBeVisible();

      // The export is audited with its filters and row count (and is not part of its own file).
      const [exported, ...more] = await newAuditEntries(page, 'audit.exported', exportsBefore);
      expect(more, 'one audit.exported entry for one export').toEqual([]);
      expect(exported?.actor?.email).toBe(account.email);
      expect(exported?.details).toEqual({
        filters: { action: 'case.', actor_id: account.id, from: day, to: day },
        rows: expectedTotal,
      });
      await actionField.click();
      await page.getByRole('option', { name: `${tr('admin:audit.prefixes.audit')} (audit.)`, exact: true }).click();
      const newest = page.getByTestId('audit-row').first();
      await expect(newest).toHaveAttribute('data-action', 'audit.exported');
      await expect(newest).toContainText(tr('admin:audit.actions.audit_exported'));
      await expect(newest).toContainText(tr('admin:audit.targets.audit_log'));
    });

    await test.step('Clear filters', async () => {
      await filters.getByRole('button', { name: tr('admin:audit.filters.clear'), exact: true }).click();
      await expect(page).toHaveURL(/\/admin\/audit$/);
      await expect(actionField).toHaveValue('');
      await expect(filters.getByRole('button', { name: tr('admin:audit.filters.clear'), exact: true })).toBeDisabled();
      const total = (await auditLog(page, { limit: 1 })).total;
      await expect(page.getByTestId('audit-total')).toHaveText(tr('pagination.total', { count: total }));
    });
  } finally {
    await cleanUpCase(page, caseId);
    await trySignOut(page);
  }
});

// ---------------------------------------------------------------------------------------------
// 26 Usage and costs
// ---------------------------------------------------------------------------------------------

/** The name of firm A's lawyer in the seed. */
const LAWYER_NAME = 'Dr. Szabó Péter';
const RESTORE_LANGUAGE_26 = '26 firm A admin language';

/** The row of a breakdown table (by user, by case) whose first cell names `name`, after *Show all*. */
async function breakdownRow(page: Page, testId: string, name: string) {
  const table = page.getByTestId(testId);
  const showAllPrefix = tr('admin:usage.show_all', { count: '{count}' }).split('{count}')[0] ?? '';
  const showAll = table.getByRole('button', { name: new RegExp(`^${escapeRegExp(showAllPrefix)}`) });
  if ((await showAll.count()) > 0) await showAll.click();
  return table.getByRole('row').filter({ hasText: name });
}

test('26 usage and costs per user, case and purpose', async ({ page, browser }) => {
  const lawyer = await newSignedInPage(browser, FIRM_A_LAWYER);
  let caseId: string | null = null;
  try {
    // One question on a case of the lawyer's own: a usage row at no cost (the demo provider).
    const created = await caseWithDocument(lawyer, 'E2E-USAGE');
    caseId = created.id;
    await openCase(lawyer, created.reference, 'qa');
    await askQuestion(lawyer, created.id, tr('qa:examples.defects'));

    await signInAs(page, FIRM_A_ADMIN);
    const rate = await usdInrRate(page);
    const today = utcDay();
    const monthStart = `${today.slice(0, 8)}01`;
    const period = page.getByTestId('usage-period');
    const caseRow = (): ReturnType<typeof breakdownRow> => breakdownRow(page, 'usage-by-case', created.title);

    await test.step('this month: the question per user, case and purpose, at no cost', async () => {
      const report = await usageReport(page);
      const byCase = report.by_case.find((item) => item.case?.id === created.id);
      expect(byCase, 'the new case in the report').toBeDefined();
      expect(byCase?.runs).toBe(1);
      expect(Number(byCase?.cost_usd)).toBe(0);
      expect(report.by_user.find((item) => item.user?.email === FIRM_A_LAWYER)?.runs ?? 0).toBeGreaterThanOrEqual(1);
      expect(report.by_purpose.find((item) => item.purpose === 'qa')?.runs ?? 0).toBeGreaterThanOrEqual(1);

      await openAdminPage(page, 'usage');
      await expect(period).toHaveText(
        tr('admin:usage.period.range', { from: await dayText(page, monthStart), to: await dayText(page, today) }),
      );
      await expect(page.getByTestId('usage-rate-hint')).toHaveText(
        tr('admin:money.rate_hint', { rate: await rateText(page, rate) }),
      );
      const zero = await rupeesText(page, 0, rate);
      const row = await caseRow();
      await expect(row).toHaveCount(1);
      await expect(row.getByRole('link', { name: created.title, exact: true })).toHaveAttribute(
        'href',
        `/cases/${created.id}`,
      );
      // Calls and cost (the share column depends on the other cases' costs).
      await expect(row.getByRole('cell').nth(1)).toHaveText('1');
      await expect(row.getByRole('cell').nth(2)).toHaveText(zero);
      const userRow = await breakdownRow(page, 'usage-by-user', FIRM_A_LAWYER);
      await expect(userRow).toContainText(LAWYER_NAME);
      await expect(page.getByTestId('usage-by-purpose')).toContainText(tr('admin:usage.purposes.qa'));
      // The newest call: the question, by the lawyer, on the case, OK, no cost.
      const call = page.getByTestId('usage-call-row').filter({ hasText: created.title });
      await expect(call).toHaveCount(1);
      await expect(call).toHaveAttribute('data-status', 'ok');
      await expect(call).toContainText(tr('admin:usage.purposes.qa'));
      await expect(call).toContainText(LAWYER_NAME);
      await expect(call).toContainText(zero);
    });

    await test.step('the period picker: last month, a refused range, today', async () => {
      const picker = page.getByTestId('usage-period-picker');
      const select = formField(picker, tr('admin:usage.period.label'));
      const lastMonthStart = firstOfPreviousMonth(today);
      const lastMonthEnd = shiftDay(monthStart, -1);
      await select.selectOption('last_month');
      await expect(period).toHaveText(
        tr('admin:usage.period.range', {
          from: await dayText(page, lastMonthStart),
          to: await dayText(page, lastMonthEnd),
        }),
        { timeout: CONTENT_TIMEOUT },
      );
      await expect(page.getByTestId('usage-by-case').getByRole('row').filter({ hasText: created.title })).toHaveCount(0);
      const lastMonth = await usageReport(page, { from: lastMonthStart, to: lastMonthEnd });
      expect(lastMonth.by_case.some((item) => item.case?.id === created.id), 'the new case in last month').toBe(false);

      await select.selectOption('custom');
      const form = picker.getByRole('form', { name: tr('admin:usage.period.custom'), exact: true });
      const from = formField(form, tr('admin:usage.period.from'));
      const to = formField(form, tr('admin:usage.period.to'));
      const apply = form.getByRole('button', { name: tr('admin:usage.period.apply'), exact: true });
      const reports = recordRequests(page, 'GET', '/api/admin/usage');
      await pickDay(page, from, tr('admin:usage.period.from'), today);
      await pickDay(page, to, tr('admin:usage.period.to'), lastMonthStart);
      await apply.click();
      await expect(picker.getByRole('alert')).toHaveText(tr('admin:usage.period.errors.after_to'));
      await nextFrames(page);
      expect(reports, 'a refused range was requested').toEqual([]);
      const refused = await api(page, `/api/admin/usage?from=${today}&to=${lastMonthStart}`);
      expect(refused.status, 'GET /api/admin/usage with from after to').toBe(422);

      await pickDay(page, to, tr('admin:usage.period.to'), today);
      await apply.click();
      await expect(picker.getByRole('alert')).toHaveCount(0);
      const todayText = await dayText(page, today);
      await expect(period).toHaveText(tr('admin:usage.period.range', { from: todayText, to: todayText }), {
        timeout: CONTENT_TIMEOUT,
      });
      await expect(await caseRow()).toHaveCount(1);
    });

    await test.step('Hungarian: the same report in US$', async () => {
      deferCleanup(RESTORE_LANGUAGE_26, FIRM_A_ADMIN, `the UI language of ${FIRM_A_ADMIN} back to ${SEEDED_LOCALE}`, (p) =>
        restoreUiLanguage(p, SEEDED_LOCALE),
      );
      await ensureLanguage(page, 'hu');
      await expect(pageHeading(page, tr('admin:usage.title', {}, 'hu'))).toBeVisible();
      await expect(page.getByTestId('usage-rate-hint')).toHaveCount(0);
      const row = page.getByTestId('usage-by-case').getByRole('row').filter({ hasText: created.title });
      await expect(row).toContainText(await hungarianUsdText(page, 0, 4));
      const shown = await usageReport(page, { from: today, to: today });
      const cost = Number(shown.totals.cost_usd);
      await expect(page.getByTestId('kpi-cost-value')).toHaveText(await hungarianUsdText(page, cost));
      await ensureLanguage(page, SEEDED_LOCALE);
      expect((await me(page)).locale).toBe(SEEDED_LOCALE);
      settleCleanup(RESTORE_LANGUAGE_26);
      await expect(page.getByTestId('kpi-cost-value')).toHaveText(await rupeesText(page, cost, rate));
    });
  } finally {
    await cleanUpCase(lawyer, caseId);
    await closePage(lawyer);
    await trySignOut(page);
  }
});

// ---------------------------------------------------------------------------------------------
// 27 Job monitor: a failed processing job retried
// ---------------------------------------------------------------------------------------------

/** A row of `GET /api/admin/jobs`. */
interface AdminJob {
  id: string;
  kind: string;
  status: 'queued' | 'running' | 'succeeded' | 'failed';
  attempts: number;
  max_attempts: number;
  last_error: string | null;
  case_id: string | null;
  finished_at: string | null;
}

/** The firm's jobs (newest first), filtered. */
async function adminJobs(page: Page, query: string): Promise<AdminJob[]> {
  return (await apiJson<{ items: AdminJob[] }>(page, `/api/admin/jobs?${query}`)).items;
}

/**
 * Waits until the job list shows rows of `status` only (the list keeps the previous tab's rows until
 * the filtered page has arrived).
 */
async function expectOnlyJobs(page: Page, status: AdminJob['status']): Promise<void> {
  await expect
    .poll(
      async () => {
        const statuses = await page
          .getByTestId('job-row')
          .evaluateAll((items) => items.map((item) => item.getAttribute('data-status')));
        return statuses.length > 0 && statuses.every((value) => value === status);
      },
      { message: `waiting for the ${status} jobs only`, timeout: CONTENT_TIMEOUT },
    )
    .toBe(true);
}

/** The document processing job of the journey's case. */
async function ingestJobOf(page: Page, caseId: string, status: AdminJob['status']): Promise<AdminJob> {
  const job = (await adminJobs(page, 'kind=document.ingest&limit=50')).find(
    (item) => item.case_id === caseId && item.status === status,
  );
  if (!job) throw new Error(`No ${status} document.ingest job for the case ${caseId}`);
  return job;
}

/** A document processing job by its id (`null` once it no longer exists). */
async function ingestJob(page: Page, jobId: string): Promise<AdminJob | null> {
  return (await adminJobs(page, 'kind=document.ingest&limit=50')).find((item) => item.id === jobId) ?? null;
}

test('27 job monitor: a failed processing job retried', async ({ page }) => {
  await signInAs(page, FIRM_A_ADMIN);
  let caseId: string | null = null;
  try {
    const reference = uniqueName('E2E-JOBS');
    const created = await createCaseViaApi(page, { title: `End-to-end ${reference}`, reference_no: reference });
    caseId = created.id;
    // A readable Word file (its job succeeds), then the unreadable one (its job fails for good).
    await uploadDocuments(page, created.id, [SMALL_DOCUMENT]);
    await waitForDocuments(page, created.id, [SMALL_DOCUMENT]);
    const succeeded = await ingestJobOf(page, created.id, 'succeeded');
    const file = unreadableDocx(`${reference}.docx`, reference);
    const uploaded = await uploadDocument(page, created.id, file);
    expect(uploaded.status, 'a Word file that passes the upload checks').toBe(201);
    const [unreadable] = await waitForDocuments(page, created.id, [file.name], { allowFailed: true });
    expect(unreadable?.status, 'the unreadable Word file').toBe('failed');
    expect(unreadable?.error_code).toBe('docx_unreadable');
    const failed = await ingestJobOf(page, created.id, 'failed');
    const kindLabel = tr('admin:jobs.kinds.document_ingest');
    const row = page.locator(`[data-testid="job-row"][data-job-id="${failed.id}"]`);
    const succeededRow = page.locator(`[data-testid="job-row"][data-job-id="${succeeded.id}"]`);
    const retry = row.getByRole('button', { name: tr('admin:jobs.retry_label', { kind: kindLabel }), exact: true });

    await test.step('listed under Failed with its error, attempts and case', async () => {
      await openAdminPage(page, 'jobs');
      const tabs = page.getByRole('tablist', { name: tr('admin:jobs.tabs.label'), exact: true });
      await expect(tabs.getByRole('tab')).toHaveText(
        ['all', 'queued', 'running', 'failed', 'succeeded'].map((status) => tr(`admin:jobs.tabs.${status}`)),
      );
      await tabs.getByRole('tab', { name: tr('admin:jobs.tabs.failed'), exact: true }).click();
      await expect(page).toHaveURL(/[?&]status=failed(&|$)/);
      await expectOnlyJobs(page, 'failed');
      await expect(row).toBeVisible();
      await expect(row).toContainText(kindLabel);
      await expect(row).toContainText('document.ingest');
      await expect(row).toContainText(tr('status.failed'));
      await expect(row).toContainText(tr('admin:jobs.attempts', { attempts: failed.attempts, max: failed.max_attempts }));
      await expect(row).toContainText(tr('errors:docx_unreadable'));
      await expect(row).toContainText(failed.last_error ?? 'docx_unreadable');
      // The case's title is the link to the case, the subject names the file, and the admin who uploaded it
      // started the job (FU-40).
      await expect(row.getByRole('link', { name: `End-to-end ${reference}`, exact: true })).toHaveAttribute(
        'href',
        `/cases/${created.id}`,
      );
      await expect(row.getByTestId('job-subject')).toHaveText(tr('admin:jobs.subject.document', { name: file.name }));
      await expect(row.getByTestId('job-started-by')).toBeVisible();
      // Under Succeeded: the readable file's job, with no retry; not the failed one.
      await tabs.getByRole('tab', { name: tr('admin:jobs.tabs.succeeded'), exact: true }).click();
      await expect(page).toHaveURL(/[?&]status=succeeded(&|$)/);
      await expectOnlyJobs(page, 'succeeded');
      await expect(succeededRow).toBeVisible();
      await expect(succeededRow).toContainText(tr('status.succeeded'));
      await expect(succeededRow.getByRole('button')).toHaveCount(0);
      await expect(row).toHaveCount(0);
      await expect(page.getByRole('button', { name: tr('admin:jobs.retry_label', { kind: kindLabel }) })).toHaveCount(0);
    });

    await test.step('Retry re-runs it: queued again, failed again for the same reason', async () => {
      const retriesBefore = await auditIds(page, 'job.retried');
      await page.getByRole('tablist', { name: tr('admin:jobs.tabs.label'), exact: true })
        .getByRole('tab', { name: tr('admin:jobs.tabs.failed'), exact: true })
        .click();
      await retry.click();
      const confirm = page.getByRole('dialog', { name: tr('admin:jobs.retry_title'), exact: true });
      await expect(confirm).toContainText(tr('admin:jobs.retry_message', { kind: kindLabel }));
      await dismissNotifications(page);
      const [retried] = await Promise.all([
        apiResponse(page, 'POST', `/api/admin/jobs/${failed.id}/retry`),
        confirm.getByRole('button', { name: tr('admin:jobs.retry'), exact: true }).click(),
      ]);
      expect(retried.status(), 'POST /api/admin/jobs/{id}/retry').toBe(202);
      expect(((await retried.json()) as AdminJob).status).toBe('queued');
      await expect(notificationWith(page, tr('admin:jobs.retried'))).toBeVisible();
      await expect(confirm).toBeHidden();

      // The job runs again and fails for good once more, with its attempts counted from the retry.
      await expect
        .poll(
          async () => {
            const job = await ingestJob(page, failed.id);
            return job?.finished_at && job.finished_at !== failed.finished_at ? job.status : 'running';
          },
          { message: 'waiting for the retried job to finish', timeout: 60_000, intervals: [1_000, 2_000] },
        )
        .toBe('failed');
      const again = await ingestJob(page, failed.id);
      expect(again?.attempts).toBe(1);
      expect(again?.last_error ?? '').toMatch(/^docx_unreadable/);
      const [documentAgain] = await waitForDocuments(page, created.id, [file.name], { allowFailed: true });
      expect(documentAgain?.status).toBe('failed');
      expect(documentAgain?.error_code).toBe('docx_unreadable');
      const [audited] = await newAuditEntries(page, 'job.retried', retriesBefore);
      expect(audited?.target_id).toBe(failed.id);
      expect(audited?.case_id).toBe(created.id);
      expect(audited?.details).toEqual({
        kind: 'document.ingest',
        previous_error_code: 'docx_unreadable',
        reset_target_type: 'document',
        reset_target_id: unreadable?.id,
      });
      await page.reload();
      await expect(row).toContainText(tr('admin:jobs.attempts', { attempts: 1, max: failed.max_attempts }), {
        timeout: CONTENT_TIMEOUT,
      });
    });

    await test.step('jobs that cannot be retried', async () => {
      // A job that succeeded, past the UI.
      const refused = await api<{ error?: { details?: { reason?: string } } }>(
        page,
        `/api/admin/jobs/${succeeded.id}/retry`,
        { method: 'POST' },
      );
      expect(refused.status).toBe(409);
      expect(refused.code).toBe('job_not_retryable');
      expect(refused.body?.error?.details?.reason).toBe('not_failed');

      // Deleting the document removes its failed job. A page that still lists it is answered "not
      // found": a notice says the job no longer exists, the list is refreshed and the dialog closes with
      // the row; nothing is queued.
      const removed = await api(page, `/api/documents/${unreadable?.id ?? ''}`, { method: 'DELETE' });
      expect(removed.status, 'deleting the unreadable document').toBe(204);
      expect(await ingestJob(page, failed.id), 'the job of the deleted document is still listed').toBeNull();
      await retry.click();
      const confirm = page.getByRole('dialog', { name: tr('admin:jobs.retry_title'), exact: true });
      await dismissNotifications(page);
      const [gone] = await Promise.all([
        apiResponse(page, 'POST', `/api/admin/jobs/${failed.id}/retry`),
        confirm.getByRole('button', { name: tr('admin:jobs.retry'), exact: true }).click(),
      ]);
      expect(gone.status(), 'retrying the job of a deleted document').toBe(404);
      expect(await errorCodeOf(gone)).toBe('not_found');
      const goneNotice = notificationWith(page, tr('admin:jobs.retry_gone'));
      await expect(goneNotice).toBeVisible();
      await expect(goneNotice).toContainText(tr('admin:jobs.not_retryable.title'));
      await expect(row).toHaveCount(0, { timeout: CONTENT_TIMEOUT });
      await expect(confirm).toHaveCount(0);
      // The notice outlives the row and its dialog.
      await expect(goneNotice).toBeVisible();
      await expect(notificationWith(page, tr('admin:jobs.retried'))).toHaveCount(0);
      expect(await ingestJob(page, failed.id), 'the retry of the deleted job queued it again').toBeNull();
    });
  } finally {
    await cleanUpCase(page, caseId);
    await trySignOut(page);
  }
});
