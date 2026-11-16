/**
 * Fixed terms per UI language.
 *
 * - Hungarian: one term for artificial intelligence, "MI" (mesterséges intelligencia), as in the
 *   Hungarian text of the EU AI Act ("MI-rendszer") and in the backend's DOCX export. "AI" must
 *   not appear in a Hungarian UI string, so a screen never shows both words for the same thing.
 * - Hindi and Marathi: "AI" stays "AI" (never एआई / एआय or a spelled-out translation), and the
 *   brand names Verdictum and Claude stay in Latin script wherever the English text has them.
 * - Hindi legal terms follow the glossary in docs/translations.md (DESIGN 4.1): अधिवक्ता for
 *   lawyer, मामला for case, दस्तावेज़ for document, मसौदा for draft, चेक for cheque.
 * - Marathi legal terms follow the same glossary: वकील for lawyer (oblique वकिलां-), प्रकरण for
 *   case, दस्तऐवज for document, मसुदा for draft, धनादेश for cheque, फिर्याद for complaint,
 *   न्यायालय for court, पृष्ठ for page; formal address आपण.
 * - Sentence ends: Marathi uses the full stop "." (as English), never the danda; Hindi uses the
 *   danda "।" (product owner, 2026-10-21).
 */
import { describe, expect, it } from 'vitest';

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

const english = entries('en');

describe('Hungarian terminology', () => {
  it('uses "MI", never "AI", in Hungarian UI strings', () => {
    const hungarian = [...entries('hu')];
    expect(hungarian.length).toBeGreaterThan(100);
    const offending = hungarian.filter(([, text]) => /\bAI\b/.test(text)).map(([key]) => key);
    expect(offending).toEqual([]);
    expect(hungarian.some(([, text]) => /\bMI\b/.test(text))).toBe(true);
  });
});

for (const language of ['hi', 'mr'] as const) {
  describe(`[${language}] terminology`, () => {
    const translated = entries(language);

    it(`[${language}] keeps "AI" as "AI"`, () => {
      expect(translated.size).toBeGreaterThan(100);
      const transliterated = [...translated]
        .filter(([, text]) => /एआई|एआय|ए\.आई\.|कृत्रिम बुद्धि/.test(text))
        .map(([key]) => key);
      expect(transliterated).toEqual([]);
      const lost = [...english]
        .filter(([key, text]) => /\bAI\b/.test(text) && translated.has(key) && !/\bAI\b/.test(translated.get(key)!))
        .map(([key]) => key);
      expect(lost).toEqual([]);
    });

    it(`[${language}] keeps the brand names Verdictum and Claude untranslated`, () => {
      const missing: string[] = [];
      for (const [key, text] of english) {
        const target = translated.get(key);
        if (target === undefined) continue;
        for (const brand of ['Verdictum', 'Claude']) {
          if (text.includes(brand) && !target.includes(brand)) missing.push(`${key} (${brand})`);
        }
      }
      expect(missing).toEqual([]);
    });
  });
}

describe('[hi] legal terms', () => {
  const hindi = entries('hi');

  it.each([
    ['common:roles.lawyer', 'अधिवक्ता'],
    ['common:nav.cases', 'मामले'],
    ['documents:title', 'दस्तावेज़'],
    ['drafts:title', 'मसौदे'],
    ['common:ai_review_notice', 'अधिवक्ता'],
    ['qa:examples_in.dishonour', 'चेक'],
    ['templates:starter.title', 'अधिवक्ता'],
  ])('[hi] %s uses %s', (key, term) => {
    expect(hindi.get(key)).toContain(term);
  });

  it('[hi] uses the formal address (आप), never तुम or तू', () => {
    const informal = [...hindi].filter(([, text]) => /(^|[\s(“])(तुम|तू|तुम्हारा|तुम्हें|तेरा)([\s,.।?!”)]|$)/.test(text));
    expect(informal.map(([key]) => key)).toEqual([]);
    expect([...hindi].some(([, text]) => /आप/.test(text))).toBe(true);
  });
});

describe('[mr] legal terms', () => {
  const marathi = entries('mr');

  it.each([
    ['common:roles.lawyer', 'वकील'],
    ['common:nav.cases', 'प्रकरणे'],
    ['documents:title', 'दस्तऐवज'],
    ['drafts:title', 'मसुदे'],
    ['common:ai_review_notice', 'वकिलां'],
    ['qa:examples_in.dishonour', 'धनादेश'],
    ['drafts:new.instructions_placeholder_in', 'फिर्याद'],
    ['templates:starter.text', 'न्यायालय'],
    ['templates:starter.title', 'वकिलां'],
    ['documents:page_label', 'पृष्ठ'],
  ])('[mr] %s uses %s', (key, term) => {
    expect(marathi.get(key)).toContain(term);
  });

  it('[mr] uses the formal address (आपण), never तू or तुम्ही', () => {
    const informal = [...marathi].filter(([, text]) =>
      /(^|[\s(“])(तू|तुम्ही|तुमचा|तुमची|तुमचे|तुमच्या|तुम्हाला|तुम्हांला|तुझा|तुझी|तुझे|तुझ्या|तुला)([\s,.।?!”)]|$)/.test(text),
    );
    expect(informal.map(([key]) => key)).toEqual([]);
    expect([...marathi].some(([, text]) => /आपण|आपल्या/.test(text))).toBe(true);
  });
});

describe('Devanagari sentence ends', () => {
  const DANDAS = /[\u0964\u0965]/;
  /** A full stop right after a Devanagari letter or sign, at the end of the text or before a space. */
  const DEVANAGARI_FULL_STOP = /[\u0900-\u0963]\.(\s|$)/;

  it('[mr] ends sentences with the full stop, never with the danda or double danda', () => {
    const marathi = [...entries('mr')];
    expect(marathi.length).toBeGreaterThan(100);
    expect(marathi.filter(([, text]) => DANDAS.test(text)).map(([key]) => key)).toEqual([]);
    expect(marathi.filter(([, text]) => DEVANAGARI_FULL_STOP.test(text)).length).toBeGreaterThan(100);
  });

  it('[hi] keeps the danda as its sentence end', () => {
    const hindi = [...entries('hi')];
    expect(hindi.filter(([, text]) => text.includes('\u0964')).length).toBeGreaterThan(100);
  });
});
