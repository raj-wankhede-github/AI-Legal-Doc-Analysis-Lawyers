/**
 * Pure helpers of the administration console: reporting periods, budget thresholds, cost
 * formatting, audit filter (de)serialisation and client-side validation. Every value that comes
 * from the URL or the API is validated before it is used as a query parameter or i18n key.
 */
import type {
  AdminUser,
  AiChoice,
  AiFeature,
  AuditFilters,
  AuditQuery,
  JobStatus,
  UsageBudget,
  UsagePeriodParams,
} from '../../api/admin';
import { AI_FEATURES, JOB_STATUSES } from '../../api/admin';
import type { FirmRole, TaxonomyKind } from '../../api/types';
import { formatMoney, formatRupees, INR_DIGITS, intlLocale, USD_DIGITS, type MoneyDisplay } from '../../i18n/format';

// ---------------------------------------------------------------------------------------------
// Generic validation
// ---------------------------------------------------------------------------------------------

const ISO_DATE_PATTERN = /^(\d{4})-(\d{2})-(\d{2})$/;
const UUID_PATTERN = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;
/** Codes coming from the API that may be used inside i18n keys (no `:`/spaces/key injection). */
const CODE_PATTERN = /^[a-z][a-z0-9_.]{0,99}$/;

/**
 * True for a real calendar date in strict `YYYY-MM-DD` form between `minYear` (default 2000, the
 * range of the audit and usage filters) and 2999.
 */
export function isIsoDate(value: string | null | undefined, minYear = 2000): value is string {
  if (!value) return false;
  const match = ISO_DATE_PATTERN.exec(value);
  if (!match) return false;
  const year = Number(match[1]);
  const month = Number(match[2]);
  const day = Number(match[3]);
  if (year < minYear || year > 2999) return false;
  const date = new Date(Date.UTC(year, month - 1, day));
  return date.getUTCFullYear() === year && date.getUTCMonth() === month - 1 && date.getUTCDate() === day;
}

export function isUuid(value: string | null | undefined): value is string {
  return !!value && UUID_PATTERN.test(value);
}

/** Converts a dotted API code (`analysis.facts`) into a safe i18n key segment (`analysis_facts`). */
export function codeKey(code: string | null | undefined): string | null {
  if (!code || !CODE_PATTERN.test(code)) return null;
  return code.replace(/\./g, '_');
}

/** Pragmatic e-mail plausibility check (the server normalises and validates authoritatively). */
export function isPlausibleEmail(value: string): boolean {
  const email = value.trim();
  return email.length <= 320 && /^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(email);
}

export const FIRM_ROLE_OPTIONS: readonly FirmRole[] = ['admin', 'lawyer', 'assistant'];

export function isFirmRole(value: string): value is FirmRole {
  return (FIRM_ROLE_OPTIONS as readonly string[]).includes(value);
}

/** True while a login lockout is in effect. */
export function isLocked(user: Pick<AdminUser, 'locked_until'>, now: Date = new Date()): boolean {
  if (!user.locked_until) return false;
  const until = Date.parse(user.locked_until);
  return Number.isFinite(until) && until > now.getTime();
}

// ---------------------------------------------------------------------------------------------
// Dates and periods (UTC — the server buckets usage by UTC day)
// ---------------------------------------------------------------------------------------------

/** Maximum span accepted by `GET /api/admin/usage`. */
export const MAX_PERIOD_DAYS = 366;

export const PERIOD_PRESETS = ['this_month', 'last_month', 'last_30_days', 'last_90_days', 'this_year', 'custom'] as const;
export type PeriodPreset = (typeof PERIOD_PRESETS)[number];

export function isPeriodPreset(value: string | null | undefined): value is PeriodPreset {
  return !!value && (PERIOD_PRESETS as readonly string[]).includes(value);
}

function pad(value: number): string {
  return String(value).padStart(2, '0');
}

