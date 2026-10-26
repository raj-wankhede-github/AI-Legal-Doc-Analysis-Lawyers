/**
 * Quote highlighting for source passages.
 *
 * The AI cites passages with quotes that may differ cosmetically from the stored page text
 * (typographic quotes, dashes, case, whitespace, line-break hyphenation, NFC vs NFD accents,
 * and in Hindi/Marathi text Devanagari vs ASCII digits, the nukta, chandrabindu vs anusvara and
 * the nukta letters ऩ ऱ ऴ). We normalise both strings the same way the backend verifier does
 * (spec §8 `normalize_for_match`, including `text.scripts.fold_match`), search in normalised
 * space and map the hit back to offsets in the ORIGINAL text. The UI then renders plain string
 * slices, wrapping hits in `<mark>` elements — no HTML is ever parsed or injected.
 */

export interface HighlightSegment {
  text: string;
  highlight: boolean;
}

/** Half-open range `[start, end)` in UTF-16 code units of the original text. */
export interface TextRange {
  start: number;
  end: number;
}

export interface NormalizedText {
  /** Normalised text (casefolded, unified quotes/dashes, collapsed whitespace, trimmed). */
  text: string;
  /** For each code unit of `text`: start offset of the source cluster in the original. */
  starts: number[];
  /** For each code unit of `text`: end offset (exclusive) of the source cluster in the original. */
  ends: number[];
}

/** Fragments shorter than this (normalised) are too ambiguous to highlight on their own. */
export const MIN_FRAGMENT_LENGTH = 12;

const QUOTE_CHARS = new Set([
  '"', "'", '`', '´', '„', '“', '”', '‟', '‚', '‘', '’', '‛', '«', '»', '‹', '›', '″', '′',
]);
const DASH_CHARS = new Set(['‐', '‑', '‒', '–', '—', '―', '−', '⁃']);
/**
 * Removed like the backend removes them (the soft hyphen plus `text.scripts.INVISIBLE_CODEPOINTS`): zero-width
 * characters, word joiner, BOM, the direction marks LRM, RLM and ALM, and bidi embeddings, overrides and isolates.
 */
const INVISIBLE_CHARS = new Set([
  '­',
  '​',
  '‌',
  '‍',
  '‎',
  '‏',
  '⁠',
  '﻿',
  '؜',
  '‪',
  '‫',
  '‬',
  '‭',
  '‮',
  '⁦',
  '⁧',
  '⁨',
  '⁩',
]);
const WHITESPACE = /\s/u;

/** Devanagari sign nukta: removed, as the backend's `fold_match` does. */
const NUKTA = '\u093c';
/** Devanagari spelling variants folded like the backend's `fold_match`. */
const DEVANAGARI_VARIANTS = new Map([
  ['\u0901', '\u0902'], // chandrabindu -> anusvara
  ['\u0929', '\u0928'], // ऩ -> न (NFC composes न + nukta into it)
  ['\u0931', '\u0930'], // ऱ -> र
  ['\u0934', '\u0933'], // ऴ -> ळ
]);
const DECIMAL_DIGIT = /\p{Nd}/u;

/**
 * ASCII value of a decimal digit of any script (`४` -> `4`), like Python's `unicodedata.decimal`.
 * Unicode assigns decimal digits in contiguous runs of ten, from 0 to 9; after NFKC every run is
 * also separated from the next, so the distance to the run's start is the digit's value.
 */
function asciiDigit(char: string): string {
  const codePoint = char.codePointAt(0) ?? 0;
  let zero = codePoint;
  while (codePoint - zero < 9 && DECIMAL_DIGIT.test(String.fromCodePoint(zero - 1))) zero -= 1;
  return String(codePoint - zero);
}

/** One base character plus any combining marks (so NFD accents compose under NFKC). */
const CLUSTER = /[\s\S]\p{M}*/uy;
/** Line-break hyphenation (`kötele-\nzettség`) or a soft hyphen before a line break. */
const HYPHEN_LINE_BREAK = /[-­][ \t]*\r?\n[ \t]*/y;

const NAMED_ENTITIES: Record<string, string> = {
  amp: '&',
  lt: '<',
  gt: '>',
  quot: '"',
  apos: "'",
  nbsp: ' ',
};

/**
 * Decodes the handful of HTML entities a model may emit in a quote (`&amp;`, `&#39;` …)
 * without using the DOM. Decoding happens exactly once (no double-decoding).
 */
export function decodeBasicEntities(value: string): string {
  return value.replace(/&(#x[0-9a-f]{1,6}|#\d{1,7}|[a-z]{2,6});/gi, (match, entity: string) => {
    const lower = entity.toLowerCase();
    if (lower.startsWith('#')) {
      const codePoint = lower.startsWith('#x')
        ? Number.parseInt(lower.slice(2), 16)
        : Number.parseInt(lower.slice(1), 10);
      const valid =
        Number.isInteger(codePoint) &&
        codePoint > 0 &&
        codePoint <= 0x10ffff &&
        !(codePoint >= 0xd800 && codePoint <= 0xdfff);
      return valid ? String.fromCodePoint(codePoint) : match;
    }
    return NAMED_ENTITIES[lower] ?? match;
  });
}

