import { describe, expect, it } from 'vitest';
import { auditExportUrl } from '../../../api/admin';
import i18n from '../../../i18n';
import {
  AUDIT_ACTION_PREFIXES,
  auditSearchParams,
  budgetLevel,
  buildAuditQuery,
  codeKey,
  describeBudget,
  fieldErrors,
  formatCost,
  formatDetails,
  formatIsoDay,
  formatLatency,
  illustrativeModel,
  isIsoDate,
  isLocked,
  isPlausibleEmail,
  jobRetryReason,
  parseAuditSearchParams,
  parseBudgetInput,
  parseJobError,
  periodDays,
  presetPeriod,
  suggestTaxonomyKey,
  TAXONOMY_KEY_PATTERN,
  validateDateRange,
} from '../adminUtils';
import { plain } from './adminFixtures';

const NOW = new Date('2026-10-17T10:00:00Z');

describe('dates and periods', () => {
  it('accepts only real ISO calendar days in the server range', () => {
    expect(isIsoDate('2026-10-17')).toBe(true);
    expect(isIsoDate('2024-02-29')).toBe(true);
    expect(isIsoDate('2026-02-29')).toBe(false);
    expect(isIsoDate('2026-13-01')).toBe(false);
    expect(isIsoDate('1999-12-31')).toBe(false);
    expect(isIsoDate('2026-1-01')).toBe(false);
    expect(isIsoDate(' 2026-10-17')).toBe(false);
    expect(isIsoDate('')).toBe(false);
    expect(isIsoDate(null)).toBe(false);
  });

  it('computes preset periods in UTC', () => {
    expect(presetPeriod('this_month', NOW)).toEqual({ from: '2026-10-01', to: '2026-10-17' });
    expect(presetPeriod('last_month', NOW)).toEqual({ from: '2026-09-01', to: '2026-09-30' });
    expect(presetPeriod('last_30_days', NOW)).toEqual({ from: '2026-09-18', to: '2026-10-17' });
    expect(presetPeriod('last_90_days', NOW)).toEqual({ from: '2026-07-20', to: '2026-10-17' });
    expect(presetPeriod('this_year', NOW)).toEqual({ from: '2026-01-01', to: '2026-10-17' });
    expect(presetPeriod('last_month', new Date('2026-01-05T00:30:00Z'))).toEqual({
      from: '2025-12-01',
      to: '2025-12-31',
    });
    // Late evening in a UTC+ zone is still the UTC day the server uses.
    expect(presetPeriod('this_month', new Date('2026-10-31T23:59:59Z'))).toEqual({
      from: '2026-10-01',
      to: '2026-10-31',
    });
  });

  it('validates date ranges', () => {
    expect(periodDays('2026-10-01', '2026-10-17')).toBe(17);
    expect(validateDateRange('', '')).toBeNull();
    expect(validateDateRange('', '', { required: true })).toBe('invalid_date');
    expect(validateDateRange('2026-10-01', '')).toBeNull();
    expect(validateDateRange('2026-10-18', '2026-10-17')).toBe('after_to');
    expect(validateDateRange('2026-02-30', '2026-10-17')).toBe('invalid_date');
    expect(validateDateRange('2025-01-01', '2026-01-02', { maxDays: 366 })).toBe('period_too_long');
    expect(validateDateRange('2025-01-01', '2026-01-01', { maxDays: 366 })).toBeNull();
  });

  it('formats API days without shifting them into the local time zone', () => {
    expect(formatIsoDay('2026-10-01', 'hu')).toBe('2026. okt. 1.');
    expect(formatIsoDay('2026-10-07', 'hu', 'short')).toBe('10. 07.');
    expect(formatIsoDay('not-a-date', 'hu')).toBe('not-a-date');
  });
});