/** `YYYY-MM-DD` of a date in UTC. */
export function toIsoDate(date: Date): string {
  return `${date.getUTCFullYear()}-${pad(date.getUTCMonth() + 1)}-${pad(date.getUTCDate())}`;
}

function utcDate(year: number, monthIndex: number, day: number): Date {
  return new Date(Date.UTC(year, monthIndex, day));
}

function addDays(date: Date, days: number): Date {
  return new Date(date.getTime() + days * 86_400_000);
}

/**
 * Formats a `YYYY-MM-DD` day without shifting it into the browser time zone (the API's days
 * are UTC days). `short` gives `10. 07.` / `07/10` style axis labels.
 */
export function formatIsoDay(iso: string, language?: string, style: 'long' | 'short' = 'long'): string {
  if (!isIsoDate(iso, 1900)) return iso;
  const options: Intl.DateTimeFormatOptions =
    style === 'short'
      ? { month: '2-digit', day: '2-digit', timeZone: 'UTC' }
      : { year: 'numeric', month: 'short', day: 'numeric', timeZone: 'UTC' };
  return new Intl.DateTimeFormat(intlLocale(language), options).format(new Date(`${iso}T00:00:00Z`));
}

/**
 * Month and year of an ISO day in `language`, as a calendar header writes it: `October 2026`,
 * `2026. október` (Hungarian puts the year first and writes the month in lower case), `अक्तूबर 2026`.
 */
export function formatIsoMonth(iso: string, language?: string): string {
  if (!isIsoDate(iso, 1900)) return iso;
  return new Intl.DateTimeFormat(intlLocale(language), { year: 'numeric', month: 'long', timeZone: 'UTC' }).format(
    new Date(`${iso}T00:00:00Z`),
  );
}

/** Inclusive number of days between two ISO dates (`null` when invalid). */
export function periodDays(from: string, to: string): number | null {
  if (!isIsoDate(from) || !isIsoDate(to)) return null;
  return Math.round((Date.parse(`${to}T00:00:00Z`) - Date.parse(`${from}T00:00:00Z`)) / 86_400_000) + 1;
}

/** Period of a preset relative to `now` (UTC). `custom` falls back to the current month. */
export function presetPeriod(preset: PeriodPreset, now: Date = new Date()): UsagePeriodParams {
  const today = utcDate(now.getUTCFullYear(), now.getUTCMonth(), now.getUTCDate());
  const year = today.getUTCFullYear();
  const month = today.getUTCMonth();
  switch (preset) {
    case 'last_month':
      return { from: toIsoDate(utcDate(year, month - 1, 1)), to: toIsoDate(utcDate(year, month, 0)) };
    case 'last_30_days':
      return { from: toIsoDate(addDays(today, -29)), to: toIsoDate(today) };
    case 'last_90_days':
      return { from: toIsoDate(addDays(today, -89)), to: toIsoDate(today) };
    case 'this_year':
      return { from: toIsoDate(utcDate(year, 0, 1)), to: toIsoDate(today) };
    case 'this_month':
    case 'custom':
    default:
      return { from: toIsoDate(utcDate(year, month, 1)), to: toIsoDate(today) };
  }
}

export type DateRangeError = 'invalid_date' | 'after_to' | 'period_too_long';

/**
 * Validates an optional date range. Empty bounds are allowed (open range) unless `required`.
 * Returns the problem, or `null` when the range is usable.
 */
export function validateDateRange(
  from: string,
  to: string,
  options: { required?: boolean; maxDays?: number } = {},
): DateRangeError | null {
  if (options.required && (!from || !to)) return 'invalid_date';
  if ((from && !isIsoDate(from)) || (to && !isIsoDate(to))) return 'invalid_date';
  if (from && to) {
    if (from > to) return 'after_to';
    const days = periodDays(from, to);
    if (options.maxDays !== undefined && days !== null && days > options.maxDays) return 'period_too_long';
  }
  return null;
}

