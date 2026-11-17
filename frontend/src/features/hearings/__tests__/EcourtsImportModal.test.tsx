import { act, screen, waitFor, within } from '@testing-library/react';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import type { CaseDetail } from '../../../api/cases';
import type { Hearing, HearingList } from '../../../api/hearings';
import i18n from '../../../i18n';
import { installBroadcastChannelMock, type BroadcastBus } from '../../../test/broadcastChannel';
import { installFetchMock, jsonResponse, type FetchMock } from '../../../test/fetchMock';
import { makeIndiaMe, makeMeta } from '../../../test/fixtures';
import { renderWithProviders } from '../../../test/utils';
import { CASE_ID, LAWYER, makeCaseDetail } from '../../cases/__tests__/caseFixtures';
import { BOOKMARK_USED_KEY, ECOURTS_CHANNEL, type EcourtsTextMessage } from '../ecourtsBridge';
import { EcourtsImportModal } from '../EcourtsImportModal';

const CASE_PATH = `/api/cases/${CASE_ID}`;
const HEARINGS = `${CASE_PATH}/hearings`;
const TODAY = '2026-11-17';
const CNR = 'MHPU010099992026';

// A fictional eCourts page as the bookmark sends it (the page's visible text).
const PAGE = [
  'District and Sessions Court, Pune',
  'Case Details',
  'Case Type\t:\tSCC - Summary Civil Suit',
  'Filing Number\t:\t1234/2026\tFiling Date: 02-03-2026',
  'Registration Number\t:\t567/2026\tRegistration Date: 05-03-2026',
  `CNR Number\t:\t${CNR} (Note the CNR number for future reference)`,
  'Case Status',
  'Next Hearing Date\t:\t25th November 2026',
  'Case Stage\t:\tEvidence',
  'Court Number and Judge\t:\t12-Civil Judge Senior Division',
].join('\n');

function hearing(id: string, day: string): Hearing {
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
  };
}

function indiaCase(overrides: Partial<CaseDetail> = {}): CaseDetail {
  return makeCaseDetail({
    title: 'Mulshi Valley v. Kulkarni – summary suit',
    content_language: 'en',
    cnr_number: CNR,
    court_name: 'District and Sessions Court, Pune',
    court_case_number: null,
    judge_name: 'Civil Judge Junior Division',
    court_hall: null,
    filing_date: null,
    my_role: 'owner',
    ...overrides,
  });
}

function setup(items: Hearing[] = []): FetchMock {
  const list: HearingList = { items, today: TODAY, next_hearing_id: null, in_my_calendar: true };
  return installFetchMock()
    .on('GET', '/api/meta', makeMeta())
    .on('GET', HEARINGS, () => jsonResponse(list))
    .on('PATCH', CASE_PATH, () => jsonResponse(indiaCase()))
    .on('POST', HEARINGS, () => jsonResponse(hearing('h-new', '2026-11-25'), { status: 201 }));
}

function render(caseData: CaseDetail = indiaCase()) {
  const onClose = vi.fn();
  const onReopen = vi.fn();
  const view = renderWithProviders(<EcourtsImportModal caseData={caseData} onReopen={onReopen} onClose={onClose} />, {
    me: makeIndiaMe({ locale: 'en' }),
  });
  return { ...view, onClose, onReopen };
}

let bus: BroadcastBus;

/** Sends the page text as the receiving page does, once the dialog listens; returns the dialog's replies. */
async function sendFromReceivingPage(text: string, id = 'msg-1'): Promise<unknown[]> {
  await waitFor(() => expect(bus.openChannels(ECOURTS_CHANNEL)).toBe(1));
  const message: EcourtsTextMessage = { kind: 'ecourts-text', id, text };
  act(() => bus.deliver(ECOURTS_CHANNEL, message));
  return bus.sent.filter((sent) => sent.name === ECOURTS_CHANNEL).map((sent) => sent.data);
}

beforeEach(async () => {
  await i18n.changeLanguage('en');
  window.localStorage.removeItem(BOOKMARK_USED_KEY);
  bus = installBroadcastChannelMock();
});


