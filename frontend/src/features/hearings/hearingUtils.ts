/**
 * Pure helpers for the hearing diary and the calendar: formatting the court's days and times in the
 * interface language, splitting upcoming and past hearings, the hearing form and the month grid of
 * the calendar. Days are `YYYY-MM-DD` strings handled as UTC days, so they never shift with the
 * browser's time zone.
 */
import type { Hearing, HearingRequest, HearingUpdate } from '../../api/hearings';
import { HEARING_LIMITS } from '../../api/hearings';
import type { Locale } from '../../api/types';
import { isIsoDate } from '../admin/adminUtils';
import { intlLocale } from '../../i18n/format';

/** Earliest hearing or filing day the API accepts (old Indian cases run for decades). */
export const MIN_HEARING_DAY = '1950-01-01';
export const MIN_HEARING_YEAR = 1950;

const TIME_PATTERN = /^([01]\d|2[0-3]):([0-5]\d)$/;

/** Sunday in Hindi and Marathi (Indian calendars), Monday in English and Hungarian (as the day field). */
export const FIRST_DAY_OF_WEEK: Record<Locale, 0 | 1> = { en: 1, hu: 1, hi: 0, mr: 0 };

export function isHearingDay(value: string | null | undefined): value is string {
  return isIsoDate(value, MIN_HEARING_YEAR);
}

export function isClockTime(value: string | null | undefined): value is string {
  return typeof value === 'string' && TIME_PATTERN.test(value);
}

function utcDate(iso: string): Date {
  return new Date(`${iso}T00:00:00Z`);
}

/**
 * `Fri, 20 Nov 2026` / `2026. nov. 20., péntek` / `शुक्र, 20 नव॰ 2026`. Hungarian writes the weekday
 * in full: its short form is one letter (`P`).
 */
export function formatHearingDay(iso: string, language?: string): string {
  if (!isHearingDay(iso)) return iso;
  return new Intl.DateTimeFormat(intlLocale(language), {
    weekday: language?.startsWith('hu') ? 'long' : 'short',
    year: 'numeric',
    month: 'short',
    day: 'numeric',
    timeZone: 'UTC',
  }).format(utcDate(iso));
}

/** The weekday and day of a calendar agenda heading: `Friday, 20 November`. */
export function formatAgendaDay(iso: string, language?: string): string {
  if (!isHearingDay(iso)) return iso;
  return new Intl.DateTimeFormat(intlLocale(language), {
    weekday: 'long',
    month: 'long',
    day: 'numeric',
    timeZone: 'UTC',
  }).format(utcDate(iso));
}

/** `10:30` (English, Hungarian) or `10:30 am` (Hindi, Marathi), from the API's `HH:MM`. */
export function formatHearingTime(value: string | null | undefined, language?: string): string {
  if (!isClockTime(value)) return '';
  const [hour, minute] = value.split(':').map(Number);
  return new Intl.DateTimeFormat(intlLocale(language), {
    hour: '2-digit',
    minute: '2-digit',
    timeZone: 'UTC',
  }).format(new Date(Date.UTC(2000, 0, 1, hour, minute)));
}

/** A whole local hour of the hearing reminders (`18`) as a time of the interface (`18:00`, `6:00 pm`). */
export function formatReminderHour(hour: number, language?: string): string {
  return formatHearingTime(`${String(hour).padStart(2, '0')}:00`, language);
}

/** The court and court hall of a case as one line (`Civil Court, Pune · Court hall 4`), or an empty text. */
export function courtLine(
  court: { court_name: string | null; court_hall: string | null },
  hallLabel: (hall: string) => string,
): string {
  return [court.court_name, court.court_hall ? hallLabel(court.court_hall) : null].filter(Boolean).join(' · ');
}

/** The short weekday names of a week starting on `firstDay` (0 = Sunday). */
export function weekdayNames(language: string | undefined, firstDay: 0 | 1): string[] {
  const format = new Intl.DateTimeFormat(intlLocale(language), { weekday: 'short', timeZone: 'UTC' });
  // 2026-11-01 is a Sunday.
  return Array.from({ length: 7 }, (_, index) => format.format(utcDate(addDays('2026-11-01', index + firstDay))));
}

export function addDays(iso: string, days: number): string {
  const date = utcDate(iso);
  date.setUTCDate(date.getUTCDate() + days);
  return date.toISOString().slice(0, 10);
}

/** The first day of the month `months` after the month of `iso`. */
export function addMonths(iso: string, months: number): string {
  const date = utcDate(iso);
  const first = new Date(Date.UTC(date.getUTCFullYear(), date.getUTCMonth() + months, 1));
  return first.toISOString().slice(0, 10);
}

export function monthStart(iso: string): string {
  return `${iso.slice(0, 7)}-01`;
}

/** Today as `YYYY-MM-DD` in the browser's calendar (before the server's `today` is known). */
export function browserToday(now: Date = new Date()): string {
  const pad = (value: number): string => String(value).padStart(2, '0');
  return `${now.getFullYear()}-${pad(now.getMonth() + 1)}-${pad(now.getDate())}`;
}

/** `?month=2026-11` → `2026-11-01`; anything else → `null`. */
export function parseMonthParam(value: string | null): string | null {
  if (!value || !/^\d{4}-\d{2}$/.test(value)) return null;
  const day = `${value}-01`;
  return isHearingDay(day) ? day : null;
}

