/**
 * Helpers of journeys 30 to 38 (cases, the case team, documents, analysis, templates and drafting),
 * on top of `./support`:
 *
 * - the firm A accounts these journeys use and the sample files the demo provider recognises;
 * - case tabs, confirmation dialogs, requests a page sent, the next rendered frame;
 * - a case made for a journey, deleted by a deferred clean-up (it outlives a timeout too);
 * - page labels as the UI shows them;
 * - ZIP archives made in the test (Word files with a macro project, a compression bomb or a remote
 *   template) and PDF files made in the test (password-protected, or blank pages over the page limit);
 * - why the server refused a request (`error.code` and `error.details` of its answers);
 * - drafts and templates through the API, and a journey's template deleted by a deferred clean-up.
 *
 * Nothing here prints a password or a secret; the journeys of these files show none.
 */
import type { Locator, Page, Response } from '@playwright/test';
import { createHash } from 'node:crypto';
import { readFile } from 'node:fs/promises';
import { crc32, deflateRawSync, inflateRawSync } from 'node:zlib';
import { CONTENT_TIMEOUT } from '../support/app';
import { CONTRACT_FILE, DEMO_ADMIN_EMAIL } from '../support/demo';
import {
  answers,
  api,
  apiJson,
  type CaseDetail,
  type CaseDocument,
  createCaseViaApi,
  deferCleanup,
  expect,
  failOnRateLimit,
  type HttpMethod,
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
  /** {@link zipArchive} stores the file deflated (method 8) instead of uncompressed. */
  deflate?: boolean;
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

/**
 * A ZIP archive of `files`, stored without compression except the files marked `deflate` (ASCII
 * names, no ZIP64).
 */
export function zipArchive(files: readonly ZipFile[]): Buffer {
  const DOS_DATE = (1 << 5) | 1; // 1980-01-01
  const locals: Buffer[] = [];
  const centrals: Buffer[] = [];
  let offset = 0;
  for (const file of files) {
    const name = Buffer.from(file.name, 'utf8');
    const data = Buffer.from(file.data);
    const method = file.deflate ? 8 : 0; // deflated or stored
    const body = file.deflate ? deflateRawSync(data, { level: 9 }) : data;
    const checksum = crc32(data) >>> 0;
    const local = Buffer.alloc(30);
    local.writeUInt32LE(0x04034b50, 0);
    local.writeUInt16LE(20, 4); // version needed
    local.writeUInt16LE(0, 6); // flags
    local.writeUInt16LE(method, 8);
    local.writeUInt16LE(0, 10); // time
    local.writeUInt16LE(DOS_DATE, 12);
    local.writeUInt32LE(checksum, 14);
    local.writeUInt32LE(body.length, 18); // compressed size
    local.writeUInt32LE(data.length, 22); // uncompressed size
    local.writeUInt16LE(name.length, 26);
    local.writeUInt16LE(0, 28);
    const central = Buffer.alloc(46);
    central.writeUInt32LE(0x02014b50, 0);
    central.writeUInt16LE(20, 4); // version made by
    central.writeUInt16LE(20, 6); // version needed
    central.writeUInt16LE(0, 8); // flags
    central.writeUInt16LE(method, 10);
    central.writeUInt16LE(0, 12); // time
    central.writeUInt16LE(DOS_DATE, 14);
    central.writeUInt32LE(checksum, 16);
    central.writeUInt32LE(body.length, 20);
    central.writeUInt32LE(data.length, 24);
    central.writeUInt16LE(name.length, 28);
    central.writeUInt32LE(offset, 42);
    locals.push(local, name, body);
    centrals.push(central, name);
    offset += local.length + name.length + body.length;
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

/**
 * Bytes of the part that {@link docxCompressionBomb} adds. The upload check measures the compression
 * ratio of parts over 1 MiB only (`RATIO_CHECK_MIN_BYTES` in
 * `backend/verdictum/services/ingestion/validate.py`) and refuses one that inflates more than 100
 * times (`MAX_COMPRESSION_RATIO`); deflate packs these 4 MiB of spaces into about 4 KB.
 */
const COMPRESSION_BOMB_PART_BYTES = 4 * 1024 * 1024;

/**
 * The sample Word file `sample` with a part that inflates about a thousand times (`word/padding.xml`,
 * 4 MiB of spaces deflated to a few kilobytes), as a compression bomb does: the upload check refuses
 * it (`archive_suspicious`, reason `compression_ratio`) before anything is unpacked.
 */
export async function docxCompressionBomb(sample: string): Promise<Buffer> {
  const files = unzip(await readFile(samplePath(sample)));
  const open = '<?xml version="1.0" encoding="UTF-8"?><padding>';
  const close = '</padding>';
  const padding = Buffer.alloc(COMPRESSION_BOMB_PART_BYTES, 0x20);
  padding.write(open, 0, 'utf8');
  padding.write(close, padding.length - close.length, 'utf8');
  return zipArchive([...files, { name: 'word/padding.xml', data: padding, deflate: true }]);
}

/** Where the remote template of {@link docxWithRemoteTemplate} points (`.invalid` never resolves). */
const REMOTE_TEMPLATE_URL = 'https://templates.example.invalid/e2e-remote-template.dotm';

/**
 * The sample Word file `sample` with a remote template, as a template-injection document carries it:
 * `word/settings.xml` attaches a template (`<w:attachedTemplate r:id="…"/>`) whose relationship in
 * `word/_rels/settings.xml.rels` is external and points to a web address. The upload check refuses
 * such a relationship (`macro_not_allowed`, reason `remote_template`) and fetches nothing.
 */
export async function docxWithRemoteTemplate(sample: string): Promise<Buffer> {
  const SETTINGS = 'word/settings.xml';
  const SETTINGS_RELS = 'word/_rels/settings.xml.rels';
  const RELATIONSHIP_ID = 'rIdE2eRemoteTemplate';
  // `attachedTemplate` comes before `defaultTabStop` in the schema's order of the settings.
  const ANCHOR = '<w:defaultTabStop';
  const files = unzip(await readFile(samplePath(sample)));
  const settings = files.find((file) => file.name === SETTINGS);
  const xml = settings ? Buffer.from(settings.data).toString('utf8') : '';
  if (!xml.includes(ANCHOR) || !xml.includes('xmlns:r=') || files.some((file) => file.name === SETTINGS_RELS)) {
    throw new Error(`${sample}: expected ${SETTINGS} with ${ANCHOR} and the r namespace, and no ${SETTINGS_RELS}`);
  }
  const attached = xml.replace(ANCHOR, `<w:attachedTemplate r:id="${RELATIONSHIP_ID}"/>${ANCHOR}`);
  const relationships =
    '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>' +
    '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">' +
    `<Relationship Id="${RELATIONSHIP_ID}" ` +
    'Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/attachedTemplate" ' +
    `Target="${REMOTE_TEMPLATE_URL}" TargetMode="External"/></Relationships>`;
  return zipArchive([
    ...files.map((file) => (file.name === SETTINGS ? { name: SETTINGS, data: Buffer.from(attached, 'utf8') } : file)),
    { name: SETTINGS_RELS, data: Buffer.from(relationships, 'utf8') },
  ]);
}

// ---------------------------------------------------------------------------------------------
// PDF files made in the test
// ---------------------------------------------------------------------------------------------

/**
 * A PDF file whose objects 1, 2, … have the bodies `objects` (object 1 is the catalog), with its
 * cross-reference table; `trailer` adds entries to the trailer dictionary (e.g. `/Encrypt`).
 */
function pdfFile(objects: readonly (string | Buffer)[], trailer = ''): Buffer {
  const parts = [Buffer.from('%PDF-1.4\n%\xe2\xe3\xcf\xd3\n', 'latin1')];
  let length = parts.reduce((sum, part) => sum + part.length, 0);
  const offsets: number[] = [];
  for (const [index, body] of objects.entries()) {
    const object = Buffer.concat([
      Buffer.from(`${index + 1} 0 obj\n`, 'latin1'),
      typeof body === 'string' ? Buffer.from(body, 'latin1') : body,
      Buffer.from('\nendobj\n', 'latin1'),
    ]);
    offsets.push(length);
    parts.push(object);
    length += object.length;
  }
  // Each cross-reference entry is exactly 20 bytes: offset, generation, `n`, space and line feed.
  const entries = offsets.map((offset) => `${String(offset).padStart(10, '0')} 00000 n \n`).join('');
  const xref = `xref\n0 ${objects.length + 1}\n0000000000 65535 f \n${entries}`;
  const end = `trailer\n<</Size ${objects.length + 1}/Root 1 0 R${trailer}>>\nstartxref\n${length}\n%%EOF\n`;
  return Buffer.concat([...parts, Buffer.from(xref + end, 'latin1')]);
}

/** A PDF of `pages` blank A4 pages (a few dozen bytes each), e.g. one page over the page limit. */
export function blankPdf(pages: number): Buffer {
  const pageObjects = Array.from({ length: pages }, () => '<</Type/Page/Parent 2 0 R>>');
  const kids = pageObjects.map((_, index) => `${index + 3} 0 R`).join(' ');
  return pdfFile([
    '<</Type/Catalog/Pages 2 0 R>>',
    `<</Type/Pages/Kids[${kids}]/Count ${pages}/MediaBox[0 0 595 842]>>`,
    ...pageObjects,
  ]);
}

/** The padding of passwords in the PDF standard security handler (ISO 32000-1, 7.6.3.3). */
const PDF_PASSWORD_PADDING = Buffer.from('28bf4e5e4e758a4164004e56fffa01082e2e00b6d0683e802f0ca9fe6453697a', 'hex');

/** A password padded or cut to the 32 bytes the PDF standard security handler works with. */
function paddedPdfPassword(password: string): Buffer {
  return Buffer.concat([Buffer.from(password, 'latin1'), PDF_PASSWORD_PADDING]).subarray(0, 32);
}

function md5(...parts: Uint8Array[]): Buffer {
  const hash = createHash('md5');
  for (const part of parts) hash.update(part);
  return hash.digest();
}

/** RC4 of `data` with `key` (the cipher of the PDF standard security handler, revision 2). */
function rc4(key: Uint8Array, data: Uint8Array): Buffer {
  const state = Uint8Array.from({ length: 256 }, (_, index) => index);
  const at = (index: number): number => state[index & 0xff] ?? 0;
  const swap = (a: number, b: number): void => {
    const kept = at(a);
    state[a] = at(b);
    state[b] = kept;
  };
  let j = 0;
  for (let i = 0; i < 256; i += 1) {
    j = (j + at(i) + (key[i % key.length] ?? 0)) & 0xff;
    swap(i, j);
  }
  const out = Buffer.alloc(data.length);
  let i = 0;
  j = 0;
  for (let index = 0; index < data.length; index += 1) {
    i = (i + 1) & 0xff;
    j = (j + at(i)) & 0xff;
    swap(i, j);
    out[index] = (data[index] ?? 0) ^ at(at(i) + at(j));
  }
  return out;
}

/** The user password of {@link passwordProtectedPdf}: a test value, not a secret. */
const PDF_USER_PASSWORD = 'e2e-pdf-user';

/**
 * A one-page PDF protected by a user password (the standard security handler of ISO 32000-1, 7.6.3,
 * revision 2: RC4 with a 40-bit key), with its page text encrypted. PDFium opens it only with that
 * password, so the upload check refuses it (`pdf_encrypted`); a PDF with an owner password only would
 * be accepted.
 */
export function passwordProtectedPdf(): Buffer {
  const permissions = -4; // everything allowed
  const fileId = md5(Buffer.from('Verdictum end-to-end password-protected PDF', 'utf8'));
  const userPassword = paddedPdfPassword(PDF_USER_PASSWORD);
  // Algorithm 3: the /O entry, from the owner password (another one).
  const ownerKey = md5(paddedPdfPassword(`${PDF_USER_PASSWORD}-owner`)).subarray(0, 5);
  const owner = rc4(ownerKey, userPassword);
  // Algorithm 2: the 40-bit file key, from the user password.
  const permissionBytes = Buffer.alloc(4);
  permissionBytes.writeInt32LE(permissions);
  const fileKey = md5(userPassword, owner, permissionBytes, fileId).subarray(0, 5);
  // Algorithm 4: the /U entry, which a reader checks a password against.
  const user = rc4(fileKey, PDF_PASSWORD_PADDING);
  // Algorithm 1: the key of object 4 (generation 0) encrypts its content stream.
  const objectKey = md5(fileKey, Buffer.from([4, 0, 0, 0, 0])).subarray(0, fileKey.length + 5);
  const text = 'BT /F1 18 Tf 72 760 Td (Password-protected test document) Tj ET';
  const content = rc4(objectKey, Buffer.from(text, 'latin1'));
  const hex = (bytes: Uint8Array): string => Buffer.from(bytes).toString('hex');
  return pdfFile(
    [
      '<</Type/Catalog/Pages 2 0 R>>',
      '<</Type/Pages/Kids[3 0 R]/Count 1>>',
      '<</Type/Page/Parent 2 0 R/MediaBox[0 0 595 842]/Resources<</Font<</F1 5 0 R>>>>/Contents 4 0 R>>',
      Buffer.concat([
        Buffer.from(`<</Length ${content.length}>>\nstream\n`, 'latin1'),
        content,
        Buffer.from('\nendstream', 'latin1'),
      ]),
      '<</Type/Font/Subtype/Type1/BaseFont/Helvetica>>',
      `<</Filter/Standard/V 1/R 2/Length 40/O<${hex(owner)}>/U<${hex(user)}>/P ${permissions}>>`,
    ],
    `/Encrypt 6 0 R/ID[<${hex(fileId)}><${hex(fileId)}>]`,
  );
}

// ---------------------------------------------------------------------------------------------
// Why the server refused a request
// ---------------------------------------------------------------------------------------------

/** `error.code` and `error.details` of an API error answer (`details` is `null` without any). */
export interface Refusal {
  code: string;
  details: Record<string, unknown> | null;
}

function refusalOf(body: unknown): Refusal | null {
  const error = typeof body === 'object' && body !== null ? (body as { error?: unknown }).error : null;
  if (typeof error !== 'object' || error === null) return null;
  const { code, details } = error as { code?: unknown; details?: unknown };
  if (typeof code !== 'string') return null;
  return { code, details: typeof details === 'object' && details !== null ? (details as Record<string, unknown>) : null };
}

/**
 * Collects the error answers (`4xx`, `5xx`) to the `method path` requests that `page` sends from now
 * on, e.g. why the server refused each file of an upload; `read()` returns those received so far,
 * once their bodies are read.
 */
export function recordRefusals(page: Page, method: HttpMethod, path: string): { read: () => Promise<Refusal[]> } {
  const reads: Promise<Refusal | null>[] = [];
  page.on('response', (response: Response) => {
    if (response.status() < 400 || !answers(response, method, path)) return;
    reads.push(response.json().then(refusalOf, () => null));
  });
  return {
    read: async () => (await Promise.all(reads)).filter((refusal): refusal is Refusal => refusal !== null),
  };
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

