import { screen, waitFor, within } from '@testing-library/react';
import { describe, expect, it, vi } from 'vitest';
import type { CaseDetail } from '../../api/cases';
import type { Me } from '../../api/types';
import { CASE_ID, makeCaseDetail } from '../../features/cases/__tests__/caseFixtures';
import { errorResponse, installFetchMock, jsonResponse, type FetchMock } from '../../test/fetchMock';
import { makeAdmin, makeIndiaFirm, makeMe, makeMeta, makeTaxonomy } from '../../test/fixtures';
import { enterText, renderWithProviders } from '../../test/utils';
import CaseDetailPage from '../CaseDetailPage';

const CASE_PATH = `/api/cases/${CASE_ID}`;

function setup(detail: CaseDetail | (() => Response) = makeCaseDetail()): FetchMock {
  return installFetchMock()
    .on('GET', '/api/meta', makeMeta())
    .on('GET', '/api/taxonomy', makeTaxonomy())
    .on('GET', '/api/users/directory', [])
    .on('GET', CASE_PATH, typeof detail === 'function' ? detail : () => jsonResponse(detail))
    .on('GET', `${CASE_PATH}/documents`, [])
    .on('GET', `${CASE_PATH}/analyses`, [{ id: 'a1', step: 'facts', status: 'succeeded' }]);
}

function render(route: string, me: Me = makeMe()) {
  return renderWithProviders(<CaseDetailPage />, {
    route,
    path: '/cases/:caseId/:tab?',
    me,
    routes: [{ path: '/cases', element: <div>CASES LIST</div> }],
  });
}

function selectedTab(): HTMLElement {
  const tab = screen.getAllByRole('tab').find((element) => element.getAttribute('aria-selected') === 'true');
  if (!tab) throw new Error('no selected tab');
  return tab;
}

