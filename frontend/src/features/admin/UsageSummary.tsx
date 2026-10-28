import { Anchor, Badge, Card, Group, Progress, SimpleGrid, Stack, Text, ThemeIcon, Tooltip } from '@mantine/core';
import {
  IconAlertTriangle,
  IconArrowDownRight,
  IconArrowUpRight,
  IconBolt,
  IconCoin,
  IconDatabase,
  IconInfoCircle,
  type Icon,
} from '@tabler/icons-react';
import { useTranslation } from 'react-i18next';
import { Link } from 'react-router';
import type { UsageBudget, UsageTotals } from '../../api/admin';
import { USD_DIGITS } from '../../i18n/format';
import { useMoney } from '../../i18n/useMoney';
import { BUDGET_LEVEL_COLORS, describeBudget, formatCost, formatCount } from './adminUtils';

interface KpiTileProps {
  id: string;
  label: string;
  value: string;
  icon: Icon;
  color: string;
  hint?: string;
}

function KpiTile({ id, label, value, icon: TileIcon, color, hint }: KpiTileProps) {
  return (
    <Card padding="md" data-testid={`kpi-${id}`}>
      <Stack gap={4}>
        <Group justify="space-between" wrap="nowrap" align="flex-start" gap="xs">
          {/* The label wraps (a word longer than the tile breaks anywhere); the icons never shrink. */}
          <Group gap={4} wrap="nowrap" align="flex-start" style={{ flex: 1, minWidth: 0 }}>
            <Text size="xs" c="dimmed" fw={600} tt="uppercase" lh={1.3} style={{ overflowWrap: 'anywhere' }}>
              {label}
            </Text>
            {hint && (
              <Tooltip label={hint}>
                <IconInfoCircle
                  size={13}
                  color="var(--mantine-color-dimmed)"
                  aria-label={hint}
                  style={{ flexShrink: 0, marginTop: 1 }}
                />
              </Tooltip>
            )}
          </Group>
          <ThemeIcon variant="light" color={color} radius="md" size="md" style={{ flexShrink: 0 }}>
            <TileIcon size={16} aria-hidden="true" />
          </ThemeIcon>
        </Group>
        <Text fz={20} fw={700} lh={1.2} data-testid={`kpi-${id}-value`} style={{ fontVariantNumeric: 'tabular-nums' }}>
          {value}
        </Text>
      </Stack>
    </Card>
  );
}

/** KPI tiles: total cost, AI calls, tokens in/out, cache read tokens, failed calls. */
export function UsageKpis({ totals }: { totals: UsageTotals }) {
  const { t, i18n } = useTranslation('admin');
  const language = i18n.resolvedLanguage ?? i18n.language;
  const money = useMoney();
  return (
    <SimpleGrid
      cols={{ base: 2, sm: 3, lg: 6 }}
      spacing="md"
      role="group"
      aria-label={t('usage.kpi.region_label')}
      data-testid="usage-kpis"
    >
      <KpiTile id="cost" label={t('usage.kpi.cost')} value={formatCost(totals.cost_usd, money, USD_DIGITS.total)} icon={IconCoin} color="gold" />
      <KpiTile id="runs" label={t('usage.kpi.runs')} value={formatCount(totals.runs, language)} icon={IconBolt} color="navy" />
      <KpiTile
        id="input_tokens"
        label={t('usage.kpi.input_tokens')}
        value={formatCount(totals.input_tokens, language)}
        icon={IconArrowUpRight}
        color="blue"
      />
      <KpiTile
        id="output_tokens"
        label={t('usage.kpi.output_tokens')}
        value={formatCount(totals.output_tokens, language)}
        icon={IconArrowDownRight}
        color="grape"
      />
      <KpiTile
        id="cache_read_tokens"
        label={t('usage.kpi.cache_read_tokens')}
        value={formatCount(totals.cache_read_input_tokens, language)}
        icon={IconDatabase}
        color="teal"
        hint={t('usage.kpi.cache_hint')}
      />
      <KpiTile
        id="errors"
        label={t('usage.kpi.errors')}
        value={formatCount(totals.errors, language)}
        icon={IconAlertTriangle}
        color={totals.errors > 0 ? 'red' : 'gray'}
        hint={t('usage.kpi.errors_hint')}
      />
    </SimpleGrid>
  );
}

/**
 * Current-month budget: spent vs. monthly limit with colour thresholds
 * (< 75 % teal, ≥ 75 % orange, ≥ 90 % red), or the unlimited / disabled state.
 */
export function BudgetCard({ budget }: { budget: UsageBudget }) {
  const { t } = useTranslation('admin');
  const money = useMoney();
  const state = describeBudget(budget);
  const manageLink = (
    <Anchor component={Link} to="/admin/settings" size="sm">
      {t('usage.budget.manage')}
    </Anchor>
  );

  if (state.kind !== 'limited') {
    return (
      <Card data-testid="budget-card" data-budget-kind={state.kind}>
        <Group justify="space-between" wrap="wrap" gap="sm">
          <Stack gap={2}>
            <Text fw={600}>{t('usage.budget.title')}</Text>
            <Text size="sm" c={state.kind === 'disabled' ? 'red' : 'dimmed'}>
              {state.kind === 'disabled' ? t('usage.budget.disabled') : t('usage.budget.unlimited')}
            </Text>
            <Text size="sm">{t('usage.budget.spent_this_month', { amount: formatCost(state.spent, money, USD_DIGITS.total) })}</Text>
          </Stack>
          {manageLink}
        </Group>
      </Card>
    );
  }

  const color = BUDGET_LEVEL_COLORS[state.level];
  const shownPercent = Math.round(state.percent);
  return (
    <Card data-testid="budget-card" data-budget-kind="limited" data-level={state.level}>
      <Stack gap="xs">
        <Group justify="space-between" wrap="wrap" gap="sm">
          <Group gap="sm" wrap="wrap">
            <Text fw={600}>{t('usage.budget.title')}</Text>
            <Badge color={color} variant="light" data-testid="budget-level">
              {t(`usage.budget.level.${state.level}`)}
            </Badge>
          </Group>
          {manageLink}
        </Group>
        <Group justify="space-between" wrap="wrap" gap="xs" align="baseline">
          <Text fz={22} fw={700} style={{ fontVariantNumeric: 'tabular-nums' }}>
            {t('usage.budget.spent_of', {
              spent: formatCost(state.spent, money, USD_DIGITS.total),
              limit: formatCost(state.limit, money, USD_DIGITS.total),
            })}
          </Text>
          <Text size="sm" c="dimmed">
            {t('usage.budget.percent', { percent: shownPercent })}
          </Text>
        </Group>
        <Progress
          value={Math.min(100, Math.max(0, state.percent))}
          color={color}
          size="lg"
          radius="xl"
          aria-label={t('usage.budget.progress_label')}
          data-testid="budget-progress"
          data-color={color}
        />
        {state.exceeded ? (
          <Text size="sm" c="red" fw={600} role="status">
            {t('usage.budget.exceeded')}
          </Text>
        ) : (
          <Text size="sm" c="dimmed">
            {t('usage.budget.remaining', { amount: formatCost(state.remaining, money, USD_DIGITS.total) })}
          </Text>
        )}
      </Stack>
    </Card>
  );
}
