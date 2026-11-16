import { ActionIcon, Anchor, Box, Button, Card, Group, Paper, Stack, Text, Title, Tooltip } from '@mantine/core';
import { IconCalendarDown, IconCalendarPlus, IconChevronLeft, IconChevronRight } from '@tabler/icons-react';
import { useMemo } from 'react';
import { useTranslation } from 'react-i18next';
import { Link, Navigate, useSearchParams } from 'react-router';
import { useFirm } from '../api/auth';
import { downloadUpcomingIcs, hasHearingDiary, useCalendar, type CalendarHearing } from '../api/hearings';
import { EmptyState } from '../components/EmptyState';
import { ErrorAlert } from '../components/ErrorAlert';
import { LoadingState } from '../components/LoadingState';
import { useNotifyError } from '../components/notify';
import { PageHeader } from '../components/PageHeader';
import { DEFAULT_LANGUAGE, isLocale } from '../i18n';
import { formatIsoMonth } from '../features/admin/adminUtils';
import { casePath } from '../features/cases/caseUtils';
import { CalendarFeedCard } from '../features/hearings/CalendarFeedCard';
import { CalendarMonth } from '../features/hearings/CalendarMonth';
import {
  addMonths,
  browserToday,
  courtLine,
  FIRST_DAY_OF_WEEK,
  formatAgendaDay,
  formatHearingTime,
  monthGrid,
  monthStart,
  parseMonthParam,
} from '../features/hearings/hearingUtils';

function agendaId(day: string): string {
  return `agenda-${day}`;
}

function AgendaItem({ item }: { item: CalendarHearing }) {
  const { t, i18n } = useTranslation('cases');
  const place = courtLine(item.case, (hall) => t('court.hall_value', { hall }));
  return (
    <Paper withBorder p="sm" radius="md" data-testid="agenda-item">
      <Group gap="md" align="flex-start" wrap="nowrap">
        <Text fw={600} size="sm" w={72} style={{ flexShrink: 0 }}>
          {formatHearingTime(item.hearing_time, i18n.resolvedLanguage) || t('hearings.no_time')}
        </Text>
        <Stack gap={2} style={{ minWidth: 0 }}>
          <Anchor component={Link} to={casePath(item.case.id, 'hearings')} fw={600} size="sm" style={{ overflowWrap: 'anywhere' }}>
            {item.case.title}
          </Anchor>
          {(item.case.court_case_number || item.case.reference_no) && (
            <Text size="xs" c="dimmed">
              {item.case.court_case_number || item.case.reference_no}
            </Text>
          )}
          {item.purpose && <Text size="sm">{item.purpose}</Text>}
          {place && (
            <Text size="xs" c="dimmed">
              {place}
            </Text>
          )}
        </Stack>
      </Group>
    </Paper>
  );
}

/**
 * `/calendar` — the hearings of the cases in the user's own calendar by month (India profile; FU-50:
 * the cases they added on a case's Hearings tab, and those whose hearing they added). Wider screens
 * show a month grid; every screen lists the month's hearings by day below it. While the calendar
 * holds no case at all, the agenda says how to add one. *Download upcoming hearings for my calendar
 * app* downloads one `.ics` file for Google Calendar, Outlook or a phone, and *Subscribe in your
 * calendar app* makes the private link a calendar follows by itself ({@link CalendarFeedCard}). The
 * shown month is in the URL (`?month=2026-11`), so the browser's back button and a shared link keep it.
 */
