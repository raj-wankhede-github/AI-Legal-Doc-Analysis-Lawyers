import { Anchor, Box, Stack, Text, UnstyledButton } from '@mantine/core';
import { useTranslation } from 'react-i18next';
import { Link } from 'react-router';
import type { CalendarHearing } from '../../api/hearings';
import { casePath } from '../cases/caseUtils';
import { formatAgendaDay, formatHearingTime, weekdayNames } from './hearingUtils';

/** Hearings shown in one day cell before *+N more*. */
export const CELL_LIMIT = 3;

export interface CalendarMonthProps {
  /** Weeks of `YYYY-MM-DD` days ({@link monthGrid}). */
  weeks: string[][];
  /** First day of the shown month. */
  month: string;
  today: string;
  firstDay: 0 | 1;
  byDay: ReadonlyMap<string, CalendarHearing[]>;
  /** Scrolls the agenda to a day (the cell's *+N more*). */
  onShowDay: (day: string) => void;
}

/**
 * The month grid of the calendar (wider screens): a table with one cell per day, each listing the
 * day's hearings as links to their case's diary. Days of the neighbouring months are dimmed.
 */
export function CalendarMonth({ weeks, month, today, firstDay, byDay, onShowDay }: CalendarMonthProps) {
  const { t, i18n } = useTranslation('cases');
  const language = i18n.resolvedLanguage;
  const names = weekdayNames(language, firstDay);
  const monthPrefix = month.slice(0, 7);
  return (
    <Box
      component="table"
      aria-label={t('calendar.month_table')}
      style={{ width: '100%', borderCollapse: 'collapse', tableLayout: 'fixed' }}
      data-testid="calendar-month"
    >
      <thead>
        <tr>
          {names.map((name) => (
            <Box
              component="th"
              key={name}
              scope="col"
              p={6}
              style={{ textAlign: 'left', fontSize: 'var(--mantine-font-size-sm)', fontWeight: 600 }}
            >
              {name}
            </Box>
          ))}
        </tr>
      </thead>
      <tbody>
        {weeks.map((week) => (
          <tr key={week[0]}>
            {week.map((day) => {
              const inMonth = day.startsWith(monthPrefix);
              const items = byDay.get(day) ?? [];
              const isToday = day === today;
              const label = formatAgendaDay(day, language);
              return (
                <Box
                  component="td"
                  key={day}
                  p={6}
                  aria-label={items.length > 0 ? t('calendar.day_with_hearings', { day: label, count: items.length }) : label}
                  aria-current={isToday ? 'date' : undefined}
                  style={{
                    verticalAlign: 'top',
                    height: 104,
                    border: '1px solid var(--mantine-color-default-border)',
                    background: isToday ? 'var(--mantine-color-blue-light)' : undefined,
                  }}
                  data-testid={`calendar-day-${day}`}
                >
                  <Stack gap={4}>
                    <Text size="sm" fw={isToday ? 700 : 500} c={inMonth ? undefined : 'dimmed'} aria-hidden="true">
                      {Number(day.slice(8))}
                    </Text>
                    {items.slice(0, CELL_LIMIT).map((item) => (
                      <Anchor
                        key={item.id}
                        component={Link}
                        to={casePath(item.case.id, 'hearings')}
                        size="xs"
                        lineClamp={2}
                        title={item.case.title}
                        style={{ overflowWrap: 'anywhere' }}
                      >
                        {item.hearing_time ? `${formatHearingTime(item.hearing_time, language)} ` : ''}
                        {item.case.title}
                      </Anchor>
                    ))}
                    {items.length > CELL_LIMIT && (
                      <UnstyledButton
                        onClick={() => onShowDay(day)}
                        style={{ fontSize: 'var(--mantine-font-size-xs)', textDecoration: 'underline' }}
                      >
                        {t('calendar.more', { count: items.length - CELL_LIMIT })}
                      </UnstyledButton>
                    )}
                  </Stack>
                </Box>
              );
            })}
          </tr>
        ))}
      </tbody>
    </Box>
  );
}
