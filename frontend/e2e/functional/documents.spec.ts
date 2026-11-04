/**
 * Journeys 02 to 04: documents, search and the facts analysis step, as the admin of firm A (Kovács &
 * Társai, the Hungarian demo firm), a member of the sample case and the owner of the cases made here.
 *
 * - 02: a new case; a text PDF, a Word file and the scanned invoice uploaded on the Documents tab and
 *   processed; the scan opened in the document viewer. Which OCR branch applies is read from the
 *   processed scan and recorded as the annotation `ocr`: with Tesseract (the Docker stack) the
 *   recognised text contains the invoice number; without it (the development stack) the scan is
 *   processed with the translated "Text recognition unavailable" warning. Anything else fails.
 * - 03: full-text search of the sample case (`SEARCH_TERM`): the hits name the document and the page
 *   and highlight the term, match what the API returns, and open the passage in the viewer; the
 *   search is still there after coming back. Negative: a nonsense term gives the empty state, and a
 *   one-letter term is refused before any request.
 * - 04: the facts step on a new case: refused while the case has no processed document (and no run
 *   is created), then run with lawyer's guidance on four sample documents (the demo provider's
 *   sample-case outputs); the source verification summary and the parties table match the stored
 *   run, and a verified source chip opens the source drawer with the quote highlighted in the passage.
 *
 * Data: 02 and 04 each create a case (unique title) with documents and, in 04, one analysis run, and
 * delete the case in `finally` (best effort, a failed clean-up is a soft failure). 03 only reads.
 * Every test signs out at the end.
 */
import type { Locator, Page, Response } from '@playwright/test';
import { CONTENT_TIMEOUT } from '../support/app';
import { CONTRACT_FILE, DEMO_ADMIN_EMAIL, INVOICE_FILE, SAMPLE_CASE_REFERENCE, SEARCH_TERM } from '../support/demo';
import { escapeRegExp, tr } from '../support/i18n';
import {
  api,
  apiJson,
  expect,
  failOnRateLimit,
  openCase,
  pageHeading,
  samplePath,
  signInAs,
  test,
  trySignOut,
  uniqueName,
} from './support';

/** Firm A's admin (`backend/verdictum/seed/data.py`), the account of these journeys (data policy). */
const ADMIN_EMAIL = DEMO_ADMIN_EMAIL.hu;

/** Upper bound for a background job (ingestion, analysis) on a cold stack. */
const JOB_TIMEOUT = 120_000;

/** Sample files (`samples/manifest.json`): the Word handover minutes, the e-mails and the letter before action. */
const MINUTES_FILE = '02_atadas_atveteli_jegyzokonyv.docx';
const EMAILS_FILE = '04_levelezes.docx';
const DEMAND_FILE = '05_fizetesi_felszolitas.pdf';

/**
 * The scanned invoice's number, which Tesseract reads from the image-only page (also asserted by the
 * backend's `test_real_tesseract_reads_the_scanned_invoice`).
 */
const INVOICE_NUMBER = 'EM-2026/0147';

/**
 * The documents the demo provider needs to recognise the sample case and return its hand-authored
 * outputs (`required` of `backend/verdictum/ai/demo/fixtures/sample_case_documents.json`); none needs OCR.
 */
const SAMPLE_TEXT_FILES = [CONTRACT_FILE, MINUTES_FILE, EMAILS_FILE, DEMAND_FILE] as const;

/** A term that occurs in no document. */
const NONSENSE_TERM = 'zqxjvwkp';

const CASE_PATH = /\/cases\/([0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12})$/;

// ---------------------------------------------------------------------------------------------
// API shapes (the fields the journeys read)
// ---------------------------------------------------------------------------------------------

/** A row of `GET /api/cases/{id}/documents`. */
interface CaseDocumentRow {
  id: string;
  filename: string;
  mime_type: string;
  status: 'uploaded' | 'processing' | 'ready' | 'failed';
  error_code: string | null;
  warnings: string[];
  page_count: number | null;
  ocr_used: boolean;
  content_language: string;
}

/** `GET /api/documents/{id}`. */
interface DocumentDetailRow extends CaseDocumentRow {
  pages: { page_no: number; label: string; method: string; ocr_confidence: number | null; char_count: number }[];
}

