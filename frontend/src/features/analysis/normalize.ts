/**
 * Defensive parsing of analysis API responses.
 *
 * The verified AI output is untrusted JSON: every string is rendered as a React text node, every
 * enum value is checked against an allow-list (they become i18n keys and colour lookups), and
 * malformed shapes degrade to empty values so a single bad item can never break the page.
 * Nothing is silently dropped except entries that are not objects at all.
 */
import {
  ANALYSIS_STATUSES,
  ANALYSIS_STEPS,
  DATE_PRECISIONS,
  EVIDENCE_STATUSES,
  POSITION_STRENGTHS,
  PRIORITIES,
  type AnalysisContextInfo,
  type AnalysisResult,
  type AnalysisRun,
  type AnalysisRunSummary,
  type AnalysisStep,
  type AnalysisUsage,
  type Amount,
  type Claim,
  type Contradiction,
  type DocumentOverview,
  type EvidenceItem,
  type EvidenceResult,
  type FactsResult,
  type Issue,
  type IssuesResult,
  type MissingEvidence,
  type Party,
  type Point,
  type Sourced,
  type TimelineEvent,
} from '../../api/analysis';
import type { ReviewSummary, Support, UserRef, VerifiedSource } from '../../api/types';

// ---------------------------------------------------------------------------------------------
// Primitives (also used by the Q&A normaliser)
// ---------------------------------------------------------------------------------------------

export type JsonRecord = Record<string, unknown>;

export function asRecord(value: unknown): JsonRecord | null {
  return value !== null && typeof value === 'object' && !Array.isArray(value) ? (value as JsonRecord) : null;
}

/** Strings pass through; finite numbers are stringified; anything else becomes `fallback`. */
export function asString(value: unknown, fallback = ''): string {
  if (typeof value === 'string') return value;
  if (typeof value === 'number' && Number.isFinite(value)) return String(value);
  return fallback;
}

export function asNullableString(value: unknown): string | null {
  return typeof value === 'string' ? value : null;
}

/** Non-empty string identifier, else null. */
export function asId(value: unknown): string | null {
  return typeof value === 'string' && value.trim() !== '' ? value : null;
}

export function asArray(value: unknown): unknown[] {
  return Array.isArray(value) ? value : [];
}

/** Records of an array (non-object entries are skipped). */
export function asRecords(value: unknown): JsonRecord[] {
  return asArray(value)
    .map(asRecord)
    .filter((item): item is JsonRecord => item !== null);
}

/** Non-blank strings of an array. */
export function asStringList(value: unknown): string[] {
  return asArray(value)
    .map((item) => asString(item))
    .filter((item) => item.trim() !== '');
}

export function asEnum<T extends string>(value: unknown, allowed: readonly T[], fallback: T): T {
  return typeof value === 'string' && (allowed as readonly string[]).includes(value) ? (value as T) : fallback;
}

/** Non-negative integer counter (tokens, passages); anything else is 0. */
export function asCount(value: unknown): number {
  return typeof value === 'number' && Number.isFinite(value) && value >= 0 ? Math.floor(value) : 0;
}

export function asPositiveInt(value: unknown): number | null {
  return typeof value === 'number' && Number.isInteger(value) && value > 0 ? value : null;
}

export function asUserRef(value: unknown): UserRef | null {
  const record = asRecord(value);
  if (!record) return null;
  const id = asId(record['id']);
  if (!id) return null;
  return { id, full_name: asString(record['full_name']), email: asString(record['email']) };
}

/** Plain decimal (string or number) as sent for USD costs; anything else is null. */
export function asDecimal(value: unknown): string | number | null {
  if (typeof value === 'number') return Number.isFinite(value) ? value : null;
  if (typeof value === 'string' && /^-?\d{1,12}(\.\d{1,12})?$/.test(value.trim())) return value.trim();
  return null;
}

/** List responses may be a bare array (spec) or a paginated `{items, total}` envelope. */
export function asListPayload(value: unknown): unknown[] {
  if (Array.isArray(value)) return value;
  return asArray(asRecord(value)?.['items']);
}

// ---------------------------------------------------------------------------------------------
// Sources and grounding
// ---------------------------------------------------------------------------------------------

const SUPPORTS: readonly Support[] = ['supported', 'unverified', 'no_source'];

