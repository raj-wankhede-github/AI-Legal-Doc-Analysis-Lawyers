/**
 * Helpers of the administration journeys 20 to 29 (`admin.spec.ts`, `admin-mfa.spec.ts`,
 * `admin-reports.spec.ts`, `isolation.spec.ts`), on top of `support.ts`:
 *
 * - the demo accounts the journeys sign in as, and opening an administration page;
 * - the audit log through the API, and requests a page must not send;
 * - CSV parsing (the audit export) and a stored ZIP archive (a Word file that passes the upload
 *   checks but cannot be read, for a failed processing job);
 * - money and dates as the app writes them (computed with the browser's own `Intl`, so the
 *   expectation and the page use the same ICU data), and picking a day in a date field.
 *
 * Nothing here logs a password, a TOTP secret or code, or a recovery code.
 */
import type { Locator, Page } from '@playwright/test';
import { crc32 } from 'node:zlib';
import { CONTENT_TIMEOUT } from '../support/app';
import { RUN_LANGUAGE, tr, type Language } from '../support/i18n';
import { apiJson, expect, mainNavigation, pageHeading, type ApiFile } from './support';

// ---------------------------------------------------------------------------------------------
// Accounts (the demo seed, `backend/verdictum/seed/data.py`)
// ---------------------------------------------------------------------------------------------

/** Firm A's admin (Kovács & Társai, Dr. Kovács Anna); seeded UI language English. */
export const FIRM_A_ADMIN = 'admin@kovacs-tarsai.example';
/** Firm A's lawyer (Dr. Szabó Péter), an owner of the sample case; seeded UI language English. */
export const FIRM_A_LAWYER = 'lawyer@kovacs-tarsai.example';
/** Firm B's admin (Horváth Legal Kft., Dr. Horváth Gábor), the firm's only seeded user; English. */
export const FIRM_B_ADMIN = 'admin@horvath-legal.example';
/** The UI language the seed gives the three accounts above (the language a clean-up restores). */
export const SEEDED_LOCALE: Language = 'en';

// ---------------------------------------------------------------------------------------------
// Administration pages
// ---------------------------------------------------------------------------------------------

/** The administration pages: the navigation label key and the page title key. */
const ADMIN_PAGES = {
  users: { nav: 'nav.admin_users', title: 'admin:users.title', path: '/admin/users' },
  usage: { nav: 'nav.admin_usage', title: 'admin:usage.title', path: '/admin/usage' },
  audit: { nav: 'nav.admin_audit', title: 'admin:audit.title', path: '/admin/audit' },
  jobs: { nav: 'nav.admin_jobs', title: 'admin:jobs.title', path: '/admin/jobs' },
  settings: { nav: 'nav.admin_settings', title: 'admin:settings.title', path: '/admin/settings' },
} as const;

export type AdminPageName = keyof typeof ADMIN_PAGES;

/**
 * Opens an administration page with the main navigation (in `language`, default the run's) and
 * waits for its title. The page must show the signed-in app.
 */
export async function openAdminPage(
  page: Page,
  name: AdminPageName,
  language: Language = RUN_LANGUAGE,
): Promise<void> {
  const target = ADMIN_PAGES[name];
  await mainNavigation(page, language).getByRole('link', { name: tr(target.nav, {}, language), exact: true }).click();
  await expect(page).toHaveURL(new RegExp(`${target.path}(?:[?#]|$)`));
  await expect(pageHeading(page, tr(target.title, {}, language))).toBeVisible({ timeout: CONTENT_TIMEOUT });
}

// ---------------------------------------------------------------------------------------------
// Requests
// ---------------------------------------------------------------------------------------------

// ---------------------------------------------------------------------------------------------
// Audit log (`GET /api/admin/audit`)
// ---------------------------------------------------------------------------------------------

/** An entry of the audit log as the API returns it. */
export interface AuditEntry {
  id: string;
  created_at: string;
  action: string;
  actor: { id: string; full_name: string; email: string } | null;
  target_type: string | null;
  target_id: string | null;
  case_id: string | null;
  ip: string | null;
  details: Record<string, unknown> | null;
}

/** Filters of the audit log (an action prefix, an actor, inclusive UTC days). */
export interface AuditQuery {
  action?: string;
  actor_id?: string;
  from?: string;
  to?: string;
  limit?: number;
}

/** A page of the firm's audit log, newest first, with the number of matches. */
export async function auditLog(page: Page, query: AuditQuery = {}): Promise<{ items: AuditEntry[]; total: number }> {
  const params = new URLSearchParams();
  for (const [name, value] of Object.entries(query)) {
    if (value !== undefined) params.set(name, String(value));
  }
  const search = params.toString();
  return apiJson<{ items: AuditEntry[]; total: number }>(page, search ? `/api/admin/audit?${search}` : '/api/admin/audit');
}

/** The newest entries with exactly `action` (default: the 20 newest). */
export async function auditEntries(page: Page, action: string, limit = 20): Promise<AuditEntry[]> {
  return (await auditLog(page, { action, limit })).items.filter((entry) => entry.action === action);
}

