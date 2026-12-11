/**
 * Journeys 40 to 42 and 49 to 51: the Indian demo firm (Deshpande & Associates, India legal profile; firm C
 * of the data policy), its documents in English, Hindi and Marathi, Devanagari search, AI answers and
 * drafts in the case language, the India taxonomy and starter templates, rupee amounts, AI vision for
 * scans, and the hearing diary.
 *
 * - 40 (the firm's admin, English interface): a case made in *New case* offers exactly the firm's India
 *   case types and stages and the case languages English, Hindi and Marathi (no Hungarian; a Hungarian
 *   case is refused by the API). The five files of `samples/in/` are uploaded with their own document
 *   languages (the upload's language select offers the same three; Hindi and Marathi show the AI
 *   re-reading hint, which says whether AI vision re-reads scans: the deployment's switch of `/api/meta`
 *   and the firm's own of `/api/auth/me`; a Hungarian upload is refused). Processed, the table shows each
 *   document's language, and the viewer marks the page text with it (`lang`), the Marathi reply's paragraph
 *   blocks and the Hindi receipt's rupee amount included. The scanned Marathi cheque return memo takes one
 *   of three branches, read from the processed document and recorded as the annotation `ocr`: read by
 *   Tesseract (`mar+eng`, the Docker stack: its text holds the cheque number), processed with the
 *   translated "Text recognition unavailable" warning and the viewer's explanation of the unreadable page
 *   (no Tesseract), or, only while both vision switches are on, read by AI vision (the demo provider's
 *   simulated text, FU-30); anything else fails. Search finds `धनादेश`
 *   (cheque, in Marathi) and the Devanagari-digit `००४५१२`, which also finds the Latin `004512` of the
 *   English documents (and of the memo once OCR read it), with the hits, page labels, highlights and
 *   `lang` of what the API returns; a Marathi word too common to search alone gets the translated hint.
 * - 41 (the firm's advocate, in the Marathi interface he has): on a Marathi case, a question in Marathi
 *   gets an answer framed in Marathi (ending with a full stop, not the danda) with verified citations of
 *   the Marathi reply; an unanswerable question gets the explicit Marathi "no answer" without citations,
 *   and an empty one is refused in the form. The facts step finds the parties and the rupee amounts (as
 *   written, with lakh grouping) across the three languages, every statement backed by a quote verified
 *   against the stored text, the Devanagari quotes of the Hindi receipt and the Marathi reply included. A
 *   draft from the Marathi starter complaint is written in Marathi (`content.generation.output_language`,
 *   the paragraphs' `lang`), with the cheque number and the amount from the documents.
 * - 42 (the firm's admin, English interface): the starter templates in three languages with their
 *   badges, the language and India case-type filters (a combination without templates shows the empty
 *   state), a Marathi starter template opened; the AI costs in rupees at the deployment's rate
 *   (`usd_inr_rate` of `/api/meta`) on the dashboard tile, the usage page and the budget field, whose
 *   upper limit is shown with Indian (lakh) grouping when exceeded (nothing is saved). Court papers (added
 *   2026-12-11): the admin's details for court papers entered on *Account security*; on a new SARFAESI case
 *   with one document, a draft from the DRT Vakil Patra starter prints the court and the admin's printed
 *   name and marks the empty enrolment number as missing; the filing copy, as Word and (where the server has
 *   LibreOffice, `pdf_export` of `/api/meta`) as PDF, first lists that missing field, then downloads: the
 *   Word file without the review copy's AI notice.
 * - 49 (the firm's clerk in their Hindi interface, and the advocate in their Marathi one; added
 *   2026-11-12, FU-32): on a Hindi case the advocate opened (the Hindi receipt and the English notice and
 *   ledger) and made the clerk an editor of, a question in Hindi gets an answer framed in Hindi, ending
 *   with the danda (`।`, never a full stop), with verified citations of the Hindi receipt and the source
 *   drawer in Hindi. An unanswerable question, asked by the advocate in their Marathi interface, gets the
 *   explicit Hindi "no answer" without citations, not the Marathi one: the case language decides, not
 *   the interface. A draft from the Hindi starter legal notice (s.138) is written in Hindi
 *   (`content.generation.output_language`, the template's sections with Hindi titles, Hindi in every
 *   paragraph, the paragraphs' `lang`), with the cheque number and the amount from the documents.
 * - 50 (the firm's admin, English interface; added 2026-11-12, FU-30): *AI vision for low-confidence
 *   scans* on *Admin > Settings*. While the deployment has AI vision off (`ocr_vision_fallback` of
 *   `/api/meta`, the CI stack) the switch is off and read-only with its note, and the rest is skipped with
 *   the annotation `vision`. Otherwise the firm's switch (off in the seed) is switched on in the page
 *   (`PATCH {ocr_vision_fallback: true}`, audited as `settings.updated` with from and to, `/api/auth/me`
 *   following); on a new Marathi case the upload hints of Hindi and Marathi say that AI vision re-reads
 *   scans; a Hindi and a Marathi proof scan of `samples/ocr-smoke/` are read by AI vision (method `vision`;
 *   with the demo provider exactly its simulated text, Hindi ending with the danda and Marathi with the
 *   full stop), each shown as *AI transcription* without a confidence and with the *OCR* badge, and
 *   recorded as one `ocr.vision` call each of the case (the demo provider's at $0). Where Tesseract reads a
 *   scan at or above the threshold (83) instead, the journey records that AI vision was not called. Switched
 *   off again in the page (audited): the hints say re-reading is off, and a third scan is not read by AI
 *   vision (Tesseract or "Text recognition unavailable"), with no new AI vision call.
 * - 51 (the firm's admin, English interface, and the clerk in Hindi; added 2026-11-16, FU-45): on the seeded
 *   consumer case DA/2026/0121 (court details, two hearings; the admin an editor), the court details card
 *   shows the CNR number with *Check on eCourts*, whose two links open the official pages in a new tab
 *   (`rel="noopener noreferrer"`; not followed). A past hearing is added in the dialog with the date and time
 *   pickers, its outcome is recorded with the next date (today in Kolkata, 09:05), and that date is the next
 *   hearing on the diary, the overview, the cases list and the calendar (its month grid and agenda); the case
 *   is in the admin's own calendar (FU-50: the seed put it there, and adding a hearing keeps it there). The
 *   `.ics` files of every upcoming hearing and of the next one are downloaded (file names, `BEGIN:VCALENDAR`,
 *   the hearing's `UID`). The clerk, added as a viewer, reads the diary in Hindi without an add, outcome, edit
 *   or delete action (the API refuses them with 403); the hearing is not in the clerk's calendar until they
 *   choose *Add to my calendar* on the Hearings tab (each user's own calendar, FU-50). With `E2E_CLI` and
 *   `E2E_MAIL_API`, a hearing of tomorrow is reminded at once by the testing aid `queue-hearing-reminders`, and
 *   the reminder e-mails to the admin (English, no case title, party or purpose; the link to the hearings and
 *   to *Account security*), the clerk (Hindi) and the advocate are read in the catcher and deleted; then a
 *   hearing of today without a time gets the morning reminder at once (`queue-hearing-reminders --morning`,
 *   FU-51), whose English e-mail to the admin is read and deleted too; without them those steps are skipped
 *   with an annotation. The firm's reminder times are read on *Admin > Settings* and *Account security* (the
 *   card and the two switches; nothing is changed).
 * - 52 (the firm's admin, English interface; added 2026-12-11, OB-33): on a new Marathi case, the fictional
 *   scan `samples/ocr-smoke/mr_inkspread.pdf` (spread ink, on which the main Marathi model reads some व as ब) is
 *   uploaded as Marathi. Where Tesseract reads it (the Docker stack), its text, through the API and in the
 *   viewer, has पावती, वाहनाची and सुनावणीचे, never पाबती, बाहनाची or सुनाबणीचे, and keeps the real ब of जबाब,
 *   थकबाकी and बोजा; a case search for पावती finds the scan. Without Tesseract it records `ocr_unavailable`
 *   and skips the checks with the annotation `ocr`.
 *
 * Data: 40, 41, 49, 50 and 52 each create a case (unique title) with documents, 41 two questions, an analysis
 * run and a draft, and 49 two questions and a draft; the cases of 40 and 41 are deleted in `finally` (best
 * effort, a soft failure), the cases of 49, 50 and 52 also after a timeout (`deferCleanup`, run by the file's
 * `afterEach`). 42 creates a case with one document and a draft, deleted in `finally` (also after a
 * timeout), and sets the admin's details for court papers for a while, put back as they were (also after a
 * timeout). 50 switches firm C's AI vision on for a while and puts it back off, as
 * the seed has it (also after a timeout), and leaves its AI vision usage rows (at $0 with the demo
 * provider). 51 adds two to four hearings (purposes starting `E2E 51`) to the seeded case DA/2026/0121 and
 * makes the clerk a viewer of it, and deletes and undoes both (also after a timeout, and at its next start
 * after a run killed outright); with the mail step it deletes the reminder e-mails it read, and its hearing of
 * tomorrow is claimed by the reminder pass before it is deleted. No account's language changes (the advocate
 * keeps Marathi, the clerk Hindi). AI requests of
 * the 30 per hour and user: 41 makes 4 of the advocate's (two questions, the facts step, one draft), 49 one
 * of the advocate's and two of the clerk's (a question, one draft); uploads: 11 of the admin's (6 in 40,
 * one refused, 1 in 42, 3 in 50 and 1 in 52) and 7 of the advocate's (4 in 41, 3 in 49) 100 per hour. Every test signs out
 * at the end.
 */
import type { Locator, Page, Response } from '@playwright/test';
import { CONTENT_TIMEOUT } from '../support/app';
import { DEMO_IN } from '../support/demo';
import { escapeRegExp, tr, type Language } from '../support/i18n';
import {
  answers,
  api,
  apiJson,
  apiResponse,
  asciiDigits,
  type CaseDocument,
  caseTab,
  type CaseRole,
  cleanUpCase,
  closePage,
  createCaseViaApi,
  deferCleanup,
  deferFirmSettingsRestore,
  dismissNotifications,
  displayPageLabel,
  documentRow,
  downloadBytes,
  expect,
  expectVisionPage,
  failOnRateLimit,
  findCase,
  firmSettings,
  flipSwitch,
  formField,
  JOB_TIMEOUT,
  me,
  newSignedInPage,
  notificationWith,
  pageHeading,
  restoreFirmSettings,
  RUN_STAMP,
  runCleanup,
  runDeferredCleanups,
  samplePath,
  selectCaseTab,
  settleCleanup,
  signInAs,
  taxonomy,
  test,
  trySignOut,
  uniqueName,
  uploadDocument,
  uploadDocuments,
  waitForDocuments,
  waitForDownload,
  zipEntries,
  zipText,
} from './support';
import { cliAvailable, runCli } from './support-cli';
import { auditIds, newAuditEntries, openAdminPage, pickDay, shiftDay } from './support-g2';
import { cleanUpNow, deferCaseDeletion, dialogNamed } from './support-g3';
import { DANDA, expectCaseListFits, hasDevanagari, IN_ADMIN, IN_ADVOCATE, IN_CLERK } from './support-g4';
import {
  type CaughtMessage,
  checkMailCatcher,
  deleteMessages,
  MAIL_TIMEOUT,
  mailCatcherAvailable,
  waitForMessagesTo,
} from './support-mail';

test.afterEach(({ browser }) => runDeferredCleanups(browser));

/** The sample files (`samples/in/manifest.json`), in upload order, with their document languages. */
const FILES = DEMO_IN.files;
const IN_FILES: readonly { name: string; language: 'en' | 'hi' | 'mr' }[] = [
  { name: FILES.notice, language: 'en' },
  { name: FILES.receipt, language: 'hi' },
  { name: FILES.memo, language: 'mr' },
  { name: FILES.reply, language: 'mr' },
  { name: FILES.statement, language: 'en' },
];

/** The India profile's case and document languages, in the order the selects list them. */
const IN_LANGUAGES = ['en', 'hi', 'mr'] as const;

/** The cheque of the sample case: Latin digits in the English documents, Devanagari digits in the Marathi reply. */
const CHEQUE_NO = '004512';
const CHEQUE_NO_DEVANAGARI = '००४५१२';
/** "Cheque" in Marathi (`DEMO_IN.searchTerm`). */
const CHEQUE_MR = DEMO_IN.searchTerm;
/** "And" in Marathi: a stop word, too common to be searched on its own. */
const COMMON_MR_WORD = 'आणि';

/** Verbatim sentences of the sample documents (`verbatim_sentences` of `samples/in/manifest.json`). */
const REPLY_CHEQUE_SENTENCE = 'धनादेश क्रमांक ००४५१२ हा माझ्या अशिलांनी जुलै २०२६ मध्ये केवळ सुरक्षा म्हणून कोरा व सही करून दिला होता.';
const RECEIPT_TOTAL_SENTENCE = 'तीनों बिलों की कुल राशि ₹4,50,000 (चार लाख पचास हज़ार रुपये) है।';

const CASE_PATH = /\/cases\/([0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12})$/;

// ---------------------------------------------------------------------------------------------
// API shapes (the fields the journeys read)
// ---------------------------------------------------------------------------------------------

interface DocumentDetailRow extends CaseDocument {
  pages: { page_no: number; label: string; method: string; ocr_confidence: number | null; char_count: number }[];
}

interface PageTextRow {
  text: string;
  method: string;
}

interface MetaRow {
  demo_mode: boolean;
  ocr_engine: string;
  ocr_content_languages: string[];
  ocr_vision_fallback: boolean;
  usd_inr_rate: number | string;
}

interface SearchHitRow {
  chunk_id: string;
  document_id: string;
  filename: string;
  label: string;
  snippet: string;
  language: string | null;
}

interface SearchBody {
  items: SearchHitRow[];
  ignored_words: string[];
}

// ---------------------------------------------------------------------------------------------
// Helpers of these journeys
// ---------------------------------------------------------------------------------------------

/** The option texts of a native select. */
async function optionTexts(select: Locator): Promise<string[]> {
  return (await select.locator('option').allTextContents()).map((text) => text.trim());
}

/** Picks the option named `name` of a Mantine select (a combobox with a listbox). */
async function chooseOption(page: Page, select: Locator, name: string): Promise<void> {
  await select.click();
  const listbox = page.getByRole('listbox').filter({ visible: true });
  await expect(listbox).toHaveCount(1);
  await listbox.getByRole('option', { name, exact: true }).click();
  await expect(listbox).toHaveCount(0);
  await expect(select).toHaveValue(name);
}

/** The option texts of a Mantine select's listbox (opened and closed again with Escape). */
async function listboxOptions(page: Page, select: Locator): Promise<string[]> {
  await select.click();
  const listbox = page.getByRole('listbox').filter({ visible: true });
  await expect(listbox).toHaveCount(1);
  const options = (await listbox.getByRole('option').allTextContents()).map((text) => text.trim());
  await page.keyboard.press('Escape');
  await expect(listbox).toHaveCount(0);
  return options;
}

/**
 * Uploads `files` (names under `samples/<folder>/`, by default `samples/in/`) on the open Documents tab
 * with the document language `language` picked first, and waits until the upload list reports `doneCount`
 * uploads done. A used-up upload limit is reported as such.
 */
async function uploadInLanguage(
  page: Page,
  caseId: string,
  language: 'en' | 'hi' | 'mr',
  files: readonly string[],
  doneCount: number,
  folder = 'in',
): Promise<void> {
  const select = page.getByRole('combobox', { name: tr('documents:upload_language.label'), exact: true });
  await select.selectOption(language);
  await expect(select).toHaveValue(language);
  const uploadPath = `/api/cases/${caseId}/documents`;
  const answered: Response[] = [];
  const onResponse = (response: Response): void => {
    if (response.request().method() === 'POST' && new URL(response.url()).pathname === uploadPath) answered.push(response);
  };
  page.on('response', onResponse);
  const uploads = page.getByRole('list', { name: tr('documents:uploads.list_label'), exact: true }).getByTestId('upload-item');
  try {
    await page.locator('input[type="file"]').setInputFiles(files.map((name) => samplePath(`${folder}/${name}`)));
    await expect(uploads.and(page.locator('[data-status="done"], [data-status="error"]'))).toHaveCount(doneCount, {
      timeout: JOB_TIMEOUT,
    });
  } finally {
    page.off('response', onResponse);
  }
  const limited = answered.find((response) => response.status() === 429);
  if (limited) failOnRateLimit('An upload', 'upload', limited.status(), limited.headers()['retry-after']);
  for (const name of files) {
    await expect(uploads.filter({ hasText: name }), `the upload of ${name}`).toHaveAttribute('data-status', 'done');
  }
  // What the upload sent: each file with the language picked (the API's answer, `uploaded`).
  for (const response of answered) {
    const body = (await response.json()) as CaseDocument;
    expect(body.content_language, `the document language sent with ${body.filename}`).toBe(language);
  }
}

/** The search form of the Documents tab and its parts. */
function searchForm(page: Page, language: Language = 'en') {
  const form = page.getByRole('search', { name: tr('documents:search.title', {}, language) });
  return {
    form,
    input: form.getByRole('textbox', { name: tr('documents:search.label', {}, language) }),
    // `exact`: the clear button ("Clear search") contains the submit label too.
    submit: form.getByRole('button', { name: tr('documents:search.submit', {}, language), exact: true }),
    summary: page.getByTestId('search-summary'),
    results: page.getByRole('list', { name: tr('documents:search.results_label', {}, language) }).getByTestId('search-result'),
  };
}

