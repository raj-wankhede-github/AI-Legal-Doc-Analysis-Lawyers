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

export type UploadCheckCode = 'unsupported_file_type' | 'file_too_large';

/** Returns an error code when the file obviously cannot be accepted, else `null`. */
export function checkUploadFile(file: Pick<File, 'name' | 'size'>, maxBytes: number): UploadCheckCode | null {
  if (!ALLOWED_EXTENSIONS.includes(fileExtension(file.name)) || file.size <= 0) return 'unsupported_file_type';
  if (file.size > maxBytes) return 'file_too_large';
  return null;
}

/** Error codes that may be used as i18n keys (`snake_case`, no key-path characters). */
const SAFE_CODE = /^[a-z][a-z0-9_]{0,63}$/;

export function isSafeCode(code: unknown): code is string {
  return typeof code === 'string' && SAFE_CODE.test(code);
}

export const KNOWN_WARNINGS: ReadonlySet<string> = new Set([
  'ocr_unavailable',
  'ocr_low_confidence',
  'duplicate_document',
  // Content languages: no OCR model for the language, text in another script or language than the
  // chosen one, a broken (fragmented or legacy-font) Devanagari text layer.
  'ocr_language_unavailable',
  'language_mismatch',
  'text_layer_suspect',
]);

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

/** In-app link to the document viewer, optionally at a page and with a highlighted chunk. */
export function documentViewerPath(
  caseId: string,
  documentId: string,
  target: { page?: number | null; chunk?: string | null } = {},
): string {
  const base = `/cases/${encodeURIComponent(caseId)}/documents/${encodeURIComponent(documentId)}`;
  const params = new URLSearchParams();
  if (target.page && Number.isInteger(target.page) && target.page > 0) params.set('page', String(target.page));
  if (target.chunk) params.set('chunk', target.chunk);
  const query = params.toString();
  return query ? `${base}?${query}` : base;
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
  | { kind: 'chunk'; chunk: PageChunk; text: string }
  | { kind: 'gap'; text: string };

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
      if (gap.trim()) segments.push({ kind: 'gap', text: gap });
    }
  };
  for (const chunk of sorted) {
    const start = Math.max(cursor, Math.min(text.length, chunk.char_start));
    const end = Math.max(start, Math.min(text.length, chunk.char_end));
    if (end <= start) continue;
    pushGap(start);
    segments.push({ kind: 'chunk', chunk, text: text.slice(start, end) });
    cursor = end;
  }
  pushGap(text.length);
  return segments;
}

/** OCR confidence (0–100 scale from the ingestion pipeline) as a whole percentage. */
export function confidencePercent(value: number | null | undefined): number | null {
  if (value === null || value === undefined || !Number.isFinite(value)) return null;
  return Math.round(Math.min(100, Math.max(0, value)));
}

export const LOW_CONFIDENCE_THRESHOLD = 60;

// ---------------------------------------------------------------------------------------------
// Search highlights
// ---------------------------------------------------------------------------------------------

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