describe('money and budget', () => {
  it('formats costs with a fixed 4 decimals (rows and breakdowns line up)', () => {
    expect(plain(formatCost(12.3456, 'hu'))).toBe('12,3456 USD');
    expect(plain(formatCost(80.5, 'hu'))).toBe('80,5000 USD');
    expect(plain(formatCost('0.0123', 'hu'))).toBe('0,0123 USD');
    expect(plain(formatCost(0.000042, 'hu'))).toBe('< 0,0001 USD');
    expect(plain(formatCost(0, 'hu'))).toBe('0,0000 USD');
    expect(formatCost(12.3456, 'en')).toBe('US$12.3456');
    expect(formatCost(4.994, 'en')).toBe('US$4.9940');
    expect(formatCost(3.339, 'en')).toBe('US$3.3390');
    expect(formatCost(null, 'hu')).toBe('–');
    expect(formatCost('abc', 'hu')).toBe('–');
  });

  it('formats totals and budgets with 2 decimals', () => {
    expect(formatCost(22.2883, 'en', 2)).toBe('US$22.29');
    expect(formatCost(50, 'en', 2)).toBe('US$50.00');
    expect(plain(formatCost(80.5, 'hu', 2))).toBe('80,50 USD');
    expect(formatCost(0.003, 'en', 2)).toBe('< US$0.01');
    expect(formatCost(0, 'en', 2)).toBe('US$0.00');
  });

  it('formats latency', () => {
    expect(plain(formatLatency(850, 'hu'))).toBe('850 ms');
    expect(plain(formatLatency(12_400, 'hu'))).toBe('12,4 s');
    expect(formatLatency(-1, 'hu')).toBe('–');
  });

  it('applies the 75 % / 90 % budget thresholds', () => {
    expect(budgetLevel(0)).toBe('ok');
    expect(budgetLevel(74.99)).toBe('ok');
    expect(budgetLevel(75)).toBe('warning');
    expect(budgetLevel(89.99)).toBe('warning');
    expect(budgetLevel(90)).toBe('critical');
    expect(budgetLevel(140)).toBe('critical');
  });

  it('describes unlimited, disabled and limited budgets', () => {
    expect(describeBudget({ monthly_usd: null, spent_this_month_usd: 3 })).toEqual({ kind: 'unlimited', spent: 3 });
    expect(describeBudget({ monthly_usd: 0, spent_this_month_usd: 0 })).toEqual({ kind: 'disabled', spent: 0 });
    expect(describeBudget({ monthly_usd: 100, spent_this_month_usd: 80, remaining_usd: 20, exceeded: false })).toEqual({
      kind: 'limited',
      spent: 80,
      limit: 100,
      percent: 80,
      level: 'warning',
      remaining: 20,
      exceeded: false,
    });
    const over = describeBudget({ monthly_usd: 50, spent_this_month_usd: 60 });
    expect(over.kind === 'limited' && over.exceeded && over.remaining === 0 && over.level === 'critical').toBe(true);
  });

  it('validates the monthly budget input (empty = unlimited)', () => {
    expect(parseBudgetInput('')).toEqual({ ok: true, value: null });
    expect(parseBudgetInput('  ')).toEqual({ ok: true, value: null });
    expect(parseBudgetInput(0)).toEqual({ ok: true, value: 0 });
    expect(parseBudgetInput(250.5)).toEqual({ ok: true, value: 250.5 });
    expect(parseBudgetInput('12,5')).toEqual({ ok: true, value: 12.5 });
    expect(parseBudgetInput(100_000)).toEqual({ ok: true, value: 100_000 });
    expect(parseBudgetInput(100_000.01)).toEqual({ ok: false, error: 'budget_range' });
    expect(parseBudgetInput(-1)).toEqual({ ok: false, error: 'budget_range' });
    expect(parseBudgetInput(1.234)).toEqual({ ok: false, error: 'budget_decimals' });
    expect(parseBudgetInput('1e3')).toEqual({ ok: false, error: 'budget_invalid' });
    expect(parseBudgetInput(Number.NaN)).toEqual({ ok: false, error: 'budget_invalid' });
  });

  it("recognises the demo seed's illustrative usage rows, in both stored label forms", () => {
    expect(illustrativeModel('claude-opus-5-5 (illustrative)')).toBe('claude-opus-5-5');
    // Databases seeded before 2026-10-21 store the Hungarian label.
    expect(illustrativeModel('claude-opus-5-5 (illusztratív)')).toBe('claude-opus-5-5');
    expect(illustrativeModel('claude-opus-5-5')).toBeNull();
    expect(illustrativeModel('demo')).toBeNull();
    expect(illustrativeModel('claude-opus-5-5 (illustrative) v2')).toBeNull();
    expect(illustrativeModel('claude-opus-5-5(illustrative)')).toBeNull();
    expect(illustrativeModel(' (illustrative)')).toBeNull();
  });
});

