/**
 * Journeys 33 and 34: a document's content language, refused uploads and deleted documents, as firm
 * A's lawyer on cases of the run.
 *
 * - 33: an English PDF and a Hindi Word file uploaded as Hungarian (the case language) are processed
 *   with the translated "Language may be wrong" warning and the detected language. The English one
 *   offers *Re-run OCR as English* (English is a document language of the Hungarian profile): after the
 *   confirmation it is processed again (processing, then ready) as English, the warning is gone, the
 *   stored page labels are English ("Page 1") and the search hits follow (new passages, English
 *   labels; the old passages no longer exist). *Change language…* sets it back to Hungarian (the
 *   current language cannot be picked), with the warning and Hungarian labels again. Hindi is not a
 *   language of the profile: the Hindi file gets the warning and the detected language but no re-run,
 *   and the API refuses Hindi (422 `invalid_language`); the stored language again changes nothing.
 * - 34: one selection of eleven files on the Documents tab: a text file, a PDF one byte over the upload
 *   limit and an empty PDF refused in the browser (never sent); refused by the server, each with its
 *   translated reason, a text file named `.pdf` (415) and five files made in the test (422): a Word
 *   file carrying a macro project, a password-protected PDF, a PDF of blank pages one more than the
 *   page limit (`STACK_MAX_PAGES`, the default of `VERDICTUM_MAX_PAGES`), a Word file with a part that
 *   inflates past the allowed compression ratio and a Word file with a remote template; two Word files
 *   uploaded. Each refusal's code and details show the rule it hit, and nothing of the refused files
 *   reaches the case; a `.docm` is refused by the API too. The same file uploaded again gets the
 *   "Possible duplicate" warning. *Download* returns the original bytes. Deleting the two copies one by
 *   one removes each from the list, from the API (404) and from the search results, until the search
 *   finds nothing. The server's own size limit stays with the backend tests (it would send over 25 MB).
 *
 * Data: each journey works on a case it creates (unique title) and deletes it at the end, also after
 * a failure or a timeout (`deferCleanup`, the file's `afterEach`). Uploads (100 per hour and user): 33
 * makes 2 uploads and 3 language changes (they count as uploads), 34 sends 8 files of its selection (2
 * accepted, 6 refused), 2 refused ones through the API (a `.docm` and the macro file) and the duplicate.
 * No AI work.
 */
import type { Locator, Page } from '@playwright/test';
import { readFile } from 'node:fs/promises';
import { CONTENT_TIMEOUT } from '../support/app';
import { SEARCH_TERM } from '../support/demo';
import { tr } from '../support/i18n';
import {
  api,
  apiJson,
  apiResponse,
  type CaseDocument,
  displayPageLabel,
  documentRow,
  downloadBytes,
  expect,
  failOnRateLimit,
  JOB_TIMEOUT,
  nextFrames,
  notificationWith,
  pageHeading,
  recordRequests,
  runDeferredCleanups,
  samplePath,
  selectCaseTab,
  signInAs,
  test,
  trySignOut,
  uniqueName,
  uploadDocument,
  uploadDocuments,
  waitForDocuments,
  waitForDownload,
} from './support';
import {
  blankPdf,
  caseWithDocuments,
  cleanUpNow,
  confirmDialog,
  dialogNamed,
  docxCompressionBomb,
  docxWithMacros,
  docxWithRemoteTemplate,
  FIRM_A_LAWYER,
  passwordProtectedPdf,
  recordRefusals,
  type Refusal,
} from './support-g3';

/** `GET /api/documents/{id}` (the fields the journeys read). */
interface DocumentDetailRow extends CaseDocument {
  pages: { page_no: number; label: string; method: string }[];
}

/** A hit of `GET /api/cases/{id}/search`. */
interface SearchHitRow {
  chunk_id: string;
  document_id: string;
  filename: string;
  label: string;
  language: string;
}

