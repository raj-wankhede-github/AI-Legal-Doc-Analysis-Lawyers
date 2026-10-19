/**
 * The demo seed contract the screenshot spec relies on (all names are fictional; see
 * `samples/manifest.json`) and id lookups for it.
 *
 * Lookups are read-only `GET /api/...` calls made with `fetch` inside the signed-in page, so they
 * use the browser's own session exactly like the app does; nothing is written through the API.
 */
import type { Page } from '@playwright/test';

/** Sample case: `samples/manifest.json` → `case.suggested_reference_no` / `case.title`. */
export const SAMPLE_CASE_REFERENCE = 'KT/2026/0412';
export const SAMPLE_CASE_TITLE = /^Építő-Mester Kft\. kontra Lakóház Beruházó Zrt\./;

/** Sample documents (`manifest.upload_order`). */
export const CONTRACT_FILE = '01_vallalkozasi_szerzodes.pdf';
export const INVOICE_FILE = '03_vegszamla_szkennelt.pdf';

/** Term searched in the documents tab (the contract's delay-penalty clauses). */
export const SEARCH_TERM = 'kötbér';

/** Lawyer guidance given to the "issues" analysis step by the seed. */
export const ISSUES_GUIDANCE = /kötbért és a beszámítást/;

/** Users of the demo firm: admin, two lawyers (one with MFA on), assistant. */
export const DEMO_USER_COUNT = 4;

/** The lawyer who uploaded, analysed, asked and drafted on the sample case (audit actor filter). */
export const SEED_ACTOR = 'Dr. Szabó Péter';

/** Draft that has versions v1 (AI) → v2 (AI revision) → v3 (manual edit). */
export const REVISED_DRAFT = /keresetlevél/i;

const UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;

interface CaseRow {
  id: string;
  title: string;
  reference_no: string | null;
  my_role: string | null;
}

export interface DocumentRow {
  id: string;
  filename: string;
  status: string;
  ocr_used: boolean;
}

interface DraftRow {
  id: string;
  title: string;
  template: { name: string };
  current_version_no: number;
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === 'object' && value !== null && !Array.isArray(value);
}

function assertId(value: unknown, what: string): string {
  if (typeof value !== 'string' || !UUID.test(value)) throw new Error(`Unexpected ${what} id: ${String(value)}`);
  return value;
}

/** Read-only API call through the page's session (same origin, cookies sent by the browser). */
async function apiGet(page: Page, path: string): Promise<unknown> {
  if (!/^\/api\/[A-Za-z0-9/_.%?=&-]+$/.test(path)) throw new Error(`Refusing unexpected API path: ${path}`);
  const result = await page.evaluate(async (url: string) => {
    const response = await fetch(url, { credentials: 'same-origin', headers: { Accept: 'application/json' } });
    return { status: response.status, body: response.ok ? ((await response.json()) as unknown) : null };
  }, path);
  if (result.status !== 200) throw new Error(`GET ${path} failed with HTTP ${result.status}`);
  return result.body;
}

/** Id of the sample case (the screenshot user must be a member). */
export async function sampleCaseId(page: Page): Promise<string> {
  const body = await apiGet(page, `/api/cases?q=${encodeURIComponent(SAMPLE_CASE_REFERENCE)}&limit=50`);
  const items = isRecord(body) && Array.isArray(body['items']) ? (body['items'] as CaseRow[]) : [];
  const match =
    items.find((item) => item.reference_no === SAMPLE_CASE_REFERENCE) ??
    items.find((item) => SAMPLE_CASE_TITLE.test(item.title));
  if (!match) throw new Error(`Sample case ${SAMPLE_CASE_REFERENCE} not found: run the demo seed first`);
  if (match.my_role === null) throw new Error('The screenshot user is not a member of the sample case');
  return assertId(match.id, 'case');
}

export async function caseDocuments(page: Page, caseId: string): Promise<DocumentRow[]> {
  const body = await apiGet(page, `/api/cases/${assertId(caseId, 'case')}/documents`);
  return Array.isArray(body) ? (body as DocumentRow[]) : [];
}

/** The draft with the version history (Keresetlevél v1–v3); falls back to the most revised one. */
export async function revisedDraftId(page: Page, caseId: string): Promise<string> {
  const body = await apiGet(page, `/api/cases/${assertId(caseId, 'case')}/drafts`);
  const drafts = (Array.isArray(body) ? body : []) as DraftRow[];
  const byVersions = [...drafts].sort((a, b) => b.current_version_no - a.current_version_no);
  const match =
    byVersions.find((draft) => REVISED_DRAFT.test(draft.title) || REVISED_DRAFT.test(draft.template.name)) ??
    byVersions[0];
  if (!match) throw new Error('The sample case has no drafts: run the demo seed first');
  return assertId(match.id, 'draft');
}

export const casePath = (caseId: string, tab?: string): string =>
  tab ? `/cases/${assertId(caseId, 'case')}/${tab}` : `/cases/${assertId(caseId, 'case')}`;

export const documentPath = (caseId: string, documentId: string): string =>
  `${casePath(caseId)}/documents/${assertId(documentId, 'document')}`;

export const draftPath = (caseId: string, draftId: string): string =>
  `${casePath(caseId)}/drafts/${assertId(draftId, 'draft')}`;

export { assertId };
