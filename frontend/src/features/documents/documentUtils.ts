/**
 * Pure helpers for the documents feature: client-side upload checks, viewer links/params,
 * page segmentation by chunk boundaries and search highlight normalisation.
 *
 * Client-side checks are a convenience only; the server validates every upload again
 * (magic bytes, structure, size) and its error codes are shown to the user.
 */
import { isContentLanguage, type ContentLanguage, type MeFirm, type Meta } from '../../api/types';
import type { CaseDocument, PageChunk } from '../../api/documents';
import type { TextRange } from '../../components/highlight';

// ---------------------------------------------------------------------------------------------
// Upload checks
// ---------------------------------------------------------------------------------------------

export const DOCX_MIME = 'application/vnd.openxmlformats-officedocument.wordprocessingml.document';
export const PDF_MIME = 'application/pdf';

/** `accept` map for the dropzone (MIME → extensions). */
export const UPLOAD_ACCEPT: Record<string, string[]> = {
  [PDF_MIME]: ['.pdf'],
  [DOCX_MIME]: ['.docx'],
};

export const ALLOWED_EXTENSIONS: readonly string[] = ['.pdf', '.docx'];
export const DEFAULT_MAX_UPLOAD_MB = 25;
const MAX_REASONABLE_UPLOAD_MB = 2048;

/**
 * Maximum upload size in MB. Uses `max_upload_mb` from `/api/meta` when the server provides it,
 * otherwise the documented default (25 MB).
 */
export function maxUploadMb(meta: Meta | undefined): number {
  const value = (meta as (Meta & { max_upload_mb?: unknown }) | undefined)?.max_upload_mb;
  if (typeof value === 'number' && Number.isFinite(value) && value > 0 && value <= MAX_REASONABLE_UPLOAD_MB) {
    return value;
  }
  return DEFAULT_MAX_UPLOAD_MB;
}

export function fileExtension(name: string): string {
  const dot = name.lastIndexOf('.');
  return dot >= 0 ? name.slice(dot).toLowerCase() : '';
}

export type UploadCheckCode = 'unsupported_file_type' | 'empty_file' | 'file_too_large';

/**
 * Returns an error code when the file obviously cannot be accepted, else `null`. An empty file of an
 * allowed type gets its own code (`empty_file`, "The file is empty."): calling a 0-byte `.pdf` an
 * unsupported file type would mislead (the server rejects it as `unsupported_file_type` with
 * `details.reason = "empty_file"`, see {@link uploadErrorCode}).
 */
export function checkUploadFile(file: Pick<File, 'name' | 'size'>, maxBytes: number): UploadCheckCode | null {
  if (!ALLOWED_EXTENSIONS.includes(fileExtension(file.name))) return 'unsupported_file_type';
  if (file.size <= 0) return 'empty_file';
  if (file.size > maxBytes) return 'file_too_large';
  return null;
}

/**
 * The error code shown for a failed upload: the API code, except `empty_file` for the server's
 * `unsupported_file_type` with `details.reason = "empty_file"` (the same text as the client check).
 */
export function uploadErrorCode(error: { code: string; details: Record<string, unknown> | null }): string {
  if (error.code === 'unsupported_file_type' && error.details?.['reason'] === 'empty_file') return 'empty_file';
  return error.code;
}

/** Error codes that may be used as i18n keys (`snake_case`, no key-path characters). */
const SAFE_CODE = /^[a-z][a-z0-9_]{0,63}$/;

export function isSafeCode(code: unknown): code is string {
  return typeof code === 'string' && SAFE_CODE.test(code);
}

/**
 * Every `documents.warnings` code of the backend (`WARNING_*` in `services/ingestion/__init__.py`;
 * a test keeps the two lists equal), each with `warnings.*` and `warning_hints.*` texts.
 */
export const KNOWN_WARNINGS: ReadonlySet<string> = new Set([
  // At upload: a byte-identical file in the case, JavaScript or embedded files in a PDF.
  'duplicate_document',
  'pdf_active_content',
  // Text extraction: OCR not available, uncertain or failed on a page; no text on any page.
  'ocr_unavailable',
  'ocr_low_confidence',
  'ocr_failed',
  'no_text',
  // Content languages: no OCR model for the language, text in another script or language than the
  // chosen one, a broken (fragmented or legacy-font) Devanagari text layer.
  'ocr_language_unavailable',
  'language_mismatch',
  'text_layer_suspect',
]);

/** A document whose processing has ended (`ready` or `failed`): it can be opened and processed again. */
export function isSettled(status: string): boolean {
  return status === 'ready' || status === 'failed';
}