// ---------------------------------------------------------------------------------------------
// Money and budget
// ---------------------------------------------------------------------------------------------

/** Parses an API amount (number or numeric string); `null` for anything else. */
export function toAmount(value: number | string | null | undefined): number | null {
  if (value === null || value === undefined || value === '') return null;
  const amount = typeof value === 'number' ? value : Number(value);
  return Number.isFinite(amount) ? amount : null;
}

/**
 * AI cost in the display currency (see {@link formatMoney}): in US$ (Hungarian) with a fixed number
 * of decimals, 4 by default (rows, breakdowns, single calls: `0,0123 USD`), {@link USD_DIGITS.total}
 * for totals and budgets (`12,35 USD`); in rupees always with two decimals (`₹1.18`). Positive
 * amounts below the smallest shown value are shown as `< ₹0.01` (`< 0,0001 USD`) instead of a
 * misleading zero; `–` for a missing amount.
 */
export function formatCost(
  value: number | string | null | undefined,
  display: MoneyDisplay,
  fractionDigits: number = USD_DIGITS.item,
): string {
  const amount = toAmount(value);
  if (amount === null) return '–';
  return formatMoney(amount, display, fractionDigits, true);
}

/**
 * A US$ amount as a plain number in the display currency: rupees at the rate when the interface shows rupees,
 * US$ otherwise (and while the rate loads). A chart fed these values chooses its axis steps in the currency it
 * shows (OB-24: steps chosen in US$ read ₹67.16, ₹134.33, …).
 */
export function toDisplayAmount(usd: number, display: MoneyDisplay): number {
  return display.currency === 'INR' && display.rate !== null ? usd * display.rate : usd;
}

/**
 * Formats an amount that is already in the display currency (see {@link toDisplayAmount}): rupees with two
 * decimals, or without them for a whole-rupee axis step (`axis`); US$ as {@link formatCost} formats totals.
 */
export function formatDisplayAmount(value: number, display: MoneyDisplay, axis = false): string {
  if (display.currency === 'INR' && display.rate !== null) {
    return formatRupees(value, axis && Number.isInteger(value) ? 0 : INR_DIGITS);
  }
  return formatCost(value, display, USD_DIGITS.total);
}

/** Compact integer formatting for token counts (`1 234 567`). */
export function formatCount(value: number | null | undefined, language?: string): string {
  if (value === null || value === undefined || !Number.isFinite(value)) return '–';
  return new Intl.NumberFormat(intlLocale(language), { maximumFractionDigits: 0 }).format(value);
}

/** Latency in ms as `850 ms` / `12,4 s`. */
export function formatLatency(ms: number | null | undefined, language?: string): string {
  if (ms === null || ms === undefined || !Number.isFinite(ms) || ms < 0) return '–';
  if (ms < 1000) return `${formatCount(Math.round(ms), language)} ms`;
  return `${new Intl.NumberFormat(intlLocale(language), { maximumFractionDigits: 1 }).format(ms / 1000)} s`;
}

/**
 * Suffix that marks the demo seed's illustrative usage rows in the model column
 * (`ILLUSTRATIVE_MODEL_LABEL` in `backend/verdictum/seed/data.py`): ` (illustrative)`, or the Hungarian
 * ` (illusztratív)` that databases seeded before 2026-10-21 store. The suffix is interface text,
 * so the usage report shows it in the UI language whichever form is stored.
 */
const ILLUSTRATIVE_SUFFIX = / \((?:illustrative|illusztratív)\)$/;

/** The model name of an illustrative demo usage row without its stored suffix; `null` for any other row. */
export function illustrativeModel(model: string): string | null {
  const match = ILLUSTRATIVE_SUFFIX.exec(model);
  return match ? model.slice(0, match.index) || null : null;
}

// ---------------------------------------------------------------------------------------------
// AI model settings
// ---------------------------------------------------------------------------------------------