function normalizeCluster(cluster: string): string {
  let result = '';
  for (const char of cluster.normalize('NFKC')) {
    if (INVISIBLE_CHARS.has(char) || char === NUKTA) continue;
    const variant = DEVANAGARI_VARIANTS.get(char);
    if (variant !== undefined) result += variant;
    else if (WHITESPACE.test(char)) result += ' ';
    else if (QUOTE_CHARS.has(char)) result += '"';
    else if (DASH_CHARS.has(char)) result += '-';
    else if (char > '\u007f' && DECIMAL_DIGIT.test(char)) result += asciiDigit(char);
    else result += char.toLowerCase();
  }
  return result;
}

/**
 * Normalises `input` for matching and records, for every normalised code unit, which range of
 * the original string produced it.
 */
export function normalizeWithMap(input: string): NormalizedText {
  let text = '';
  const starts: number[] = [];
  const ends: number[] = [];
  let previousWasSpace = true; // drops leading whitespace
  let index = 0;

  while (index < input.length) {
    HYPHEN_LINE_BREAK.lastIndex = index;
    const hyphenBreak = HYPHEN_LINE_BREAK.exec(input);
    if (hyphenBreak) {
      index += hyphenBreak[0].length;
      continue;
    }
    CLUSTER.lastIndex = index;
    const cluster = CLUSTER.exec(input)?.[0] ?? input.charAt(index);
    const start = index;
    const end = index + cluster.length;
    index = end;

    const normalized = normalizeCluster(cluster);
    for (let unit = 0; unit < normalized.length; unit += 1) {
      const char = normalized.charAt(unit);
      if (char === ' ') {
        if (previousWasSpace) continue;
        previousWasSpace = true;
      } else {
        previousWasSpace = false;
      }
      text += char;
      starts.push(start);
      ends.push(end);
    }
  }

  if (text.endsWith(' ')) {
    text = text.slice(0, -1);
    starts.pop();
    ends.pop();
  }
  return { text, starts, ends };
}

/** Normalised form only (same rules as {@link normalizeWithMap}). */
export function normalizeForMatch(input: string): string {
  return normalizeWithMap(decodeBasicEntities(input)).text;
}

function locate(
  haystack: NormalizedText,
  needle: string,
  from: number,
): { range: TextRange; next: number } | null {
  if (!needle) return null;
  const position = haystack.text.indexOf(needle, from);
  if (position < 0) return null;
  const last = position + needle.length - 1;
  const start = haystack.starts[position];
  const end = haystack.ends[last];
  if (start === undefined || end === undefined) return null;
  return { range: { start, end }, next: position + needle.length };
}

const ELLIPSIS_SPLIT = /\s*(?:\[\s*(?:…|\.{3})\s*\]|\(\s*(?:…|\.{3})\s*\)|…|\.{3,})\s*/u;

/**
 * Finds `quote` in `text`. Returns the original-text ranges to highlight: one range for a
 * full match; for quotes abridged with an ellipsis (`…`, `...`, `[…]`) each sufficiently long
 * fragment found in order; an empty array when nothing matches.
 */
export function findQuoteRanges(text: string, quote: string): TextRange[] {
  const decoded = decodeBasicEntities(quote).trim();
  if (!text || !decoded) return [];
  const haystack = normalizeWithMap(text);
  const needle = normalizeWithMap(decoded).text;
  if (!needle) return [];

  const whole = locate(haystack, needle, 0);
  if (whole) return [whole.range];

  const parts = decoded.split(ELLIPSIS_SPLIT);
  if (parts.length < 2) return [];
  const fragments = parts
    .map((part) => normalizeWithMap(part).text)
    .filter((fragment) => fragment.length >= MIN_FRAGMENT_LENGTH);

  const ranges: TextRange[] = [];
  let from = 0;
  for (const fragment of fragments) {
    const hit = locate(haystack, fragment, from);
    if (hit) {
      ranges.push(hit.range);
      from = hit.next;
    }
  }
  return ranges;
}

/**
 * Splits `text` into plain and highlighted segments. Overlapping/adjacent ranges are merged;
 * out-of-bounds ranges are clamped. Concatenating all segment texts always yields `text`.
 */
export function buildHighlightSegments(text: string, ranges: readonly TextRange[]): HighlightSegment[] {
  const sorted = ranges
    .map((range) => ({
      start: Math.max(0, Math.min(text.length, range.start)),
      end: Math.max(0, Math.min(text.length, range.end)),
    }))
    .filter((range) => range.end > range.start)
    .sort((a, b) => a.start - b.start);

  const merged: TextRange[] = [];
  for (const range of sorted) {
    const previous = merged[merged.length - 1];
    if (previous && range.start <= previous.end) previous.end = Math.max(previous.end, range.end);
    else merged.push({ ...range });
  }

  const segments: HighlightSegment[] = [];
  let cursor = 0;
  for (const range of merged) {
    if (range.start > cursor) segments.push({ text: text.slice(cursor, range.start), highlight: false });
    segments.push({ text: text.slice(range.start, range.end), highlight: true });
    cursor = range.end;
  }
  if (cursor < text.length) segments.push({ text: text.slice(cursor), highlight: false });
  return segments;
}

/** Convenience wrapper: segments for rendering plus whether the quote was found. */
export function highlightQuote(
  text: string,
  quote: string | null | undefined,
): { segments: HighlightSegment[]; found: boolean } {
  const ranges = quote ? findQuoteRanges(text, quote) : [];
  return { segments: buildHighlightSegments(text, ranges), found: ranges.length > 0 };
}