/**
 * A Word file. Its `page_count` is the number of paragraph blocks (about 12 paragraphs each, see
 * `extract_docx`), not printed pages, so the interface calls them blocks.
 */
export function isWordDocument(document: Pick<CaseDocument, 'mime_type'>): boolean {
  return document.mime_type === DOCX_MIME;
}

// ---------------------------------------------------------------------------------------------
// Document language
// ---------------------------------------------------------------------------------------------

/**
 * Language preselected in the upload panel, as the server resolves a missing `language` field:
 * the case language when the firm's profile allows it for documents, else the firm default, else
 * the profile's first document language. `null` while the firm is unknown.
 */
export function defaultUploadLanguage(
  firm: Pick<MeFirm, 'document_languages' | 'default_content_language'> | null | undefined,
  caseLanguage: string | null | undefined,
): ContentLanguage | null {
  if (!firm) return null;
  const allowed = firm.document_languages;
  if (isContentLanguage(caseLanguage) && allowed.includes(caseLanguage)) return caseLanguage;
  if (allowed.includes(firm.default_content_language)) return firm.default_content_language;
  return allowed[0] ?? null;
}

export type UploadLanguageHint = 'ocr_unavailable' | 'vision_hint' | 'vision_off_hint';

/**
 * Hints under the upload language select: no OCR model in this deployment for the language (scans
 * stay without text; text layers and DOCX files are fine), and for Devanagari languages whether AI
 * vision re-reads low-confidence scans (deployment switch and firm switch) or such pages are only
 * flagged. Nothing is disabled: a text-layer PDF or a Word file needs no OCR.
 */
export function uploadLanguageHints(
  language: string | null,
  meta: Pick<Meta, 'ocr_content_languages' | 'ocr_vision_fallback'> | undefined,
  firm: Pick<MeFirm, 'ocr_vision_fallback'> | null | undefined,
): UploadLanguageHint[] {
  if (!isContentLanguage(language) || !meta) return [];
  const hints: UploadLanguageHint[] = [];
  const ocrLanguages = meta.ocr_content_languages;
  if (ocrLanguages && !ocrLanguages.includes(language)) hints.push('ocr_unavailable');
  if (language === 'hi' || language === 'mr') {
    hints.push(meta.ocr_vision_fallback === true && firm?.ocr_vision_fallback === true ? 'vision_hint' : 'vision_off_hint');
  }
  return hints;
}

/**
 * The language offered by the one-click "Re-run OCR as …" action: the detected language of a
 * document with the `language_mismatch` warning, when it differs from the document's language and
 * the firm's profile allows it for documents. Otherwise `null` (the warning keeps its hint only).
 */
export function rerunLanguage(
  document: Pick<CaseDocument, 'warnings' | 'content_language' | 'detected_language'>,
  firm: Pick<MeFirm, 'document_languages'> | null | undefined,
): ContentLanguage | null {
  const detected = document.detected_language;
  if (!firm || !document.warnings.includes('language_mismatch') || !isContentLanguage(detected)) return null;
  if (detected === document.content_language || !firm.document_languages.includes(detected)) return null;
  return detected;
}

// ---------------------------------------------------------------------------------------------
// Viewer links / params
// ---------------------------------------------------------------------------------------------

/** Why a passage is highlighted in the viewer: a search hit (`?from=search`) or, by default, a cited source. */
export type HighlightKind = 'cited' | 'search';

/** Longest search query a viewer link carries (`?q=`), as the search accepts. */
export const VIEWER_QUERY_MAX_LENGTH = 200;

/**
 * In-app link to the document viewer, optionally at a page and with a highlighted chunk. `from: 'search'`
 * marks the chunk as a search hit (screen readers then hear "Search hit", not "Cited passage"); with it, `q` (the
 * search query) lets the viewer mark the words the search matched.
 */
export function documentViewerPath(
  caseId: string,
  documentId: string,
  target: { page?: number | null; chunk?: string | null; from?: HighlightKind; q?: string | null } = {},
): string {
  const base = `/cases/${encodeURIComponent(caseId)}/documents/${encodeURIComponent(documentId)}`;
  const params = new URLSearchParams();
  if (target.page && Number.isInteger(target.page) && target.page > 0) params.set('page', String(target.page));
  if (target.chunk) params.set('chunk', target.chunk);
  if (target.chunk && target.from === 'search') {
    params.set('from', 'search');
    const q = target.q?.trim().slice(0, VIEWER_QUERY_MAX_LENGTH);
    if (q) params.set('q', q);
  }
  const query = params.toString();
  return query ? `${base}?${query}` : base;
}