/** The search hits of `q` in the case (the UI asks for 21). */
async function searchHits(page: Page, caseId: string, q: string): Promise<SearchHitRow[]> {
  const path = `/api/cases/${caseId}/search?q=${encodeURIComponent(q)}&limit=21`;
  return (await apiJson<{ items: SearchHitRow[] }>(page, path)).items;
}

/** Searches the case on its Documents tab and returns the result list (absent for no hits). */
async function searchInTab(page: Page, q: string): Promise<Locator> {
  const form = page.getByRole('search', { name: tr('documents:search.title') });
  await form.getByRole('textbox', { name: tr('documents:search.label') }).fill(q);
  await form.getByRole('button', { name: tr('documents:search.submit'), exact: true }).click();
  await expect(page.getByTestId('search-summary')).toBeVisible({ timeout: CONTENT_TIMEOUT });
  return page.getByRole('list', { name: tr('documents:search.results_label') }).getByTestId('search-result');
}

test.afterEach(({ browser }) => runDeferredCleanups(browser));

// ---------------------------------------------------------------------------------------------
// 33 Content language: the mismatch warning and processing again
// ---------------------------------------------------------------------------------------------

/** The English notice of the Indian sample case (`samples/in/`): English text with a text layer. */
const ENGLISH_PDF = 'in/01_legal_notice_s138_en.pdf';
const ENGLISH_PDF_NAME = '01_legal_notice_s138_en.pdf';
/** The Hindi delivery receipt of the Indian sample case: Devanagari text. */
const HINDI_DOCX = 'in/02_delivery_receipt_hi.docx';
const HINDI_DOCX_NAME = '02_delivery_receipt_hi.docx';
/** A name of the English notice (the client), found by the search in either language. */
const ENGLISH_TERM = 'Mulshi';

const HUNGARIAN_LABEL = /^\d+\. oldal$/;
const ENGLISH_LABEL = /^Page \d+$/;

