import { BarChart, DonutChart } from '@mantine/charts';
import { Box, Card, ColorSwatch, Group, SegmentedControl, Stack, Table, Text, Title } from '@mantine/core';
import { useState } from 'react';
import { useTranslation } from 'react-i18next';
import type { UsageByPurpose, UsageDay } from '../../api/admin';
import { useMoney } from '../../i18n/useMoney';
import {
  codeKey,
  formatCost,
  formatCount,
  formatDisplayAmount,
  formatIsoDay,
  toAmount,
  toDisplayAmount,
} from './adminUtils';

const PURPOSE_COLORS = ['navy.6', 'gold.6', 'teal.6', 'grape.5', 'orange.5', 'blue.5', 'red.5', 'cyan.6', 'lime.7', 'gray.5'];

type DayMetric = 'cost' | 'runs';

/** Translated label of an AI usage purpose (`analysis.facts` → "Elemzés – tények és felek"). */
export function PurposeLabel({ purpose }: { purpose: string }) {
  const { t } = useTranslation('admin');
  const key = codeKey(purpose);
  return <>{key ? t(`usage.purposes.${key}`, { defaultValue: purpose }) : purpose}</>;
}

/** Daily cost (or number of calls) as a bar chart; every day of the period is present. */
export function CostByDayChart({ days }: { days: UsageDay[] }) {
  const { t, i18n } = useTranslation('admin');
  const language = i18n.resolvedLanguage ?? i18n.language;
  const money = useMoney();
  const [metric, setMetric] = useState<DayMetric>('cost');
  const hasUsage = days.some((day) => day.runs > 0 || (toAmount(day.cost_usd) ?? 0) > 0);
  const data = days.map((day) => ({
    day: formatIsoDay(day.date, language, 'short'),
    // Costs in the currency shown, so that the axis steps are round in it (OB-24).
    value: metric === 'cost' ? toDisplayAmount(toAmount(day.cost_usd) ?? 0, money) : day.runs,
  }));

  return (
    <Card h="100%" data-testid="usage-by-day">
      <Stack gap="sm">
        <Group justify="space-between" wrap="wrap" gap="xs">
          <Title order={3} size="h5">
            {t('usage.by_day.title')}
          </Title>
          <SegmentedControl
            size="xs"
            value={metric}
            onChange={(value) => setMetric(value === 'runs' ? 'runs' : 'cost')}
            aria-label={t('usage.by_day.metric_label')}
            data={[
              { value: 'cost', label: t('usage.by_day.metric_cost') },
              { value: 'runs', label: t('usage.by_day.metric_runs') },
            ]}
          />
        </Group>
        {hasUsage ? (
          <Box role="img" aria-label={t('usage.by_day.chart_label', { days: days.length })} data-testid="usage-by-day-chart">
            <BarChart
              h={260}
              data={data}
              dataKey="day"
              series={[
                {
                  name: 'value',
                  label: metric === 'cost' ? t('usage.by_day.metric_cost') : t('usage.by_day.metric_runs'),
                  color: metric === 'cost' ? 'navy.6' : 'gold.6',
                },
              ]}
              valueFormatter={(value) =>
                metric === 'cost' ? formatDisplayAmount(value, money) : formatCount(value, language)
              }
              tickLine="y"
              gridAxis="y"
              maxBarWidth={28}
              yAxisProps={{
                width: money.currency === 'INR' ? 96 : 72,
                ...(metric === 'cost' ? { tickFormatter: (value: number) => formatDisplayAmount(value, money, true) } : {}),
              }}
            />
          </Box>
        ) : (
          <Text size="sm" c="dimmed" py="xl" ta="center">
            {t('usage.by_day.empty')}
          </Text>
        )}
      </Stack>
    </Card>
  );
}

/**
 * Cost split by purpose: donut + legend table. When the period cost is zero (demo provider),
 * the split falls back to the number of calls so the chart is still informative.
 */
export function PurposeBreakdown({ items }: { items: UsageByPurpose[] }) {
  const { t, i18n } = useTranslation('admin');
  const language = i18n.resolvedLanguage ?? i18n.language;
  const money = useMoney();
  const totalCost = items.reduce((sum, item) => sum + (toAmount(item.cost_usd) ?? 0), 0);
  const totalRuns = items.reduce((sum, item) => sum + item.runs, 0);
  const byRuns = totalCost <= 0;
  const total = byRuns ? totalRuns : totalCost;
  const sorted = [...items].sort((a, b) =>
    byRuns ? b.runs - a.runs : (toAmount(b.cost_usd) ?? 0) - (toAmount(a.cost_usd) ?? 0),
  );
  const rows = sorted.map((item, index) => {
    const key = codeKey(item.purpose);
    const label = key ? t(`usage.purposes.${key}`, { defaultValue: item.purpose }) : item.purpose;
    const value = byRuns ? item.runs : (toAmount(item.cost_usd) ?? 0);
    return {
      item,
      label,
      value,
      color: PURPOSE_COLORS[index % PURPOSE_COLORS.length] ?? 'gray.5',
      share: total > 0 ? Math.round((value / total) * 100) : 0,
    };
  });

  return (
    <Card h="100%" data-testid="usage-by-purpose">
      <Stack gap="sm">
        <Title order={3} size="h5">
          {t('usage.by_purpose.title')}
        </Title>
        {total <= 0 ? (
          <Text size="sm" c="dimmed" py="xl" ta="center">
            {t('usage.by_purpose.empty')}
          </Text>
        ) : (
          <>
            {byRuns && (
              <Text size="xs" c="dimmed">
                {t('usage.by_purpose.by_runs_note')}
              </Text>
            )}
            <Group justify="center">
              <Box role="img" aria-label={t('usage.by_purpose.chart_label')} data-testid="usage-by-purpose-chart">
                <DonutChart
                  size={170}
                  thickness={26}
                  paddingAngle={1}
                  data={rows.filter((row) => row.value > 0).map((row) => ({ name: row.label, value: row.value, color: row.color }))}
                  valueFormatter={(value) => (byRuns ? formatCount(value, language) : formatCost(value, money))}
                  tooltipDataSource="segment"
                />
              </Box>
            </Group>
            <Table verticalSpacing={4} fz="sm" data-testid="usage-by-purpose-legend">
              <Table.Thead>
                <Table.Tr>
                  <Table.Th />
                  <Table.Th ta="right">{t('usage.columns.runs')}</Table.Th>
                  <Table.Th ta="right">{t('usage.columns.cost')}</Table.Th>
                  <Table.Th ta="right">{t('usage.columns.share')}</Table.Th>
                </Table.Tr>
              </Table.Thead>
              <Table.Tbody>
                {rows.map((row) => (
                  <Table.Tr key={row.item.purpose} data-purpose={row.item.purpose}>
                    <Table.Td>
                      <Group gap={6} wrap="nowrap">
                        <ColorSwatch color={`var(--mantine-color-${row.color.replace('.', '-')})`} size={10} withShadow={false} />
                        <Text size="sm">{row.label}</Text>
                      </Group>
                    </Table.Td>
                    <Table.Td ta="right">{formatCount(row.item.runs, language)}</Table.Td>
                    <Table.Td ta="right">{formatCost(row.item.cost_usd, money)}</Table.Td>
                    <Table.Td ta="right">{row.share}%</Table.Td>
                  </Table.Tr>
                ))}
              </Table.Tbody>
            </Table>
          </>
        )}
      </Stack>
    </Card>
  );
}
