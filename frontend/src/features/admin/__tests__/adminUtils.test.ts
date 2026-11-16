import { describe, expect, it } from 'vitest';
import { auditExportUrl } from '../../../api/admin';
import i18n from '../../../i18n';
import { moneyDisplay } from '../../../i18n/format';
import {
  AUDIT_ACTION_PREFIXES,
  aiModelChange,
  aiModelLabel,
  auditSearchParams,
  budgetInputValue,
  budgetLevel,
  budgetNotice,
  buildAuditQuery,
  codeKey,
  describeBudget,
  fieldErrors,
  formatCost,
  formatDetails,
  formatDisplayAmount,
  formatIsoDay,
  formatLatency,
  illustrativeModel,
  isIsoDate,
  isLocked,
  isPlausibleEmail,
  maxBudgetInput,
  MAX_BUDGET_USD,
  jobRetryReason,
  parseAuditSearchParams,
  parseBudgetInput,
  parseJobError,
  periodDays,
  presetPeriod,
  sameAiChoice,
  suggestTaxonomyKey,
  TAXONOMY_KEY_PATTERN,
  toDisplayAmount,
  validateDateRange,
} from '../adminUtils';
import { plain } from './adminFixtures';

/** The server's default `usd_inr_rate`. */
const RATE = 95.95;
const HU = moneyDisplay('hu', RATE);
const EN = moneyDisplay('en', RATE);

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
  it('formats costs with a fixed 4 decimals in US$ (rows and breakdowns line up)', () => {
    expect(plain(formatCost(12.3456, HU))).toBe('12,3456 USD');
    expect(plain(formatCost(80.5, HU))).toBe('80,5000 USD');
    expect(plain(formatCost('0.0123', HU))).toBe('0,0123 USD');
    expect(plain(formatCost(0.000042, HU))).toBe('< 0,0001 USD');
    expect(plain(formatCost(0, HU))).toBe('0,0000 USD');
    expect(formatCost(null, HU)).toBe('–');
    expect(formatCost('abc', HU)).toBe('–');
  });

  it('formats costs in rupees with 2 decimals in English, Hindi and Marathi', () => {
    expect(formatCost(12.3456, EN)).toBe('₹1,184.56');
    expect(formatCost(4.994, EN)).toBe('₹479.17');
    expect(formatCost('3.339', EN)).toBe('₹320.38');
    expect(formatCost(0.00001, EN)).toBe('< ₹0.01');
    expect(formatCost(0, EN)).toBe('₹0.00');
    expect(formatCost(null, EN)).toBe('–');
    expect(formatCost(12.3456, moneyDisplay('hi', RATE))).toBe('₹1,184.56');
    expect(formatCost(12_345.6, moneyDisplay('mr', RATE))).toBe('₹11,84,560.32');
  });

  it('formats totals and budgets with 2 decimals', () => {
    expect(plain(formatCost(80.5, HU, 2))).toBe('80,50 USD');
    expect(plain(formatCost(0.003, HU, 2))).toBe('< 0,01 USD');
    expect(formatCost(22.2883, EN, 2)).toBe('₹2,138.56');
    expect(formatCost(50, EN, 2)).toBe('₹4,797.50');
    expect(formatCost(0, EN, 2)).toBe('₹0.00');
  });

  it('gives charts their amounts in the currency shown, with whole-rupee axis steps (OB-24)', () => {
    expect(toDisplayAmount(2.8, EN)).toBeCloseTo(268.66, 2);
    expect(toDisplayAmount(2.8, HU)).toBe(2.8);
    expect(toDisplayAmount(2.8, moneyDisplay('en', null))).toBe(2.8);
    expect(formatDisplayAmount(75, EN, true)).toBe('₹75');
    expect(formatDisplayAmount(300, EN, true)).toBe('₹300');
    expect(formatDisplayAmount(0.25, EN, true)).toBe('₹0.25');
    expect(formatDisplayAmount(268.66, EN)).toBe('₹268.66');
    expect(formatDisplayAmount(75, EN)).toBe('₹75.00');
    expect(plain(formatDisplayAmount(0.7, HU, true))).toBe('0,70 USD');
    expect(plain(formatDisplayAmount(2.8, HU))).toBe('2,80 USD');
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

  it('shows the administrators a notice from 90 % (where the bar turns red) and once the budget is used up', () => {
    const notice = (monthly_usd: number | null, spent: number, exceeded?: boolean) =>
      budgetNotice(describeBudget({ monthly_usd, spent_this_month_usd: spent, exceeded }));
    expect(notice(100, 89.99, false)).toBeNull();
    expect(notice(100, 90, false)).toBe('nearly_used');
    expect(notice(100, 99.99, false)).toBe('nearly_used');
    expect(notice(100, 100, true)).toBe('used_up');
    expect(notice(50, 60)).toBe('used_up'); // spend above the budget, flag missing
    expect(notice(100, 10, true)).toBe('used_up'); // the server's flag wins
    // No notice without a budget, or with a budget of 0 (AI switched off on purpose).
    expect(notice(null, 1_000_000, false)).toBeNull();
    expect(notice(0, 0, true)).toBeNull();
  });

  it('validates the monthly budget input in US$ (empty = unlimited)', () => {
    expect(parseBudgetInput('', HU)).toEqual({ ok: true, value: null });
    expect(parseBudgetInput('  ', HU)).toEqual({ ok: true, value: null });
    expect(parseBudgetInput(0, HU)).toEqual({ ok: true, value: 0 });
    expect(parseBudgetInput(250.5, HU)).toEqual({ ok: true, value: 250.5 });
    expect(parseBudgetInput('12,5', HU)).toEqual({ ok: true, value: 12.5 });
    expect(parseBudgetInput(100_000, HU)).toEqual({ ok: true, value: 100_000 });
    expect(parseBudgetInput(100_000.01, HU)).toEqual({ ok: false, error: 'budget_range' });
    expect(parseBudgetInput(-1, HU)).toEqual({ ok: false, error: 'budget_range' });
    expect(parseBudgetInput(1.234, HU)).toEqual({ ok: false, error: 'budget_decimals' });
    expect(parseBudgetInput('1e3', HU)).toEqual({ ok: false, error: 'budget_invalid' });
    expect(parseBudgetInput(Number.NaN, HU)).toEqual({ ok: false, error: 'budget_invalid' });
    expect(budgetInputValue(50, HU)).toBe(50);
    expect(budgetInputValue(null, HU)).toBe('');
    expect(maxBudgetInput(HU)).toBe(MAX_BUDGET_USD);
  });

  it('takes the budget in whole rupees, saves it in US$ and reads it back as typed', () => {
    const max = Math.floor(MAX_BUDGET_USD * RATE);
    expect(maxBudgetInput(EN)).toBe(max);
    for (const [inr, usd] of [
      [1, 0.01],
      [99, 1.03],
      [2500, 26.06],
      [99_999, 1042.2],
      [100_000, 1042.21],
      [max, MAX_BUDGET_USD],
    ] as const) {
      expect(parseBudgetInput(inr, EN)).toEqual({ ok: true, value: usd });
      expect(budgetInputValue(usd, EN)).toBe(inr);
    }
    expect(parseBudgetInput('2,500', EN)).toEqual({ ok: true, value: 26.06 });
    expect(parseBudgetInput('', EN)).toEqual({ ok: true, value: null });
    expect(budgetInputValue(null, EN)).toBe('');
    expect(parseBudgetInput(0, EN)).toEqual({ ok: true, value: 0 });
    expect(parseBudgetInput(max + 1, EN)).toEqual({ ok: false, error: 'budget_range_inr' });
    expect(parseBudgetInput(-1, EN)).toEqual({ ok: false, error: 'budget_range_inr' });
    expect(parseBudgetInput(2.5, EN)).toEqual({ ok: false, error: 'budget_whole_rupees' });
    expect(parseBudgetInput('abc', EN)).toEqual({ ok: false, error: 'budget_invalid' });
  });

  it.each([88, RATE, 99.99, 83.1234])('reads every whole-rupee budget back exactly at rate %s', (rate) => {
    const display = moneyDisplay('en', rate);
    const wrong: number[] = [];
    for (let inr = 1; inr <= 30_000; inr += 1) {
      const result = parseBudgetInput(inr, display);
      if (!result.ok || result.value === null || result.value <= 0 || budgetInputValue(result.value, display) !== inr) {
        wrong.push(inr);
      }
    }
    expect(wrong).toEqual([]);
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

describe('AI model settings helpers', () => {
  it('names the models a firm can choose and keeps any other id', () => {
    expect(aiModelLabel('claude-opus-5-5')).toBe('Claude Opus 5.5');
    expect(aiModelLabel('claude-haiku-5-5')).toBe('Claude Haiku 5.5');
    expect(aiModelLabel('claude-opus-5')).toBe('claude-opus-5');
  });

  it('compares choices, null meaning the deployment default', () => {
    expect(sameAiChoice(null, null)).toBe(true);
    expect(sameAiChoice(null, { model: 'm', effort: 'low' })).toBe(false);
    expect(sameAiChoice({ model: 'm', effort: 'low' }, { model: 'm', effort: 'low' })).toBe(true);
    expect(sameAiChoice({ model: 'm', effort: 'low' }, { model: 'm', effort: 'high' })).toBe(false);
  });

  it('reads a firm.ai_model_settings_changed entry and rejects anything else', () => {
    const details = {
      feature: 'revise',
      previous_model: 'claude-opus-5-5',
      previous_effort: 'high',
      previous_is_default: true,
      new_model: 'claude-sonnet-5-5',
      new_effort: 'xhigh',
      new_is_default: false,
    };
    expect(aiModelChange('firm.ai_model_settings_changed', details)).toEqual({
      feature: 'revise',
      previous: { model: 'claude-opus-5-5', effort: 'high', isDefault: true },
      next: { model: 'claude-sonnet-5-5', effort: 'xhigh', isDefault: false },
    });
    expect(aiModelChange('settings.updated', details)).toBeNull();
    expect(aiModelChange('firm.ai_model_settings_changed', null)).toBeNull();
    expect(aiModelChange('firm.ai_model_settings_changed', { ...details, feature: 'chat' })).toBeNull();
    expect(aiModelChange('firm.ai_model_settings_changed', { ...details, new_effort: 'x:y' })).toBeNull();
    expect(aiModelChange('firm.ai_model_settings_changed', { ...details, previous_model: 3 })).toBeNull();
  });

  it('labels the audit action in every interface language', () => {
    for (const lng of ['en', 'hu', 'hi', 'mr']) {
      expect(i18n.exists('admin:audit.actions.firm_ai_model_settings_changed', { lng })).toBe(true);
    }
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
