import { ActionIcon, Badge, Button, Card, Group, Paper, Stack, Text, Title, Tooltip } from '@mantine/core';
import {
  IconCalendarCheck,
  IconCalendarDown,
  IconCalendarEvent,
  IconCalendarPlus,
  IconGavel,
  IconPencil,
  IconPlus,
  IconTrash,
} from '@tabler/icons-react';
import { useState } from 'react';
import { useTranslation } from 'react-i18next';
import { Link } from 'react-router';
import type { CaseDetail } from '../../api/cases';
import {
  downloadHearingIcs,
  useCaseHearings,
  useDeleteHearing,
  useSetInMyCalendar,
  type Hearing,
} from '../../api/hearings';
import { caseRoleAtLeast } from '../../auth/context';
import { ConfirmButton } from '../../components/ConfirmButton';
import { EmptyState } from '../../components/EmptyState';
import { ErrorAlert } from '../../components/ErrorAlert';
import { LoadingState } from '../../components/LoadingState';
import { notifySuccess, useNotifyError } from '../../components/notify';
import { HearingModal, type HearingDialog } from './HearingModal';
import { courtLine, formatHearingDay, formatHearingTime, splitHearings } from './hearingUtils';

interface RowProps {
  caseId: string;
  hearing: Hearing;
  past: boolean;
  canEdit: boolean;
  onEdit: (hearing: Hearing) => void;
  onOutcome: (hearing: Hearing) => void;
}

function HearingRow({ caseId, hearing, past, canEdit, onEdit, onOutcome }: RowProps) {
  const { t, i18n } = useTranslation('cases');
  const language = i18n.resolvedLanguage;
  const deleteHearing = useDeleteHearing(caseId);
  const notifyError = useNotifyError();
  const day = formatHearingDay(hearing.hearing_date, language);
  const time = formatHearingTime(hearing.hearing_time, language);
  return (
    <Paper withBorder p="md" radius="md" data-testid="hearing-row">
      <Group justify="space-between" align="flex-start" wrap="wrap" gap="sm">
        <Stack gap={4} style={{ flex: '1 1 260px', minWidth: 0 }}>
          <Group gap="xs" wrap="wrap">
            <Text fw={600}>{day}</Text>
            <Text c="dimmed" size="sm">
              {time || t('hearings.no_time')}
            </Text>
          </Group>
          <Text size="sm">{hearing.purpose || <Text span c="dimmed">{t('hearings.no_purpose')}</Text>}</Text>
          {past &&
            (hearing.outcome ? (
              <Text size="sm" className="vd-passage-text" data-testid="hearing-outcome-text">
                <Text span fw={600}>
                  {t('hearings.fields.outcome')}:{' '}
                </Text>
                {hearing.outcome}
              </Text>
            ) : (
              <Text size="sm" c="dimmed">
                {t('hearings.no_outcome')}
              </Text>
            ))}
        </Stack>
        <Group gap={4} wrap="nowrap">
          {past && canEdit && !hearing.outcome && (
            <Button variant="light" size="xs" leftSection={<IconGavel size={14} aria-hidden="true" />} onClick={() => onOutcome(hearing)}>
              {t('hearings.record_outcome')}
            </Button>
          )}
          {!past && (
            <Tooltip label={t('hearings.add_to_calendar')}>
              <ActionIcon
                variant="subtle"
                aria-label={t('hearings.add_to_calendar_of', { day })}
                onClick={() => void downloadHearingIcs(caseId, hearing).catch((error: unknown) => notifyError(error))}
              >
                <IconCalendarDown size={18} aria-hidden="true" />
              </ActionIcon>
            </Tooltip>
          )}
          {canEdit && (
            <>
              <Tooltip label={t('hearings.edit')}>
                <ActionIcon variant="subtle" aria-label={t('hearings.edit_of', { day })} onClick={() => onEdit(hearing)}>
                  <IconPencil size={18} aria-hidden="true" />
                </ActionIcon>
              </Tooltip>
              <ConfirmButton
                danger
                variant="subtle"
                size="compact-sm"
                aria-label={t('hearings.delete_of', { day })}
                confirmTitle={t('hearings.delete')}
                confirmMessage={t('hearings.delete_confirm', { day })}
                confirmLabel={t('hearings.delete')}
                onConfirm={async () => {
                  await deleteHearing.mutateAsync(hearing.id);
                  notifySuccess(t('hearings.deleted'));
                }}
              >
                <IconTrash size={18} aria-hidden="true" />
              </ConfirmButton>
            </>
          )}
        </Group>
      </Group>
    </Paper>
  );
}

