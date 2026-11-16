/**
 * Test helper for the calendar day fields (`DayInput`, a Mantine `DatePickerInput`).
 *
 * ```ts
 * await pickDay(user, screen.getByLabelText('Ettől a naptól'), '2026-10-01');
 * ```
 */
import { screen, within } from '@testing-library/react';
import type { UserEvent } from '@testing-library/user-event';
import dayjs from 'dayjs';
import { formatIsoDay, formatIsoMonth } from '../features/admin/adminUtils';

const MAX_PAGES = 60;

/** Names of the paging buttons (`common:date_picker.*`) per UI language. */
const PAGING_BUTTONS: Record<string, { previousMonth: string; nextMonth: string; previousYear: string; nextYear: string }> = {
  hu: { previousMonth: 'Előző hónap', nextMonth: 'Következő hónap', previousYear: 'Előző év', nextYear: 'Következő év' },
  en: { previousMonth: 'Previous month', nextMonth: 'Next month', previousYear: 'Previous year', nextYear: 'Next year' },
};

function headerLevel(dropdown: HTMLElement): HTMLElement {
  const header = dropdown.querySelector<HTMLElement>('.mantine-DatePickerInput-calendarHeaderLevel');
  if (!header) throw new Error('Calendar header not found');
  return header;
}

/** The month the open calendar shows, as `YYYY-MM` (from its header, e.g. `2026. október`). */
function shownMonth(dropdown: HTMLElement, language: string): string {
  const header = headerLevel(dropdown).textContent ?? '';
  const year = /\d{4}/.exec(header)?.[0];
  const month = Array.from({ length: 12 }, (_, index) => index).find(
    (index) => formatIsoMonth(`${year}-${String(index + 1).padStart(2, '0')}-01`, language) === header,
  );
  if (!year || month === undefined) throw new Error(`Unreadable calendar header: "${header}"`);
  return `${year}-${String(month + 1).padStart(2, '0')}`;
}

/**
 * Opens the calendar of `field` (the day field's button, found by its label; also inside a modal), goes to the month of
 * `iso` (`YYYY-MM-DD`; through the year level for another year) and clicks that day. `language` is
 * the UI language of the test (Hungarian by default, see setup.ts): it names the buttons.
 */
export async function pickDay(user: UserEvent, field: HTMLElement, iso: string, language = 'hu'): Promise<void> {
  await user.click(field);
  // Inside a modal (the hearing dialog) the calendar is the newest of two dialogs: it opens on top.
  const dialogs = await screen.findAllByRole('dialog');
  const dropdown = dialogs[dialogs.length - 1]!;
  const target = iso.slice(0, 7);
  const buttons = PAGING_BUTTONS[language] ?? PAGING_BUTTONS.en!;
  if (shownMonth(dropdown, language).slice(0, 4) !== iso.slice(0, 4)) {
    // Another year: up to the year level (months of a year), page by year, pick the month.
    await user.click(headerLevel(dropdown));
    for (let page = 0; page < MAX_PAGES && headerLevel(dropdown).textContent !== iso.slice(0, 4); page += 1) {
      const name = (headerLevel(dropdown).textContent ?? '') > iso.slice(0, 4) ? buttons.previousYear : buttons.nextYear;
      await user.click(within(dropdown).getByRole('button', { name }));
    }
    await user.click(within(dropdown).getByRole('button', { name: dayjs(iso).locale(language).format('MMM') }));
  }
  for (let page = 0; page < MAX_PAGES && shownMonth(dropdown, language) !== target; page += 1) {
    const name = shownMonth(dropdown, language) > target ? buttons.previousMonth : buttons.nextMonth;
    await user.click(within(dropdown).getByRole('button', { name }));
  }
  const days = within(dropdown).getAllByRole('button', { name: formatIsoDay(iso, language) });
  const day = days.find((button) => !button.hasAttribute('data-outside')) ?? days[0]!;
  await user.click(day);
}
