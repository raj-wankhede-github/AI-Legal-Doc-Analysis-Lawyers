import { Badge, type MantineSize, Tooltip } from '@mantine/core';
import { IconAlertTriangle, IconCircleCheck, IconCircleX } from '@tabler/icons-react';
import { useTranslation } from 'react-i18next';
import type { Support } from '../api/types';
import { SUPPORT_COLORS } from './colors';

const SUPPORT_ICONS = {
  supported: IconCircleCheck,
  unverified: IconAlertTriangle,
  no_source: IconCircleX,
} as const;

export interface SupportBadgeProps {
  support: Support;
  size?: MantineSize;
  /** Show the explanatory tooltip (default true). */
  withTooltip?: boolean;
}

/**
 * Grounding status of an AI-generated item: green "Forrással alátámasztva", orange
 * "Ellenőrizendő idézet", red "Nincs forrás".
 */
export function SupportBadge({ support, size = 'sm', withTooltip = true }: SupportBadgeProps) {
  const { t } = useTranslation();
  const Icon = SUPPORT_ICONS[support] ?? IconCircleX;
  const badge = (
    <Badge
      color={SUPPORT_COLORS[support] ?? 'red'}
      variant="light"
      size={size}
      leftSection={<Icon size={12} stroke={2} aria-hidden="true" />}
      data-support={support}
    >
      {t(`support.${support}`)}
    </Badge>
  );
  if (!withTooltip) return badge;
  return <Tooltip label={t(`support.${support}_hint`)}>{badge}</Tooltip>;
}
