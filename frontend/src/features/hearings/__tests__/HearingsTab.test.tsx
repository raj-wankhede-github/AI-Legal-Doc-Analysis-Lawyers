import { screen, waitFor, within } from '@testing-library/react';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import type { CaseDetail } from '../../../api/cases';
import type { Hearing, HearingList } from '../../../api/hearings';
import i18n from '../../../i18n';
import { pickDay } from '../../../test/dates';
import { emptyResponse, installFetchMock, jsonResponse, type FetchMock } from '../../../test/fetchMock';
import { makeIndiaMe, makeMeta } from '../../../test/fixtures';
import { enterText, renderWithProviders } from '../../../test/utils';
import { CASE_ID, LAWYER, makeCaseDetail } from '../../cases/__tests__/caseFixtures';
import { HearingsTab } from '../HearingsTab';

const BASE = `/api/cases/${CASE_ID}/hearings`;
const TODAY = '2026-11-16';

function hearing(id: string, day: string, overrides: Partial<Hearing> = {}): Hearing {
  return {
    id,
    case_id: CASE_ID,
    hearing_date: day,
    hearing_time: null,
    purpose: null,
    outcome: null,
    created_by: LAWYER,
    created_at: '2026-11-01T05:00:00Z',
    updated_at: '2026-11-01T05:00:00Z',
    ...overrides,
  };
}

const NEXT = hearing('h-next', '2026-11-20', { hearing_time: '11:30', purpose: 'Arguments on bail' });
const LATER = hearing('h-later', '2026-12-01');
const HELD = hearing('h-held', '2026-11-10', { hearing_time: '14:30', purpose: 'Say of the prosecution' });
const DONE = hearing('h-done', '2026-10-05', { purpose: 'Admission', outcome: 'Complaint admitted.' });

function list(items: Hearing[], nextId: string | null = NEXT.id, inMyCalendar = false): HearingList {
  return { items, today: TODAY, next_hearing_id: nextId, in_my_calendar: inMyCalendar };
}

function indiaCase(overrides: Partial<CaseDetail> = {}): CaseDetail {
  return makeCaseDetail({
    title: 'State v. Amit Pawar – regular bail',
    content_language: 'en',
    court_name: 'Court of Sessions, Pune',
    court_hall: '12',
    judge_name: 'Additional Sessions Judge, Court No. 12',
    my_role: 'editor',
    ...overrides,
  });
}

function setup(
  items: Hearing[] = [NEXT, LATER, HELD, DONE],
  nextId: string | null = NEXT.id,
  inMyCalendar = false,
): FetchMock {
  return installFetchMock()
    .on('GET', '/api/meta', makeMeta())
    .on('GET', BASE, () => jsonResponse(list(items, nextId, inMyCalendar)));
}

function render(caseData: CaseDetail = indiaCase()) {
  return renderWithProviders(<HearingsTab caseData={caseData} />, { me: makeIndiaMe({ locale: 'en' }) });
}

beforeEach(async () => {
  await i18n.changeLanguage('en');
  Object.defineProperty(URL, 'createObjectURL', { configurable: true, writable: true, value: vi.fn(() => 'blob:mock') });
  Object.defineProperty(URL, 'revokeObjectURL', { configurable: true, writable: true, value: vi.fn() });
});

