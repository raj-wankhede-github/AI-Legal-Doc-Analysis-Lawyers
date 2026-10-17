/**
 * Pure helpers of the drafting UI: review flags, `[[HIÁNYZÓ: …]]` marker splitting, the manual
 * edit payload and the word-level version diff. Everything here returns plain data that React
 * renders as text nodes — no HTML is ever produced from draft text.
 */
import { diffWordsWithSpace } from 'diff';
import type {
  CreateVersionRequest,
  DraftContent,
  DraftParagraph,
  DraftSection,
  ParagraphEdit,
  VersionSource,
} from '../../api/drafts';
import { MAX_PARAGRAPH_TEXT } from '../../api/drafts';
import type { SectionKind } from '../../api/templates';

// ---------------------------------------------------------------------------------------------
// Paths
// ---------------------------------------------------------------------------------------------

/** In-app path of the draft editor (segments percent-encoded). */
export function draftEditorPath(caseId: string, draftId: string, versionNo?: number | null): string {
  const base = `/cases/${encodeURIComponent(caseId)}/drafts/${encodeURIComponent(draftId)}`;
  return versionNo ? `${base}?v=${encodeURIComponent(String(versionNo))}` : base;
}

/** In-app path of the drafts tab of a case. */
export function caseDraftsPath(caseId: string): string {
  return `/cases/${encodeURIComponent(caseId)}/drafts`;
}

/** Parses the `?v=` version parameter: a positive integer, else null. */
export function parseVersionParam(raw: string | null): number | null {
  if (!raw || !/^[1-9]\d{0,6}$/.test(raw)) return null;
  return Number(raw);
}

// ---------------------------------------------------------------------------------------------
// Review flags
// ---------------------------------------------------------------------------------------------

/**
 * Visual flag of a paragraph (spec §8):
 * - `no_source` (red): an AI paragraph without any source;
 * - `review` (amber): `needs_review`, or an AI paragraph whose quotes could not be verified;
 * - `none`: supported AI paragraphs and fixed template text (no source is expected there).
 */
export type ParagraphFlag = 'none' | 'review' | 'no_source';

export function paragraphFlag(kind: SectionKind, paragraph: Pick<DraftParagraph, 'support' | 'needs_review'>): ParagraphFlag {
  if (kind === 'ai' && paragraph.support === 'no_source') return 'no_source';
  if (paragraph.needs_review) return 'review';
  if (kind === 'ai' && paragraph.support === 'unverified') return 'review';
  return 'none';
}

/** DOM id of a rendered paragraph (index based: independent of server-provided ids). */
export function paragraphDomId(sectionIndex: number, paragraphIndex: number): string {
  return `draft-paragraph-${sectionIndex}-${paragraphIndex}`;
}

/** DOM ids of the flagged paragraphs, in document order. */
export function flaggedParagraphDomIds(sections: readonly DraftSection[]): string[] {
  const ids: string[] = [];
  sections.forEach((section, sectionIndex) => {
    section.paragraphs.forEach((paragraph, paragraphIndex) => {
      if (paragraphFlag(section.kind, paragraph) !== 'none') ids.push(paragraphDomId(sectionIndex, paragraphIndex));
    });
  });
  return ids;
}

/** AI sections (the only ones an AI revision can target). */
export function aiSections(content: DraftContent | null | undefined): DraftSection[] {
  return (content?.sections ?? []).filter((section) => section.kind === 'ai' && section.key !== '');
}

// ---------------------------------------------------------------------------------------------
// [[HIÁNYZÓ: …]] markers
// ---------------------------------------------------------------------------------------------

/** Same pattern as the backend's `MISSING_MARKER_RE` (case-insensitive, Unicode). */
const MISSING_MARKER_SOURCE = String.raw`\[\[\s*hiányzó\s*:([^\]]*)\]\]`;

export interface MarkedSegment {
  text: string;
  /** True for a `[[HIÁNYZÓ: …]]` marker. */
  missing: boolean;
}

/** Splits text into plain and marker segments (rendered as React text, never as HTML). */
export function splitMissingMarkers(text: string): MarkedSegment[] {
  const segments: MarkedSegment[] = [];
  const pattern = new RegExp(MISSING_MARKER_SOURCE, 'giu');
  let last = 0;
  for (const match of text.matchAll(pattern)) {
    const start = match.index;
    if (start > last) segments.push({ text: text.slice(last, start), missing: false });
    segments.push({ text: match[0], missing: true });
    last = start + match[0].length;
  }
  if (last < text.length) segments.push({ text: text.slice(last), missing: false });
  return segments;
}

export function hasMissingMarker(text: string): boolean {
  return new RegExp(MISSING_MARKER_SOURCE, 'iu').test(text);
}

// ---------------------------------------------------------------------------------------------
// Manual edits
// ---------------------------------------------------------------------------------------------

// Control characters except TAB and LF (CR is normalised to LF first) — mirrors `clean_multiline`.
// eslint-disable-next-line no-control-regex
const CONTROL_CHARS = /[\u0000-\u0008\u000b\u000c\u000e-\u001f\u007f]/g;

/** Client-side mirror of the backend's `clean_multiline` (what the server will store). */
export function cleanMultiline(value: string): string {
  return value.replace(/\r\n?/g, '\n').replace(CONTROL_CHARS, '').trim();
}

/** Single-line text as stored by the backend (`clean_line`). */
export function cleanLine(value: string): string {
  // eslint-disable-next-line no-control-regex
  return value.replace(/[\u0000-\u001f\u007f]/g, ' ').trim();
}

export interface ParagraphDraftState {
  text: string;
  /** The lawyer confirmed the flagged paragraph (sends `needs_review: false`). */
  reviewed: boolean;
}