/**
 * Searches `term` in the UI and checks the hits against `GET /api/cases/{id}/search` (one more than
 * shown, as the UI asks): count, order, link name with document and page, the page badge, the snippet
 * as returned, its `lang` attribute (the passage's content language) and the highlights (`highlighted`
 * must hold for each). Returns the hits shown.
 */
async function searchAndCompare(
  page: Page,
  caseId: string,
  term: string,
  highlighted: (mark: string) => boolean,
): Promise<SearchHitRow[]> {
  const { input, submit, summary, results } = searchForm(page);
  const expected = await apiJson<SearchBody>(page, `/api/cases/${caseId}/search?q=${encodeURIComponent(term)}&limit=21`);
  expect(expected.items.length, `the case has hits for "${term}"`).toBeGreaterThan(0);
  const shown = expected.items.slice(0, 20);
  await input.fill(term);
  await submit.click();
  await expect(results.first()).toBeVisible({ timeout: CONTENT_TIMEOUT });
  await expect(results).toHaveCount(shown.length);
  await expect(summary).toHaveText(
    expected.items.length > 20
      ? tr('documents:search.results_more', { limit: 20 })
      : tr('documents:search.results', { count: shown.length }),
  );
  for (const [index, hit] of shown.entries()) {
    const result = results.nth(index);
    const label = displayPageLabel(hit.label, 'en');
    await expect(result.getByRole('link', { name: tr('documents:search.open', { filename: hit.filename, page: label }), exact: true }))
      .toHaveText(hit.filename);
    await expect(result.getByText(label, { exact: true })).toBeVisible();
    const snippet = result.getByTestId('search-snippet');
    await expect(snippet).toHaveText(hit.snippet);
    if (hit.language) await expect(snippet).toHaveAttribute('lang', hit.language);
    await expect(snippet.locator('mark').first()).toBeVisible();
    for (const mark of await snippet.locator('mark').allTextContents()) {
      expect(highlighted(mark), `highlight "${mark}" of hit ${index + 1} (${hit.filename}) for "${term}"`).toBe(true);
    }
  }
  return shown;
}

/** Creates a case through *Cases > New case* in the India taxonomy; checks the dialog's choices. Returns the case id. */
async function createIndiaCase(page: Page, title: string): Promise<string> {
  const items = await taxonomy(page);
  const caseType = items.case_types.find((item) => item.key === 'cheque_dishonour');
  const stage = items.procedural_stages.find((item) => item.key === 'pre_litigation');
  if (!caseType || !stage) throw new Error('The India taxonomy lacks cheque_dishonour or pre_litigation');

  await page.goto('/cases');
  await expect(pageHeading(page, tr('cases:title'))).toBeVisible({ timeout: CONTENT_TIMEOUT });
  await page.getByRole('button', { name: tr('cases:new_case'), exact: true }).first().click();
  const dialog = page.getByRole('dialog', { name: tr('cases:create.title') });
  await expect(dialog).toBeVisible();
  const titleField = dialog.getByRole('textbox', { name: new RegExp(`^${escapeRegExp(tr('cases:fields.title'))}`) });
  // The India profile's examples in the placeholders.
  await expect(titleField).toHaveAttribute('placeholder', tr('cases:form.title_placeholder_in'));
  await titleField.fill(title);

  // Exactly the firm's (India) case types and stages, by their English labels.
  const typeSelect = dialog.getByRole('combobox', { name: tr('cases:fields.case_type'), exact: true });
  const stageSelect = dialog.getByRole('combobox', { name: tr('cases:fields.procedural_stage'), exact: true });
  expect(await listboxOptions(page, typeSelect)).toEqual(items.case_types.map((item) => item.label_en));
  expect(await listboxOptions(page, stageSelect)).toEqual(items.procedural_stages.map((item) => item.label_en));
  await chooseOption(page, typeSelect, caseType.label_en);
  await chooseOption(page, stageSelect, stage.label_en);

  // The case language: the three India languages, English (the firm's default) preselected; no Hungarian.
  const language = dialog.getByTestId('case-language');
  await expect(language).toHaveValue('en');
  expect(await optionTexts(language)).toEqual(IN_LANGUAGES.map((code) => tr(`common:content_languages.${code}`)));
  await dialog.getByRole('textbox', { name: tr('cases:fields.client_name'), exact: true }).fill('Mulshi Valley Building Supplies Pvt. Ltd.');
  await dialog.getByRole('textbox', { name: tr('cases:fields.opposing_party'), exact: true }).fill('Vikram Kulkarni');
  await dialog.getByRole('button', { name: tr('cases:create.submit'), exact: true }).click();
  await expect(page).toHaveURL(CASE_PATH, { timeout: CONTENT_TIMEOUT });
  await expect(dialog).toHaveCount(0);
  await expect(pageHeading(page, title)).toBeVisible({ timeout: CONTENT_TIMEOUT });
  const caseId = CASE_PATH.exec(new URL(page.url()).pathname)?.[1];
  if (!caseId) throw new Error(`No case id in ${page.url()}`);
  return caseId;
}

// ---------------------------------------------------------------------------------------------
// 40 Documents in three languages, the scanned Marathi memo and Devanagari search
// ---------------------------------------------------------------------------------------------

test('40 India documents in English, Hindi and Marathi with Devanagari search', async ({ page }) => {
  await signInAs(page, IN_ADMIN);
  let caseId: string | null = null;
  try {
    const me = await apiJson<{
      firm: { legal_profile: string; document_languages: string[]; ocr_vision_fallback: boolean };
    }>(page, '/api/auth/me');
    expect(me.firm.legal_profile, 'firm C has the India legal profile').toBe('in');
    expect(me.firm.document_languages).toEqual([...IN_LANGUAGES]);
    const meta = await apiJson<MetaRow>(page, '/api/meta');
    // AI vision re-reads scans only while the deployment switch and the firm's own switch are on (the seed
    // has firm C's off; journey 50 switches it on for a while).
    const visionOn = meta.ocr_vision_fallback && me.firm.ocr_vision_fallback;
    const title = uniqueName('E2E India documents');

    await test.step('a case in the India taxonomy and languages', async () => {
      caseId = await createIndiaCase(page, title);
      await expect(page.getByTestId('case-language-row')).toContainText(tr('common:content_languages.en'));
      const created = await apiJson<{ content_language: string; case_type: string; procedural_stage: string }>(
        page,
        `/api/cases/${caseId}`,
      );
      expect(created).toMatchObject({ content_language: 'en', case_type: 'cheque_dishonour', procedural_stage: 'pre_litigation' });
      // Negative: a Hungarian case is refused for the India profile, and none is made.
      const refusedTitle = uniqueName('E2E refused hu case');
      const refused = await api(page, '/api/cases', {
        method: 'POST',
        json: { title: refusedTitle, case_type: 'cheque_dishonour', procedural_stage: 'pre_litigation', content_language: 'hu' },
      });
      expect(refused.status, 'POST /api/cases with content_language hu in the India firm').toBe(422);
      expect(refused.code).toBe('validation_error');
      expect(JSON.stringify(refused.body)).toContain('invalid_language');
      const listed = await apiJson<{ items: { title: string }[] }>(page, `/api/cases?q=${encodeURIComponent(refusedTitle)}`);
      expect(listed.items).toEqual([]);
    });
    if (caseId === null) throw new Error('No case was made');
    const id: string = caseId;

    await test.step('uploads with their own document languages', async () => {
      await selectCaseTab(page, 'documents', 'en');
      const select = page.getByRole('combobox', { name: tr('documents:upload_language.label'), exact: true });
      await expect(select).toHaveValue('en', { timeout: CONTENT_TIMEOUT });
      expect(await optionTexts(select)).toEqual(IN_LANGUAGES.map((code) => tr(`common:content_languages.${code}`)));
      // The search card appears only once the case has documents; the India placeholder comes with it.
      await expect(searchForm(page).form).toHaveCount(0);
      let done = 0;
      for (const language of IN_LANGUAGES) {
        const files = IN_FILES.filter((file) => file.language === language).map((file) => file.name);
        await select.selectOption(language);
        // The hints under the select follow the deployment, the firm's switch and the language (AI re-reading
        // of scans: Hindi, Marathi).
        const hint = (name: string) => page.locator(`[data-testid="upload-language-hint"][data-hint="${name}"]`);
        await expect(hint('ocr_unavailable')).toHaveCount(meta.ocr_content_languages.includes(language) ? 0 : 1);
        const vision = visionOn ? 'vision_hint' : 'vision_off_hint';
        await expect(hint(vision)).toHaveCount(language === 'en' ? 0 : 1);
        if (language !== 'en') {
          await expect(hint(vision)).toHaveText(tr(`documents:upload_language.${vision}`));
        }
        done += files.length;
        await uploadInLanguage(page, id, language, files, done);
      }
      // Negative: a Hungarian document is refused for the India profile.
      const refused = await uploadDocument(page, id, `in/${FILES.reply}`, { language: 'hu' });
      expect(refused.status, 'an upload with the document language hu in the India firm').toBe(422);
      expect(refused.code).toBe('validation_error');
      expect(JSON.stringify(refused.body)).toContain('invalid_language');
    });

    const documents = await waitForDocuments(page, id, IN_FILES.map((file) => file.name));
    const byName = new Map(documents.map((document) => [document.filename, document]));
    const memo = byName.get(FILES.memo);
    const reply = byName.get(FILES.reply);
    const receipt = byName.get(FILES.receipt);
    if (!memo || !reply || !receipt) throw new Error('An uploaded document is missing');

    await test.step('the documents table with each document language', async () => {
      // The refused upload made no document.
      expect(documents).toHaveLength(IN_FILES.length);
      await expect(page.getByTestId('document-row')).toHaveCount(IN_FILES.length, { timeout: CONTENT_TIMEOUT });
      await expect(page.getByTestId('documents-polling')).toHaveCount(0, { timeout: CONTENT_TIMEOUT });
      for (const file of IN_FILES) {
        const document = byName.get(file.name);
        expect(document?.content_language, `the stored language of ${file.name}`).toBe(file.language);
        const row = documentRow(page, file.name);
        await expect(row.locator('[data-status="ready"]')).toHaveText(tr('documents:status.ready'));
        const badge = row.getByTestId('language-badge');
        await expect(badge).toHaveAttribute('data-language', file.language);
        await expect(badge).toHaveText(tr(`common:content_languages.${file.language}`));
        if (file.name !== FILES.memo) {
          // The text documents: the language ingestion detected agrees, so no "language may be wrong" warning.
          expect(document?.detected_language, `the detected language of ${file.name}`).toBe(file.language);
          expect(document?.warnings ?? []).not.toContain('language_mismatch');
          await expect(row.locator('[data-warning="language_mismatch"]')).toHaveCount(0);
        }
      }
      // The search card, with the India profile's examples (a Devanagari word and the cheque number).
      await expect(searchForm(page).input).toHaveAttribute('placeholder', tr('documents:search.placeholder_in'));
    });

    let memoReadByOcr = false;
    await test.step('the scanned Marathi cheque return memo: OCR or the translated warning', async () => {
      const detail = await apiJson<DocumentDetailRow>(page, `/api/documents/${memo.id}`);
      const firstPage = detail.pages[0];
      if (!firstPage) throw new Error('The memo has no pages');
      const pageText = await apiJson<PageTextRow>(page, `/api/documents/${memo.id}/pages/${firstPage.page_no}`);
      const warnings = `ocr_engine=${meta.ocr_engine}, warnings: ${memo.warnings.join(', ') || 'none'}`;
      const unavailable = '[data-warning="ocr_unavailable"]';
      const ocrBadge = tr('documents:ocr_badge');
      const memoRow = documentRow(page, FILES.memo);
      await page.getByRole('link', { name: tr('documents:list.open', { name: FILES.memo }), exact: true }).click();
      await expect(pageHeading(page, FILES.memo)).toBeVisible({ timeout: CONTENT_TIMEOUT });
      const languageBar = page.getByTestId('document-language-bar');
      await expect(languageBar.getByTestId('language-badge')).toHaveAttribute('data-language', 'mr');
      // The stored page label is Marathi ("पृष्ठ 1"); the English interface shows "Page 1".
      expect(firstPage.label).toBe('पृष्ठ 1');
      await expect(page.getByRole('heading', { level: 3, name: tr('documents:page_label', { page: 1 }) })).toBeVisible();
      if (firstPage.method === 'vision') {
        // AI vision read it (FU-30): only while the deployment's and the firm's switches are on.
        test.info().annotations.push({
          type: 'ocr',
          description: `AI vision read the Marathi memo${meta.demo_mode ? ' (simulated by the demo provider)' : ''} (${warnings})`,
        });
        expect(visionOn, 'AI vision read the memo while a vision switch is off').toBe(true);
        expect(memo.ocr_used).toBe(true);
        expect(memo.warnings).not.toContain('ocr_unavailable');
        await expectVisionPage(page, { language: 'mr', text: pageText.text, demoMode: meta.demo_mode });
        // A real reading holds the cheque number, so search finds the memo; the demo text does not.
        memoReadByOcr = asciiDigits(pageText.text).includes(CHEQUE_NO);
        await page.getByRole('link', { name: tr('documents:viewer.back'), exact: true }).click();
        await expect(memoRow.getByText(ocrBadge, { exact: true })).toBeVisible({ timeout: CONTENT_TIMEOUT });
      } else if (memo.ocr_used) {
        memoReadByOcr = true;
        test.info().annotations.push({ type: 'ocr', description: `Tesseract read the Marathi memo (${warnings})` });
        expect(memo.warnings).not.toContain('ocr_unavailable');
        expect(firstPage.method).toBe('ocr');
        expect(pageText.text, 'the recognised text of the memo').toContain(CHEQUE_NO);
        const text = page.getByTestId('page-text');
        await expect(text).toHaveAttribute('lang', 'mr', { timeout: CONTENT_TIMEOUT });
        await expect(text).toContainText(CHEQUE_NO);
        await expect(page.getByText(tr('documents:viewer.empty_page_ocr'), { exact: true })).toHaveCount(0);
        await expect(page.getByTestId('ocr-confidence').first()).toBeVisible();
        await expect(languageBar.getByText(ocrBadge, { exact: true })).toBeVisible();
        await expect(languageBar.locator(unavailable)).toHaveCount(0);
        await page.getByRole('link', { name: tr('documents:viewer.back'), exact: true }).click();
        await expect(memoRow.getByText(ocrBadge, { exact: true })).toBeVisible({ timeout: CONTENT_TIMEOUT });
      } else if (memo.warnings.includes('ocr_unavailable')) {
        test.info().annotations.push({
          type: 'ocr',
          description: `no Tesseract: the memo was processed with the ocr_unavailable warning (${warnings})`,
        });
        expect(pageText.text.trim(), 'a scan without OCR has no text').toBe('');
        const warningBadge = languageBar.locator(unavailable);
        await expect(warningBadge).toHaveText(tr('documents:warnings.ocr_unavailable'));
        await warningBadge.hover();
        await expect(page.getByRole('tooltip')).toHaveText(tr('documents:warning_hints.ocr_unavailable'));
        await expect(page.getByText(tr('documents:viewer.empty_page'), { exact: true }).first()).toBeVisible();
        // The empty page says why: its scanned text could not be recognised (no Tesseract here).
        await expect(page.getByText(tr('documents:viewer.empty_page_ocr'), { exact: true })).toBeVisible();
        await expect(page.getByTestId('page-text')).toHaveCount(0);
        await page.getByRole('link', { name: tr('documents:viewer.back'), exact: true }).click();
        await expect(memoRow.locator(unavailable)).toHaveText(tr('documents:warnings.ocr_unavailable'), {
          timeout: CONTENT_TIMEOUT,
        });
        await expect(memoRow.getByText(ocrBadge, { exact: true })).toHaveCount(0);
      } else {
        throw new Error(`The memo was read neither by OCR nor by AI vision, nor flagged "ocr_unavailable" (${warnings})`);
      }
    });

    await test.step('the Marathi reply and the Hindi receipt in the viewer', async () => {
      // The reply: a Word file in paragraph blocks; the block with the cheque sentence, found through the API.
      const detail = await apiJson<DocumentDetailRow>(page, `/api/documents/${reply.id}`);
      let target: { index: number; label: string } | null = null;
      for (const [index, info] of detail.pages.entries()) {
        const text = await apiJson<PageTextRow>(page, `/api/documents/${reply.id}/pages/${info.page_no}`);
        if (text.text.includes(REPLY_CHEQUE_SENTENCE)) target = { index, label: info.label };
      }
      if (!target) throw new Error('No block of the reply holds the cheque sentence');
      expect(target.label, 'a Word block label').toMatch(/^¶ \d+–\d+$/);
      await page.getByRole('link', { name: tr('documents:list.open', { name: FILES.reply }), exact: true }).click();
      await expect(pageHeading(page, FILES.reply)).toBeVisible({ timeout: CONTENT_TIMEOUT });
      const firstLabel = detail.pages[0]?.label ?? '';
      await expect(page.getByRole('heading', { level: 3, name: firstLabel, exact: true })).toBeVisible();
      for (let step = 0; step < target.index; step += 1) {
        await page.getByRole('button', { name: tr('documents:viewer.next'), exact: true }).click();
      }
      await expect(page.getByRole('heading', { level: 3, name: target.label, exact: true })).toBeVisible();
      const text = page.getByTestId('page-text');
      await expect(text).toHaveAttribute('lang', 'mr', { timeout: CONTENT_TIMEOUT });
      await expect(text).toContainText(REPLY_CHEQUE_SENTENCE);
      await expect(page.getByTestId('document-language-bar').getByTestId('language-badge')).toHaveText(
        tr('common:content_languages.mr'),
      );

      // The Hindi receipt: Hindi text with its rupee amount, ending with the danda (its block opened with `?page=`).
      const receiptDetail = await apiJson<DocumentDetailRow>(page, `/api/documents/${receipt.id}`);
      let receiptPage: number | null = null;
      for (const info of receiptDetail.pages) {
        const text = await apiJson<PageTextRow>(page, `/api/documents/${receipt.id}/pages/${info.page_no}`);
        if (text.text.includes(RECEIPT_TOTAL_SENTENCE)) receiptPage = info.page_no;
      }
      if (receiptPage === null) throw new Error('No block of the receipt holds the total');
      await page.goto(`/cases/${id}/documents/${receipt.id}?page=${receiptPage}`);
      await expect(pageHeading(page, FILES.receipt)).toBeVisible({ timeout: CONTENT_TIMEOUT });
      const receiptText = page.getByTestId('page-text');
      await expect(receiptText).toHaveAttribute('lang', 'hi', { timeout: CONTENT_TIMEOUT });
      await expect(receiptText).toContainText(RECEIPT_TOTAL_SENTENCE);
      expect(RECEIPT_TOTAL_SENTENCE.endsWith(DANDA)).toBe(true);
      await page.getByRole('link', { name: tr('documents:viewer.back'), exact: true }).click();
      await expect(caseTab(page, 'documents', 'en')).toHaveAttribute('aria-selected', 'true', { timeout: CONTENT_TIMEOUT });
    });

    await test.step(`search for ${CHEQUE_MR} (cheque, in Marathi)`, async () => {
      const hits = await searchAndCompare(page, id, CHEQUE_MR, (mark) => mark.includes(CHEQUE_MR));
      expect(hits.map((hit) => hit.filename)).toContain(FILES.reply);
      const replyHit = hits.find((hit) => hit.filename === FILES.reply);
      expect(replyHit?.language).toBe('mr');
      // A hit opens its passage in the viewer, marked as a search hit.
      const index = hits.findIndex((hit) => hit.filename === FILES.reply);
      await searchForm(page).results.nth(index).getByRole('link').click();
      await expect(pageHeading(page, FILES.reply)).toBeVisible({ timeout: CONTENT_TIMEOUT });
      const passage = page.locator(`[data-highlighted="true"][data-chunk-id="${replyHit?.chunk_id ?? ''}"]`);
      await expect(passage).toBeVisible({ timeout: CONTENT_TIMEOUT });
      await expect(passage).toContainText(tr('documents:viewer.highlighted_search'));
      await expect(passage).toContainText(CHEQUE_MR);
      await page.getByRole('link', { name: tr('documents:viewer.back'), exact: true }).click();
      await expect(searchForm(page).input).toHaveValue(CHEQUE_MR, { timeout: CONTENT_TIMEOUT });
    });

    await test.step(`search for the Devanagari digits ${CHEQUE_NO_DEVANAGARI}`, async () => {
      const hits = await searchAndCompare(page, id, CHEQUE_NO_DEVANAGARI, (mark) => asciiDigits(mark).includes(CHEQUE_NO));
      const files = hits.map((hit) => hit.filename);
      // The Devanagari digits match the Marathi reply's own digits and the Latin ones of the English documents.
      expect(files).toEqual(expect.arrayContaining([FILES.reply, FILES.notice, FILES.statement]));
      const marks = await searchForm(page).results.locator('mark').allTextContents();
      expect(marks, 'a Devanagari-digit highlight').toContain(CHEQUE_NO_DEVANAGARI);
      expect(marks, 'a Latin-digit highlight').toContain(CHEQUE_NO);
      // The memo is found only once OCR (or AI vision) has read its cheque number.
      if (memoReadByOcr) expect(files).toContain(FILES.memo);
      else expect(files).not.toContain(FILES.memo);
      // The same hits as for the Latin digits.
      const latin = await apiJson<SearchBody>(page, `/api/cases/${id}/search?q=${CHEQUE_NO}&limit=21`);
      expect(latin.items.map((hit) => hit.chunk_id).sort()).toEqual(hits.map((hit) => hit.chunk_id).sort());
    });

    await test.step('negative: a Marathi word too common to be searched alone', async () => {
      const { input, submit, summary, results } = searchForm(page);
      await input.fill(COMMON_MR_WORD);
      await submit.click();
      await expect(summary).toHaveText(tr('documents:search.no_results', { query: COMMON_MR_WORD }), { timeout: CONTENT_TIMEOUT });
      await expect(page.getByTestId('search-common-words')).toHaveText(
        tr('documents:search.common_words', { words: COMMON_MR_WORD }),
      );
      await expect(results).toHaveCount(0);
      const body = await apiJson<SearchBody>(page, `/api/cases/${id}/search?q=${encodeURIComponent(COMMON_MR_WORD)}&limit=21`);
      expect(body).toEqual({ items: [], ignored_words: [COMMON_MR_WORD] });
    });
  } finally {
    await cleanUpCase(page, caseId);
    await trySignOut(page);
  }
});

