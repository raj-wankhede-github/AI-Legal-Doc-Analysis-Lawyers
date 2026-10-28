import { Anchor, Card, Group, Progress, Skeleton, Stack, Text, ThemeIcon } from '@mantine/core';
import { IconCoin } from '@tabler/icons-react';
import { useTranslation } from 'react-i18next';
import { Link } from 'react-router';
import { useAuth } from '../../auth/context';
import { useMoney } from '../../i18n/useMoney';
import { toAmount, useMonthlyAiUsage } from './caseQueries';

/**
 * "AI cost this month" tile for firm admins. Renders nothing for other roles and on any error
 * (a 403 simply means the viewer is not an admin; the usage page shows details).
 */
export function AiCostTile() {
  const { t } = useTranslation('cases');
  const money = useMoney();
  const { isAdmin } = useAuth();
  const usage = useMonthlyAiUsage(isAdmin);

  if (!isAdmin || usage.isError) return null;

  // Waits for the rupee rate as well, so the tile never shows US$ first in English, Hindi or Marathi.
  if (usage.isPending || money.pending) {
    return (
      <Card data-testid="ai-cost-tile">
        <Stack gap="xs">
          <Skeleton height={14} width="60%" />
          <Skeleton height={28} width="40%" />
          <Skeleton height={8} />
        </Stack>
      </Card>
    );
  }

  const spent = toAmount(usage.data.budget?.spent_this_month_usd) ?? toAmount(usage.data.totals?.cost_usd) ?? 0;
  const budget = toAmount(usage.data.budget?.monthly_usd);
  const runs = usage.data.totals?.runs ?? null;
  const percent = budget !== null && budget > 0 ? Math.min(100, Math.round((spent / budget) * 100)) : null;
  const color = percent === null ? 'navy' : percent >= 90 ? 'red' : percent >= 75 ? 'orange' : 'teal';

  return (
    <Card data-testid="ai-cost-tile">
      <Stack gap={6}>
        <Group justify="space-between" wrap="nowrap" align="flex-start">
          <Text size="sm" c="dimmed" fw={500}>
            {t('dashboard.ai_cost.title')}
          </Text>
          <ThemeIcon variant="light" color="gold" radius="md">
            <IconCoin size={18} aria-hidden="true" />
          </ThemeIcon>
        </Group>
        <Text fz={28} fw={700} lh={1.1}>
          {money.format(spent)}
        </Text>
        {percent !== null && budget !== null ? (
          <>
            <Progress value={percent} color={color} size="sm" aria-label={t('dashboard.ai_cost.used', { percent })} />
            <Text size="xs" c="dimmed">
              {t('dashboard.ai_cost.budget', { amount: money.format(budget) })} · {t('dashboard.ai_cost.used', { percent })}
            </Text>
          </>
        ) : (
          <Text size="xs" c="dimmed">
            {t('dashboard.ai_cost.no_budget')}
          </Text>
        )}
        <Group justify="space-between" gap="xs">
          {typeof runs === 'number' && (
            <Text size="xs" c="dimmed">
              {t('dashboard.ai_cost.runs', { count: runs })}
            </Text>
          )}
          <Anchor component={Link} to="/admin/usage" size="xs">
            {t('dashboard.ai_cost.details')}
          </Anchor>
        </Group>
      </Stack>
    </Card>
  );
}
