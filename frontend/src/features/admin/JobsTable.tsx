import { Anchor, Code, Stack, Table, Text, Tooltip } from '@mantine/core';
import { notifications } from '@mantine/notifications';
import { IconAlertCircle, IconRefresh } from '@tabler/icons-react';
import { useTranslation } from 'react-i18next';
import { Link } from 'react-router';
import { useRetryJob, type AdminJob, type AdminJobSubject } from '../../api/admin';
import { hasErrorCode, isApiError } from '../../api/client';
import { ConfirmButton } from '../../components/ConfirmButton';
import { notifySuccess } from '../../components/notify';
import { StatusBadge } from '../../components/StatusBadge';
import { useFormatters } from '../../i18n/format';
import { codeKey, jobRetryReason, parseJobError } from './adminUtils';

const ERROR_CODE_PATTERN = /^[a-z][a-z0-9_]{0,63}$/;

function useJobKindLabel(): (kind: string) => string {
  const { t, i18n } = useTranslation('admin');
  return (kind) => {
    const key = codeKey(kind);
    return key && i18n.exists(`admin:jobs.kinds.${key}`) ? t(`jobs.kinds.${key}`) : kind;
  };
}

const ANALYSIS_STEP_PATTERN = /^[a-z_]{1,20}$/;

/** "Document: contract.pdf", "Draft: …", "Analysis step: 1. Facts and parties", or "Document (deleted)". */
function JobSubject({ subject }: { subject: AdminJobSubject | null | undefined }) {
  const { t, i18n } = useTranslation('admin');
  if (!subject) return null;
  if (subject.deleted || subject.label === null) {
    return (
      <Text size="xs" c="dimmed" fs="italic" data-testid="job-subject">
        {t(`jobs.subject.${subject.kind}_deleted`)}
      </Text>
    );
  }
  let name = subject.label;
  if (subject.kind === 'analysis' && ANALYSIS_STEP_PATTERN.test(name)) {
    const key = `analysis:steps.${name}.label`;
    if (i18n.exists(key)) name = t(key);
  }
  return (
    <Text size="xs" c="dimmed" data-testid="job-subject" style={{ overflowWrap: 'anywhere' }}>
      {t(`jobs.subject.${subject.kind}`, { name })}
    </Text>
  );
}

function JobError({ lastError }: { lastError: string | null }) {
  const { t, i18n } = useTranslation();
  const parsed = parseJobError(lastError);
  if (!parsed) return <Text size="sm" c="dimmed">–</Text>;
  const translated =
    parsed.code && ERROR_CODE_PATTERN.test(parsed.code) && i18n.exists(`errors:${parsed.code}`)
      ? t(`errors:${parsed.code}`)
      : null;
  return (
    <Stack gap={2} maw={360}>
      {translated && (
        <Text size="sm" c="red.7">
          {translated}
        </Text>
      )}
      <Text size="xs" c="dimmed" ff="monospace" style={{ overflowWrap: 'anywhere', whiteSpace: 'pre-wrap' }}>
        {lastError}
      </Text>
    </Stack>
  );
}

/**
 * Background jobs with their subject (document, draft or analysis), status, attempts, the case (its title as the
 * link), the user who started them, the error text and "retry" for failed jobs (confirmed).
 */
