/**
 * Locale-aware formatting helpers. Pass the current UI language (`i18n.resolvedLanguage`)
 * or use {@link useFormatters} so Hungarian users get Hungarian date and number formats.
 */
import { useTranslation } from 'react-i18next';

type DateInput = string | number | Date | null | undefined;

const INTL_LOCALE: Record<string, string> = { hu: 'hu-HU', en: 'en-GB' };

export function intlLocale(language: string | undefined): string {
  return INTL_LOCALE[(language ?? 'hu').slice(0, 2)] ?? 'hu-HU';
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

/** USD amounts (AI costs). Accepts numbers or decimal strings as sent by the API. */
export function formatUsd(
  value: number | string | null | undefined,
  language?: string,
  fractionDigits = 2,
): string {
  if (value === null || value === undefined || value === '') return '';
  const amount = typeof value === 'string' ? Number(value) : value;
  if (!Number.isFinite(amount)) return '';
  return new Intl.NumberFormat(intlLocale(language), {
    style: 'currency',
    currency: 'USD',
    minimumFractionDigits: fractionDigits,
    maximumFractionDigits: Math.max(fractionDigits, 4),
  }).format(amount);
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
    usd: (value: number | string | null | undefined, digits = 2) => formatUsd(value, language, digits),
    bytes: (value: number | null | undefined) => formatBytes(value, language),
  };
}