/** `GET /api/documents/{id}/pages/{n}`. */
interface PageTextRow {
  text: string;
  method: string;
}

/** `GET /api/meta` (the OCR fields). */
interface MetaRow {
  ocr_engine: string;
  ocr_content_languages: string[];
}

/** A hit of `GET /api/cases/{id}/search`. */
interface SearchHitRow {
  chunk_id: string;
  document_id: string;
  filename: string;
  label: string;
  snippet: string;
}

/** A verified source of an analysis result. */
interface SourceRow {
  quote: string;
  verified: boolean;
  chunk_id: string | null;
  filename: string | null;
  label: string | null;
}

/** `GET /api/analyses/{id}` of a facts run. */
interface FactsRunRow {
  id: string;
  status: string;
  instructions: string | null;
  result: {
    review: { items_total: number; supported: number; unverified: number; no_source: number };
    parties: { name: string; role: string; support: 'supported' | 'unverified' | 'no_source'; sources: SourceRow[] }[];
  } | null;
}

// ---------------------------------------------------------------------------------------------
// Helpers of these journeys
// ---------------------------------------------------------------------------------------------

/**
 * A page label as the UI shows it (`src/i18n/pageLabel.ts`): stored PDF labels ("3. oldal") in the
 * UI language ("Page 3"); others, such as Word paragraph blocks ("¶ 1–12"), as stored.
 */
function displayPageLabel(label: string): string {
  const match = /^(\d{1,6})\. oldal$|^Page (\d{1,6})$/.exec(label);
  const page = match?.[1] ?? match?.[2];
  return page ? tr('documents:page_label', { page }) : label;
}

/** Whitespace collapsed, for comparing a quote with the text the page renders. */
function squash(text: string): string {
  return text.replace(/\s+/g, ' ').trim();
}

/** The case tab named `tab` (its accessible name carries a count badge, e.g. "Documents 3"). */
function caseTab(page: Page, tab: 'documents' | 'analysis'): Locator {
  return page.getByRole('tab', { name: new RegExp(`^${escapeRegExp(tr(`cases:tabs.${tab}`))}\\s*\\d*$`) });
}

/** Opens a case tab by clicking it and waits until it is selected. */
async function selectCaseTab(page: Page, tab: 'documents' | 'analysis'): Promise<void> {
  await caseTab(page, tab).click();
  await expect(caseTab(page, tab)).toHaveAttribute('aria-selected', 'true');
  await expect(page).toHaveURL(new RegExp(`/${tab}(\\?.*)?$`));
}

/** Picks the first option of a Mantine select in the case form. */
async function chooseFirstOption(page: Page, dialog: Locator, label: string): Promise<void> {
  const select = dialog.getByRole('combobox', { name: label, exact: true });
  await select.click();
  const listbox = page.getByRole('listbox').filter({ visible: true });
  await expect(listbox).toHaveCount(1);
  await listbox.getByRole('option').first().click();
  await expect(listbox).toHaveCount(0);
  await expect(select).not.toHaveValue('');
}

/**
 * Creates a case through *Cases > New case* (first case type and procedural stage of the firm's
 * taxonomy) and waits for its page. Returns the case id.
 */
async function createCase(page: Page, title: string): Promise<string> {
  await page.goto('/cases');
  await expect(pageHeading(page, tr('cases:title'))).toBeVisible({ timeout: CONTENT_TIMEOUT });
  await page.getByRole('button', { name: tr('cases:new_case'), exact: true }).first().click();
  const dialog = page.getByRole('dialog', { name: tr('cases:create.title') });
  await expect(dialog).toBeVisible();
  await dialog.getByRole('textbox', { name: new RegExp(`^${escapeRegExp(tr('cases:fields.title'))}`) }).fill(title);
  await chooseFirstOption(page, dialog, tr('cases:fields.case_type'));
  await chooseFirstOption(page, dialog, tr('cases:fields.procedural_stage'));
  await dialog.getByRole('button', { name: tr('cases:create.submit'), exact: true }).click();
  await expect(page).toHaveURL(CASE_PATH, { timeout: CONTENT_TIMEOUT });
  await expect(dialog).toHaveCount(0);
  await expect(pageHeading(page, title)).toBeVisible({ timeout: CONTENT_TIMEOUT });
  const caseId = CASE_PATH.exec(new URL(page.url()).pathname)?.[1];
  if (!caseId) throw new Error(`No case id in ${page.url()}`);
  return caseId;
}

