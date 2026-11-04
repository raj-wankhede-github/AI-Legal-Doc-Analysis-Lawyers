/**
 * Journeys 05, 06 and 08: the AI features with the offline demo provider, and what happens once the
 * firm's AI budget is used up.
 *
 * - 05: firm A's lawyer asks a question on the sample case: the answer cites the case documents with
 *   numbered, verified sources; a citation opens the source drawer with the document, the page or
 *   paragraph range and the quoted words highlighted in the passage; the drawer closes again. An
 *   empty question is refused in the form and never sent.
 * - 06: firm A's lawyer generates a draft from a firm template on the sample case (a template must be
 *   chosen first), waits for version 1, edits a paragraph of an AI-written section and saves it as
 *   version 2 (version selector and history), sees version 1 kept unchanged and read-only, and
 *   downloads version 2 as a Word file: the file name names the draft and v2, the bytes are a ZIP
 *   with `word/document.xml`, and that part holds the title and the edited text.
 * - 08: two states in which new AI work is refused. Firm B's admin sets the monthly AI budget to 0 on
 *   Admin > Settings, which switches AI off (the usage page says AI is disabled; a budget of 0 gets no
 *   "used up" notice). In firm B's case the Q&A send button, the facts step's run form and the
 *   new-draft dialog's Generate show the "AI features are paused" notice with the button disabled (a
 *   click sends nothing), and requests forced past the UI are refused with `402 ai_budget_exceeded`;
 *   the budget is restored (read first) and the AI buttons work again. Then firm A's admin gets a
 *   budget of US$0.01, which the firm's spend of the month (the seed's illustrative usage) has used
 *   up: the administrators' "The monthly AI budget is used up" notice on the dashboard, a case and
 *   the usage page, the usage card's "used up" line, and the issues and evidence steps and a draft's
 *   *Start revision* paused; the budget is restored. Without spend this month firm A's part cannot be
 *   reached: the annotation `budget` records which branch ran.
 *
 * Data: 05 adds one question to the sample case (questions cannot be deleted); 06 adds a draft with
 * two versions and deletes it at the end; 08 changes the budgets of firms B and A for a while and
 * restores them, and deletes the case it had to create should firm B have none. The restores are
 * kept with `deferCleanup`, so the file's `afterEach` still makes them, in a browser of its own,
 * after a failure, a timeout or a first Ctrl+C. Each test signs out at the end.
 *
 * AI rate limit: every AI request counts against 30 per hour and user (`api/analysis.py`). 05 and 06
 * run as firm A's lawyer and 04 as firm A's admin, so one run takes 2 of each account's 30; 08 takes 2
 * of firm B's admin. A request refused with 429 fails with a message that says so (`failOnRateLimit`).
 */
import { readFile } from 'node:fs/promises';
import { inflateRawSync } from 'node:zlib';
import type { Browser, Locator, Page, Request, Response } from '@playwright/test';
import { CONTENT_TIMEOUT } from '../support/app';
import { DEMO_ADMIN_EMAIL, SAMPLE_CASE_REFERENCE } from '../support/demo';
import { escapeRegExp, tr } from '../support/i18n';
import {
  api,
  apiJson,
  type CaseSummary,
  closePage,
  deferCleanup,
  documentTitle,
  expect,
  failOnRateLimit,
  mainNavigation,
  newSignedInPage,
  openCase,
  pageHeading,
  runDeferredCleanups,
  settleCleanup,
  signInAs,
  test,
  trySignOut,
  uniqueName,
} from './support';

/**
 * Firm A's lawyer (Kovács & Társai, Dr. Szabó Péter), who opened the sample case and is one of its
 * owners (`SAMPLE_CASE_CREATOR` of `backend/verdictum/seed/data.py`). Journey 04 runs as firm A's admin:
 * the two accounts share the AI work of a run (see the rate limit above).
 */
const FIRM_A_LAWYER = 'lawyer@kovacs-tarsai.example';
/** Firm B's admin (Horváth Legal Kft.), the firm's only user. */
const FIRM_B_ADMIN = 'admin@horvath-legal.example';
/** Firm B's monthly AI budget in the seed (`FIRM_B` of `backend/verdictum/seed/data.py`): unlimited. */
const FIRM_B_SEED_BUDGET: number | null = null;

/**
 * Firm template the draft is generated from: the Hungarian starter template
 * (`services/template_library.py`) that fits the sample case's out-of-court stage.
 */
const DRAFT_TEMPLATE = 'Fizetési felszólítás (ügyvédi)';

/** Background AI work with the demo provider: a Q&A answer, a draft's sections (cold stack, busy worker). */
const AI_TIMEOUT = 120_000;

// ---------------------------------------------------------------------------------------------
// Shared helpers of this file
// ---------------------------------------------------------------------------------------------

/** Whether `response` answers `method path` (path without query). */
function answers(response: Response, method: string, path: string): boolean {
  return response.request().method() === method && new URL(response.url()).pathname === path;
}

/** Collects the `method path` requests the page sends from now on (to prove that none was sent). */
function recordRequests(page: Page, method: string, path: string): string[] {
  const sent: string[] = [];
  page.on('request', (request: Request) => {
    if (request.method() === method && new URL(request.url()).pathname === path) sent.push(request.url());
  });
  return sent;
}

