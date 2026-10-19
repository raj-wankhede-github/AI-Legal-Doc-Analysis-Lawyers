/**
 * Guards translation completeness for every namespace: Hungarian and English must define the
 * exact same keys, with non-empty string values and identical interpolation placeholders.
 * Feature agents extending any namespace must update both languages or this test fails.
 */
import { describe, expect, it } from 'vitest';
import i18n, { DEFAULT_LANGUAGE, NAMESPACES } from '../index';

type Json = string | number | boolean | null | Json[] | { [key: string]: Json };

const modules = import.meta.glob<{ default: Json }>('../locales/*/*.json', { eager: true });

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

const all = bundles();
const LANGUAGES = ['hu', 'en'] as const;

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
  'network_error',
  'timeout',
  'unknown',
];

describe('i18n resources', () => {
  it.each(LANGUAGES)('%s provides every namespace and nothing else', (language) => {
    expect(Object.keys(all[language] ?? {}).sort()).toEqual([...NAMESPACES].sort());
  });

  it.each(NAMESPACES)('namespace "%s" has identical key sets in hu and en', (namespace) => {
    const hu = [...flatten(all['hu']?.[namespace] ?? {}).keys()].sort();
    const en = [...flatten(all['en']?.[namespace] ?? {}).keys()].sort();
    expect(hu.length).toBeGreaterThan(0);
    expect(en).toEqual(hu);
  });

  it.each(NAMESPACES)('namespace "%s" only has non-empty strings with matching placeholders', (namespace) => {
    const hu = flatten(all['hu']?.[namespace] ?? {});
    const en = flatten(all['en']?.[namespace] ?? {});
    for (const [key, huValue] of hu) {
      const enValue = en.get(key);
      expect(typeof huValue, `hu ${namespace}:${key} must be a string`).toBe('string');
      expect(typeof enValue, `en ${namespace}:${key} must be a string`).toBe('string');
      expect((huValue as string).trim(), `hu ${namespace}:${key} is empty`).not.toBe('');
      expect((enValue as string).trim(), `en ${namespace}:${key} is empty`).not.toBe('');
      expect(placeholders(enValue as string), `placeholders differ for ${namespace}:${key}`).toEqual(
        placeholders(huValue as string),
      );
    }
  });

  it('translates every required error code in both languages', () => {
    for (const language of LANGUAGES) {
      const errors = all[language]?.['errors'] as Record<string, Json> | undefined;
      for (const code of REQUIRED_ERROR_CODES) {
        expect(typeof errors?.[code], `${language} errors:${code}`).toBe('string');
      }
    }
  });

  it('registers all bundles with i18next and defaults to English', () => {
    for (const language of LANGUAGES) {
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
