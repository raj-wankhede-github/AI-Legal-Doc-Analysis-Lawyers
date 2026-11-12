import { Stack, Stepper, Text, Title } from '@mantine/core';
import { useMediaQuery } from '@mantine/hooks';
import { IconCheck, IconExclamationMark } from '@tabler/icons-react';
import { useCallback, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { useSearchParams } from 'react-router';
import { ANALYSIS_STEPS, useAnalysisRuns, type AnalysisRunSummary, type AnalysisStep } from '../../api/analysis';
import type { CaseRole } from '../../api/types';
import { caseRoleAtLeast } from '../../auth/context';
import { ErrorAlert, LoadingState } from '../../components';
import { AiDisclaimer } from './AiDisclaimer';
import { AnalysisStepPanel } from './AnalysisStepPanel';
import { STEP_STATE_COLORS } from './colors';
import { isAnalysisStep, runsForStep, stepIndex, stepStateOf } from './runs';

export interface AnalysisTabProps {
  caseId: string;
  myRole: CaseRole | null;
}

const NO_RUNS: readonly AnalysisRunSummary[] = [];
const EMPTY_GUIDANCE: Record<AnalysisStep, string> = { facts: '', issues: '', evidence: '' };

/**
 * Case "analysis" tab: guided three-step AI analysis (facts → legal issues → evidence & gaps).
 * The active step lives in the `?step=` query parameter. Editors and owners can run steps;
 * viewers read results only (the API enforces the same rule). Results are rendered strictly as
 * text with server-verified sources.
 */
export function AnalysisTab({ caseId, myRole }: AnalysisTabProps) {
  const { t } = useTranslation('analysis');
  const [searchParams, setSearchParams] = useSearchParams();
  const requestedStep = searchParams.get('step');
  const step: AnalysisStep = isAnalysisStep(requestedStep) ? requestedStep : 'facts';
  const runsQuery = useAnalysisRuns(caseId);
  const runs = runsQuery.data ?? NO_RUNS;
  const canRun = caseRoleAtLeast(myRole, 'editor');
  const vertical = useMediaQuery('(max-width: 48em)');
  const [guidance, setGuidance] = useState<Record<AnalysisStep, string>>(EMPTY_GUIDANCE);
  const [selectedRuns, setSelectedRuns] = useState<Partial<Record<AnalysisStep, string>>>({});

  const goToStep = useCallback(
    (next: AnalysisStep) => {
      setSearchParams(
        (current) => {
          const params = new URLSearchParams(current);
          params.set('step', next);
          return params;
        },
        { replace: true },
      );
    },
    [setSearchParams],
  );

  return (
    <Stack gap="lg" data-testid="analysis-tab" data-case-id={caseId} data-role={myRole ?? ''}>
      <Stack gap={4}>
        <Title order={3}>{t('title')}</Title>
        <Text size="sm" c="dimmed">
          {t('subtitle')}
        </Text>
        <AiDisclaimer>{t('disclaimer')}</AiDisclaimer>
      </Stack>

      {/* A failed background refresh keeps showing the last known runs above the error. */}
      {runsQuery.isError && <ErrorAlert error={runsQuery.error} onRetry={() => void runsQuery.refetch()} />}
      {runsQuery.isPending ? (
        <LoadingState />
      ) : runsQuery.data === undefined ? null : (
        <Stepper
          active={stepIndex(step)}
          onStepClick={(index) => {
            const next = ANALYSIS_STEPS[index];
            if (next) goToStep(next);
          }}
          orientation={vertical ? 'vertical' : 'horizontal'}
          size="sm"
          role="group"
          aria-label={t('stepper_label')}
          contentPadding="lg"
          // The step number/check icon is decorative: the label already reads "1. …".
          attributes={{ stepIcon: { 'aria-hidden': 'true' } }}
        >
          {ANALYSIS_STEPS.map((value) => {
            const state = stepStateOf(runsForStep(runs, value));
            const stateIcon =
              state === 'succeeded' ? (
                <IconCheck size={16} stroke={2.5} />
              ) : state === 'failed' ? (
                <IconExclamationMark size={16} stroke={2.5} />
              ) : undefined;
            const number = stepIndex(value) + 1;
            const label = t(`steps.${value}.label`);
            const description = t(`step_state.${state}`);
            // A step button has no aria-label: its name is the text it shows, the label then the state ("2. Legal
            // issues Completed"; the browser puts a space between the two lines), so speech-input users reach it
            // by what they see (WCAG 2.5.3 "label in name"), and the hidden icon adds no second number.
            // The panel is keyed by its step: the Stepper renders the active step's panel in one slot, and a
            // reused panel would carry the run form's state (such as a start error) over to another step.
            return (
              <Stepper.Step
                key={value}
                label={label}
                description={description}
                aria-current={value === step ? 'step' : undefined}
                loading={state === 'active'}
                color={state === 'none' && value !== step ? 'gray' : STEP_STATE_COLORS[state]}
                icon={stateIcon ?? number}
                progressIcon={stateIcon ?? number}
                completedIcon={stateIcon ?? number}
                data-step={value}
                data-state={state}
              >
                <AnalysisStepPanel
                  key={value}
                  caseId={caseId}
                  step={value}
                  allRuns={runs}
                  runsUpdatedAt={runsQuery.dataUpdatedAt}
                  canRun={canRun}
                  guidance={guidance[value]}
                  onGuidanceChange={(text) => setGuidance((current) => ({ ...current, [value]: text }))}
                  selectedRunId={selectedRuns[value]}
                  onSelectRun={(runId) => setSelectedRuns((current) => ({ ...current, [value]: runId }))}
                  onNavigate={goToStep}
                />
              </Stepper.Step>
            );
          })}
        </Stepper>
      )}
    </Stack>
  );
}