/** Waits two animation frames: React has rendered whatever the last event changed. */
async function nextFrames(page: Page): Promise<void> {
  await page.evaluate(
    () => new Promise<void>((resolve) => requestAnimationFrame(() => requestAnimationFrame(() => resolve()))),
  );
}

/** A case tab by its translated label (the label is followed by a count badge in the accessible name). */
function caseTab(page: Page, tab: 'analysis' | 'qa' | 'drafts') {
  return page.getByRole('tab', { name: new RegExp(`^${escapeRegExp(tr(`cases:tabs.${tab}`))}`) });
}

/**
 * The UI's text for a stored page label (`usePageLabel`): a PDF page label ("3. oldal") in the UI
 * language ("Page 3"), any other label (a DOCX paragraph range "¶ 1–12") as stored.
 */
function displayPage(label: string): string {
  const match = /^(\d{1,6})\. oldal$|^Page (\d{1,6})$/.exec(label);
  const page = match?.[1] ?? match?.[2];
  return page ? tr('documents:page_label', { page }) : label;
}

/** Letters and digits only, lower-cased: compares a quote with the passage words it highlights. */
function fold(text: string): string {
  return text.normalize('NFC').toLowerCase().replace(/[^\p{L}\p{N}]+/gu, '');
}

// ---------------------------------------------------------------------------------------------
// 05 Q&A with the source drawer
// ---------------------------------------------------------------------------------------------

/** The parts of `POST /api/cases/{id}/qa` the journey reads. */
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