/**
 * The ids of the entries with exactly `action` now, to tell an entry the journey causes from the
 * older ones ({@link newAuditEntries}).
 */
export async function auditIds(page: Page, action: string): Promise<Set<string>> {
  return new Set((await auditEntries(page, action, 100)).map((entry) => entry.id));
}

/** The entries with exactly `action` that are not in `before` ({@link auditIds}), newest first. */
export async function newAuditEntries(page: Page, action: string, before: Set<string>): Promise<AuditEntry[]> {
  return (await auditEntries(page, action, 100)).filter((entry) => !before.has(entry.id));
}

// ---------------------------------------------------------------------------------------------
// CSV and ZIP
// ---------------------------------------------------------------------------------------------

/**
 * Parses CSV text (RFC 4180: `,` separated, `"` quoted with `""` for a quote, CRLF or LF rows) into
 * rows of cells. A leading byte order mark is removed; a final empty line gives no row.
 */
export function parseCsv(text: string): string[][] {
  const source = text.startsWith('﻿') ? text.slice(1) : text;
  const rows: string[][] = [];
  let row: string[] = [];
  let cell = '';
  let quoted = false;
  for (let index = 0; index < source.length; index += 1) {
    const char = source[index];
    if (quoted) {
      if (char === '"' && source[index + 1] === '"') {
        cell += '"';
        index += 1;
      } else if (char === '"') {
        quoted = false;
      } else {
        cell += char;
      }
    } else if (char === '"') {
      quoted = true;
    } else if (char === ',') {
      row.push(cell);
      cell = '';
    } else if (char === '\n' || char === '\r') {
      if (char === '\r' && source[index + 1] === '\n') index += 1;
      row.push(cell);
      rows.push(row);
      row = [];
      cell = '';
    } else {
      cell += char;
    }
  }
  if (cell !== '' || row.length > 0) {
    row.push(cell);
    rows.push(row);
  }
  return rows;
}

/** A ZIP archive with `files` stored uncompressed (method 0), in the given order. */
export function storedZip(files: Record<string, string | Uint8Array>): Buffer {
  const locals: Buffer[] = [];
  const central: Buffer[] = [];
  let offset = 0;
  for (const [name, content] of Object.entries(files)) {
    const nameBytes = Buffer.from(name, 'utf8');
    const data = typeof content === 'string' ? Buffer.from(content, 'utf8') : Buffer.from(content);
    const checksum = crc32(data);
    const local = Buffer.alloc(30);
    local.writeUInt32LE(0x04034b50, 0);
    local.writeUInt16LE(20, 4); // version needed
    local.writeUInt16LE(0x0800, 6); // UTF-8 names
    local.writeUInt16LE(0, 8); // stored
    local.writeUInt32LE(0, 10); // time and date
    local.writeUInt32LE(checksum, 14);
    local.writeUInt32LE(data.length, 18);
    local.writeUInt32LE(data.length, 22);
    local.writeUInt16LE(nameBytes.length, 26);
    local.writeUInt16LE(0, 28);
    locals.push(local, nameBytes, data);
    const entry = Buffer.alloc(46);
    entry.writeUInt32LE(0x02014b50, 0);
    entry.writeUInt16LE(20, 4); // version made by
    entry.writeUInt16LE(20, 6);
    entry.writeUInt16LE(0x0800, 8);
    entry.writeUInt16LE(0, 10);
    entry.writeUInt32LE(0, 12);
    entry.writeUInt32LE(checksum, 16);
    entry.writeUInt32LE(data.length, 20);
    entry.writeUInt32LE(data.length, 24);
    entry.writeUInt16LE(nameBytes.length, 28);
    entry.writeUInt32LE(offset, 42);
    central.push(entry, nameBytes);
    offset += local.length + nameBytes.length + data.length;
  }
  const directory = Buffer.concat(central);
  const end = Buffer.alloc(22);
  end.writeUInt32LE(0x06054b50, 0);
  end.writeUInt16LE(Object.keys(files).length, 8);
  end.writeUInt16LE(Object.keys(files).length, 10);
  end.writeUInt32LE(directory.length, 12);
  end.writeUInt32LE(offset, 16);
  return Buffer.concat([...locals, directory, end]);
}

const DOCX_CONTENT_TYPES =
  '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>' +
  '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">' +
  '<Default Extension="xml" ContentType="application/xml"/>' +
  '<Override PartName="/word/document.xml" ' +
  'ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/>' +
  '</Types>';

/**
 * A Word file (`.docx`) that passes the upload checks (a ZIP with `[Content_Types].xml` and
 * `word/document.xml`, no macros, nothing remote; `services/ingestion/validate.py`) but whose main
 * part is not well-formed XML, so its processing job fails for good with `docx_unreadable`
 * (`services/ingestion/extract_docx.py`). `marker` makes the bytes (and the SHA-256) unique.
 */
