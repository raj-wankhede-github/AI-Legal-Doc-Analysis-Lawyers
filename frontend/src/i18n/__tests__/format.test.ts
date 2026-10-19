import { describe, expect, it } from 'vitest';
import { formatUsd, USD_DIGITS } from '../format';

/** Normalises the no-break / narrow no-break spaces Intl uses in Hungarian. */
const plain = (value: string): string => value.replace(/[\u00a0\u202f]/g, ' ');

describe('formatUsd', () => {
  it('uses exactly the requested number of decimals', () => {
    expect(formatUsd(50, 'en')).toBe('US$50.00');
    expect(formatUsd(22.2883, 'en')).toBe('US$22.29');
    expect(formatUsd('4.994', 'en', USD_DIGITS.item)).toBe('US$4.9940');
    expect(formatUsd(0.15964, 'en', USD_DIGITS.item)).toBe('US$0.1596');
    expect(plain(formatUsd(22.2883, 'hu'))).toBe('22,29 USD');
    expect(plain(formatUsd(4.994, 'hu', USD_DIGITS.item))).toBe('4,9940 USD');
  });

  it('returns an empty string for missing or invalid amounts', () => {
    expect(formatUsd(null, 'en')).toBe('');
    expect(formatUsd('', 'en')).toBe('');
    expect(formatUsd('abc', 'en')).toBe('');
  });
});
