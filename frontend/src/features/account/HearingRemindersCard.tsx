import { Alert, Card, Group, Stack, Switch, Text, Title } from '@mantine/core';
import { IconBellRinging, IconInfoCircle } from '@tabler/icons-react';
import { useTranslation } from 'react-i18next';
import { useMeta, useUpdateMe } from '../../api/auth';
import type { Me } from '../../api/types';
import { ErrorAlert } from '../../components/ErrorAlert';
import { notifySuccess } from '../../components/notify';

export interface HearingRemindersCardProps {
  me: Me;
}

/**
 * The user's own hearing reminder e-mails (India profile, FU-46): the evening before a hearing of
 * one of their cases the worker e-mails them its time, court and court hall. On for every account
 * until switched off here (`PATCH /api/auth/me` with `hearing_reminders`). While the deployment
 * sends no e-mail (`email_enabled` of `/api/meta`), the card says that no reminder arrives at all.
 */
export function HearingRemindersCard({ me }: HearingRemindersCardProps) {
  const { t, i18n } = useTranslation('account');
  const updateMe = useUpdateMe();
  const meta = useMeta();
  const checked = updateMe.isPending
    ? updateMe.variables?.hearing_reminders === true
    : me.hearing_reminders !== false;

  const save = async (enabled: boolean): Promise<void> => {
    try {
      await updateMe.mutateAsync({ hearing_reminders: enabled });
      notifySuccess(i18n.t(enabled ? 'account:hearing_reminders.saved_on' : 'account:hearing_reminders.saved_off'));
    } catch {
      // Translated through `updateMe.error`.
    }
  };

  return (
    <Card data-testid="hearing-reminders-card">
      <Stack gap="md">
        <Group gap="xs" wrap="nowrap">
          <IconBellRinging size={20} aria-hidden="true" />
          <Title order={3} size="h4" id="hearing-reminders-title">
            {t('hearing_reminders.title')}
          </Title>
        </Group>
        <Switch
          checked={checked}
          disabled={updateMe.isPending}
          onChange={(event) => void save(event.currentTarget.checked)}
          label={t('hearing_reminders.label')}
          description={t('hearing_reminders.description')}
          data-testid="hearing-reminders-switch"
        />
        {meta.data && !meta.data.email_enabled && (
          <Alert
            color="gray"
            variant="light"
            role="note"
            icon={<IconInfoCircle size={18} />}
            data-testid="hearing-reminders-email-off"
          >
            <Text size="sm">{t('hearing_reminders.email_off')}</Text>
          </Alert>
        )}
        <ErrorAlert error={updateMe.error} />
      </Stack>
    </Card>
  );
}
