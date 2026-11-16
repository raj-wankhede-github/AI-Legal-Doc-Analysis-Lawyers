import { Alert, Card, Group, Stack, Switch, Text, Title } from '@mantine/core';
import { IconBellRinging, IconInfoCircle } from '@tabler/icons-react';
import { useTranslation } from 'react-i18next';
import { useMeta, useUpdateMe } from '../../api/auth';
import type { Me, UpdateMeRequest } from '../../api/types';
import { ErrorAlert } from '../../components/ErrorAlert';
import { notifySuccess } from '../../components/notify';
import { formatReminderHour } from '../hearings/hearingUtils';

export interface HearingRemindersCardProps {
  me: Me;
}

/** The deployment defaults, shown should a server send no times (`VERDICTUM_HEARING_*REMINDER_HOUR`). */
const DEFAULT_EVENING_HOUR = 18;
const DEFAULT_MORNING_HOUR = 8;

/**
 * The user's own hearing reminder e-mails (India profile): the evening before a hearing of one of
 * the cases in their own calendar (FU-46) and on the morning of the day (FU-51), the worker e-mails
 * them its time, court and court hall. Two switches, each on for every account until switched off
 * here (`PATCH /api/auth/me` with `hearing_reminders` or `hearing_reminders_morning`); their help
 * texts name the firm's times (`firm.hearing_reminder_times`, set by the firm's administrator). The
 * morning switch is disabled while the firm has switched the morning reminder off. While the
 * deployment sends no e-mail (`email_enabled` of `/api/meta`), the card says that no reminder
 * arrives at all.
 */
export function HearingRemindersCard({ me }: HearingRemindersCardProps) {
  const { t, i18n } = useTranslation('account');
  const updateMe = useUpdateMe();
  const meta = useMeta();
  const language = i18n.resolvedLanguage;
  const times = me.firm.hearing_reminder_times;
  const morningAvailable = times?.morning_enabled !== false;
  // While a change is saved, the switch shows the requested value (each request carries one of the two).
  const pending: UpdateMeRequest | undefined = updateMe.isPending ? updateMe.variables : undefined;
  const evening = pending?.hearing_reminders ?? me.hearing_reminders !== false;
  const morning = pending?.hearing_reminders_morning ?? me.hearing_reminders_morning !== false;

  const save = async (body: UpdateMeRequest, message: string): Promise<void> => {
    try {
      await updateMe.mutateAsync(body);
      notifySuccess(i18n.t(message));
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
          checked={evening}
          disabled={updateMe.isPending}
          onChange={(event) => {
            const enabled = event.currentTarget.checked;
            void save(
              { hearing_reminders: enabled },
              enabled ? 'account:hearing_reminders.saved_on' : 'account:hearing_reminders.saved_off',
            );
          }}
          label={t('hearing_reminders.label')}
          description={t('hearing_reminders.description', {
            time: formatReminderHour(times?.evening_hour ?? DEFAULT_EVENING_HOUR, language),
          })}
          data-testid="hearing-reminders-switch"
        />
        <Switch
          checked={morning && morningAvailable}
          disabled={updateMe.isPending || !morningAvailable}
          onChange={(event) => {
            const enabled = event.currentTarget.checked;
            void save(
              { hearing_reminders_morning: enabled },
              enabled ? 'account:hearing_reminders.saved_morning_on' : 'account:hearing_reminders.saved_morning_off',
            );
          }}
          label={t('hearing_reminders.label_morning')}
          description={
            morningAvailable
              ? t('hearing_reminders.description_morning', {
                  time: formatReminderHour(times?.morning_hour ?? DEFAULT_MORNING_HOUR, language),
                })
              : t('hearing_reminders.morning_off_by_firm')
          }
          data-testid="hearing-reminders-morning-switch"
        />
        <Text size="sm" c="dimmed">
          {t('hearing_reminders.times_hint')}
        </Text>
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