/**
 * Deletes a case made by a journey, with its documents and runs. Best effort: a failure is a soft
 * failure, so the error that ended the test stays the one reported.
 */
async function deleteCase(page: Page, caseId: string | null): Promise<void> {
  if (caseId === null || page.isClosed() || !/^https?:/.test(page.url())) return;
  let problem = '';
  try {
    const result = await api(page, `/api/cases/${caseId}`, { method: 'DELETE' });
    if (result.status !== 204) {
      problem = `DELETE /api/cases/${caseId} answered HTTP ${result.status} (${result.code ?? 'no code'})`;
    }
  } catch (error) {
    problem = error instanceof Error ? error.message : String(error);
  }
  expect.soft(problem, 'Deleting the case made by the journey failed').toBe('');
}

/** The case's documents named `filenames`, once each of them is processed (`ready` or `failed`). */
async function settledDocuments(page: Page, caseId: string, filenames: readonly string[]): Promise<CaseDocumentRow[]> {
  let documents: CaseDocumentRow[] = [];
  await expect
    .poll(
      async () => {
        documents = await apiJson<CaseDocumentRow[]>(page, `/api/cases/${caseId}/documents`);
        return filenames.map((name) => documents.find((document) => document.filename === name)?.status ?? 'missing');
      },
      {
        message: `waiting until ${filenames.join(', ')} are processed`,
        timeout: JOB_TIMEOUT,
        intervals: [1_000, 2_000],
      },
    )
    .toEqual(filenames.map(() => expect.stringMatching(/^(ready|failed)$/)));
  return filenames.map((name) => {
    const document = documents.find((candidate) => candidate.filename === name);
    if (!document) throw new Error(`${name} is not among the case documents`);
    expect(document.status, `${name} failed to process (${document.error_code ?? 'no error code'})`).toBe('ready');
    return document;
  });
}

/**
 * Uploads `files` (names under `samples/`) on the open Documents tab in the case language (Hungarian)
 * and waits until the upload list reports each as uploaded and the API as processed.
 */
async function uploadSamples(page: Page, caseId: string, files: readonly string[]): Promise<CaseDocumentRow[]> {
  await expect(page.getByRole('heading', { level: 3, name: tr('documents:upload'), exact: true })).toBeVisible({
    timeout: CONTENT_TIMEOUT,
  });
  const language = page.getByRole('combobox', { name: tr('documents:upload_language.label'), exact: true });
  await expect(language).toHaveValue('hu');
  // The answers to the uploads, so that a used-up upload limit is reported as such.
  const uploadPath = `/api/cases/${caseId}/documents`;
  const answered: Response[] = [];
  const onResponse = (response: Response) => {
    if (response.request().method() === 'POST' && new URL(response.url()).pathname === uploadPath) {
      answered.push(response);
    }
  };
  page.on('response', onResponse);
  const uploads = page
    .getByRole('list', { name: tr('documents:uploads.list_label'), exact: true })
    .getByTestId('upload-item');
  try {
    // One selection of several files, as when they are dropped together.
    await page.locator('input[type="file"]').setInputFiles(files.map((name) => samplePath(name)));
    await expect(uploads).toHaveCount(files.length);
    await expect(uploads.and(page.locator('[data-status="done"], [data-status="error"]'))).toHaveCount(files.length, {
      timeout: JOB_TIMEOUT,
    });
  } finally {
    page.off('response', onResponse);
  }
  const limited = answered.find((response) => response.status() === 429);
  if (limited) failOnRateLimit('An upload', 'upload', limited.status(), limited.headers()['retry-after']);
  for (const name of files) {
    const upload = uploads.filter({ hasText: name });
    await expect(upload, `the upload of ${name}`).toHaveAttribute('data-status', 'done');
    await expect(upload.getByText(tr('documents:uploads.done'), { exact: true })).toBeVisible();
  }
  return settledDocuments(page, caseId, files);
}

