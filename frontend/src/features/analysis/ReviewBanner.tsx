import { Alert, Group, Paper, Progress, Stack, Text, ThemeIcon } from '@mantine/core';
import { IconAlertTriangle, IconFileOff, IconShieldCheck, IconShieldExclamation } from '@tabler/icons-react';
import { useTranslation } from 'react-i18next';
import type { AnalysisContextInfo } from '../../api/analysis';
import type { ReviewSummary } from '../../api/types';
import { SUPPORT_COLORS } from '../../components';

export interface ReviewBannerProps {
  review: ReviewSummary;
  contextInfo: AnalysisContextInfo | null;
  /** Statements citing a document that was deleted from the case since the run (counted by the client). */
  deletedSources?: number;
}

function percent(part: number, total: number): number {
  return total > 0 ? (part / total) * 100 : 0;
}

/**
 * Summary of the server-side source verification ("12 állításból 9 forrással alátámasztva, …")
 * plus a warning when the analysis could only consider part of the case documents. The counts are those of the
 * run; a note says how many statements cite a document deleted since then, and another how many possible duplicates
 * the run left out (copies of a document still in the case, `excluded_duplicates`).
 */
export function ReviewBanner({ review, contextInfo, deletedSources = 0 }: ReviewBannerProps) {
  const { t } = useTranslation('analysis');
  const total = review.items_total;
  const flagged = review.unverified + review.no_source;
  const color = total === 0 ? 'gray' : flagged === 0 ? 'green' : 'orange';
  const Icon = flagged === 0 ? IconShieldCheck : IconShieldExclamation;

  return (
    <Stack gap="sm">
      <Paper withBorder p="md" data-testid="review-banner" data-flagged={flagged}>
        <Stack gap="xs">
          <Group gap="sm" wrap="nowrap" align="flex-start">
            <ThemeIcon variant="light" color={color} size="lg" radius="md">
              <Icon size={20} aria-hidden="true" />
            </ThemeIcon>
            <Stack gap={2}>
              <Text fw={600}>{t('review.title')}</Text>
              <Text size="sm" data-testid="review-summary">
                {total === 0
                  ? t('review.empty')
                  : t('review.summary', {
                      total,
                      supported: review.supported,
                      unverified: review.unverified,
                      no_source: review.no_source,
                    })}
              </Text>
            </Stack>
          </Group>
          {total > 0 && (
            <Progress.Root size="sm" aria-hidden="true">
              <Progress.Section value={percent(review.supported, total)} color={SUPPORT_COLORS.supported} />
              <Progress.Section value={percent(review.unverified, total)} color={SUPPORT_COLORS.unverified} />
              <Progress.Section value={percent(review.no_source, total)} color={SUPPORT_COLORS.no_source} />
            </Progress.Root>
          )}
          <Text size="xs" c="dimmed">
            {t('review.hint')}
          </Text>
          {deletedSources > 0 && (
            <Group gap={6} wrap="nowrap" align="flex-start" data-testid="deleted-sources">
              <IconFileOff size={14} aria-hidden="true" style={{ flexShrink: 0, marginTop: 2 }} />
              <Text size="xs">{t('review.deleted_sources', { statements: deletedSources })}</Text>
            </Group>
          )}
          {contextInfo && !contextInfo.truncated && contextInfo.total_passages > 0 && (
            <Text size="xs" c="dimmed">
              {t('review.complete', { total: contextInfo.total_passages })}
            </Text>
          )}
          {contextInfo && contextInfo.excluded_duplicates > 0 && (
            <Text size="xs" c="dimmed" data-testid="duplicates-left-out">
              {t('common:ai_context.duplicates_left_out', { count: contextInfo.excluded_duplicates })}
            </Text>
          )}
        </Stack>
      </Paper>
      {contextInfo?.truncated && (
        <Alert
          color="orange"
          variant="light"
          icon={<IconAlertTriangle size={18} />}
          title={t('review.truncated_title')}
          data-testid="truncation-warning"
        >
          <Stack gap={4}>
            <Text size="sm" fw={600}>
              {t('review.truncated', {
                included: contextInfo.included_passages,
                total: contextInfo.total_passages,
              })}
            </Text>
            <Text size="sm">{t('review.truncated_hint')}</Text>
          </Stack>
        </Alert>
      )}
    </Stack>
  );
}
