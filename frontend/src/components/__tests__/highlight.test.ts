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

describe('Devanagari (Hindi and Marathi) quotes', () => {
  // Pairs computed with the backend's `normalize_for_match` (verification.py), which this module mirrors.
  it.each([
    ['धनादेश क्रमांक ००४५१२ दिनांक १४.०९.२०२६', 'धनादेश क्रमांक 004512 दिनांक 14.09.2026'],
    ['\u0958\u093e\u0928\u0942\u0928\u0940', 'कानूनी'], // precomposed QA
    ['\u0915\u093c\u093e\u0928\u0942\u0928\u0940', 'कानूनी'], // KA + nukta
    ['\u0905\u092a\u0941\u0931\u094d\u092f\u093e', 'अपुर्या'], // ऱ -> र
    ['\u0932\u0921\u093c\u0915\u093f\u092f\u093e\u0901', 'लडकियां'], // nukta, ँ -> ं
    ['\u0933\u093c', 'ळ'], // ळ + nukta (NFC: ऴ) -> ळ
    ['\u0929', 'न'], // ऩ -> न
    ['১২৩ ٤٥ １２', '123 45 12'], // Bengali, Arabic-Indic, fullwidth digits
    ['रु. ४,५०,०००/-', 'रु. 4,50,000/-'],
    ['Kötbér 1 500 000 Ft', 'kötbér 1 500 000 ft'], // Hungarian text is not folded
  ])('normalises %j like the backend', (input, expected) => {
    expect(normalizeForMatch(input)).toBe(expected);
  });

  it('highlights a Marathi quote with ASCII digits at the UTF-16 offsets of the Devanagari digits', () => {
    const text = 'बँकेच्या मेमोनुसार धनादेश क्रमांक ००४५१२ दिनांक १४.०९.२०२६ रोजी परत आला.';
    const ranges = findQuoteRanges(text, 'धनादेश क्रमांक 004512 दिनांक 14.09.2026');
    const start = text.indexOf('धनादेश');
    const end = text.indexOf(' रोजी');
    expect(ranges).toEqual([{ start, end }]);
    expect(text.slice(start, end)).toBe('धनादेश क्रमांक ००४५१२ दिनांक १४.०९.२०२६');
  });

  it('highlights a quote without nukta in text written with a nukta, including the nukta', () => {
    const text = 'प्रतिवादी ने \u0915\u093c\u093e\u0928\u0942\u0928\u0940 नोटिस की प्राप्ति स्वीकार की।';
    expect(highlightedTexts(text, 'ने कानूनी नोटिस की प्राप्ति')).toEqual([
      'ने \u0915\u093c\u093e\u0928\u0942\u0928\u0940 नोटिस की प्राप्ति',
    ]);
    // A precomposed QA (U+0958) in the quote matches too.
    expect(highlightedTexts(text, '\u0958\u093e\u0928\u0942\u0928\u0940 नोटिस')).toEqual([
      '\u0915\u093c\u093e\u0928\u0942\u0928\u0940 नोटिस',
    ]);
  });

  it('matches the eyelash ra (ऱ) and र spellings in both directions', () => {
    const withRra = 'धनादेश \u0905\u092a\u0941\u0931\u094d\u092f\u093e निधीमुळे वटला नाही.';
    expect(highlightedTexts(withRra, 'धनादेश अपुर्या निधीमुळे')).toEqual([
      'धनादेश \u0905\u092a\u0941\u0931\u094d\u092f\u093e निधीमुळे',
    ]);
    const withRa = 'धनादेश अपुर्या निधीमुळे वटला नाही.';
    expect(highlightedTexts(withRa, '\u0905\u092a\u0941\u0931\u094d\u092f\u093e निधीमुळे वटला')).toEqual([
      'अपुर्या निधीमुळे वटला',
    ]);
  });

  it('matches chandrabindu and anusvara spellings', () => {
    const text = 'सभी \u0932\u0921\u093c\u0915\u093f\u092f\u093e\u0901 गवाह के रूप में उपस्थित थीं।';
    expect(highlightedTexts(text, 'सभी लडकियां गवाह के रूप में')).toEqual([
      'सभी \u0932\u0921\u093c\u0915\u093f\u092f\u093e\u0901 गवाह के रूप में',
    ]);
  });

  it('ignores direction marks and bidi controls like the backend verifier', () => {
    const text = 'बँकेच्या मेमोनुसार धनादेश क्रमांक ००४५१२ दिनांक १४.०९.२०२६ रोजी परत आला.';
    for (const mark of ['‎', '‏', '؜', '‪', '‮', '⁦', '⁩']) {
      expect(normalizeForMatch(`क्रमांक${mark} 004512`)).toBe('क्रमांक 004512');
      expect(highlightQuote(text, `धनादेश क्रमांक${mark} 004512 दिनांक`).found).toBe(true);
    }
  });

  it('keeps vowel signs and the virama with their letter at the edges of a highlight', () => {
    const text = 'हे प्रकरण पुणे येथील न्यायालयात प्रलंबित आहे.';
    const [range] = findQuoteRanges(text, 'न्यायालयात प्रलंबित');
    expect(range).toBeDefined();
    expect(text.slice(range?.start, range?.end)).toBe('न्यायालयात प्रलंबित');
    expect(highlightQuote(text, 'न्यायालयात प्रलंबित नाही').found).toBe(false);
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
