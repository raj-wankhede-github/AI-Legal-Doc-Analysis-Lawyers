import { Button, Divider, Group, Text, Tooltip } from '@mantine/core';
import { IconFileTypeDocx } from '@tabler/icons-react';
import { useState } from 'react';
import { useTranslation } from 'react-i18next';
import { analysisApi, type AnalysisRun } from '../../api/analysis';
import { useNotifyError } from '../../components/notify';
import { USD_DIGITS, useFormatters } from '../../i18n/format';
import { useMoney } from '../../i18n/useMoney';

export interface RunFooterProps {
  run: AnalysisRun;
}

/**
 * Subtle provenance line: model, prompt version, cost, token usage and who ran it when. A succeeded run also
 * gets *Export to Word* (every case member may export what they can read; the server audits it).
 */
export function RunFooter({ run }: RunFooterProps) {
  const { t } = useTranslation('analysis');
  const format = useFormatters();
  const money = useMoney();
  const parts: string[] = [];
  if (run.model) parts.push(t('footer.model', { model: run.model }));
  if (run.prompt_version) parts.push(t('footer.prompt', { version: run.prompt_version }));
  if (run.usage) {
    const cost = money.format(run.usage.cost_usd, USD_DIGITS.item);
    if (cost && !money.pending) parts.push(t('footer.cost', { cost }));
    parts.push(
      t('footer.tokens', {
        input: format.number(run.usage.input_tokens),
        output: format.number(run.usage.output_tokens),
      }),
    );
  }
  if (run.created_by) {
    parts.push(
      t('footer.run_by', {
        name: run.created_by.full_name,
        time: format.dateTime(run.completed_at ?? run.created_at),
      }),
    );
  }
  const exportable = run.status === 'succeeded';
  if (parts.length === 0 && !exportable) return null;
  return (
    <>
      <Divider />
      <Group justify="space-between" align="center" gap="sm" wrap="wrap">
        {parts.length > 0 && (
          <Group gap={4} data-testid="run-footer" style={{ flex: '1 1 320px', minWidth: 0 }}>
            <Text size="xs" c="dimmed">
              {parts.join(' · ')}
            </Text>
          </Group>
        )}
        {exportable && <ExportRunButton run={run} />}
      </Group>
    </>
  );
}

/** Downloads the run's result as an editable Word document. */
function ExportRunButton({ run }: RunFooterProps) {
  const { t } = useTranslation('analysis');
  const notifyError = useNotifyError();
  const [exporting, setExporting] = useState(false);
  const exportDocx = async (): Promise<void> => {
    setExporting(true);
    try {
      await analysisApi.exportDocx(run.id, `analysis-${run.step}.docx`);
    } catch (error) {
      notifyError(error);
    } finally {
      setExporting(false);
    }
  };
  return (
    <Tooltip label={t('actions.export_hint')}>
      <Button
        size="xs"
        variant="light"
        color="navy"
        leftSection={<IconFileTypeDocx size={16} />}
        onClick={() => void exportDocx()}
        loading={exporting}
        data-testid="export-run"
      >
        {t('actions.export_docx')}
      </Button>
    </Tooltip>
  );
}
