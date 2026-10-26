/**
 * UI labels for selectors, read from the application's own locale bundles
 * (`src/i18n/locales/<lang>/<namespace>.json`). Specs select elements by accessible name; reading
 * the names from the bundles keeps them in sync with the app in either UI language instead of
 * duplicating strings here. A renamed or removed key fails loudly instead of producing a silent
 * mismatch.
 *
 * The UI language of a run comes from `E2E_LANG` (`en`, the default, `hu`, `hi` or `mr`; which
 * ones a run may use depends on the demo firm, see `firm.ts`); {@link tr} uses it unless a
 * language is passed explicitly.
 */
import { readFileSync } from 'node:fs';

export type Language = 'en' | 'hu' | 'hi' | 'mr';
export const LANGUAGES: readonly Language[] = ['en', 'hu', 'hi', 'mr'];

export function isLanguage(value: unknown): value is Language {
  return typeof value === 'string' && (LANGUAGES as readonly string[]).includes(value);
}

/** Parses `E2E_LANG`; anything other than empty or one of {@link LANGUAGES} is a configuration error. */
function parseLanguage(value: string | undefined): Language {
  const normalized = (value ?? '').trim().toLowerCase();
  if (normalized === '') return 'en';
  if (isLanguage(normalized)) return normalized;
  throw new Error(`Unsupported E2E_LANG "${value}": use "en" (default), "hu", "hi" or "mr"`);
}

/** UI language of this run (`E2E_LANG`, default English, the app's default language). */
export const RUN_LANGUAGE: Language = parseLanguage(process.env.E2E_LANG);

/**
 * The other UI language per run language (the one the Hungarian firm's "switched language"
 * screenshot shows): English and Hungarian swap, Hindi and Marathi switch to English.
 */
export const OTHER_LANGUAGES: Readonly<Record<Language, Language>> = { en: 'hu', hu: 'en', hi: 'en', mr: 'en' };
export const OTHER_LANGUAGE: Language = OTHER_LANGUAGES[RUN_LANGUAGE];

/**
 * Browser locale per UI language (`navigator.language`, `--lang`; matches the app's `Intl` locale:
 * Marathi with Latin digits in the app, `mr-IN` for the browser).
 */
export const BROWSER_LOCALE: Readonly<Record<Language, string>> = {
  en: 'en-GB',
  hu: 'hu-HU',
  hi: 'hi-IN',
  mr: 'mr-IN',
};

const LOCALES_DIR = new URL('../../src/i18n/locales/', import.meta.url);
const NAMESPACE_PATTERN = /^[a-z]+$/;
const bundles = new Map<string, Record<string, unknown>>();

function bundle(language: Language, namespace: string): Record<string, unknown> {
  if (!NAMESPACE_PATTERN.test(namespace)) throw new Error(`Invalid i18n namespace: ${namespace}`);
  const cacheKey = `${language}/${namespace}`;
  let data = bundles.get(cacheKey);
  if (!data) {
    const file = new URL(`${language}/${namespace}.json`, LOCALES_DIR);
    data = JSON.parse(readFileSync(file, 'utf8')) as Record<string, unknown>;
    bundles.set(cacheKey, data);
  }
  return data;
}

/**
 * Translation of `namespace:dotted.key` (namespace defaults to `common`), with i18next-style
 * `{{name}}` interpolation, in the run's UI language unless `language` is given. Plural keys are
 * not resolved: use the concrete `_one`/`_other` key.
 */
export function tr(
  key: string,
  values: Record<string, string | number> = {},
  language: Language = RUN_LANGUAGE,
): string {
  const separator = key.indexOf(':');
  const namespace = separator >= 0 ? key.slice(0, separator) : 'common';
  const path = separator >= 0 ? key.slice(separator + 1) : key;
  let node: unknown = bundle(language, namespace);
  for (const part of path.split('.')) {
    node = node !== null && typeof node === 'object' ? (node as Record<string, unknown>)[part] : undefined;
  }
  if (typeof node !== 'string') throw new Error(`Missing translation "${language}:${namespace}:${path}"`);
  return node.replace(/\{\{\s*(\w+)\s*\}\}/g, (match: string, name: string) =>
    name in values ? String(values[name]) : match,
  );
}

/** Escapes a string for literal use inside a `RegExp`. */
export function escapeRegExp(value: string): string {
  return value.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
}
