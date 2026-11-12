/**
 * Helpers of journeys 30 to 38 (cases, the case team, documents, analysis, templates and drafting),
 * on top of `./support`:
 *
 * - the firm A accounts these journeys use and the sample files the demo provider recognises;
 * - case tabs, confirmation dialogs, requests a page sent, the next rendered frame;
 * - a case made for a journey, deleted by a deferred clean-up (it outlives a timeout too);
 * - page labels as the UI shows them;
 * - ZIP archives made in the test (a Word file with a macro project);
 * - drafts and templates through the API, and a journey's template deleted by a deferred clean-up.
 *
 * Nothing here prints a password or a secret; the journeys of these files show none.
 */
import type { Locator, Page } from '@playwright/test';
import { readFile } from 'node:fs/promises';
import { crc32, inflateRawSync } from 'node:zlib';
import { CONTENT_TIMEOUT } from '../support/app';
import { CONTRACT_FILE, DEMO_ADMIN_EMAIL } from '../support/demo';
import {
  api,
  apiJson,
  type CaseDetail,
  type CaseDocument,
  createCaseViaApi,
  deferCleanup,
  expect,
  failOnRateLimit,
  me,
  type NewCase,
  runCleanup,
  samplePath,
  uploadDocuments,
  waitForDocuments,
  type ZipEntry,
  zipEntries,
} from './support';

// ---------------------------------------------------------------------------------------------
// Accounts and sample files
// ---------------------------------------------------------------------------------------------

/** Firm A (Kovács & Társai) accounts of the demo seed (`backend/verdictum/seed/data.py`). */
export const FIRM_A_ADMIN = DEMO_ADMIN_EMAIL.hu;
/** Dr. Szabó Péter, a lawyer: creates the cases of these journeys and owns them. */
export const FIRM_A_LAWYER = 'lawyer@kovacs-tarsai.example';
/** Nagy Eszter, an assistant: a viewer of the sample case; added to the journeys' cases. */
export const FIRM_A_ASSISTANT = 'assistant@kovacs-tarsai.example';

/**
 * The four text documents the demo provider needs to recognise the sample case and write its
 * hand-authored analysis and draft outputs (`required` of
 * `backend/verdictum/ai/demo/fixtures/sample_case_documents.json`); none needs OCR.
 */
export const SAMPLE_TEXT_FILES = [
  CONTRACT_FILE,
  '02_atadas_atveteli_jegyzokonyv.docx',
  '04_levelezes.docx',
  '05_fizetesi_felszolitas.pdf',
] as const;

/**
 * The firm's starter template that fits the sample documents (`services/template_library.py`); the
 * demo provider writes the sample case's payment demand from it, with flagged paragraphs.
 */
export const PAYMENT_DEMAND_TEMPLATE = 'Fizetési felszólítás (ügyvédi)';

/** Background AI work with the demo provider (an analysis step, a draft, a revision) on a cold stack. */
export const AI_TIMEOUT = 120_000;

// ---------------------------------------------------------------------------------------------
// Page helpers
// ---------------------------------------------------------------------------------------------

/** The open dialog named `title` (a Mantine modal; a string matches exactly). */
export function dialogNamed(page: Page, title: string): Locator {
  return page.getByRole('dialog', { name: title, exact: true });
}

/**
 * In the open confirmation dialog `title` (`ConfirmButton`), clicks `confirmLabel` and waits until
 * the dialog has closed (the action succeeded; a failed one keeps it open with the error).
 */
export async function confirmDialog(page: Page, title: string, confirmLabel: string): Promise<void> {
  const dialog = dialogNamed(page, title);
  await expect(dialog).toBeVisible();
  await dialog.getByRole('button', { name: confirmLabel, exact: true }).click();
  await expect(dialog).toBeHidden({ timeout: CONTENT_TIMEOUT });
}

