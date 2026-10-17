import { Select } from '@mantine/core';
import { IconHistory } from '@tabler/icons-react';
import { useTranslation } from 'react-i18next';
import type { AnalysisRunSummary } from '../../api/analysis';
import { useFormatters } from '../../i18n/format';

export interface RunHistorySelectProps {
  runs: readonly AnalysisRunSummary[];
  value: string | null;
  onChange: (runId: string) => void;
}

/** Picks which run of the step is displayed (newest first). */
export function RunHistorySelect({ runs, value, onChange }: RunHistorySelectProps) {
  const { t } = useTranslation('analysis');
  const format = useFormatters();
  const data = runs.map((run) => ({
    value: run.id,
    label: t('history.option', {
      time: format.dateTime(run.created_at),
      status: t(`common:status.${run.status}`),
      name: run.created_by?.full_name ?? t('history.unknown_user'),
    }),
  }));
  return (
    <Select
      label={t('history.label')}
      description={t('history.description')}
      data={data}
      value={value}
      onChange={(next) => {
        if (next) onChange(next);
      }}
      leftSection={<IconHistory size={16} aria-hidden="true" />}
      allowDeselect={false}
      checkIconPosition="right"
      disabled={runs.length < 2}
      maw={520}
      data-testid="run-history"
    />
  );
}
