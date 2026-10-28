import { describe, expect, it } from 'vitest';
import {
  formatBytes,
  formatDate,
  formatDateTime,
  formatMoney,
  formatNumber,
  formatRate,
  formatRupees,
  formatUsd,
  formatWaitDuration,
  intlLocale,
  MONEY_PENDING,
  moneyCurrency,
  moneyDisplay,
  moneyInputFormat,
  moneyPending,
  USD_DIGITS,
  usdInputFormat,
  waitDuration,
} from '../format';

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

describe('usdInputFormat', () => {
  it('describes the separators, grouping and currency text of formatUsd per language', () => {
    expect(usdInputFormat('en')).toEqual({
      prefix: 'US$',
      suffix: '',
      decimalSeparator: '.',
      thousandSeparator: ',',
      thousandsGroupStyle: 'thousand',
    });
    const hu = usdInputFormat('hu');
    expect({ ...hu, suffix: plain(hu.suffix), thousandSeparator: plain(hu.thousandSeparator) }).toEqual({
      prefix: '',
      suffix: ' USD',
      decimalSeparator: ',',
      thousandSeparator: ' ',
      thousandsGroupStyle: 'thousand',
    });
    // Hindi groups the Indian way, like formatUsd ($12,34,567.50); Marathi with Latin digits does not.
    expect(usdInputFormat('hi')).toMatchObject({ prefix: '$', thousandSeparator: ',', thousandsGroupStyle: 'lakh' });
    expect(formatUsd(1_234_567.5, 'hi')).toBe('$12,34,567.50');
    expect(usdInputFormat('mr')).toMatchObject({ prefix: '$', thousandSeparator: ',', thousandsGroupStyle: 'thousand' });
    expect(formatUsd(1_234_567.5, 'mr')).toBe('$1,234,567.50');
  });
});

describe('waitDuration / formatWaitDuration (Retry-After hints)', () => {
  it('picks seconds, whole minutes or half hours, never rounding the wait down', () => {
    expect(waitDuration(0.2)).toEqual({ value: 1, unit: 'second' });
    expect(waitDuration(45)).toEqual({ value: 45, unit: 'second' });
    expect(waitDuration(60)).toEqual({ value: 1, unit: 'minute' });
    expect(waitDuration(607)).toEqual({ value: 11, unit: 'minute' });
    expect(waitDuration(896)).toEqual({ value: 15, unit: 'minute' });
    expect(waitDuration(89 * 60)).toEqual({ value: 89, unit: 'minute' });
    expect(waitDuration(90 * 60)).toEqual({ value: 1.5, unit: 'hour' });
    expect(waitDuration(2 * 3600 + 1)).toEqual({ value: 2.5, unit: 'hour' });
    expect(waitDuration(4 * 3600)).toEqual({ value: 4, unit: 'hour' }); // the longest lockout
  });

  it('writes the wait in each UI language, with Latin digits', () => {
    expect(formatWaitDuration(896, 'en')).toBe('15 minutes');
    expect(formatWaitDuration(60, 'en')).toBe('1 minute');
    expect(formatWaitDuration(14400, 'en')).toBe('4 hours');
    expect(formatWaitDuration(5400, 'en')).toBe('1.5 hours');
    expect(formatWaitDuration(30, 'en')).toBe('30 seconds');
    expect(plain(formatWaitDuration(896, 'hu'))).toBe('15 perc');
    expect(plain(formatWaitDuration(5400, 'hu'))).toBe('1,5 óra');
    expect(formatWaitDuration(896, 'hi')).toBe('15 मिनट');
    expect(formatWaitDuration(896, 'mr')).toBe('15 मिनिटे');
    expect(formatWaitDuration(14400, 'mr')).not.toMatch(DEVANAGARI_DIGIT);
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

describe('formatMoney', () => {
  const RATE = 95.95;

  it('keeps exactly the US$ output of formatUsd in the Hungarian interface', () => {
    const hu = moneyDisplay('hu', RATE);
    expect(moneyCurrency('hu')).toBe('USD');
    expect(formatMoney(22.2883, hu)).toBe(formatUsd(22.2883, 'hu'));
    expect(plain(formatMoney(22.2883, hu))).toBe('22,29 USD');
    expect(plain(formatMoney('4.994', hu, USD_DIGITS.item))).toBe('4,9940 USD');
    // Hungarian never waits for the rate.
    expect(moneyPending(moneyDisplay('hu', undefined))).toBe(false);
    expect(plain(formatMoney(50, moneyDisplay('hu', undefined)))).toBe('50,00 USD');
  });

  it.each(['en', 'hi', 'mr'])('shows rupees at the rate with Indian grouping and 2 decimals in %s', (language) => {
    const display = moneyDisplay(language, RATE);
    expect(moneyCurrency(language)).toBe('INR');
    expect(formatMoney(22.2883, display)).toBe('₹2,138.56');
    // Single calls are shown with 2 rupee decimals too.
    expect(formatMoney('4.994', display, USD_DIGITS.item)).toBe('₹479.17');
    expect(formatMoney(12_867.4, display)).toBe('₹12,34,627.03');
    expect(formatMoney(0, display)).toBe('₹0.00');
    expect(formatMoney(0.00001, display, USD_DIGITS.item, true)).toBe('< ₹0.01');
    expect(formatMoney(12_867.4, display)).not.toMatch(DEVANAGARI_DIGIT);
    expect(formatMoney(null, display)).toBe('');
    expect(formatMoney('abc', display)).toBe('');
  });

  it('accepts the rate as a decimal string and rejects unusable rates', () => {
    expect(moneyDisplay('en', '88.5').rate).toBe(88.5);
    expect(moneyDisplay('en', 0).rate).toBeNull();
    expect(moneyDisplay('en', -3).rate).toBeNull();
    expect(moneyDisplay('en', 'x').rate).toBeNull();
  });

  it('shows a placeholder, never US$, while the rate loads, and US$ once it cannot be loaded', () => {
    const loading = moneyDisplay('en', undefined);
    expect(moneyPending(loading)).toBe(true);
    expect(formatMoney(22.2883, loading)).toBe(MONEY_PENDING);
    const failed = moneyDisplay('en', undefined, true);
    expect(moneyPending(failed)).toBe(false);
    expect(formatMoney(22.2883, failed)).toBe('US$22.29');
  });

  it('formats rupee amounts and the rate', () => {
    expect(formatRupees(9_595_000, 0)).toBe('₹95,95,000');
    expect(formatRupees(1234.5)).toBe('₹1,234.50');
    expect(formatRate(RATE)).toBe('₹95.95');
    expect(formatRate(83.1234)).toBe('₹83.1234');
  });

  it('describes the money input: US$ cents in Hungarian, whole rupees with lakh grouping elsewhere', () => {
    expect(moneyInputFormat(moneyDisplay('hu', RATE))).toEqual({ ...usdInputFormat('hu'), decimalScale: 2 });
    for (const language of ['en', 'hi', 'mr']) {
      expect(moneyInputFormat(moneyDisplay(language, RATE))).toEqual({
        prefix: '₹',
        suffix: '',
        decimalSeparator: '.',
        thousandSeparator: ',',
        thousandsGroupStyle: 'lakh',
        decimalScale: 0,
      });
    }
  });
});
