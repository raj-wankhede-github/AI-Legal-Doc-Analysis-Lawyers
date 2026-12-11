/**
 * Guards translation completeness for every namespace: each translation (hu, hi, mr) must define
 * exactly the keys of the English bundle, with non-empty string values and identical
 * interpolation placeholders. Feature agents extending any namespace must update every language
 * or this test fails.
 *
 * Hindi and Marathi must also be written in Devanagari: every string contains a Devanagari letter
 * unless its English text has no letters, or the key is in {@link LATIN_ALLOWED_KEYS}.
 *
 * Test names start with the language (`[en]`, `[hu]`, `[hi]`, `[mr]`), so the package that owns a
 * bundle can run its own cases (`vitest run parity -t "\[mr\]"`). The check that all four bundles
 * exist is named "[mr] bundle present": the Marathi bundle is the one added separately.
 */
import { describe, expect, it } from 'vitest';
import i18n, { DEFAULT_LANGUAGE, NAMESPACES } from '../index';

type Json = string | number | boolean | null | Json[] | { [key: string]: Json };

// Cast, not `import.meta.glob<T>(…)`: Vitest's module cache skips only sources containing
// `import.meta.glob(`, so the bundle list is never a stale cached one.
const modules = import.meta.glob('../locales/*/*.json', { eager: true }) as Record<string, { default: Json }>;

function bundles(): Record<string, Record<string, Json>> {
  const result: Record<string, Record<string, Json>> = {};
  for (const [path, module] of Object.entries(modules)) {
    const match = /locales\/([a-z]{2})\/([a-z_]+)\.json$/.exec(path);
    if (!match?.[1] || !match[2]) throw new Error(`Unexpected locale file path: ${path}`);
    result[match[1]] ??= {};
    result[match[1]]![match[2]] = module.default;
  }
  return result;
}

function flatten(value: Json, prefix = '', out: Map<string, unknown> = new Map()): Map<string, unknown> {
  if (value !== null && typeof value === 'object' && !Array.isArray(value)) {
    for (const [key, child] of Object.entries(value)) flatten(child, prefix ? `${prefix}.${key}` : key, out);
  } else {
    out.set(prefix, value);
  }
  return out;
}

function placeholders(text: string): string[] {
  return [...text.matchAll(/\{\{\s*([\w.]+)\s*(?:,[^}]*)?\}\}/g)].map((m) => m[1] ?? '').sort();
}

/** The text without `{{placeholders}}` (their names are code, not language). */
function withoutPlaceholders(text: string): string {
  return text.replace(/\{\{[^}]*\}\}/g, '');
}

const all = bundles();
const ENGLISH = 'en';
const TRANSLATIONS = ['hu', 'hi', 'mr'] as const;
const DEVANAGARI_LANGUAGES = new Set<string>(['hi', 'mr']);

/** A Devanagari letter (independent vowels, consonants incl. nukta forms, additional letters). */
const DEVANAGARI_LETTER = /[\u0904-\u0939\u0958-\u0961\u0972-\u097f]/;
const ANY_LETTER = /\p{L}/u;

/**
 * Strings that may stay in Latin script in Hindi and Marathi: brand names, language names (each
 * language is listed by its own name), codes and abbreviations used as-is (MT, OCR, UTC, currency
 * codes, the version tag `v3`), placeholders whose English text is a proper name, a reference
 * number or an e-mail example, and download file names (kept ASCII so every file system and mail
 * filter accepts them).
 */
const LATIN_ALLOWED_KEYS = new Set<string>([
  'account:mfa.recovery_file_name',
  'common:app_name',
  'common:footer',
  'common:languages.en',
  'common:languages.hu',
  'common:languages_review_badge',
  'documents:ocr_badge',
  'documents:viewer.method.ocr',
  'documents:viewer.confidence',
  'admin:usage.period.range',
  'drafts:version_short',
  'drafts:version_select.option',
  'analysis:facts.currency_huf',
  'analysis:facts.currency_inr',
  'auth:login.email_placeholder',
  'auth:invite.full_name_placeholder',
  'admin:invitations.email_placeholder',
  'cases:form.title_placeholder_in',
  'cases:form.reference_no_placeholder',
  'cases:form.reference_no_placeholder_in',
  // Court papers of the India profile are printed in English: the examples show the printed form.
  'account:advocate_profile.name_placeholder',
  'account:advocate_profile.designation_placeholder',
  'account:advocate_profile.enrolment_no_placeholder',
]);

/** Error codes the UI must be able to translate (spec §5 + AI/upload/admin codes). */
const REQUIRED_ERROR_CODES = [
  'not_authenticated',
  'session_expired',
  'invalid_credentials',
  'too_many_attempts',
  'rate_limited',
  'csrf_failed',
  'origin_rejected',
  'forbidden',
  'mfa_required',
  'mfa_enrollment_required',
  'not_found',
  'validation_error',
  'conflict',
  'ai_budget_exceeded',
  'ai_unavailable',
  'file_too_large',
  'unsupported_file_type',
  'internal_error',
  'ai_refused',
  'ai_output_truncated',
  'ai_misconfigured',
  'ai_request_failed',
  'version_conflict',
  'last_owner',
  'last_admin',
  'pdf_encrypted',
  'macro_not_allowed',
  'archive_suspicious',
  'too_many_pages',
  'mfa_required_by_firm',
  'weak_password',
  'account_changed',
  'account_limit_reached',
  'network_error',
  'timeout',
  'unknown',
];