// ---------------------------------------------------------------------------------------------
// A case of the journey, with its deferred deletion
// ---------------------------------------------------------------------------------------------

/**
 * Registers the deletion of the case `caseId` with `deferCleanup` under `key`, signed in as its owner
 * `owner` (a seeded account): the file's `afterEach` deletes it after a failure or a timeout as well,
 * when the test's own `finally` comes too late. The clean-up first checks that it runs as `owner` (a
 * 404 for another account would otherwise pass for "already deleted"). Run it at the end with
 * {@link deleteCaseNow}.
 */
export function deferCaseDeletion(key: string, owner: string, caseId: string, what: string): void {
  deferCleanup(key, owner, `delete ${what}`, async (page) => {
    const current = (await me(page)).email;
    if (current.toLowerCase() !== owner.toLowerCase()) {
      throw new Error(`the clean-up runs as ${current}, not as the case owner ${owner}`);
    }
    const result = await api(page, `/api/cases/${caseId}`, { method: 'DELETE' });
    if (result.status !== 204 && result.status !== 404) {
      throw new Error(`DELETE /api/cases/${caseId} answered HTTP ${result.status} (${result.code ?? 'no code'})`);
    }
  });
}

/**
 * Runs the deferred clean-up `key` now on `page` (signed in as its account) when the page can still
 * call the API; a failure leaves it to the file's `afterEach`. Never throws: for a `finally`.
 */
export async function cleanUpNow(page: Page, key: string): Promise<void> {
  if (page.isClosed() || !/^https?:/.test(page.url())) return;
  await runCleanup(page, key).catch(() => undefined);
}

/**
 * A case made through the API by the page's account (its owner), with its deletion deferred under
 * `key` ({@link deferCaseDeletion}), and `files` (names under `samples/`) uploaded and processed.
 */
export async function caseWithDocuments(
  page: Page,
  key: string,
  fields: NewCase,
  files: readonly string[] = [],
): Promise<{ case: CaseDetail; documents: CaseDocument[] }> {
  const created = await createCaseViaApi(page, fields);
  deferCaseDeletion(key, (await me(page)).email, created.id, `the case "${created.title}"`);
  if (files.length === 0) return { case: created, documents: [] };
  await uploadDocuments(page, created.id, files);
  const documents = await waitForDocuments(page, created.id, files);
  return { case: created, documents };
}

// ---------------------------------------------------------------------------------------------
// ZIP archives made in the test
// ---------------------------------------------------------------------------------------------

/** A file of a ZIP archive with its uncompressed bytes. */
export interface ZipFile {
  name: string;
  data: Uint8Array;
}

/** The uncompressed bytes of one entry of `zip` (stored or deflated). */
function zipEntryBytes(zip: Buffer, entry: ZipEntry): Buffer {
  const header = entry.localHeaderOffset;
  if (zip.readUInt32LE(header) !== 0x04034b50) throw new Error(`Broken ZIP local header of ${entry.name}`);
  const start = header + 30 + zip.readUInt16LE(header + 26) + zip.readUInt16LE(header + 28);
  const data = zip.subarray(start, start + entry.compressedSize);
  if (entry.method === 0) return Buffer.from(data);
  if (entry.method === 8) return inflateRawSync(data);
  throw new Error(`Unsupported ZIP compression method ${entry.method} of ${entry.name}`);
}

/** The files of a ZIP archive (a DOCX), uncompressed. */
export function unzip(zip: Buffer): ZipFile[] {
  return zipEntries(zip).map((entry) => ({ name: entry.name, data: zipEntryBytes(zip, entry) }));
}

