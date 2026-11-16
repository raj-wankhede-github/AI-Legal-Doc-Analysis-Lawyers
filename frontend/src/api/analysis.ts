/**
 * Guided multi-step AI analysis (spec §5 "Analysis", §8 output schemas).
 *
 * - `POST /api/cases/{id}/analyses` `{step, instructions?}` → 202 {@link AnalysisRun} (queued job)
 * - `GET  /api/cases/{id}/analyses?step=` → {@link AnalysisRunSummary}[] (newest first)
 * - `GET  /api/analyses/{id}` → {@link AnalysisRun} (with the verified `result`)
 * - `GET  /api/analyses/{id}/export.docx` (viewer+, succeeded runs) → DOCX attachment (audited)
 *
 * Every response is validated by the normalisers in `features/analysis/normalize.ts` before it
 * reaches React: AI output is untrusted, so enum values are checked against allow-lists (they are
 * used as i18n keys and colour lookups) and malformed shapes degrade to empty values instead of
 * crashing the page.
 */
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { normalizeRun, normalizeRunList, toRunSummary } from '../features/analysis/normalize';
import { api, apiPath, downloadAndSave, hasErrorCode } from './client';
import type { Id, IsoDateTime, ReviewSummary, Support, UserRef, VerifiedSource } from './types';

// ---------------------------------------------------------------------------------------------
// Runs
// ---------------------------------------------------------------------------------------------

export type AnalysisStep = 'facts' | 'issues' | 'evidence';
/** Steps in guided order (1. facts → 2. issues → 3. evidence). */
export const ANALYSIS_STEPS: readonly AnalysisStep[] = ['facts', 'issues', 'evidence'];

export type AnalysisStatus = 'queued' | 'running' | 'succeeded' | 'failed';
export const ANALYSIS_STATUSES: readonly AnalysisStatus[] = ['queued', 'running', 'succeeded', 'failed'];

/** Lawyer guidance limit enforced by the API (`instructions: str ≤ 4000`). */
export const MAX_ANALYSIS_INSTRUCTIONS = 4000;
/** Poll interval while a run is queued or running. */
export const ANALYSIS_POLL_INTERVAL_MS = 2000;

export interface AnalysisRunSummary {
  id: Id;
  step: AnalysisStep;
  status: AnalysisStatus;
  created_at: IsoDateTime;
  completed_at: IsoDateTime | null;
  created_by: UserRef | null;
  error_code: string | null;
}

/** How much of the case the run could take into account (spec §8 `select_passages`). */
export interface AnalysisContextInfo {
  included_passages: number;
  total_passages: number;
  truncated: boolean;
  estimated_tokens: number;
  /** Documents left out as possible duplicates of a document still in the case (0 for runs before FU-36). */
  excluded_duplicates: number;
}

export interface AnalysisUsage {
  input_tokens: number;
  output_tokens: number;
  /** Decimal as sent by the API (string or number). */
  cost_usd: string | number | null;
}

export interface AnalysisRun extends AnalysisRunSummary {
  case_id: Id;
  instructions: string | null;
  /**
   * Raw verified output (FactsResult | IssuesResult | EvidenceResult). Untrusted JSON: render it
   * only through `parseAnalysisResult` (features/analysis/normalize.ts).
   */
  result: unknown;
  context_info: AnalysisContextInfo | null;
  model: string | null;
  prompt_version: string | null;
  usage: AnalysisUsage | null;
  error_message: string | null;
}

export interface StartAnalysisRequest {
  step: AnalysisStep;
  instructions?: string;
}

export function isActiveStatus(status: AnalysisStatus | undefined | null): boolean {
  return status === 'queued' || status === 'running';
}

// ---------------------------------------------------------------------------------------------
// Verified result shapes (spec §8: annotate() adds `support` next to every `sources` list and a
// top-level `review`).
// ---------------------------------------------------------------------------------------------

/** An item backed by verified sources. */
export interface Sourced {
  sources: VerifiedSource[];
  support: Support;
}

export interface Party extends Sourced {
  name: string;
  role: string;
  details: string;
}

export type DatePrecision = 'day' | 'month' | 'year' | 'unknown';
export const DATE_PRECISIONS: readonly DatePrecision[] = ['day', 'month', 'year', 'unknown'];

export interface TimelineEvent extends Sourced {
  date: string;
  date_precision: DatePrecision;
  description: string;
}

export interface Amount extends Sourced {
  amount: string;
  currency: string;
  description: string;
}

export interface Claim extends Sourced {
  description: string;
  claimant: string;
}

export interface DocumentOverview {
  document_ref: string;
  doc_type: string;
  summary: string;
}

export interface FactsResult {
  case_summary: string;
  parties: Party[];
  timeline: TimelineEvent[];
  amounts: Amount[];
  claims: Claim[];
  documents: DocumentOverview[];
  open_questions: string[];
  review: ReviewSummary;
}

export type PositionStrength = 'strong' | 'moderate' | 'weak' | 'unclear';
export const POSITION_STRENGTHS: readonly PositionStrength[] = ['strong', 'moderate', 'weak', 'unclear'];

export interface Point extends Sourced {
  text: string;
}

export interface Issue {
  title: string;
  description: string;
  legal_basis: string[];
  position_strength: PositionStrength;
  supporting_points: Point[];
  counter_arguments: Point[];
  evidence_needed: string[];
}