// ---------------------------------------------------------------------------------------------
// 41 Q&A and a draft in the case language (Marathi), in the Marathi interface
// ---------------------------------------------------------------------------------------------

/** The Marathi framing of a demo answer (`ANSWER_TEXTS["mr"]` of `backend/verdictum/ai/demo/qa.py`). */
const MR_ANSWER_INTRO = 'प्रश्नाशी संबंधित उतारे खाली दिले आहेत:';
const MR_NO_ANSWER = 'अपलोड केलेल्या कागदपत्रांत या प्रश्नाचे उत्तर सापडले नाही.';

/** A Marathi question the Marathi reply answers (the seed's question on the sample case: what the reply says about cash). */
const MR_QUESTION = 'उत्तर नोटिशीत रोख रकमेबद्दल काय म्हटले आहे?';
/** A Marathi question the documents cannot answer ("What is the weather forecast for the monsoon?"). */
const MR_UNANSWERABLE = 'पावसाळ्यातील हवामानाचा अंदाज काय आहे?';
/** The cash part-payment in the reply ("रोख", cash). */
const CASH_MR = 'रोख';

/** The Marathi starter complaint (`services/template_library.py`, template T5 of the India design). */
const MR_COMPLAINT_TEMPLATE = 'फिर्याद – धनादेश अनादर (एनआय कायदा कलम 138/142) – मराठी';

/** The documents the Marathi draft draws its facts from (no scan: nothing waits for OCR). */
const DRAFT_FILES = [FILES.notice, FILES.receipt, FILES.reply, FILES.statement] as const;

interface QACitation {
  chunk_id: string;
  document_id: string;
  filename: string;
  label: string;
  cited_text: string;
}

interface QAExchangeBody {
  id: string;
  question: string;
  answer: { blocks: { text: string; citations: QACitation[] }[] };
}

/** A source of an analysis result, verified against the stored passage text. */
interface SourceRow {
  quote: string;
  verified: boolean;
  filename: string | null;
}

/** `GET /api/analyses/{id}` of a facts run (the fields the journey reads). */
interface FactsRunBody {
  result: {
    review: { items_total: number; supported: number; unverified: number; no_source: number };
    parties: { name: string; sources: SourceRow[] }[];
    amounts: { amount: string; currency: string; sources: SourceRow[] }[];
  } | null;
}

interface DraftParagraph {
  id: string;
  text: string;
}

interface DraftDetailBody {
  id: string;
  title: string;
  current_version_no: number;
  current: {
    content: {
      generation?: { output_language?: string };
      sections: { key: string; title: string; kind: string; paragraphs: DraftParagraph[] }[];
    };
  } | null;
}

/** Asks `question` on the open Q&A tab (in the interface language `language`) and returns the stored exchange. */
async function ask(page: Page, caseId: string, question: string, language: Language = 'mr'): Promise<QAExchangeBody> {
  const qaPath = `/api/cases/${caseId}/qa`;
  const tab = page.getByTestId('qa-tab');
  await tab.getByRole('textbox', { name: tr('qa:question_label', {}, language), exact: true }).fill(question);
  const [response] = await Promise.all([
    page.waitForResponse((candidate) => answers(candidate, 'POST', qaPath), { timeout: JOB_TIMEOUT }),
    tab.getByRole('button', { name: tr('qa:ask', {}, language), exact: true }).click(),
  ]);
  failOnRateLimit('The question', 'ai', response.status(), response.headers()['retry-after']);
  expect(response.status(), 'POST /qa').toBe(200);
  const exchange = (await response.json()) as QAExchangeBody;
  expect(exchange.question).toBe(question);
  await expect(page.getByTestId('qa-pending')).toHaveCount(0, { timeout: CONTENT_TIMEOUT });
  return exchange;
}

test('41 India Q&A, facts and a draft in the case language (Marathi)', async ({ page }) => {
  // The advocate keeps the Marathi interface he has (`language: null`): nothing to restore.
  await signInAs(page, IN_ADVOCATE, { language: null });
  let caseId: string | null = null;
  try {
    await expect(page.locator('html')).toHaveAttribute('lang', 'mr', { timeout: CONTENT_TIMEOUT });
    const created = await createCaseViaApi(page, {
      title: uniqueName('E2E Marathi case'),
      case_type: 'cheque_dishonour',
      procedural_stage: 'filing',
      content_language: 'mr',
      client_name: 'Mulshi Valley Building Supplies Pvt. Ltd.',
      opposing_party: 'Vikram Kulkarni',
    });
    caseId = created.id;
    expect(created.content_language).toBe('mr');
    // The Marathi reply without a language (it gets the case's), the English and Hindi files with their own.
    for (const name of DRAFT_FILES) {
      const own = IN_FILES.find((file) => file.name === name)?.language ?? 'mr';
      const [uploaded] = await uploadDocuments(page, created.id, [`in/${name}`], own === 'mr' ? {} : { language: own });
      expect(uploaded?.content_language, `the document language of ${name}`).toBe(own);
    }
    await waitForDocuments(page, created.id, [...DRAFT_FILES]);

    await test.step('a question in Marathi, answered in Marathi with verified citations', async () => {
      await page.goto(`/cases/${created.id}/qa`);
      await expect(caseTab(page, 'qa', 'mr')).toHaveAttribute('aria-selected', 'true', { timeout: CONTENT_TIMEOUT });
      const tab = page.getByTestId('qa-tab');
      const send = tab.getByRole('button', { name: tr('qa:ask', {}, 'mr'), exact: true });
      // Negative: an empty question is refused in the form, in Marathi, and never sent.
      const sent: string[] = [];
      page.on('request', (request) => {
        if (request.method() === 'POST' && new URL(request.url()).pathname === `/api/cases/${created.id}/qa`) sent.push(request.url());
      });
      await send.click();
      await expect(tab.getByText(tr('qa:required', {}, 'mr'), { exact: true })).toBeVisible();
      await page.evaluate(() => new Promise<void>((resolve) => requestAnimationFrame(() => requestAnimationFrame(() => resolve()))));
      expect(sent, 'an empty question was sent').toEqual([]);

      const exchange = await ask(page, created.id, MR_QUESTION);
      const blocks = exchange.answer.blocks;
      expect(blocks[0]?.text.trim(), 'the answer is framed in Marathi').toBe(MR_ANSWER_INTRO);
      const closing = blocks[blocks.length - 1]?.text.trim() ?? '';
      expect(hasDevanagari(closing), 'the closing line is Marathi').toBe(true);
      expect(closing.endsWith('.'), 'Marathi ends sentences with a full stop').toBe(true);
      expect(closing.includes(DANDA), 'no danda in Marathi text').toBe(false);
      const cited = blocks.filter((block) => block.citations.length > 0);
      expect(cited.length, 'the answer cites the documents').toBeGreaterThan(0);
      const citations = cited.flatMap((block) => block.citations);
      expect(citations.map((citation) => citation.filename)).toContain(FILES.reply);
      expect(cited.some((block) => block.text.includes(CASH_MR)), 'a cited quote about the cash payment').toBe(true);

      const view = page.locator(`[data-testid="qa-exchange"][data-exchange-id="${exchange.id}"]`);
      await expect(view.getByTestId('qa-question')).toContainText(MR_QUESTION);
      const answerText = view.getByTestId('qa-answer-text');
      await expect(answerText).toContainText(MR_ANSWER_INTRO);
      await expect(answerText).toContainText(CASH_MR);
      const chips = view.getByTestId('citation-chip');
      await expect(chips.first()).toBeVisible();
      await expect(view.locator('[data-testid="citation-chip"] button[data-verified="false"]')).toHaveCount(0);
      await expect(view.locator('[data-testid="citation-chip"] button[data-verified="true"]').first()).toBeVisible();
      // The source drawer, in Marathi, shows the cited Marathi passage.
      await view.locator('[data-testid="citation-chip"] button').first().click();
      const drawer = page.getByRole('dialog', { name: tr('source.drawer_title', {}, 'mr'), exact: true });
      await expect(drawer).toBeVisible();
      await expect(drawer.getByTestId('passage-text')).toBeVisible({ timeout: CONTENT_TIMEOUT });
      await expect(drawer.getByText(tr('source.verified', {}, 'mr'), { exact: true }).first()).toBeVisible();
      await page.keyboard.press('Escape');
      await expect(drawer).toBeHidden();

      // Negative: a question the documents cannot answer gets the explicit Marathi "no answer", without citations.
      const none = await ask(page, created.id, MR_UNANSWERABLE);
      expect(none.answer.blocks.map((block) => block.text.trim())).toEqual([MR_NO_ANSWER]);
      expect(none.answer.blocks.flatMap((block) => block.citations)).toEqual([]);
      const noneView = page.locator(`[data-testid="qa-exchange"][data-exchange-id="${none.id}"]`);
      await expect(noneView.getByTestId('qa-answer-text')).toContainText(MR_NO_ANSWER);
      await expect(noneView.getByTestId('citation-chip')).toHaveCount(0);
    });

    await test.step('the facts step: parties and rupee amounts, the Hindi and Marathi quotes verified', async () => {
      await page.goto(`/cases/${created.id}/analysis`);
      const panel = page.getByTestId('step-panel-facts');
      const run = panel.getByRole('button', { name: tr('analysis:actions.run', {}, 'mr'), exact: true });
      await expect(run).toBeVisible({ timeout: CONTENT_TIMEOUT });
      const analysesPath = `/api/cases/${created.id}/analyses`;
      const [started] = await Promise.all([
        page.waitForResponse((candidate) => answers(candidate, 'POST', analysesPath), { timeout: CONTENT_TIMEOUT }),
        run.click(),
      ]);
      failOnRateLimit('Starting the facts step', 'ai', started.status(), started.headers()['retry-after']);
      expect(started.status(), 'POST /analyses').toBe(202);
      const result = panel.getByTestId('run-result');
      await expect(result).toBeVisible({ timeout: JOB_TIMEOUT });
      const runs = await apiJson<{ id: string; status: string }[]>(page, `${analysesPath}?step=facts`);
      expect(runs.map((item) => item.status)).toEqual(['succeeded']);
      const facts = (await apiJson<FactsRunBody>(page, `/api/analyses/${runs[0]?.id ?? ''}`)).result;
      if (!facts) throw new Error('The facts run has no result');
      // Every statement has a verified quote, the Devanagari ones of the Hindi receipt and the Marathi reply included.
      expect(facts.review.supported, 'supported statements').toBeGreaterThan(0);
      const sources = [...facts.parties, ...facts.amounts].flatMap((item) => item.sources);
      for (const file of [FILES.receipt, FILES.reply]) {
        const quote = sources.find((source) => source.filename === file && hasDevanagari(source.quote));
        expect(quote, `a quote from ${file}`).toBeDefined();
        expect(quote?.verified, `the quote from ${file} is verified against the stored text`).toBe(true);
      }
      // The cheque amount as written in the documents: Indian (lakh) grouping, in rupees.
      const cheque = facts.amounts.find((amount) => asciiDigits(amount.amount).replace(/\D/g, '') === '450000');
      expect(cheque?.amount, 'the cheque amount').toMatch(/^[0-9०-९]{1,2}(,[0-9०-९]{2})+,[0-9०-९]{3}$/);
      expect(cheque?.currency).toBe('INR');
      await expect(result.getByTestId('review-banner').getByTestId('review-summary')).toHaveText(
        tr(
          'analysis:review.summary',
          {
            total: facts.review.items_total,
            supported: facts.review.supported,
            unverified: facts.review.unverified,
            no_source: facts.review.no_source,
          },
          'mr',
        ),
      );
      const amountRows = result.getByTestId('facts-amounts').locator('tbody tr');
      await expect(amountRows).toHaveCount(facts.amounts.length);
      await expect(amountRows.filter({ hasText: `${cheque?.amount ?? ''} INR` }).first()).toBeVisible();
      const partyRows = result.getByTestId('facts-parties').locator('tbody tr');
      await expect(partyRows).toHaveCount(facts.parties.length);
      for (const [index, party] of facts.parties.entries()) {
        await expect(partyRows.nth(index).locator('td').first()).toHaveText(party.name);
      }
    });

    await test.step('a draft from the Marathi starter complaint, written in Marathi', async () => {
      await page.goto(`/cases/${created.id}/drafts`);
      const draftsTab = page.getByTestId('drafts-tab');
      await draftsTab.getByRole('button', { name: tr('drafts:new_draft', {}, 'mr'), exact: true }).first().click();
      const dialog = page.getByRole('dialog', { name: tr('drafts:new.title', {}, 'mr'), exact: true });
      await expect(dialog).toBeVisible();
      // Filtered to the case's type and stage: the English and the Marathi complaint, each with its language.
      const options = dialog.getByTestId('template-option');
      await expect(options.first()).toBeVisible({ timeout: CONTENT_TIMEOUT });
      const template = dialog.getByRole('radio', { name: MR_COMPLAINT_TEMPLATE, exact: true });
      await expect(template).toBeVisible();
      await expect(
        options.filter({ hasText: MR_COMPLAINT_TEMPLATE }).getByTestId('template-option-language'),
      ).toHaveText(tr('templates:languages.mr', {}, 'mr'));
      await template.click();
      const title = uniqueName('e2e-mr-draft');
      await dialog.getByRole('textbox', { name: tr('drafts:new.title_label', {}, 'mr'), exact: true }).fill(title);
      const draftsPath = `/api/cases/${created.id}/drafts`;
      const [response] = await Promise.all([
        page.waitForResponse((candidate) => answers(candidate, 'POST', draftsPath), { timeout: CONTENT_TIMEOUT }),
        dialog.getByRole('button', { name: tr('drafts:new.submit', {}, 'mr'), exact: true }).click(),
      ]);
      failOnRateLimit('Generating the draft', 'ai', response.status(), response.headers()['retry-after']);
      expect(response.status(), 'POST /drafts').toBe(202);
      const summary = (await response.json()) as { id: string };
      const openName = { name: tr('drafts:list.open', { title }, 'mr'), exact: true };
      const row = draftsTab.getByTestId('draft-row').filter({ has: page.getByRole('link', openName) });
      await expect(row, 'waiting for the draft generation').toHaveAttribute('data-generation', /^(idle|failed)$/, {
        timeout: JOB_TIMEOUT,
      });
      await expect(row, 'the draft generation failed').toHaveAttribute('data-generation', 'idle');

      // Stored: written in Marathi, with the cheque number and the amount from the documents.
      const draft = await apiJson<DraftDetailBody>(page, `/api/drafts/${summary.id}`);
      const content = draft.current?.content;
      expect(content?.generation?.output_language, 'the draft language').toBe('mr');
      const paragraphs = (content?.sections ?? []).flatMap((section) => section.paragraphs.map((paragraph) => paragraph.text));
      const text = paragraphs.join('\n');
      expect(hasDevanagari(text)).toBe(true);
      expect(asciiDigits(text), 'the cheque number').toContain(CHEQUE_NO);
      expect(asciiDigits(text).replace(/[\s,]/g, ''), 'the cheque amount (₹ 4,50,000)').toContain('450000');
      expect(text, 'a Hungarian missing-data marker in an India draft').not.toContain('[[HIÁNYZÓ');

      // The editor shows the Marathi text marked as Marathi.
      await row.getByRole('link', openName).click();
      await expect(pageHeading(page, title)).toBeVisible({ timeout: CONTENT_TIMEOUT });
      const firstParagraph = page.getByTestId('draft-paragraph').first();
      await expect(firstParagraph).toBeVisible({ timeout: CONTENT_TIMEOUT });
      await expect(firstParagraph.locator('[lang="mr"]').first()).toBeVisible();
      await expect(page.locator('[data-testid="draft-paragraph"] [lang]:not([lang="mr"])')).toHaveCount(0);
    });
  } finally {
    await cleanUpCase(page, caseId);
    await trySignOut(page);
  }
});