/** A ZIP archive of `files`, stored without compression (ASCII names, no ZIP64). */
export function zipArchive(files: readonly ZipFile[]): Buffer {
  const DOS_DATE = (1 << 5) | 1; // 1980-01-01
  const locals: Buffer[] = [];
  const centrals: Buffer[] = [];
  let offset = 0;
  for (const file of files) {
    const name = Buffer.from(file.name, 'utf8');
    const data = Buffer.from(file.data);
    const checksum = crc32(data) >>> 0;
    const local = Buffer.alloc(30);
    local.writeUInt32LE(0x04034b50, 0);
    local.writeUInt16LE(20, 4); // version needed
    local.writeUInt16LE(0, 6); // flags
    local.writeUInt16LE(0, 8); // stored
    local.writeUInt16LE(0, 10); // time
    local.writeUInt16LE(DOS_DATE, 12);
    local.writeUInt32LE(checksum, 14);
    local.writeUInt32LE(data.length, 18);
    local.writeUInt32LE(data.length, 22);
    local.writeUInt16LE(name.length, 26);
    local.writeUInt16LE(0, 28);
    const central = Buffer.alloc(46);
    central.writeUInt32LE(0x02014b50, 0);
    central.writeUInt16LE(20, 4); // version made by
    central.writeUInt16LE(20, 6); // version needed
    central.writeUInt16LE(0, 8);
    central.writeUInt16LE(0, 10);
    central.writeUInt16LE(0, 12);
    central.writeUInt16LE(DOS_DATE, 14);
    central.writeUInt32LE(checksum, 16);
    central.writeUInt32LE(data.length, 20);
    central.writeUInt32LE(data.length, 24);
    central.writeUInt16LE(name.length, 28);
    central.writeUInt32LE(offset, 42);
    locals.push(local, name, data);
    centrals.push(central, name);
    offset += local.length + name.length + data.length;
  }
  const directory = Buffer.concat(centrals);
  const end = Buffer.alloc(22);
  end.writeUInt32LE(0x06054b50, 0);
  end.writeUInt16LE(files.length, 8);
  end.writeUInt16LE(files.length, 10);
  end.writeUInt32LE(directory.length, 12);
  end.writeUInt32LE(offset, 16);
  return Buffer.concat([...locals, directory, end]);
}

/**
 * The sample Word file `sample` (a name under `samples/`) with a VBA macro project added
 * (`word/vbaProject.bin`), as a macro-enabled document saved under a `.docx` name would carry it.
 */
export async function docxWithMacros(sample: string): Promise<Buffer> {
  const files = unzip(await readFile(samplePath(sample)));
  const macro = Buffer.from('VBA project of an end-to-end test (not real VBA)', 'utf8');
  return zipArchive([...files, { name: 'word/vbaProject.bin', data: macro }]);
}

// ---------------------------------------------------------------------------------------------
// Templates and drafts through the API
// ---------------------------------------------------------------------------------------------

/** A section of `GET /api/templates/{id}`. */
export interface TemplateSectionRow {
  key: string;
  title: string;
  kind: 'ai' | 'fixed';
  instructions: string;
  fixed_text: string;
  required: boolean;
}

/** `GET /api/templates/{id}` (the fields the journeys read). */
export interface TemplateRow {
  id: string;
  name: string;
  description: string | null;
  case_type: string | null;
  procedural_stage: string | null;
  objective: string | null;
  language: string;
  is_active: boolean;
  version: number;
  sections: TemplateSectionRow[];
  /** The drafts of the firm made from it: a number for a firm admin, `null` for other users. */
  draft_count: number | null;
}

/**
 * Registers the permanent delete of the journey's template `templateId` (`DELETE
 * /api/templates/{id}?permanent=true`, FU-25) with `deferCleanup` under `key`, as `account` (a firm
 * admin): a `204`, or a `404` when it is already gone. A template that a draft uses cannot be
 * deleted (`409 template_in_use`), so register it **after** the deletion of the case whose drafts
 * use it: the file's `afterEach` runs the clean-ups in the order they were registered, and the
 * case's drafts go with the case.
 */