describe('EcourtsImportModal', () => {
  it('takes the page text sent back by the bookmark and applies the chosen details and the next date', async () => {
    const api = setup();
    const { user, onClose } = render();
    expect(await screen.findByText('Waiting for the eCourts page…')).toBeInTheDocument();
    expect(screen.getByText(/The CNR number MHPU010099992026 is copied/)).toBeInTheDocument();
    await waitFor(() => expect(api.callsTo('GET', HEARINGS)).toHaveLength(1));

    expect(await sendFromReceivingPage(PAGE)).toEqual([{ kind: 'ecourts-ack', id: 'msg-1' }]);
    const review = await screen.findByTestId('ecourts-review');
    // The court name is the same; the others differ and are ticked for the owner.
    expect(within(review).getByTestId('ecourts-same')).toHaveTextContent('Already the same: Court or forum.');
    const judge = within(review).getByRole('checkbox', { name: 'Judge or bench' });
    expect(judge).toBeChecked();
    expect(judge).toHaveAccessibleDescription('Now: Civil Judge Junior Division → eCourts: Civil Judge Senior Division');
    expect(within(review).getByRole('checkbox', { name: 'Case number and year' })).toHaveAccessibleDescription(
      'Now: Not set → eCourts: SCC/567/2026',
    );
    expect(within(review).getByRole('checkbox', { name: 'Filing date' })).toHaveAccessibleDescription(
      'Now: Not set → eCourts: Mon, 2 Mar 2026',
    );
    const next = within(review).getByRole('checkbox', { name: 'Add the next hearing on Wed, 25 Nov 2026' });
    expect(next).toBeChecked();
    expect(next).toHaveAccessibleDescription('Purpose: Evidence.');
    // The bookmark worked once: its setup starts folded next time.
    expect(window.localStorage.getItem(BOOKMARK_USED_KEY)).toBe('1');

    await user.click(within(review).getByRole('checkbox', { name: 'Court hall' }));
    await user.click(within(review).getByRole('button', { name: 'Apply' }));
    await waitFor(() => expect(onClose).toHaveBeenCalled());
    expect(api.callsTo('PATCH', CASE_PATH)[0]?.body).toEqual({
      court_case_number: 'SCC/567/2026',
      judge_name: 'Civil Judge Senior Division',
      filing_date: '2026-03-02',
    });
    expect(api.callsTo('POST', HEARINGS)[0]?.body).toEqual({ hearing_date: '2026-11-25', purpose: 'Evidence' });
    expect(await screen.findByText('The details from eCourts were applied.')).toBeInTheDocument();
    // Nothing went anywhere but Verdictum's own API.
    expect(api.calls.every((call) => call.url.hostname === window.location.hostname)).toBe(true);
  });

  it('applies nothing from the page of another CNR number', async () => {
    const api = setup();
    const { user } = render();
    await screen.findByText('Waiting for the eCourts page…');
    await sendFromReceivingPage(PAGE.replace(CNR, 'MHPU010011112026'));
    expect(await screen.findByTestId('ecourts-cnr-mismatch')).toHaveTextContent(
      "This eCourts page is for CNR MHPU010011112026, but this case's CNR is MHPU010099992026.",
    );
    expect(screen.queryByRole('button', { name: 'Apply' })).not.toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: 'Start again' }));
    expect(await screen.findByText('Waiting for the eCourts page…')).toBeInTheDocument();
    expect(api.callsTo('PATCH', CASE_PATH)).toHaveLength(0);
  });

  it('lets an editor add the next date only: the court details are for the case owner', async () => {
    const api = setup();
    const { user, onClose } = render(indiaCase({ my_role: 'editor' }));
    await screen.findByText('Waiting for the eCourts page…');
    await sendFromReceivingPage(PAGE);
    const review = await screen.findByTestId('ecourts-review');
    expect(review).toHaveTextContent('Only the case owner can change the court details.');
    expect(within(review).getByRole('checkbox', { name: 'Judge or bench' })).toBeDisabled();
    expect(within(review).getByRole('checkbox', { name: 'Judge or bench' })).not.toBeChecked();
    await user.click(within(review).getByRole('button', { name: 'Apply' }));
    await waitFor(() => expect(onClose).toHaveBeenCalled());
    expect(api.callsTo('PATCH', CASE_PATH)).toHaveLength(0);
    expect(api.callsTo('POST', HEARINGS)).toHaveLength(1);
  });

  it('does not add a next date the diary already has', async () => {
    setup([hearing('h1', '2026-11-25')]);
    render();
    await screen.findByText('Waiting for the eCourts page…');
    await waitFor(() => expect(screen.getByText('Waiting for the eCourts page…')).toBeInTheDocument());
    await sendFromReceivingPage(PAGE);
    expect(await screen.findByTestId('ecourts-next-exists')).toHaveTextContent(
      'The diary already has a hearing on Wed, 25 Nov 2026.',
    );
    expect(screen.queryByTestId('ecourts-next-hearing')).not.toBeInTheDocument();
  });

  it('reads pasted text, and says so when it holds no case details', async () => {
    setup();
    const { user } = render();
    const paste = await screen.findByRole('textbox', { name: 'Or paste the eCourts page here' });
    await user.click(paste);
    await user.paste('Some unrelated text');
    await user.click(screen.getByRole('button', { name: 'Read pasted text' }));
    expect(await screen.findByTestId('ecourts-nothing-found')).toHaveTextContent('No case details were found in that text.');
    await user.clear(paste);
    await user.click(paste);
    await user.paste(PAGE);
    await user.click(screen.getByRole('button', { name: 'Read pasted text' }));
    expect(await screen.findByTestId('ecourts-review')).toBeInTheDocument();
  });

  it('reads the copied text from the clipboard', async () => {
    setup();
    const { user } = render();
    await screen.findByText('Waiting for the eCourts page…');
    await navigator.clipboard.writeText(PAGE);
    await user.click(screen.getByRole('button', { name: 'Read copied text' }));
    expect(await screen.findByTestId('ecourts-review')).toBeInTheDocument();
  });

  it('offers the Send to Verdictum bookmark to drag, with its script for this Verdictum, and reopens eCourts', async () => {
    setup();
    const { user, onReopen } = render();
    const bookmark = await screen.findByTestId('ecourts-bookmark');
    expect(bookmark).toHaveTextContent('Send to Verdictum');
    expect(bookmark).toHaveAttribute('draggable', 'true');
    const href = bookmark.getAttribute('href') ?? '';
    expect(href.startsWith(`${'javascript'}:`)).toBe(true);
    expect(decodeURIComponent(href)).toContain(`${window.location.origin}/ecourts-receive#`);
    await user.click(bookmark);
    expect(await screen.findByText(/Drag the Send to Verdictum button to your bookmarks bar/)).toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: 'Open eCourts again' }));
    expect(onReopen).toHaveBeenCalledTimes(1);
  });

  it('folds the setup once the bookmark has delivered in this browser', async () => {
    window.localStorage.setItem(BOOKMARK_USED_KEY, '1');
    setup();
    render();
    const toggle = await screen.findByRole('button', { name: 'Set up Send to Verdictum (once per browser)' });
    expect(toggle).toHaveAttribute('aria-expanded', 'false');
  });
});