test('33 document language: the mismatch warning and processing again', async ({ page }) => {
  const CLEANUP = '33 case';
  await signInAs(page, FIRM_A_LAWYER);
  try {
    const title = uniqueName('E2E language');
    const { case: created, documents } = await caseWithDocuments(page, CLEANUP, { title }, []);
    expect(created.content_language).toBe('hu');
    expect(documents).toEqual([]);
    const caseId = created.id;
    const [english, hindi] = await uploadDocuments(page, caseId, [ENGLISH_PDF, HINDI_DOCX], { language: 'hu' });
    if (!english || !hindi) throw new Error('An upload is missing');
    await waitForDocuments(page, caseId, [english.id, hindi.id]);
    const englishPath = `/api/documents/${english.id}`;
    const viewer = `/cases/${caseId}/documents/${english.id}`;
    const languageBar = page.getByTestId('document-language-bar');
    const mismatch = '[data-warning="language_mismatch"]';
    let hungarianChunks: string[] = [];

    await test.step('both documents are processed as Hungarian with the "Language may be wrong" warning', async () => {
      const [englishRow, hindiRow] = await waitForDocuments(page, caseId, [english.id, hindi.id]);
      expect(englishRow).toMatchObject({ content_language: 'hu', detected_language: 'en' });
      expect(englishRow?.warnings).toContain('language_mismatch');
      expect(hindiRow).toMatchObject({ content_language: 'hu', detected_language: 'hi' });
      expect(hindiRow?.warnings).toContain('language_mismatch');
      await page.goto(`/cases/${caseId}/documents`);
      await expect(pageHeading(page, title)).toBeVisible({ timeout: CONTENT_TIMEOUT });
      for (const name of [ENGLISH_PDF_NAME, HINDI_DOCX_NAME]) {
        const row = documentRow(page, name);
        await expect(row.locator(mismatch)).toHaveText(tr('documents:warnings.language_mismatch'));
        await expect(row.getByTestId('language-badge')).toHaveText(tr('common:content_languages.hu'));
      }
      const detail = await apiJson<DocumentDetailRow>(page, englishPath);
      expect(detail.pages.length).toBeGreaterThan(0);
      for (const item of detail.pages) expect(item.label, 'a Hungarian page label').toMatch(HUNGARIAN_LABEL);
      const hits = (await searchHits(page, caseId, ENGLISH_TERM)).filter((hit) => hit.document_id === english.id);
      expect(hits.length, `"${ENGLISH_TERM}" in the English notice`).toBeGreaterThan(0);
      for (const hit of hits) expect(hit.label).toMatch(HUNGARIAN_LABEL);
      hungarianChunks = hits.map((hit) => hit.chunk_id);
    });

    await test.step('the viewer names the detected language and offers "Re-run OCR as English"', async () => {
      await page.goto(viewer);
      await expect(pageHeading(page, ENGLISH_PDF_NAME)).toBeVisible({ timeout: CONTENT_TIMEOUT });
      await expect(languageBar.getByTestId('language-badge')).toHaveText(tr('common:content_languages.hu'));
      const warning = languageBar.locator(mismatch);
      await expect(warning).toHaveText(tr('documents:warnings.language_mismatch'));
      await warning.hover();
      await expect(page.getByRole('tooltip')).toHaveText(tr('documents:warning_hints.language_mismatch'));
      await expect(languageBar.getByTestId('detected-language')).toHaveText(
        tr('documents:change_language.detected', { language: tr('common:content_languages.en') }),
      );
      await expect(languageBar.getByTestId('rerun-as')).toHaveText(
        tr('documents:change_language.rerun_as', { language: tr('common:content_languages.en') }),
      );
      // The page navigator: the stored Hungarian labels are shown in the interface language.
      const { pages } = await apiJson<DocumentDetailRow>(page, englishPath);
      const previous = page.getByRole('button', { name: tr('documents:viewer.previous'), exact: true });
      const next = page.getByRole('button', { name: tr('documents:viewer.next'), exact: true });
      const position = (current: number) =>
        page.getByText(tr('documents:viewer.position', { current, total: pages.length }), { exact: true });
      await expect(position(1)).toBeVisible();
      await expect(previous).toBeDisabled();
      const second = pages[1];
      if (second) {
        await next.click();
        await expect(page).toHaveURL(new RegExp(`[?&]page=${second.page_no}(&|$)`));
        await expect(page.getByRole('heading', { level: 3, name: displayPageLabel(second.label) })).toBeVisible();
        await expect(position(2)).toBeVisible();
        await previous.click();
        await expect(position(1)).toBeVisible();
      } else {
        await expect(next).toBeDisabled();
        test.info().annotations.push({ type: 'viewer', description: 'the English notice has one page' });
      }
    });

    await test.step('re-run as English: processed again, no warning, English labels and hits', async () => {
      await languageBar.getByTestId('rerun-as').click();
      const dialog = dialogNamed(page, tr('documents:change_language.title'));
      await expect(dialog).toContainText(tr('documents:change_language.text'));
      const [patched] = await Promise.all([
        apiResponse(page, 'PATCH', englishPath),
        confirmDialog(page, tr('documents:change_language.title'), tr('documents:change_language.submit')),
      ]);
      failOnRateLimit('Processing the document again', 'upload', patched.status(), patched.headers()['retry-after']);
      expect(patched.status()).toBe(200);
      expect(patched.request().postDataJSON()).toEqual({ content_language: 'en' });
      expect(((await patched.json()) as CaseDocument).status, 'the document waits for processing').toMatch(
        /^(uploaded|processing|ready)$/,
      );
      await expect(notificationWith(page, tr('documents:change_language.done'))).toBeVisible();
      // The viewer follows the processing by itself, without a reload.
      await expect(languageBar.getByTestId('language-badge')).toHaveText(tr('common:content_languages.en'), {
        timeout: JOB_TIMEOUT,
      });
      await expect(page.getByTestId('page-text')).toBeVisible({ timeout: JOB_TIMEOUT });
      await expect(languageBar.locator(mismatch)).toHaveCount(0);
      await expect(languageBar.getByTestId('detected-language')).toHaveCount(0);
      await expect(languageBar.getByTestId('rerun-as')).toHaveCount(0);

      const [done] = await waitForDocuments(page, caseId, [english.id]);
      expect(done).toMatchObject({ content_language: 'en', detected_language: 'en' });
      expect(done?.warnings ?? []).not.toContain('language_mismatch');
      const detail = await apiJson<DocumentDetailRow>(page, englishPath);
      for (const item of detail.pages) expect(item.label, 'an English page label').toMatch(ENGLISH_LABEL);
      const firstLabel = displayPageLabel(detail.pages[0]?.label ?? '');
      await expect(page.getByRole('heading', { level: 3, name: firstLabel })).toBeVisible();
      // The search finds the new passages, with their English labels; the old passages are gone.
      const hits = (await searchHits(page, caseId, ENGLISH_TERM)).filter((hit) => hit.document_id === english.id);
      expect(hits.length).toBeGreaterThan(0);
      for (const hit of hits) {
        expect(hit.label).toMatch(ENGLISH_LABEL);
        expect(hit.language).toBe('en');
        expect(hungarianChunks, 'a passage of the earlier processing').not.toContain(hit.chunk_id);
      }
      for (const chunk of hungarianChunks) {
        expect((await api(page, `/api/chunks/${chunk}`)).status, 'a passage of the earlier processing').toBe(404);
      }
    });

    await test.step('"Change language…" back to Hungarian: the current language cannot be picked', async () => {
      await languageBar.getByRole('button', { name: tr('documents:change_language.action'), exact: true }).click();
      const dialog = dialogNamed(page, tr('documents:change_language.title'));
      const select = dialog.getByRole('combobox', { name: tr('documents:change_language.label'), exact: true });
      await expect(select).toHaveValue('hu'); // the first language other than the current one
      await expect(select.locator('option[value="en"]')).toBeDisabled();
      await expect(select.locator('option')).toHaveText([
        tr('common:content_languages.hu'),
        tr('common:content_languages.en'),
      ]);
      const [patched] = await Promise.all([
        apiResponse(page, 'PATCH', englishPath),
        dialog.getByRole('button', { name: tr('documents:change_language.submit'), exact: true }).click(),
      ]);
      failOnRateLimit('Processing the document again', 'upload', patched.status(), patched.headers()['retry-after']);
      expect(patched.status()).toBe(200);
      expect(patched.request().postDataJSON()).toEqual({ content_language: 'hu' });
      await expect(dialog).toBeHidden();
      await expect(languageBar.getByTestId('language-badge')).toHaveText(tr('common:content_languages.hu'), {
        timeout: JOB_TIMEOUT,
      });
      await expect(languageBar.locator(mismatch)).toBeVisible({ timeout: JOB_TIMEOUT });
      const [done] = await waitForDocuments(page, caseId, [english.id]);
      expect(done).toMatchObject({ content_language: 'hu', detected_language: 'en' });
      expect(done?.warnings).toContain('language_mismatch');
      const detail = await apiJson<DocumentDetailRow>(page, englishPath);
      for (const item of detail.pages) expect(item.label).toMatch(HUNGARIAN_LABEL);
    });

    await test.step('Hindi, not a language of the Hungarian profile: no re-run, refused by the API', async () => {
      await page.goto(`/cases/${caseId}/documents/${hindi.id}`);
      await expect(pageHeading(page, HINDI_DOCX_NAME)).toBeVisible({ timeout: CONTENT_TIMEOUT });
      await expect(languageBar.locator(mismatch)).toHaveText(tr('documents:warnings.language_mismatch'));
      await expect(languageBar.getByTestId('detected-language')).toHaveText(
        tr('documents:change_language.detected', { language: tr('common:content_languages.hi') }),
      );
      await expect(languageBar.getByTestId('rerun-as')).toHaveCount(0);
      await languageBar.getByRole('button', { name: tr('documents:change_language.action'), exact: true }).click();
      const dialog = dialogNamed(page, tr('documents:change_language.title'));
      await expect(
        dialog.getByRole('combobox', { name: tr('documents:change_language.label') }).locator('option'),
      ).toHaveText([tr('common:content_languages.hu'), tr('common:content_languages.en')]);
      await dialog.getByRole('button', { name: tr('actions.cancel'), exact: true }).click();
      await expect(dialog).toBeHidden();

      const refused = await api<{ error: { details?: { fields?: Record<string, string[]> } } }>(
        page,
        `/api/documents/${hindi.id}`,
        { method: 'PATCH', json: { content_language: 'hi' } },
      );
      failOnRateLimit('The refused language change', 'upload', refused.status, refused.retryAfter);
      expect(refused.status, 'Hindi in a Hungarian-profile firm').toBe(422);
      expect(refused.code).toBe('validation_error');
      expect(refused.body?.error.details?.fields).toEqual({ content_language: ['invalid_language'] });
      // The stored language: 200, and nothing is processed again.
      const same = await api<CaseDocument>(page, `/api/documents/${hindi.id}`, {
        method: 'PATCH',
        json: { content_language: 'hu' },
      });
      failOnRateLimit('The unchanged language', 'upload', same.status, same.retryAfter);
      expect(same.status).toBe(200);
      expect(same.body?.status, 'the stored language processes nothing').toBe('ready');
      const [after] = await waitForDocuments(page, caseId, [hindi.id]);
      expect(after).toMatchObject({ content_language: 'hu', detected_language: 'hi', status: 'ready' });
    });
  } finally {
    await cleanUpNow(page, CLEANUP);
    await trySignOut(page);
  }
});

