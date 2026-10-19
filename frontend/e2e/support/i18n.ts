/**
 * UI labels for selectors, read from the application's own locale bundles
 * (`src/i18n/locales/<lang>/<namespace>.json`). Specs select elements by accessible name; reading
 * the names from the bundles keeps them in sync with the app instead of duplicating Hungarian
 * strings here. A renamed or removed key fails loudly instead of producing a silent mismatch.
 */
import { readFileSync } from 'node:fs';

export type Language = 'hu' | 'en';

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
 * `{{name}}` interpolation. Plural keys are not resolved: use the concrete `_one`/`_other` key.
 */
export function tr(key: string, values: Record<string, string | number> = {}, language: Language = 'hu'): string {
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