describe('[mr] bundle present', () => {
  it('[mr] bundle present: exactly the en, hu, hi and mr bundles exist', () => {
    expect(Object.keys(all).sort()).toEqual(['en', 'hi', 'hu', 'mr']);
  });
});

describe('[en] English bundle (the reference)', () => {
  it('[en] provides every namespace and nothing else', () => {
    expect(Object.keys(all[ENGLISH] ?? {}).sort()).toEqual([...NAMESPACES].sort());
  });

  it.each(NAMESPACES)('[en] namespace "%s" only has non-empty strings', (namespace) => {
    const en = flatten(all[ENGLISH]?.[namespace] ?? {});
    expect(en.size).toBeGreaterThan(0);
    for (const [key, value] of en) {
      expect(typeof value, `en ${namespace}:${key} must be a string`).toBe('string');
      expect((value as string).trim(), `en ${namespace}:${key} is empty`).not.toBe('');
    }
  });

  it('[en] translates every required error code', () => {
    const errors = all[ENGLISH]?.['errors'] as Record<string, Json> | undefined;
    for (const code of REQUIRED_ERROR_CODES) expect(typeof errors?.[code], `en errors:${code}`).toBe('string');
  });

  it('[en] [hu] registers the bundled languages with i18next and defaults to English', () => {
    for (const language of [ENGLISH, 'hu']) {
      for (const namespace of NAMESPACES) {
        expect(i18n.hasResourceBundle(language, namespace)).toBe(true);
      }
    }
    expect(DEFAULT_LANGUAGE).toBe('en');
    expect(i18n.options.fallbackLng).toEqual(['en']);
    expect(i18n.t('nav.cases', { lng: 'hu' })).toBe('Ügyek');
    expect(i18n.t('nav.cases', { lng: 'en' })).toBe('Cases');
  });
});

for (const language of TRANSLATIONS) {
  describe(`[${language}] bundle parity with en`, () => {
    it(`[${language}] provides every namespace and nothing else`, () => {
      expect(Object.keys(all[language] ?? {}).sort()).toEqual([...NAMESPACES].sort());
    });

    it.each(NAMESPACES)(`[${language}] namespace "%s" has the same keys as en`, (namespace) => {
      const translated = [...flatten(all[language]?.[namespace] ?? {}).keys()].sort();
      const en = [...flatten(all[ENGLISH]?.[namespace] ?? {}).keys()].sort();
      expect(translated.length).toBeGreaterThan(0);
      expect(translated).toEqual(en);
    });

    it.each(NAMESPACES)(
      `[${language}] namespace "%s" only has non-empty strings with the placeholders of en`,
      (namespace) => {
        const translated = flatten(all[language]?.[namespace] ?? {});
        const en = flatten(all[ENGLISH]?.[namespace] ?? {});
        expect(translated.size).toBeGreaterThan(0);
        for (const [key, value] of translated) {
          const enValue = en.get(key);
          expect(typeof value, `${language} ${namespace}:${key} must be a string`).toBe('string');
          expect((value as string).trim(), `${language} ${namespace}:${key} is empty`).not.toBe('');
          if (typeof enValue !== 'string') continue; // reported by the key-set test
          expect(placeholders(value as string), `placeholders differ for ${language} ${namespace}:${key}`).toEqual(
            placeholders(enValue),
          );
        }
      },
    );

    it(`[${language}] translates every required error code`, () => {
      const errors = all[language]?.['errors'] as Record<string, Json> | undefined;
      for (const code of REQUIRED_ERROR_CODES) {
        expect(typeof errors?.[code], `${language} errors:${code}`).toBe('string');
      }
    });

    if (DEVANAGARI_LANGUAGES.has(language)) {
      it.each(NAMESPACES)(`[${language}] namespace "%s" is written in Devanagari`, (namespace) => {
        const translated = flatten(all[language]?.[namespace] ?? {});
        const en = flatten(all[ENGLISH]?.[namespace] ?? {});
        expect(translated.size).toBeGreaterThan(0);
        const latinOnly: string[] = [];
        for (const [key, value] of translated) {
          const enValue = en.get(key);
          if (typeof value !== 'string' || typeof enValue !== 'string') continue;
          if (LATIN_ALLOWED_KEYS.has(`${namespace}:${key}`)) continue;
          if (!ANY_LETTER.test(withoutPlaceholders(enValue))) continue;
          if (!DEVANAGARI_LETTER.test(withoutPlaceholders(value))) latinOnly.push(`${namespace}:${key} = ${value}`);
        }
        expect(latinOnly).toEqual([]);
      });
    }
  });
}

describe('Devanagari check helpers', () => {
  it('only lists keys that exist in the English bundle', () => {
    for (const entry of LATIN_ALLOWED_KEYS) {
      const [namespace, key] = entry.split(':') as [string, string];
      expect(flatten(all[ENGLISH]?.[namespace] ?? {}).has(key), entry).toBe(true);
    }
  });

  it('recognises Devanagari letters and ignores placeholders', () => {
    expect(DEVANAGARI_LETTER.test('मामले')).toBe(true);
    expect(DEVANAGARI_LETTER.test('२०२६ । ॥')).toBe(false); // digits and dandas are not letters
    expect(DEVANAGARI_LETTER.test(withoutPlaceholders('{{count}} दस्तावेज़'))).toBe(true);
    expect(ANY_LETTER.test(withoutPlaceholders('{{current}} / {{total}}'))).toBe(false);
    expect(DEVANAGARI_LETTER.test('Cases')).toBe(false);
  });
});
