/**
 * Locale-aware formatting helpers. Pass the current UI language (`i18n.resolvedLanguage`)
 * or use {@link useFormatters} so Hungarian users get Hungarian date and number formats, and
 * Hindi and Marathi users Indian digit grouping (`12,34,567`) with Devanagari month names.
 */
import { useTranslation } from 'react-i18next';
import type { Locale } from '../api/types';
import { DEFAULT_LANGUAGE, isLocale } from './index';

type DateInput = string | number | Date | null | undefined;

/**
 * `Intl` locale per UI language. Marathi asks for Latin digits (`-u-nu-latn`): plain `mr-IN` prints
 * Devanagari digits (`$२२.२९`), while page numbers, `{{count}}` interpolations, number inputs and
 * stored page labels use Latin digits, so one screen would mix both. Hindi CLDR already uses
 * Latin digits.
 */
const INTL_LOCALE: Record<Locale, string> = { en: 'en-GB', hu: 'hu-HU', hi: 'hi-IN', mr: 'mr-IN-u-nu-latn' };

/** `Intl` locale for a UI language; unknown or missing languages use the default (English). */
export function intlLocale(language: string | undefined): string {
  const code = (language ?? DEFAULT_LANGUAGE).slice(0, 2);
  return INTL_LOCALE[isLocale(code) ? code : DEFAULT_LANGUAGE];
}

function toDate(value: string | number | Date): Date | null {
  const date = value instanceof Date ? value : new Date(value);
  return Number.isNaN(date.getTime()) ? null : date;
}

export function formatDate(value: DateInput, language?: string): string {
  if (value === null || value === undefined || value === '') return '';
  const date = toDate(value);
  return date
    ? new Intl.DateTimeFormat(intlLocale(language), {
        year: 'numeric',
        month: 'short',
        day: 'numeric',
      }).format(date)
    : '';
}

export function formatDateTime(value: DateInput, language?: string): string {
  if (value === null || value === undefined || value === '') return '';
  const date = toDate(value);
  return date
    ? new Intl.DateTimeFormat(intlLocale(language), {
        year: 'numeric',
        month: 'short',
        day: 'numeric',
        hour: '2-digit',
        minute: '2-digit',
      }).format(date)
    : '';
}

export function formatNumber(
  value: number | null | undefined,
  language?: string,
  maximumFractionDigits = 0,
): string {
  if (value === null || value === undefined || !Number.isFinite(value)) return '';
  return new Intl.NumberFormat(intlLocale(language), { maximumFractionDigits }).format(value);
}

/**
 * Decimals of USD amounts: {@link USD_DIGITS.total} for totals and budgets (`US$50.00`),
 * {@link USD_DIGITS.item} where sub-cent precision matters (single runs and calls, breakdowns).
 */
export const USD_DIGITS = { total: 2, item: 4 } as const;

/**
 * USD amounts (AI costs) with exactly `fractionDigits` decimals, so the amounts of one table or
 * tile line up (`US$4.9940`, not `US$4.994`). Accepts numbers or decimal strings as sent by the API.
 */
export function formatUsd(
  value: number | string | null | undefined,
  language?: string,
  fractionDigits: number = USD_DIGITS.total,
): string {
  if (value === null || value === undefined || value === '') return '';
  const amount = typeof value === 'string' ? Number(value) : value;
  if (!Number.isFinite(amount)) return '';
  return new Intl.NumberFormat(intlLocale(language), {
    style: 'currency',
    currency: 'USD',
    minimumFractionDigits: fractionDigits,
    maximumFractionDigits: fractionDigits,
  }).format(amount);
}

/** How {@link usdInputFormat} describes the number format of a USD input (Mantine `NumberInput` props). */
export interface UsdInputFormat {
  prefix: string;
  suffix: string;
  decimalSeparator: string;
  thousandSeparator: string;
  /** `lakh` for Indian grouping (`12,34,567`), else `thousand` (`1,234,567`). */
  thousandsGroupStyle: 'thousand' | 'lakh';
}

