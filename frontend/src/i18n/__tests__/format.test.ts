import { describe, expect, it } from 'vitest';
import { formatBytes, formatDate, formatDateTime, formatNumber, formatUsd, intlLocale, USD_DIGITS } from '../format';

/** Normalises the no-break / narrow no-break spaces Intl uses in Hungarian. */
const plain = (value: string): string => value.replace(/[\u00a0\u202f]/g, ' ');

/** Any Devanagari digit (०-९): Hindi and Marathi UI numbers must use Latin digits. */
const DEVANAGARI_DIGIT = /[\u0966-\u096f]/;

describe('formatUsd', () => {
  it('uses exactly the requested number of decimals', () => {
    expect(formatUsd(50, 'en')).toBe('US$50.00');
    expect(formatUsd(22.2883, 'en')).toBe('US$22.29');
    expect(formatUsd('4.994', 'en', USD_DIGITS.item)).toBe('US$4.9940');
    expect(formatUsd(0.15964, 'en', USD_DIGITS.item)).toBe('US$0.1596');
    expect(plain(formatUsd(22.2883, 'hu'))).toBe('22,29 USD');
    expect(plain(formatUsd(4.994, 'hu', USD_DIGITS.item))).toBe('4,9940 USD');
  });

  it('formats Hindi and Marathi amounts with Latin digits', () => {
    expect(formatUsd(22.2883, 'hi')).toBe('$22.29');
    expect(formatUsd('4.994', 'hi', USD_DIGITS.item)).toBe('$4.9940');
    // Plain `mr-IN` would print `$२२.२९`.
    expect(formatUsd(22.2883, 'mr')).toBe('$22.29');
    expect(formatUsd(0.15964, 'mr', USD_DIGITS.item)).toBe('$0.1596');
  });

  it('returns an empty string for missing or invalid amounts', () => {
    expect(formatUsd(null, 'en')).toBe('');
    expect(formatUsd('', 'en')).toBe('');
    expect(formatUsd('abc', 'en')).toBe('');
  });
});

describe('intlLocale', () => {
  it('maps each UI language to its Intl locale', () => {
    expect(intlLocale('en')).toBe('en-GB');
    expect(intlLocale('hu')).toBe('hu-HU');
    expect(intlLocale('hi')).toBe('hi-IN');
    expect(intlLocale('mr')).toBe('mr-IN-u-nu-latn');
  });

  it('falls back to English for unknown or missing languages', () => {
    expect(intlLocale(undefined)).toBe('en-GB');
    expect(intlLocale('xx')).toBe('en-GB');
    expect(intlLocale('hi-IN')).toBe('hi-IN');
  });
});

describe('Hindi and Marathi numbers and dates', () => {
  it('groups large numbers the Indian way (lakh, crore) with Latin digits', () => {
    expect(formatNumber(1234567, 'hi')).toBe('12,34,567');
    expect(formatNumber(1234567, 'mr')).toBe('12,34,567');
    expect(formatNumber(50000, 'mr')).toBe('50,000');
    expect(formatNumber(1234567, 'en')).toBe('1,234,567');
    expect(formatNumber(2.25, 'mr', 1)).toMatch(/^2\.[23]$/);
    expect(formatBytes(1536, 'mr')).toBe('1.5 KB');
  });

  it('writes Devanagari month names with Latin digits', () => {
    // Local noon, so the calendar day is the same in every time zone of the test machine.
    const date = new Date(2026, 9, 20, 12, 5);
    const hindi = formatDate(date, 'hi');
    const marathi = formatDate(date, 'mr');
    expect(hindi).toContain('2026');
    expect(hindi).toContain('20');
    expect(hindi).toMatch(/[\u0900-\u097f]/);
    expect(marathi).toContain('2026');
    expect(marathi).toContain('20');
    expect(marathi).toMatch(/[\u0900-\u097f]/);
    for (const text of [hindi, marathi, formatDateTime(date, 'hi'), formatDateTime(date, 'mr')]) {
      expect(text).not.toMatch(DEVANAGARI_DIGIT);
    }
    expect(formatDateTime(date, 'mr')).toMatch(/12:05/);
  });
});
