import { Divider, Group, Text } from '@mantine/core';
import { useTranslation } from 'react-i18next';
import type { AnalysisRun } from '../../api/analysis';
import { USD_DIGITS, useFormatters } from '../../i18n/format';
import { useMoney } from '../../i18n/useMoney';

export interface RunFooterProps {
  run: AnalysisRun;
}

/** Subtle provenance line: model, prompt version, cost, token usage and who ran it when. */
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
  if (parts.length === 0) return null;
  return (
    <>
      <Divider />
      <Group gap={4} data-testid="run-footer">
        <Text size="xs" c="dimmed">
          {parts.join(' · ')}
        </Text>
      </Group>
    </>
  );
}
