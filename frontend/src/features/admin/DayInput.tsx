import { DatePickerInput, type DayOfWeek } from '@mantine/dates';
import { IconCalendar } from '@tabler/icons-react';
import { useId } from 'react';
import { useTranslation } from 'react-i18next';
import type { Locale } from '../../api/types';
import { DEFAULT_LANGUAGE, isLocale } from '../../i18n';
import { formatIsoDay, formatIsoMonth, isIsoDate } from './adminUtils';

/** Monday in English (en-GB) and Hungarian, Sunday in Hindi and Marathi (Indian calendars). */
const FIRST_DAY_OF_WEEK: Record<Locale, DayOfWeek> = { en: 1, hu: 1, hi: 0, mr: 0 };

export interface DayInputProps {
  label: string;
  /** The chosen day as `YYYY-MM-DD` (a UTC day), or empty. */
  value: string | null | undefined;
  /** Called with `YYYY-MM-DD`, or `''` when the field is cleared. */
  onChange: (value: string) => void;
  /** `true` marks the field; a text is also shown below it. */
  error?: boolean | string;
  /** Offers a clear button while a day is chosen. */
  clearable?: boolean;
  w?: number | string;
  /** Earliest and latest selectable day (`YYYY-MM-DD`; default 2000-01-01 to 2999-12-31). */
  minDate?: string;
  maxDate?: string;
  disabled?: boolean;
  withAsterisk?: boolean;
}

/**
 * A calendar day field that writes the day like the rest of the page in the UI language
 * (`2026. okt. 27.`, `27 Oct 2026`, `27 अक्टू॰ 2026`; {@link formatIsoDay}), whatever the
 * browser's own language: the browser's `<input type="date">` shows its own locale's format
 * (`mm/dd/yyyy` in an English Chrome), not the app's. The calendar's month and weekday names,
 * first day of the week and button names follow the UI language too, and so does the month header
 * (`October 2026`, `2026. október`; {@link formatIsoMonth}). Days from 2000 to 2999 by default, as
 * the audit and usage filters accept; the hearing diary allows days from 1950 (`minDate`).
 */
export function DayInput({
  label,
  value,
  onChange,
  error,
  clearable = false,
  w = 170,
  minDate = '2000-01-01',
  maxDate = '2999-12-31',
  disabled = false,
  withAsterisk = false,
}: DayInputProps) {
  const { t, i18n } = useTranslation();
  const language: Locale = isLocale(i18n.resolvedLanguage) ? i18n.resolvedLanguage : DEFAULT_LANGUAGE;
  const day = isIsoDate(value, Number(minDate.slice(0, 4))) ? value : null;
  // One id for the field and the popover: its calendar dialog is then named by the field
  // (aria-labelledby), which otherwise pointed at an id no element had (axe aria-dialog-name).
  const id = useId();
  return (
    <DatePickerInput
      id={id}
      label={label}
      value={day}
      onChange={(next) => onChange(next ?? '')}
      valueFormatter={({ date }) => (typeof date === 'string' ? formatIsoDay(date, language) : '')}
      locale={language}
      firstDayOfWeek={FIRST_DAY_OF_WEEK[language]}
      getDayAriaLabel={(date) => formatIsoDay(date, language)}
      // Mantine's header is dayjs `MMMM YYYY` with CSS `text-transform: capitalize`, which writes
      // "Október 2026" in Hungarian. Intl gives each language's own order and case ("2026. október").
      monthLabelFormat={(date) => formatIsoMonth(date, language)}
      styles={{ calendarHeaderLevel: { textTransform: 'none' } }}
      // Mantine draws weekend days in red-6 and other months' days half-transparent, both below
      // 4.5:1 contrast: weekends stay plain and only the shown month's days are listed.
      weekendDays={[]}
      hideOutsideDates
      ariaLabels={{
        previousMonth: t('date_picker.previous_month'),
        nextMonth: t('date_picker.next_month'),
        previousYear: t('date_picker.previous_year'),
        nextYear: t('date_picker.next_year'),
        previousDecade: t('date_picker.previous_decade'),
        nextDecade: t('date_picker.next_decade'),
      }}
      clearable={clearable}
      clearButtonProps={{ 'aria-label': t('date_picker.clear') }}
      minDate={minDate}
      maxDate={maxDate}
      disabled={disabled}
      withAsterisk={withAsterisk}
      leftSection={<IconCalendar size={16} aria-hidden="true" />}
      leftSectionPointerEvents="none"
      error={error}
      w={w}
      popoverProps={{ id, withinPortal: true }}
    />
  );
}