/** Clicks `button` (a start of the facts step) and returns the answer to the start, which must not be a 429. */
async function startFacts(page: Page, caseId: string, button: Locator): Promise<Response> {
  const path = `/api/cases/${caseId}/analyses`;
  const [response] = await Promise.all([
    page.waitForResponse(
      (candidate) => candidate.request().method() === 'POST' && new URL(candidate.url()).pathname === path,
      { timeout: CONTENT_TIMEOUT },
    ),
    button.click(),
  ]);
  failOnRateLimit('Starting the facts step', 'ai', response.status(), response.headers()['retry-after']);
  return response;
}

/** The documents table row of `filename`. */
function documentRow(page: Page, filename: string): Locator {
  return page.getByTestId('document-row').filter({
    has: page.getByRole('link', { name: tr('documents:list.open', { name: filename }), exact: true }),
  });
}

// ---------------------------------------------------------------------------------------------
// 02 Upload a PDF, a Word file and a scan until processed
// ---------------------------------------------------------------------------------------------

test('02 upload a PDF, a Word file and a scan until processed', async ({ page }) => {
  await signInAs(page, ADMIN_EMAIL);
  let caseId: string | null = null;
  try {
    const title = uniqueName('E2E documents');
    caseId = await createCase(page, title);
    await selectCaseTab(page, 'documents');

    // An empty case: the empty list, no search card yet.
    await expect(page.getByText(tr('documents:empty'), { exact: true })).toBeVisible({ timeout: CONTENT_TIMEOUT });
    await expect(page.getByRole('search', { name: tr('documents:search.title') })).toHaveCount(0);
    // The "no OCR language pack" hint under the language select follows what the deployment reports.
    const meta = await apiJson<MetaRow>(page, '/api/meta');
    await expect(page.locator('[data-testid="upload-language-hint"][data-hint="ocr_unavailable"]')).toHaveCount(
      meta.ocr_content_languages.includes('hu') ? 0 : 1,
    );

    const files = [CONTRACT_FILE, MINUTES_FILE, INVOICE_FILE];
    const [contract, minutes, scan] = await uploadSamples(page, caseId, files);
    if (!contract || !minutes || !scan) throw new Error('An uploaded document is missing');

    // The table shows the three documents processed, in Hungarian, with their size in pages or blocks.
    const rows = page.getByTestId('document-row');
    await expect(rows).toHaveCount(3, { timeout: CONTENT_TIMEOUT });
    await expect(page.getByTestId('documents-polling')).toHaveCount(0, { timeout: CONTENT_TIMEOUT });
    await expect(page.getByText(tr('documents:list.count', { count: 3 }), { exact: true })).toBeVisible();
    for (const name of files) {
      const row = documentRow(page, name);
      await expect(row.locator('[data-status="ready"]')).toHaveText(tr('documents:status.ready'));
      await expect(row.getByTestId('language-badge')).toHaveText(tr('common:content_languages.hu'));
    }
    expect(contract.page_count, 'pages of the contract (samples/manifest.json)').toBe(4);
    expect(contract.ocr_used).toBe(false);
    await expect(documentRow(page, MINUTES_FILE).getByTestId('block-count')).toHaveText(
      tr('documents:list.blocks', { count: minutes.page_count ?? -1 }),
    );
    // The search card appears once the case has documents.
    await expect(page.getByRole('search', { name: tr('documents:search.title') })).toBeVisible();

    // Open the scan in the document viewer from the table.
    await page.getByRole('link', { name: tr('documents:list.open', { name: INVOICE_FILE }), exact: true }).click();
    await expect(pageHeading(page, INVOICE_FILE)).toBeVisible({ timeout: CONTENT_TIMEOUT });
    await expect(page).toHaveURL(new RegExp(`/cases/${caseId}/documents/${scan.id}$`));
    const languageBar = page.getByTestId('document-language-bar');
    await expect(languageBar.getByTestId('language-badge')).toHaveText(tr('common:content_languages.hu'));
    await expect(page.getByRole('navigation', { name: tr('documents:viewer.pages_label') })).toBeVisible();
    await expect(page.getByRole('heading', { level: 3, name: tr('documents:page_label', { page: 1 }) })).toBeVisible();

    // Which OCR branch applies is read from the processed scan, never assumed.
    const detail = await apiJson<DocumentDetailRow>(page, `/api/documents/${scan.id}`);
    const firstPage = detail.pages[0];
    if (!firstPage) throw new Error('The scan has no pages');
    const pageText = await apiJson<PageTextRow>(page, `/api/documents/${scan.id}/pages/${firstPage.page_no}`);
    const warnings = `ocr_engine=${meta.ocr_engine}, warnings: ${scan.warnings.join(', ') || 'none'}`;
    const unavailable = '[data-warning="ocr_unavailable"]';
    const ocrBadge = tr('documents:ocr_badge');
    const scanRow = documentRow(page, INVOICE_FILE);
    const backToDocuments = page.getByRole('link', { name: tr('documents:viewer.back'), exact: true });
    if (scan.ocr_used) {
      test.info().annotations.push({ type: 'ocr', description: `Tesseract read the scan (${warnings})` });
      expect(scan.warnings).not.toContain('ocr_unavailable');
      expect(firstPage.method).toBe('ocr');
      expect(pageText.text, 'the recognised text of the scanned invoice').toContain(INVOICE_NUMBER);
      await expect(page.getByTestId('page-text')).toContainText(INVOICE_NUMBER, { timeout: CONTENT_TIMEOUT });
      const confidence = Math.round(firstPage.ocr_confidence ?? Number.NaN);
      expect(Number.isFinite(confidence), 'an OCR page has a confidence').toBe(true);
      await expect(page.getByTestId('ocr-confidence').first()).toHaveText(
        tr('documents:viewer.confidence', { percent: confidence }),
      );
      await expect(languageBar.getByText(ocrBadge, { exact: true })).toBeVisible();
      await expect(languageBar.locator(unavailable)).toHaveCount(0);
      // The documents table marks the scan as read by OCR.
      await backToDocuments.click();
      await expect(scanRow.getByText(ocrBadge, { exact: true })).toBeVisible({ timeout: CONTENT_TIMEOUT });
      await expect(scanRow.locator(unavailable)).toHaveCount(0);
    } else if (scan.warnings.includes('ocr_unavailable')) {
      test.info().annotations.push({
        type: 'ocr',
        description: `no Tesseract: processed with the ocr_unavailable warning (${warnings})`,
      });
      expect(pageText.text.trim(), 'a scan without OCR has no text').toBe('');
      const warningBadge = languageBar.locator(unavailable);
      await expect(warningBadge).toHaveText(tr('documents:warnings.ocr_unavailable'));
      await warningBadge.hover();
      await expect(page.getByRole('tooltip')).toHaveText(tr('documents:warning_hints.ocr_unavailable'));
      await expect(page.getByText(tr('documents:viewer.empty_page'), { exact: true }).first()).toBeVisible();
      await expect(page.getByTestId('page-text')).toHaveCount(0);
      await expect(languageBar.getByText(ocrBadge, { exact: true })).toHaveCount(0);
      // The documents table flags the scan as well.
      await backToDocuments.click();
      await expect(scanRow.locator(unavailable)).toHaveText(tr('documents:warnings.ocr_unavailable'), {
        timeout: CONTENT_TIMEOUT,
      });
      await expect(scanRow.getByText(ocrBadge, { exact: true })).toHaveCount(0);
    } else {
      throw new Error(`The scan was neither read by OCR nor flagged "ocr_unavailable" (${warnings})`);
    }
  } finally {
    await deleteCase(page, caseId);
    await trySignOut(page);
  }
});

