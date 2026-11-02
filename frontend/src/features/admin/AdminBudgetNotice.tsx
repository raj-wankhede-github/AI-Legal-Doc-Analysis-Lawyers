import { Alert, Anchor, Group, Text } from '@mantine/core';
import { IconAlertTriangle } from '@tabler/icons-react';
import { useTranslation } from 'react-i18next';
import { Link } from 'react-router';
import { useCurrentMonthUsage } from '../../api/admin';
import { useAuth } from '../../auth/context';
import { USD_DIGITS } from '../../i18n/format';
import { useMoney } from '../../i18n/useMoney';
import { budgetNotice, describeBudget, formatCost } from './adminUtils';

/**
 * Notice for firm administrators above every page (rendered by the page layout) once the firm's
 * monthly AI budget is nearly used (from 90 %) or used up, when new AI work is refused with
 * `402 ai_budget_exceeded` ({@link budgetNotice}). Other roles, and an administrator who has not
 * finished signing in, never request the usage report. Nothing is shown while the report loads,
 * while a rupee display waits for the rate, or when the request fails.
 */
export function AdminBudgetNotice() {
  const { t } = useTranslation('admin');
  const { isAdmin, status } = useAuth();
  const enabled = isAdmin && status === 'authenticated';
  const usage = useCurrentMonthUsage(enabled);
  const money = useMoney();

  if (!enabled || !usage.data || money.pending) return null;
  const state = describeBudget(usage.data.budget);
  const notice = budgetNotice(state);
  if (notice === null || state.kind !== 'limited') return null;

  const usedUp = notice === 'used_up';
  return (
    <Alert
      color={usedUp ? 'red' : 'orange'}
      variant="light"
      icon={<IconAlertTriangle size={20} />}
      title={t(`usage.budget.notice.${notice}_title`)}
      role={usedUp ? 'alert' : 'status'}
      mb="lg"
      data-testid="admin-budget-notice"
      data-notice={notice}
    >
      <Text size="sm">
        {t(`usage.budget.notice.${notice}_text`, {
          spent: formatCost(state.spent, money, USD_DIGITS.total),
          limit: formatCost(state.limit, money, USD_DIGITS.total),
          // Rounded down, so that the notice never says 100% before the budget is used up.
          percent: Math.floor(state.percent),
        })}
      </Text>
      <Group gap="md" mt="xs">
        <Anchor component={Link} to="/admin/usage" size="sm">
          {t('common:nav.admin_usage')}
        </Anchor>
        <Anchor component={Link} to="/admin/settings" size="sm">
          {t('usage.budget.manage')}
        </Anchor>
      </Group>
    </Alert>
  );
}