// ---------------------------------------------------------------------------------------------
// 34 Refused uploads, a duplicate, the download and deleted documents
// ---------------------------------------------------------------------------------------------

/** The Word file with the sample case's e-mails, in which the search term occurs. */
const EMAILS_FILE = '04_levelezes.docx';
const MINUTES_FILE = '02_atadas_atveteli_jegyzokonyv.docx';
const DOCX_TYPE = 'application/vnd.openxmlformats-officedocument.wordprocessingml.document';
/**
 * The stack's page limit per PDF (`VERDICTUM_MAX_PAGES`). `/api/meta` does not say it, so the journey
 * assumes the default, 500 (`backend/verdictum/config.py`, `docker-compose.yml`); for a stack with
 * another limit, set it here. The server's refusal names its limit (`details.max_pages`), which the
 * journey checks against this.
 */
const STACK_MAX_PAGES = 500;
/** The files of the selection that the server refuses, by name. */
const NOT_A_PDF = 'not-a-pdf.pdf';
const WITH_MACROS = 'with-macros.docx';
const PASSWORD_PROTECTED = 'password-protected.pdf';
const TOO_MANY_PAGES = 'too-many-pages.pdf';
const COMPRESSION_BOMB = 'compression-bomb.docx';
const REMOTE_TEMPLATE = 'remote-template.docx';