function NextHearingCard({ caseData, hearing }: { caseData: CaseDetail; hearing: Hearing }) {
  const { t, i18n } = useTranslation('cases');
  const notifyError = useNotifyError();
  const language = i18n.resolvedLanguage;
  const place = courtLine(caseData, (hall) => t('court.hall_value', { hall }));
  return (
    <Card withBorder style={{ borderColor: 'var(--mantine-color-blue-4)' }} data-testid="next-hearing">
      <Group justify="space-between" align="flex-start" wrap="wrap" gap="md">
        <Stack gap={4} style={{ flex: '1 1 280px' }}>
          <Group gap="xs">
            <IconCalendarEvent size={18} aria-hidden="true" />
            <Text size="sm" fw={700} tt="uppercase" c="dimmed">
              {t('hearings.next')}
            </Text>
          </Group>
          <Title order={3} size="h3">
            {formatHearingDay(hearing.hearing_date, language)}
            {hearing.hearing_time ? `, ${formatHearingTime(hearing.hearing_time, language)}` : ''}
          </Title>
          {hearing.purpose && <Text>{hearing.purpose}</Text>}
          {place && (
            <Text size="sm" c="dimmed">
              {place}
            </Text>
          )}
          {caseData.judge_name && (
            <Text size="sm" c="dimmed">
              {caseData.judge_name}
            </Text>
          )}
        </Stack>
        <Button
          variant="light"
          leftSection={<IconCalendarDown size={16} aria-hidden="true" />}
          onClick={() => void downloadHearingIcs(caseData.id, hearing).catch((error: unknown) => notifyError(error))}
        >
          {t('hearings.add_to_calendar')}
        </Button>
      </Group>
    </Card>
  );
}

/**
 * *Add to my calendar* / *In my calendar · Remove* (FU-50): whether this case's hearings are in the
 * user's own calendar (the Calendar page, the `.ics` file of upcoming hearings, the subscription
 * link and the reminder e-mails). Any member switches it for themselves only.
 */
function MyCalendarControl({ caseId, inCalendar }: { caseId: string; inCalendar: boolean }) {
  const { t, i18n } = useTranslation('cases');
  const setInCalendar = useSetInMyCalendar(caseId);
  const notifyError = useNotifyError();
  const change = (value: boolean): void => {
    setInCalendar.mutate(value, {
      onSuccess: () => notifySuccess(i18n.t(value ? 'cases:hearings.my_calendar.added' : 'cases:hearings.my_calendar.removed')),
      onError: (error: unknown) => notifyError(error),
    });
  };
  return (
    <Stack gap={4} data-testid="my-calendar">
      <Group gap="xs" wrap="wrap">
        {inCalendar ? (
          <>
            <Badge
              size="lg"
              variant="light"
              color="teal"
              leftSection={<IconCalendarCheck size={14} aria-hidden="true" />}
              data-testid="my-calendar-badge"
            >
              {t('hearings.my_calendar.in')}
            </Badge>
            <Button
              variant="subtle"
              size="compact-sm"
              color="gray"
              loading={setInCalendar.isPending}
              aria-label={t('hearings.my_calendar.remove_label')}
              onClick={() => change(false)}
            >
              {t('hearings.my_calendar.remove')}
            </Button>
          </>
        ) : (
          <Button
            variant="light"
            leftSection={<IconCalendarPlus size={16} aria-hidden="true" />}
            loading={setInCalendar.isPending}
            onClick={() => change(true)}
          >
            {t('hearings.my_calendar.add')}
          </Button>
        )}
      </Group>
      <Text size="sm" c="dimmed" maw={640}>
        {inCalendar ? t('hearings.my_calendar.hint_in') : t('hearings.my_calendar.hint_out')}
      </Text>
    </Stack>
  );
}

export interface HearingsTabProps {
  caseData: CaseDetail;
}