/**
 * How {@link formatUsd} writes an amount in `language`, for USD number inputs: the text around the
 * number (`US$` before it in English, ` USD` after it in Hungarian, `$` in Hindi and Marathi), the
 * decimal and thousands separators and the digit grouping, so an input shows `US$1,234.50` or
 * `1 234,50 USD` like the rest of the app. One difference stays: `Intl` leaves a four-digit amount
 * ungrouped in Hungarian (`1234,50 USD`), which the input cannot express; it groups from four digits.
 */
export function usdInputFormat(language?: string): UsdInputFormat {
  const parts = new Intl.NumberFormat(intlLocale(language), {
    style: 'currency',
    currency: 'USD',
    minimumFractionDigits: USD_DIGITS.total,
  }).formatToParts(1_234_567.5);
  const first = parts.findIndex((part) => part.type === 'integer');
  const last = parts.findIndex((part) => part.type === 'fraction');
  const text = (items: Intl.NumberFormatPart[]) => items.map((part) => part.value).join('');
  // Indian grouping writes the digits before the last three in pairs: 12,34,567.
  const groups = parts.filter((part) => part.type === 'integer').map((part) => part.value.length);
  return {
    prefix: text(parts.slice(0, first)),
    suffix: text(parts.slice(last + 1)),
    decimalSeparator: parts.find((part) => part.type === 'decimal')?.value ?? '.',
    thousandSeparator: parts.find((part) => part.type === 'group')?.value ?? ',',
    thousandsGroupStyle: groups.slice(1, -1).includes(2) ? 'lakh' : 'thousand',
  };
}

export type WaitUnit = 'second' | 'minute' | 'hour';

/**
 * A wait in the unit a person would name: seconds under a minute, whole minutes under 90 minutes,
 * else hours to the half hour. Always rounded up, so the hint is never shorter than the real wait.
 */
export function waitDuration(seconds: number): { value: number; unit: WaitUnit } {
  const whole = Math.max(1, Math.ceil(seconds));
  if (whole < 60) return { value: whole, unit: 'second' };
  const minutes = Math.ceil(whole / 60);
  if (minutes < 90) return { value: minutes, unit: 'minute' };
  return { value: Math.ceil(minutes / 30) / 2, unit: 'hour' };
}

/** A wait such as `15 minutes`, `2.5 hours` or `45 seconds` in the UI language (`Retry-After`). */
export function formatWaitDuration(seconds: number, language?: string): string {
  const { value, unit } = waitDuration(seconds);
  return new Intl.NumberFormat(intlLocale(language), {
    style: 'unit',
    unit,
    unitDisplay: 'long',
    maximumFractionDigits: 1,
  }).format(value);
}

export function formatBytes(bytes: number | null | undefined, language?: string): string {
  if (bytes === null || bytes === undefined || !Number.isFinite(bytes) || bytes < 0) return '';
  const units = ['B', 'KB', 'MB', 'GB'];
  let value = bytes;
  let unit = 0;
  while (value >= 1024 && unit < units.length - 1) {
    value /= 1024;
    unit += 1;
  }
  return `${formatNumber(value, language, unit === 0 ? 0 : 1)} ${units[unit]}`;
}

/** Formatters bound to the current UI language. */
export function useFormatters() {
  const { i18n } = useTranslation();
  const language = i18n.resolvedLanguage ?? i18n.language;
  return {
    language,
    date: (value: DateInput) => formatDate(value, language),
    dateTime: (value: DateInput) => formatDateTime(value, language),
    number: (value: number | null | undefined, digits = 0) => formatNumber(value, language, digits),
    usd: (value: number | string | null | undefined, digits: number = USD_DIGITS.total) =>
      formatUsd(value, language, digits),
    bytes: (value: number | null | undefined) => formatBytes(value, language),
  };
}
