import { screen, waitFor, within } from '@testing-library/react';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import type { CalendarHearing, CalendarResponse, HearingFeedStatus } from '../../api/hearings';
import i18n from '../../i18n';
import { emptyResponse, installFetchMock, jsonResponse, type FetchMock } from '../../test/fetchMock';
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

const NO_FEED: HearingFeedStatus = { active: false, created_at: null, last_used_at: null };
const FEED_URL = 'http://localhost:5173/api/calendar/k3Y_secret-token-of-forty-three-characters0.ics';

function setup(items: CalendarHearing[] = NOVEMBER, calendarCases = 3): FetchMock {
  return installFetchMock()
    .on('GET', '/api/meta', makeMeta())
    .on('GET', '/api/hearings/feed', NO_FEED)
    .on('GET', '/api/hearings', (request) => {
      const from = request.url.searchParams.get('date_from') ?? '';
      const to = request.url.searchParams.get('date_to') ?? '';
      const body: CalendarResponse = {
        items: items.filter((entry) => entry.hearing_date >= from && entry.hearing_date <= to),
        today: '2026-11-16',
        date_from: from,
        date_to: to,
        calendar_cases: calendarCases,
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
    expect(await screen.findByText('No hearings of the cases in your calendar this month.')).toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: 'This month' }));
    expect(await screen.findByRole('heading', { level: 2, name: 'November 2026' })).toBeInTheDocument();
    expect(api.callsTo('GET', '/api/hearings').length).toBeGreaterThanOrEqual(2);
  });

  it('says how to add a case while the own calendar holds none (FU-50)', async () => {
    setup([], 0);
    render();
    expect(await screen.findByText('Your calendar is empty')).toBeInTheDocument();
    expect(screen.getByText(/Open a case, go to its Hearings tab and choose Add to my calendar/)).toBeInTheDocument();
    expect(screen.getByRole('link', { name: 'Open cases' })).toHaveAttribute('href', '/cases');
    expect(screen.queryByTestId('calendar-empty')).not.toBeInTheDocument();
    expect(screen.getByText('The hearings of the cases you added to your calendar, by month.')).toBeInTheDocument();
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
    await user.click(await screen.findByRole('button', { name: 'Download upcoming hearings for my calendar app' }));
    await waitFor(() => expect(api.callsTo('GET', '/api/hearings/upcoming.ics')).toHaveLength(1));
    expect(URL.createObjectURL).toHaveBeenCalled();
  });

  it('sends a Hungarian firm, which has no hearing diary, to the dashboard', async () => {
    const api = setup();
    render('/calendar', makeMe());
    expect(await screen.findByText('DASHBOARD')).toBeInTheDocument();
    expect(api.callsTo('GET', '/api/hearings')).toHaveLength(0);
    expect(api.callsTo('GET', '/api/hearings/feed')).toHaveLength(0);
  });
});

describe('CalendarPage — subscription link (FU-48)', () => {
  it('makes a link, shows it once with its warning and forgets it when done', async () => {
    const api = setup();
    api.on('POST', '/api/hearings/feed', () => {
      api.on('GET', '/api/hearings/feed', { active: true, created_at: '2026-11-16T09:00:00Z', last_used_at: null });
      return jsonResponse({ url: FEED_URL, created_at: '2026-11-16T09:00:00Z' }, { status: 201 });
    });
    const { user, queryClient } = render();
    const card = await screen.findByRole('region', { name: 'Subscribe in your calendar app' });
    await user.click(await within(card).findByRole('button', { name: 'Create subscription link' }));
    await waitFor(() => expect(api.callsTo('POST', '/api/hearings/feed')).toHaveLength(1));
    const shown = await within(card).findByTestId('calendar-feed-new-link');
    expect(shown).toHaveTextContent('Your subscription link (shown only now)');
    expect(shown).toHaveTextContent('Anyone who has this link sees the case titles');
    expect(within(shown).getByLabelText('Subscription link')).toHaveValue(FEED_URL);
    await user.click(within(shown).getByRole('button', { name: 'Copy link' }));
    await expect(navigator.clipboard.readText()).resolves.toBe(FEED_URL);
    expect(await within(card).findByTestId('calendar-feed-active')).toHaveTextContent('No calendar has fetched it yet.');

    await user.click(within(shown).getByRole('button', { name: 'Done' }));
    expect(within(card).queryByTestId('calendar-feed-new-link')).not.toBeInTheDocument();
    expect(screen.queryByDisplayValue(FEED_URL)).not.toBeInTheDocument();
    // The secret link lingers in no query or mutation cache.
    await waitFor(() => {
      const cached = JSON.stringify([
        queryClient.getQueryCache().getAll().map((query) => query.state.data),
        queryClient.getMutationCache().getAll().map((mutation) => mutation.state.data),
      ]);
      expect(cached).not.toContain('secret-token');
    });
  });

  it('replaces and revokes the link, each after a confirmation', async () => {
    const api = setup();
    api.on('GET', '/api/hearings/feed', {
      active: true,
      created_at: '2026-11-10T09:00:00Z',
      last_used_at: '2026-11-16T06:00:00Z',
    });
    api.on('POST', '/api/hearings/feed', () => jsonResponse({ url: FEED_URL, created_at: '2026-11-16T09:00:00Z' }, { status: 201 }));
    api.on('DELETE', '/api/hearings/feed', () => {
      api.on('GET', '/api/hearings/feed', NO_FEED);
      return emptyResponse(204);
    });
    const { user } = render();
    const card = await screen.findByRole('region', { name: 'Subscribe in your calendar app' });
    expect(await within(card).findByTestId('calendar-feed-active')).toHaveTextContent('A calendar last fetched it on');

    await user.click(within(card).getByRole('button', { name: 'Replace link' }));
    let dialog = await screen.findByRole('dialog', { name: 'Replace the subscription link?' });
    expect(dialog).toHaveTextContent('The current link stops working at once.');
    expect(api.callsTo('POST', '/api/hearings/feed')).toHaveLength(0);
    await user.click(within(dialog).getByRole('button', { name: 'Replace link' }));
    await waitFor(() => expect(api.callsTo('POST', '/api/hearings/feed')).toHaveLength(1));
    expect(await within(card).findByLabelText('Subscription link')).toHaveValue(FEED_URL);

    await user.click(within(card).getByRole('button', { name: 'Revoke link' }));
    dialog = await screen.findByRole('dialog', { name: 'Revoke the subscription link?' });
    await user.click(within(dialog).getByRole('button', { name: 'Revoke link' }));
    await waitFor(() => expect(api.callsTo('DELETE', '/api/hearings/feed')).toHaveLength(1));
    expect(await screen.findByText('The subscription link was revoked.')).toBeInTheDocument();
    expect(within(card).queryByTestId('calendar-feed-new-link')).not.toBeInTheDocument();
    expect(await within(card).findByRole('button', { name: 'Create subscription link' })).toBeInTheDocument();
  });
});
