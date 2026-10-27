import { Alert, Button, Card, Group, Stack, Text } from '@mantine/core';
import { IconArrowRight, IconEye, IconInfoCircle, IconSparkles } from '@tabler/icons-react';
import { useTranslation } from 'react-i18next';
import {
  ANALYSIS_STEPS,
  isActiveStatus,
  type AnalysisRunSummary,
  type AnalysisStep,
} from '../../api/analysis';
import { EmptyState } from '../../components';
import { RunHistorySelect } from './RunHistorySelect';
import { RunResult } from './RunResult';
import { RunStatusPanel } from './RunStatusPanel';
import { activeRunOf, defaultRunId, missingPrerequisites, runsForStep, stepIndex } from './runs';
import { StepRunForm } from './StepRunForm';

export interface AnalysisStepPanelProps {
  caseId: string;
  step: AnalysisStep;
  /** Every run of the case, newest first. */
  allRuns: readonly AnalysisRunSummary[];
  /** When `allRuns` was last loaded (`dataUpdatedAt` of the run list). */
  runsUpdatedAt: number;
  canRun: boolean;
  guidance: string;
  onGuidanceChange: (value: string) => void;
  /** Run explicitly picked in the history selector (otherwise the default run is shown). */
  selectedRunId: string | undefined;
  onSelectRun: (runId: string | undefined) => void;
  onNavigate: (step: AnalysisStep) => void;
}

/** One guided step: explanation, soft prerequisites, run form, live status, history and result. */
export function AnalysisStepPanel({
  caseId,
  step,
  allRuns,
  runsUpdatedAt,
  canRun,
  guidance,
  onGuidanceChange,
  selectedRunId,
  onSelectRun,
  onNavigate,
}: AnalysisStepPanelProps) {
  const { t } = useTranslation('analysis');
  const stepRuns = runsForStep(allRuns, step);
  const activeRun = activeRunOf(stepRuns);
  const missing = missingPrerequisites(step, allRuns);
  const shownId =
    selectedRunId && stepRuns.some((run) => run.id === selectedRunId) ? selectedRunId : defaultRunId(stepRuns);
  const shownRun = stepRuns.find((run) => run.id === shownId) ?? null;
  const nextStep = ANALYSIS_STEPS[stepIndex(step) + 1];
  const label = (value: AnalysisStep) => t(`steps.${value}.label`);

  return (
    <Stack gap="lg" data-testid={`step-panel-${step}`}>
      <Card>
        <Stack gap="md">
          <Text size="sm">{t(`steps.${step}.explanation`)}</Text>

          {missing.length > 0 && (
            <Alert
              color="blue"
              variant="light"
              icon={<IconInfoCircle size={18} />}
              title={t('soft_gate.title')}
              data-testid="soft-gate"
            >
              <Stack gap="xs">
                <Text size="sm">
                  {t(`steps.${step}.depends`)} {t('soft_gate.missing', { steps: missing.map(label).join(', ') })}
                </Text>
                <Group gap="xs">
                  {missing.map((prerequisite) => (
                    <Button key={prerequisite} size="xs" variant="light" onClick={() => onNavigate(prerequisite)}>
                      {t('actions.go_to_step', { step: label(prerequisite) })}
                    </Button>
                  ))}
                </Group>
              </Stack>
            </Alert>
          )}

          {canRun ? (
            <StepRunForm
              caseId={caseId}
              step={step}
              guidance={guidance}
              onGuidanceChange={onGuidanceChange}
              hasRuns={stepRuns.length > 0}
              busy={activeRun !== null}
              runsUpdatedAt={runsUpdatedAt}
              // Show the default (latest succeeded) result again; the new run reports live status.
              onStarted={() => onSelectRun(undefined)}
            />
          ) : (
            <Alert color="gray" variant="light" icon={<IconEye size={18} />} data-testid="read-only-notice">
              {t('read_only')}
            </Alert>
          )}
        </Stack>
      </Card>

      {activeRun && <RunStatusPanel run={activeRun} />}

      {stepRuns.length === 0 ? (
        <EmptyState
          title={t('empty.title')}
          description={canRun ? t('empty.editor') : t('empty.viewer')}
          icon={<IconSparkles size={28} stroke={1.5} />}
        />
      ) : (
        <Stack gap="lg">
          <RunHistorySelect runs={stepRuns} value={shownId} onChange={(runId) => onSelectRun(runId)} />
          {shownRun && !isActiveStatus(shownRun.status) && (
            <RunResult key={shownRun.id} caseId={caseId} runId={shownRun.id} allRuns={allRuns} onNavigate={onNavigate} />
          )}
        </Stack>
      )}

      {nextStep && shownRun?.status === 'succeeded' && (
        <Group justify="flex-end">
          <Button variant="light" rightSection={<IconArrowRight size={16} />} onClick={() => onNavigate(nextStep)}>
            {t('actions.next_step', { step: label(nextStep) })}
          </Button>
        </Group>
      )}
    </Stack>
  );
}