/**
 * The weeks of the month grid that holds `month` (its first day): whole weeks starting on
 * `firstDay`, from the week of the 1st to the week of the last day.
 */
export function monthGrid(month: string, firstDay: 0 | 1): string[][] {
  const first = monthStart(month);
  const offset = (utcDate(first).getUTCDay() - firstDay + 7) % 7;
  const last = addDays(addMonths(first, 1), -1);
  const weeks: string[][] = [];
  let day = addDays(first, -offset);
  while (day <= last) {
    const week = Array.from({ length: 7 }, (_, index) => addDays(day, index));
    weeks.push(week);
    day = addDays(day, 7);
  }
  return weeks;
}

/** Sort key of one hearing: day, then the ones without a time (like all-day events), then by time. */
function hearingKey(hearing: Pick<Hearing, 'hearing_date' | 'hearing_time'>): string {
  // `2026-11-20 ` sorts before `2026-11-20 10:30`.
  return `${hearing.hearing_date} ${hearing.hearing_time ?? ''}`;
}

export function compareHearings(
  a: Pick<Hearing, 'hearing_date' | 'hearing_time'>,
  b: Pick<Hearing, 'hearing_date' | 'hearing_time'>,
): number {
  return hearingKey(a).localeCompare(hearingKey(b));
}

/** Upcoming hearings (from `today` on, soonest first) and past ones (latest first). */
export function splitHearings<T extends Pick<Hearing, 'hearing_date' | 'hearing_time'>>(
  items: readonly T[],
  today: string,
): { upcoming: T[]; past: T[] } {
  const upcoming = items.filter((item) => item.hearing_date >= today).sort(compareHearings);
  const past = items.filter((item) => item.hearing_date < today).sort((a, b) => compareHearings(b, a));
  return { upcoming, past };
}

// ---------------------------------------------------------------------------------------------
// The hearing form
// ---------------------------------------------------------------------------------------------

export interface HearingFormValues {
  hearing_date: string;
  /** `HH:MM` or ''. */
  hearing_time: string;
  purpose: string;
  outcome: string;
}

export type HearingFormField = keyof HearingFormValues;

export interface HearingFieldError {
  /** i18n key in the `cases` namespace. */
  key: string;
  values?: Record<string, string | number>;
}

export type HearingFormErrors = Partial<Record<HearingFormField, HearingFieldError>>;

export const EMPTY_HEARING_FORM: HearingFormValues = { hearing_date: '', hearing_time: '', purpose: '', outcome: '' };

export function hearingFormFrom(hearing: Hearing): HearingFormValues {
  return {
    hearing_date: hearing.hearing_date,
    hearing_time: hearing.hearing_time ?? '',
    purpose: hearing.purpose ?? '',
    outcome: hearing.outcome ?? '',
  };
}

/** Validates the hearing form; `requireDate: false` accepts an empty day (the optional next hearing). */
export function validateHearingForm(values: HearingFormValues, requireDate = true): HearingFormErrors {
  const errors: HearingFormErrors = {};
  if (!values.hearing_date) {
    if (requireDate) errors.hearing_date = { key: 'validation.select_required' };
  } else if (!isHearingDay(values.hearing_date)) {
    errors.hearing_date = { key: 'validation.hearing_day' };
  }
  if (values.hearing_time && !isClockTime(values.hearing_time)) errors.hearing_time = { key: 'validation.hearing_time' };
  for (const field of ['purpose', 'outcome'] as const) {
    const max = HEARING_LIMITS[field];
    if (values[field].trim().length > max) errors[field] = { key: 'validation.too_long', values: { max } };
  }
  return errors;
}

/** Body of `POST …/hearings`: empty optional fields omitted. */
export function toHearingRequest(values: HearingFormValues): HearingRequest {
  const body: HearingRequest = { hearing_date: values.hearing_date };
  if (values.hearing_time) body.hearing_time = values.hearing_time;
  const purpose = values.purpose.trim();
  const outcome = values.outcome.trim();
  if (purpose) body.purpose = purpose;
  if (outcome) body.outcome = outcome;
  return body;
}

/** Body of `PATCH …/hearings/{id}` with only the changed fields (`null` clears one). */
export function toHearingUpdate(values: HearingFormValues, original: HearingFormValues): HearingUpdate {
  const body: HearingUpdate = {};
  if (values.hearing_date !== original.hearing_date) body.hearing_date = values.hearing_date;
  if (values.hearing_time !== original.hearing_time) body.hearing_time = values.hearing_time || null;
  for (const field of ['purpose', 'outcome'] as const) {
    const value = values[field].trim();
    if (value !== original[field].trim()) body[field] = value || null;
  }
  return body;
}

/** Maps API field paths (`details.fields`, e.g. `body.hearing_date`) to form fields. */
export function hearingServerFields(fieldNames: readonly string[]): HearingFormField[] {
  const known = new Set<string>(Object.keys(EMPTY_HEARING_FORM));
  const result: HearingFormField[] = [];
  for (const name of fieldNames) {
    const last = name.split('.').pop() ?? '';
    if (known.has(last) && !result.includes(last as HearingFormField)) result.push(last as HearingFormField);
  }
  return result;
}