/**
 * The hearing diary of a case (India profile): the next hearing, the coming and the past hearings
 * with their outcomes. Editors and owners add, change and delete hearings and record outcomes;
 * every member can put the case into their own calendar ({@link MyCalendarControl}) and download a
 * coming hearing for their calendar app (`.ics`).
 */
export function HearingsTab({ caseData }: HearingsTabProps) {
  const { t } = useTranslation('cases');
  const query = useCaseHearings(caseData.id);
  const canEdit = caseRoleAtLeast(caseData.my_role, 'editor');
  const [dialog, setDialog] = useState<HearingDialog | null>(null);

  if (query.isError) return <ErrorAlert error={query.error} onRetry={() => void query.refetch()} />;
  if (!query.data) return <LoadingState />;

  const { items, today, next_hearing_id: nextId, in_my_calendar: inMyCalendar } = query.data;
  const { upcoming, past } = splitHearings(items, today);
  const next = items.find((item) => item.id === nextId);
  const addButton = canEdit ? (
    <Button leftSection={<IconPlus size={16} aria-hidden="true" />} onClick={() => setDialog({ mode: 'add' })}>
      {t('hearings.add')}
    </Button>
  ) : null;

  return (
    <Stack gap="lg">
      <Group justify="space-between" align="center" wrap="wrap" gap="sm">
        <Title order={2} size="h3">
          {t('hearings.title')}
        </Title>
        <Group gap="sm">
          <Button component={Link} to="/calendar" variant="default" leftSection={<IconCalendarEvent size={16} aria-hidden="true" />}>
            {t('hearings.open_calendar')}
          </Button>
          {items.length > 0 && addButton}
        </Group>
      </Group>
      <MyCalendarControl caseId={caseData.id} inCalendar={inMyCalendar} />

      {items.length === 0 ? (
        <EmptyState
          title={t('hearings.empty_title')}
          description={canEdit ? t('hearings.empty_text') : t('hearings.empty_text_viewer')}
          icon={<IconCalendarEvent size={36} aria-hidden="true" />}
          action={addButton}
        />
      ) : (
        <>
          {next ? (
            <NextHearingCard caseData={caseData} hearing={next} />
          ) : (
            <Text c="dimmed" data-testid="no-next-hearing">
              {t('hearings.no_next')}
            </Text>
          )}
          <Stack gap="sm" component="section" aria-labelledby="hearings-upcoming">
            <Group gap="xs">
              <Title order={3} size="h4" id="hearings-upcoming">
                {t('hearings.upcoming')}
              </Title>
              <Badge variant="light" color="gray" circle={upcoming.length < 10}>
                {upcoming.length}
              </Badge>
            </Group>
            {upcoming.length === 0 ? (
              <Text size="sm" c="dimmed">
                {t('hearings.none_upcoming')}
              </Text>
            ) : (
              upcoming.map((hearing) => (
                <HearingRow
                  key={hearing.id}
                  caseId={caseData.id}
                  hearing={hearing}
                  past={false}
                  canEdit={canEdit}
                  onEdit={(item) => setDialog({ mode: 'edit', hearing: item })}
                  onOutcome={(item) => setDialog({ mode: 'outcome', hearing: item })}
                />
              ))
            )}
          </Stack>
          <Stack gap="sm" component="section" aria-labelledby="hearings-past">
            <Group gap="xs">
              <Title order={3} size="h4" id="hearings-past">
                {t('hearings.past')}
              </Title>
              <Badge variant="light" color="gray" circle={past.length < 10}>
                {past.length}
              </Badge>
            </Group>
            {past.length === 0 ? (
              <Text size="sm" c="dimmed">
                {t('hearings.none_past')}
              </Text>
            ) : (
              past.map((hearing) => (
                <HearingRow
                  key={hearing.id}
                  caseId={caseData.id}
                  hearing={hearing}
                  past
                  canEdit={canEdit}
                  onEdit={(item) => setDialog({ mode: 'edit', hearing: item })}
                  onOutcome={(item) => setDialog({ mode: 'outcome', hearing: item })}
                />
              ))
            )}
          </Stack>
        </>
      )}

      {dialog && <HearingModal caseId={caseData.id} dialog={dialog} today={today} onClose={() => setDialog(null)} />}
    </Stack>
  );
}