/** `?q=` of a viewer link: the trimmed search query (at most 200 characters), or `''` for none. */
export function parseSearchQueryParam(raw: string | null): string {
  return (raw ?? '').trim().slice(0, VIEWER_QUERY_MAX_LENGTH);
}

/** `?from=` of a viewer link: `search` for a search hit, anything else a cited passage. */
export function parseHighlightKind(raw: string | null): HighlightKind {
  return raw === 'search' ? 'search' : 'cited';
}

/** Parses `?page=` (positive integer, at most 6 digits); anything else yields `null`. */
export function parsePageParam(raw: string | null): number | null {
  if (!raw || !/^\d{1,6}$/.test(raw)) return null;
  const value = Number(raw);
  return value > 0 ? value : null;
}

/** Accepts only id-shaped `?chunk=` values (UUIDs and similar opaque ids). */
export function parseIdParam(raw: string | null): string | null {
  if (!raw || !/^[A-Za-z0-9-]{1,64}$/.test(raw)) return null;
  return raw;
}

/**
 * Picks the page to show: the requested page if it exists, else the page of the requested
 * chunk, else the first page. Returns `null` when the document has no pages.
 */
export function resolvePage(
  pageNumbers: readonly number[],
  requested: number | null,
  chunkPage: number | null | undefined,
): number | null {
  if (pageNumbers.length === 0) return null;
  if (requested !== null && pageNumbers.includes(requested)) return requested;
  if (chunkPage !== null && chunkPage !== undefined && pageNumbers.includes(chunkPage)) return chunkPage;
  return pageNumbers[0] ?? null;
}

// ---------------------------------------------------------------------------------------------
// Page segmentation
// ---------------------------------------------------------------------------------------------

export type PageSegment =
  | { kind: 'chunk'; chunk: PageChunk; text: string; start: number }
  | { kind: 'gap'; text: string; start: number };

/**
 * Splits page text along chunk boundaries. Chunks are sorted, clamped to the text and
 * de-overlapped; text outside any chunk becomes a `gap` segment (whitespace-only gaps are
 * dropped because they only separate blocks). Concatenating chunk texts and non-blank gaps
 * preserves every visible character of the page.
 */
export function buildPageSegments(text: string, chunks: readonly PageChunk[]): PageSegment[] {
  const sorted = [...chunks]
    .filter((chunk) => Number.isInteger(chunk.char_start) && Number.isInteger(chunk.char_end))
    .sort((a, b) => a.char_start - b.char_start || a.chunk_index - b.chunk_index);
  const segments: PageSegment[] = [];
  let cursor = 0;
  const pushGap = (end: number): void => {
    if (end > cursor) {
      const gap = text.slice(cursor, end);
      if (gap.trim()) segments.push({ kind: 'gap', text: gap, start: cursor });
    }
  };
  for (const chunk of sorted) {
    const start = Math.max(cursor, Math.min(text.length, chunk.char_start));
    const end = Math.max(start, Math.min(text.length, chunk.char_end));
    if (end <= start) continue;
    pushGap(start);
    segments.push({ kind: 'chunk', chunk, text: text.slice(start, end), start });
    cursor = end;
  }
  pushGap(text.length);
  return segments;
}

// ---------------------------------------------------------------------------------------------
// Flow text (display only)
// ---------------------------------------------------------------------------------------------

/**
 * The start of a numbered point or list item: `1.`, `6.2.`, `12)`, `(3)`, `१.`, `a)`, `(b)`, `क)`, `(iv)`, `IV.`, or a
 * bullet or dash (`-`, `•`, `–`, `—`, `*`, `·`, `▪`, `●`, `◦`, `§`), followed by a space or the end of the line. A
 * year (`2026. február`) is no point: at most three digits.
 */
const LIST_ITEM_START =
  /^[ \t]*(?:\p{Nd}{1,3}(?:\.\p{Nd}{1,3})*[.)]|\(\p{Nd}{1,3}\)|\(?\p{L}\p{M}*\)|\(?[ivxlcdm]{1,6}\)|[IVXLCDM]{1,6}\.|[-•–—*·▪●◦§])(?=\s|$)/u;
const CASED_LETTER = /\p{Lu}|\p{Ll}/gu;
const LOWERCASE_LETTER = /\p{Ll}/u;

