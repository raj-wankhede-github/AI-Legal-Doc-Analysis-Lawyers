import { describe, expect, it } from 'vitest';
import {
  buildHighlightSegments,
  decodeBasicEntities,
  findQuoteRanges,
  highlightQuote,
  normalizeForMatch,
  normalizeWithMap,
} from '../highlight';

function highlightedTexts(text: string, quote: string): string[] {
  return highlightQuote(text, quote)
    .segments.filter((segment) => segment.highlight)
    .map((segment) => segment.text);
}

const CONTRACT =
  '4.2. A Megrendelő köteles a vállalkozói díjat a teljesítésigazolás kézhezvételétől számított 30 napon belül megfizetni.';

describe('normalizeWithMap', () => {
  it('casefolds, unifies quotes and dashes, collapses whitespace and trims', () => {
    expect(normalizeWithMap('  „Építő–Mester”\n\t KFT.  ').text).toBe('"építő-mester" kft.');
  });

  it('maps every normalised character back to a valid original offset', () => {
    const input = 'Ár:\u00a0 1\u00ad000 Ft — „fix”';
    const { text, starts, ends } = normalizeWithMap(input);
    expect(starts).toHaveLength(text.length);
    expect(ends).toHaveLength(text.length);
    starts.forEach((start, i) => {
      expect(start).toBeGreaterThanOrEqual(0);
      expect(ends[i]).toBeGreaterThan(start);
      expect(ends[i]).toBeLessThanOrEqual(input.length);
    });
  });

  it('composes decomposed (NFD) Hungarian accents', () => {
    const decomposed = 'Megrendelo\u030b te\u0301rti'; // ő and é as base + combining mark
    expect(normalizeForMatch(decomposed)).toBe(normalizeForMatch('Megrendelő térti'));
  });

  it('joins line-break hyphenation and drops soft hyphens', () => {
    expect(normalizeWithMap('kötele-\nzettség').text).toBe('kötelezettség');
    expect(normalizeWithMap('kötele\u00adzettség').text).toBe('kötelezettség');
  });
});

describe('findQuoteRanges / highlightQuote', () => {
  it('highlights an exact Hungarian quote', () => {
    expect(highlightedTexts(CONTRACT, 'köteles a vállalkozói díjat')).toEqual(['köteles a vállalkozói díjat']);
  });

  it('matches across case, whitespace and line-break differences and returns the original slice', () => {
    const text = 'A MEGRENDELŐ\nköteles   a vállalkozói\ndíjat megfizetni.';
    expect(highlightedTexts(text, 'Megrendelő köteles a vállalkozói díjat')).toEqual([
      'MEGRENDELŐ\nköteles   a vállalkozói\ndíjat',
    ]);
  });

  it('matches typographic Hungarian quotes against straight quotes', () => {
    const text = 'a „Lakóház Beruházó Zrt.” (a továbbiakban: Megrendelő)';
    expect(highlightedTexts(text, '"Lakóház Beruházó Zrt."')).toEqual(['„Lakóház Beruházó Zrt.”']);
  });

  it('matches NFD text with a precomposed quote and highlights the full decomposed characters', () => {
    const text = 'A te\u0301nyálla\u0301s szerint a hiba ja\u0301vítása elmaradt.';
    const [highlight] = highlightedTexts(text, 'tényállás szerint');
    expect(highlight).toBe('te\u0301nyálla\u0301s szerint');
  });

  it('matches across line-break hyphenation in the source', () => {
    const text = 'A Vállalkozó teljesítési kötele-\nzettségét határidőben teljesítette.';
    expect(highlightedTexts(text, 'teljesítési kötelezettségét')).toEqual(['teljesítési kötele-\nzettségét']);
  });

  it('matches different dash characters', () => {
    expect(highlightedTexts('A 2024–2025. évi díjak', '2024-2025. évi')).toEqual(['2024–2025. évi']);
  });

  it('decodes HTML entities emitted in the quote', () => {
    expect(decodeBasicEntities('Építő &amp; Társa &#8222;x&#x201D; &bogus;')).toBe('Építő & Társa „x” &bogus;');
    expect(highlightedTexts('Felek: Építő & Társa Kft.', 'Építő &amp; Társa')).toEqual(['Építő & Társa']);
  });

  it('highlights each fragment of an abridged quote in order', () => {
    expect(highlightedTexts(CONTRACT, 'A Megrendelő köteles … 30 napon belül megfizetni')).toEqual([
      'A Megrendelő köteles',
      '30 napon belül megfizetni',
    ]);
    expect(highlightedTexts(CONTRACT, 'a vállalkozói díjat [...] kézhezvételétől számított')).toEqual([
      'a vállalkozói díjat',
      'kézhezvételétől számított',
    ]);
  });

  it('reports not found and leaves the text intact when the quote is absent', () => {
    const result = highlightQuote(CONTRACT, 'a Megrendelő 60 napon belül köteles fizetni');
    expect(result.found).toBe(false);
    expect(result.segments).toEqual([{ text: CONTRACT, highlight: false }]);
  });

  it('ignores short abridged fragments that would be ambiguous', () => {
    expect(findQuoteRanges(CONTRACT, 'díjat … nem szerepel ilyen szöveg')).toEqual([]);
  });

  it('treats empty or missing quotes as nothing to highlight', () => {
    expect(highlightQuote(CONTRACT, '').found).toBe(false);
    expect(highlightQuote(CONTRACT, null).segments).toEqual([{ text: CONTRACT, highlight: false }]);
    expect(findQuoteRanges('', 'x')).toEqual([]);
  });

  it('keeps markup-like document text as plain text segments', () => {
    const text = 'Megjegyzés: <script>alert(1)</script> a díj 100 000 Ft.';
    const { segments } = highlightQuote(text, '<script>alert(1)</script>');
    expect(segments.map((s) => s.text).join('')).toBe(text);
    expect(segments.find((s) => s.highlight)?.text).toBe('<script>alert(1)</script>');
  });
});

describe('buildHighlightSegments', () => {
  it('merges overlapping ranges, clamps out-of-bounds ranges and preserves the text', () => {
    const text = 'abcdefghij';
    const segments = buildHighlightSegments(text, [
      { start: 2, end: 5 },
      { start: 4, end: 7 },
      { start: 8, end: 50 },
      { start: -3, end: 0 },
    ]);
    expect(segments).toEqual([
      { text: 'ab', highlight: false },
      { text: 'cdefg', highlight: true },
      { text: 'h', highlight: false },
      { text: 'ij', highlight: true },
    ]);
    expect(segments.map((s) => s.text).join('')).toBe(text);
  });
});
