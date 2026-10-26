/**
 * Starter templates ship with a legal profile (the Indian set: legal notices, complaints,
 * applications). They are a starting point only: an advocate must check every section against
 * current law and the court's practice, then an admin marks the template as reviewed.
 */
import { Alert, Badge, Button, Group, Stack, Text } from '@mantine/core';
import { IconAlertTriangle, IconChecks } from '@tabler/icons-react';
import { useTranslation } from 'react-i18next';

/** Small "Starter template" badge for lists and pickers. */
export function StarterBadge() {
  const { t } = useTranslation('templates');
  return (
    <Badge size="xs" variant="light" color="orange" data-testid="starter-badge">
      {t('starter.badge')}
    </Badge>
  );
}

export interface StarterNoticeProps {
  /** Admins: clears the starter flag ("Mark as reviewed"). Omitted: the notice has no action. */
  onMarkReviewed?: () => void;
  markingReviewed?: boolean;
  /** Why marking is not possible right now (for example unsaved changes in the editor). */
  markDisabled?: boolean;
}

/** "Starter template – must be reviewed by an advocate" with the optional review action. */
export function StarterNotice({ onMarkReviewed, markingReviewed = false, markDisabled = false }: StarterNoticeProps) {
  const { t } = useTranslation('templates');
  return (
    <Alert
      role="note"
      color="orange"
      variant="light"
      icon={<IconAlertTriangle size={18} />}
      title={t('starter.title')}
      data-testid="starter-notice"
    >
      <Stack gap="xs">
        <Text size="sm">{t('starter.text')}</Text>
        {onMarkReviewed && (
          <Group>
            <Button
              size="xs"
              variant="white"
              color="orange"
              leftSection={<IconChecks size={14} aria-hidden="true" />}
              onClick={onMarkReviewed}
              loading={markingReviewed}
              disabled={markDisabled}
            >
              {t('starter.mark_reviewed')}
            </Button>
          </Group>
        )}
      </Stack>
    </Alert>
  );
}