// ---------------------------------------------------------------------------------------------
// 42 The India taxonomy and starter templates, and AI costs in rupees
// ---------------------------------------------------------------------------------------------

/** A row of `GET /api/templates`. */
interface TemplateRow {
  id: string;
  name: string;
  case_type: string | null;
  language: string | null;
  is_starter: boolean;
  sections: { key: string; kind: string }[];
}

/**
 * A rupee amount as the interface shows it (`formatRupees` of `src/i18n/format.ts`): Latin digits,
 * Indian (lakh) grouping and `₹` before the amount, in English, Hindi and Marathi alike.
 */
function rupees(amount: number, fractionDigits = 2): string {
  return new Intl.NumberFormat('en-IN', {
    style: 'currency',
    currency: 'INR',
    minimumFractionDigits: fractionDigits,
    maximumFractionDigits: fractionDigits,
  }).format(amount);
}

/** The rate as the hints show it (`formatRate`): `₹95.95`. */
function rate(value: number): string {
  return new Intl.NumberFormat('en-IN', {
    style: 'currency',
    currency: 'INR',
    minimumFractionDigits: 2,
    maximumFractionDigits: 4,
  }).format(value);
}

/** The largest monthly budget the API accepts, in US$ (`MAX_BUDGET_USD` of `features/admin/adminUtils.ts`). */
const MAX_BUDGET_USD = 100_000;

test('42 India starter templates, taxonomy filters and rupee amounts', async ({ page }) => {
  // The clean-ups of the court-papers step (a case, and the admin's details for court papers).
  const CASE_CLEANUP = `42-case-${RUN_STAMP}`;
  const PROFILE_CLEANUP = `42-advocate-profile-${RUN_STAMP}`;
  await signInAs(page, IN_ADMIN);
  try {
    await test.step('the starter templates in English, Hindi and Marathi', async () => {
      const templates = await apiJson<TemplateRow[]>(page, '/api/templates');
      const languages = [...new Set(templates.map((template) => template.language))].sort();
      expect(languages, 'the starter templates of the India profile').toEqual(['en', 'hi', 'mr']);
      await page.goto('/templates');
      await expect(pageHeading(page, tr('templates:title'))).toBeVisible({ timeout: CONTENT_TIMEOUT });
      const rows = page.getByTestId('template-row');
      await expect(rows).toHaveCount(templates.length, { timeout: CONTENT_TIMEOUT });
      await expect(rows.getByTestId('starter-badge')).toHaveCount(templates.filter((template) => template.is_starter).length);
      for (const template of templates) {
        const row = rows.filter({
          has: page.getByRole('link', { name: tr('templates:list.open', { name: template.name }), exact: true }),
        });
        const cell = row.getByTestId('template-language');
        await expect(cell).toHaveAttribute('data-language', template.language ?? '');
        await expect(cell).toHaveText(tr(`templates:languages.${template.language ?? 'en'}`));
      }

      // The language filter offers the profile's three languages (no Hungarian) and narrows the list.
      const languageFilter = page.getByTestId('template-language-filter');
      expect(await optionTexts(languageFilter)).toEqual([
        tr('templates:list.any_language'),
        ...IN_LANGUAGES.map((code) => tr(`templates:languages.${code}`)),
      ]);
      await languageFilter.selectOption('mr');
      await expect(page).toHaveURL(/[?&]language=mr(&|$)/);
      const marathi = await apiJson<TemplateRow[]>(page, '/api/templates?language=mr');
      expect(marathi.length, 'Marathi starter templates').toBeGreaterThan(0);
      await expect(rows).toHaveCount(marathi.length, { timeout: CONTENT_TIMEOUT });
      await expect(rows.locator('[data-testid="template-language"]:not([data-language="mr"])')).toHaveCount(0);
      await expect(
        rows.getByRole('link', { name: tr('templates:list.open', { name: MR_COMPLAINT_TEMPLATE }), exact: true }),
      ).toBeVisible();

      // The case-type filter lists the India case types; there is no Marathi consumer template: the empty state.
      const items = await taxonomy(page);
      const typeFilter = page.getByRole('combobox', { name: tr('templates:fields.case_type'), exact: true });
      expect(await optionTexts(typeFilter)).toEqual([
        tr('templates:list.any'),
        ...items.case_types.map((item) => item.label_en),
      ]);
      const consumerMarathi = await apiJson<TemplateRow[]>(page, '/api/templates?language=mr&case_type=consumer');
      expect(consumerMarathi).toEqual([]);
      await typeFilter.selectOption('consumer');
      await expect(page.getByText(tr('templates:list.no_match'), { exact: true })).toBeVisible({ timeout: CONTENT_TIMEOUT });
      await expect(rows).toHaveCount(0);
      await page.getByRole('button', { name: tr('templates:list.clear_filters'), exact: true }).click();
      await expect(rows).toHaveCount(templates.length, { timeout: CONTENT_TIMEOUT });
      expect(new URL(page.url()).search).toBe('');

      // A Marathi starter template opened: the starter notice, Marathi as its language (options: the profile's).
      await page.getByRole('link', { name: tr('templates:list.open', { name: MR_COMPLAINT_TEMPLATE }), exact: true }).click();
      await expect(pageHeading(page, MR_COMPLAINT_TEMPLATE)).toBeVisible({ timeout: CONTENT_TIMEOUT });
      await expect(page.getByTestId('starter-notice')).toContainText(tr('templates:starter.title'));
      // In the page (the header's interface language switch has the same name).
      const language = page.getByRole('main').getByRole('combobox', { name: tr('templates:fields.language'), exact: true });
      await expect(language).toHaveValue('mr');
      expect(await optionTexts(language)).toEqual(IN_LANGUAGES.map((code) => tr(`templates:languages.${code}`)));
    });

    await test.step('AI costs in rupees at the deployment rate', async () => {
      const meta = await apiJson<MetaRow>(page, '/api/meta');
      const inrRate = Number(meta.usd_inr_rate);
      expect(inrRate, 'usd_inr_rate of /api/meta').toBeGreaterThan(0);
      const usage = await apiJson<{
        totals: { cost_usd: number | string; runs: number };
        budget: { monthly_usd: number | string | null; spent_this_month_usd: number | string };
      }>(page, '/api/admin/usage');
      expect(usage.budget.monthly_usd, 'firm C has a monthly budget (the seed: US$30)').not.toBeNull();
      const budget = Number(usage.budget.monthly_usd);
      const spent = Number(usage.budget.spent_this_month_usd);
      const rateHint = tr('admin:money.rate_hint', { rate: rate(inrRate) });

      // The dashboard's tile (admins only).
      await page.goto('/');
      const tile = page.getByTestId('ai-cost-tile');
      await expect(tile).toContainText(tr('cases:dashboard.ai_cost.title'), { timeout: CONTENT_TIMEOUT });
      await expect(tile).toContainText(rupees(spent * inrRate));
      await expect(tile).toContainText(tr('cases:dashboard.ai_cost.budget', { amount: rupees(budget * inrRate) }));
      await expect(tile).not.toContainText('US$');

      // The usage page: the total, the budget card and the rate hint, all in rupees.
      await page.goto('/admin/usage');
      await expect(pageHeading(page, tr('admin:usage.title'))).toBeVisible({ timeout: CONTENT_TIMEOUT });
      await expect(page.getByTestId('kpi-cost-value')).toHaveText(rupees(Number(usage.totals.cost_usd) * inrRate), {
        timeout: CONTENT_TIMEOUT,
      });
      await expect(page.getByTestId('budget-card')).toContainText(
        tr('admin:usage.budget.spent_of', { spent: rupees(spent * inrRate), limit: rupees(budget * inrRate) }),
      );
      await expect(page.getByTestId('usage-rate-hint')).toHaveText(rateHint);

      // The budget field: whole rupees, with the rupee label and the rate.
      await page.goto('/admin/settings');
      await expect(pageHeading(page, tr('admin:settings.title'))).toBeVisible({ timeout: CONTENT_TIMEOUT });
      const field = page.getByRole('textbox', { name: tr('admin:settings.budget.label_inr'), exact: true });
      const shown = rupees(Math.round(budget * inrRate), 0);
      await expect(field).toHaveValue(shown, { timeout: CONTENT_TIMEOUT });
      await expect(page.getByTestId('budget-rate-hint')).toHaveText(rateHint);
      // Boundary: above the largest budget the error names the limit in rupees with Indian grouping
      // (US$100,000 = ₹95,95,000 at the default rate), and nothing can be saved.
      const save = page.getByRole('button', { name: tr('admin:settings.save'), exact: true });
      await expect(save).toBeDisabled();
      const limit = rupees(Math.floor(MAX_BUDGET_USD * inrRate + 1e-6), 0);
      expect(limit, 'lakh grouping').toMatch(/^₹\d{1,2}(,\d{2})+,\d{3}$/);
      const tooHigh = page.getByText(tr('admin:settings.budget.errors.budget_range_inr', { max: limit }), { exact: true });
      await field.fill(String(Math.floor(MAX_BUDGET_USD * inrRate) + 1));
      await expect(tooHigh).toBeVisible();
      await expect(save).toBeDisabled();
      await field.fill(String(Math.round(budget * inrRate)));
      await expect(field).toHaveValue(shown);
      await expect(tooHigh).toHaveCount(0);
      await expect(save).toBeDisabled();
      // Nothing was saved.
      const after = await apiJson<{ monthly_ai_budget_usd: number | string | null }>(page, '/api/admin/settings');
      expect(Number(after.monthly_ai_budget_usd)).toBe(budget);
    });

    await test.step('court papers: the advocate details, a Vakil Patra and its filing copy in Word and PDF', async () => {
      // The admin's details for court papers, on Account security; put back as they were afterwards.
      const before = await apiJson<AdvocateProfileRow>(page, '/api/auth/me/advocate-profile');
      deferCleanup(PROFILE_CLEANUP, IN_ADMIN, "put back the admin's details for court papers", async (cleanupPage) => {
        await apiJson(cleanupPage, '/api/auth/me/advocate-profile', { method: 'PUT', json: before });
      });
      const printedName = uniqueName('ADV. E2E ADVOCATE');
      await page.goto('/account/security');
      const card = page.getByTestId('advocate-profile-card');
      await expect(card.getByRole('heading', { name: tr('account:advocate_profile.title'), exact: true })).toBeVisible({
        timeout: CONTENT_TIMEOUT,
      });
      const nameField = card.getByRole('textbox', { name: tr('account:advocate_profile.name'), exact: true });
      await expect(nameField).toBeVisible({ timeout: CONTENT_TIMEOUT });
      await nameField.fill(printedName);
      await card.getByRole('textbox', { name: tr('account:advocate_profile.designation'), exact: true }).fill('Advocate');
      await card.getByRole('textbox', { name: tr('account:advocate_profile.enrolment_no'), exact: true }).fill('');
      const [saved] = await Promise.all([
        page.waitForResponse((candidate) => answers(candidate, 'PUT', '/api/auth/me/advocate-profile'), {
          timeout: CONTENT_TIMEOUT,
        }),
        card.getByRole('button', { name: tr('account:advocate_profile.save'), exact: true }).click(),
      ]);
      expect(saved.status(), 'PUT /api/auth/me/advocate-profile').toBe(200);
      await expect(notificationWith(page, tr('account:advocate_profile.saved'))).toBeVisible();
      expect(await apiJson<AdvocateProfileRow>(page, '/api/auth/me/advocate-profile')).toMatchObject({
        name: printedName,
        designation: 'Advocate',
        enrolment_no: null,
      });

      // A SARFAESI case at the filing stage, with its court, and one processed document.
      const created = await createCaseViaApi(page, {
        title: uniqueName('E2E court papers'),
        case_type: 'sarfaesi',
        procedural_stage: 'filing',
        content_language: 'en',
        court_name: DRT_COURT,
      });
      deferCaseDeletion(CASE_CLEANUP, IN_ADMIN, created.id, `the case "${created.title}"`);
      await uploadDocuments(page, created.id, [`in/${FILES.notice}`]);
      await waitForDocuments(page, created.id, [FILES.notice]);

      // A draft from the Vakil Patra starter, offered for the case's type and stage.
      await page.goto(`/cases/${created.id}/drafts`);
      const draftsTab = page.getByTestId('drafts-tab');
      await draftsTab.getByRole('button', { name: tr('drafts:new_draft'), exact: true }).first().click();
      const dialog = page.getByRole('dialog', { name: tr('drafts:new.title'), exact: true });
      const template = dialog.getByRole('radio', { name: VAKALATNAMA_TEMPLATE, exact: true });
      await expect(template).toBeVisible({ timeout: CONTENT_TIMEOUT });
      await template.click();
      const title = uniqueName('e2e-vakalatnama');
      await dialog.getByRole('textbox', { name: tr('drafts:new.title_label'), exact: true }).fill(title);
      const draftsPath = `/api/cases/${created.id}/drafts`;
      const [response] = await Promise.all([
        page.waitForResponse((candidate) => answers(candidate, 'POST', draftsPath), { timeout: CONTENT_TIMEOUT }),
        dialog.getByRole('button', { name: tr('drafts:new.submit'), exact: true }).click(),
      ]);
      failOnRateLimit('Generating the draft', 'ai', response.status(), response.headers()['retry-after']);
      expect(response.status(), 'POST /drafts').toBe(202);
      const summary = (await response.json()) as { id: string };
      const openName = { name: tr('drafts:list.open', { title }), exact: true };
      const row = draftsTab.getByTestId('draft-row').filter({ has: page.getByRole('link', openName) });
      await expect(row, 'waiting for the draft generation').toHaveAttribute('data-generation', /^(idle|failed)$/, {
        timeout: JOB_TIMEOUT,
      });
      await expect(row, 'the draft generation failed').toHaveAttribute('data-generation', 'idle');

      // Stored: the court in the cause title, the admin's printed name, the empty enrolment number marked.
      const draft = await apiJson<DraftDetailBody>(page, `/api/drafts/${summary.id}`);
      const text = (draft.current?.content.sections ?? [])
        .flatMap((section) => section.paragraphs.map((paragraph) => paragraph.text))
        .join('\n');
      expect(text).toContain(`IN THE HON'BLE ${DRT_COURT}`);
      expect(text).toContain(printedName);
      expect(text).toContain(`[[MISSING: ${MISSING_ENROLMENT_LABEL}]]`);

      // The filing copy as Word: the check lists the missing field first, then the clean file downloads.
      await row.getByRole('link', openName).click();
      await expect(pageHeading(page, title)).toBeVisible({ timeout: CONTENT_TIMEOUT });
      const exportMenu = page.getByTestId('draft-export-menu');
      const filingCheck = page.getByRole('dialog', { name: tr('drafts:export_menu.check_title'), exact: true });
      await exportMenu.click();
      await page.getByTestId('export-filing-docx').click();
      await expect(filingCheck).toBeVisible();
      await expect(filingCheck.getByTestId('filing-check-missing')).toContainText(MISSING_ENROLMENT_LABEL);
      const word = await waitForDownload(page, () => filingCheck.getByTestId('filing-check-download').click());
      expect(word.suggestedFilename()).toBe(`${title}_v1_filing.docx`);
      const wordBytes = await downloadBytes(word);
      expect(wordBytes.subarray(0, 4).toString('latin1'), 'the Word file is not a ZIP archive').toBe('PK\u0003\u0004');
      const documentPart = zipEntries(wordBytes).find((entry) => entry.name === 'word/document.xml');
      expect(documentPart, 'no word/document.xml in the filing copy').toBeDefined();
      const documentXml = zipText(wordBytes, documentPart!);
      expect(documentXml, 'the filing copy lacks the printed name').toContain(printedName);
      expect(documentXml, 'the filing copy carries the review notice').not.toContain(REVIEW_NOTICE_EN);

      // The filing copy as PDF, where the server converts with LibreOffice.
      const meta = await apiJson<{ pdf_export?: boolean }>(page, '/api/meta');
      await exportMenu.click();
      const pdfItem = page.getByTestId('export-filing-pdf');
      if (meta.pdf_export !== true) {
        await expect(pdfItem).toHaveAttribute('aria-disabled', 'true');
        await page.keyboard.press('Escape');
        test.info().annotations.push({ type: 'pdf', description: 'the server has no LibreOffice: PDF item disabled' });
        return;
      }
      await pdfItem.click();
      await expect(filingCheck).toBeVisible();
      const pdf = await waitForDownload(page, () => filingCheck.getByTestId('filing-check-download').click());
      expect(pdf.suggestedFilename()).toBe(`${title}_v1_filing.pdf`);
      const pdfBytes = await downloadBytes(pdf);
      expect(pdfBytes.subarray(0, 5).toString('latin1'), 'the PDF does not start with %PDF-').toBe('%PDF-');
      expect(pdfBytes.length, 'the PDF is too small to hold the paper').toBeGreaterThan(5_000);
    });
  } finally {
    await cleanUpNow(page, CASE_CLEANUP);
    await cleanUpNow(page, PROFILE_CLEANUP);
    await trySignOut(page);
  }
});