// ---------------------------------------------------------------------------------------------
// 03 Search
// ---------------------------------------------------------------------------------------------

test('03 search', async ({ page }) => {
  await signInAs(page, ADMIN_EMAIL);
  try {
    const sample = await openCase(page, SAMPLE_CASE_REFERENCE, 'documents');
    const form = page.getByRole('search', { name: tr('documents:search.title') });
    const input = form.getByRole('textbox', { name: tr('documents:search.label') });
    // `exact`: the clear button ("Clear search") contains the submit label too.
    const submit = form.getByRole('button', { name: tr('documents:search.submit'), exact: true });
    const summary = page.getByTestId('search-summary');
    const list = page.getByRole('list', { name: tr('documents:search.results_label') });
    const results = list.getByTestId('search-result');

    // The hits the API returns for the term (one more than shown, as the UI asks).
    const expected = await apiJson<{ items: SearchHitRow[] }>(
      page,
      `/api/cases/${sample.id}/search?q=${encodeURIComponent(SEARCH_TERM)}&limit=21`,
    );
    expect(expected.items.length, `the sample case has hits for "${SEARCH_TERM}"`).toBeGreaterThan(0);
    const shown = expected.items.slice(0, 20);

    await input.fill(SEARCH_TERM);
    await submit.click();
    await expect(results.first()).toBeVisible({ timeout: CONTENT_TIMEOUT });
    await expect(results).toHaveCount(shown.length);
    await expect(summary).toHaveText(
      expected.items.length > 20
        ? tr('documents:search.results_more', { limit: 20 })
        : tr('documents:search.results', { count: shown.length }),
    );
    // Each hit: a link named after the document and the page, the page badge, the snippet with the term marked.
    for (const [index, hit] of shown.entries()) {
      const result = results.nth(index);
      const label = displayPageLabel(hit.label);
      const name = tr('documents:search.open', { filename: hit.filename, page: label });
      await expect(result.getByRole('link', { name, exact: true })).toHaveText(hit.filename);
      await expect(result.getByText(label, { exact: true })).toBeVisible();
      const snippet = result.getByTestId('search-snippet');
      await expect(snippet).toHaveText(hit.snippet);
      await expect(snippet.locator('mark').first()).toBeVisible();
      for (const mark of await snippet.locator('mark').allTextContents()) {
        expect(mark.toLocaleLowerCase('hu'), `a highlight of hit ${index + 1}`).toContain(SEARCH_TERM);
      }
    }
    // The contract (the delay-penalty clauses) is among the hits.
    expect(shown.map((hit) => hit.filename)).toContain(CONTRACT_FILE);

    // A hit opens the passage in the viewer, highlighted as a search hit.
    const first = shown[0];
    if (!first) throw new Error('No search hit');
    await results.first().getByRole('link').click();
    await expect(pageHeading(page, first.filename)).toBeVisible({ timeout: CONTENT_TIMEOUT });
    await expect(page).toHaveURL(
      new RegExp(`/documents/${first.document_id}\\?.*chunk=${first.chunk_id}.*from=search`),
    );
    const passage = page.locator(`[data-highlighted="true"][data-chunk-id="${first.chunk_id}"]`);
    await expect(passage).toBeVisible({ timeout: CONTENT_TIMEOUT });
    await expect(passage).toContainText(tr('documents:viewer.highlighted_search'));
    expect((await passage.innerText()).toLocaleLowerCase('hu')).toContain(SEARCH_TERM);

    // Back on the documents tab, the search and its results are still there.
    await page.getByRole('link', { name: tr('documents:viewer.back'), exact: true }).click();
    await expect(input).toHaveValue(SEARCH_TERM, { timeout: CONTENT_TIMEOUT });
    await expect(results).toHaveCount(shown.length);

    // Negative: a term that occurs nowhere gives the empty state, not an error.
    await input.fill(NONSENSE_TERM);
    await submit.click();
    await expect(summary).toHaveText(tr('documents:search.no_results', { query: NONSENSE_TERM }), {
      timeout: CONTENT_TIMEOUT,
    });
    await expect(list).toHaveCount(0);
    await expect(page.getByRole('alert')).toHaveCount(0);
    const none = await apiJson<{ items: SearchHitRow[] }>(
      page,
      `/api/cases/${sample.id}/search?q=${NONSENSE_TERM}&limit=21`,
    );
    expect(none.items).toEqual([]);

    // Negative: a one-letter term is refused in the form and clears the results; nothing is searched.
    const searches: string[] = [];
    page.on('request', (request) => {
      if (new URL(request.url()).pathname === `/api/cases/${sample.id}/search`) searches.push(request.url());
    });
    await input.fill(SEARCH_TERM.charAt(0));
    await submit.click();
    await expect(form.getByText(tr('documents:search.min_length', { min: 2 }), { exact: true })).toBeVisible();
    await expect(summary).toHaveCount(0);
    await expect(list).toHaveCount(0);
    expect(searches, 'a refused term reached the API').toEqual([]);

    // "Clear search" empties the field and the error.
    await form.getByRole('button', { name: tr('documents:search.clear'), exact: true }).click();
    await expect(input).toHaveValue('');
    await expect(form.getByText(tr('documents:search.min_length', { min: 2 }), { exact: true })).toHaveCount(0);
  } finally {
    await trySignOut(page);
  }
});

