import { Alert, Card, Group, NativeSelect, Skeleton, Stack, Switch, Text, Title } from '@mantine/core';
import { IconBellRinging, IconInfoCircle } from '@tabler/icons-react';
import { useTranslation } from 'react-i18next';
import {
  useHearingReminderSettings,
  useUpdateHearingReminderSettings,
  type HearingReminderSettings,
  type HearingReminderTime,
  type UpdateHearingReminderSettingsRequest,
} from '../../api/admin';
import { hasHearingDiary } from '../../api/hearings';
import { hasFirmRole, useAuth } from '../../auth/context';
import { ErrorAlert } from '../../components/ErrorAlert';
import { notifySuccess } from '../../components/notify';
import { formatReminderHour } from '../hearings/hearingUtils';

/** The value of the option "the deployment default" (an hour is its number). */
const DEFAULT_VALUE = 'default';

function hourOptions(time: HearingReminderTime, defaultLabel: string, language?: string) {
  const hours = Array.from({ length: time.max_hour - time.min_hour + 1 }, (_, index) => time.min_hour + index);
  return [
    { value: DEFAULT_VALUE, label: defaultLabel },
    ...hours.map((hour) => ({ value: String(hour), label: formatReminderHour(hour, language) })),
  ];
}

function HearingReminderForm({ data }: { data: HearingReminderSettings }) {
  const { t, i18n } = useTranslation('admin');
  const language = i18n.resolvedLanguage;
  const update = useUpdateHearingReminderSettings();

  const save = async (body: UpdateHearingReminderSettingsRequest): Promise<void> => {
    try {
      await update.mutateAsync(body);
      notifySuccess(i18n.t('admin:hearing_reminders.saved'));
    } catch {
      // Translated through `update.error`.
    }
  };
  const hourValue = (time: HearingReminderTime): string => (time.override === null ? DEFAULT_VALUE : String(time.override));
  const toHour = (value: string): number | null => (value === DEFAULT_VALUE ? null : Number(value));
  const defaultLabel = (time: HearingReminderTime): string =>
    t('hearing_reminders.default_option', { time: formatReminderHour(time.default_hour, language) });

  return (
    <Stack gap="md" data-testid="hearing-reminder-settings-form">
      <Stack gap="xs">
        <Group gap="xs" wrap="nowrap">
          <IconBellRinging size={18} aria-hidden="true" />
          <Title order={3} size="h5">
            {t('hearing_reminders.title')}
          </Title>
        </Group>
        <Text size="sm" c="dimmed" maw={760}>
          {t('hearing_reminders.intro')}
        </Text>
      </Stack>
      {(!data.deployment_enabled || !data.email_enabled) && (
        <Alert
          color="gray"
          variant="light"
          role="note"
          icon={<IconInfoCircle size={18} />}
          maw={760}
          data-testid="hearing-reminder-settings-off"
        >
          {data.deployment_enabled ? t('hearing_reminders.email_off') : t('hearing_reminders.disabled_by_deployment')}
        </Alert>
      )}
      <NativeSelect
        label={t('hearing_reminders.evening_label')}
        description={t('hearing_reminders.hours_hint', {
          min: formatReminderHour(data.evening.min_hour, language),
          max: formatReminderHour(data.evening.max_hour, language),
        })}
        value={hourValue(data.evening)}
        onChange={(event) => void save({ evening_hour: toHour(event.currentTarget.value) })}
        data={hourOptions(data.evening, defaultLabel(data.evening), language)}
        disabled={update.isPending}
        maw={420}
        data-testid="hearing-reminder-evening-hour"
      />
      <Switch
        checked={data.morning_enabled}
        disabled={update.isPending}
        onChange={(event) => void save({ morning_enabled: event.currentTarget.checked })}
        label={t('hearing_reminders.morning_switch')}
        description={t('hearing_reminders.morning_switch_hint')}
        data-testid="hearing-reminder-morning-switch"
      />
      <NativeSelect
        label={t('hearing_reminders.morning_label')}
        description={t('hearing_reminders.hours_hint', {
          min: formatReminderHour(data.morning.min_hour, language),
          max: formatReminderHour(data.morning.max_hour, language),
        })}
        value={hourValue(data.morning)}
        onChange={(event) => void save({ morning_hour: toHour(event.currentTarget.value) })}
        data={hourOptions(data.morning, defaultLabel(data.morning), language)}
        disabled={update.isPending || !data.morning_enabled}
        maw={420}
        data-testid="hearing-reminder-morning-hour"
      />
      <ErrorAlert error={update.error} />
    </Stack>
  );
}

/**
 * *Hearing reminders* in *Admin > Settings* (`/api/admin/hearing-reminders`; follow-up FU-51): the
 * firm's hour of the reminder the evening before a hearing, whether the reminder on its morning is
 * sent, and that one's hour, each a whole hour within the bounds the server sends (or the
 * deployment default). Each change is saved at once and audited. Firm administrators of an
 * India-profile firm only: for anyone else nothing renders and nothing is fetched (the API answers
 * 403, or 404 in a firm without a hearing diary).
 */
export function HearingReminderSettingsCard() {
  const { t } = useTranslation('admin');
  const { me } = useAuth();
  const visible = hasFirmRole(me, ['admin']) && hasHearingDiary(me?.firm);
  const settings = useHearingReminderSettings(visible);
  if (!visible) return null;
  return (
    <Card data-testid="hearing-reminder-settings">
      {settings.isPending ? (
        <Skeleton height={36} />
      ) : settings.isError ? (
        <ErrorAlert error={settings.error} title={t('hearing_reminders.load_error')} onRetry={() => void settings.refetch()} />
      ) : (
        <HearingReminderForm data={settings.data} />
      )}
    </Card>
  );
}
