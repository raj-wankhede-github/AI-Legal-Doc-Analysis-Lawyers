/**
 * The firm's AI usage report and budget (`/api/admin/usage`).
 *
 * Money values arrive as JSON numbers (aggregates 4 decimals, single calls 6 decimals, budgets
 * 2 decimals); the UI still formats them defensively because they are rendered as text.
 */
import { keepPreviousData, useQuery } from '@tanstack/react-query';
import { api, buildQuery } from '../client';
import type { Id, IsoDate, IsoDateTime, UserRef } from '../types';
import type { AiFeature } from './aiSettings';
import { downloadCsvExport, type CsvExportResult } from './csvExport';
import { adminKeys } from './keys';

export type AiUsageStatus = 'ok' | 'error' | 'refusal' | 'truncated';

export interface UsagePeriodParams {
  from: IsoDate;
  to: IsoDate;
}

export interface UsagePeriod extends UsagePeriodParams {
  days?: number;
}

export interface UsageTotals {
  cost_usd: number;
  input_tokens: number;
  output_tokens: number;
  cache_read_input_tokens: number;
  cache_creation_input_tokens?: number;
  runs: number;
  /** Calls whose status is not `ok` (error, refusal, truncated). */
  errors: number;
}

export interface UsageBudget {
  /** `null` = unlimited. */
  monthly_usd: number | null;
  /** Always the current UTC month, independent of the selected period. */
  spent_this_month_usd: number;
  remaining_usd?: number | null;
  /** True when new AI work is refused (402 `ai_budget_exceeded`). */
  exceeded?: boolean;
}

export interface UsageDay {
  date: IsoDate;
  cost_usd: number;
  runs: number;
}

export interface CaseRef {
  id: Id;
  title: string;
}

export interface UsageByUser {
  user: UserRef | null;
  cost_usd: number;
  runs: number;
}

export interface UsageByCase {
  case: CaseRef | null;
  cost_usd: number;
  runs: number;
}

export interface UsageByPurpose {
  purpose: string;
  cost_usd: number;
  runs: number;
}

/** Calls per AI feature and how many of them were cut off at the output cap (status `truncated`). */
export interface UsageByFeature {
  feature: AiFeature;
  runs: number;
  truncated: number;
}

export interface UsageCall {
  id: Id;
  purpose: string;
  model: string;
  status: AiUsageStatus;
  cost_usd: number;
  input_tokens: number;
  output_tokens: number;
  cache_read_input_tokens?: number;
  latency_ms: number;
  created_at: IsoDateTime;
  user: UserRef | null;
  case: CaseRef | null;
  error_code: string | null;
  /** Run through the Message Batches API (batch drafting): half price; the latency is submission to result. */
  batch?: boolean;
}

export interface UsageReport {
  period: UsagePeriod;
  totals: UsageTotals;
  budget: UsageBudget;
  by_day: UsageDay[];
  by_user: UsageByUser[];
  by_case: UsageByCase[];
  by_purpose: UsageByPurpose[];
  /** Only features with calls in the period, in the order of `AI_FEATURES`. */
  by_feature: UsageByFeature[];
  recent: UsageCall[];
}

export const USAGE_EXPORT_PATH = '/api/admin/usage/export.csv';

/** Relative URL of the usage CSV of a period: one row per AI call, amounts in US$ (used as the link `href`). */
export function usageExportUrl(period: UsagePeriodParams): string {
  return USAGE_EXPORT_PATH + buildQuery({ from: period.from, to: period.to });
}

/**
 * Downloads the usage CSV of a period and hands it to `save` (default: browser download). Throws
 * `ApiError` on failure so the caller can show a translated message.
 */
export function downloadUsageCsv(
  period: UsagePeriodParams,
  save: (blob: Blob, filename: string) => void,
): Promise<CsvExportResult> {
  return downloadCsvExport(USAGE_EXPORT_PATH, { from: period.from, to: period.to }, 'verdictum-ai-usage.csv', save);
}

export const usageApi = {
  usage: (period: UsagePeriodParams, signal?: AbortSignal) =>
    api.get<UsageReport>('/api/admin/usage', { signal, query: { from: period.from, to: period.to } }),
  /** Without a period the server reports the current UTC month. */
  currentMonthUsage: (signal?: AbortSignal) => api.get<UsageReport>('/api/admin/usage', { signal }),
};

export function useUsageReport(period: UsagePeriodParams | null) {
  return useQuery({
    queryKey: adminKeys.usage(period ?? { from: '', to: '' }),
    queryFn: ({ signal }) => {
      if (!period) throw new Error('useUsageReport: period is required');
      return usageApi.usage(period, signal);
    },
    enabled: period !== null,
    placeholderData: keepPreviousData,
    staleTime: 60_000,
  });
}

/**
 * The current month's usage report, for firm administrators only: pass `enabled = false` for any
 * other role, so that no request is made (the API answers 403). Shared by the dashboard tile and
 * the budget notice of every page, so they make one request. The notice stays mounted while the
 * administrator moves between pages, so the report is also refreshed every five minutes while the
 * window is visible (and, as every query, when it regains focus). No retry: an error only hides them.
 */
export function useCurrentMonthUsage(enabled: boolean) {
  return useQuery({
    queryKey: adminKeys.currentMonthUsage,
    queryFn: ({ signal }) => usageApi.currentMonthUsage(signal),
    enabled,
    retry: false,
    staleTime: 60_000,
    refetchInterval: 5 * 60_000,
  });
}