// ---------------------------------------------------------------------------------------------
// 04 The facts analysis step
// ---------------------------------------------------------------------------------------------

test('04 facts analysis step', async ({ page }) => {
  await signInAs(page, ADMIN_EMAIL);
  let caseId: string | null = null;
  try {
    caseId = await createCase(page, uniqueName('E2E facts'));
    await selectCaseTab(page, 'analysis');
    const panel = page.getByTestId('step-panel-facts');
    const runButton = panel.getByRole('button', { name: tr('analysis:actions.run'), exact: true });
    await expect(runButton).toBeVisible({ timeout: CONTENT_TIMEOUT });
    await expect(panel.getByText(tr('analysis:empty.title'), { exact: true })).toBeVisible();

    // Negative: without a processed document the step is refused with a way to the documents, and no run is made.
    const refused = await startFacts(page, caseId, runButton);
    expect(refused.status(), 'POST /analyses on a case without documents').toBe(409);
    await expect(panel.getByText(tr('errors:no_documents_ready'), { exact: true })).toBeVisible({
      timeout: CONTENT_TIMEOUT,
    });
    expect(await apiJson<unknown[]>(page, `/api/cases/${caseId}/analyses`)).toEqual([]);
    await panel.getByRole('link', { name: tr('analysis:actions.go_to_documents'), exact: true }).click();
    await expect(caseTab(page, 'documents')).toHaveAttribute('aria-selected', 'true', { timeout: CONTENT_TIMEOUT });

    // The four text documents the demo provider recognises as the sample case.
    await uploadSamples(page, caseId, SAMPLE_TEXT_FILES);
    await expect(page.getByTestId('document-row')).toHaveCount(SAMPLE_TEXT_FILES.length, { timeout: CONTENT_TIMEOUT });

    // Run step 1 with the lawyer's guidance.
    await selectCaseTab(page, 'analysis');
    const guidance = `Focus on the delay penalty and the set-off (${uniqueName('e2e')}).`;
    const guidanceField = panel.getByRole('textbox', { name: tr('analysis:guidance.label'), exact: true });
    await guidanceField.fill(guidance);
    await expect(panel.getByTestId('guidance-counter')).toHaveText(
      tr('analysis:guidance.counter', { count: guidance.length, max: 4000 }),
    );
    const started = await startFacts(page, caseId, runButton);
    expect(started.status(), 'POST /analyses with the four sample documents').toBe(202);
    const result = panel.getByTestId('run-result');
    await expect(result).toBeVisible({ timeout: JOB_TIMEOUT });
    await expect(panel.getByTestId('run-status')).toHaveCount(0);
    await expect(
      page
        .getByRole('group', { name: tr('analysis:stepper_label') })
        .getByRole('button', {
          name: `${tr('analysis:steps.facts.label')}: ${tr('analysis:step_state.succeeded')}`,
          exact: true,
        }),
    ).toBeVisible();
    await expect(panel.getByRole('button', { name: tr('analysis:actions.rerun'), exact: true })).toBeVisible();

    // The stored run: one (the refused start made none), succeeded, with the guidance.
    const runs = await apiJson<{ id: string; status: string }[]>(page, `/api/cases/${caseId}/analyses?step=facts`);
    expect(runs.map((run) => run.status)).toEqual(['succeeded']);
    const run = await apiJson<FactsRunRow>(page, `/api/analyses/${runs[0]?.id ?? ''}`);
    expect(run.instructions).toBe(guidance);
    if (!run.result) throw new Error('The facts run has no result');
    const { review, parties } = run.result;
    test.info().annotations.push({
      type: 'facts',
      description:
        `${review.items_total} statements (${review.supported} supported, ${review.unverified} to check, ` +
        `${review.no_source} without a source), ${parties.length} parties`,
    });
    await expect(result.getByTestId('instructions-used')).toContainText(guidance);

    // The source verification summary matches the server's counts.
    expect(review.items_total, 'statements checked').toBeGreaterThan(0);
    expect(review.supported, 'statements backed by a verified quote').toBeGreaterThan(0);
    const banner = result.getByTestId('review-banner');
    await expect(banner.getByText(tr('analysis:review.title'), { exact: true })).toBeVisible();
    await expect(banner.getByTestId('review-summary')).toHaveText(
      tr('analysis:review.summary', {
        total: review.items_total,
        supported: review.supported,
        unverified: review.unverified,
        no_source: review.no_source,
      }),
    );
    await expect(banner).toHaveAttribute('data-flagged', String(review.unverified + review.no_source));

    // The parties table: the stored parties in order, each with its grounding status and source chips.
    const section = result.getByTestId('facts-parties');
    const heading = section.getByRole('heading', { level: 4, name: tr('analysis:facts.parties'), exact: true });
    await expect(heading).toBeVisible();
    const partyRows = section.locator('tbody tr');
    await expect(partyRows).toHaveCount(parties.length);
    // The two companies of the sample documents (`samples/manifest.json`) are among the parties.
    expect(parties.map((party) => party.name)).toEqual(
      expect.arrayContaining(['Építő-Mester Kft.', 'Lakóház Beruházó Zrt.']),
    );
    for (const [index, party] of parties.entries()) {
      const row = partyRows.nth(index);
      await expect(row.locator('td').first()).toHaveText(party.name);
      const line = row.getByTestId('sources-line');
      await expect(line).toHaveAttribute('data-support', party.support);
      await expect(line.locator(`[data-support="${party.support}"]`)).toHaveText(tr(`support.${party.support}`));
      await expect(line.locator('button')).toHaveCount(party.sources.length);
    }

    // A verified source chip opens the source drawer: document, page, "Verified quote", the quote highlighted.
    const partyIndex = parties.findIndex((party) => party.sources.some((source) => source.verified && source.chunk_id));
    const party = parties[partyIndex];
    const source = party?.sources.find((candidate) => candidate.verified && candidate.chunk_id);
    if (!party || !source) throw new Error('No party has a verified source');
    const chip = partyRows.nth(partyIndex).getByTestId('sources-line').locator('button[data-verified="true"]').first();
    await chip.click();
    const drawer = page.getByRole('dialog', { name: tr('source.drawer_title') });
    await expect(drawer).toBeVisible();
    const passage = drawer.getByTestId('passage-text');
    await expect(passage).toBeVisible({ timeout: CONTENT_TIMEOUT });
    await expect(drawer.getByText(source.filename ?? '', { exact: true })).toBeVisible();
    await expect(drawer.getByText(displayPageLabel(source.label ?? ''), { exact: true })).toBeVisible();
    await expect(drawer.getByText(tr('source.verified'), { exact: true })).toBeVisible();
    await expect(drawer.getByTestId('quote-not-found')).toHaveCount(0);
    const passageText = squash((await passage.textContent()) ?? '');
    expect(passageText, 'the cited passage contains the quote').toContain(squash(source.quote));
    if ((await drawer.getByTestId('whole-passage').count()) === 0) {
      await expect(drawer.getByText(tr('source.quote'), { exact: true })).toBeVisible();
      await expect(passage.locator('mark')).toHaveCount(1);
      expect(squash((await passage.locator('mark').textContent()) ?? '')).toBe(squash(source.quote));
    }
    await page.keyboard.press('Escape');
    await expect(drawer).toBeHidden();
  } finally {
    await deleteCase(page, caseId);
    await trySignOut(page);
  }
});
