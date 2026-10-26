import { readFileSync } from 'node:fs';
import { resolve } from 'node:path';
import { describe, expect, it } from 'vitest';
import { makeFirm, makeIndiaFirm } from '../../test/fixtures';
import { profileContext } from '../auth';
import { isContentLanguage, isLegalProfile, LEGAL_PROFILE_SPECS, LEGAL_PROFILES, type LegalProfile } from '../types';

describe('content languages and legal profiles', () => {
  it('accepts exactly the four content language codes', () => {
    for (const code of ['hu', 'en', 'hi', 'mr']) expect(isContentLanguage(code)).toBe(true);
    for (const value of ['', 'HU', 'de', 'hin', 'hun+eng', 'mr ', null, undefined, 1, ['hi']]) {
      expect(isContentLanguage(value)).toBe(false);
    }
  });

  it('accepts exactly the two legal profiles', () => {
    expect(LEGAL_PROFILES).toEqual(['hu', 'in']);
    expect(isLegalProfile('in')).toBe(true);
    expect(isLegalProfile('IN')).toBe(false);
    expect(isLegalProfile('en')).toBe(false);
  });

  it('selects the Indian texts (`*_in` keys) for India-profile firms only', () => {
    expect(profileContext(makeIndiaFirm())).toBe('in');
    expect(profileContext(makeFirm())).toBeUndefined();
    expect(profileContext(undefined)).toBeUndefined();
    expect(profileContext(null)).toBeUndefined();
  });
});

/** `PROFILES` of the backend registry (`verdictum/languages.py`), read as text (Vitest runs in `frontend/`). */
function backendProfile(code: LegalProfile): Record<string, string> {
  const source = readFileSync(resolve(process.cwd(), '../backend/verdictum/languages.py'), 'utf8');
  const block = new RegExp(`"${code}": ProfileSpec\\(([\\s\\S]*?)\\n {4}\\),`).exec(source)?.[1];
  if (!block) throw new Error(`profile ${code} not found in languages.py`);
  const fields: Record<string, string> = {};
  for (const match of block.matchAll(/^\s*(\w+)=(.+?),?$/gm)) fields[match[1]!] = match[2]!;
  return fields;
}

function tuple(value: string | undefined): string[] {
  return [...(value ?? '').matchAll(/"([a-z]{2})"/g)].map((match) => match[1]!);
}

describe('LEGAL_PROFILE_SPECS mirrors the backend registry', () => {
  it.each(LEGAL_PROFILES)('profile %s', (code) => {
    const backend = backendProfile(code);
    const spec = LEGAL_PROFILE_SPECS[code];
    expect(spec.document_languages).toEqual(tuple(backend['document_languages']));
    expect(spec.output_languages).toEqual(tuple(backend['output_languages']));
    expect(spec.default_content_language).toBe(tuple(backend['default_content_language'])[0]);
    expect(String(spec.vision_fallback_default)).toBe(backend['vision_fallback_default']?.toLowerCase());
  });

  it('matches the firm fixtures', () => {
    expect(makeFirm().document_languages).toEqual(LEGAL_PROFILE_SPECS.hu.document_languages);
    expect(makeIndiaFirm().output_languages).toEqual(LEGAL_PROFILE_SPECS.in.output_languages);
  });
});