export function parseSource(record: JsonRecord): VerifiedSource {
  const score = record['score'];
  return {
    ref: asString(record['ref']),
    quote: asString(record['quote']),
    verified: record['verified'] === true,
    score: typeof score === 'number' && Number.isFinite(score) ? Math.min(100, Math.max(0, score)) : 0,
    chunk_id: asId(record['chunk_id']),
    document_id: asId(record['document_id']),
    filename: asNullableString(record['filename']),
    page_no: asPositiveInt(record['page_no']),
    label: asNullableString(record['label']),
  };
}

/** Support derived exactly like the server's `support_of`. */
export function deriveSupport(sources: readonly VerifiedSource[]): Support {
  if (sources.some((source) => source.verified)) return 'supported';
  return sources.length > 0 ? 'unverified' : 'no_source';
}

function parseSourced(record: JsonRecord): Sourced {
  const sources = asRecords(record['sources']).map(parseSource);
  return { sources, support: asEnum(record['support'], SUPPORTS, deriveSupport(sources)) };
}

export function computeReview(items: readonly Sourced[]): ReviewSummary {
  const review: ReviewSummary = { items_total: items.length, supported: 0, unverified: 0, no_source: 0 };
  for (const item of items) review[item.support] += 1;
  return review;
}

/** Server-side review counters when well-formed, otherwise counted from the rendered items. */
function parseReview(value: unknown, items: readonly Sourced[]): ReviewSummary {
  const record = asRecord(value);
  const fields = ['items_total', 'supported', 'unverified', 'no_source'] as const;
  if (record && fields.every((field) => typeof record[field] === 'number' && Number.isFinite(record[field]))) {
    return {
      items_total: asCount(record['items_total']),
      supported: asCount(record['supported']),
      unverified: asCount(record['unverified']),
      no_source: asCount(record['no_source']),
    };
  }
  return computeReview(items);
}

// ---------------------------------------------------------------------------------------------
// Results
// ---------------------------------------------------------------------------------------------

function parseFacts(record: JsonRecord): FactsResult {
  const parties: Party[] = asRecords(record['parties']).map((item) => ({
    name: asString(item['name']),
    role: asString(item['role']),
    details: asString(item['details']),
    ...parseSourced(item),
  }));
  const timeline: TimelineEvent[] = asRecords(record['timeline']).map((item) => ({
    date: asString(item['date']).trim(),
    date_precision: asEnum(item['date_precision'], DATE_PRECISIONS, 'unknown'),
    description: asString(item['description']),
    ...parseSourced(item),
  }));
  const amounts: Amount[] = asRecords(record['amounts']).map((item) => ({
    amount: asString(item['amount']),
    currency: asString(item['currency']),
    description: asString(item['description']),
    ...parseSourced(item),
  }));
  const claims: Claim[] = asRecords(record['claims']).map((item) => ({
    description: asString(item['description']),
    claimant: asString(item['claimant']),
    ...parseSourced(item),
  }));
  const documents: DocumentOverview[] = asRecords(record['documents']).map((item) => ({
    document_ref: asString(item['document_ref']),
    doc_type: asString(item['doc_type']),
    summary: asString(item['summary']),
  }));
  return {
    case_summary: asString(record['case_summary']),
    parties,
    timeline,
    amounts,
    claims,
    documents,
    open_questions: asStringList(record['open_questions']),
    review: parseReview(record['review'], [...parties, ...timeline, ...amounts, ...claims]),
  };
}

function parsePoints(value: unknown): Point[] {
  return asRecords(value).map((item) => ({ text: asString(item['text']), ...parseSourced(item) }));
}

function parseIssues(record: JsonRecord): IssuesResult {
  const issues: Issue[] = asRecords(record['issues']).map((item) => ({
    title: asString(item['title']),
    description: asString(item['description']),
    legal_basis: asStringList(item['legal_basis']),
    position_strength: asEnum(item['position_strength'], POSITION_STRENGTHS, 'unclear'),
    supporting_points: parsePoints(item['supporting_points']),
    counter_arguments: parsePoints(item['counter_arguments']),
    evidence_needed: asStringList(item['evidence_needed']),
  }));
  const points = issues.flatMap((issue) => [...issue.supporting_points, ...issue.counter_arguments]);
  return {
    overall_assessment: asString(record['overall_assessment']),
    issues,
    review: parseReview(record['review'], points),
  };
}