/** Claude Haiku 5.5: cheapest, weaker legal reasoning, no server-side fallback, 5x price above 100K tokens. */
export const HAIKU_MODEL = 'claude-haiku-5-5';

/** Product names of the models a firm can choose (not translated); any other id is shown as it is. */
const AI_MODEL_LABELS: Record<string, string> = {
  'claude-opus-5-5': 'Claude Opus 5.5',
  'claude-sonnet-5-5': 'Claude Sonnet 5.5',
  'claude-haiku-5-5': 'Claude Haiku 5.5',
};

export function aiModelLabel(model: string): string {
  return AI_MODEL_LABELS[model] ?? model;
}

export function sameAiChoice(a: AiChoice | null, b: AiChoice | null): boolean {
  if (a === null || b === null) return a === b;
  return a.model === b.model && a.effort === b.effort;
}

/** One side of a `firm.ai_model_settings_changed` audit entry. */
export interface AiAuditSide {
  model: string;
  effort: string;
  isDefault: boolean;
}

export interface AiModelChange {
  feature: AiFeature;
  previous: AiAuditSide;
  next: AiAuditSide;
}

function auditSide(details: Record<string, unknown>, prefix: 'previous' | 'new'): AiAuditSide | null {
  const model = details[`${prefix}_model`];
  const effort = details[`${prefix}_effort`];
  if (typeof model !== 'string' || typeof effort !== 'string' || !CODE_PATTERN.test(effort)) return null;
  return { model, effort, isDefault: details[`${prefix}_is_default`] === true };
}

/** The readable content of a `firm.ai_model_settings_changed` entry; `null` for any other or malformed entry. */
export function aiModelChange(action: string, details: Record<string, unknown> | null): AiModelChange | null {
  if (action !== 'firm.ai_model_settings_changed' || !details) return null;
  const feature = details.feature;
  if (typeof feature !== 'string' || !(AI_FEATURES as readonly string[]).includes(feature)) return null;
  const previous = auditSide(details, 'previous');
  const next = auditSide(details, 'new');
  return previous && next ? { feature: feature as AiFeature, previous, next } : null;
}

/** The previous and the new value of a `firm.ai_batch_drafting_changed` entry; `null` for anything else. */
export function aiBatchChange(
  action: string,
  details: Record<string, unknown> | null,
): { previous: boolean; next: boolean } | null {
  if (action !== 'firm.ai_batch_drafting_changed' || !details) return null;
  const { previous, new: next } = details;
  return typeof previous === 'boolean' && typeof next === 'boolean' ? { previous, next } : null;
}

/** Percentage thresholds for the budget bar (spec: 75 % warning, 90 % critical). */
export const BUDGET_WARNING_PERCENT = 75;
export const BUDGET_CRITICAL_PERCENT = 90;

export type BudgetLevel = 'ok' | 'warning' | 'critical';

export const BUDGET_LEVEL_COLORS: Record<BudgetLevel, string> = {
  ok: 'teal',
  warning: 'orange',
  critical: 'red',
};

export function budgetLevel(percent: number): BudgetLevel {
  if (percent >= BUDGET_CRITICAL_PERCENT) return 'critical';
  if (percent >= BUDGET_WARNING_PERCENT) return 'warning';
  return 'ok';
}

export type BudgetState =
  | { kind: 'unlimited'; spent: number }
  | { kind: 'disabled'; spent: number }
  | {
      kind: 'limited';
      spent: number;
      limit: number;
      /** Unrounded share of the budget used (may exceed 100). */
      percent: number;
      level: BudgetLevel;
      remaining: number;
      exceeded: boolean;
    };

/** Interprets the `budget` block of the usage report. */
export function describeBudget(budget: UsageBudget | null | undefined): BudgetState {
  const spent = toAmount(budget?.spent_this_month_usd) ?? 0;
  const limit = toAmount(budget?.monthly_usd);
  if (limit === null) return { kind: 'unlimited', spent };
  if (limit <= 0) return { kind: 'disabled', spent };
  const percent = (spent / limit) * 100;
  const remaining = Math.max(0, toAmount(budget?.remaining_usd) ?? limit - spent);
  return {
    kind: 'limited',
    spent,
    limit,
    percent,
    level: budgetLevel(percent),
    remaining,
    exceeded: budget?.exceeded === true || spent >= limit,
  };
}