describe('audit filters', () => {
  const ACTOR = '11111111-1111-4111-8111-111111111111';

  it('reads valid filters from the URL and drops malformed values', () => {
    const state = parseAuditSearchParams(
      new URLSearchParams({ action: 'auth.', actor: ACTOR, from: '2026-10-01', to: '2026-10-17', page: '3' }),
    );
    expect(state).toEqual({
      filters: { action: 'auth.', actor_id: ACTOR, from: '2026-10-01', to: '2026-10-17' },
      page: 3,
    });
    const hostile = parseAuditSearchParams(
      new URLSearchParams({ action: 'auth.%', actor: "1' OR 1=1", from: '2026-02-31', to: 'yesterday', page: '-2' }),
    );
    expect(hostile).toEqual({ filters: {}, page: 1 });
  });

  it('round-trips filters through the URL and builds paged API queries', () => {
    const state = { filters: { action: 'user.', actor_id: ACTOR, from: '2026-10-01' }, page: 2 };
    const params = auditSearchParams(state);
    expect(params.toString()).toBe(`action=user.&actor=${ACTOR}&from=2026-10-01&page=2`);
    expect(parseAuditSearchParams(params)).toEqual(state);
    expect(buildAuditQuery(state)).toEqual({ action: 'user.', actor_id: ACTOR, from: '2026-10-01', limit: 50, offset: 50 });
    expect(buildAuditQuery({ filters: {}, page: 1 })).toEqual({ limit: 50, offset: 0 });
  });

  it('builds the CSV export URL from the same filters', () => {
    expect(auditExportUrl({})).toBe('/api/admin/audit/export.csv');
    expect(auditExportUrl({ action: 'auth.', actor_id: ACTOR, from: '2026-10-01', to: '2026-10-17' })).toBe(
      `/api/admin/audit/export.csv?action=auth.&actor_id=${ACTOR}&from=2026-10-01&to=2026-10-17`,
    );
  });

  it('pretty-prints details as plain JSON text', () => {
    expect(formatDetails(null)).toBe('');
    expect(formatDetails({})).toBe('');
    expect(formatDetails({ a: '<b>x</b>' })).toBe('{\n  "a": "<b>x</b>"\n}');
  });
});

describe('audit action prefixes', () => {
  it('include the firm actions (legal profile changed, defaults installed), each with a label', () => {
    expect(AUDIT_ACTION_PREFIXES).toContain('firm.');
    expect(AUDIT_ACTION_PREFIXES.filter((prefix) => prefix === 'firm.')).toHaveLength(1);
    for (const action of ['firm.legal_profile_changed', 'firm.defaults_installed', 'document.language_changed']) {
      const key = codeKey(action);
      expect(key && i18n.exists(`admin:audit.actions.${key}`, { lng: 'en' })).toBe(true);
    }
    expect(i18n.exists('admin:audit.prefixes.firm', { lng: 'en' })).toBe(true);
  });
});

describe('misc helpers', () => {
  it('turns API codes into safe i18n key segments', () => {
    expect(codeKey('analysis.facts')).toBe('analysis_facts');
    expect(codeKey('qa')).toBe('qa');
    expect(codeKey('errors:x')).toBeNull();
    expect(codeKey('a b')).toBeNull();
    expect(codeKey('')).toBeNull();
  });

  it('parses job errors and retry refusal reasons', () => {
    expect(parseJobError('pdf_encrypted: The PDF is encrypted')).toEqual({
      code: 'pdf_encrypted',
      text: 'The PDF is encrypted',
    });
    expect(parseJobError('Something odd')).toEqual({ code: null, text: 'Something odd' });
    expect(parseJobError(null)).toBeNull();
    expect(jobRetryReason({ reason: 'busy' })).toBe('busy');
    expect(jobRetryReason({ reason: '__proto__' })).toBeNull();
    expect(jobRetryReason(null)).toBeNull();
  });

  it('validates e-mails, lockouts and taxonomy keys', () => {
    expect(isPlausibleEmail('uj.kollega@kovacs-tarsai.hu')).toBe(true);
    expect(isPlausibleEmail('no-at-sign')).toBe(false);
    expect(isPlausibleEmail('a@b')).toBe(false);
    expect(isLocked({ locked_until: '2026-10-17T10:15:00Z' }, NOW)).toBe(true);
    expect(isLocked({ locked_until: '2026-10-17T09:15:00Z' }, NOW)).toBe(false);
    expect(isLocked({ locked_until: null }, NOW)).toBe(false);
    expect(TAXONOMY_KEY_PATTERN.test('polgari_jog')).toBe(true);
    expect(TAXONOMY_KEY_PATTERN.test('_polgari')).toBe(false);
    expect(TAXONOMY_KEY_PATTERN.test('Polgari')).toBe(false);
    expect(TAXONOMY_KEY_PATTERN.test('p')).toBe(false);
    expect(suggestTaxonomyKey('Polgári jog – peres eljárás')).toBe('polgari_jog_peres_eljaras');
  });

  it('extracts the first reason per field from validation details', () => {
    expect(fieldErrors({ fields: { key: ['invalid_key'], label_hu: 'invalid_label' } })).toEqual({
      key: 'invalid_key',
      label_hu: 'invalid_label',
    });
    expect(fieldErrors({ fields: [] })).toEqual({});
    expect(fieldErrors(null)).toEqual({});
  });
});
