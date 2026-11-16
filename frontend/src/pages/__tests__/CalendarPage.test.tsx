import { screen, waitFor, within } from '@testing-library/react';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import type { CalendarHearing, CalendarResponse } from '../../api/hearings';
import i18n from '../../i18n';
import { installFetchMock, jsonResponse, type FetchMock } from '../../test/fetchMock';
import { makeIndiaMe, makeMe, makeMeta } from '../../test/fixtures';
import { LocationDisplay, renderWithProviders } from '../../test/utils';
import CalendarPage from '../CalendarPage';

function item(id: string, day: string, time: string | null, title: string, extra: Partial<CalendarHearing> = {}): CalendarHearing {
  return {
    id,
    hearing_date: day,
    hearing_time: time,
    purpose: null,
    outcome: null,
    case: {
      id: `case-${id}`,
      title,
      reference_no: 'DA/2026/0129',
      status: 'open',
      court_name: 'Court of Sessions, Pune',
      court_case_number: 'Bail Application 1187/2026',
      court_hall: '12',
    },
    ...extra,
  };
}

const NOVEMBER: CalendarHearing[] = [
  item('h1', '2026-11-17', '11:30', 'State v. Amit Pawar – regular bail', { purpose: 'Arguments on bail' }),
  item('h2', '2026-11-17', null, 'Joshi v. Namuna Motors'),
  item('h3', '2026-11-30', '10:00', 'Mulshi Valley v. Kulkarni'),
];

function setup(items: CalendarHearing[] = NOVEMBER): FetchMock {
  return installFetchMock()
    .on('GET', '/api/meta', makeMeta())
    .on('GET', '/api/hearings', (request) => {
      const from = request.url.searchParams.get('date_from') ?? '';
      const to = request.url.searchParams.get('date_to') ?? '';
      const body: CalendarResponse = {
        items: items.filter((entry) => entry.hearing_date >= from && entry.hearing_date <= to),
        today: '2026-11-16',
        date_from: from,
        date_to: to,
      };
      return jsonResponse(body);
    });
}

function render(route = '/calendar?month=2026-11', me = makeIndiaMe({ locale: 'en' })) {
  return renderWithProviders(
    <>
      <CalendarPage />
      <LocationDisplay />
    </>,
    { route, path: '/calendar', me, routes: [{ path: '/', element: <div>DASHBOARD</div> }] },
  );
}

beforeEach(async () => {
  await i18n.changeLanguage('en');
  Object.defineProperty(URL, 'createObjectURL', { configurable: true, writable: true, value: vi.fn(() => 'blob:mock') });
  Object.defineProperty(URL, 'revokeObjectURL', { configurable: true, writable: true, value: vi.fn() });
});

describe('CalendarPage', () => {
  it('asks for the whole weeks of the month and shows each day with its hearings', async () => {
    const api = setup();
    render();
    expect(await screen.findByRole('heading', { level: 2, name: 'November 2026' })).toBeInTheDocument();
    await waitFor(() => expect(api.callsTo('GET', '/api/hearings')).toHaveLength(1));
    const query = api.callsTo('GET', '/api/hearings')[0]!.url.searchParams;
    expect([query.get('date_from'), query.get('date_to')]).toEqual(['2026-10-26', '2026-12-06']); // Monday weeks

    const day = await screen.findByTestId('calendar-day-2026-11-17');
    expect(day).toHaveAccessibleName('Tuesday 17 November, hearings: 2');
    const links = within(day).getAllByRole('link');
    // In the server's order (the mock keeps the list's order).
    expect(links.map((link) => link.textContent)).toEqual([
      '11:30 State v. Amit Pawar – regular bail',
      'Joshi v. Namuna Motors',
    ]);
    expect(links[0]).toHaveAttribute('href', '/cases/case-h1/hearings');
    expect(screen.getByTestId('calendar-day-2026-11-16')).toHaveAttribute('aria-current', 'date');
  });

  it('lists the month by day below the grid, with time, case, purpose and court', async () => {
    setup();
    render();
    const agenda = await screen.findByRole('region', { name: 'Hearings in November 2026' });
    const items = within(agenda).getAllByTestId('agenda-item');
    expect(items).toHaveLength(3);
    expect(within(agenda).getByRole('heading', { level: 3, name: 'Tuesday 17 November' })).toBeInTheDocument();
    expect(items[0]).toHaveTextContent('11:30');
    expect(items[0]).toHaveTextContent('Arguments on bail');
    expect(items[0]).toHaveTextContent('Bail Application 1187/2026');
    expect(items[0]).toHaveTextContent('Court of Sessions, Pune · Court hall 12');
    expect(items[1]).toHaveTextContent('Time not set');
  });

  it('pages to the next month and back through the URL', async () => {
    const api = setup();
    const { user } = render();
    await screen.findByRole('heading', { level: 2, name: 'November 2026' });
    await user.click(screen.getByRole('button', { name: 'Next month' }));
    expect(await screen.findByRole('heading', { level: 2, name: 'December 2026' })).toBeInTheDocument();
    expect(screen.getByTestId('location')).toHaveTextContent('/calendar?month=2026-12');
    expect(await screen.findByText('No hearings in your cases this month.')).toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: 'This month' }));
    expect(await screen.findByRole('heading', { level: 2, name: 'November 2026' })).toBeInTheDocument();
    expect(api.callsTo('GET', '/api/hearings').length).toBeGreaterThanOrEqual(2);
  });

  it('starts weeks on Sunday in Hindi and Marathi', async () => {
    const api = setup();
    render('/calendar?month=2026-11', makeIndiaMe({ locale: 'mr' }));
    // The interface switches to the user's language once signed in; the grid then asks again.
    await waitFor(() =>
      expect(api.callsTo('GET', '/api/hearings').at(-1)?.url.searchParams.get('date_from')).toBe('2026-11-01'),
    );
    expect(api.callsTo('GET', '/api/hearings').at(-1)?.url.searchParams.get('date_to')).toBe('2026-12-05');
  });

  it('downloads every upcoming hearing as one calendar file', async () => {
    const api = setup().on(
      'GET',
      '/api/hearings/upcoming.ics',
      () =>
        new Response('BEGIN:VCALENDAR\r\nEND:VCALENDAR\r\n', {
          status: 200,
          headers: { 'Content-Type': 'text/calendar', 'Content-Disposition': 'attachment; filename="verdictum-hearings.ics"' },
        }),
    );
    const { user } = render();
    await user.click(await screen.findByRole('button', { name: 'Add upcoming hearings to my calendar' }));
    await waitFor(() => expect(api.callsTo('GET', '/api/hearings/upcoming.ics')).toHaveLength(1));
    expect(URL.createObjectURL).toHaveBeenCalled();
  });

  it('sends a Hungarian firm, which has no hearing diary, to the dashboard', async () => {
    const api = setup();
    render('/calendar', makeMe());
    expect(await screen.findByText('DASHBOARD')).toBeInTheDocument();
    expect(api.callsTo('GET', '/api/hearings')).toHaveLength(0);
  });
});