/** The DRT Vakil Patra starter (`VAKALATNAMA_APPLICANT` of `backend/verdictum/legal_content/in_drt_templates.py`). */
const VAKALATNAMA_TEMPLATE = 'Vakalatnama / Vakil Patra – applicant side (DRT)';
/** A fictional court, typed in capitals as it is printed after "IN THE HON'BLE". */
const DRT_COURT = 'DEBTS RECOVERY TRIBUNAL – I, SAMPLE CITY';
/** The English label of the missing enrolment number (`MISSING_VALUE_LABELS` of `services/templates.py`). */
const MISSING_ENROLMENT_LABEL = "advocate's enrolment number";
/** The review copy's AI notice in English (`docx_export.py`): never in the filing copy. */
const REVIEW_NOTICE_EN = 'AI-assisted draft – must be reviewed by an advocate';

/** `GET /api/auth/me/advocate-profile`. */
interface AdvocateProfileRow {
  name: string | null;
  designation: string | null;
  enrolment_no: string | null;
  phone: string | null;
  email: string | null;
  office_address: string | null;
}

// ---------------------------------------------------------------------------------------------
// 49 Q&A and a draft in Hindi, on a Hindi case, in the Hindi interface
// ---------------------------------------------------------------------------------------------

/** The Hindi framing of a demo answer (`ANSWER_TEXTS["hi"]` of `backend/verdictum/ai/demo/qa.py`). */
const HI_ANSWER_INTRO = 'प्रश्न से संबंधित अंश नीचे दिए गए हैं:';
const HI_NO_ANSWER = 'अपलोड किए गए दस्तावेज़ों में इस प्रश्न का उत्तर नहीं मिला।';

/** A Hindi question the Hindi receipt answers ("In what condition were the goods received?"). */
const HI_QUESTION = 'माल किस हालत में प्राप्त हुआ?';
/** "In good condition": the receipt's answer (`samples/in/manifest.json`, `key_facts.condition` of the receipt). */
const GOOD_CONDITION_HI = 'अच्छी हालत';
/** A Hindi question the documents cannot answer ("What is the weather forecast for the monsoon?"). */
const HI_UNANSWERABLE = 'मानसून के मौसम का पूर्वानुमान क्या है?';

/** The Hindi starter legal notice (`S138_NOTICE_HI` of `backend/verdictum/legal_content/in_templates.py`, template T2). */
const HI_NOTICE_TEMPLATE = 'कानूनी नोटिस – चेक अनादरण (एनआई अधिनियम धारा 138) – हिन्दी';

/** The documents of the Hindi case: the Hindi receipt (the case's language) and the English notice and ledger. */
const HI_CASE_FILES = [FILES.receipt, FILES.notice, FILES.statement] as const;

test('49 India Q&A and a draft in Hindi, on a Hindi case', async ({ page, browser }) => {
  const CLEANUP = '49 case';
  // The advocate (Marathi interface) opens the case and adds the clerk; both keep their own interface language.
  await signInAs(page, IN_ADVOCATE, { language: null });
  let clerk: Page | null = null;
  try {
    await expect(page.locator('html')).toHaveAttribute('lang', 'mr', { timeout: CONTENT_TIMEOUT });
    const created = await createCaseViaApi(page, {
      title: uniqueName('E2E Hindi case'),
      case_type: 'cheque_dishonour',
      procedural_stage: 'pre_litigation',
      content_language: 'hi',
      client_name: 'Mulshi Valley Building Supplies Pvt. Ltd.',
      opposing_party: 'Vikram Kulkarni',
    });
    deferCaseDeletion(CLEANUP, IN_ADVOCATE, created.id, `the case "${created.title}"`);
    expect(created.content_language).toBe('hi');
    // The Hindi receipt without a language (it gets the case's), the English files with their own.
    for (const name of HI_CASE_FILES) {
      const own = IN_FILES.find((file) => file.name === name)?.language ?? 'hi';
      const [uploaded] = await uploadDocuments(page, created.id, [`in/${name}`], own === 'hi' ? {} : { language: own });
      expect(uploaded?.content_language, `the document language of ${name}`).toBe(own);
    }
    await waitForDocuments(page, created.id, [...HI_CASE_FILES]);
    const clerkId = (await apiJson<{ id: string; email: string }[]>(page, '/api/users/directory')).find(
      (user) => user.email === IN_CLERK,
    )?.id;
    if (!clerkId) throw new Error(`${IN_CLERK} is not in the firm directory`);
    const added = await api(page, `/api/cases/${created.id}/members`, {
      method: 'POST',
      json: { user_id: clerkId, role: 'editor' },
    });
    expect(added.status, 'the clerk added as an editor').toBe(201);

    clerk = await newSignedInPage(browser, IN_CLERK, { language: null });
    const hindi = clerk;
    await expect(hindi.locator('html')).toHaveAttribute('lang', 'hi', { timeout: CONTENT_TIMEOUT });

    await test.step('a question in Hindi, answered in Hindi (ending with the danda) with verified citations', async () => {
      await hindi.goto(`/cases/${created.id}/qa`);
      await expect(caseTab(hindi, 'qa', 'hi')).toHaveAttribute('aria-selected', 'true', { timeout: CONTENT_TIMEOUT });
      const exchange = await ask(hindi, created.id, HI_QUESTION, 'hi');
      const blocks = exchange.answer.blocks;
      expect(blocks[0]?.text.trim(), 'the answer is framed in Hindi').toBe(HI_ANSWER_INTRO);
      const closing = blocks[blocks.length - 1]?.text.trim() ?? '';
      expect(hasDevanagari(closing), 'the closing line is Hindi').toBe(true);
      expect(closing.endsWith(DANDA), `Hindi ends sentences with the danda: "${closing}"`).toBe(true);
      expect(closing.endsWith('.'), 'a full stop at the end of Hindi text').toBe(false);
      const cited = blocks.filter((block) => block.citations.length > 0);
      expect(cited.length, 'the answer cites the documents').toBeGreaterThan(0);
      const citations = cited.flatMap((block) => block.citations);
      expect(citations.map((citation) => citation.filename)).toContain(FILES.receipt);
      expect(cited.some((block) => block.text.includes(GOOD_CONDITION_HI)), 'a cited quote about the condition').toBe(true);

      const view = hindi.locator(`[data-testid="qa-exchange"][data-exchange-id="${exchange.id}"]`);
      await expect(view.getByTestId('qa-question')).toContainText(HI_QUESTION);
      const answerText = view.getByTestId('qa-answer-text');
      await expect(answerText).toContainText(HI_ANSWER_INTRO);
      await expect(answerText).toContainText(GOOD_CONDITION_HI);
      await expect(answerText).toContainText(closing);
      await expect(view.getByTestId('citation-chip').first()).toBeVisible();
      await expect(view.locator('[data-testid="citation-chip"] button[data-verified="false"]')).toHaveCount(0);
      await expect(view.locator('[data-testid="citation-chip"] button[data-verified="true"]').first()).toBeVisible();
      // The source drawer, in Hindi, shows the cited passage as verified.
      await view.locator('[data-testid="citation-chip"] button').first().click();
      const drawer = hindi.getByRole('dialog', { name: tr('source.drawer_title', {}, 'hi'), exact: true });
      await expect(drawer).toBeVisible();
      await expect(drawer.getByTestId('passage-text')).toBeVisible({ timeout: CONTENT_TIMEOUT });
      await expect(drawer.getByText(tr('source.verified', {}, 'hi'), { exact: true }).first()).toBeVisible();
      await hindi.keyboard.press('Escape');
      await expect(drawer).toBeHidden();
    });

    await test.step('an unanswerable question gets the Hindi "no answer", also in the Marathi interface', async () => {
      // The case language decides the answer's language, never the asker's interface language: the
      // advocate asks in their Marathi interface and gets the Hindi "no answer", not the Marathi one.
      await page.goto(`/cases/${created.id}/qa`);
      await expect(caseTab(page, 'qa', 'mr')).toHaveAttribute('aria-selected', 'true', { timeout: CONTENT_TIMEOUT });
      const none = await ask(page, created.id, HI_UNANSWERABLE, 'mr');
      const texts = none.answer.blocks.map((block) => block.text.trim());
      expect(texts.at(-1)?.endsWith(DANDA), `the "no answer" ends with the danda: "${texts.join(' ')}"`).toBe(true);
      expect(texts).toEqual([HI_NO_ANSWER]);
      expect(none.answer.blocks.flatMap((block) => block.citations)).toEqual([]);
      const noneView = page.locator(`[data-testid="qa-exchange"][data-exchange-id="${none.id}"]`);
      await expect(noneView.getByTestId('qa-answer-text')).toHaveText(HI_NO_ANSWER);
      await expect(noneView.getByTestId('citation-chip')).toHaveCount(0);
      await expect(page.getByText(MR_NO_ANSWER, { exact: true })).toHaveCount(0);
    });

    await test.step('a draft from the Hindi starter legal notice, written in Hindi', async () => {
      const templates = await apiJson<TemplateRow[]>(hindi, '/api/templates?language=hi&case_type=cheque_dishonour');
      const template = templates.find((row) => row.name === HI_NOTICE_TEMPLATE);
      if (!template) throw new Error(`The starter template "${HI_NOTICE_TEMPLATE}" is missing: run the demo seed`);
      expect(template.language).toBe('hi');

      await hindi.goto(`/cases/${created.id}/drafts`);
      const draftsTab = hindi.getByTestId('drafts-tab');
      await draftsTab.getByRole('button', { name: tr('drafts:new_draft', {}, 'hi'), exact: true }).first().click();
      const dialog = hindi.getByRole('dialog', { name: tr('drafts:new.title', {}, 'hi'), exact: true });
      await expect(dialog).toBeVisible();
      // Filtered to the case's type and stage: the legal notice in English, Hindi and Marathi, each with its language.
      const options = dialog.getByTestId('template-option');
      await expect(options.first()).toBeVisible({ timeout: CONTENT_TIMEOUT });
      const radio = dialog.getByRole('radio', { name: HI_NOTICE_TEMPLATE, exact: true });
      await expect(radio).toBeVisible();
      await expect(options.filter({ hasText: HI_NOTICE_TEMPLATE }).getByTestId('template-option-language')).toHaveText(
        tr('templates:languages.hi', {}, 'hi'),
      );
      await radio.click();
      const title = uniqueName('e2e-hi-draft');
      await dialog.getByRole('textbox', { name: tr('drafts:new.title_label', {}, 'hi'), exact: true }).fill(title);
      const draftsPath = `/api/cases/${created.id}/drafts`;
      const [response] = await Promise.all([
        hindi.waitForResponse((candidate) => answers(candidate, 'POST', draftsPath), { timeout: CONTENT_TIMEOUT }),
        dialog.getByRole('button', { name: tr('drafts:new.submit', {}, 'hi'), exact: true }).click(),
      ]);
      failOnRateLimit('Generating the draft', 'ai', response.status(), response.headers()['retry-after']);
      expect(response.status(), 'POST /drafts').toBe(202);
      const summary = (await response.json()) as { id: string };
      const openName = { name: tr('drafts:list.open', { title }, 'hi'), exact: true };
      const row = draftsTab.getByTestId('draft-row').filter({ has: hindi.getByRole('link', openName) });
      await expect(row, 'waiting for the draft generation').toHaveAttribute('data-generation', /^(idle|failed)$/, {
        timeout: JOB_TIMEOUT,
      });
      await expect(row, 'the draft generation failed').toHaveAttribute('data-generation', 'idle');

      // Stored: written in Hindi, in the template's sections, with the cheque number and the amount from the documents.
      const draft = await apiJson<DraftDetailBody>(hindi, `/api/drafts/${summary.id}`);
      const content = draft.current?.content;
      expect(content?.generation?.output_language, 'the draft language').toBe('hi');
      const sections = content?.sections ?? [];
      expect(sections.map((section) => section.key), 'the sections of the Hindi notice').toEqual(
        template.sections.map((section) => section.key),
      );
      for (const section of sections) {
        expect(hasDevanagari(section.title), `the title of section ${section.key} is Hindi`).toBe(true);
        expect(section.paragraphs.length, `paragraphs of section ${section.key}`).toBeGreaterThan(0);
        // Each paragraph is written in Hindi: an English quote of a document stays in English inside it.
        for (const paragraph of section.paragraphs) {
          expect(hasDevanagari(paragraph.text), `a paragraph of section ${section.key} without Hindi`).toBe(true);
        }
      }
      const text = sections.flatMap((section) => section.paragraphs.map((paragraph) => paragraph.text)).join('\n');
      expect(asciiDigits(text), 'the cheque number').toContain(CHEQUE_NO);
      expect(asciiDigits(text).replace(/[\s,]/g, ''), 'the cheque amount (₹ 4,50,000)').toContain('450000');
      expect(text, 'a Hungarian missing-data marker in an India draft').not.toContain('[[HIÁNYZÓ');

      // The editor shows the Hindi text marked as Hindi.
      await row.getByRole('link', openName).click();
      await expect(pageHeading(hindi, title)).toBeVisible({ timeout: CONTENT_TIMEOUT });
      const firstParagraph = hindi.getByTestId('draft-paragraph').first();
      await expect(firstParagraph).toBeVisible({ timeout: CONTENT_TIMEOUT });
      await expect(firstParagraph.locator('[lang="hi"]').first()).toBeVisible();
      await expect(hindi.locator('[data-testid="draft-paragraph"] [lang]:not([lang="hi"])')).toHaveCount(0);
    });
  } finally {
    if (clerk) await closePage(clerk);
    await cleanUpNow(page, CLEANUP);
    await trySignOut(page);
  }
});

// ---------------------------------------------------------------------------------------------
// 50 AI vision for scans: the firm's switch, the upload hints and scans read by AI vision
// ---------------------------------------------------------------------------------------------

/**
 * Firm C's own AI vision switch in the seed (`FIRM_C` of `backend/verdictum/seed/data.py`): off, as for
 * every new India-profile firm. A run killed outright may leave it on; the journey switches it off first.
 */
const FIRM_C_SEED_VISION = false;

/** A scan of journey 50 (`samples/ocr-smoke/`, the fictional Devanagari OCR proof pages) and its language. */
interface VisionScan {
  name: string;
  language: 'hi' | 'mr';
}

/**
 * The scans uploaded while firm C's switch is on, one per Devanagari language (`mr_degraded.pdf` is the
 * harder scan), and the one uploaded after it is switched off again (product owner's choice; default:
 * these three proof pages, with no text layer).
 */
const VISION_ON_SCANS: readonly VisionScan[] = [
  { name: 'hi_clean.pdf', language: 'hi' },
  { name: 'mr_degraded.pdf', language: 'mr' },
];
const VISION_OFF_SCAN: VisionScan = { name: 'mr_clean.pdf', language: 'mr' };

