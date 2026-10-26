import { Button, Group, Stack, Text, Textarea } from '@mantine/core';
import { IconFolderOpen, IconPlayerPlay, IconRefresh } from '@tabler/icons-react';
import { useState, type FormEvent } from 'react';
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
  onStarted: (run: AnalysisRun) => void;
}

/** Lawyer guidance textarea + run button (rendered for editors and owners only). */
export function StepRunForm({ caseId, step, guidance, onGuidanceChange, hasRuns, busy, onStarted }: StepRunFormProps) {
  const { t } = useTranslation('analysis');
  const profile = useProfileContext();
  const start = useStartAnalysis(caseId);
  const [localError, setLocalError] = useState<string | null>(null);
  const length = guidance.length;
  const tooLong = length > MAX_ANALYSIS_INSTRUCTIONS;

  const submit = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    if (busy || start.isPending) return;
    if (tooLong) {
      setLocalError(t('guidance.too_long', { max: MAX_ANALYSIS_INSTRUCTIONS }));
      return;
    }
    setLocalError(null);
    start.mutate({ step, instructions: guidance }, { onSuccess: (run) => onStarted(run) });
  };

  return (
    <form onSubmit={submit} noValidate aria-label={t(`steps.${step}.label`)}>
      <Stack gap="sm">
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
          <Button
            type="submit"
            leftSection={hasRuns ? <IconRefresh size={16} /> : <IconPlayerPlay size={16} />}
            loading={start.isPending}
            disabled={busy}
            data-testid="run-analysis"
          >
            {hasRuns ? t('actions.rerun') : t('actions.run')}
          </Button>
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
