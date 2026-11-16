import { Alert, Button, Group, Loader, Paper, Stack, Text, Title, Tooltip } from '@mantine/core';
import { IconEye, IconFileTypeDocx } from '@tabler/icons-react';
import { useEffect, useMemo, useRef, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { useCaseDocuments } from '../../api/documents';
import { qaApi, useAskQuestion, usePendingQuestions, useQAHistory } from '../../api/qa';
import type { CaseRole } from '../../api/types';
import { caseRoleAtLeast } from '../../auth/context';
import { ErrorAlert, LoadingState } from '../../components';
import { AiPausedNotice } from '../../components/AiPaused';
import { useNotifyError } from '../../components/notify';
import { AiDisclaimer } from '../analysis/AiDisclaimer';
import { QAEmptyState } from './QAEmptyState';
import { QAExchangeView } from './QAExchangeView';
import { QuestionBubble } from './QuestionBubble';
import { QuestionForm } from './QuestionForm';

export interface QATabProps {
  caseId: string;
  myRole: CaseRole | null;
}

/**
 * Case "qa" tab: chat-like history (oldest at the top, newest at the bottom) of questions answered
 * from the case documents with numbered, openable citations. Editors and owners can ask; viewers
 * read only (the API enforces the same rule). Every member can export the history to Word once it has an
 * answer.
 */
export function QATab({ caseId, myRole }: QATabProps) {
  const { t } = useTranslation('qa');
  const history = useQAHistory(caseId);
  const ask = useAskQuestion(caseId);
  const pendingQuestions = usePendingQuestions(caseId);
  // The case's documents tell which citations point to a deleted document.
  const documents = useCaseDocuments(caseId);
  const documentIds = useMemo(
    () => (documents.data ? new Set(documents.data.map((document) => document.id)) : undefined),
    [documents.data],
  );
  const canAsk = caseRoleAtLeast(myRole, 'editor');
  const [question, setQuestion] = useState('');
  const inputRef = useRef<HTMLTextAreaElement>(null);
  const endRef = useRef<HTMLDivElement>(null);
  const previousEntries = useRef<{ count: number; newestId: string | null } | null>(null);

  // The API returns newest first; the conversation reads top-down.
  const exchanges = useMemo(() => [...(history.data ?? [])].reverse(), [history.data]);
  const busy = pendingQuestions.length > 0;
  const entryCount = exchanges.length + pendingQuestions.length;
  const newestId = exchanges.at(-1)?.id ?? null;
  const loaded = history.isSuccess;

  // Scroll to the newest entry when a question is sent or answered (not on the initial load). An answer replaces
  // its pending question in the same render, so the number of entries stays the same and only the newest
  // exchange changes (OB-23).
  useEffect(() => {
    if (!loaded) return;
    const previous = previousEntries.current;
    if (previous !== null && (entryCount > previous.count || (newestId !== null && newestId !== previous.newestId))) {
      endRef.current?.scrollIntoView?.({ block: 'end', behavior: 'smooth' });
    }
    previousEntries.current = { count: entryCount, newestId };
  }, [entryCount, newestId, loaded]);

  const submit = (text: string) => {
    setQuestion('');
    ask.mutate(
      { question: text },
      {
        // Give the question back so it can be corrected or re-sent.
        onError: () => setQuestion((current) => (current.trim() === '' ? text : current)),
      },
    );
  };

  const pickExample = (example: string) => {
    setQuestion(example);
    inputRef.current?.focus();
  };

  const notifyError = useNotifyError();
  const [exporting, setExporting] = useState(false);
  const exportDocx = async (): Promise<void> => {
    setExporting(true);
    try {
      await qaApi.exportDocx(caseId, 'questions-and-answers.docx');
    } catch (error) {
      notifyError(error);
    } finally {
      setExporting(false);
    }
  };

  return (
    <Stack gap="lg" data-testid="qa-tab" data-case-id={caseId} data-role={myRole ?? ''}>
      <Stack gap={4}>
        <Group justify="space-between" align="center" gap="sm" wrap="wrap">
          <Title order={3}>{t('title')}</Title>
          {exchanges.length > 0 && (
            <Tooltip label={t('export_hint')}>
              <Button
                size="xs"
                variant="light"
                color="navy"
                leftSection={<IconFileTypeDocx size={16} />}
                onClick={() => void exportDocx()}
                loading={exporting}
                data-testid="export-qa"
              >
                {t('export_docx')}
              </Button>
            </Tooltip>
          )}
        </Group>
        <Text size="sm" c="dimmed">
          {t('subtitle')}
        </Text>
        <AiDisclaimer>{t('disclaimer')}</AiDisclaimer>
      </Stack>

      {/* A failed background refresh keeps showing the last known history below the error. */}
      {history.isError && <ErrorAlert error={history.error} onRetry={() => void history.refetch()} />}
      {history.isPending ? (
        <LoadingState />
      ) : history.data === undefined ? null : exchanges.length === 0 && !busy ? (
        <QAEmptyState canAsk={canAsk} onPickExample={pickExample} />
      ) : (
        <Stack gap="xl" role="log" aria-label={t('history_label')} data-testid="qa-history">
          {exchanges.map((exchange) => (
            <QAExchangeView key={exchange.id} exchange={exchange} caseId={caseId} documentIds={documentIds} />
          ))}
          {pendingQuestions.map((pendingQuestion, index) => (
            <Stack key={index} gap="xs" data-testid="qa-pending">
              <QuestionBubble question={pendingQuestion} />
              <Paper withBorder p="md" radius="md" maw="94%">
                <Group gap="sm" wrap="nowrap" role="status" aria-live="polite">
                  <Loader size="sm" aria-hidden="true" />
                  <Stack gap={0}>
                    <Text size="sm">{t('answering')}</Text>
                    <Text size="xs" c="dimmed">
                      {t('answering_hint')}
                    </Text>
                  </Stack>
                </Group>
              </Paper>
            </Stack>
          ))}
        </Stack>
      )}
      <div ref={endRef} />

      {ask.isError && <ErrorAlert error={ask.error} />}

      {canAsk ? (
        <>
          <AiPausedNotice />
          <QuestionForm
            value={question}
            onChange={setQuestion}
            onSubmit={submit}
            pending={busy}
            inputRef={inputRef}
          />
        </>
      ) : (
        <Alert color="gray" variant="light" icon={<IconEye size={18} />} data-testid="qa-read-only">
          {t('read_only')}
        </Alert>
      )}
    </Stack>
  );
}