/**
 * The low-confidence threshold of Hindi and Marathi OCR (`LOW_CONFIDENCE_THRESHOLDS` of
 * `backend/verdictum/languages.py`): AI vision re-reads a page Tesseract reads below it.
 */
const DEVANAGARI_LOW_CONFIDENCE = 83;

/** A call of the usage report's recent calls (`recent` of `GET /api/admin/usage`). */
interface RecentCall {
  purpose: string;
  model: string;
  status: string;
  cost_usd: number | string;
  case: { id: string } | null;
}

/** The AI vision calls of the case among the firm's last 50 AI calls of the month. */
async function visionCallsOfCase(page: Page, caseId: string): Promise<RecentCall[]> {
  const report = await apiJson<{ recent: RecentCall[] }>(page, '/api/admin/usage');
  return report.recent.filter((call) => call.case?.id === caseId && call.purpose === 'ocr.vision');
}

/**
 * The upload language hints of the open Documents tab: for Hindi and Marathi either "re-read by AI vision"
 * (`on`) or "switched off here", never both; none for English.
 */
async function expectVisionHints(page: Page, on: boolean): Promise<void> {
  const select = page.getByRole('combobox', { name: tr('documents:upload_language.label'), exact: true });
  await expect(select).toBeVisible({ timeout: CONTENT_TIMEOUT });
  const hint = (name: string) => page.locator(`[data-testid="upload-language-hint"][data-hint="${name}"]`);
  const shown = on ? 'vision_hint' : 'vision_off_hint';
  const other = on ? 'vision_off_hint' : 'vision_hint';
  for (const language of IN_LANGUAGES) {
    await select.selectOption(language);
    await expect(select).toHaveValue(language);
    await expect(hint(shown), `the ${shown} hint for ${language}`).toHaveCount(language === 'en' ? 0 : 1);
    await expect(hint(other)).toHaveCount(0);
    if (language !== 'en') await expect(hint(shown)).toHaveText(tr(`documents:upload_language.${shown}`));
  }
}

/** Saves firm C's settings form and returns the `PATCH /api/admin/settings` it sent (200 expected). */
async function saveFirmSettings(page: Page, form: Locator): Promise<Response> {
  await dismissNotifications(page);
  const [response] = await Promise.all([
    apiResponse(page, 'PATCH', '/api/admin/settings'),
    form.getByRole('button', { name: tr('admin:settings.save'), exact: true }).click(),
  ]);
  expect(response.status(), 'PATCH /api/admin/settings').toBe(200);
  await expect(notificationWith(page, tr('admin:settings.saved'))).toBeVisible();
  return response;
}

test('50 AI vision for scans: the firm switch, the upload hints and scans read by AI vision', async ({ page }) => {
  const RESTORE = '50 firm C AI vision';
  const CASE = '50 case';
  await signInAs(page, IN_ADMIN);
  try {
    const meta = await apiJson<MetaRow>(page, '/api/meta');
    let before = await firmSettings(page);
    expect(before.legal_profile, 'firm C has the India legal profile').toBe('in');
    if (before.ocr_vision_fallback !== FIRM_C_SEED_VISION) {
      test.info().annotations.push({ type: 'cleanup', description: "firm C's AI vision was on; switched off first" });
      await restoreFirmSettings(page, { ocr_vision_fallback: FIRM_C_SEED_VISION });
      before = await firmSettings(page);
    }
    await openAdminPage(page, 'settings', 'en');
    const form = page.getByTestId('firm-settings');
    const vision = form.getByRole('switch', {
      name: new RegExp(`^${escapeRegExp(tr('admin:settings.vision_fallback'))}`),
    });

    if (!meta.ocr_vision_fallback) {
      // The deployment switch is the master switch: the firm's switch is shown off and read-only, with a
      // note; nothing else of this journey can happen on such a stack (the CI stack, for one).
      await expect(vision).toBeDisabled();
      await expect(vision).not.toBeChecked();
      await expect(form.getByTestId('vision-deployment-off')).toHaveText(tr('admin:settings.vision_fallback_deployment_off'));
      test.info().annotations.push({
        type: 'vision',
        description:
          'the switch, the upload hints and the scans read by AI vision: skipped, the deployment has AI vision ' +
          'off (ocr_vision_fallback of /api/meta, VERDICTUM_OCR_VISION_FALLBACK)',
      });
      return;
    }

    await test.step('switched on in the page: saved and audited', async () => {
      await expect(vision).toBeEnabled();
      await expect(vision).not.toBeChecked();
      await expect(form.getByTestId('vision-deployment-off')).toHaveCount(0);
      const updates = await auditIds(page, 'settings.updated');
      deferFirmSettingsRestore(RESTORE, IN_ADMIN, { ocr_vision_fallback: FIRM_C_SEED_VISION }, "firm C's AI vision back to off");
      await flipSwitch(page, vision);
      await expect(vision).toBeChecked();
      const patched = await saveFirmSettings(page, form);
      expect(patched.request().postDataJSON(), 'the switch saved more than AI vision').toEqual({ ocr_vision_fallback: true });
      await expect(vision).toBeChecked();
      expect((await firmSettings(page)).ocr_vision_fallback).toBe(true);
      expect((await me(page)).firm.ocr_vision_fallback, 'the firm switch in /api/auth/me').toBe(true);
      const [entry, ...more] = await newAuditEntries(page, 'settings.updated', updates);
      expect(more, 'one settings.updated entry for one save').toEqual([]);
      expect(entry?.actor?.email).toBe(IN_ADMIN);
      expect(entry?.details).toEqual({ changes: { ocr_vision_fallback: { from: false, to: true } } });
    });

    const created = await createCaseViaApi(page, {
      title: uniqueName('E2E AI vision'),
      case_type: 'cheque_dishonour',
      procedural_stage: 'pre_litigation',
      content_language: 'mr',
    });
    deferCaseDeletion(CASE, IN_ADMIN, created.id, `the case "${created.title}"`);
    const documentsTab = async (): Promise<void> => {
      await page.goto(`/cases/${created.id}/documents`);
      await expect(caseTab(page, 'documents')).toHaveAttribute('aria-selected', 'true', { timeout: CONTENT_TIMEOUT });
    };

    let visionPages = 0;
    await test.step('the upload hints say AI vision re-reads Hindi and Marathi scans; two scans read by it', async () => {
      await documentsTab();
      await expectVisionHints(page, true);
      let done = 0;
      for (const scan of VISION_ON_SCANS) {
        done += 1;
        await uploadInLanguage(page, created.id, scan.language, [scan.name], done, 'ocr-smoke');
      }
      const documents = await waitForDocuments(page, created.id, VISION_ON_SCANS.map((scan) => scan.name));
      for (const [index, scan] of VISION_ON_SCANS.entries()) {
        const document = documents[index];
        if (!document) throw new Error(`${scan.name} is missing`);
        expect(document.content_language, `the document language of ${scan.name}`).toBe(scan.language);
        const detail = await apiJson<DocumentDetailRow>(page, `/api/documents/${document.id}`);
        const firstPage = detail.pages[0];
        if (!firstPage) throw new Error(`${scan.name} has no pages`);
        const pageText = await apiJson<PageTextRow>(page, `/api/documents/${document.id}/pages/${firstPage.page_no}`);
        const state = `${scan.name}: method ${firstPage.method}, warnings: ${document.warnings.join(', ') || 'none'}`;
        if (firstPage.method === 'vision') {
          visionPages += detail.pages.filter((info) => info.method === 'vision').length;
          test.info().annotations.push({
            type: 'vision',
            description: `${state}; read by AI vision${meta.demo_mode ? ' (simulated by the demo provider)' : ''}`,
          });
          expect(document.ocr_used).toBe(true);
          expect(document.warnings).not.toContain('ocr_unavailable');
          expect(document.warnings).not.toContain('language_mismatch');
          if (meta.demo_mode) {
            // The demo text of the document's language: Hindi ends its sentences with the danda, Marathi with
            // the full stop.
            const body = pageText.text.trim();
            expect(body.endsWith(scan.language === 'hi' ? DANDA : '.'), `the sentence end of ${scan.name}`).toBe(true);
            expect(body.includes(scan.language === 'hi' ? '.' : DANDA), `the other sentence end in ${scan.name}`).toBe(false);
          }
          await page.getByRole('link', { name: tr('documents:list.open', { name: scan.name }), exact: true }).click();
          await expect(pageHeading(page, scan.name)).toBeVisible({ timeout: CONTENT_TIMEOUT });
          await expectVisionPage(page, { language: scan.language, text: pageText.text, demoMode: meta.demo_mode });
          await page.getByRole('link', { name: tr('documents:viewer.back'), exact: true }).click();
          await expect(documentRow(page, scan.name).getByText(tr('documents:ocr_badge'), { exact: true })).toBeVisible({
            timeout: CONTENT_TIMEOUT,
          });
        } else if (firstPage.method === 'ocr') {
          // Tesseract read the page well enough: AI vision is called only where Tesseract is missing or reads
          // below the threshold, so this stack cannot show the AI reading with these scans.
          expect(firstPage.ocr_confidence ?? 0, `the confidence of ${scan.name}`).toBeGreaterThanOrEqual(
            DEVANAGARI_LOW_CONFIDENCE,
          );
          test.info().annotations.push({
            type: 'vision',
            description: `${state}; Tesseract read it at ${firstPage.ocr_confidence} (threshold ${DEVANAGARI_LOW_CONFIDENCE}), so AI vision was not called`,
          });
        } else {
          throw new Error(`${state}: read neither by AI vision nor by Tesseract while AI vision is on`);
        }
      }
      // One AI vision call per page it read, recorded with the case; the demo provider's at no cost.
      const calls = await visionCallsOfCase(page, created.id);
      expect(calls, 'the AI vision calls of the case').toHaveLength(visionPages);
      for (const call of calls) {
        expect(call.status).toBe('ok');
        if (meta.demo_mode) {
          expect(call.model).toBe('demo-offline');
          expect(Number(call.cost_usd), 'the cost of a simulated AI vision call').toBe(0);
        }
      }
    });

    await test.step('switched off in the page: audited, the hints follow, and a new scan is not read by AI vision', async () => {
      const updates = await auditIds(page, 'settings.updated');
      await openAdminPage(page, 'settings', 'en');
      await expect(vision).toBeChecked();
      await flipSwitch(page, vision);
      await expect(vision).not.toBeChecked();
      const patched = await saveFirmSettings(page, form);
      expect(patched.request().postDataJSON()).toEqual({ ocr_vision_fallback: false });
      expect((await firmSettings(page)).ocr_vision_fallback).toBe(FIRM_C_SEED_VISION);
      settleCleanup(RESTORE);
      const [entry, ...more] = await newAuditEntries(page, 'settings.updated', updates);
      expect(more).toEqual([]);
      expect(entry?.details).toEqual({ changes: { ocr_vision_fallback: { from: true, to: false } } });

      await documentsTab();
      await expectVisionHints(page, false);
      await uploadInLanguage(page, created.id, VISION_OFF_SCAN.language, [VISION_OFF_SCAN.name], 1, 'ocr-smoke');
      const [document] = await waitForDocuments(page, created.id, [VISION_OFF_SCAN.name]);
      if (!document) throw new Error(`${VISION_OFF_SCAN.name} is missing`);
      const detail = await apiJson<DocumentDetailRow>(page, `/api/documents/${document.id}`);
      const methods = detail.pages.map((info) => info.method);
      expect(methods, `${VISION_OFF_SCAN.name} read by AI vision while the firm switch is off`).not.toContain('vision');
      // What reads it instead: Tesseract (the Docker stack), or nothing ("Text recognition unavailable").
      if (document.ocr_used) expect(methods).toContain('ocr');
      else expect(document.warnings).toContain('ocr_unavailable');
      test.info().annotations.push({
        type: 'vision',
        description: `${VISION_OFF_SCAN.name} with the switch off: ${document.ocr_used ? 'read by Tesseract' : 'ocr_unavailable'}`,
      });
      expect(await visionCallsOfCase(page, created.id), 'no AI vision call after the switch is off').toHaveLength(visionPages);
    });
  } finally {
    await cleanUpNow(page, CASE);
    await runCleanup(page, RESTORE).catch(() => undefined);
    await trySignOut(page);
  }
});

// ---------------------------------------------------------------------------------------------
// 51 The hearing diary: court details, a hearing and its outcome, the calendar and the .ics files
// ---------------------------------------------------------------------------------------------

/**
 * The consumer case of the seed with court details and two hearings (`FIRM_C` of
 * `backend/verdictum/seed/data.py`): opened by the advocate (owner), the admin an editor, the clerk no member.
 * Its seeded hearings have times (11:00), so a hearing of today at {@link NEXT_TIME} is always its next one.
 */
const DIARY_CASE = {
  reference: 'DA/2026/0121',
  title: 'Joshi v. Namuna Motors (fictional) – defective vehicle',
  client: 'Prakash Joshi',
  court: 'District Consumer Disputes Redressal Commission, Pune (fictional)',
  courtHall: '2',
  cnr: 'MHPU130004122026',
} as const;
/** Every hearing purpose the journey writes starts with this: its clean-up, and the next run, find them by it. */
const DIARY_PURPOSE_PREFIX = 'E2E 51';
/** The time of the past hearing the journey adds, and of the next date it records (the court's local time). */
const PAST_TIME = '10:15';
const NEXT_TIME = '09:05';
/** The firm's slug (`FIRM_C.slug`), for the CLI testing aid `queue-hearing-reminders`. */
const FIRM_C_SLUG = 'deshpande-advocates';

/** The eCourts case status sites; journey 51 serves a fake page at their address, so nothing reaches eCourts. */
const ECOURTS_SITES = /^https:\/\/(services|hcservices)\.ecourts\.gov\.in\//;

/**
 * A fictional eCourts case status page (FU-47) in the published layout of the district court pages: the court,
 * *Case Details* and *Case Status* as tables of label, colon and value.
 */
function fakeEcourtsPage(cnr: string, nextDay: string): string {
  const date = new Date(`${nextDay}T00:00:00Z`);
  const month = date.toLocaleString('en-GB', { month: 'long', timeZone: 'UTC' });
  const nextText = `${date.getUTCDate()} ${month} ${date.getUTCFullYear()}`;
  const table = (rows: readonly (readonly [string, string])[]): string =>
    `<table>${rows.map(([label, value]) => `<tr><td>${label}</td><td>:</td><td>${value}</td></tr>`).join('')}</table>`;
  return (
    '<!doctype html><html lang="en"><head><meta charset="utf-8"><title>eCourts (a fake page of a test)</title></head>' +
    '<body><h2>District and Sessions Court, Pune</h2><h3>Case Details</h3>' +
    table([
      ['Case Type', 'SCC - Summary Civil Suit'],
      ['Filing Number', '1234/2026'],
      ['Filing Date', '02-03-2026'],
      ['Registration Number', '567/2026'],
      ['CNR Number', `${cnr} (Note the CNR number for future reference)`],
    ]) +
    '<h3>Case Status</h3>' +
    table([
      ['First Hearing Date', '20th March 2026'],
      ['Next Hearing Date', nextText],
      ['Case Stage', 'Evidence'],
      ['Court Number and Judge', '12-Civil Judge Senior Division'],
    ]) +
    '</body></html>'
  );
}

/** The court details of `GET /api/cases/{id}` that FU-47's step checks. */
interface CourtDetails {
  court_name: string | null;
  court_case_number: string | null;
  judge_name: string | null;
  court_hall: string | null;
  filing_date: string | null;
}

/** A hearing of `GET /api/cases/{id}/hearings` (the fields the journey reads). */
interface HearingRow {
  id: string;
  hearing_date: string;
  hearing_time: string | null;
  purpose: string | null;
  outcome: string | null;
}

interface HearingListBody {
  items: HearingRow[];
  /** Today in the firm's timezone (Asia/Kolkata). */
  today: string;
  next_hearing_id: string | null;
  /** Whether the case is in the caller's own calendar (FU-50). */
  in_my_calendar: boolean;
}

interface CaseWithNextHearing {
  id: string;
  my_role: string | null;
  cnr_number: string | null;
  next_hearing: { id: string; hearing_date: string; hearing_time: string | null } | null;
  members: { user: { id: string; email: string }; role: CaseRole }[];
}

/** A day as the hearing diary writes it in English (`formatHearingDay`: `Fri, 20 Nov 2026`). */
async function hearingDayText(page: Page, day: string): Promise<string> {
  return page.evaluate(
    (iso) =>
      new Intl.DateTimeFormat('en-GB', {
        weekday: 'short',
        year: 'numeric',
        month: 'short',
        day: 'numeric',
        timeZone: 'UTC',
      }).format(new Date(`${iso}T00:00:00Z`)),
    day,
  );
}

/** The accessible names of a translated template with one `{{day}}` (any day), as a regular expression. */
function anyDay(key: string, language: Language): RegExp {
  const [before, after] = tr(key, { day: '\u0000' }, language).split('\u0000');
  return new RegExp(`^${escapeRegExp(before ?? '')}.+${escapeRegExp(after ?? '')}$`);
}

/** An `.ics` file's text with its folded lines joined (RFC 5545 folds at 75 octets). */
function unfoldIcs(text: string): string {
  return text.replace(/\r\n[ \t]/g, '');
}

