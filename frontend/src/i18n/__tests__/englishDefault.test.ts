/**
 * English is the default interface language, and the interfaces translated from English (`en`,
 * `hi`, `mr`) show no Hungarian interface text: no Hungarian example names, dates or abbreviations
 * in placeholders, hints or notices (product owner, 2026-10-21). Only the Hungarian bundle is
 * Hungarian. Content (documents, AI output, Hungarian drafts) never comes from the bundles.
 *
 * Apart from the language menu's name of Hungarian in its own language, *Magyar*
 * (`common:languages.hu`, the same in every bundle, and free of the letters checked here), the one
 * Hungarian token the `en`, `hi` and `mr` bundles may contain is the missing-data marker of
 * Hungarian drafts, `[[HIÁNYZÓ: …]]`, and only as the Hungarian variant next to the marker of the
 * other languages, `[[MISSING: …]]` (see {@link ALLOWED_HUNGARIAN_TOKENS}).
 *
 * Test names start with the language (`[en]`, `[hi]`, `[mr]`), as in parity.test.ts.
 */
import { describe, expect, it, vi } from 'vitest';
import { DEFAULT_LANGUAGE, LANGUAGE_STORAGE_KEY, storedLanguage } from '../index';

type Json = string | number | boolean | null | Json[] | { [key: string]: Json };

// Cast, not `import.meta.glob<T>(…)`: Vitest's module cache skips only sources containing
// `import.meta.glob(`, so the bundle list is never a stale cached one.
const modules = import.meta.glob('../locales/*/*.json', { eager: true }) as Record<string, { default: Json }>;

function strings(value: Json, prefix: string, out: [string, string][]): [string, string][] {
  if (typeof value === 'string') out.push([prefix, value]);
  else if (Array.isArray(value)) value.forEach((item, index) => strings(item, `${prefix}[${index}]`, out));
  else if (value !== null && typeof value === 'object') {
    for (const [key, child] of Object.entries(value)) strings(child, prefix ? `${prefix}.${key}` : key, out);
  }
  return out;
}

/** `namespace:key` → text of one language's bundle. */
function entries(language: string): Map<string, string> {
  const result = new Map<string, string>();
  for (const [path, module] of Object.entries(modules)) {
    const match = new RegExp(`/locales/${language}/([a-z_]+)\\.json$`).exec(path);
    if (!match?.[1]) continue;
    for (const [key, text] of strings(module.default, '', [])) result.set(`${match[1]}:${key}`, text);
  }
  return result;
}

/** Letters of the Hungarian alphabet that English, Hindi and Marathi interface text never needs. */
const HUNGARIAN_LETTER = /[áéíóöőúüűÁÉÍÓÖŐÚÜŰ]/;

/** The marker Hungarian drafts contain; named in hints only next to {@link OTHER_LANGUAGES_MARKER}. */
const ALLOWED_HUNGARIAN_TOKENS = ['[[HIÁNYZÓ: …]]'] as const;
const OTHER_LANGUAGES_MARKER = '[[MISSING: …]]';

/**
 * Hungarian that needs no accented letter: company forms (Kft., Zrt., Nyrt., Bt., Kkt.), "kontra"
 * (versus), "pl." (e.g.), "oldal" (page) and Hungarian long dates (`2026. november 17.`).
 */
const HUNGARIAN_WORDS: readonly RegExp[] = [
  /\b(?:Kft|Zrt|Nyrt|Bt|Kkt)\b/,
  /\bkontra\b/i,
  /(?:^|[\s(])pl\.\s/,
  /\boldal\b/i,
  /\b\d{4}\. ?\p{L}+\.? \d{1,2}\./u,
];

function withoutAllowedTokens(text: string): string {
  return ALLOWED_HUNGARIAN_TOKENS.reduce((rest, token) => rest.split(token).join(''), text);
}

const NON_HUNGARIAN_UI = ['en', 'hi', 'mr'] as const;

for (const language of NON_HUNGARIAN_UI) {
  describe(`[${language}] no Hungarian interface text`, () => {
    const bundle = [...entries(language)];

    it(`[${language}] has no Hungarian letters outside the Hungarian-draft marker`, () => {
      expect(bundle.length).toBeGreaterThan(1000);
      const offending = bundle
        .filter(([, text]) => HUNGARIAN_LETTER.test(withoutAllowedTokens(text)))
        .map(([key, text]) => `${key} = ${text}`);
      expect(offending).toEqual([]);
    });

    it(`[${language}] names the Hungarian marker only as the variant of ${OTHER_LANGUAGES_MARKER}`, () => {
      const naming = bundle.filter(([, text]) => ALLOWED_HUNGARIAN_TOKENS.some((token) => text.includes(token)));
      const alone = naming.filter(([, text]) => !text.includes(OTHER_LANGUAGES_MARKER)).map(([key]) => key);
      expect(alone).toEqual([]);
    });

    it(`[${language}] has no Hungarian company forms, abbreviations or dates`, () => {
      const offending = bundle
        .filter(([, text]) => HUNGARIAN_WORDS.some((pattern) => pattern.test(withoutAllowedTokens(text))))
        .map(([key, text]) => `${key} = ${text}`);
      expect(offending).toEqual([]);
    });
  });
}

describe('Hungarian text check helpers', () => {
  it('recognise the Hungarian examples the English interface used to show', () => {
    expect(HUNGARIAN_LETTER.test('e.g. Építő-Mester Kft. v. Lakóház Beruházó Zrt.')).toBe(true);
    expect(HUNGARIAN_LETTER.test('Date of generation (e.g. 2026. október 17.)')).toBe(true);
    expect(HUNGARIAN_LETTER.test(withoutAllowedTokens('a [[HIÁNYZÓ: …]] marker'))).toBe(false);
    expect(HUNGARIAN_LETTER.test('e.g. Example Builders Ltd v. Sample Developments plc')).toBe(false);
    const matches = (text: string) => HUNGARIAN_WORDS.some((pattern) => pattern.test(text));
    expect(matches('e.g. Epito-Mester Kft. v. Lakohaz Zrt.')).toBe(true);
    expect(matches('pl. Ipari Gépház kontra Fémszerkezet')).toBe(true);
    expect(matches('generated on 2026. november 17.')).toBe(true);
    expect(matches('e.g. 17 October 2026')).toBe(false);
    expect(matches('Page 3 of the plc filing')).toBe(false);
  });

  it('the Hungarian bundle keeps its own Hungarian examples', () => {
    expect(entries('hu').get('cases:form.title_placeholder')).toBe('pl. Építő-Mester Kft. kontra Lakóház Beruházó Zrt.');
  });
});

describe('[en] default interface language', () => {
  it('[en] is English', () => {
    expect(DEFAULT_LANGUAGE).toBe('en');
  });

  it('[en] a Hungarian browser with nothing stored on this device starts in English', async () => {
    vi.spyOn(window.navigator, 'language', 'get').mockReturnValue('hu-HU');
    vi.spyOn(window.navigator, 'languages', 'get').mockReturnValue(['hu-HU', 'hu']);
    window.localStorage.removeItem(LANGUAGE_STORAGE_KEY);
    window.sessionStorage.clear();
    expect(navigator.language).toBe('hu-HU');
    expect(storedLanguage()).toBe('en');

    // Run the start-up of the i18n module again, as on a first visit: the browser language is not detected.
    vi.resetModules();
    const fresh = await import('../index');
    expect(fresh.default.language).toBe('en');
    expect(fresh.currentLanguage()).toBe('en');
    expect(document.documentElement.lang).toBe('en');
    expect(fresh.default.services.languageDetector).toBeFalsy();
  });
});
