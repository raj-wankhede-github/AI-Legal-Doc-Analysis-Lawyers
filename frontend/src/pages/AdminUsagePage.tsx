import { Grid, Group, Loader, SimpleGrid, Skeleton, Stack, Text } from '@mantine/core';
import { useState } from 'react';
import { useTranslation } from 'react-i18next';
import { useUsageReport } from '../api/admin';
import { ErrorAlert } from '../components/ErrorAlert';
import { PageHeader } from '../components/PageHeader';
import { formatIsoDay, presetPeriod } from '../features/admin/adminUtils';
import { CostByDayChart, PurposeBreakdown } from '../features/admin/UsageCharts';
import { UsageExportLink } from '../features/admin/UsageExportLink';
import { UsagePeriodPicker, type PeriodSelection } from '../features/admin/UsagePeriodPicker';
import { BudgetCard, UsageKpis } from '../features/admin/UsageSummary';
import {
  RecentCallsTable,
  UsageByCaseTable,
  UsageByFeatureTable,
  UsageByUserTable,
} from '../features/admin/UsageTables';
import { formatRate } from '../i18n/format';
import { useMoney } from '../i18n/useMoney';

/** `/admin/usage`: AI usage and costs for a period (default: this month, UTC). */
export default function AdminUsagePage() {
  const { t, i18n } = useTranslation('admin');
  const language = i18n.resolvedLanguage ?? i18n.language;
  const [selection, setSelection] = useState<PeriodSelection>(() => ({
    preset: 'this_month',
    period: presetPeriod('this_month'),
  }));
  const usage = useUsageReport(selection.period);
  const money = useMoney();
  // The report waits for the rupee rate too, so its amounts never show in US$ first.
  const report = money.pending ? undefined : usage.data;
  const shownPeriod = report?.period ?? selection.period;

  return (
    <>
      <PageHeader
        title={t('usage.title')}
        description={t('usage.subtitle')}
        actions={<UsagePeriodPicker value={selection} onChange={setSelection} />}
      />
      <Stack gap="lg">
        <Group justify="space-between" gap="xs">
          <Group gap="xs">
            <Text size="sm" c="dimmed" data-testid="usage-period">
              {t('usage.period.range', {
                from: formatIsoDay(shownPeriod.from, language),
                to: formatIsoDay(shownPeriod.to, language),
              })}
            </Text>
            {usage.isFetching && report && <Loader size="xs" aria-hidden="true" />}
          </Group>
          <UsageExportLink period={selection.period} />
        </Group>
        {money.currency === 'INR' && money.rate !== null && (
          <Text size="xs" c="dimmed" data-testid="usage-rate-hint">
            {t('money.rate_hint', { rate: formatRate(money.rate) })}
          </Text>
        )}
        {usage.isError && (
          <ErrorAlert error={usage.error} title={t('usage.load_error')} onRetry={() => void usage.refetch()} />
        )}
        {!report && (usage.isPending || money.pending) && (
          <Stack gap="md" data-testid="usage-loading">
            <Skeleton height={110} />
            <SimpleGrid cols={{ base: 2, sm: 3, lg: 6 }}>
              {Array.from({ length: 6 }, (_, index) => (
                <Skeleton key={index} height={86} />
              ))}
            </SimpleGrid>
            <Skeleton height={300} />
          </Stack>
        )}
        {report && (
          <>
            <BudgetCard budget={report.budget} />
            <UsageKpis totals={report.totals} />
            <Grid gap="lg">
              <Grid.Col span={{ base: 12, lg: 7 }}>
                <CostByDayChart days={report.by_day} />
              </Grid.Col>
              <Grid.Col span={{ base: 12, lg: 5 }}>
                <PurposeBreakdown items={report.by_purpose} />
              </Grid.Col>
            </Grid>
            <SimpleGrid cols={{ base: 1, lg: 2 }} spacing="lg">
              <UsageByUserTable items={report.by_user} />
              <UsageByCaseTable items={report.by_case} />
            </SimpleGrid>
            <UsageByFeatureTable items={report.by_feature} />
            <RecentCallsTable calls={report.recent} />
          </>
        )}
      </Stack>
    </>
  );
}