export function unreadableDocx(name: string, marker: string): ApiFile {
  const bytes = storedZip({
    '[Content_Types].xml': DOCX_CONTENT_TYPES,
    'word/document.xml':
      '<?xml version="1.0" encoding="UTF-8"?><w:document ' +
      'xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"><w:body><w:p><w:r>' +
      `<w:t>${marker}</w:t></w:r></w:p><w:body></w:document`,
  });
  return {
    name,
    bytes,
    type: 'application/vnd.openxmlformats-officedocument.wordprocessingml.document',
  };
}

// ---------------------------------------------------------------------------------------------
// Money, as `frontend/src/i18n/format.ts` writes it
// ---------------------------------------------------------------------------------------------

/** Rupees per US$ of the deployment (`usd_inr_rate` of `GET /api/meta`). */
export async function usdInrRate(page: Page): Promise<number> {
  return (await apiJson<{ usd_inr_rate: number }>(page, '/api/meta')).usd_inr_rate;
}

/**
 * A US$ amount as the English interface shows it: rupees at `rate` with `digits` decimals and Indian
 * grouping (`formatRupees`, `en-IN`), e.g. `₹4,797.75`.
 */
export async function rupeesText(page: Page, usd: number, rate: number, digits = 2): Promise<string> {
  return page.evaluate(
    ({ inr, digits }) =>
      new Intl.NumberFormat('en-IN', {
        style: 'currency',
        currency: 'INR',
        minimumFractionDigits: digits,
        maximumFractionDigits: digits,
      }).format(inr),
    { inr: usd * rate, digits },
  );
}

/** The rate as the rupee hints write it (`formatRate`): `₹95.95`. */
export async function rateText(page: Page, rate: number): Promise<string> {
  return page.evaluate(
    (value) =>
      new Intl.NumberFormat('en-IN', {
        style: 'currency',
        currency: 'INR',
        minimumFractionDigits: 2,
        maximumFractionDigits: 4,
      }).format(value),
    rate,
  );
}

/** A US$ amount as the Hungarian interface shows it (`formatUsd`, `hu-HU`): `100,00 USD`. */
export async function hungarianUsdText(page: Page, usd: number, digits = 2): Promise<string> {
  return page.evaluate(
    ({ usd, digits }) =>
      new Intl.NumberFormat('hu-HU', {
        style: 'currency',
        currency: 'USD',
        minimumFractionDigits: digits,
        maximumFractionDigits: digits,
      }).format(usd),
    { usd, digits },
  );
}

/** A budget in US$ with two decimals as a number (`12.345` → `12.35`, rounded half up on cents). */
export function cents(value: number): number {
  return Math.round(value * 100) / 100;
}

// ---------------------------------------------------------------------------------------------
// Days (the API's days are UTC days, `YYYY-MM-DD`)
// ---------------------------------------------------------------------------------------------

/** The UTC day of an ISO timestamp (or of now). */
export function utcDay(iso: string | Date = new Date()): string {
  return (typeof iso === 'string' ? new Date(iso) : iso).toISOString().slice(0, 10);
}

/** `day` moved by `days` (UTC). */
export function shiftDay(day: string, days: number): string {
  return utcDay(new Date(Date.parse(`${day}T00:00:00Z`) + days * 86_400_000));
}

/** The first day of the month before `day`'s. */
export function firstOfPreviousMonth(day: string): string {
  const date = new Date(`${day}T00:00:00Z`);
  return utcDay(new Date(Date.UTC(date.getUTCFullYear(), date.getUTCMonth() - 1, 1)));
}

/** A day as the interface writes it (`formatIsoDay`, long): `5 Nov 2026` in English. */
export async function dayText(page: Page, day: string, language: Language = RUN_LANGUAGE): Promise<string> {
  const locale = { en: 'en-GB', hu: 'hu-HU', hi: 'hi-IN', mr: 'mr-IN-u-nu-latn' }[language];
  return page.evaluate(
    ({ day, locale }) =>
      new Intl.DateTimeFormat(locale, { year: 'numeric', month: 'short', day: 'numeric', timeZone: 'UTC' }).format(
        new Date(`${day}T00:00:00Z`),
      ),
    { day, locale },
  );
}

/**
 * Picks `day` in a date field (`DayInput`, Mantine's `DatePickerInput`): opens its calendar (named
 * by the field's label), finds the day's button by its accessible name (the day as the interface
 * writes it), moving to the previous or next month when the calendar shows another one, clicks it
 * and waits for the calendar to close.
 */
export async function pickDay(page: Page, field: Locator, label: string, day: string): Promise<void> {
  await field.click();
  const calendar = page.getByRole('dialog', { name: label, exact: true });
  await expect(calendar).toBeVisible();
  const name = await dayText(page, day);
  const button = calendar.getByRole('button', { name, exact: true });
  const previous = calendar.getByRole('button', { name: tr('date_picker.previous_month'), exact: true });
  const next = calendar.getByRole('button', { name: tr('date_picker.next_month'), exact: true });
  // At most one month away from the month the calendar opens on (the field's value or today).
  for (const move of [null, previous, next, next] as const) {
    if (move) await move.click();
    if ((await button.count()) > 0) {
      await button.click();
      await expect(calendar).toBeHidden();
      return;
    }
  }
  throw new Error(`The calendar of "${label}" does not offer ${day}`);
}
