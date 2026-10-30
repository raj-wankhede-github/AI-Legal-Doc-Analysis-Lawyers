import { Button, Group, Stack, Text, Textarea } from '@mantine/core';
import { IconFolderOpen, IconPlayerPlay, IconRefresh } from '@tabler/icons-react';
import { useEffect, useState, type FormEvent } from 'react';
import { useTranslation } from 'react-i18next';
import { Link } from 'react-router';
import {
  MAX_ANALYSIS_INSTRUCTIONS,
  useStartAnalysis,
  type AnalysisRun,
  type AnalysisStep,
} from '../../api/analysis';
import { useProfileContext } from '../../api/auth';
import { hasErrorCode } from '../../api/client';
import { ErrorAlert } from '../../components';
import { AiButton, AiPausedNotice } from '../../components/AiPaused';
import { useAiPaused } from '../../components/useAiPaused';

export interface StepRunFormProps {
  caseId: string;
  step: AnalysisStep;
  /** Guidance text (kept by the parent so it survives switching steps). */
  guidance: string;
  onGuidanceChange: (value: string) => void;
  /** The step already has runs → the button reads "Re-run". */
  hasRuns: boolean;
  /** A run of this step is queued/running → starting another one is blocked. */
  busy: boolean;
  /** When the case's run list (which `busy` comes from) was last loaded (`dataUpdatedAt`). */
  runsUpdatedAt: number;
  onStarted: (run: AnalysisRun) => void;
}

/**
 * Lawyer guidance textarea + run button (rendered for editors and owners only).
 *
 * A start that fails with `409 analysis_in_progress` (a colleague started this step, and this page's run list had
 * not shown it yet) keeps its error while the step is busy. The error goes as soon as a run list loaded after the
 * request shows the step idle again, so it never stays above the finished result. Every other error stays until
 * the next start. The parent mounts one form per step, so an error never follows the user to another step.
 * While the firm's AI budget is used up, a notice says so and the run button is disabled.
 */
export function StepRunForm({
  caseId,
  step,
  guidance,
  onGuidanceChange,
  hasRuns,
  busy,
  runsUpdatedAt,
  onStarted,
}: StepRunFormProps) {
  const { t } = useTranslation('analysis');
  const profile = useProfileContext();
  const start = useStartAnalysis(caseId);
  const aiPaused = useAiPaused() !== null;
  const [localError, setLocalError] = useState<string | null>(null);
  // The run list the last start was requested with: only a newer list can tell that the conflicting run is over.
  const [requestedWithRunsAt, setRequestedWithRunsAt] = useState(0);
  const length = guidance.length;
  const tooLong = length > MAX_ANALYSIS_INSTRUCTIONS;
  const conflict = start.isError && hasErrorCode(start.error, 'analysis_in_progress');
  const { reset } = start;

  useEffect(() => {
    if (conflict && !busy && runsUpdatedAt > requestedWithRunsAt) reset();
  }, [conflict, busy, runsUpdatedAt, requestedWithRunsAt, reset]);

  const submit = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    if (busy || start.isPending || aiPaused) return;
    if (tooLong) {
      setLocalError(t('guidance.too_long', { max: MAX_ANALYSIS_INSTRUCTIONS }));
      return;
    }
    setLocalError(null);
    setRequestedWithRunsAt(runsUpdatedAt);
    start.mutate({ step, instructions: guidance }, { onSuccess: (run) => onStarted(run) });
  };

  return (
    <form onSubmit={submit} noValidate aria-label={t(`steps.${step}.label`)}>
      <Stack gap="sm">
        <AiPausedNotice />
        <Textarea
          label={t('guidance.label')}
          description={t('guidance.description')}
          placeholder={t('guidance.placeholder', { context: profile })}
          value={guidance}
          onChange={(event) => {
            onGuidanceChange(event.currentTarget.value);
            if (localError) setLocalError(null);
          }}
          maxLength={MAX_ANALYSIS_INSTRUCTIONS}
          autosize
          minRows={2}
          maxRows={10}
          error={localError}
          disabled={start.isPending}
          data-testid="guidance-input"
        />
        <Group justify="space-between" align="center" wrap="wrap" gap="sm">
          <Stack gap={0}>
            <Text size="xs" c={tooLong ? 'red' : 'dimmed'} data-testid="guidance-counter">
              {t('guidance.counter', { count: length, max: MAX_ANALYSIS_INSTRUCTIONS })}
            </Text>
            <Text size="xs" c="dimmed">
              {busy ? t('in_progress_blocked') : t('actions.run_hint')}
            </Text>
          </Stack>
          <AiButton
            type="submit"
            leftSection={hasRuns ? <IconRefresh size={16} /> : <IconPlayerPlay size={16} />}
            loading={start.isPending}
            disabled={busy}
            data-testid="run-analysis"
          >
            {hasRuns ? t('actions.rerun') : t('actions.run')}
          </AiButton>
        </Group>
        {start.isError && (
          <Stack gap="xs">
            <ErrorAlert error={start.error} />
            {hasErrorCode(start.error, 'no_documents_ready') && (
              <Group>
                <Button
                  component={Link}
                  to={`/cases/${encodeURIComponent(caseId)}/documents`}
                  variant="light"
                  size="xs"
                  leftSection={<IconFolderOpen size={14} />}
                >
                  {t('actions.go_to_documents')}
                </Button>
              </Group>
            )}
          </Stack>
        )}
      </Stack>
    </form>
  );
}