export default function CalendarPage() {
  const { t, i18n } = useTranslation('cases');
  const firm = useFirm();
  const notifyError = useNotifyError();
  const [params, setParams] = useSearchParams();
  const language = isLocale(i18n.resolvedLanguage) ? i18n.resolvedLanguage : DEFAULT_LANGUAGE;
  const firstDay = FIRST_DAY_OF_WEEK[language];
  const month = parseMonthParam(params.get('month')) ?? monthStart(browserToday());
  const weeks = useMemo(() => monthGrid(month, firstDay), [month, firstDay]);
  const from = weeks[0]?.[0] ?? month;
  const to = weeks[weeks.length - 1]?.[6] ?? month;
  const enabled = hasHearingDiary(firm);
  const query = useCalendar(from, to, { enabled });

  const byDay = useMemo(() => {
    const map = new Map<string, CalendarHearing[]>();
    for (const item of query.data?.items ?? []) {
      const list = map.get(item.hearing_date) ?? [];
      list.push(item);
      map.set(item.hearing_date, list);
    }
    return map;
  }, [query.data]);

  if (firm && !enabled) return <Navigate to="/" replace />;

  const today = query.data?.today ?? browserToday();
  const go = (target: string): void => {
    setParams((current) => {
      const next = new URLSearchParams(current);
      next.set('month', target.slice(0, 7));
      return next;
    });
  };
  const monthLabel = formatIsoMonth(month, language);
  const monthDays = [...byDay.keys()].filter((day) => day.startsWith(month.slice(0, 7))).sort();
  const showDay = (day: string): void => {
    document.getElementById(agendaId(day))?.scrollIntoView({ behavior: 'smooth', block: 'start' });
  };

  return (
    <>
      <PageHeader
        title={t('calendar.title')}
        description={t('calendar.description')}
        actions={
          <Button
            variant="light"
            leftSection={<IconCalendarDown size={16} aria-hidden="true" />}
            onClick={() => void downloadUpcomingIcs().catch((error: unknown) => notifyError(error))}
          >
            {t('calendar.download_upcoming')}
          </Button>
        }
      />
      <Stack gap="lg">
        <Card>
          <Stack gap="md">
            <Group justify="space-between" wrap="wrap" gap="sm">
              <Group gap="xs">
                <Tooltip label={t('calendar.previous_month')}>
                  <ActionIcon variant="default" size="lg" aria-label={t('calendar.previous_month')} onClick={() => go(addMonths(month, -1))}>
                    <IconChevronLeft size={18} aria-hidden="true" />
                  </ActionIcon>
                </Tooltip>
                <Tooltip label={t('calendar.next_month')}>
                  <ActionIcon variant="default" size="lg" aria-label={t('calendar.next_month')} onClick={() => go(addMonths(month, 1))}>
                    <IconChevronRight size={18} aria-hidden="true" />
                  </ActionIcon>
                </Tooltip>
                <Button variant="default" onClick={() => go(monthStart(today))}>
                  {t('calendar.this_month')}
                </Button>
              </Group>
              <Title order={2} size="h3" aria-live="polite" data-testid="calendar-month-label">
                {monthLabel}
              </Title>
            </Group>
            {query.isError ? (
              <ErrorAlert error={query.error} onRetry={() => void query.refetch()} />
            ) : !query.data ? (
              <LoadingState />
            ) : (
              <Box visibleFrom="sm">
                <CalendarMonth weeks={weeks} month={month} today={today} firstDay={firstDay} byDay={byDay} onShowDay={showDay} />
              </Box>
            )}
          </Stack>
        </Card>

        {query.data && (
          <Stack gap="md" component="section" aria-labelledby="calendar-agenda">
            <Title order={2} size="h4" id="calendar-agenda">
              {t('calendar.agenda', { month: monthLabel })}
            </Title>
            {query.data.calendar_cases === 0 ? (
              <EmptyState
                title={t('calendar.no_cases_title')}
                description={t('calendar.no_cases_text')}
                icon={<IconCalendarPlus size={36} aria-hidden="true" />}
                action={
                  <Button component={Link} to="/cases" variant="light">
                    {t('calendar.open_cases')}
                  </Button>
                }
              />
            ) : monthDays.length === 0 ? (
              <Text c="dimmed" data-testid="calendar-empty">
                {t('calendar.empty')}
              </Text>
            ) : (
              monthDays.map((day) => (
                <Stack key={day} gap="xs" id={agendaId(day)} style={{ scrollMarginTop: 80 }}>
                  <Title order={3} size="h5" c={day === today ? 'blue' : undefined}>
                    {formatAgendaDay(day, language)}
                    {day === today ? ` · ${t('calendar.today')}` : ''}
                  </Title>
                  {(byDay.get(day) ?? []).map((item) => (
                    <AgendaItem key={item.id} item={item} />
                  ))}
                </Stack>
              ))
            )}
          </Stack>
        )}

        {enabled && <CalendarFeedCard />}
      </Stack>
    </>
  );
}