/** A heading line: at least two cased letters and none in lower case (`VÁLLALKOZÁSI SZERZŐDÉS`); Devanagari has no case. */
function isHeading(line: string): boolean {
  return (line.match(CASED_LETTER)?.length ?? 0) >= 2 && !LOWERCASE_LETTER.test(line);
}

/**
 * The page text of a PDF with its layout line breaks joined, for reading: each line break becomes a space, unless
 * the line before or after it is blank (a paragraph break), the line after it starts a numbered point or list item
 * ({@link LIST_ITEM_START}), or either line is a heading ({@link isHeading}). Only `\n` is replaced, one character
 * by one, so the result has the length of `text` and every offset into it (passages, search marks) stays valid.
 * Display only: the stored text, quotes and their verification never see it.
 */
export function flowLineBreaks(text: string): string {
  if (!text.includes('\n')) return text;
  const lines = text.split('\n');
  let result = lines[0] ?? '';
  for (let index = 1; index < lines.length; index += 1) {
    const before = lines[index - 1] ?? '';
    const line = lines[index] ?? '';
    const join =
      before.trim() !== '' &&
      line.trim() !== '' &&
      !LIST_ITEM_START.test(line) &&
      !isHeading(before) &&
      !isHeading(line);
    result += (join ? ' ' : '\n') + line;
  }
  return result;
}

/** Pages whose line breaks are the PDF's layout (text layer, OCR, AI transcription): Word paragraphs are not. */
export function canFlowText(method: string): boolean {
  return method !== 'docx';
}

/** OCR confidence (0–100 scale from the ingestion pipeline) as a whole percentage. */
export function confidencePercent(value: number | null | undefined): number | null {
  if (value === null || value === undefined || !Number.isFinite(value)) return null;
  return Math.round(Math.min(100, Math.max(0, value)));
}

/**
 * Mean OCR confidence below which a page counts as uncertain, per content language. Mirrors
 * `LOW_CONFIDENCE_THRESHOLDS` in `backend/verdictum/languages.py` (a test keeps them equal), which
 * decides the document's `ocr_low_confidence` warning: 60, and 83 for Hindi and Marathi.
 */
export const LOW_CONFIDENCE_THRESHOLDS: Readonly<Record<ContentLanguage, number>> = { hu: 60, en: 60, hi: 83, mr: 83 };
const DEFAULT_LOW_CONFIDENCE_THRESHOLD = 60;

/** The low-confidence threshold of a content language (60 for an unknown or missing language). */
export function lowConfidenceThreshold(language: string | null | undefined): number {
  return isContentLanguage(language) ? LOW_CONFIDENCE_THRESHOLDS[language] : DEFAULT_LOW_CONFIDENCE_THRESHOLD;
}

/**
 * Whether a page's OCR confidence counts as uncertain for the document's language. Compared on the
 * unrounded value, as the backend does: 82.6 is uncertain for Marathi although it shows as 83%.
 */
export function isLowConfidence(confidence: number | null | undefined, language: string | null | undefined): boolean {
  if (confidence === null || confidence === undefined || !Number.isFinite(confidence)) return false;
  return confidence < lowConfidenceThreshold(language);
}

// ---------------------------------------------------------------------------------------------
// Search highlights
// ---------------------------------------------------------------------------------------------

/** A query typed in quotes (`"exact phrase"`), shown without them inside the message's own quotes. */
export function displayQuery(query: string): string {
  const quoted = /^["„“”](.+)["”“]$/u.exec(query);
  return quoted?.[1] ?? query;
}

/**
 * The search matches of a passage (page offsets, see `PageChunk.matches`) as ranges into the passage's segment text,
 * which starts at the page offset `segmentStart` (and may be shorter than the passage when passages overlap).
 */
export function segmentMatchRanges(matches: unknown, segmentStart: number): TextRange[] {
  return toHighlightRanges(matches).map((range) => ({ start: range.start - segmentStart, end: range.end - segmentStart }));
}

/** Validates `[[start, end], …]` from the API and converts it into ranges for highlighting. */
export function toHighlightRanges(highlights: unknown): TextRange[] {
  if (!Array.isArray(highlights)) return [];
  const ranges: TextRange[] = [];
  for (const entry of highlights.slice(0, 100)) {
    if (!Array.isArray(entry) || entry.length !== 2) continue;
    const [start, end] = entry as unknown[];
    if (typeof start !== 'number' || typeof end !== 'number') continue;
    if (!Number.isInteger(start) || !Number.isInteger(end) || end <= start || start < 0) continue;
    ranges.push({ start, end });
  }
  return ranges;
}
