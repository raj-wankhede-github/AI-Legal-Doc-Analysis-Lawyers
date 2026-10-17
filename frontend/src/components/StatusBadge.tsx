import { Badge, type BadgeProps, Loader } from '@mantine/core';
import { useTranslation } from 'react-i18next';
import { STATUS_COLORS } from './colors';

const IN_PROGRESS = new Set(['processing', 'running']);

export interface StatusBadgeProps extends Omit<BadgeProps, 'children' | 'color'> {
  status: string;
}

/** Generic status pill: colour from {@link STATUS_COLORS}, label from `common:status.<status>`. */
export function StatusBadge({ status, ...props }: StatusBadgeProps) {
  const { t } = useTranslation();
  const color = STATUS_COLORS[status] ?? 'gray';
  // Only simple snake_case values are used as i18n keys (no key-path injection via '.'/':').
  const label = /^[a-z][a-z0-9_]*$/.test(status) ? t(`status.${status}`, { defaultValue: status }) : status;
  return (
    <Badge
      color={color}
      variant="light"
      leftSection={IN_PROGRESS.has(status) ? <Loader size={10} color={color} type="oval" /> : undefined}
      data-status={status}
      {...props}
    >
      {label}
    </Badge>
  );
}