/** A sort key of a refusal: its code and its `details.reason`. */
function refusalKey(refusal: Refusal): string {
  return `${refusal.code} ${String(refusal.details?.['reason'] ?? '')}`;
}

/** `refusals` in the order of {@link refusalKey}. */
function sortedRefusals(refusals: readonly Refusal[]): Refusal[] {
  return [...refusals].sort((a, b) => refusalKey(a).localeCompare(refusalKey(b)));
}

test('34 refused uploads, a duplicate, the download and deleted documents', async ({ page }) => {
  const CLEANUP = '34 case';
  await signInAs(page, FIRM_A_LAWYER);
  try {
    const title = uniqueName('E2E uploads');
    const { case: created } = await caseWithDocuments(page, CLEANUP, { title }, []);
    const caseId = created.id;
    const uploadPath = `/api/cases/${caseId}/documents`;
    const uploads = page
      .getByRole('list', { name: tr('documents:uploads.list_label'), exact: true })
      .getByTestId('upload-item');
    const upload = (name: string): Locator => uploads.filter({ hasText: name });

    await test.step('one selection: refused in the browser, refused by the server, and accepted', async () => {
      await page.goto(`/cases/${caseId}/documents`);
      await expect(pageHeading(page, title)).toBeVisible({ timeout: CONTENT_TIMEOUT });
      await expect(page.getByText(tr('documents:empty'), { exact: true })).toBeVisible({ timeout: CONTENT_TIMEOUT });
      const sent = recordRequests(page, 'POST', uploadPath);
      const refusals = recordRefusals(page, 'POST', uploadPath);
      const { max_upload_mb: maxMb } = await apiJson<{ max_upload_mb: number }>(page, '/api/meta');
      const files = [
        { name: 'notes.txt', mimeType: 'text/plain', buffer: Buffer.from('Plain text is not accepted.', 'utf8') },
        // One byte over the deployment's upload limit (`/api/meta`), refused before it is sent.
        { name: 'too-large.pdf', mimeType: 'application/pdf', buffer: Buffer.alloc(maxMb * 1024 * 1024 + 1, 0x20) },
        { name: 'empty.pdf', mimeType: 'application/pdf', buffer: Buffer.alloc(0) },
        { name: NOT_A_PDF, mimeType: 'application/pdf', buffer: Buffer.from('This is not a PDF.', 'utf8') },
        { name: WITH_MACROS, mimeType: DOCX_TYPE, buffer: await docxWithMacros(MINUTES_FILE) },
        { name: PASSWORD_PROTECTED, mimeType: 'application/pdf', buffer: passwordProtectedPdf() },
        { name: TOO_MANY_PAGES, mimeType: 'application/pdf', buffer: blankPdf(STACK_MAX_PAGES + 1) },
        { name: COMPRESSION_BOMB, mimeType: DOCX_TYPE, buffer: await docxCompressionBomb(MINUTES_FILE) },
        { name: REMOTE_TEMPLATE, mimeType: DOCX_TYPE, buffer: await docxWithRemoteTemplate(MINUTES_FILE) },
        { name: EMAILS_FILE, mimeType: DOCX_TYPE, buffer: await readFile(samplePath(EMAILS_FILE)) },
        { name: MINUTES_FILE, mimeType: DOCX_TYPE, buffer: await readFile(samplePath(MINUTES_FILE)) },
      ];
      await page.locator('input[type="file"]').setInputFiles(files);
      await expect(uploads).toHaveCount(files.length);
      await expect(uploads.and(page.locator('[data-status="done"], [data-status="error"]'))).toHaveCount(files.length, {
        timeout: JOB_TIMEOUT,
      });
      // The browser's own checks: nothing sent.
      await expect(upload('notes.txt')).toHaveAttribute('data-status', 'error');
      await expect(upload('notes.txt').getByRole('alert')).toHaveText(tr('errors:unsupported_file_type'));
      await expect(upload('too-large.pdf')).toHaveAttribute('data-status', 'error');
      await expect(upload('too-large.pdf').getByRole('alert')).toHaveText(tr('errors:file_too_large'));
      await expect(upload('too-large.pdf')).toContainText(tr('documents:uploads.max_size', { max: maxMb }));
      await expect(upload('empty.pdf')).toHaveAttribute('data-status', 'error');
      await expect(upload('empty.pdf').getByRole('alert')).toHaveText(tr('errors:empty_file'));
      // The server's checks, with their translated reasons.
      const refusedByServer: [string, string][] = [
        [NOT_A_PDF, 'errors:unsupported_file_type'],
        [WITH_MACROS, 'errors:macro_not_allowed'],
        [PASSWORD_PROTECTED, 'errors:pdf_encrypted'],
        [TOO_MANY_PAGES, 'errors:too_many_pages'],
        [COMPRESSION_BOMB, 'errors:archive_suspicious'],
        [REMOTE_TEMPLATE, 'errors:macro_not_allowed'],
      ];
      for (const [name, reason] of refusedByServer) {
        const refused =
          name === TOO_MANY_PAGES
            ? `${name} refused (${STACK_MAX_PAGES + 1} pages; STACK_MAX_PAGES must be the stack's VERDICTUM_MAX_PAGES)`
            : `${name} refused`;
        await expect(upload(name), refused).toHaveAttribute('data-status', 'error');
        await expect(upload(name).getByRole('alert')).toHaveText(tr(reason));
      }
      for (const name of [EMAILS_FILE, MINUTES_FILE]) {
        await expect(upload(name)).toHaveAttribute('data-status', 'done');
        await expect(upload(name)).toContainText(tr('documents:uploads.done'));
      }
      await nextFrames(page);
      expect(sent.length, 'uploads sent (not the text file, the too large PDF, the empty PDF)').toBe(8);
      // Each file made in the test was refused by the rule it was made for (the code and its details).
      await expect
        .poll(async () => sortedRefusals(await refusals.read()), { message: 'why the server refused each file' })
        .toEqual(
          sortedRefusals([
            { code: 'unsupported_file_type', details: { reason: 'content_mismatch' } },
            { code: 'macro_not_allowed', details: { reason: 'vba_project' } },
            { code: 'pdf_encrypted', details: null },
            { code: 'too_many_pages', details: { page_count: STACK_MAX_PAGES + 1, max_pages: STACK_MAX_PAGES } },
            { code: 'archive_suspicious', details: { reason: 'compression_ratio' } },
            { code: 'macro_not_allowed', details: { reason: 'remote_template' } },
          ]),
        );
      await waitForDocuments(page, caseId, [EMAILS_FILE, MINUTES_FILE]);
      const stored = await apiJson<CaseDocument[]>(page, uploadPath);
      expect(stored.map((document) => document.filename).sort()).toEqual([MINUTES_FILE, EMAILS_FILE].sort());
      await expect(page.getByTestId('document-row')).toHaveCount(2, { timeout: CONTENT_TIMEOUT });
      // "Hide finished uploads" clears the list.
      await page.getByRole('button', { name: tr('documents:uploads.clear'), exact: true }).click();
      await expect(uploads).toHaveCount(0);
    });

    await test.step('the API refuses a macro-enabled extension and a disguised file with their codes', async () => {
      const docm = await uploadDocument(page, caseId, {
        name: 'minutes.docm',
        bytes: await readFile(samplePath(MINUTES_FILE)),
        type: 'application/vnd.ms-word.document.macroEnabled.12',
      });
      expect(docm.status, 'a .docm upload').toBe(422);
      expect(docm.code).toBe('macro_not_allowed');
      const macros = await uploadDocument(page, caseId, {
        name: WITH_MACROS,
        bytes: await docxWithMacros(MINUTES_FILE),
        type: DOCX_TYPE,
      });
      expect(macros.status, 'a .docx with a VBA project').toBe(422);
      expect(macros.code).toBe('macro_not_allowed');
      expect((await apiJson<CaseDocument[]>(page, uploadPath)).length).toBe(2);
    });

    let duplicateId = '';
    await test.step('the same file again: uploaded with the "Possible duplicate" warning', async () => {
      const again = await uploadDocument(page, caseId, EMAILS_FILE);
      expect(again.status).toBe(201);
      expect(again.body?.warnings).toContain('duplicate_document');
      duplicateId = again.body?.id ?? '';
      await waitForDocuments(page, caseId, [duplicateId]);
      await page.reload();
      const rows = page.getByTestId('document-row');
      await expect(rows).toHaveCount(3, { timeout: CONTENT_TIMEOUT });
      const duplicate = page.locator(`[data-testid="document-row"][data-document-id="${duplicateId}"]`);
      await expect(duplicate.locator('[data-warning="duplicate_document"]')).toHaveText(
        tr('documents:warnings.duplicate_document'),
      );
      await expect(page.locator('[data-warning="duplicate_document"]')).toHaveCount(1);
    });

    await test.step('Download returns the original file', async () => {
      const original = await readFile(samplePath(EMAILS_FILE));
      const download = await waitForDownload(page, () =>
        page
          .locator(`[data-testid="document-row"][data-document-id="${duplicateId}"]`)
          .getByRole('button', { name: tr('documents:list.download_label', { name: EMAILS_FILE }), exact: true })
          .click(),
      );
      expect(download.suggestedFilename()).toBe(EMAILS_FILE);
      expect(Buffer.compare(await downloadBytes(download), original), 'the downloaded bytes').toBe(0);
    });

    await test.step('delete the two copies: gone from the list, the API and the search results', async () => {
      await selectCaseTab(page, 'documents');
      const results = await searchInTab(page, SEARCH_TERM);
      const before = await searchHits(page, caseId, SEARCH_TERM);
      const copies = [...new Set(before.filter((hit) => hit.filename === EMAILS_FILE).map((hit) => hit.document_id))];
      expect(copies.length, `"${SEARCH_TERM}" in both copies of the e-mails`).toBe(2);
      expect(copies).toContain(duplicateId);
      await expect(results).toHaveCount(Math.min(before.length, 20));
      const order = [duplicateId, ...copies.filter((id) => id !== duplicateId)];

      for (const [index, documentId] of order.entries()) {
        const row = page.locator(`[data-testid="document-row"][data-document-id="${documentId}"]`);
        await row
          .getByRole('button', { name: tr('documents:list.delete_label', { name: EMAILS_FILE }), exact: true })
          .click();
        await expect(dialogNamed(page, tr('documents:list.delete_title'))).toContainText(
          tr('documents:list.delete_confirm', { name: EMAILS_FILE }),
        );
        const [removed] = await Promise.all([
          apiResponse(page, 'DELETE', `/api/documents/${documentId}`),
          confirmDialog(page, tr('documents:list.delete_title'), tr('documents:list.delete')),
        ]);
        expect(removed.status()).toBe(204);
        await expect(notificationWith(page, tr('documents:list.deleted')).first()).toBeVisible();
        await expect(row).toHaveCount(0);
        await expect(page.getByTestId('document-row')).toHaveCount(2 - index);
        expect((await api(page, `/api/documents/${documentId}`)).status, 'the deleted document').toBe(404);
        const hits = await searchHits(page, caseId, SEARCH_TERM);
        expect(hits.map((hit) => hit.document_id), 'search hits of the deleted document').not.toContain(documentId);
        // The results on the page follow by themselves (no new search), without the deleted document.
        await expect(page.locator(`[data-testid="search-result"] a[href*="${documentId}"]`)).toHaveCount(0);
        if (hits.length > 0) await expect(results).toHaveCount(Math.min(hits.length, 20));
      }
      // Both copies gone: the term occurs in no document of the case any more.
      expect(await searchHits(page, caseId, SEARCH_TERM)).toEqual([]);
      await expect(page.getByTestId('search-summary')).toHaveText(
        tr('documents:search.no_results', { query: SEARCH_TERM }),
      );
      await expect(page.getByTestId('document-row')).toHaveCount(1);
    });
  } finally {
    await cleanUpNow(page, CLEANUP);
    await trySignOut(page);
  }
});