function parseEvidence(record: JsonRecord): EvidenceResult {
  const items: EvidenceItem[] = asRecords(record['items']).map((item) => ({
    claim: asString(item['claim']),
    // Unknown statuses are shown as the most cautious value.
    status: asEnum(item['status'], EVIDENCE_STATUSES, 'unsupported'),
    gap: asString(item['gap']),
    recommended_evidence: asString(item['recommended_evidence']),
    ...parseSourced(item),
  }));
  const missing_evidence: MissingEvidence[] = asRecords(record['missing_evidence']).map((item) => ({
    description: asString(item['description']),
    why_needed: asString(item['why_needed']),
    priority: asEnum(item['priority'], PRIORITIES, 'medium'),
  }));
  const contradictions: Contradiction[] = asRecords(record['contradictions']).map((item) => ({
    description: asString(item['description']),
    ...parseSourced(item),
  }));
  return {
    items,
    missing_evidence,
    contradictions,
    review: parseReview(record['review'], [...items, ...contradictions]),
  };
}

/** Parses a run's raw `result` for its step; `null` when there is no usable result object. */
export function parseAnalysisResult(step: AnalysisStep, raw: unknown): AnalysisResult | null {
  const record = asRecord(raw);
  if (!record) return null;
  switch (step) {
    case 'facts':
      return { step, data: parseFacts(record) };
    case 'issues':
      return { step, data: parseIssues(record) };
    case 'evidence':
      return { step, data: parseEvidence(record) };
  }
}

// ---------------------------------------------------------------------------------------------
// Runs
// ---------------------------------------------------------------------------------------------

const ERROR_CODE_PATTERN = /^[a-z][a-z0-9_]{0,63}$/;

/** Machine-readable error code, or null when absent/malformed (never used as a raw i18n key). */
export function asErrorCode(value: unknown): string | null {
  return typeof value === 'string' && ERROR_CODE_PATTERN.test(value) ? value : null;
}

export function normalizeRunSummary(value: unknown): AnalysisRunSummary | null {
  const record = asRecord(value);
  if (!record) return null;
  const id = asId(record['id']);
  const step = typeof record['step'] === 'string' ? record['step'] : '';
  if (!id || !(ANALYSIS_STEPS as readonly string[]).includes(step)) return null;
  return {
    id,
    step: step as AnalysisStep,
    // An unknown status must not keep the UI polling forever.
    status: asEnum(record['status'], ANALYSIS_STATUSES, 'failed'),
    created_at: asString(record['created_at']),
    completed_at: asNullableString(record['completed_at']),
    created_by: asUserRef(record['created_by']),
    error_code: asErrorCode(record['error_code']),
  };
}

/** Milliseconds since the epoch of an ISO timestamp; 0 when unparsable. */
export function timestampOf(value: string | null | undefined): number {
  if (!value) return 0;
  const time = Date.parse(value);
  return Number.isNaN(time) ? 0 : time;
}

/** Run list, newest first (the API already orders it; the stable re-sort is cheap and safe). */
export function normalizeRunList(value: unknown): AnalysisRunSummary[] {
  return asListPayload(value)
    .map(normalizeRunSummary)
    .filter((run): run is AnalysisRunSummary => run !== null)
    .sort((a, b) => timestampOf(b.created_at) - timestampOf(a.created_at));
}

export function parseContextInfo(value: unknown): AnalysisContextInfo | null {
  const record = asRecord(value);
  if (!record) return null;
  return {
    included_passages: asCount(record['included_passages']),
    total_passages: asCount(record['total_passages']),
    truncated: record['truncated'] === true,
    estimated_tokens: asCount(record['estimated_tokens']),
    excluded_duplicates: asCount(record['excluded_duplicates']),
  };
}

function parseUsage(value: unknown): AnalysisUsage | null {
  const record = asRecord(value);
  if (!record) return null;
  return {
    input_tokens: asCount(record['input_tokens']),
    output_tokens: asCount(record['output_tokens']),
    cost_usd: asDecimal(record['cost_usd']),
  };
}

export function normalizeRun(value: unknown): AnalysisRun {
  const summary = normalizeRunSummary(value);
  const record = asRecord(value);
  if (!summary || !record) throw new Error('Malformed analysis run response');
  return {
    ...summary,
    case_id: asString(record['case_id']),
    instructions: asNullableString(record['instructions']),
    result: record['result'] ?? null,
    context_info: parseContextInfo(record['context_info']),
    model: asNullableString(record['model']),
    prompt_version: asNullableString(record['prompt_version']),
    usage: parseUsage(record['usage']),
    error_message: asNullableString(record['error_message']),
  };
}

export function toRunSummary(run: AnalysisRun): AnalysisRunSummary {
  return {
    id: run.id,
    step: run.step,
    status: run.status,
    created_at: run.created_at,
    completed_at: run.completed_at,
    created_by: run.created_by,
    error_code: run.error_code,
  };
}