export function JobsTable({ jobs }: { jobs: AdminJob[] }) {
  const { t, i18n } = useTranslation('admin');
  const format = useFormatters();
  const kindLabel = useJobKindLabel();
  const retry = useRetryJob();

  /** Why the job was not retried, in a notification: it outlives the dialog and the row (the list is refreshed). */
  const notifyNotRetried = (message: string): void => {
    notifications.show({
      color: 'red',
      icon: <IconAlertCircle size={18} />,
      title: i18n.t('admin:jobs.not_retryable.title'),
      message,
      autoClose: 10_000,
    });
  };

  const retryJob = async (job: AdminJob): Promise<void> => {
    try {
      await retry.mutateAsync(job.id);
      notifySuccess(i18n.t('admin:jobs.retried'));
    } catch (error) {
      if (hasErrorCode(error, 'job_not_retryable')) {
        // The job changed meanwhile: explain why, close the dialog and show the fresh list.
        const reason = jobRetryReason(error.details);
        notifyNotRetried(reason ? i18n.t(`admin:jobs.not_retryable.${reason}`) : i18n.t('errors:job_not_retryable'));
        return;
      }
      if (isApiError(error) && error.status === 404) {
        // The job is gone (deleted with its document, for example). The list refresh of `useRetryJob` removes its
        // row, and the dialog with it, so an error shown in the dialog would vanish unread.
        notifyNotRetried(i18n.t('admin:jobs.retry_gone'));
        return;
      }
      throw error;
    }
  };

  return (
    <Table.ScrollContainer minWidth={1200}>
      <Table verticalSpacing="xs" aria-label={t('jobs.table_label')}>
        <Table.Thead>
          <Table.Tr>
            <Table.Th>{t('jobs.columns.kind')}</Table.Th>
            <Table.Th>{t('jobs.columns.status')}</Table.Th>
            <Table.Th ta="center">{t('jobs.columns.attempts')}</Table.Th>
            <Table.Th>{t('jobs.columns.created')}</Table.Th>
            <Table.Th>{t('jobs.columns.finished')}</Table.Th>
            <Table.Th>{t('jobs.columns.case')}</Table.Th>
            <Table.Th>{t('jobs.columns.started_by')}</Table.Th>
            <Table.Th>{t('jobs.columns.error')}</Table.Th>
            <Table.Th ta="right">{t('jobs.columns.actions')}</Table.Th>
          </Table.Tr>
        </Table.Thead>
        <Table.Tbody>
          {jobs.map((job) => {
            const label = kindLabel(job.kind);
            return (
              <Table.Tr key={job.id} data-testid="job-row" data-status={job.status} data-job-id={job.id}>
                <Table.Td>
                  <Stack gap={2}>
                    <Text size="sm" fw={500}>
                      {label}
                    </Text>
                    <Code fz="xs" style={{ alignSelf: 'flex-start' }}>
                      {job.kind}
                    </Code>
                    <JobSubject subject={job.subject} />
                  </Stack>
                </Table.Td>
                <Table.Td>
                  <StatusBadge status={job.status} />
                </Table.Td>
                <Table.Td ta="center">
                  <Text size="sm" style={{ fontVariantNumeric: 'tabular-nums' }}>
                    {t('jobs.attempts', { attempts: job.attempts, max: job.max_attempts })}
                  </Text>
                </Table.Td>
                <Table.Td style={{ whiteSpace: 'nowrap' }}>
                  <Text size="sm">{format.dateTime(job.created_at)}</Text>
                </Table.Td>
                <Table.Td style={{ whiteSpace: 'nowrap' }}>
                  {job.finished_at ? (
                    <Text size="sm">{format.dateTime(job.finished_at)}</Text>
                  ) : job.status === 'queued' && job.run_after ? (
                    <Text size="xs" c="dimmed">
                      {t('jobs.next_run', { date: format.dateTime(job.run_after) })}
                    </Text>
                  ) : (
                    <Text size="sm" c="dimmed">
                      –
                    </Text>
                  )}
                </Table.Td>
                <Table.Td maw={260}>
                  {job.case_id && job.case_title ? (
                    <Tooltip label={t('jobs.open_case')}>
                      <Anchor
                        component={Link}
                        to={`/cases/${encodeURIComponent(job.case_id)}`}
                        size="sm"
                        lineClamp={2}
                        data-testid="job-case"
                      >
                        {job.case_title}
                      </Anchor>
                    </Tooltip>
                  ) : job.case_id ? (
                    <Tooltip label={job.case_id}>
                      <Anchor component={Link} to={`/cases/${encodeURIComponent(job.case_id)}`} size="sm">
                        {t('jobs.open_case')}
                      </Anchor>
                    </Tooltip>
                  ) : (
                    <Text size="sm" c="dimmed">
                      –
                    </Text>
                  )}
                </Table.Td>
                <Table.Td>
                  {job.started_by ? (
                    <Text size="sm" data-testid="job-started-by">
                      {job.started_by.full_name}
                    </Text>
                  ) : (
                    <Text size="sm" c="dimmed">
                      –
                    </Text>
                  )}
                </Table.Td>
                <Table.Td>
                  <JobError lastError={job.last_error} />
                </Table.Td>
                <Table.Td ta="right">
                  {job.status === 'failed' && (
                    <ConfirmButton
                      size="xs"
                      variant="light"
                      leftSection={<IconRefresh size={14} />}
                      aria-label={t('jobs.retry_label', { kind: label })}
                      confirmTitle={t('jobs.retry_title')}
                      confirmMessage={t('jobs.retry_message', { kind: label })}
                      confirmLabel={t('jobs.retry')}
                      onConfirm={() => retryJob(job)}
                    >
                      {t('jobs.retry')}
                    </ConfirmButton>
                  )}
                </Table.Td>
              </Table.Tr>
            );
          })}
        </Table.Tbody>
      </Table>
    </Table.ScrollContainer>
  );
}