export function deferTemplateDeletion(key: string, account: string, templateId: string, name: string): void {
  deferCleanup(key, account, `delete the test template "${name}"`, async (page) => {
    const result = await api(page, `/api/templates/${templateId}?permanent=true`, { method: 'DELETE' });
    if (result.status !== 204 && result.status !== 404) {
      throw new Error(
        `DELETE /api/templates/${templateId}?permanent=true answered HTTP ${result.status} (${result.code ?? 'no code'})`,
      );
    }
  });
}

/** The firm's active template named `name` (exactly); throws when there is none. */
export async function templateNamed(page: Page, name: string): Promise<TemplateRow> {
  const templates = await apiJson<TemplateRow[]>(page, '/api/templates');
  const found = templates.find((template) => template.name === name);
  if (!found) throw new Error(`No active template "${name}" in the firm`);
  return found;
}

/** A paragraph of a draft version. */
export interface DraftParagraphRow {
  id: string;
  text: string;
  support: 'supported' | 'unverified' | 'no_source';
  needs_review: boolean;
  edited: boolean;
  review_note: string | null;
  sources: unknown[];
}

/** A version of a draft (`GET /api/drafts/{id}/versions/{n}`; `current` of a draft). */
export interface DraftVersionRow {
  version_no: number;
  source: 'ai_generate' | 'ai_revise' | 'manual_edit';
  feedback: string | null;
  content: {
    sections: { key: string; title: string; kind: 'ai' | 'fixed'; paragraphs: DraftParagraphRow[] }[];
    review: { paragraphs_total: number; flagged: number; needs_review: number };
    missing_information: string[];
  };
}

/** `GET /api/drafts/{id}` (the fields the journeys read). */
export interface DraftRow {
  id: string;
  case_id: string;
  title: string;
  status: 'draft' | 'in_review' | 'final';
  current_version_no: number;
  generation_state: 'idle' | 'running' | 'failed';
  generation_error_code: string | null;
  generation_mode: 'standard' | 'batch';
  generation_progress: { done: number; total: number };
  versions: { version_no: number; source: string; feedback: string | null }[];
  current: DraftVersionRow | null;
}

/**
 * Starts a draft of the case from `templateId` through `POST /api/cases/{id}/drafts` (an AI request:
 * a `429` fails naming the limit) and returns its id; expects `202`.
 */
export async function startDraft(page: Page, caseId: string, templateId: string, title: string): Promise<string> {
  const started = await api<{ id: string }>(page, `/api/cases/${caseId}/drafts`, {
    method: 'POST',
    json: { template_id: templateId, title },
  });
  failOnRateLimit('Generating the draft', 'ai', started.status, started.retryAfter);
  if (started.status !== 202 || !started.body) {
    throw new Error(`POST /api/cases/${caseId}/drafts answered HTTP ${started.status} (${started.code ?? 'no code'})`);
  }
  return started.body.id;
}

/** `GET /api/drafts/{id}`. */
export async function draftDetail(page: Page, draftId: string): Promise<DraftRow> {
  return apiJson<DraftRow>(page, `/api/drafts/${draftId}`);
}

/**
 * Waits until the draft's generation or revision has finished (polling the API, up to `timeout`)
 * and expects it to be `idle` with at least `version` versions; returns the draft.
 */
export async function waitForDraft(page: Page, draftId: string, version = 1, timeout = AI_TIMEOUT): Promise<DraftRow> {
  let draft: DraftRow | null = null;
  await expect
    .poll(
      async () => {
        draft = await draftDetail(page, draftId);
        return draft.generation_state;
      },
      { message: `waiting for the draft ${draftId}`, timeout, intervals: [1_000, 2_000] },
    )
    .not.toBe('running');
  const done = draft as DraftRow | null;
  if (!done) throw new Error('No draft');
  expect(done.generation_state, `the draft failed (${done.generation_error_code ?? 'no error code'})`).toBe('idle');
  expect(done.current_version_no).toBeGreaterThanOrEqual(version);
  return done;
}