/** Deletes the journey's hearings of the diary case (any run's) and returns how many there were. */
async function deleteJourneyHearings(page: Page, caseId: string): Promise<number> {
  const list = await apiJson<HearingListBody>(page, `/api/cases/${caseId}/hearings`);
  const own = list.items.filter((item) => (item.purpose ?? '').startsWith(DIARY_PURPOSE_PREFIX));
  for (const item of own) {
    const removed = await api(page, `/api/cases/${caseId}/hearings/${item.id}`, { method: 'DELETE' });
    if (removed.status !== 204 && removed.status !== 404) {
      throw new Error(`DELETE hearing ${item.id} answered HTTP ${removed.status} (${removed.code ?? 'no code'})`);
    }
  }
  return own.length;
}

/** Removes the clerk from the diary case when the clerk is a member (the seed has no such membership). */
async function removeClerk(page: Page, caseId: string, clerkId: string): Promise<boolean> {
  const detail = await apiJson<CaseWithNextHearing>(page, `/api/cases/${caseId}`);
  if (!detail.members.some((member) => member.user.id === clerkId)) return false;
  const removed = await api(page, `/api/cases/${caseId}/members/${clerkId}`, { method: 'DELETE' });
  if (removed.status !== 204) throw new Error(`Removing the clerk answered HTTP ${removed.status} (${removed.code ?? 'no code'})`);
  return true;
}

test('51 hearing diary: court details, a hearing and its outcome, the calendar and the .ics files', async ({
  page,
  browser,
}) => {
  const CLEANUP = '51 hearings and the clerk';
  await signInAs(page, IN_ADMIN);
  let clerk: Page | null = null;
  try {
    const found = await findCase(page, DIARY_CASE.reference);
    expect(found.title).toBe(DIARY_CASE.title);
    expect(found.my_role, "the admin's role on the diary case (the seed makes the admin an editor)").toBe('editor');
    const caseId = found.id;
    const clerkId = (await apiJson<{ id: string; email: string }[]>(page, '/api/users/directory')).find(
      (user) => user.email === IN_CLERK,
    )?.id;
    if (!clerkId) throw new Error(`${IN_CLERK} is not in the firm directory`);

    // An earlier run killed outright may have left its hearings or the clerk's membership behind.
    const leftHearings = await deleteJourneyHearings(page, caseId);
    const leftClerk = await removeClerk(page, caseId, clerkId);
    if (leftHearings > 0 || leftClerk) {
      test.info().annotations.push({
        type: 'cleanup',
        description: `${leftHearings} hearing(s) of an earlier run${leftClerk ? ' and the clerk as a member' : ''} removed first`,
      });
    }
    // The seed puts the diary case into the admin's own calendar (FU-50); adding a hearing would put it there
    // too, so the clean-up takes it out again only when it was not there before.
    const adminHadCase = (await apiJson<HearingListBody>(page, `/api/cases/${caseId}/hearings`)).in_my_calendar;
    deferCleanup(CLEANUP, IN_ADMIN, `delete the journey's hearings of ${DIARY_CASE.reference} and remove the clerk`, async (p) => {
      await deleteJourneyHearings(p, caseId);
      await removeClerk(p, caseId, clerkId);
      if (!adminHadCase) await api(p, `/api/cases/${caseId}/calendar`, { method: 'DELETE' });
    });

    const seeded = await apiJson<HearingListBody>(page, `/api/cases/${caseId}/hearings`);
    const today = seeded.today;
    const yesterday = shiftDay(today, -1);
    const pastPurpose = `${DIARY_PURPOSE_PREFIX} evidence of the complainant ${RUN_STAMP}`;
    const nextPurpose = `${DIARY_PURPOSE_PREFIX} cross-examination ${RUN_STAMP}`;
    const outcome = `Complainant examined; cross-examination on the next date (${RUN_STAMP}).`;
    expect(seeded.items.length, 'the seeded hearings of the diary case').toBeGreaterThanOrEqual(2);

    await test.step('the court details with the manual eCourts lookup', async () => {
      await page.goto(`/cases/${caseId}`);
      const card = page.getByTestId('court-details-card');
      await expect(card).toBeVisible({ timeout: CONTENT_TIMEOUT });
      await expect(card).toContainText(DIARY_CASE.court);
      const cnr = card.getByTestId('court-cnr_number');
      await expect(cnr).toContainText(DIARY_CASE.cnr);
      // The links open the official pages (in a small window on a click: FU-47's step below); nothing is fetched.
      await cnr.getByRole('button', { name: tr('cases:court.ecourts_check'), exact: true }).click();
      const menu = page.getByRole('menu');
      await expect(menu).toContainText(tr('cases:court.ecourts_hint'));
      for (const [label, href] of [
        [tr('cases:court.ecourts_district'), 'https://services.ecourts.gov.in/'],
        [tr('cases:court.ecourts_high_court'), 'https://hcservices.ecourts.gov.in/'],
      ] as const) {
        const link = menu.getByRole('menuitem', { name: label, exact: true });
        await expect(link).toHaveAttribute('href', href);
        await expect(link).toHaveAttribute('target', '_blank');
        await expect(link).toHaveAttribute('rel', 'noopener noreferrer');
      }
      await page.keyboard.press('Escape');
      await expect(menu).toBeHidden();
    });

    let pastId = '';
    await test.step('a past hearing added in the dialog, with the date and time pickers', async () => {
      await page.goto(`/cases/${caseId}/hearings`);
      await expect(caseTab(page, 'hearings')).toHaveAttribute('aria-selected', 'true', { timeout: CONTENT_TIMEOUT });
      await page.getByRole('button', { name: tr('cases:hearings.add'), exact: true }).click();
      const dialog = dialogNamed(page, tr('cases:hearings.add'));
      await expect(dialog).toBeVisible();
      const dateLabel = tr('cases:hearings.fields.date');
      await pickDay(page, formField(dialog, dateLabel), dateLabel, yesterday);
      await dialog.getByTestId('hearing-time').fill(PAST_TIME);
      await dialog.getByTestId('hearing-purpose').fill(pastPurpose);
      // A past day may carry its outcome: the field appears, and stays empty here.
      await expect(dialog.getByTestId('hearing-outcome')).toBeVisible();
      const [created] = await Promise.all([
        page.waitForResponse((response) => answers(response, 'POST', `/api/cases/${caseId}/hearings`)),
        dialog.getByRole('button', { name: tr('common:actions.save'), exact: true }).click(),
      ]);
      expect(created.status(), 'POST /hearings').toBe(201);
      const body = (await created.json()) as HearingRow;
      expect(body).toMatchObject({ hearing_date: yesterday, hearing_time: PAST_TIME, purpose: pastPurpose });
      pastId = body.id;
      await expect(dialog).toBeHidden();
      await expect(notificationWith(page, tr('cases:hearings.added'))).toBeVisible();
      const past = page.getByRole('region', { name: tr('cases:hearings.past'), exact: true });
      const row = past.getByTestId('hearing-row').filter({ hasText: pastPurpose });
      await expect(row).toContainText(PAST_TIME);
      await expect(row).toContainText(tr('cases:hearings.no_outcome'));
    });

    let nextId = '';
    await test.step('its outcome recorded with the next date', async () => {
      const row = page.getByTestId('hearing-row').filter({ hasText: pastPurpose });
      await row.getByRole('button', { name: tr('cases:hearings.record_outcome'), exact: true }).click();
      const dialog = dialogNamed(page, tr('cases:hearings.record_outcome'));
      await expect(dialog).toBeVisible();
      await expect(dialog.getByTestId('outcome-hearing')).toContainText(pastPurpose);
      await dialog.getByTestId('hearing-outcome').fill(outcome);
      const dateLabel = tr('cases:hearings.fields.date');
      await pickDay(page, formField(dialog, dateLabel), dateLabel, today);
      await dialog.getByTestId('next-time').fill(NEXT_TIME);
      await dialog.getByTestId('next-purpose').fill(nextPurpose);
      const [updated, added] = await Promise.all([
        page.waitForResponse((response) => answers(response, 'PATCH', `/api/cases/${caseId}/hearings/${pastId}`)),
        page.waitForResponse((response) => answers(response, 'POST', `/api/cases/${caseId}/hearings`)),
        dialog.getByRole('button', { name: tr('common:actions.save'), exact: true }).click(),
      ]);
      expect(updated.status(), 'PATCH the outcome').toBe(200);
      expect(added.status(), 'POST the next date').toBe(201);
      nextId = ((await added.json()) as HearingRow).id;
      await expect(dialog).toBeHidden();

      // The diary: the past hearing with its outcome, and the next date first among the upcoming ones.
      const past = page.getByRole('region', { name: tr('cases:hearings.past'), exact: true });
      await expect(past.getByTestId('hearing-row').filter({ hasText: pastPurpose })).toContainText(outcome);
      const next = page.getByTestId('next-hearing');
      await expect(next).toContainText(nextPurpose);
      await expect(next).toContainText(NEXT_TIME);
      const list = await apiJson<HearingListBody>(page, `/api/cases/${caseId}/hearings`);
      expect(list.next_hearing_id, 'the next hearing of the case').toBe(nextId);
      expect(list.items.find((item) => item.purpose === pastPurpose)?.outcome).toBe(outcome);
      // Adding a hearing puts its case into its author's own calendar (FU-50).
      expect(list.in_my_calendar, "the case is in the admin's own calendar").toBe(true);
      await expect(page.getByTestId('my-calendar-badge')).toHaveText(tr('cases:hearings.my_calendar.in'));
    });

    await test.step('the next hearing on the overview, in the cases list and in the calendar', async () => {
      const detail = await apiJson<CaseWithNextHearing>(page, `/api/cases/${caseId}`);
      expect(detail.next_hearing).toEqual({ id: nextId, hearing_date: today, hearing_time: NEXT_TIME });
      const day = await hearingDayText(page, today);

      await page.goto(`/cases/${caseId}`);
      await expect(page.getByTestId('next-hearing-row')).toContainText(`${day}, ${NEXT_TIME}`, {
        timeout: CONTENT_TIMEOUT,
      });

      await page.goto('/cases');
      const caseRow = page.getByTestId('case-row').filter({ hasText: DIARY_CASE.reference });
      await expect(caseRow.getByTestId('case-next-hearing')).toContainText(day, { timeout: CONTENT_TIMEOUT });
      await expect(caseRow.getByTestId('case-next-hearing')).toContainText(NEXT_TIME);
      // With its Next hearing column the list fits its card, at 1440 px and at 1366 px, a common laptop width (OB-28).
      await expectCaseListFits(page, 'the cases list of the Indian firm');
      const viewport = page.viewportSize();
      await page.setViewportSize({ width: 1366, height: 768 });
      await expectCaseListFits(page, 'the cases list of the Indian firm');
      if (viewport) await page.setViewportSize(viewport);

      // The month of the firm's today (the browser's time zone, Europe/Budapest, may be on another day).
      await page.goto(`/calendar?month=${today.slice(0, 7)}`);
      await expect(pageHeading(page, tr('cases:calendar.title'))).toBeVisible({ timeout: CONTENT_TIMEOUT });
      const cell = page.getByTestId(`calendar-day-${today}`);
      await expect(cell.getByRole('link', { name: `${NEXT_TIME} ${DIARY_CASE.title}` })).toHaveAttribute(
        'href',
        `/cases/${caseId}/hearings`,
      );
      const item = page.getByTestId('agenda-item').filter({ hasText: nextPurpose });
      await expect(item).toContainText(NEXT_TIME);
      await expect(item).toContainText(DIARY_CASE.title);
      await expect(item).toContainText(`${DIARY_CASE.court} · ${tr('cases:court.hall_value', { hall: DIARY_CASE.courtHall })}`);
    });

    await test.step('the .ics files of one hearing and of every upcoming one', async () => {
      const upcoming = await waitForDownload(page, () =>
        page.getByRole('button', { name: tr('cases:calendar.download_upcoming'), exact: true }).click(),
      );
      expect(upcoming.suggestedFilename()).toBe('verdictum-hearings.ics');
      const all = unfoldIcs((await downloadBytes(upcoming)).toString('utf8'));
      expect(all.startsWith('BEGIN:VCALENDAR\r\n'), 'an iCalendar file').toBe(true);
      expect(all).toContain(`UID:${nextId}@verdictum`);
      expect(all).toContain(`SUMMARY:Hearing: ${DIARY_CASE.title}`);

      await page.goto(`/cases/${caseId}/hearings`);
      const next = page.getByTestId('next-hearing');
      await expect(next).toContainText(nextPurpose, { timeout: CONTENT_TIMEOUT });
      const one = await waitForDownload(page, () =>
        next.getByRole('button', { name: tr('cases:hearings.add_to_calendar'), exact: true }).click(),
      );
      expect(one.suggestedFilename()).toBe(`hearing-${today}.ics`);
      const text = unfoldIcs((await downloadBytes(one)).toString('utf8'));
      expect(text.startsWith('BEGIN:VCALENDAR\r\n')).toBe(true);
      expect(text.split('BEGIN:VEVENT').length - 1, 'one event').toBe(1);
      expect(text).toContain(`UID:${nextId}@verdictum`);
      expect(text).toContain(`CNR number: ${DIARY_CASE.cnr}`);
    });

    await test.step('a viewer reads the diary and finds no edit action', async () => {
      const added = await api(page, `/api/cases/${caseId}/members`, {
        method: 'POST',
        json: { user_id: clerkId, role: 'viewer' },
      });
      expect(added.status, 'the clerk added as a viewer').toBe(201);
      clerk = await newSignedInPage(browser, IN_CLERK, { language: null });
      const hindi = clerk;
      await expect(hindi.locator('html')).toHaveAttribute('lang', 'hi', { timeout: CONTENT_TIMEOUT });
      await hindi.goto(`/cases/${caseId}/hearings`);
      await expect(caseTab(hindi, 'hearings', 'hi')).toHaveAttribute('aria-selected', 'true', {
        timeout: CONTENT_TIMEOUT,
      });
      const rows = hindi.getByTestId('hearing-row');
      await expect(rows.filter({ hasText: pastPurpose })).toContainText(outcome);
      await expect(hindi.getByTestId('next-hearing')).toContainText(nextPurpose);
      await expect(hindi.getByRole('button', { name: tr('cases:hearings.add', {}, 'hi'), exact: true })).toHaveCount(0);
      await expect(hindi.getByRole('button', { name: tr('cases:hearings.record_outcome', {}, 'hi'), exact: true })).toHaveCount(0);
      await expect(hindi.getByRole('button', { name: anyDay('cases:hearings.edit_of', 'hi') })).toHaveCount(0);
      await expect(hindi.getByRole('button', { name: anyDay('cases:hearings.delete_of', 'hi') })).toHaveCount(0);
      // Reading and the calendar download stay.
      await expect(hindi.getByRole('button', { name: anyDay('cases:hearings.add_to_calendar_of', 'hi') }).first()).toBeVisible();
      // And the API refuses what the page does not offer.
      const refused = await api(hindi, `/api/cases/${caseId}/hearings`, {
        method: 'POST',
        json: { hearing_date: today, purpose: `${DIARY_PURPOSE_PREFIX} refused ${RUN_STAMP}` },
      });
      expect([refused.status, refused.code]).toEqual([403, 'forbidden']);
      const patched = await api(hindi, `/api/cases/${caseId}/hearings/${nextId}`, {
        method: 'PATCH',
        json: { outcome: 'not allowed' },
      });
      expect(patched.status).toBe(403);
      // Each user's own calendar (FU-50): a member's calendar holds the case only once they add it.
      type CalendarBody = { items: { id: string }[] };
      const before = await apiJson<CalendarBody>(hindi, `/api/hearings?date_from=${today}&date_to=${today}`);
      expect(before.items.map((entry) => entry.id), "not in the clerk's calendar yet").not.toContain(nextId);
      const control = hindi.getByTestId('my-calendar');
      await expect(control.getByTestId('my-calendar-badge')).toHaveCount(0);
      const [toCalendar] = await Promise.all([
        hindi.waitForResponse((response) => answers(response, 'PUT', `/api/cases/${caseId}/calendar`)),
        control.getByRole('button', { name: tr('cases:hearings.my_calendar.add', {}, 'hi'), exact: true }).click(),
      ]);
      expect(toCalendar.status(), 'PUT /calendar').toBe(204);
      await expect(control.getByTestId('my-calendar-badge')).toHaveText(tr('cases:hearings.my_calendar.in', {}, 'hi'));
      const after = await apiJson<CalendarBody>(hindi, `/api/hearings?date_from=${today}&date_to=${today}`);
      expect(after.items.map((entry) => entry.id), "in the clerk's calendar now").toContain(nextId);
    });

    await test.step('the reminder e-mail the evening before, in a mail catcher', async () => {
      // Needs the stack's CLI (the testing aid queue-hearing-reminders runs the reminder pass now) and the
      // catcher; otherwise skipped with the annotations E2E_CLI or E2E_MAIL_API.
      if (!cliAvailable('the hearing reminder e-mail') || !mailCatcherAvailable('the hearing reminder e-mail')) return;
      await checkMailCatcher();
      test.setTimeout(test.info().timeout + 3 * MAIL_TIMEOUT); // up to three e-mails to wait for
      const meta = await apiJson<MetaRow & { email_enabled?: boolean }>(page, '/api/meta');
      expect(meta.email_enabled, 'the stack sends e-mail').toBe(true);
      const tomorrow = shiftDay(today, 1);
      const minute = String(Number.parseInt(RUN_STAMP.slice(-4), 36) % 60).padStart(2, '0');
      const reminderTime = `16:${minute}`;
      const reminderPurpose = `${DIARY_PURPOSE_PREFIX} reminder ${RUN_STAMP}`;
      const tomorrowHearing = await api(page, `/api/cases/${caseId}/hearings`, {
        method: 'POST',
        json: { hearing_date: tomorrow, hearing_time: reminderTime, purpose: reminderPurpose },
      });
      expect(tomorrowHearing.status).toBe(201);
      const queued = await runCli(['queue-hearing-reminders', '--firm-slug', FIRM_C_SLUG]);
      expect(queued.exitCode, queued.stderr).toBe(0);
      // 0 when the worker's own pass (from 18:00 in Kolkata) claimed the hearing first: the e-mails come either way.
      expect(queued.stdout).toMatch(new RegExp(`^Queued the reminders of \\d+ hearing\\(s\\) on ${tomorrow} `));

      // The texts of `TEXTS` in backend/verdictum/services/hearing_reminders.py (English: the admin's language).
      // A message of this pass names the run's time and the court (in every language) and tomorrow in its subject.
      const ours = (message: CaughtMessage): boolean =>
        message.text.includes(`- ${reminderTime}, ${DIARY_CASE.court}`) && message.subject.includes(tomorrow);
      const line = `- ${reminderTime}, ${DIARY_CASE.court}, court hall ${DIARY_CASE.courtHall}`;
      let messages: CaughtMessage[] = [];
      await expect
        .poll(async () => (messages = (await waitForMessagesTo(IN_ADMIN)).filter(ours)).length, {
          message: `waiting for the reminder e-mail of ${tomorrow} to ${IN_ADMIN}`,
          timeout: MAIL_TIMEOUT,
        })
        .toBeGreaterThan(0);
      const [message] = messages;
      if (!message) throw new Error('no reminder e-mail');
      expect(message.to).toEqual([IN_ADMIN]);
      expect(message.text).toContain(line);
      expect(message.subject).toBe(`Verdictum: Hearings tomorrow, ${tomorrow} – ${DEMO_IN.firmName}`);
      expect(message.text).toContain(`These hearings of your cases in Verdictum are tomorrow, ${tomorrow}:`);
      expect(message.text).toContain(`/cases/${caseId}/hearings`);
      expect(message.text).toContain('/account/security'); // where to switch the reminders off (FU-46)
      for (const secret of [DIARY_CASE.title, DIARY_CASE.client, 'Namuna', reminderPurpose, nextPurpose]) {
        expect(message.text, 'the e-mail names no case, party or purpose').not.toContain(secret);
        expect(message.subject).not.toContain(secret);
      }
      // The clerk, a viewer now who added the case to their calendar, gets the e-mail in their Hindi interface.
      let clerkMessages: CaughtMessage[] = [];
      await expect
        .poll(async () => (clerkMessages = (await waitForMessagesTo(IN_CLERK)).filter(ours)).length, {
          message: `waiting for the reminder e-mail of ${tomorrow} to ${IN_CLERK}`,
          timeout: MAIL_TIMEOUT,
        })
        .toBeGreaterThan(0);
      expect(clerkMessages[0]?.subject.startsWith('Verdictum: कल की सुनवाइयाँ')).toBe(true);
      expect(clerkMessages[0]?.text).toContain(DANDA);
      // Only the messages of this pass are deleted (the advocate, the case owner and author of its seeded
      // hearings, has it in their calendar and got one too).
      let ownerMessages: CaughtMessage[] = [];
      await expect
        .poll(async () => (ownerMessages = (await waitForMessagesTo(IN_ADVOCATE)).filter(ours)).length, {
          timeout: MAIL_TIMEOUT,
        })
        .toBeGreaterThan(0);
      await deleteMessages([...messages, ...clerkMessages, ...ownerMessages].map((entry) => entry.id));
    });

    await test.step("the firm's reminder times on Admin > Settings and Account security (read only)", async () => {
      // FU-51: the administrator's card with the evening and the morning hour, and every user's two switches.
      await openAdminPage(page, 'settings', 'en');
      const card = page.getByTestId('hearing-reminder-settings-form');
      await expect(card).toBeVisible({ timeout: CONTENT_TIMEOUT });
      await expect(card.getByRole('heading', { name: tr('admin:hearing_reminders.title') })).toBeVisible();
      await expect(card.getByTestId('hearing-reminder-evening-hour')).toBeVisible();
      await page.goto('/account/security');
      const reminders = page.getByTestId('hearing-reminders-card');
      await expect(reminders).toBeVisible({ timeout: CONTENT_TIMEOUT });
      await expect(reminders.getByTestId('hearing-reminders-switch')).toBeVisible();
      await expect(reminders.getByTestId('hearing-reminders-morning-switch')).toBeVisible();
    });

    await test.step('the reminder e-mail on the morning of a hearing, in a mail catcher', async () => {
      // FU-51: like the evening step, with `--morning`; a hearing of today without a time has not started.
      if (!cliAvailable('the morning hearing reminder e-mail') || !mailCatcherAvailable('the morning hearing reminder e-mail')) {
        return;
      }
      const times = await apiJson<{ morning_enabled: boolean }>(page, '/api/admin/hearing-reminders');
      if (!times.morning_enabled) {
        test.info().annotations.push({
          type: 'skipped',
          description: "the morning reminder e-mail: firm C's administrator has switched the morning reminder off",
        });
        return;
      }
      await checkMailCatcher();
      test.setTimeout(test.info().timeout + MAIL_TIMEOUT);
      const morningPurpose = `${DIARY_PURPOSE_PREFIX} morning ${RUN_STAMP}`;
      const todayHearing = await api(page, `/api/cases/${caseId}/hearings`, {
        method: 'POST',
        json: { hearing_date: today, purpose: morningPurpose },
      });
      expect(todayHearing.status).toBe(201);
      const queued = await runCli(['queue-hearing-reminders', '--firm-slug', FIRM_C_SLUG, '--morning']);
      expect(queued.exitCode, queued.stderr).toBe(0);
      // 0 when the worker's own morning pass (from 08:00 in Kolkata) claimed the hearing first.
      expect(queued.stdout).toMatch(new RegExp(`^Queued the morning reminders of \\d+ hearing\\(s\\) on ${today} `));
      // The texts of `MORNING_TEXTS` in backend/verdictum/services/hearing_reminders.py (English: the admin's).
      const subject = `Verdictum: Hearings today, ${today} – ${DEMO_IN.firmName}`;
      const line = `- time not set, ${DIARY_CASE.court}, court hall ${DIARY_CASE.courtHall}`;
      const morningOf = (message: CaughtMessage): boolean => message.subject === subject && message.text.includes(line);
      let messages: CaughtMessage[] = [];
      await expect
        .poll(async () => (messages = (await waitForMessagesTo(IN_ADMIN)).filter(morningOf)).length, {
          message: `waiting for the morning reminder e-mail of ${today} to ${IN_ADMIN}`,
          timeout: MAIL_TIMEOUT,
        })
        .toBeGreaterThan(0);
      const [message] = messages;
      if (!message) throw new Error('no morning reminder e-mail');
      expect(message.text).toContain(`These hearings of your cases in Verdictum are today, ${today}:`);
      expect(message.text).toContain('It is sent on the morning of a hearing.');
      expect(message.text).toContain('/account/security');
      for (const secret of [DIARY_CASE.title, DIARY_CASE.client, 'Namuna', morningPurpose]) {
        expect(message.text, 'the e-mail names no case, party or purpose').not.toContain(secret);
        expect(message.subject).not.toContain(secret);
      }
      await deleteMessages(messages.map((entry) => entry.id));
    });

    await test.step('details from eCourts: the small window, the Send to Verdictum bookmark and the review (FU-47)', async () => {
      // A case of the run that the admin owns, with a CNR number; the eCourts page is a fake the test serves at the
      // eCourts address (nothing reaches eCourts), and its CAPTCHA step is left out.
      const ecourtsCnr = `MHPU51${String(Date.now()).slice(-10)}`;
      const created = await createCaseViaApi(page, {
        title: uniqueName('E2E 51 eCourts'),
        content_language: 'en',
        cnr_number: ecourtsCnr,
        court_name: 'District and Sessions Court, Pune',
        judge_name: 'Civil Judge Junior Division',
      });
      // A key of its own: a clean-up registered under the journey's key would replace that one (deferCleanup).
      const ECOURTS_CLEANUP = '51 the eCourts case';
      deferCaseDeletion(ECOURTS_CLEANUP, IN_ADMIN, created.id, `the case "${created.title}"`);
      const nextDay = shiftDay(today, 8);
      const served: string[] = [];
      await page.context().route(ECOURTS_SITES, async (route) => {
        served.push(route.request().url());
        await route.fulfill({ status: 200, contentType: 'text/html; charset=utf-8', body: fakeEcourtsPage(ecourtsCnr, nextDay) });
      });
      try {
        await page.goto(`/cases/${created.id}`);
        const cnrRow = page.getByTestId('court-cnr_number');
        await expect(cnrRow).toContainText(ecourtsCnr, { timeout: CONTENT_TIMEOUT });
        await cnrRow.getByRole('button', { name: tr('cases:court.ecourts_check'), exact: true }).click();
        const opened = page.context().waitForEvent('page');
        await page.getByRole('menuitem', { name: tr('cases:court.ecourts_district'), exact: true }).click();
        const ecourts = await opened;
        await expect(ecourts.locator('body')).toContainText('Case Details', { timeout: CONTENT_TIMEOUT });
        const dialog = dialogNamed(page, tr('cases:ecourts_import.title'));
        await expect(dialog).toContainText(tr('cases:ecourts_import.waiting'));

        // The lawyer clicks the bookmark on the eCourts page: its script runs there, as a browser runs a bookmarklet,
        // and moves that window to Verdictum's receiving page, which hands the text to the dialog.
        const scheme = `${'javascript'}:`;
        const href = (await dialog.getByTestId('ecourts-bookmark').getAttribute('href')) ?? '';
        expect(href.startsWith(scheme), 'the bookmark is a javascript: address').toBe(true);
        await ecourts.evaluate(decodeURIComponent(href.slice(scheme.length))).catch(() => undefined);

        await expect(dialog.getByTestId('ecourts-review')).toBeVisible({ timeout: CONTENT_TIMEOUT });
        await expect(dialog.getByRole('checkbox', { name: tr('cases:fields.judge_name'), exact: true })).toBeChecked();
        const nextDayText = await hearingDayText(page, nextDay);
        await expect(
          dialog.getByRole('checkbox', { name: tr('cases:ecourts_import.next_hearing_add', { day: nextDayText }), exact: true }),
        ).toBeChecked();
        await dialog.getByRole('button', { name: tr('cases:ecourts_import.apply'), exact: true }).click();
        await expect(dialog).toBeHidden();

        const detail = await apiJson<CourtDetails>(page, `/api/cases/${created.id}`);
        expect(detail).toMatchObject({
          court_name: 'District and Sessions Court, Pune',
          court_case_number: 'SCC/567/2026',
          judge_name: 'Civil Judge Senior Division',
          court_hall: '12',
          filing_date: '2026-03-02',
        });
        const hearings = await apiJson<HearingListBody>(page, `/api/cases/${created.id}/hearings`);
        expect(hearings.items.map((item) => [item.hearing_date, item.purpose])).toEqual([[nextDay, 'Evidence']]);
        expect(served.length, 'the fake eCourts page was served').toBeGreaterThan(0);
        expect(served.every((url) => url.startsWith('https://services.ecourts.gov.in/'))).toBe(true);
        if (!ecourts.isClosed()) await ecourts.close();
      } finally {
        await page.context().unroute(ECOURTS_SITES);
      }
      await runCleanup(page, ECOURTS_CLEANUP);
    });

    await test.step('clean-up: the journey hearings deleted, the clerk no member again', async () => {
      await runCleanup(page, CLEANUP);
      const after = await apiJson<HearingListBody>(page, `/api/cases/${caseId}/hearings`);
      expect(after.items.filter((item) => (item.purpose ?? '').startsWith(DIARY_PURPOSE_PREFIX))).toEqual([]);
      expect(after.items.length, 'the seeded hearings stay').toBe(seeded.items.length);
      const detail = await apiJson<CaseWithNextHearing>(page, `/api/cases/${caseId}`);
      expect(detail.members.some((member) => member.user.id === clerkId)).toBe(false);
    });
  } finally {
    if (clerk) await closePage(clerk);
    await cleanUpNow(page, CLEANUP);
    await trySignOut(page);
  }
});