/** A quotation in answer text („…”, “…”, "…" or «…»), as the Q&A view finds them (`features/qa/citations.ts`). */
const QUOTATION = /[„“"«]([^„“”"«»]+)[”“"»]/gu;

test('05 Q&A with the source drawer', async ({ page }) => {
  await signInAs(page, FIRM_A_LAWYER);
  try {
    const sample = await openCase(page, SAMPLE_CASE_REFERENCE, 'qa');
    const qaPath = `/api/cases/${sample.id}/qa`;
    const sent = recordRequests(page, 'POST', qaPath);
    const tab = page.getByTestId('qa-tab');
    const question = tab.getByRole('textbox', { name: tr('qa:question_label'), exact: true });
    const send = tab.getByRole('button', { name: tr('qa:ask'), exact: true });
    await expect(question).toBeVisible({ timeout: CONTENT_TIMEOUT });
    await expect(question).toHaveValue('');

    // An empty question is refused in the form and never sent.
    await send.click();
    await expect(tab.getByText(tr('qa:required'), { exact: true })).toBeVisible();
    await nextFrames(page);
    expect(sent, 'an empty question was sent to the server').toEqual([]);

    // One of the English interface's example questions; the demo provider answers it from the contract.
    const asked = tr('qa:examples.penalty');
    await question.fill(asked);
    await expect(tab.getByText(tr('qa:required'), { exact: true })).toHaveCount(0);
    const [response] = await Promise.all([
      page.waitForResponse((candidate) => answers(candidate, 'POST', qaPath), { timeout: AI_TIMEOUT }),
      send.click(),
    ]);
    failOnRateLimit('The question', 'ai', response.status(), response.headers()['retry-after']);
    expect(response.status(), 'POST /qa').toBe(200);
    const exchange = (await response.json()) as QAExchangeBody;
    expect(exchange.question).toBe(asked);

    // The new exchange: the question, the answer text and its citation chips.
    await expect(page.getByTestId('qa-pending')).toHaveCount(0, { timeout: CONTENT_TIMEOUT });
    const view = page.locator(`[data-testid="qa-exchange"][data-exchange-id="${exchange.id}"]`);
    await expect(view).toBeVisible();
    await expect(view.getByTestId('qa-question')).toContainText(asked);
    await expect(view.getByTestId('qa-answer-text')).toBeVisible();
    await expect(question).toHaveValue('');

    const citedBlocks = exchange.answer.blocks.filter((block) => block.citations.length > 0);
    expect(citedBlocks.length, 'the answer cites no passage of the case documents').toBeGreaterThan(0);
    const chipCount = citedBlocks.reduce(
      (count, block) => count + new Set(block.citations.map((c) => `${c.chunk_id}\u0000${c.cited_text}`)).size,
      0,
    );
    await expect(view.getByTestId('citation-chip')).toHaveCount(chipCount);

    // Citation 1: its chip names the document and the page, and the sources list repeats them.
    const block = citedBlocks[0]!;
    const source = block.citations[0]!;
    const location = displayPage(source.label);
    const chip = view.getByRole('button', {
      name: tr('source.open_numbered', {
        number: 1,
        source: location ? `${source.filename}, ${location}` : source.filename,
      }),
      exact: true,
    });
    await expect(chip).toHaveText('1');
    await expect(chip).toHaveAttribute('data-verified', 'true');
    await expect(view.getByTestId('qa-sources')).toContainText(
      tr('qa:source_line', { number: 1, filename: source.filename, page: location || '—' }),
    );

    // The words the answer quotes from that passage.
    const quotations = [...block.text.matchAll(QUOTATION)].map((match) => match[1]?.trim() ?? '');
    const quote = quotations.sort((a, b) => b.length - a.length)[0];
    expect(quote, `the cited answer block quotes nothing: ${block.text}`).toBeTruthy();

    // The source drawer: document, page or paragraph range, verified badge, the quote and the
    // passage with the quoted words highlighted.
    await chip.click();
    const drawer = page.getByRole('dialog', { name: tr('source.drawer_title'), exact: true });
    await expect(drawer).toBeVisible();
    const passage = drawer.getByTestId('passage-text');
    await expect(passage).toBeVisible({ timeout: CONTENT_TIMEOUT });
    await expect(drawer.getByText(source.filename, { exact: true })).toBeVisible();
    if (location) await expect(drawer.getByText(location, { exact: true }).first()).toBeVisible();
    await expect(drawer.getByText(tr('source.verified'), { exact: true }).first()).toBeVisible();
    await expect(drawer.getByText(tr('source.quote'), { exact: true })).toBeVisible();
    await expect(drawer.locator('blockquote')).toHaveText(quote!);
    await expect(drawer.getByTestId('quote-not-found')).toHaveCount(0);
    await expect(drawer.getByTestId('whole-passage')).toHaveCount(0);
    const marks = passage.locator('mark.vd-quote-highlight');
    await expect(marks.first()).toBeVisible();
    for (const mark of await marks.allInnerTexts()) {
      expect(fold(quote!), `highlighted words that the answer does not quote: ${mark}`).toContain(fold(mark));
    }
    await expect(drawer.getByRole('link', { name: tr('source.open_in_document'), exact: true })).toHaveAttribute(
      'href',
      new RegExp(`^/cases/${sample.id}/documents/${source.document_id}(\\?|$)`),
    );

    await page.keyboard.press('Escape');
    await expect(drawer).toBeHidden();
    await expect(view).toBeVisible();
  } finally {
    await trySignOut(page);
  }
});

// ---------------------------------------------------------------------------------------------
// 06 Drafting, editing a version and downloading the Word file
// ---------------------------------------------------------------------------------------------

/** A file of a ZIP archive as its central directory lists it. */
interface ZipEntry {
  name: string;
  method: number;
  compressedSize: number;
  localHeaderOffset: number;
}

/** The files of a ZIP archive (no ZIP64; a DOCX is far below its limits), from its central directory. */
function zipEntries(zip: Buffer): ZipEntry[] {
  const END_OF_DIRECTORY = 0x06054b50;
  let end = -1;
  for (let offset = zip.length - 22; offset >= Math.max(0, zip.length - 22 - 0xffff); offset -= 1) {
    if (zip.readUInt32LE(offset) === END_OF_DIRECTORY) {
      end = offset;
      break;
    }
  }
  if (end < 0) throw new Error('Not a ZIP archive: no end of central directory record');
  const entries: ZipEntry[] = [];
  let offset = zip.readUInt32LE(end + 16);
  for (let index = zip.readUInt16LE(end + 10); index > 0; index -= 1) {
    if (zip.readUInt32LE(offset) !== 0x02014b50) throw new Error('Broken ZIP central directory');
    const nameLength = zip.readUInt16LE(offset + 28);
    entries.push({
      name: zip.toString('utf8', offset + 46, offset + 46 + nameLength),
      method: zip.readUInt16LE(offset + 10),
      compressedSize: zip.readUInt32LE(offset + 20),
      localHeaderOffset: zip.readUInt32LE(offset + 42),
    });
    offset += 46 + nameLength + zip.readUInt16LE(offset + 30) + zip.readUInt16LE(offset + 32);
  }
  return entries;
}

/** The text of one file of a ZIP archive (stored or deflated). */
function zipText(zip: Buffer, entry: ZipEntry): string {
  const header = entry.localHeaderOffset;
  if (zip.readUInt32LE(header) !== 0x04034b50) throw new Error(`Broken ZIP local header of ${entry.name}`);
  const start = header + 30 + zip.readUInt16LE(header + 26) + zip.readUInt16LE(header + 28);
  const data = zip.subarray(start, start + entry.compressedSize);
  if (entry.method === 0) return data.toString('utf8');
  if (entry.method === 8) return inflateRawSync(data).toString('utf8');
  throw new Error(`Unsupported ZIP compression method ${entry.method} of ${entry.name}`);
}

/** `version_select.option*` of the version selector as a pattern (any date). */
function versionOption(version: number, source: 'ai_generate' | 'manual_edit', current: boolean): RegExp {
  const key = current ? 'drafts:version_select.option_current' : 'drafts:version_select.option';
  const text = tr(key, { version, source: tr(`drafts:source.${source}`), date: '\u0000' });
  return new RegExp(`^${escapeRegExp(text).replace('\u0000', '.+')}$`);
}

test('06 drafting, editing a version and downloading the Word file', async ({ page }) => {
  await signInAs(page, FIRM_A_LAWYER);
  let draftId: string | null = null;
  try {
    const sample = await openCase(page, SAMPLE_CASE_REFERENCE, 'drafts');
    const draftsPath = `/api/cases/${sample.id}/drafts`;
    const created = recordRequests(page, 'POST', draftsPath);
    const draftsTab = page.getByTestId('drafts-tab');
    await draftsTab.getByRole('button', { name: tr('drafts:new_draft'), exact: true }).first().click();

    // The new-draft dialog: generating without a template is refused in the form.
    const dialog = page.getByRole('dialog', { name: tr('drafts:new.title'), exact: true });
    await expect(dialog).toBeVisible();
    const template = dialog.getByRole('radio', { name: DRAFT_TEMPLATE, exact: true });
    await expect(template).toBeVisible({ timeout: CONTENT_TIMEOUT });
    const generate = dialog.getByRole('button', { name: tr('drafts:new.submit'), exact: true });
    await generate.click();
    await expect(dialog.getByText(tr('drafts:new.template_required'), { exact: true })).toBeVisible();
    await nextFrames(page);
    expect(created, 'a draft was requested without a template').toEqual([]);

    await template.click();
    await expect(template).toHaveAttribute('aria-checked', 'true');
    await expect(dialog.getByText(tr('drafts:new.template_required'), { exact: true })).toHaveCount(0);
    const title = uniqueName('e2e-draft');
    await dialog.getByRole('textbox', { name: tr('drafts:new.title_label'), exact: true }).fill(title);
    const [response] = await Promise.all([
      page.waitForResponse((candidate) => answers(candidate, 'POST', draftsPath), { timeout: CONTENT_TIMEOUT }),
      generate.click(),
    ]);
    failOnRateLimit('Generating the draft', 'ai', response.status(), response.headers()['retry-after']);
    expect(response.status(), 'POST /drafts').toBe(202);
    const summary = (await response.json()) as { id: string; title: string };
    draftId = summary.id;
    expect(summary.title).toBe(title);
    await expect(dialog).toBeHidden();
    await expect(page.getByText(tr('drafts:new.started'), { exact: true })).toBeVisible();

    // The list follows the generation until version 1 is ready. (`has` is matched inside the row, so
    // its locator starts from the page.)
    const openName = { name: tr('drafts:list.open', { title }), exact: true };
    const row = draftsTab.getByTestId('draft-row').filter({ has: page.getByRole('link', openName) });
    const open = row.getByRole('link', openName);
    await expect(row).toBeVisible();
    await expect(row, 'waiting for the draft generation').toHaveAttribute('data-generation', /^(idle|failed)$/, {
      timeout: AI_TIMEOUT,
    });
    await expect(row, 'the draft generation failed').toHaveAttribute('data-generation', 'idle');
    await expect(row).toContainText(tr('drafts:version_short', { version: 1 }));

    // The editor shows version 1, written by the AI.
    await open.click();
    await expect(page).toHaveURL(new RegExp(`/cases/${sample.id}/drafts/${draftId}$`));
    await expect(pageHeading(page, title)).toBeVisible({ timeout: CONTENT_TIMEOUT });
    await expect(page).toHaveTitle(documentTitle(tr('drafts:editor_title')));
    const versionSelect = page.getByRole('combobox', { name: tr('drafts:version_select.label'), exact: true });
    await expect(versionSelect).toHaveValue('1');
    await expect(versionSelect.locator('option:checked')).toHaveText(versionOption(1, 'ai_generate', true));
    const history = page.getByTestId('version-history');
    await expect(history.getByTestId('version-item')).toHaveCount(1);

    // Edit mode: nothing to save before a change.
    await page.getByRole('button', { name: tr('drafts:edit.start'), exact: true }).click();
    await expect(page.getByTestId('edit-mode-notice')).toBeVisible();
    const save = page.getByRole('button', { name: tr('drafts:edit.save'), exact: true });
    const summaryLine = page.getByTestId('edit-summary');
    await expect(save).toBeDisabled();
    await expect(summaryLine).toHaveText(tr('drafts:edit.summary', { changed: 0, removed: 0 }));

    // Add a sentence to the first paragraph of the first AI-written section and save it.
    const aiSection = page
      .getByTestId('draft-section')
      .filter({ has: page.getByText(tr('drafts:section.kind_ai'), { exact: true }) })
      .first();
    const editor = aiSection.getByTestId('paragraph-editor').first();
    const original = await editor.inputValue();
    expect(original.trim(), 'the AI-written paragraph is empty').not.toBe('');
    const editNote = `Edited in the end-to-end test ${uniqueName('e2e-edit')}.`;
    await editor.fill(`${original.trimEnd()} ${editNote}`);
    await expect(summaryLine).toHaveText(tr('drafts:edit.summary', { changed: 1, removed: 0 }));
    const versionsPath = `/api/drafts/${draftId}/versions`;
    const [saved] = await Promise.all([
      page.waitForResponse((candidate) => answers(candidate, 'POST', versionsPath), { timeout: CONTENT_TIMEOUT }),
      save.click(),
    ]);
    expect(saved.status(), 'POST /versions').toBe(201);
    await expect(page.getByText(tr('drafts:edit.saved', { version: 2 }), { exact: true })).toBeVisible();
    await expect(page.getByTestId('edit-bar')).toHaveCount(0);

    // Version 2 (manual edit) is the current one, in the selector and the history.
    await expect(versionSelect).toHaveValue('2');
    await expect(versionSelect.locator('option:checked')).toHaveText(versionOption(2, 'manual_edit', true));
    await expect(versionSelect.locator('option')).toHaveText([
      versionOption(2, 'manual_edit', true),
      versionOption(1, 'ai_generate', false),
    ]);
    await expect(history.getByTestId('version-item')).toHaveCount(2);
    const newest = history.locator('[data-testid="version-item"][data-version="2"]');
    await expect(newest).toContainText(tr('drafts:source.manual_edit'));
    await expect(newest).toContainText(tr('drafts:history.current'));
    await expect(newest).toContainText(tr('drafts:history.viewing'));
    const paragraph = aiSection.getByTestId('draft-paragraph').first();
    await expect(paragraph).toContainText(editNote);
    await expect(paragraph).toContainText(tr('drafts:paragraph.edited'));

    // Version 1 is kept as it was and cannot be edited.
    await history.getByRole('button', { name: tr('drafts:history.show', { version: 1 }), exact: true }).click();
    await expect(page).toHaveURL(/[?&]v=1(&|$)/);
    const older = page.getByTestId('older-version-notice');
    await expect(older).toContainText(tr('drafts:notices.older_text', { version: 1, current: 2 }));
    await expect(versionSelect).toHaveValue('1');
    await expect(paragraph).not.toContainText(editNote);
    await expect(paragraph).not.toContainText(tr('drafts:paragraph.edited'));
    await expect(page.getByRole('button', { name: tr('drafts:edit.start'), exact: true })).toBeDisabled();
    await older.getByRole('button', { name: tr('drafts:notices.go_to_current'), exact: true }).click();
    await expect(versionSelect).toHaveValue('2');
    await expect(paragraph).toContainText(editNote);

    // The Word export of version 2.
    const [download] = await Promise.all([
      page.waitForEvent('download', { timeout: CONTENT_TIMEOUT }),
      page.getByRole('button', { name: tr('drafts:export_docx'), exact: true }).click(),
    ]);
    expect(download.suggestedFilename()).toBe(`${title}_v2.docx`);
    const bytes = await readFile(await download.path());
    expect(bytes.length, 'the Word file is empty').toBeGreaterThan(0);
    expect(bytes.subarray(0, 4).toString('latin1'), 'the Word file is not a ZIP archive').toBe('PK\u0003\u0004');
    const entries = zipEntries(bytes);
    const documentPart = entries.find((entry) => entry.name === 'word/document.xml');
    expect(
      documentPart,
      `no word/document.xml in the Word file: ${entries.map((entry) => entry.name).join(', ')}`,
    ).toBeDefined();
    const documentXml = zipText(bytes, documentPart!);
    expect(documentXml, 'the Word file lacks the draft title').toContain(title);
    expect(documentXml, 'the Word file lacks the edit of version 2').toContain(editNote);
  } finally {
    // The draft was made for this run: delete it again (its author, an owner of the sample case, may).
    if (draftId !== null && !page.isClosed()) {
      const removed = await api(page, `/api/drafts/${draftId}`, { method: 'DELETE' }).catch(() => null);
      expect.soft(removed?.status, `Deleting the test draft ${draftId} failed`).toBe(204);
    }
    await trySignOut(page);
  }
});

// ---------------------------------------------------------------------------------------------
// 08 The "AI budget used up" screen
// ---------------------------------------------------------------------------------------------

/** Firm A's admin (Kovács & Társai, Dr. Kovács Anna), an owner of the sample case. */
const FIRM_A_ADMIN = DEMO_ADMIN_EMAIL.hu;
/** Firm A's monthly AI budget in the seed (`FIRM_A` of `backend/verdictum/seed/data.py`): US$50.00. */
const FIRM_A_SEED_BUDGET = 50;
/**
 * The budget firm A gets for the used-up check: the smallest one above 0 (a budget of 0 means "AI
 * switched off", not "used up"), so any spend of the month uses it up. Found at the start, it was
 * left by a run that was killed outright, and is reset to the seed's budget.
 */
const USED_UP_BUDGET = 0.01;

/** Keys of the deferred budget restores (`deferCleanup`). */
const RESTORE_FIRM_A_BUDGET = '08 firm A budget';
const RESTORE_FIRM_B_BUDGET = '08 firm B budget';
const DELETE_FIRM_B_CASE = '08 firm B case';

/** `GET /api/admin/settings` (the field the journey reads). */
interface FirmSettings {
  monthly_ai_budget_usd: number | string | null;
}

/** `GET /api/admin/usage` (the field the journey reads): the budget block of the current UTC month. */
interface UsageReport {
  budget: { spent_this_month_usd: number | string };
}

/** `GET /api/auth/me`, the firm's AI flag (`false` once the budget is used up). */
interface MeWithFirm {
  firm: { ai_available?: boolean };
}

/** A row of `GET /api/cases/{id}/drafts` (the fields the journey reads). */
interface DraftRow {
  id: string;
  title: string;
  status: string;
  current_version_no: number;
  generation_state: string;
}

function budgetValue(value: number | string | null | undefined): number | null {
  return value === null || value === undefined || value === '' ? null : Number(value);
}

async function readBudget(page: Page): Promise<number | null> {
  return budgetValue((await apiJson<FirmSettings>(page, '/api/admin/settings')).monthly_ai_budget_usd);
}

/** The firm's AI spend of the current UTC month in US$ (the seed's illustrative usage counts). */
async function monthToDateSpend(page: Page): Promise<number> {
  return Number((await apiJson<UsageReport>(page, '/api/admin/usage')).budget.spent_this_month_usd);
}

async function aiAvailable(page: Page): Promise<boolean | undefined> {
  return (await apiJson<MeWithFirm>(page, '/api/auth/me')).firm.ai_available;
}

/** Sets the firm's budget through the API (exact US$, `null` = unlimited); throws unless saved. */
async function setBudget(page: Page, budget: number | null): Promise<void> {
  await apiJson(page, '/api/admin/settings', { method: 'PATCH', json: { monthly_ai_budget_usd: budget } });
}

/** Sets the budget back to `budget` when it differs, and reads it back; throws when that fails. */
async function restoreBudget(page: Page, budget: number | null): Promise<void> {
  if ((await readBudget(page)) === budget) return;
  await setBudget(page, budget);
  const after = await readBudget(page);
  if (after !== budget) throw new Error(`the budget reads back as ${String(after)}, not ${String(budget)}`);
}

/**
 * The firm's budget before the journey changes it. A budget equal to `leftOver` was left by a run
 * that was killed outright: it is reset to `seedBudget` first, and the annotation `cleanup` says so.
 */
async function budgetBefore(
  page: Page,
  firm: string,
  leftOver: number,
  seedBudget: number | null,
): Promise<number | null> {
  const budget = await readBudget(page);
  if (budget !== leftOver) return budget;
  test.info().annotations.push({
    type: 'cleanup',
    description: `${firm}'s AI budget was already US$${leftOver}; reset to the seed's ${String(seedBudget)} first.`,
  });
  await setBudget(page, seedBudget);
  return seedBudget;
}

/** A case with a reference number. */
type ReferencedCase = CaseSummary & { reference_no: string };

/**
 * A case of the signed-in user's firm in which they may start AI work (owner or editor) and that has
 * a reference number (the seed's HL/2026/0007 in firm B); creates one when there is none (`created`:
 * the test deletes it again).
 */
async function editableCase(page: Page): Promise<{ target: ReferencedCase; created: boolean }> {
  const listed = await apiJson<{ items?: CaseSummary[] }>(page, '/api/cases?limit=50');
  const found = (listed.items ?? []).find(
    (item): item is ReferencedCase => (item.my_role === 'owner' || item.my_role === 'editor') && !!item.reference_no,
  );
  if (found) return { target: found, created: false };
  const taxonomy = await apiJson<{ case_types: { key: string }[]; procedural_stages: { key: string }[] }>(
    page,
    '/api/taxonomy',
  );
  const reference = uniqueName('E2E-BUDGET');
  const createdCase = await apiJson<CaseSummary>(page, '/api/cases', {
    method: 'POST',
    json: {
      title: `End-to-end budget check ${reference}`,
      reference_no: reference,
      case_type: taxonomy.case_types[0]?.key,
      procedural_stage: taxonomy.procedural_stages[0]?.key,
    },
  });
  return { target: { ...createdCase, reference_no: reference }, created: true };
}

/** Deletes a case made for the budget check; throws unless the API answers 204. */
async function deleteCase(page: Page, caseId: string): Promise<void> {
  const removed = await api(page, `/api/cases/${caseId}`, { method: 'DELETE' });
  if (removed.status !== 204) throw new Error(`DELETE /api/cases/${caseId} answered HTTP ${removed.status}`);
}

/** Opens a step of the analysis tab with the stepper (the step's label starts its button's name). */
async function openAnalysisStep(page: Page, step: 'facts' | 'issues' | 'evidence'): Promise<Locator> {
  await page
    .getByRole('group', { name: tr('analysis:stepper_label'), exact: true })
    .getByRole('button', { name: new RegExp(`^${escapeRegExp(tr(`analysis:steps.${step}.label`))}: `) })
    .click();
  await expect(page).toHaveURL(new RegExp(`[?&]step=${step}(&|$)`));
  return page.getByTestId(`step-panel-${step}`);
}

/** The button that starts AI work is shown, disabled, as paused (`AiButton`), with the notice above it. */
async function expectPaused(area: Locator, button: Locator): Promise<void> {
  await expect(area.getByTestId('ai-paused-notice')).toHaveText(tr('ai_paused'), { timeout: CONTENT_TIMEOUT });
  await expect(button).toBeDisabled();
  await expect(button).toHaveAttribute('data-ai-paused');
}

/**
 * Firm A, whose month-to-date spend (the seed's illustrative usage) uses up a budget of US$0.01: the
 * administrators' "used up" notice on every page, the usage card, and the AI buttons firm B's part
 * does not open (the issues and evidence steps, *Start revision* of a draft). Records the branch as
 * the annotation `budget`: without spend this month the used-up state cannot be reached.
 */
async function checkUsedUpBudget(browser: Browser): Promise<void> {
  const admin = await newSignedInPage(browser, FIRM_A_ADMIN);
  try {
    const previous = await budgetBefore(admin, 'Firm A', USED_UP_BUDGET, FIRM_A_SEED_BUDGET);
    const spent = await monthToDateSpend(admin);
    if (spent < USED_UP_BUDGET) {
      test.info().annotations.push({
        type: 'budget',
        description:
          'used-up notice NOT checked: firm A has no AI spend this month (the seed ran with --no-history, or ' +
          "its illustrative usage lies in an earlier month); only firm B's switched-off budget was checked",
      });
      return;
    }
    test.info().annotations.push({
      type: 'budget',
      description: `used-up notice checked: firm A spent US$${spent.toFixed(2)} this month, its budget set to US$${USED_UP_BUDGET}`,
    });
    deferCleanup(RESTORE_FIRM_A_BUDGET, FIRM_A_ADMIN, `firm A's monthly AI budget back to ${String(previous)}`, (page) =>
      restoreBudget(page, previous),
    );
    await setBudget(admin, USED_UP_BUDGET);
    await expect.poll(() => aiAvailable(admin), { message: "firm A's me.firm.ai_available" }).toBe(false);

    // The administrators' notice above every page: the dashboard, ...
    const notice = admin.getByTestId('admin-budget-notice');
    const expectUsedUpNotice = async (): Promise<void> => {
      await expect(notice).toHaveAttribute('data-notice', 'used_up', { timeout: CONTENT_TIMEOUT });
      await expect(notice).toHaveAttribute('role', 'alert');
      await expect(notice).toContainText(tr('admin:usage.budget.notice.used_up_title'));
      await expect(notice.getByRole('link', { name: tr('admin:usage.budget.manage'), exact: true })).toBeVisible();
    };
    await admin.goto('/');
    await expect(pageHeading(admin, tr('dashboard.title'))).toBeVisible({ timeout: CONTENT_TIMEOUT });
    await expectUsedUpNotice();

    // ... the sample case's analysis: the issues and evidence steps' run forms are paused, ...
    const sample = await openCase(admin, SAMPLE_CASE_REFERENCE, 'analysis');
    await expectUsedUpNotice();
    for (const step of ['issues', 'evidence'] as const) {
      const panel = await openAnalysisStep(admin, step);
      await expectPaused(panel, panel.getByTestId('run-analysis'));
    }

    // ... a draft of the sample case: *Start revision* is paused (the feedback can still be written), ...
    const drafts = await apiJson<DraftRow[]>(admin, `/api/cases/${sample.id}/drafts`);
    const draft = drafts.find(
      (row) => row.status !== 'final' && row.current_version_no >= 1 && row.generation_state === 'idle',
    );
    if (!draft) throw new Error(`The sample case ${SAMPLE_CASE_REFERENCE} has no draft that can be revised`);
    await admin.goto(`/cases/${sample.id}/drafts/${draft.id}`);
    await expect(pageHeading(admin, draft.title)).toBeVisible({ timeout: CONTENT_TIMEOUT });
    await expectUsedUpNotice();
    const revision = admin.getByTestId('revision-box');
    await expectPaused(revision, revision.getByRole('button', { name: tr('drafts:revise.submit'), exact: true }));
    await expect(revision.getByRole('textbox', { name: tr('drafts:revise.feedback_label') })).toBeEnabled();

    // ... and Usage and costs, whose budget card says that the budget is used up.
    await mainNavigation(admin).getByRole('link', { name: tr('nav.admin_usage'), exact: true }).click();
    await expect(pageHeading(admin, tr('admin:usage.title'))).toBeVisible({ timeout: CONTENT_TIMEOUT });
    await expectUsedUpNotice();
    const card = admin.getByTestId('budget-card');
    await expect(card).toHaveAttribute('data-budget-kind', 'limited', { timeout: CONTENT_TIMEOUT });
    await expect(card).toContainText(tr('admin:usage.budget.exceeded'));

    // The previous budget back: the used-up notice is gone after the next page load.
    await restoreBudget(admin, previous);
    settleCleanup(RESTORE_FIRM_A_BUDGET);
    await expect.poll(() => aiAvailable(admin), { message: "firm A's me.firm.ai_available after the restore" }).toBe(
      true,
    );
    await admin.reload();
    await expect(card).toBeVisible({ timeout: CONTENT_TIMEOUT });
    await expect(card).not.toContainText(tr('admin:usage.budget.exceeded'));
    await expect(admin.locator('[data-testid="admin-budget-notice"][data-notice="used_up"]')).toHaveCount(0);
  } finally {
    await closePage(admin);
  }
}

// Every test of this file: a failed, timed-out or interrupted journey 08 still gets its budgets back
// and its case deleted (see `deferCleanup`); for 05 and 06 there is nothing to do.
test.afterEach(({ browser }) => runDeferredCleanups(browser));

test('08 AI budget used up screen', async ({ page, browser }) => {
  await signInAs(page, FIRM_B_ADMIN);
  try {
    const previous = await budgetBefore(page, 'Firm B', 0, FIRM_B_SEED_BUDGET);
    const { target, created } = await editableCase(page);
    if (created) {
      deferCleanup(DELETE_FIRM_B_CASE, FIRM_B_ADMIN, `delete the case ${target.reference_no} made for the check`, (p) =>
        deleteCase(p, target.id),
      );
    }
    expect(await aiAvailable(page), 'AI work is not available in firm B before the test').toBe(true);

    // Admin > Settings: a monthly AI budget of 0, which switches AI off for the firm (the English
    // interface takes it in whole rupees).
    deferCleanup(RESTORE_FIRM_B_BUDGET, FIRM_B_ADMIN, `firm B's monthly AI budget back to ${String(previous)}`, (p) =>
      restoreBudget(p, previous),
    );
    await mainNavigation(page).getByRole('link', { name: tr('nav.admin_settings'), exact: true }).click();
    await expect(pageHeading(page, tr('admin:settings.title'))).toBeVisible({ timeout: CONTENT_TIMEOUT });
    const form = page.getByTestId('firm-settings');
    const budgetInput = form
      .getByRole('textbox', { name: tr('admin:settings.budget.label_inr'), exact: true })
      .or(form.getByRole('textbox', { name: tr('admin:settings.budget.label'), exact: true }));
    await expect(budgetInput).toBeVisible({ timeout: CONTENT_TIMEOUT });
    await budgetInput.fill('0');
    await expect(form.getByText(tr('admin:settings.unsaved'), { exact: true })).toBeVisible();
    const [patched] = await Promise.all([
      page.waitForResponse((candidate) => answers(candidate, 'PATCH', '/api/admin/settings'), {
        timeout: CONTENT_TIMEOUT,
      }),
      form.getByRole('button', { name: tr('admin:settings.save'), exact: true }).click(),
    ]);
    expect(patched.status(), 'PATCH /api/admin/settings').toBe(200);
    expect(patched.request().postDataJSON(), 'the save changed more than the budget').toEqual({
      monthly_ai_budget_usd: 0,
    });
    await expect(page.getByText(tr('admin:settings.saved'), { exact: true })).toBeVisible();
    expect(await readBudget(page)).toBe(0);
    await expect.poll(() => aiAvailable(page), { message: 'me.firm.ai_available after the save' }).toBe(false);

    // Admin > Usage and costs: the budget card says that AI is disabled. A budget of 0 is AI switched
    // off on purpose, not used up, so the administrators get no "used up" notice (that is firm A's part).
    await mainNavigation(page).getByRole('link', { name: tr('nav.admin_usage'), exact: true }).click();
    const budgetCard = page.getByTestId('budget-card');
    await expect(budgetCard).toHaveAttribute('data-budget-kind', 'disabled', { timeout: CONTENT_TIMEOUT });
    await expect(budgetCard).toContainText(tr('admin:usage.budget.disabled'));
    await expect(page.getByTestId('admin-budget-notice')).toHaveCount(0);

    // Q&A tab: the notice, the disabled button with the notice as its tooltip; a click sends nothing.
    await openCase(page, target.reference_no, 'qa');
    const qaPath = `/api/cases/${target.id}/qa`;
    const sent = recordRequests(page, 'POST', qaPath);
    const qaTab = page.getByTestId('qa-tab');
    const send = qaTab.getByRole('button', { name: tr('qa:ask'), exact: true });
    await expectPaused(qaTab, send);
    await send.hover();
    await expect(page.getByRole('tooltip').filter({ hasText: tr('ai_paused') })).toBeVisible();
    const question = qaTab.getByRole('textbox', { name: tr('qa:question_label'), exact: true });
    const asked = tr('qa:examples.fee');
    await question.fill(asked); // the question can still be typed
    await send.click({ force: true });
    await question.press('Control+Enter');
    await nextFrames(page);
    await expect(question).toHaveValue(asked);
    expect(sent, 'a question was sent while AI work is refused').toEqual([]);

    // Analysis tab: the facts step's run form.
    await caseTab(page, 'analysis').click();
    const facts = page.getByTestId('step-panel-facts');
    await expectPaused(facts, facts.getByTestId('run-analysis'));

    // Drafts tab: the notice under the heading and in the new-draft dialog, whose Generate is disabled.
    await caseTab(page, 'drafts').click();
    const draftsTab = page.getByTestId('drafts-tab');
    await expect(draftsTab.getByTestId('ai-paused-notice')).toHaveText(tr('ai_paused'), {
      timeout: CONTENT_TIMEOUT,
    });
    await draftsTab.getByRole('button', { name: tr('drafts:new_draft'), exact: true }).first().click();
    const dialog = page.getByRole('dialog', { name: tr('drafts:new.title'), exact: true });
    await expectPaused(dialog, dialog.getByRole('button', { name: tr('drafts:new.submit'), exact: true }));
    await dialog.getByRole('button', { name: tr('actions.cancel'), exact: true }).click();
    await expect(dialog).toBeHidden();

    // Requests forced past the UI are refused before any AI work: 402 ai_budget_exceeded.
    // (The rate limit is checked first, so a used-up one would answer 429 instead.)
    const forcedQuestion = await api(page, qaPath, { method: 'POST', json: { question: asked } });
    failOnRateLimit('The forced question', 'ai', forcedQuestion.status);
    expect(forcedQuestion.status, 'POST /qa with the budget at 0').toBe(402);
    expect(forcedQuestion.code).toBe('ai_budget_exceeded');
    const forcedAnalysis = await api(page, `/api/cases/${target.id}/analyses`, {
      method: 'POST',
      json: { step: 'facts' },
    });
    failOnRateLimit('The forced analysis start', 'ai', forcedAnalysis.status);
    expect(forcedAnalysis.status, 'POST /analyses with the budget at 0').toBe(402);
    expect(forcedAnalysis.code).toBe('ai_budget_exceeded');

    // The previous budget back: AI work can be started again.
    await restoreBudget(page, previous);
    settleCleanup(RESTORE_FIRM_B_BUDGET);
    await expect.poll(() => aiAvailable(page), { message: 'me.firm.ai_available after the restore' }).toBe(true);
    await openCase(page, target.reference_no, 'qa');
    await expect(send).toBeEnabled({ timeout: CONTENT_TIMEOUT });
    await expect(qaTab.getByTestId('ai-paused-notice')).toHaveCount(0);
    if (created) {
      await deleteCase(page, target.id);
      settleCleanup(DELETE_FIRM_B_CASE);
    }

    // Firm A: a budget that the month's spend has used up.
    await test.step("firm A's budget used up: the administrators' notice on every page", () =>
      checkUsedUpBudget(browser),
    );
  } finally {
    await trySignOut(page);
  }
});
