/** Pure helpers over analysis run lists (lists are newest first). */
import { ANALYSIS_STEPS, isActiveStatus, type AnalysisRunSummary, type AnalysisStep } from '../../api/analysis';
import { timestampOf } from './normalize';

export function isAnalysisStep(value: unknown): value is AnalysisStep {
  return typeof value === 'string' && (ANALYSIS_STEPS as readonly string[]).includes(value);
}

export function stepIndex(step: AnalysisStep): number {
  return ANALYSIS_STEPS.indexOf(step);
}

/** Steps whose results feed into `step` (soft prerequisites). */
export function prerequisitesOf(step: AnalysisStep): AnalysisStep[] {
  return ANALYSIS_STEPS.slice(0, stepIndex(step));
}

export function runsForStep(runs: readonly AnalysisRunSummary[], step: AnalysisStep): AnalysisRunSummary[] {
  return runs.filter((run) => run.step === step);
}

export function latestSucceededRun(runs: readonly AnalysisRunSummary[]): AnalysisRunSummary | null {
  return runs.find((run) => run.status === 'succeeded') ?? null;
}

/** The newest queued/running run, if any. */
export function activeRunOf(runs: readonly AnalysisRunSummary[]): AnalysisRunSummary | null {
  return runs.find((run) => isActiveStatus(run.status)) ?? null;
}

/** Run shown by default: the latest succeeded one, otherwise the newest run of any status. */
export function defaultRunId(runs: readonly AnalysisRunSummary[]): string | null {
  return latestSucceededRun(runs)?.id ?? runs[0]?.id ?? null;
}

export type StepState = 'none' | 'active' | 'succeeded' | 'failed';

export function stepStateOf(runs: readonly AnalysisRunSummary[]): StepState {
  if (activeRunOf(runs)) return 'active';
  if (latestSucceededRun(runs)) return 'succeeded';
  return runs.length > 0 ? 'failed' : 'none';
}

/** Completion time of a run (falls back to its creation time). */
function finishedAt(run: AnalysisRunSummary): number {
  return timestampOf(run.completed_at) || timestampOf(run.created_at);
}

/**
 * Prerequisite steps that have a newer succeeded result than `run` was started with, i.e. the
 * displayed result was computed from an older version of the earlier step.
 */
export function outdatedPrerequisites(
  run: AnalysisRunSummary,
  allRuns: readonly AnalysisRunSummary[],
): AnalysisStep[] {
  const started = timestampOf(run.created_at);
  if (!started) return [];
  return prerequisitesOf(run.step).filter((step) => {
    const latest = latestSucceededRun(runsForStep(allRuns, step));
    return latest !== null && finishedAt(latest) > started;
  });
}

/** Prerequisite steps without any succeeded run. */
export function missingPrerequisites(step: AnalysisStep, allRuns: readonly AnalysisRunSummary[]): AnalysisStep[] {
  return prerequisitesOf(step).filter((prerequisite) => !latestSucceededRun(runsForStep(allRuns, prerequisite)));
}