describe('CaseDetailPage', () => {
  it('renders the header with badges, member avatars and my role', async () => {
    setup();
    render(`/cases/${CASE_ID}`);
    expect(
      await screen.findByRole('heading', { level: 2, name: /Építő-Mester Kft\. kontra Lakóház Beruházó Zrt\./ }),
    ).toBeInTheDocument();
    expect(screen.getByText('Ügyszám: KT/2026/0412 · Ügyfél: Építő-Mester Kft. · Ellenérdekű fél: Lakóház Beruházó Zrt.')).toBeInTheDocument();
    expect(screen.getByTestId('my-role')).toHaveTextContent('Saját szerepkör: Tulajdonos');
    expect(await screen.findByTestId('case-type-badge')).toHaveTextContent('Polgári jog');
    expect(screen.getByTestId('case-stage-badge')).toHaveTextContent('Peren kívüli szakasz');
    expect(within(screen.getByRole('group', { name: 'Az ügy tagjai' })).getByLabelText('Nagy Eszter')).toBeInTheDocument();
    expect(selectedTab()).toHaveTextContent('Áttekintés');
  });

  it.each([
    ['a desktop', false, 'horizontal'],
    ['a phone', true, 'vertical'],
  ])('lets long unbroken values wrap on %s instead of running past the card or widening the page', async (_device, phone, orientation) => {
    vi.spyOn(window, 'matchMedia').mockImplementation(
      (query: string) =>
        ({
          matches: phone && query.includes('max-width'),
          media: query,
          onchange: null,
          addListener: () => {},
          removeListener: () => {},
          addEventListener: () => {},
          removeEventListener: () => {},
          dispatchEvent: () => false,
        }) as MediaQueryList,
    );
    const reference = 'T7/2026/ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789-HOSSZU-UGYSZAM-TESZT';
    const client = 'Megszentségteleníthetetlenségeskedéseitekért Építőipari Generálkivitelező Kft.';
    setup(makeCaseDetail({ reference_no: reference, client_name: client }));
    render(`/cases/${CASE_ID}`);
    // The header line under the title (the 64-character case number widened a 390 px page to 418 px).
    const description = await screen.findByTestId('page-header-description');
    expect(description).toHaveTextContent(reference);
    expect(description.style.overflowWrap).toBe('anywhere');
    // Case details: the values wrap; on a phone the labels stand above them (no 170 px label column).
    const details = await screen.findByTestId('case-details');
    expect(details).toHaveAttribute('data-orientation', orientation);
    const value = within(details).getByText(client);
    expect(value.style.overflowWrap).toBe('anywhere');
    expect(value.style.minWidth).toBe('0px');
  });

  it('binds tabs to the URL in both directions', async () => {
    setup();
    const { user, router } = render(`/cases/${CASE_ID}/documents`);
    await screen.findByRole('heading', { level: 2, name: /Építő-Mester/ });
    expect(selectedTab()).toHaveTextContent('Dokumentumok');
    expect(await screen.findByText('Ehhez az ügyhöz még nem töltöttek fel dokumentumot.')).toBeInTheDocument();

    await user.click(screen.getByRole('tab', { name: /Tagok/ }));
    expect(router.state.location.pathname).toBe(`/cases/${CASE_ID}/members`);
    expect(selectedTab()).toHaveTextContent('Tagok');
    expect(await screen.findByRole('table', { name: 'Az ügy tagjainak listája' })).toBeInTheDocument();

    await user.click(screen.getByRole('tab', { name: /Áttekintés/ }));
    expect(router.state.location.pathname).toBe(`/cases/${CASE_ID}`);
    expect(await screen.findByTestId('case-details')).toBeInTheDocument();

    await router.navigate(`/cases/${CASE_ID}/members`);
    await waitFor(() => expect(selectedTab()).toHaveTextContent('Tagok'));
  });

  it('normalises unknown and explicit overview tabs to the canonical case URL', async () => {
    setup();
    const { router } = render(`/cases/${CASE_ID}/bogus`);
    await waitFor(() => expect(router.state.location.pathname).toBe(`/cases/${CASE_ID}`));
    await router.navigate(`/cases/${CASE_ID}/overview`);
    await waitFor(() => expect(router.state.location.pathname).toBe(`/cases/${CASE_ID}`));
  });

  it('shows a not-found state for inaccessible cases (no existence oracle)', async () => {
    setup(() => errorResponse(404, 'not_found'));
    render(`/cases/${CASE_ID}/documents`);
    expect(await screen.findByText('Az ügy nem található')).toBeInTheDocument();
    expect(screen.queryByRole('tab')).not.toBeInTheDocument();
    expect(screen.getByRole('link', { name: 'Vissza az ügyekhez' })).toHaveAttribute('href', '/cases');
  });

  it('shows metadata, a notice and locked content tabs to non-member admins', async () => {
    const api = setup(makeCaseDetail({ my_role: null }));
    const { user } = render(`/cases/${CASE_ID}`, makeAdmin());
    expect(await screen.findByTestId('non-member-notice')).toHaveTextContent('Ön nem tagja ennek az ügynek');
    expect(screen.getByTestId('my-role')).toHaveTextContent('Nem tag – adminisztrátor');
    expect(screen.getByTestId('case-details')).toHaveTextContent('KT/2026/0412');
    expect(screen.queryByTestId('workflow-progress')).not.toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'Adatok szerkesztése' })).not.toBeInTheDocument();

    await user.click(screen.getByRole('tab', { name: /Elemzés/ }));
    expect(await screen.findByText('Ez a tartalom csak az ügy tagjai számára érhető el.')).toBeInTheDocument();
    await user.click(screen.getByRole('tab', { name: /Dokumentumok/ }));
    expect(await screen.findByText('Ez a tartalom csak az ügy tagjai számára érhető el.')).toBeInTheDocument();
    // Content endpoints are never requested without membership.
    expect(api.callsTo('GET', `${CASE_PATH}/documents`)).toHaveLength(0);
    expect(api.callsTo('GET', `${CASE_PATH}/analyses`)).toHaveLength(0);
  });

  it('shows workflow progress and lets the owner edit the case details', async () => {
    const api = setup();
    api.on('PATCH', CASE_PATH, () =>
      jsonResponse(makeCaseDetail({ reference_no: 'KT/2026/9999', status: 'closed' })),
    );
    const { user } = render(`/cases/${CASE_ID}`);
    const workflow = await screen.findByTestId('workflow-progress');
    await waitFor(() =>
      expect(within(workflow).getAllByRole('listitem').map((item) => item.getAttribute('data-state'))).toEqual([
        'done',
        'done',
        'next',
        'pending',
        'pending',
      ]),
    );
    expect(within(workflow).getByRole('link', { name: 'Folytatás: Jogi kérdések' })).toHaveAttribute(
      'href',
      `/cases/${CASE_ID}/analysis`,
    );

    await user.click(screen.getByRole('button', { name: 'Adatok szerkesztése' }));
    const dialog = await screen.findByRole('dialog', { name: 'Az ügy adatainak szerkesztése' });
    const reference = within(dialog).getByRole('textbox', { name: 'Ügyszám' });
    await user.clear(reference);
    await user.paste('KT/2026/9999');
    await user.selectOptions(within(dialog).getByRole('combobox', { name: 'Állapot' }), 'closed');
    await user.click(within(dialog).getByRole('button', { name: 'Mentés' }));
    await waitFor(() => expect(screen.queryByRole('dialog')).not.toBeInTheDocument());
    expect(api.callsTo('PATCH', CASE_PATH)[0]?.body).toEqual({ reference_no: 'KT/2026/9999', status: 'closed' });
  });

  it('keeps the label of a deactivated case type on the case and in its edit form', async () => {
    // A deactivated category stays on existing cases (docs/workflows.md §6.8). Until 2026-10-27 the
    // badge showed the key ("MUNKAJOG_REGI") and the edit form "munkajog_regi (inaktív)", because
    // GET /api/taxonomy left deactivated items out entirely.
    const taxonomy = {
      ...makeTaxonomy(),
      inactive: {
        case_types: [{ key: 'munkajog_regi', label_hu: 'Munkajog (régi)', label_en: 'Employment law (old)' }],
        procedural_stages: [],
        objectives: [],
      },
    };
    setup(makeCaseDetail({ case_type: 'munkajog_regi' })).on('GET', '/api/taxonomy', taxonomy);
    const { user } = render(`/cases/${CASE_ID}`);
    await waitFor(() => expect(screen.getByTestId('case-type-badge')).toHaveTextContent('Munkajog (régi)'));
    expect(screen.getByTestId('case-type-badge')).not.toHaveTextContent(/munkajog_regi/i);

    await user.click(await screen.findByRole('button', { name: 'Adatok szerkesztése' }));
    const dialog = await screen.findByRole('dialog', { name: 'Az ügy adatainak szerkesztése' });
    expect(within(dialog).getByRole('combobox', { name: 'Ügytípus' })).toHaveValue('Munkajog (régi) (inaktív)');
    // Still not offered as a choice for anything else: only the active types and the stored one.
    await user.click(within(dialog).getByRole('combobox', { name: 'Ügytípus' }));
    const listbox = await screen.findByRole('listbox');
    expect(within(listbox).getAllByRole('option').map((option) => option.textContent)).toEqual([
      'Polgári jog',
      'Munkajog',
      'Munkajog (régi) (inaktív)',
    ]);
  });

  it('shows and edits the case language in an India-profile firm', async () => {
    const api = setup(makeCaseDetail({ content_language: 'mr', reference_no: 'DA/2026/0138' }));
    api.on('PATCH', CASE_PATH, () => jsonResponse(makeCaseDetail({ content_language: 'hi' })));
    const { user } = render(`/cases/${CASE_ID}`, makeMe({ locale: 'en', firm: makeIndiaFirm() }));
    const row = await screen.findByTestId('case-language-row');
    expect(row).toHaveTextContent('Case language');
    expect(row).toHaveTextContent('Marathi');

    await user.click(screen.getByRole('button', { name: 'Edit details' }));
    const dialog = await screen.findByRole('dialog', { name: 'Edit case details' });
    const language = within(dialog).getByRole('combobox', { name: /Case language/ });
    expect(language).toHaveValue('mr');
    await user.selectOptions(language, 'hi');
    await user.click(within(dialog).getByRole('button', { name: 'Save' }));
    await waitFor(() => expect(screen.queryByRole('dialog')).not.toBeInTheDocument());
    expect(api.callsTo('PATCH', CASE_PATH)[0]?.body).toEqual({ content_language: 'hi' });
  });

  it('passes the case language to the documents tab as the upload default', async () => {
    setup(makeCaseDetail({ content_language: 'hi' }));
    render(`/cases/${CASE_ID}/documents`, makeMe({ locale: 'en', firm: makeIndiaFirm() }));
    expect(await screen.findByTestId('upload-language')).toHaveValue('hi');
  });

  it('shows the Hearings tab, the court details and the next hearing in an India-profile firm', async () => {
    setup(
      makeCaseDetail({
        content_language: 'en',
        court_name: 'Court of Sessions, Pune',
        cnr_number: 'MHPU010011872026',
        filing_date: '2026-10-05',
        next_hearing: { id: 'h1', hearing_date: '2026-11-20', hearing_time: '11:30' },
      }),
    ).on('GET', `${CASE_PATH}/hearings`, {
      items: [],
      today: '2026-11-16',
      next_hearing_id: null,
      in_my_calendar: false,
    });
    const { user, router } = render(`/cases/${CASE_ID}`, makeMe({ locale: 'en', firm: makeIndiaFirm() }));
    const card = await screen.findByTestId('court-details-card');
    expect(within(card).getByTestId('next-hearing-row')).toHaveTextContent('Fri, 20 Nov 2026, 11:30');
    expect(card).toHaveTextContent('Court of Sessions, Pune');
    expect(card).toHaveTextContent('MHPU010011872026');
    expect(card).toHaveTextContent('Mon, 5 Oct 2026');
    expect(screen.getAllByRole('tab').map((tab) => tab.textContent)).toContain('Hearings');
    await user.click(within(card).getByRole('link', { name: 'Open the hearings' }));
    expect(router.state.location.pathname).toBe(`/cases/${CASE_ID}/hearings`);
    expect(await screen.findByText('No hearings yet')).toBeInTheDocument();
  });

  it('offers an eCourts lookup next to the CNR number: it copies the number, opens the official page in a small window and waits for its text', async () => {
    const api = setup(makeCaseDetail({ content_language: 'en', cnr_number: 'MHPU010011872026' })).on(
      'GET',
      `${CASE_PATH}/hearings`,
      { items: [], today: '2026-11-17', next_hearing_id: null, in_my_calendar: false },
    );
    const open = vi.spyOn(window, 'open').mockReturnValue(null);
    const { user } = render(`/cases/${CASE_ID}`, makeMe({ locale: 'en', firm: makeIndiaFirm() }));
    const row = await screen.findByTestId('court-cnr_number');
    expect(row).toHaveTextContent('MHPU010011872026');
    await user.click(within(row).getByRole('button', { name: 'Check on eCourts' }));
    const menu = await screen.findByRole('menu');
    expect(menu).toHaveTextContent('Verdictum sends nothing to eCourts.');
    const district = within(menu).getByRole('menuitem', { name: 'District and taluka courts' });
    const highCourts = within(menu).getByRole('menuitem', { name: 'High Courts' });
    for (const [link, href] of [
      [district, 'https://services.ecourts.gov.in/'],
      [highCourts, 'https://hcservices.ecourts.gov.in/'],
    ] as const) {
      expect(link).toHaveAttribute('href', href);
      expect(link).toHaveAttribute('target', '_blank');
      expect(link).toHaveAttribute('rel', 'noopener noreferrer');
    }
    expect(within(menu).getByRole('menuitem', { name: 'Fill in from an eCourts page' })).toBeInTheDocument();
    await user.click(district);
    expect(await screen.findByText('CNR number MHPU010011872026 copied. Paste it on the eCourts page.')).toBeInTheDocument();
    await expect(navigator.clipboard.readText()).resolves.toBe('MHPU010011872026');
    // A small window instead of the link's tab, cut off from Verdictum; the dialog waits for the page's text.
    expect(open).toHaveBeenCalledTimes(1);
    expect(open.mock.calls[0]?.[0]).toBe('https://services.ecourts.gov.in/');
    expect(open.mock.calls[0]?.[2]).toMatch(/popup=yes,noopener/);
    const dialog = await screen.findByRole('dialog', { name: 'Details from eCourts' });
    expect(dialog).toHaveTextContent('Waiting for the eCourts page…');
    await user.click(within(dialog).getByRole('button', { name: 'Open eCourts again' }));
    expect(open).toHaveBeenCalledTimes(2);
    // Nothing is sent to eCourts: only Verdictum's own API is asked (for the case's hearings).
    expect(api.calls.filter((call) => call.url.hostname !== window.location.hostname)).toEqual([]);
    expect(api.calls.some((call) => /ecourts/i.test(call.url.href))).toBe(false);
  });

  it('offers a viewer the eCourts window only, without filling in details', async () => {
    setup(makeCaseDetail({ content_language: 'en', cnr_number: 'MHPU010011872026', my_role: 'viewer' }));
    const open = vi.spyOn(window, 'open').mockReturnValue(null);
    const { user } = render(`/cases/${CASE_ID}`, makeMe({ locale: 'en', firm: makeIndiaFirm() }));
    const row = await screen.findByTestId('court-cnr_number');
    await user.click(within(row).getByRole('button', { name: 'Check on eCourts' }));
    const menu = await screen.findByRole('menu');
    expect(within(menu).queryByRole('menuitem', { name: 'Fill in from an eCourts page' })).not.toBeInTheDocument();
    await user.click(within(menu).getByRole('menuitem', { name: 'High Courts' }));
    expect(open.mock.calls[0]?.[0]).toBe('https://hcservices.ecourts.gov.in/');
    expect(screen.queryByRole('dialog', { name: 'Details from eCourts' })).not.toBeInTheDocument();
  });

  it('offers no eCourts lookup while the case has no CNR number', async () => {
    setup(makeCaseDetail({ content_language: 'en', court_name: 'Court of Sessions, Pune' }));
    render(`/cases/${CASE_ID}`, makeMe({ locale: 'en', firm: makeIndiaFirm() }));
    const row = await screen.findByTestId('court-cnr_number');
    expect(row).toHaveTextContent('Not set');
    expect(screen.queryByTestId('ecourts-lookup')).not.toBeInTheDocument();
  });

  it('edits the court details in an India-profile firm, with the CNR number checked and normalised', async () => {
    const api = setup(makeCaseDetail({ content_language: 'en' }));
    api.on('PATCH', CASE_PATH, () => jsonResponse(makeCaseDetail({ content_language: 'en' })));
    const { user } = render(`/cases/${CASE_ID}`, makeMe({ locale: 'en', firm: makeIndiaFirm() }));
    await user.click(await screen.findByRole('button', { name: 'Edit details' }));
    const dialog = await screen.findByRole('dialog', { name: 'Edit case details' });
    const court = within(dialog).getByTestId('court-details');
    await enterText(user, within(court).getByTestId('case-court_name'), 'Court of Sessions, Pune');
    await enterText(user, within(court).getByTestId('case-cnr_number'), 'MHPU-0100');
    await user.click(within(dialog).getByRole('button', { name: 'Save' }));
    expect(within(dialog).getByText('A CNR number has 16 letters and digits.')).toBeInTheDocument();
    await enterText(user, within(court).getByTestId('case-cnr_number'), '-1187-2026');
    await user.click(within(dialog).getByRole('button', { name: 'Save' }));
    await waitFor(() => expect(api.callsTo('PATCH', CASE_PATH)).toHaveLength(1));
    expect(api.callsTo('PATCH', CASE_PATH)[0]?.body).toEqual({
      court_name: 'Court of Sessions, Pune',
      cnr_number: 'MHPU010011872026',
    });
  });

  it('has no Hearings tab, court details or court fields in a Hungarian firm', async () => {
    setup();
    const { user, router } = render(`/cases/${CASE_ID}/hearings`);
    // The Hearings URL of a Hungarian case opens the overview.
    await waitFor(() => expect(router.state.location.pathname).toBe(`/cases/${CASE_ID}`));
    expect(await screen.findByTestId('case-details')).toBeInTheDocument();
    expect(screen.getAllByRole('tab')).toHaveLength(6);
    expect(screen.queryByTestId('court-details-card')).not.toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: 'Adatok szerkesztése' }));
    const dialog = await screen.findByRole('dialog');
    expect(within(dialog).queryByTestId('court-details')).not.toBeInTheDocument();
  });

  it('has no case language row in a Hungarian firm', async () => {
    setup();
    render(`/cases/${CASE_ID}`);
    expect(await screen.findByTestId('case-details')).toBeInTheDocument();
    expect(screen.queryByTestId('case-language-row')).not.toBeInTheDocument();
  });

  it('does not offer editing or deletion to editors', async () => {
    setup(makeCaseDetail({ my_role: 'editor' }));
    render(`/cases/${CASE_ID}`);
    await screen.findByTestId('case-details');
    expect(screen.queryByRole('button', { name: 'Adatok szerkesztése' })).not.toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'Ügy törlése' })).not.toBeInTheDocument();
  });

  it('lets the owner delete the case after confirmation', async () => {
    const api = setup();
    api.on('DELETE', CASE_PATH, () => new Response(null, { status: 204 }));
    const { user } = render(`/cases/${CASE_ID}`);
    await user.click(await screen.findByRole('button', { name: 'Ügy törlése' }));
    const dialog = await screen.findByRole('dialog');
    expect(dialog).toHaveTextContent('Ez a művelet nem vonható vissza.');
    await user.click(within(dialog).getByRole('button', { name: 'Ügy törlése' }));
    expect(await screen.findByText('CASES LIST')).toBeInTheDocument();
    expect(api.callsTo('DELETE', CASE_PATH)).toHaveLength(1);
  });
});
