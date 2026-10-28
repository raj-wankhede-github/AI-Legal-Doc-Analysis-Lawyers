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
import type { ContentLanguage } from '../../api/types';
import { isDeletedSource } from '../analysis/deletedSources';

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

/**
 * Number of paragraphs with at least one source of a document that is no longer in the case (the review panel's
 * note; 0 while the documents are unknown). Their chips are grey, as in analyses (`isDeletedSource`).
 */
export function countDeletedSourceParagraphs(
  sections: readonly DraftSection[],
  documentIds: ReadonlySet<string> | undefined,
): number {
  if (documentIds === undefined) return 0;
  return sections
    .flatMap((section) => section.paragraphs)
    .filter((paragraph) => paragraph.sources.some((source) => isDeletedSource(source, documentIds))).length;
}

/**
 * Language of a draft's text, for the `lang` attribute of its paragraphs and edit fields (WCAG
 * 3.1.2, Language of Parts): `generation.output_language`, which the backend records only for
 * drafts that are not Hungarian, so a draft without it is Hungarian (as the backend's
 * `content_language_of` and the Word export read it).
 */
export function draftLanguage(content: Pick<DraftContent, 'generation'> | null | undefined): ContentLanguage {
  return content?.generation?.output_language ?? 'hu';
}

/** AI sections (the only ones an AI revision can target). */
export function aiSections(content: DraftContent | null | undefined): DraftSection[] {
  return (content?.sections ?? []).filter((section) => section.kind === 'ai' && section.key !== '');
}

// ---------------------------------------------------------------------------------------------
// Missing-data markers: [[HIÁNYZÓ: …]], [[MISSING: …]] or a Devanagari keyword ([[अनुपलब्ध: …]])
// ---------------------------------------------------------------------------------------------

/**
 * Same pattern as the backend's `MISSING_MARKER_RE` (case-insensitive, Unicode): the keyword `hiányzó`
 * (Hungarian drafts), `missing` (other languages) or a keyword that starts with a Devanagari letter, because
 * Hindi and Marathi drafts may translate it (`[[अनुपलब्ध: पत्ता]]`). Up to 40 Devanagari letters, spaces, ZWNJ
 * and ZWJ make up such a keyword (ZWJ as an alternative, not in the character class, where it would read as a
 * joined sequence).
 */
const MISSING_MARKER_SOURCE = String.raw`\[\[\s*(?:hiányzó|missing|[\u0900-\u097F](?:[\u0900-\u097F\u200C ]|\u200D){0,39})\s*:([^\]]*)\]\]`;

export interface MarkedSegment {
  text: string;
  /** True for a missing-data marker (`[[HIÁNYZÓ: …]]`, `[[MISSING: …]]`, Devanagari keyword). */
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
  /**
   * The lawyer flagged a paragraph that is not marked for review, e.g. a doubtful one or one marked
   * reviewed by mistake in an earlier version (sends `needs_review: true`).
   */
  flagged: boolean;
}

/** Edit state of a paragraph as it is in the base version (no change). */
export function initialParagraphState(paragraph: Pick<DraftParagraph, 'text'>): ParagraphDraftState {
  return { text: paragraph.text, reviewed: false, flagged: false };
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
 * from the base version, that were confirmed as reviewed (`needs_review: false`) or that were
 * flagged for review (`needs_review: true`) are sent. Empty text removes the paragraph (backend
 * semantics).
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
      const flag = state.flagged && !paragraph.needs_review && text !== '';
      if (!textChanged && !confirm && !flag) continue;
      if (text === '') removed += 1;
      else changed += 1;
      const edit: ParagraphEdit = { id: paragraph.id, text };
      if (confirm) edit.needs_review = false;
      else if (flag) edit.needs_review = true;
      paragraphs.push(edit);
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

const WHITESPACE_ONLY = /^\s+$/;

function commonWhitespaceSuffix(a: string, b: string): string {
  let length = 0;
  while (
    length < a.length &&
    length < b.length &&
    a[a.length - 1 - length] === b[b.length - 1 - length] &&
    /\s/.test(a[a.length - 1 - length] ?? '')
  ) {
    length += 1;
  }
  return length > 0 ? a.slice(a.length - length) : '';
}

/**
 * Semantic cleanup of a word diff: a stretch of deletions and insertions that are separated only
 * by shared spaces ("~~[[HIÁNYZÓ:~~Fővárosi ~~az~~Törvényszék …") becomes one deletion (the old
 * words with their spaces) followed by one insertion (the new words), which reads as a
 * replacement. Each part keeps its text, so the old text is still `equal` + `removed` and the new
 * text `equal` + `added`.
 */
export function mergeReplacements(parts: readonly DiffPart[]): DiffPart[] {
  const result: DiffPart[] = [];
  let index = 0;
  while (index < parts.length) {
    const first = parts[index]!;
    if (first.kind === 'equal') {
      pushPart(result, 'equal', first.value);
      index += 1;
      continue;
    }
    // The run: changes, plus whitespace-only equal parts that sit between two changes.
    let last = index;
    let cursor = index + 1;
    while (cursor < parts.length) {
      const part = parts[cursor]!;
      if (part.kind !== 'equal') {
        last = cursor;
        cursor += 1;
      } else if (WHITESPACE_ONLY.test(part.value) && cursor + 1 < parts.length && parts[cursor + 1]!.kind !== 'equal') {
        cursor += 1;
      } else {
        break;
      }
    }
    const run = parts.slice(index, last + 1);
    if (run.some((part) => part.kind === 'removed') && run.some((part) => part.kind === 'added')) {
      const removed = run.filter((part) => part.kind !== 'added').map((part) => part.value).join('');
      const added = run.filter((part) => part.kind !== 'removed').map((part) => part.value).join('');
      // Whitespace both sides end with is shared text, not part of the replacement.
      const shared = commonWhitespaceSuffix(removed, added);
      pushPart(result, 'removed', removed.slice(0, removed.length - shared.length));
      pushPart(result, 'added', added.slice(0, added.length - shared.length));
      pushPart(result, 'equal', shared);
    } else {
      for (const part of run) pushPart(result, part.kind, part.value);
    }
    index = last + 1;
  }
  return result;
}

/**
 * Word-level diff (`diff`'s `diffWordsWithSpace`, then {@link mergeReplacements}): whitespace runs
 * are tokens too, so the old text is exactly the concatenation of `equal` + `removed` parts and the
 * new text of `equal` + `added`.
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
  return mergeReplacements(parts);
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