export interface IssuesResult {
  overall_assessment: string;
  issues: Issue[];
  review: ReviewSummary;
}

export type EvidenceStatus = 'supported' | 'partially_supported' | 'unsupported' | 'contradicted';
export const EVIDENCE_STATUSES: readonly EvidenceStatus[] = [
  'supported',
  'partially_supported',
  'unsupported',
  'contradicted',
];

export type Priority = 'high' | 'medium' | 'low';
export const PRIORITIES: readonly Priority[] = ['high', 'medium', 'low'];

export interface EvidenceItem extends Sourced {
  claim: string;
  status: EvidenceStatus;
  gap: string;
  recommended_evidence: string;
}

export interface MissingEvidence {
  description: string;
  why_needed: string;
  priority: Priority;
}

export interface Contradiction extends Sourced {
  description: string;
}

export interface EvidenceResult {
  items: EvidenceItem[];
  missing_evidence: MissingEvidence[];
  contradictions: Contradiction[];
  review: ReviewSummary;
}

export type AnalysisResult =
  | { step: 'facts'; data: FactsResult }
  | { step: 'issues'; data: IssuesResult }
  | { step: 'evidence'; data: EvidenceResult };

// ---------------------------------------------------------------------------------------------
// Endpoints
// ---------------------------------------------------------------------------------------------

export const analysisKeys = {
  /** Prefix of every run list of a case. */
  all: (caseId: Id) => ['cases', caseId, 'analyses'] as const,
  list: (caseId: Id, step: AnalysisStep | 'all') => ['cases', caseId, 'analyses', step] as const,
  detail: (analysisId: Id) => ['analyses', analysisId] as const,
};

export const analysisApi = {
  list: async (caseId: Id, step?: AnalysisStep, signal?: AbortSignal): Promise<AnalysisRunSummary[]> =>
    normalizeRunList(await api.get<unknown>(apiPath`/api/cases/${caseId}/analyses`, { query: { step }, signal })),

  get: async (analysisId: Id, signal?: AbortSignal): Promise<AnalysisRun> =>
    normalizeRun(await api.get<unknown>(apiPath`/api/analyses/${analysisId}`, { signal })),

  start: async (caseId: Id, request: StartAnalysisRequest): Promise<AnalysisRun> => {
    const instructions = request.instructions?.trim();
    const body: StartAnalysisRequest = instructions ? { step: request.step, instructions } : { step: request.step };
    return normalizeRun(await api.post<unknown>(apiPath`/api/cases/${caseId}/analyses`, body));
  },

  /** API path of the Word export of a succeeded run. */
  exportPath: (analysisId: Id): string => apiPath`/api/analyses/${analysisId}/export.docx`,
  /** Downloads the Word export of a succeeded run (server file name, or `fallbackName`). */
  exportDocx: (analysisId: Id, fallbackName: string): Promise<void> =>
    downloadAndSave(analysisApi.exportPath(analysisId), fallbackName),
};

function pollWhileActive(runs: readonly { status: AnalysisStatus }[] | undefined): number | false {
  return runs?.some((run) => isActiveStatus(run.status)) ? ANALYSIS_POLL_INTERVAL_MS : false;
}

/**
 * All runs of a case (every step, newest first). Polls every {@link ANALYSIS_POLL_INTERVAL_MS}
 * while any run is queued or running, so the stepper and status panels stay live.
 */
export function useAnalysisRuns(caseId: Id) {
  return useQuery({
    queryKey: analysisKeys.list(caseId, 'all'),
    queryFn: ({ signal }) => analysisApi.list(caseId, undefined, signal),
    refetchInterval: (query) => pollWhileActive(query.state.data),
    refetchIntervalInBackground: false,
  });
}

/**
 * One run with its result. Finished runs are immutable (cached forever); unfinished ones are
 * polled until they finish.
 */
export function useAnalysisRun(analysisId: Id | null) {
  return useQuery({
    queryKey: analysisKeys.detail(analysisId ?? ''),
    queryFn: ({ signal }) => analysisApi.get(analysisId ?? '', signal),
    enabled: !!analysisId,
    staleTime: (query) => (query.state.data && !isActiveStatus(query.state.data.status) ? Infinity : 0),
    refetchInterval: (query) => (query.state.data && isActiveStatus(query.state.data.status) ? ANALYSIS_POLL_INTERVAL_MS : false),
  });
}

/** Starts a run (editor+). The new run is inserted into the cached list immediately. */
export function useStartAnalysis(caseId: Id) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (request: StartAnalysisRequest) => analysisApi.start(caseId, request),
    onSuccess: (run) => {
      queryClient.setQueryData(analysisKeys.detail(run.id), run);
      queryClient.setQueryData<AnalysisRunSummary[]>(analysisKeys.list(caseId, 'all'), (current) => [
        toRunSummary(run),
        ...(current ?? []).filter((item) => item.id !== run.id),
      ]);
      void queryClient.invalidateQueries({ queryKey: analysisKeys.all(caseId) });
      // Case counters (overview tab) include the number of analyses.
      void queryClient.invalidateQueries({ queryKey: ['cases', caseId], exact: true });
    },
    onError: (error) => {
      // A colleague started this step meanwhile: load their run so its live status is shown.
      if (hasErrorCode(error, 'analysis_in_progress')) {
        void queryClient.invalidateQueries({ queryKey: analysisKeys.all(caseId) });
      }
    },
  });
}
