import { Button, Group, Modal, Stack, Text } from '@mantine/core';
import { useTranslation } from 'react-i18next';
import type { Blocker } from 'react-router';

export interface UnsavedChangesDialogProps {
  blocker: Blocker;
}

/** Confirmation shown when the user tries to leave a page with unsaved edits. */
export function UnsavedChangesDialog({ blocker }: UnsavedChangesDialogProps) {
  const { t } = useTranslation('drafts');
  const stay = (): void => {
    if (blocker.state === 'blocked') blocker.reset();
  };
  return (
    <Modal opened={blocker.state === 'blocked'} onClose={stay} title={t('unsaved.title')}>
      <Stack gap="md">
        <Text size="sm">{t('unsaved.text')}</Text>
        <Group justify="flex-end" gap="sm">
          <Button variant="default" onClick={stay}>
            {t('unsaved.stay')}
          </Button>
          <Button
            color="red"
            onClick={() => {
              if (blocker.state === 'blocked') blocker.proceed();
            }}
          >
            {t('unsaved.leave')}
          </Button>
        </Group>
      </Stack>
    </Modal>
  );
}
