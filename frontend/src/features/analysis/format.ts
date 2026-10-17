/** Formatting helpers for analysis results. */
import type { DatePrecision, Priority } from '../../api/analysis';
import { intlLocale } from '../../i18n/format';

const ISO_PARTIAL_DATE = /^(\d{4})(?:-(\d{2})(?:-(\d{2}))?)?$/;

/**
 * Formats a timeline date honouring its precision (`2026-07-14` → „2026. július 14.”,
 * `2026-07` → „2026. július”, `2026` → „2026”). Dates are calendar dates, so they are formatted in
 * UTC (no time-zone shift). Returns the trimmed raw text when it is not an ISO (partial) date and
 * `null` when there is no date at all.
 */
export function formatEventDate(date: string, precision: DatePrecision, language: string | undefined): string | null {
  const raw = date.trim();
  if (!raw || precision === 'unknown') return raw || null;
  const match = ISO_PARTIAL_DATE.exec(raw);
  if (!match) return raw;
  const year = Number(match[1]);
  const month = match[2] === undefined ? null : Number(match[2]);
  const day = match[3] === undefined ? null : Number(match[3]);
  // Date.UTC maps years 0–99 to 1900–1999; such years are not plausible in case documents anyway.
  if (year < 1000 || (month !== null && (month < 1 || month > 12))) return raw;

  const effective: DatePrecision =
    precision === 'day' && day !== null ? 'day' : precision !== 'year' && month !== null ? 'month' : 'year';
  if (effective === 'year') return String(year);

  const utc = new Date(Date.UTC(year, (month ?? 1) - 1, effective === 'day' ? (day ?? 1) : 1));
  if (effective === 'day' && utc.getUTCDate() !== day) return raw; // e.g. 2026-02-31
  return new Intl.DateTimeFormat(intlLocale(language), {
    timeZone: 'UTC',
    year: 'numeric',
    month: 'long',
    ...(effective === 'day' ? { day: 'numeric' } : {}),
  }).format(utc);
}

const PRIORITY_RANK: Record<Priority, number> = { high: 0, medium: 1, low: 2 };

/** Stable sort by priority (high → medium → low), keeping the model's order within a level. */
export function sortByPriority<T extends { priority: Priority }>(items: readonly T[]): T[] {
  return items
    .map((item, index) => ({ item, index }))
    .sort((a, b) => PRIORITY_RANK[a.item.priority] - PRIORITY_RANK[b.item.priority] || a.index - b.index)
    .map(({ item }) => item);
}