/** Key of a paragraph inside a version (section key + paragraph id). */
export function paragraphKey(sectionKey: string, paragraphId: string): string {
  return `${sectionKey}\u0000${paragraphId}`;
}

export interface EditPlan {
  request: CreateVersionRequest | null;
  changed: number;
  removed: number;
  /** Paragraph keys whose text exceeds {@link MAX_PARAGRAPH_TEXT}. */
  tooLong: string[];
}

/**
 * Builds the `POST /versions` body from the edit state: only paragraphs whose cleaned text differs
 * from the base version, or that were confirmed as reviewed, are sent. Empty text removes the
 * paragraph (backend semantics).
 */
export function buildEditPlan(
  content: DraftContent,
  baseVersionNo: number,
  edits: ReadonlyMap<string, ParagraphDraftState>,
): EditPlan {
  let changed = 0;
  let removed = 0;
  const tooLong: string[] = [];
  const sections: CreateVersionRequest['sections'] = [];
  for (const section of content.sections) {
    const paragraphs: ParagraphEdit[] = [];
    for (const paragraph of section.paragraphs) {
      const key = paragraphKey(section.key, paragraph.id);
      const state = edits.get(key);
      if (!state) continue;
      const text = cleanMultiline(state.text);
      if (text.length > MAX_PARAGRAPH_TEXT) tooLong.push(key);
      const textChanged = text !== paragraph.text;
      const confirm = state.reviewed && paragraph.needs_review && text !== '';
      if (!textChanged && !confirm) continue;
      if (text === '') removed += 1;
      else changed += 1;
      paragraphs.push(confirm ? { id: paragraph.id, text, needs_review: false } : { id: paragraph.id, text });
    }
    if (paragraphs.length > 0) sections.push({ key: section.key, paragraphs });
  }
  return {
    request: sections.length > 0 ? { base_version_no: baseVersionNo, sections } : null,
    changed,
    removed,
    tooLong,
  };
}

// ---------------------------------------------------------------------------------------------
// Versions
// ---------------------------------------------------------------------------------------------

export const VERSION_SOURCE_COLORS: Record<VersionSource, string> = {
  ai_generate: 'navy',
  ai_revise: 'grape',
  manual_edit: 'gray',
};

// ---------------------------------------------------------------------------------------------
// Diff
// ---------------------------------------------------------------------------------------------

export type DiffKind = 'equal' | 'added' | 'removed';

export interface DiffPart {
  kind: DiffKind;
  value: string;
}

export type SectionDiffStatus = 'unchanged' | 'changed' | 'added' | 'removed';

export interface SectionDiff {
  key: string;
  title: string;
  status: SectionDiffStatus;
  parts: DiffPart[];
}

/** Upper bound for one diff computation; a pathological section falls back to replace-all. */
export const DIFF_TIMEOUT_MS = 1500;

/** Plain text of a section as compared in the diff (paragraphs separated by a blank line). */
export function sectionText(section: DraftSection): string {
  return section.paragraphs.map((paragraph) => paragraph.text).join('\n\n');
}

function pushPart(parts: DiffPart[], kind: DiffKind, value: string): void {
  if (value === '') return;
  const previous = parts[parts.length - 1];
  if (previous && previous.kind === kind) previous.value += value;
  else parts.push({ kind, value });
}

/**
 * Word-level diff (`diff`'s `diffWordsWithSpace`): whitespace runs are tokens too, so the old text
 * is exactly the concatenation of `equal` + `removed` parts and the new text of `equal` + `added`.
 */
export function diffTexts(oldText: string, newText: string): DiffPart[] {
  const parts: DiffPart[] = [];
  if (oldText === newText) {
    pushPart(parts, 'equal', oldText);
    return parts;
  }
  const changes = diffWordsWithSpace(oldText, newText, { timeout: DIFF_TIMEOUT_MS });
  if (!changes) {
    pushPart(parts, 'removed', oldText);
    pushPart(parts, 'added', newText);
    return parts;
  }
  for (const change of changes) {
    pushPart(parts, change.added ? 'added' : change.removed ? 'removed' : 'equal', change.value);
  }
  return parts;
}

/**
 * Section-by-section diff of two versions, aligned by section key in the order of the newer
 * version; sections only present in the older one are listed after it.
 */
export function diffVersions(older: DraftContent, newer: DraftContent): SectionDiff[] {
  const oldByKey = new Map(older.sections.map((section) => [section.key, section]));
  const newKeys = new Set(newer.sections.map((section) => section.key));
  const result: SectionDiff[] = newer.sections.map((section) => {
    const previous = oldByKey.get(section.key);
    const newText = sectionText(section);
    if (!previous) {
      return { key: section.key, title: section.title, status: 'added', parts: diffTexts('', newText) };
    }
    const oldText = sectionText(previous);
    return {
      key: section.key,
      title: section.title || previous.title,
      status: oldText === newText ? 'unchanged' : 'changed',
      parts: diffTexts(oldText, newText),
    };
  });
  for (const section of older.sections) {
    if (newKeys.has(section.key)) continue;
    result.push({
      key: section.key,
      title: section.title,
      status: 'removed',
      parts: diffTexts(sectionText(section), ''),
    });
  }
  return result;
}

/** Number of inserted / deleted words in a diff (for the summary line). */
export function countDiffWords(diffs: readonly SectionDiff[]): { added: number; removed: number } {
  let added = 0;
  let removed = 0;
  for (const section of diffs) {
    for (const part of section.parts) {
      if (part.kind === 'equal') continue;
      const words = part.value.split(/\s+/).filter((word) => word !== '').length;
      if (part.kind === 'added') added += words;
      else removed += words;
    }
  }
  return { added, removed };
}
