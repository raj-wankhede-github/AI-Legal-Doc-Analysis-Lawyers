import { Alert, Button, Group, Paper, Stack, Text } from '@mantine/core';
import { IconAlertCircle, IconArrowBackUp, IconMessage2 } from '@tabler/icons-react';
import { useEffect, useMemo } from 'react';
import { useTranslation } from 'react-i18next';
import { isActiveStatus, useAnalysisRun, type AnalysisRunSummary, type AnalysisStep } from '../../api/analysis';
import { useCaseDocuments } from '../../api/documents';
import { ErrorAlert, LoadingState } from '../../components';
import { CaseDocumentIdsContext, countDeletedSourceStatements } from './deletedSources';
import { runFailureError } from './errors';
import { parseAnalysisResult } from './normalize';
import { EvidenceResultView } from './results/EvidenceResultView';
import { FactsResultView } from './results/FactsResultView';
import { IssuesResultView } from './results/IssuesResultView';
import { ReviewBanner } from './ReviewBanner';
import { RunFooter } from './RunFooter';
import { outdatedPrerequisites } from './runs';

export interface RunResultProps {
  caseId: string;
  runId: string;
  /** Every run of the case (to detect results computed from outdated earlier steps). */
  allRuns: readonly AnalysisRunSummary[];
  onNavigate: (step: AnalysisStep) => void;
}

/**
 * Loads one run and renders its outcome: the verified result, or the translated failure. The case's document list
 * tells which sources cite a document deleted since the run (grey chips, a note in the review banner).
 */
export function RunResult({ caseId, runId, allRuns, onNavigate }: RunResultProps) {
  const { t } = useTranslation('analysis');
  const query = useAnalysisRun(runId);
  const data = query.data;
  const parsed = useMemo(
    () => (data && data.status === 'succeeded' ? parseAnalysisResult(data.step, data.result) : null),
    [data],
  );
  const documents = useCaseDocuments(caseId);
  // A cited document that the list lacks was deleted, if the list was loaded after this result: an older list may
  // lack a document a colleague uploaded meanwhile, so it is loaded again first and nothing is marked until then.
  const documentsCurrent = documents.isSuccess && documents.dataUpdatedAt >= query.dataUpdatedAt;
  const documentIds = useMemo(
    () => (documentsCurrent && documents.data ? new Set(documents.data.map((document) => document.id)) : undefined),
    [documentsCurrent, documents.data],
  );
  const reloadDocuments = parsed !== null && documents.isSuccess && !documentsCurrent && !documents.isFetching;
  const { refetch: refetchDocuments } = documents;
  useEffect(() => {
    if (reloadDocuments) void refetchDocuments();
  }, [reloadDocuments, refetchDocuments]);
  const deletedSources = useMemo(
    () => (parsed ? countDeletedSourceStatements(parsed, documentIds) : 0),
    [parsed, documentIds],
  );

  if (query.isPending) return <LoadingState />;
  const run = query.data;
  // A failed refresh of an already loaded run keeps showing the loaded data.
  if (!run) return <ErrorAlert error={query.error} onRetry={() => void query.refetch()} />;
  if (isActiveStatus(run.status)) {
    // The list already reports the run as finished; the detail is being refreshed.
    return query.isFetching ? (
      <LoadingState />
    ) : (
      <Text size="sm" c="dimmed">
        {t('status.pending_result')}
      </Text>
    );
  }
  if (run.status === 'failed') {
    return (
      <Stack gap="sm" data-testid="run-failed">
        <ErrorAlert error={runFailureError(run.error_code)} title={t('failed.title')} />
        <RunFooter run={run} />
      </Stack>
    );
  }

  const outdated = outdatedPrerequisites(run, allRuns);
  const instructions = run.instructions?.trim();

  return (
    <Stack gap="lg" data-testid="run-result" data-run-id={run.id}>
      {outdated.length > 0 && (
        <Alert
          color="yellow"
          variant="light"
          icon={<IconArrowBackUp size={18} />}
          title={t('soft_gate.outdated_title')}
          data-testid="outdated-warning"
        >
          <Stack gap="xs">
            <Text size="sm">
              {t('soft_gate.outdated', { steps: outdated.map((step) => t(`steps.${step}.label`)).join(', ') })}
            </Text>
            <Group gap="xs">
              {outdated.map((step) => (
                <Button key={step} size="xs" variant="light" color="yellow" onClick={() => onNavigate(step)}>
                  {t('actions.go_to_step', { step: t(`steps.${step}.label`) })}
                </Button>
              ))}
            </Group>
          </Stack>
        </Alert>
      )}

      {instructions && (
        <Paper withBorder p="sm" data-testid="instructions-used">
          <Group gap={6} mb={4}>
            <IconMessage2 size={14} aria-hidden="true" />
            <Text size="xs" fw={600} c="dimmed">
              {t('instructions_used')}
            </Text>
          </Group>
          <Text size="sm" style={{ whiteSpace: 'pre-wrap', overflowWrap: 'anywhere' }}>
            {instructions}
          </Text>
        </Paper>
      )}

      {parsed ? (
        <CaseDocumentIdsContext.Provider value={documentIds}>
          <ReviewBanner review={parsed.data.review} contextInfo={run.context_info} deletedSources={deletedSources} />
          {parsed.step === 'facts' && <FactsResultView key={run.id} data={parsed.data} caseId={caseId} />}
          {parsed.step === 'issues' && <IssuesResultView key={run.id} data={parsed.data} caseId={caseId} />}
          {parsed.step === 'evidence' && <EvidenceResultView key={run.id} data={parsed.data} caseId={caseId} />}
        </CaseDocumentIdsContext.Provider>
      ) : (
        <Alert color="red" variant="light" icon={<IconAlertCircle size={18} />} data-testid="result-unavailable">
          {t('result_unavailable')}
        </Alert>
      )}

      <RunFooter run={run} />
    </Stack>
  );
}
