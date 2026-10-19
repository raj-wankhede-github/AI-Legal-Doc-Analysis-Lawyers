/**
 * One Hungarian term for artificial intelligence: "MI" (mesterséges intelligencia), as in the
 * Hungarian text of the EU AI Act ("MI-rendszer") and in the backend's DOCX export. "AI" must not
 * appear in a Hungarian UI string, so a screen never shows both words for the same thing.
 */
import { describe, expect, it } from 'vitest';

type Json = string | number | boolean | null | Json[] | { [key: string]: Json };

const modules = import.meta.glob<{ default: Json }>('../locales/hu/*.json', { eager: true });

function strings(value: Json, prefix: string, out: [string, string][]): [string, string][] {
  if (typeof value === 'string') out.push([prefix, value]);
  else if (Array.isArray(value)) value.forEach((item, index) => strings(item, `${prefix}[${index}]`, out));
  else if (value !== null && typeof value === 'object') {
    for (const [key, child] of Object.entries(value)) strings(child, prefix ? `${prefix}.${key}` : key, out);
  }
  return out;
}

describe('Hungarian terminology', () => {
  it('uses "MI", never "AI", in Hungarian UI strings', () => {
    const entries = Object.entries(modules).flatMap(([path, module]) =>
      strings(module.default, path.replace(/^.*\/hu\//, 'hu/'), []),
    );
    expect(entries.length).toBeGreaterThan(100);
    const offending = entries.filter(([, text]) => /\bAI\b/.test(text)).map(([key]) => key);
    expect(offending).toEqual([]);
    expect(entries.some(([, text]) => /\bMI\b/.test(text))).toBe(true);
  });
});
