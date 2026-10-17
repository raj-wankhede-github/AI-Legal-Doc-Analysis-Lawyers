import { Alert, Group, Loader, Stack, Text } from '@mantine/core';
import { useTranslation } from 'react-i18next';
import type { AnalysisRunSummary } from '../../api/analysis';
import { StatusBadge } from '../../components';
import { useFormatters } from '../../i18n/format';

export interface RunStatusPanelProps {
  run: AnalysisRunSummary;
}

/** Live status of a queued/running run; the run list is polled while it is shown. */
export function RunStatusPanel({ run }: RunStatusPanelProps) {
  const { t } = useTranslation('analysis');
  const format = useFormatters();
  return (
    <Alert
      color="blue"
      variant="light"
      icon={<Loader size={18} color="blue" aria-hidden="true" />}
      title={
        <Group gap="xs">
          <span>{run.status === 'queued' ? t('status.queued_title') : t('status.running_title')}</span>
          <StatusBadge status={run.status} size="sm" />
        </Group>
      }
      role="status"
      aria-live="polite"
      data-testid="run-status"
      data-status={run.status}
    >
      <Stack gap={2}>
        <Text size="sm">{t('status.hint')}</Text>
        <Text size="xs" c="dimmed">
          {t('status.started', {
            name: run.created_by?.full_name ?? t('history.unknown_user'),
            time: format.dateTime(run.created_at),
          })}
        </Text>
      </Stack>
    </Alert>
  );
}
