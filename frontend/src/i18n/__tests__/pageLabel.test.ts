import { beforeAll, describe, expect, it } from 'vitest';
import i18n, { ensureLanguageLoaded } from '../index';
import { displayPageLabel, parsePageLabel } from '../pageLabel';

const inLanguage =
  (language: string) =>
  (page: number): string =>
    i18n.getFixedT(language, 'documents')('page_label', { page });
const english = inLanguage('en');
const hungarian = inLanguage('hu');
const hindi = inLanguage('hi');
const marathi = inLanguage('mr');

beforeAll(async () => {
  await ensureLanguageLoaded('hi');
  await ensureLanguageLoaded('mr');
});

describe('parsePageLabel', () => {
  it('reads the page number of every stored PDF page label form', () => {
    expect(parsePageLabel('3. oldal')).toBe(3);
    expect(parsePageLabel('Page 12')).toBe(12);
    expect(parsePageLabel('पृष्ठ 7')).toBe(7);
    // Devanagari digits (the server writes Latin digits; accepted defensively).
    expect(parsePageLabel('पृष्ठ १२')).toBe(12);
    expect(parsePageLabel('पृष्ठ ०४')).toBe(4);
  });

  it('returns null for every other label', () => {
    for (const label of ['¶ 1–12', 'Page', 'page 3', 'Page 3 of 4', 'पृष्ठ', 'पृष्ठ3', 'पान 3', '3. oldal / 4', '']) {
      expect(parsePageLabel(label)).toBeNull();
    }
  });
});

describe('displayPageLabel', () => {
  it('shows stored PDF page labels in the UI language', () => {
    expect(displayPageLabel('1. oldal', english)).toBe('Page 1');
    expect(displayPageLabel('12. oldal', english)).toBe('Page 12');
    expect(displayPageLabel('3. oldal', hungarian)).toBe('3. oldal');
  });

  it('shows the labels of English, Hindi and Marathi documents in every UI language', () => {
    // An English document's page in the Hungarian UI, and the other way round.
    expect(displayPageLabel('Page 2', hungarian)).toBe('2. oldal');
    expect(displayPageLabel('Page 2', english)).toBe('Page 2');
    // A Hindi or Marathi document's page ("पृष्ठ N" is stored for both).
    expect(displayPageLabel('पृष्ठ 4', english)).toBe('Page 4');
    expect(displayPageLabel('पृष्ठ 4', hungarian)).toBe('4. oldal');
    expect(displayPageLabel('पृष्ठ 4', hindi)).toBe('पृष्ठ 4');
    expect(displayPageLabel('पृष्ठ 4', marathi)).toBe('पृष्ठ 4');
    // Latin digits in every UI language (no mixed digits on one screen).
    expect(displayPageLabel('पृष्ठ ४', marathi)).toBe('पृष्ठ 4');
    expect(displayPageLabel('3. oldal', hindi)).toBe('पृष्ठ 3');
    expect(displayPageLabel('Page 9', marathi)).toBe('पृष्ठ 9');
  });

  it('leaves every other label as stored', () => {
    for (const label of ['¶ 1–12', '¶ 4', 'oldal', '1. oldal / 4', 'x 1. oldal', '1.oldal', 'Page one', 'पृष्ठ क', '']) {
      expect(displayPageLabel(label, english)).toBe(label);
    }
  });
});
