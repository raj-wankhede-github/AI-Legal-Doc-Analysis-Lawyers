/**
 * Small read-only queries the cases feature needs from other domains (taxonomy options,
 * analysis progress for the workflow stepper, the admin's monthly AI cost). Keys are distinct
 * from the owning features' keys so cached data shapes never collide, but they sit under the
 * same prefixes so the owners' invalidations refresh them too.
 */
import { useQuery } from '@tanstack/react-query';
import { useMemo } from 'react';
import { useTranslation } from 'react-i18next';
import { taxonomyLabel, useTaxonomy } from '../../api/auth';
import { api, apiPath } from '../../api/client';
import type { Tax } from '../../api/types';
import type { AnalysisRunLite } from './caseUtils';

export interface SelectOption {
  value: string;
  label: string;
}

function toOptions(items: readonly Tax[] | undefined, language: string): SelectOption[] {
  return (items ?? []).map((item) => ({ value: item.key, label: taxonomyLabel(item, language) ?? item.key }));
}

/** Case type / procedural stage options labelled in the current UI language. */
export function useTaxonomyOptions() {
  const taxonomyQuery = useTaxonomy();
  const { i18n } = useTranslation();
  const language = i18n.resolvedLanguage ?? i18n.language;
  const data = taxonomyQuery.data;
  const options = useMemo(
    () => ({
      caseTypes: toOptions(data?.case_types, language),
      stages: toOptions(data?.procedural_stages, language),
    }),
    [data, language],
  );
  return { ...options, isPending: taxonomyQuery.isPending, error: taxonomyQuery.error, refetch: taxonomyQuery.refetch };
}

/** Analysis runs of a case (step + status only) for the workflow stepper. Members only. */
export function useCaseAnalysesProgress(caseId: string, enabled: boolean) {
  return useQuery({
    queryKey: ['cases', caseId, 'analyses', 'workflow'] as const,
    queryFn: async ({ signal }) => {
      const runs = await api.get<unknown>(apiPath`/api/cases/${caseId}/analyses`, { signal });
      if (!Array.isArray(runs)) return [] as AnalysisRunLite[];
      const result: AnalysisRunLite[] = [];
      for (const run of runs as unknown[]) {
        if (!run || typeof run !== 'object') continue;
        const { step, status } = run as Record<string, unknown>;
        if (typeof step === 'string' && typeof status === 'string') result.push({ step, status });
      }
      return result;
    },
    enabled: enabled && !!caseId,
    staleTime: 30_000,
    refetchInterval: (query) =>
      query.state.data?.some((run) => run.status === 'queued' || run.status === 'running') ? 5_000 : false,
  });
}

/** Subset of `GET /api/admin/usage` shown on the dashboard. Numbers may arrive as strings. */
export interface UsageSnapshot {
  totals?: { cost_usd?: number | string | null; runs?: number | null };
  budget?: { monthly_usd?: number | string | null; spent_this_month_usd?: number | string | null };
}

/** Current-month AI usage for firm admins (the server defaults the period to this month). */
export function useMonthlyAiUsage(enabled: boolean) {
  return useQuery({
    queryKey: ['admin', 'usage', { scope: 'dashboard_current_month' }] as const,
    queryFn: ({ signal }) => api.get<UsageSnapshot>('/api/admin/usage', { signal }),
    enabled,
    retry: false,
    staleTime: 60_000,
  });
}

/** Parses API decimals (number or numeric string); `null` for anything else. */
export function toAmount(value: number | string | null | undefined): number | null {
  if (value === null || value === undefined || value === '') return null;
  const amount = typeof value === 'number' ? value : Number(value);
  return Number.isFinite(amount) ? amount : null;
}
