/**
 * The demo seed contract the screenshot specs rely on (all names are fictional; see
 * `samples/manifest.json` for the Hungarian firm and `samples/in/manifest.json` plus
 * `samples/source/in/case_facts_in.py` (`DEMO_FIRM`) for the Indian firm) and id lookups for it.
 *
 * Lookups are read-only `GET /api/...` calls made with `fetch` inside the signed-in page, so they
 * use the browser's own session exactly like the app does; nothing is written through the API.
 */
import type { Page } from '@playwright/test';
import type { Firm } from './firm';

/** The screenshot account per demo firm: the firm admin, a member of the firm's sample case. */
export const DEMO_ADMIN_EMAIL: Readonly<Record<Firm, string>> = {
  hu: 'admin@kovacs-tarsai.example',
  in: 'admin@deshpande-advocates.example',
};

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

/**
 * The Indian demo firm ("Deshpande & Associates, Advocates", India legal profile; `FIRM_C` of the
 * seed) and its cheque dishonour case (design section 5). Names are copied from
 * `samples/source/in/case_facts_in.py` and `samples/in/manifest.json`, never re-typed elsewhere.
 */
export const DEMO_IN = {
  firmName: 'Deshpande & Associates, Advocates',
  /** `case.suggested_reference_no` / `case.title` of `samples/in/manifest.json`. */
  caseReference: 'DA/2026/0138',
  caseTitle: /^Mulshi Valley Building Supplies Pvt\. Ltd\. v\. Vikram Kulkarni/,
  /** Upload order 01 to 05: English notice, Hindi receipt, Marathi scan, Marathi reply, English ledger. */
  files: {
    notice: '01_legal_notice_s138_en.pdf',
    receipt: '02_delivery_receipt_hi.docx',
    memo: '03_cheque_return_memo_scanned.pdf',
    reply: '04_reply_notice_mr.docx',
    statement: '05_statement_of_account_en.docx',
  },
  documentCount: 5,
  /** Devanagari search term ("cheque" in Marathi): the reply, and the memo once it was OCR'd. */
  searchTerm: 'धनादेश',
  /**
   * The Marathi reply's fictional-data notice (`NOTICE["mr"]` of `samples/source/in/case_facts_in.py`). It is
   * the reply's last paragraph (¶ 30), so the viewer shows it on block page 3 (¶ 25–30); the copies in the
   * Word header and footer are not extracted.
   */
  replyNotice: { page: 3, text: 'काल्पनिक नमुना दस्तऐवज – Verdictum डेमो' },
  /** The English complaint with versions v1 (AI) → v2 (AI revision) → v3 (manual edit). */
  complaintDraft: /^Complaint u\/s 138 NI Act/,
  /** The Marathi complaint ("फिर्याद – मुळशी व्हॅली विरुद्ध कुलकर्णी"), v1. */
  marathiDraft: /^फिर्याद/,
  /** The advocate who uploaded, analysed, asked and drafted on the sample case. */
  actor: 'Adv. Rohan Patil',
  /** Seeded questions on the sample case (three in English, one in Marathi). */
  questionCount: 4,
} as const;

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
  content_language?: string;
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

/** Reference number and title of a sample case. */
export interface SampleCaseRef {
  reference: string;
  title: RegExp;
}

const HU_SAMPLE_CASE: SampleCaseRef = { reference: SAMPLE_CASE_REFERENCE, title: SAMPLE_CASE_TITLE };

/**
 * Id of a sample case (default: the Hungarian firm's; the screenshot user must be a member).
 * The Indian spec passes `{ reference: DEMO_IN.caseReference, title: DEMO_IN.caseTitle }`.
 */
export async function sampleCaseId(page: Page, sample: SampleCaseRef = HU_SAMPLE_CASE): Promise<string> {
  const body = await apiGet(page, `/api/cases?q=${encodeURIComponent(sample.reference)}&limit=50`);
  const items = isRecord(body) && Array.isArray(body['items']) ? (body['items'] as CaseRow[]) : [];
  const match =
    items.find((item) => item.reference_no === sample.reference) ?? items.find((item) => sample.title.test(item.title));
  if (!match) throw new Error(`Sample case ${sample.reference} not found: run the demo seed first`);
  if (match.my_role === null) throw new Error('The screenshot user is not a member of the sample case');
  return assertId(match.id, 'case');
}

export async function caseDocuments(page: Page, caseId: string): Promise<DocumentRow[]> {
  const body = await apiGet(page, `/api/cases/${assertId(caseId, 'case')}/documents`);
  return Array.isArray(body) ? (body as DocumentRow[]) : [];
}

/**
 * The draft whose title (or template name) matches `pattern`, preferring the most revised one;
 * falls back to the most revised draft of the case. Default: the Hungarian Keresetlevél (v1–v3).
 */
export async function revisedDraftId(page: Page, caseId: string, pattern: RegExp = REVISED_DRAFT): Promise<string> {
  const body = await apiGet(page, `/api/cases/${assertId(caseId, 'case')}/drafts`);
  const drafts = (Array.isArray(body) ? body : []) as DraftRow[];
  const byVersions = [...drafts].sort((a, b) => b.current_version_no - a.current_version_no);
  const match =
    byVersions.find((draft) => pattern.test(draft.title) || pattern.test(draft.template.name)) ?? byVersions[0];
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