describe('HearingsTab', () => {
  it('shows the next hearing with its court, then the upcoming and the past hearings', async () => {
    setup();
    render();
    const next = await screen.findByTestId('next-hearing');
    expect(within(next).getByRole('heading', { level: 3 })).toHaveTextContent('Fri, 20 Nov 2026, 11:30');
    expect(next).toHaveTextContent('Arguments on bail');
    expect(next).toHaveTextContent('Court of Sessions, Pune · Court hall 12');
    expect(next).toHaveTextContent('Additional Sessions Judge, Court No. 12');

    const upcoming = within(screen.getByRole('region', { name: 'Upcoming' })).getAllByTestId('hearing-row');
    expect(upcoming.map((row) => row.textContent)).toEqual([
      expect.stringContaining('Fri, 20 Nov 2026'),
      expect.stringContaining('Tue, 1 Dec 2026'),
    ]);
    expect(upcoming[1]).toHaveTextContent('Time not set');
    const past = within(screen.getByRole('region', { name: 'Past' })).getAllByTestId('hearing-row');
    expect(past).toHaveLength(2);
    expect(past[0]).toHaveTextContent('No outcome recorded yet.');
    expect(within(past[0]!).getByRole('button', { name: 'Record outcome' })).toBeInTheDocument();
    expect(past[1]).toHaveTextContent('Outcome: Complaint admitted.');
    expect(within(past[1]!).queryByRole('button', { name: 'Record outcome' })).not.toBeInTheDocument();
  });

  it('lets a viewer read the diary and download a coming hearing for their calendar app, but change nothing', async () => {
    const api = setup().on('GET', `${BASE}/${NEXT.id}/calendar.ics`, () =>
      new Response('BEGIN:VCALENDAR\r\nEND:VCALENDAR\r\n', {
        status: 200,
        headers: { 'Content-Type': 'text/calendar', 'Content-Disposition': 'attachment; filename="hearing-2026-11-20.ics"' },
      }),
    );
    const { user } = render(indiaCase({ my_role: 'viewer' }));
    await screen.findByTestId('next-hearing');
    expect(screen.queryByRole('button', { name: 'Add hearing' })).not.toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'Record outcome' })).not.toBeInTheDocument();
    expect(screen.queryByRole('button', { name: /Edit the hearing/ })).not.toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: 'Download the hearing of Fri, 20 Nov 2026 for my calendar app' }));
    await waitFor(() => expect(api.callsTo('GET', `${BASE}/${NEXT.id}/calendar.ics`)).toHaveLength(1));
    expect(URL.createObjectURL).toHaveBeenCalled();
  });

  it('adds the case to the own calendar and removes it again (FU-50), for any member', async () => {
    let inCalendar = false;
    const api = installFetchMock()
      .on('GET', '/api/meta', makeMeta())
      .on('GET', BASE, () => jsonResponse(list([NEXT], NEXT.id, inCalendar)))
      .on('PUT', `/api/cases/${CASE_ID}/calendar`, () => {
        inCalendar = true;
        return emptyResponse(204);
      })
      .on('DELETE', `/api/cases/${CASE_ID}/calendar`, () => {
        inCalendar = false;
        return emptyResponse(204);
      });
    const { user } = render(indiaCase({ my_role: 'viewer' }));
    const control = await screen.findByTestId('my-calendar');
    expect(control).toHaveTextContent('Your calendar shows only the cases you add');
    expect(within(control).queryByTestId('my-calendar-badge')).not.toBeInTheDocument();
    await user.click(within(control).getByRole('button', { name: 'Add to my calendar' }));
    await waitFor(() => expect(api.callsTo('PUT', `/api/cases/${CASE_ID}/calendar`)).toHaveLength(1));
    expect(await screen.findByText('The case was added to your calendar.')).toBeInTheDocument();
    expect(await within(control).findByTestId('my-calendar-badge')).toHaveTextContent('In my calendar');
    expect(control).toHaveTextContent("This case's hearings are on your Calendar page");

    await user.click(within(control).getByRole('button', { name: 'Remove this case from my calendar' }));
    await waitFor(() => expect(api.callsTo('DELETE', `/api/cases/${CASE_ID}/calendar`)).toHaveLength(1));
    expect(await screen.findByText('The case was removed from your calendar.')).toBeInTheDocument();
    expect(await within(control).findByRole('button', { name: 'Add to my calendar' })).toBeInTheDocument();
  });

  it('shows the calendar control on an empty diary too', async () => {
    setup([], null, true);
    render(indiaCase({ my_role: 'viewer' }));
    expect(await screen.findByText('No hearings yet')).toBeInTheDocument();
    expect(screen.getByTestId('my-calendar-badge')).toHaveTextContent('In my calendar');
  });

  it('explains an empty diary and offers to add the first hearing', async () => {
    setup([], null);
    render();
    expect(await screen.findByText('No hearings yet')).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Add hearing' })).toBeInTheDocument();
  });

  it('adds a hearing with its day, time and purpose', async () => {
    const api = setup([], null).on('POST', BASE, (request) =>
      jsonResponse(hearing('h-new', '2026-11-27', { ...(request.body as object) }), { status: 201 }),
    );
    const { user } = render();
    await user.click(await screen.findByRole('button', { name: 'Add hearing' }));
    const dialog = await screen.findByRole('dialog', { name: 'Add hearing' });
    await user.click(within(dialog).getByRole('button', { name: 'Save' }));
    expect(within(dialog).getByText('Select an option from the list.')).toBeInTheDocument();
    expect(api.callsTo('POST', BASE)).toHaveLength(0);

    await pickDay(user, within(dialog).getByRole('button', { name: /Date/ }), '2026-11-27', 'en');
    await enterText(user, within(dialog).getByTestId('hearing-time'), '10:30');
    await enterText(user, within(dialog).getByTestId('hearing-purpose'), 'Evidence of the plaintiff');
    expect(within(dialog).queryByTestId('hearing-outcome')).not.toBeInTheDocument(); // a coming day has no outcome
    await user.click(within(dialog).getByRole('button', { name: 'Save' }));
    await waitFor(() => expect(api.callsTo('POST', BASE)).toHaveLength(1));
    expect(api.callsTo('POST', BASE)[0]?.body).toEqual({
      hearing_date: '2026-11-27',
      hearing_time: '10:30',
      purpose: 'Evidence of the plaintiff',
    });
    expect(await screen.findByText('The hearing was added.')).toBeInTheDocument();
  });

  it('records the outcome of a past hearing and adds the next date in one step', async () => {
    const api = setup()
      .on('PATCH', `${BASE}/${HELD.id}`, (request) => jsonResponse({ ...HELD, ...(request.body as object) }))
      .on('POST', BASE, (request) => jsonResponse(hearing('h-new', '2026-11-27', { ...(request.body as object) }), { status: 201 }));
    const { user } = render();
    const past = within(await screen.findByRole('region', { name: 'Past' })).getAllByTestId('hearing-row');
    await user.click(within(past[0]!).getByRole('button', { name: 'Record outcome' }));
    const dialog = await screen.findByRole('dialog', { name: 'Record outcome' });
    expect(within(dialog).getByTestId('outcome-hearing')).toHaveTextContent('Tue, 10 Nov 2026 · 14:30 · Say of the prosecution');
    await enterText(user, within(dialog).getByTestId('hearing-outcome'), 'Adjourned: the prosecution sought time.');
    await pickDay(user, within(dialog).getByRole('button', { name: /Date/ }), '2026-11-27', 'en');
    await enterText(user, within(dialog).getByTestId('next-purpose'), 'Arguments');
    await user.click(within(dialog).getByRole('button', { name: 'Save' }));
    await waitFor(() => expect(api.callsTo('POST', BASE)).toHaveLength(1));
    expect(api.callsTo('PATCH', `${BASE}/${HELD.id}`)[0]?.body).toEqual({
      outcome: 'Adjourned: the prosecution sought time.',
    });
    expect(api.callsTo('POST', BASE)[0]?.body).toEqual({ hearing_date: '2026-11-27', purpose: 'Arguments' });
  });

  it('asks for the next day when a next time or purpose is given without one', async () => {
    const api = setup().on('PATCH', `${BASE}/${HELD.id}`, () => jsonResponse(HELD));
    const { user } = render();
    const past = within(await screen.findByRole('region', { name: 'Past' })).getAllByTestId('hearing-row');
    await user.click(within(past[0]!).getByRole('button', { name: 'Record outcome' }));
    const dialog = await screen.findByRole('dialog', { name: 'Record outcome' });
    await enterText(user, within(dialog).getByTestId('next-purpose'), 'Arguments');
    await user.click(within(dialog).getByRole('button', { name: 'Save' }));
    expect(within(dialog).getByText('Select an option from the list.')).toBeInTheDocument();
    expect(api.callsTo('PATCH', `${BASE}/${HELD.id}`)).toHaveLength(0);
  });

  it('deletes a hearing after a confirmation', async () => {
    const api = setup().on('DELETE', `${BASE}/${LATER.id}`, () => emptyResponse());
    const { user } = render();
    await user.click(await screen.findByRole('button', { name: 'Delete the hearing of Tue, 1 Dec 2026' }));
    const dialog = await screen.findByRole('dialog');
    expect(dialog).toHaveTextContent('Delete the hearing of Tue, 1 Dec 2026? Its outcome is deleted with it.');
    await user.click(within(dialog).getByRole('button', { name: 'Delete hearing' }));
    await waitFor(() => expect(api.callsTo('DELETE', `${BASE}/${LATER.id}`)).toHaveLength(1));
  });
});