/** The administrators' budget notice on every page (`AdminBudgetNotice`). */
export type BudgetNotice = 'nearly_used' | 'used_up';

/**
 * Which budget notice the administrators see: `used_up` once new AI work is refused, `nearly_used`
 * from {@link BUDGET_CRITICAL_PERCENT} (where the budget bar of the usage page turns red), else
 * none. An unlimited budget and a budget of 0 (AI switched off on purpose) get no notice.
 */
export function budgetNotice(state: BudgetState): BudgetNotice | null {
  if (state.kind !== 'limited') return null;
  if (state.exceeded) return 'used_up';
  return state.level === 'critical' ? 'nearly_used' : null;
}

/** Upper bound of the monthly AI budget accepted by the server. */
export const MAX_BUDGET_USD = 100_000;

/**
 * Upper bound of the budget input in the display currency: {@link MAX_BUDGET_USD}, or its whole
 * rupees rounded down (`floor(100,000 × rate)`), which still saves as at most US$100,000.
 */
export function maxBudgetInput(display: MoneyDisplay): number {
  if (display.currency === 'USD' || display.rate === null) return MAX_BUDGET_USD;
  return Math.floor(MAX_BUDGET_USD * display.rate + 1e-6);
}

export type BudgetInputResult =
  | { ok: true; value: number | null }
  | {
      ok: false;
      /** `budget_range_inr` and `budget_whole_rupees` for the rupee input. */
      error: 'budget_invalid' | 'budget_range' | 'budget_decimals' | 'budget_range_inr' | 'budget_whole_rupees';
    };

/**
 * The stored US$ budget as the input shows it: unchanged in US$, whole rupees in the rupee display
 * (`round(usd × rate)`), `''` for unlimited. Whole rupees saved by {@link parseBudgetInput} read back
 * exactly as typed while one cent is less than ₹1 (rate below 100).
 */
export function budgetInputValue(usd: number | string | null | undefined, display: MoneyDisplay): number | '' {
  const amount = toAmount(usd);
  if (amount === null) return '';
  if (display.currency === 'USD' || display.rate === null) return amount;
  return Math.round(amount * display.rate);
}

/**
 * Validates the NumberInput value of the monthly budget (empty = unlimited) and returns it in US$:
 * cents as typed in US$ (Hungarian), whole rupees divided by the rate and rounded to the cent in the
 * rupee display (`round(inr / rate, 2)`; at least one cent for a positive amount, so it never turns
 * into the 0 that disables AI).
 */
export function parseBudgetInput(raw: number | string, display: MoneyDisplay): BudgetInputResult {
  if (typeof raw === 'string') {
    const trimmed = raw.trim();
    if (trimmed === '') return { ok: true, value: null };
    // Rupee amounts are written with group commas only (`2,500`); a US$ comma may be the decimal one.
    const normalised =
      display.currency === 'INR' && display.rate !== null ? trimmed.replace(/,/g, '') : trimmed.replace(',', '.');
    if (!/^\d+(\.\d*)?$/.test(normalised)) return { ok: false, error: 'budget_invalid' };
    return parseBudgetInput(Number(normalised), display);
  }
  if (!Number.isFinite(raw)) return { ok: false, error: 'budget_invalid' };
  if (display.currency === 'INR' && display.rate !== null) {
    if (raw < 0 || raw > maxBudgetInput(display)) return { ok: false, error: 'budget_range_inr' };
    if (!Number.isInteger(raw)) return { ok: false, error: 'budget_whole_rupees' };
    if (raw === 0) return { ok: true, value: 0 };
    return { ok: true, value: Math.min(MAX_BUDGET_USD, Math.max(0.01, Math.round((raw / display.rate) * 100) / 100)) };
  }
  if (raw < 0 || raw > MAX_BUDGET_USD) return { ok: false, error: 'budget_range' };
  if (Math.abs(Math.round(raw * 100) - raw * 100) > 1e-6) return { ok: false, error: 'budget_decimals' };
  return { ok: true, value: Math.round(raw * 100) / 100 };
}

