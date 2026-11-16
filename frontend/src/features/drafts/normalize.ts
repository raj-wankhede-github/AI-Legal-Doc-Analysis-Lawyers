/**
 * Defensive parsing of draft API responses (spec §5 "Drafts", content spec §8).
 *
 * Draft content is AI output: every string is rendered as a React text node, every enum value is
 * checked against an allow-list (they become i18n keys, colours and review flags) and malformed
 * shapes degrade to empty values so a single bad paragraph can never break the editor. Grounding
 * defaults are conservative: a paragraph whose `support` is missing or unknown is derived from
 * its sources exactly like the server's `support_of`, so it is flagged rather than trusted.
 */
import type {
  DraftContent,
  DraftContextInfo,
  DraftDetail,
  DraftGenerationInfo,
  DraftParagraph,
  DraftReview,
  DraftSection,
  DraftStatus,
  DraftSummary,
  DraftVersion,
  DraftVersionInfo,
  GenerationMode,
  GenerationState,
  VersionSource,
} from '../../api/drafts';
import type { SectionKind } from '../../api/templates';
import { isContentLanguage, type Support, type UserRef, type VerifiedSource } from '../../api/types';

type JsonRecord = Record<string, unknown>;

export const DRAFT_STATUSES: readonly DraftStatus[] = ['draft', 'in_review', 'final'];
export const GENERATION_STATES: readonly GenerationState[] = ['idle', 'running', 'failed'];
export const GENERATION_MODES: readonly GenerationMode[] = ['standard', 'batch'];
export const VERSION_SOURCES: readonly VersionSource[] = ['ai_generate', 'ai_revise', 'manual_edit'];
const SECTION_KINDS: readonly SectionKind[] = ['ai', 'fixed'];
const SUPPORTS: readonly Support[] = ['supported', 'unverified', 'no_source'];
const ERROR_CODE_PATTERN = /^[a-z][a-z0-9_]{0,63}$/;

// ---------------------------------------------------------------------------------------------
// Primitives
// ---------------------------------------------------------------------------------------------

function asRecord(value: unknown): JsonRecord | null {
  return value !== null && typeof value === 'object' && !Array.isArray(value) ? (value as JsonRecord) : null;
}

function asString(value: unknown): string {
  return typeof value === 'string' ? value : '';
}

function asNullableString(value: unknown): string | null {
  return typeof value === 'string' ? value : null;
}

function asId(value: unknown): string | null {
  return typeof value === 'string' && value.trim() !== '' ? value : null;
}

function asRecords(value: unknown): JsonRecord[] {
  return (Array.isArray(value) ? value : []).map(asRecord).filter((item): item is JsonRecord => item !== null);
}

function asStringList(value: unknown): string[] {
  return (Array.isArray(value) ? value : []).filter(
    (item): item is string => typeof item === 'string' && item.trim() !== '',
  );
}

function asEnum<T extends string>(value: unknown, allowed: readonly T[], fallback: T): T {
  return typeof value === 'string' && (allowed as readonly string[]).includes(value) ? (value as T) : fallback;
}

function asCount(value: unknown): number {
  return typeof value === 'number' && Number.isFinite(value) && value >= 0 ? Math.floor(value) : 0;
}

function asPositiveInt(value: unknown): number | null {
  return typeof value === 'number' && Number.isInteger(value) && value > 0 ? value : null;
}

function asUserRef(value: unknown): UserRef | null {
  const record = asRecord(value);
  const id = record ? asId(record['id']) : null;
  if (!record || !id) return null;
  return { id, full_name: asString(record['full_name']), email: asString(record['email']) };
}

/** Machine-readable error code (snake_case) or null; malformed codes become `unknown`. */
export function asErrorCode(value: unknown): string | null {
  if (value === null || value === undefined || value === '') return null;
  return typeof value === 'string' && ERROR_CODE_PATTERN.test(value) ? value : 'unknown';
}

// ---------------------------------------------------------------------------------------------
// Content
// ---------------------------------------------------------------------------------------------