// ---------------------------------------------------------------------------------------------
// 52 A Marathi scan with spread ink: व is read as व (the Marathi OCR cross-check, OB-33)
// ---------------------------------------------------------------------------------------------

/**
 * The fictional proof page of OB-33 (`samples/ocr-smoke/mr_inkspread.pdf`, 12 pt, spread ink like a photocopy of
 * a photocopy): the Debian `mar` model reads the व of three words as ब, and the second reading with `mar_best`
 * corrects them. `read` are the words as the page has them, `misread` the main reading's forms, `kept` words
 * whose ब is real and stays.
 */
const INKSPREAD_SCAN = {
  name: 'mr_inkspread.pdf',
  read: ['पावती', 'वाहनाची', 'सुनावणीचे'],
  misread: ['पाबती', 'बाहनाची', 'सुनाबणीचे'],
  kept: ['जबाब', 'थकबाकी', 'बोजा'],
} as const;

test('52 a Marathi scan with spread ink: व is read as व, not as ब', async ({ page }) => {
  const CASE = '52 case';
  await signInAs(page, IN_ADMIN);
  try {
    const meta = await apiJson<MetaRow>(page, '/api/meta');
    const created = await createCaseViaApi(page, {
      title: uniqueName('E2E Marathi scan'),
      case_type: 'cheque_dishonour',
      procedural_stage: 'pre_litigation',
      content_language: 'mr',
    });
    deferCaseDeletion(CASE, IN_ADMIN, created.id, `the case "${created.title}"`);
    await page.goto(`/cases/${created.id}/documents`);
    await expect(caseTab(page, 'documents')).toHaveAttribute('aria-selected', 'true', { timeout: CONTENT_TIMEOUT });

    let readByTesseract = false;
    await test.step('uploaded as Marathi: Tesseract reads the व of the scan as व', async () => {
      await uploadInLanguage(page, created.id, 'mr', [INKSPREAD_SCAN.name], 1, 'ocr-smoke');
      const [document] = await waitForDocuments(page, created.id, [INKSPREAD_SCAN.name]);
      if (!document) throw new Error(`${INKSPREAD_SCAN.name} is missing`);
      expect(document.content_language).toBe('mr');
      const detail = await apiJson<DocumentDetailRow>(page, `/api/documents/${document.id}`);
      const firstPage = detail.pages[0];
      if (!firstPage) throw new Error(`${INKSPREAD_SCAN.name} has no pages`);
      const state = `ocr_engine=${meta.ocr_engine}, method ${firstPage.method}, warnings: ${document.warnings.join(', ') || 'none'}`;
      if (firstPage.method !== 'ocr') {
        // No Tesseract on this stack (a local stack without the image): the page has no text to check. AI vision
        // is not called either, as Tesseract reads this page above the threshold of 83 where it is installed.
        expect(document.warnings, `${INKSPREAD_SCAN.name}: ${state}`).toContain('ocr_unavailable');
        test.info().annotations.push({ type: 'ocr', description: `no Tesseract, the व/ब check is skipped (${state})` });
        return;
      }
      readByTesseract = true;
      test.info().annotations.push({ type: 'ocr', description: `Tesseract read ${INKSPREAD_SCAN.name} (${state})` });
      const pageText = await apiJson<PageTextRow>(page, `/api/documents/${document.id}/pages/${firstPage.page_no}`);
      for (const word of [...INKSPREAD_SCAN.read, ...INKSPREAD_SCAN.kept]) {
        expect(pageText.text, `the recognised text has "${word}"`).toContain(word);
      }
      for (const word of INKSPREAD_SCAN.misread) {
        expect(pageText.text, `the recognised text has the misreading "${word}"`).not.toContain(word);
      }
      // In the viewer: the page text, in Marathi, with the corrected words and the real ब words.
      await page.getByRole('link', { name: tr('documents:list.open', { name: INKSPREAD_SCAN.name }), exact: true }).click();
      await expect(pageHeading(page, INKSPREAD_SCAN.name)).toBeVisible({ timeout: CONTENT_TIMEOUT });
      const text = page.getByTestId('page-text');
      await expect(text).toHaveAttribute('lang', 'mr', { timeout: CONTENT_TIMEOUT });
      for (const word of [...INKSPREAD_SCAN.read, ...INKSPREAD_SCAN.kept]) await expect(text).toContainText(word);
      for (const word of INKSPREAD_SCAN.misread) await expect(text).not.toContainText(word);
      await expect(page.getByTestId('document-language-bar').getByText(tr('documents:ocr_badge'), { exact: true })).toBeVisible();
      await page.getByRole('link', { name: tr('documents:viewer.back'), exact: true }).click();
      await expect(documentRow(page, INKSPREAD_SCAN.name)).toBeVisible({ timeout: CONTENT_TIMEOUT });
    });

    await test.step('a search for a word with व finds the scan', async () => {
      if (!readByTesseract) return;
      // Before the cross-check the page held "पाबती", so the case search found nothing for "पावती".
      const [hit, ...more] = await searchAndCompare(page, created.id, 'पावती', (mark) => mark.startsWith('पाव'));
      expect(more, 'one passage of the scan holds the word').toEqual([]);
      expect(hit?.filename).toBe(INKSPREAD_SCAN.name);
    });
  } finally {
    await cleanUpNow(page, CASE);
    await trySignOut(page);
  }
});