// ---------------------------------------------------------------------------------------------
// Audit filters
// ---------------------------------------------------------------------------------------------

export const AUDIT_PAGE_SIZE = 50;

/** Action prefixes offered in the filter (the server also accepts any `[a-z0-9_.]` prefix). */
export const AUDIT_ACTION_PREFIXES = [
  'auth.',
  'case.',
  'document.',
  'draft.',
  'hearing.',
  'user.',
  'settings.',
  'firm.',
  'analysis.',
  'qa.',
  'template.',
  'invitation.',
  'job.',
  'taxonomy.',
  'audit.',
  'usage.',
] as const;

const AUDIT_ACTION_PATTERN = /^[a-z0-9_.]{1,100}$/;

/**
 * The `target_type` values the server writes (`audit.record(target_type=...)` in `backend/verdictum`);
 * each has a label in `admin:audit.targets.*`. Unknown types are shown as their code.
 */
export const AUDIT_TARGET_TYPES = [
  'ai_usage',
  'analysis_run',
  'audit_log',
  'case',
  'document',
  'draft',
  'firm',
  'hearing',
  'invitation',
  'job',
  'qa_exchange',
  'session',
  'taxonomy_item',
  'template',
  'user',
] as const;

/**
 * The `admin:audit.actions.*` key of an entry's label. Before 2026-10-27 the server recorded the correct
 * password of a user with two-step verification as `auth.login.success` with `details.mfa_pending: true`,
 * although the second factor was still missing; such entries get the label of `auth.login.mfa_pending`.
 * `draft.exported` is labelled by its `format` and `mode` (since 2026-12-11 also PDF and the filing copy);
 * an entry without them, like every earlier one, is the Word file of the review copy.
 */
export function auditActionKey(action: string, details: Record<string, unknown> | null): string | null {
  if (action === 'auth.login.success' && details?.mfa_pending === true) return 'auth_login_mfa_pending';
  if (action === 'draft.exported') {
    const pdf = details?.format === 'pdf';
    if (details?.mode === 'filing') return pdf ? 'draft_exported_filing_pdf' : 'draft_exported_filing_docx';
    if (pdf) return 'draft_exported_pdf';
  }
  return codeKey(action);
}

export interface AuditSearchState {
  filters: AuditFilters;
  /** 1-based page number. */
  page: number;
}

/** Reads audit filters from the URL, silently dropping anything malformed. */
export function parseAuditSearchParams(params: URLSearchParams): AuditSearchState {
  const filters: AuditFilters = {};
  const action = params.get('action');
  if (action && AUDIT_ACTION_PATTERN.test(action)) filters.action = action;
  const actor = params.get('actor');
  if (isUuid(actor)) filters.actor_id = actor.toLowerCase();
  const from = params.get('from');
  if (isIsoDate(from)) filters.from = from;
  const to = params.get('to');
  if (isIsoDate(to)) filters.to = to;
  const rawPage = Number(params.get('page'));
  const page = Number.isInteger(rawPage) && rawPage > 1 && rawPage < 100_000 ? rawPage : 1;
  return { filters, page };
}

/** Serialises audit filters for the URL (`?action=&actor=&from=&to=&page=`). */
export function auditSearchParams(state: AuditSearchState): URLSearchParams {
  const params = new URLSearchParams();
  if (state.filters.action) params.set('action', state.filters.action);
  if (state.filters.actor_id) params.set('actor', state.filters.actor_id);
  if (state.filters.from) params.set('from', state.filters.from);
  if (state.filters.to) params.set('to', state.filters.to);
  if (state.page > 1) params.set('page', String(state.page));
  return params;
}

