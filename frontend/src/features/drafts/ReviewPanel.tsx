import { Badge, Box, Button, Divider, Group, List, Paper, Stack, Text, Title } from '@mantine/core';
import { IconArrowDown, IconCircleCheck, IconClipboardList, IconFileOff } from '@tabler/icons-react';
import { useTranslation } from 'react-i18next';
import type { DraftReview } from '../../api/drafts';

export interface ReviewPanelProps {
  review: DraftReview;
  missingInformation: string[];
  /** Number of flagged paragraphs actually rendered (navigation targets). */
  flaggedCount: number;
  /** 0-based index of the paragraph last navigated to, or -1. */
  position: number;
  onNext: () => void;
  /** Paragraphs citing a document that was deleted from the case since the version (counted by the client). */
  deletedSources?: number;
}

const COUNTERS: { key: keyof DraftReview; color: string }[] = [
  { key: 'supported', color: 'green' },
  { key: 'unverified', color: 'orange' },
  { key: 'no_source', color: 'red' },
  { key: 'fixed', color: 'gold' },
  { key: 'paragraphs_total', color: 'gray' },
];

const LABEL_KEYS: Record<keyof DraftReview, string> = {
  paragraphs_total: 'review.total',
  supported: 'review.supported',
  unverified: 'review.unverified',
  no_source: 'review.no_source',
  fixed: 'review.fixed',
  needs_review: 'review.needs_review',
  flagged: 'review.flagged',
};

function Legend({ color, label }: { color: string; label: string }) {
  return (
    <Group gap={6} wrap="nowrap" align="flex-start">
      <Box w={4} h={16} mt={2} style={{ background: color, borderRadius: 2, flexShrink: 0 }} aria-hidden="true" />
      <Text size="xs" c="dimmed">
        {label}
      </Text>
    </Group>
  );
}

/**
 * Review summary: grounding counters, flagged-paragraph navigation and missing information. The counters are those
 * of the version; a note says how many paragraphs cite a document deleted since then (as the analysis review banner).
 */
export function ReviewPanel({
  review,
  missingInformation,
  flaggedCount,
  position,
  onNext,
  deletedSources = 0,
}: ReviewPanelProps) {
  const { t } = useTranslation('drafts');
  return (
    <Paper withBorder p="md" data-testid="review-panel">
      <Stack gap="sm">
        <Group gap="xs">
          <IconClipboardList size={18} aria-hidden="true" />
          <Title order={4}>{t('review.title')}</Title>
        </Group>
        <Group justify="space-between" wrap="nowrap">
          <Text size="sm" fw={600}>
            {t('review.flagged')}
          </Text>
          <Badge color={review.flagged > 0 ? 'yellow' : 'green'} variant="filled" size="lg" data-testid="review-flagged">
            {review.flagged}
          </Badge>
        </Group>
        <Stack gap={4}>
          {COUNTERS.map(({ key, color }) => (
            <Group key={key} justify="space-between" wrap="nowrap">
              <Text size="sm" c="dimmed">
                {t(LABEL_KEYS[key])}
              </Text>
              <Badge variant="light" color={color} data-testid={`review-${key}`}>
                {review[key]}
              </Badge>
            </Group>
          ))}
        </Stack>
        {flaggedCount > 0 ? (
          <Button
            variant="light"
            color="yellow"
            leftSection={<IconArrowDown size={16} />}
            onClick={onNext}
            rightSection={
              position >= 0 ? (
                <Text size="xs" span>
                  {t('review.position', { current: position + 1, total: flaggedCount })}
                </Text>
              ) : undefined
            }
          >
            {t('review.next_flagged')}
          </Button>
        ) : (
          <Group gap={6}>
            <IconCircleCheck size={16} color="var(--mantine-color-green-6)" aria-hidden="true" />
            <Text size="sm">{t('review.all_clear')}</Text>
          </Group>
        )}
        <Stack gap={4}>
          <Legend color="var(--mantine-color-yellow-6)" label={t('review.legend_review')} />
          <Legend color="var(--mantine-color-red-6)" label={t('review.legend_no_source')} />
        </Stack>
        {deletedSources > 0 && (
          <Group gap={6} wrap="nowrap" align="flex-start" data-testid="deleted-sources">
            <IconFileOff size={14} aria-hidden="true" style={{ flexShrink: 0, marginTop: 2 }} />
            <Text size="xs">{t('review.deleted_sources', { paragraphs: deletedSources })}</Text>
          </Group>
        )}
        <Divider />
        <Text size="sm" fw={600}>
          {t('review.missing_title')}
        </Text>
        {missingInformation.length > 0 ? (
          <List size="sm" spacing={4} data-testid="missing-information">
            {missingInformation.map((item, index) => (
              <List.Item key={`${index}-${item}`} style={{ overflowWrap: 'anywhere' }}>
                {item}
              </List.Item>
            ))}
          </List>
        ) : (
          <Text size="sm" c="dimmed">
            {t('review.missing_empty')}
          </Text>
        )}
      </Stack>
    </Paper>
  );
}