function parseSource(record: JsonRecord): VerifiedSource {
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

function parseParagraph(record: JsonRecord): DraftParagraph {
  const sources = asRecords(record['sources']).map(parseSource);
  return {
    id: asString(record['id']),
    text: asString(record['text']),
    sources,
    support: asEnum(record['support'], SUPPORTS, deriveSupport(sources)),
    needs_review: record['needs_review'] === true,
    review_note: asNullableString(record['review_note']),
    edited: record['edited'] === true,
  };
}

function parseSection(record: JsonRecord): DraftSection {
  return {
    key: asString(record['key']),
    title: asString(record['title']),
    kind: asEnum(record['kind'], SECTION_KINDS, 'ai'),
    paragraphs: asRecords(record['paragraphs']).map(parseParagraph),
    missing_information: asStringList(record['missing_information']),
  };
}

/** True when the UI flags the paragraph (spec §8; fixed paragraphs only via `needs_review`). */
export function isParagraphFlagged(kind: SectionKind, paragraph: DraftParagraph): boolean {
  return paragraph.needs_review || (kind !== 'fixed' && paragraph.support !== 'supported');
}

/** Review counters computed from the sections (same rules as the server's `compute_review`). */
export function computeDraftReview(sections: readonly DraftSection[]): DraftReview {
  const review: DraftReview = {
    paragraphs_total: 0,
    supported: 0,
    unverified: 0,
    no_source: 0,
    fixed: 0,
    needs_review: 0,
    flagged: 0,
  };
  for (const section of sections) {
    for (const paragraph of section.paragraphs) {
      review.paragraphs_total += 1;
      if (paragraph.needs_review) review.needs_review += 1;
      if (isParagraphFlagged(section.kind, paragraph)) review.flagged += 1;
      if (section.kind === 'fixed') review.fixed += 1;
      else review[paragraph.support] += 1;
    }
  }
  return review;
}

function parseContext(value: unknown): DraftContextInfo | null {
  const record = asRecord(value);
  if (!record) return null;
  return {
    included_passages: asCount(record['included_passages']),
    total_passages: asCount(record['total_passages']),
    truncated: record['truncated'] === true,
    excluded_duplicates: asCount(record['excluded_duplicates']),
  };
}

function parseGeneration(value: unknown): DraftGenerationInfo | null {
  const record = asRecord(value);
  if (!record) return null;
  return {
    model: asNullableString(record['model']),
    prompt_version: asNullableString(record['prompt_version']),
    template_version: asPositiveInt(record['template_version']),
    output_language: isContentLanguage(record['output_language']) ? record['output_language'] : null,
  };
}

/**
 * Parses version content. Review counters are always recomputed from the rendered sections so
 * the summary panel can never disagree with the flags shown next to the paragraphs.
 */
export function parseDraftContent(value: unknown): DraftContent {
  const record = asRecord(value) ?? {};
  const sections = asRecords(record['sections']).map(parseSection);
  return {
    sections,
    missing_information: asStringList(record['missing_information']),
    review: computeDraftReview(sections),
    context: parseContext(record['context']),
    generation: parseGeneration(record['generation']),
  };
}

// ---------------------------------------------------------------------------------------------
// Drafts and versions
// ---------------------------------------------------------------------------------------------

export function normalizeDraftSummary(value: unknown): DraftSummary | null {
  const record = asRecord(value);
  const id = record ? asId(record['id']) : null;
  if (!record || !id) return null;
  const template = asRecord(record['template']);
  const progress = asRecord(record['generation_progress']);
  const total = asCount(progress?.['total']);
  const currentVersion = record['current_version_no'];
  return {
    id,
    case_id: asString(record['case_id']),
    title: asString(record['title']),
    template: { id: asString(template?.['id']), name: asString(template?.['name']) },
    status: asEnum(record['status'], DRAFT_STATUSES, 'draft'),
    current_version_no:
      typeof currentVersion === 'number' && Number.isInteger(currentVersion) && currentVersion > 0
        ? currentVersion
        : 0,
    generation_state: asEnum(record['generation_state'], GENERATION_STATES, 'idle'),
    generation_progress: { done: Math.min(asCount(progress?.['done']), total), total },
    generation_error_code: asErrorCode(record['generation_error_code']),
    generation_mode: asEnum(record['generation_mode'], GENERATION_MODES, 'standard'),
    created_at: asString(record['created_at']),
    updated_at: asString(record['updated_at']),
  };
}

function normalizeVersionInfo(value: unknown): DraftVersionInfo | null {
  const record = asRecord(value);
  const versionNo = record ? asPositiveInt(record['version_no']) : null;
  if (!record || versionNo === null) return null;
  return {
    version_no: versionNo,
    source: asEnum(record['source'], VERSION_SOURCES, 'manual_edit'),
    feedback: asNullableString(record['feedback']),
    created_at: asString(record['created_at']),
    created_by: asUserRef(record['created_by']),
  };
}

export function normalizeDraftVersion(value: unknown): DraftVersion | null {
  const info = normalizeVersionInfo(value);
  if (!info) return null;
  return { ...info, content: parseDraftContent(asRecord(value)?.['content']) };
}

export function normalizeDraftDetail(value: unknown): DraftDetail | null {
  const summary = normalizeDraftSummary(value);
  if (!summary) return null;
  const record = asRecord(value) ?? {};
  const seen = new Set<number>();
  const versions = (Array.isArray(record['versions']) ? record['versions'] : [])
    .map(normalizeVersionInfo)
    .filter((item): item is DraftVersionInfo => {
      if (!item || seen.has(item.version_no)) return false;
      seen.add(item.version_no);
      return true;
    })
    .sort((a, b) => b.version_no - a.version_no);
  return { ...summary, versions, current: normalizeDraftVersion(record['current']) };
}

export function normalizeDraftList(value: unknown): DraftSummary[] {
  const items = Array.isArray(value) ? value : (asRecord(value)?.['items'] ?? []);
  return (Array.isArray(items) ? items : [])
    .map(normalizeDraftSummary)
    .filter((item): item is DraftSummary => item !== null);
}

function orThrow<T>(value: T | null, what: string): T {
  if (value === null) throw new Error(`Malformed ${what} response`);
  return value;
}

export const normalizeDraftSummaryOrThrow = (value: unknown): DraftSummary =>
  orThrow(normalizeDraftSummary(value), 'draft');
export const normalizeDraftDetailOrThrow = (value: unknown): DraftDetail =>
  orThrow(normalizeDraftDetail(value), 'draft');
export const normalizeDraftVersionOrThrow = (value: unknown): DraftVersion =>
  orThrow(normalizeDraftVersion(value), 'draft version');