/** API query for one page of the audit log. */
export function buildAuditQuery(state: AuditSearchState, pageSize = AUDIT_PAGE_SIZE): AuditQuery {
  return { ...state.filters, limit: pageSize, offset: (Math.max(1, state.page) - 1) * pageSize };
}

/** Pretty JSON of audit details (rendered as plain text). */
export function formatDetails(details: Record<string, unknown> | null | undefined): string {
  if (!details || Object.keys(details).length === 0) return '';
  try {
    return JSON.stringify(details, null, 2);
  } catch {
    return '';
  }
}

// ---------------------------------------------------------------------------------------------
// Jobs
// ---------------------------------------------------------------------------------------------

export const JOBS_PAGE_SIZE = 50;

export function isJobStatus(value: string | null | undefined): value is JobStatus {
  return !!value && (JOB_STATUSES as readonly string[]).includes(value);
}

/** Splits `last_error` (`"code: message"`) into a translatable code and the raw text. */
export function parseJobError(lastError: string | null | undefined): { code: string | null; text: string } | null {
  if (!lastError) return null;
  const match = /^([a-z][a-z0-9_]{0,63}):\s*(.*)$/s.exec(lastError);
  if (!match) return { code: null, text: lastError };
  return { code: match[1] ?? null, text: match[2] ?? '' };
}

export const JOB_RETRY_REASONS = ['not_failed', 'target_missing', 'already_completed', 'busy', 'stale'] as const;
export type JobRetryReason = (typeof JOB_RETRY_REASONS)[number];

export function jobRetryReason(details: Record<string, unknown> | null | undefined): JobRetryReason | null {
  const reason = details?.['reason'];
  return typeof reason === 'string' && (JOB_RETRY_REASONS as readonly string[]).includes(reason)
    ? (reason as JobRetryReason)
    : null;
}

// ---------------------------------------------------------------------------------------------
// Taxonomy
// ---------------------------------------------------------------------------------------------

export const TAXONOMY_KINDS: readonly TaxonomyKind[] = ['case_type', 'procedural_stage', 'objective'];
/** Mirrors the backend: 2–40 chars of `[a-z0-9_]`, starting with a letter or digit. */
export const TAXONOMY_KEY_PATTERN = /^[a-z0-9][a-z0-9_]{1,39}$/;
export const TAXONOMY_LABEL_MAX = 100;
export const TAXONOMY_SORT_MAX = 100_000;

/** Server-equivalent label cleaning: strip control characters, trim. */
export function cleanLabel(value: string): string {
  // eslint-disable-next-line no-control-regex
  return value.replace(/[\u0000-\u001f\u007f]/g, '').trim();
}

export function isValidTaxonomyLabel(value: string): boolean {
  const cleaned = cleanLabel(value);
  return cleaned.length >= 1 && cleaned.length <= TAXONOMY_LABEL_MAX;
}

/** Suggests a key from a Hungarian label (`Polgári jog` → `polgari_jog`). */
export function suggestTaxonomyKey(label: string): string {
  return label
    .normalize('NFKD')
    .replace(/[̀-ͯ]/g, '')
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, '_')
    .replace(/^_+|_+$/g, '')
    .slice(0, 40);
}

/** Field names reported by a 422 `details.fields`, each with its first reason code. */
export function fieldErrors(details: Record<string, unknown> | null | undefined): Record<string, string> {
  const fields = details?.['fields'];
  const result: Record<string, string> = {};
  if (!fields || typeof fields !== 'object' || Array.isArray(fields)) return result;
  for (const [field, reasons] of Object.entries(fields as Record<string, unknown>)) {
    const first = Array.isArray(reasons) ? reasons[0] : reasons;
    if (typeof first === 'string') result[field] = first;
  }
  return result;
}
