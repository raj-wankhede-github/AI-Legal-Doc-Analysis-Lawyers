import { screen, waitFor, within } from '@testing-library/react';
import { describe, expect, it } from 'vitest';
import type { CaseSummary } from '../../api/cases';
import type { SearchAllHit } from '../../api/documents';
import type { Me } from '../../api/types';
import { ADMIN, makeCaseDetail, makeCaseSummary } from '../../features/cases/__tests__/caseFixtures';
import { errorResponse, installFetchMock, jsonResponse, type FetchMock } from '../../test/fetchMock';
import { makeAdmin, makeIndiaFirm, makeMe, makeMeta, makeTaxonomy } from '../../test/fixtures';
import { enterText, LocationDisplay, renderWithProviders } from '../../test/utils';
import CasesPage from '../CasesPage';

const NEW_CASE_ID = 'c0ffee00-0000-4000-8000-0000000000ff';

function setup(items: CaseSummary[] = [makeCaseSummary()], total = items.length): FetchMock {
  return installFetchMock()
    .on('GET', '/api/meta', makeMeta())
    .on('GET', '/api/taxonomy', makeTaxonomy())
    .on('GET', '/api/cases', () => jsonResponse({ items, total }));
}

function render(me: Me = makeMe(), route = '/cases') {
  return renderWithProviders(<CasesPage />, {
    route,
    path: '/cases',
    me,
    routes: [{ path: '/cases/:caseId', element: <LocationDisplay /> }],
  });
}

function lastListQuery(api: FetchMock): URLSearchParams {
  const calls = api.callsTo('GET', '/api/cases');
  return calls[calls.length - 1]!.url.searchParams;
}

/** Enters text with a single input event (per-keystroke typing is needlessly slow under load). */
async function fill(user: ReturnType<typeof render>['user'], input: HTMLElement, text: string) {
  await user.click(input);
  await user.paste(text);
}

async function chooseOption(user: ReturnType<typeof render>['user'], label: string, option: string) {
  await user.click(screen.getByRole('combobox', { name: label }));
  await user.click(await screen.findByRole('option', { name: option }));
}

describe('CasesPage', () => {
  it('shows the next hearing of each case in an India-profile firm', async () => {
    setup([
      makeCaseSummary({
        title: 'State v. Amit Pawar – regular bail',
        content_language: 'en',
        next_hearing: { id: 'h1', hearing_date: '2026-11-20', hearing_time: '11:30' },
      }),
      makeCaseSummary({ id: 'c2', title: 'Joshi v. Namuna Motors', content_language: 'en' }),
    ]);
    render(makeMe({ locale: 'en', firm: makeIndiaFirm() }));
    const table = await screen.findByRole('table');
    expect(within(table).getByRole('columnheader', { name: 'Next hearing' })).toBeInTheDocument();
    const cells = await within(table).findAllByTestId('case-next-hearing');
    expect(cells[0]).toHaveTextContent('Fri, 20 Nov 202611:30');
    expect(cells[1]).toHaveTextContent('–');
  });

  it('has no next hearing column in a Hungarian firm', async () => {
    setup();
    render();
    const table = await screen.findByRole('table');
    await within(table).findAllByTestId('case-row');
    expect(within(table).queryByTestId('case-next-hearing')).not.toBeInTheDocument();
    // Title, number, client, case type, stage, documents, last change: the role is under the title (OB-28).
    expect(within(table).getAllByRole('columnheader')).toHaveLength(7);
  });

  it('sorts by a clicked column header, kept in the address, and turns the order around on a second click', async () => {
    const api = setup();
    const { user, router } = render(makeMe(), '/cases?page=2');
    const table = await screen.findByRole('table');
    // The default sort (last change, newest first) is not sent and marks its header.
    expect(lastListQuery(api).has('sort')).toBe(false);
    expect(lastListQuery(api).has('order')).toBe(false);
    const updated = within(table).getByRole('columnheader', { name: 'Utoljára módosítva' });
    expect(updated).toHaveAttribute('aria-sort', 'descending');
    // The document count is not sortable, and the role has no column (it is under the title, OB-28).
    expect(within(within(table).getByRole('columnheader', { name: 'Dokumentumok' })).queryByRole('button')).toBeNull();
    expect(within(table).queryByRole('columnheader', { name: 'Saját szerepkör' })).toBeNull();

    await user.click(within(table).getByRole('button', { name: 'Ügy megnevezése' }));
    await waitFor(() => expect(lastListQuery(api).get('sort')).toBe('title'));
    expect(lastListQuery(api).has('order')).toBe(false); // ascending is the title's own order
    expect(router.state.location.search).toBe('?sort=title'); // back to the first page
    expect(within(table).getByRole('columnheader', { name: 'Ügy megnevezése' })).toHaveAttribute('aria-sort', 'ascending');
    expect(updated).not.toHaveAttribute('aria-sort');

    await user.click(within(table).getByRole('button', { name: 'Ügy megnevezése' }));
    await waitFor(() => expect(lastListQuery(api).get('order')).toBe('desc'));
    expect(router.state.location.search).toBe('?sort=title&order=desc');
    expect(within(table).getByRole('columnheader', { name: 'Ügy megnevezése' })).toHaveAttribute('aria-sort', 'descending');

    await user.click(within(table).getByRole('button', { name: 'Utoljára módosítva' }));
    await waitFor(() => expect(lastListQuery(api).has('sort')).toBe(false));
    expect(router.state.location.search).toBe('');
    await user.click(within(table).getByRole('button', { name: 'Utoljára módosítva' }));
    await waitFor(() => expect(lastListQuery(api).get('order')).toBe('asc'));
    expect(router.state.location.search).toBe('?order=asc');
  });

  it('filters by case type and procedural stage from the address, labelled in the UI language', async () => {
    const api = setup();
    const { user, router } = render(makeMe(), '/cases?stage=elsofoku&page=3&sort=client&order=desc');
    await screen.findAllByTestId('case-row');
    expect(lastListQuery(api).get('stage')).toBe('elsofoku');
    expect(lastListQuery(api).get('sort')).toBe('client');
    expect(lastListQuery(api).get('order')).toBe('desc');
    expect(screen.getByRole('combobox', { name: 'Eljárási szakasz szerinti szűrés' })).toHaveValue('Elsőfokú eljárás');

    await chooseOption(user, 'Ügytípus szerinti szűrés', 'Munkajog');
    await waitFor(() => expect(lastListQuery(api).get('case_type')).toBe('munkajog'));
    expect(lastListQuery(api).get('stage')).toBe('elsofoku');
    const params = new URLSearchParams(router.state.location.search);
    expect([params.get('case_type'), params.get('stage'), params.get('page')]).toEqual(['munkajog', 'elsofoku', null]);
  });

  it('clears the case type and stage filters with the other filters, and keeps the sort', async () => {
    setup([]);
    const { user, router } = render(makeMe(), '/cases?case_type=munkajog&stage=elsofoku&sort=title');
    expect(await screen.findByText('Nincs a szűrésnek megfelelő ügy.')).toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: 'Szűrők törlése' }));
    await waitFor(() => expect(router.state.location.search).toBe('?sort=title'));
  });

  it('sorts by the next hearing in an India-profile firm only', async () => {
    const api = setup([makeCaseSummary({ content_language: 'en' })]);
    const { user, unmount } = render(makeMe({ locale: 'en', firm: makeIndiaFirm() }));
    const table = await screen.findByRole('table');
    await user.click(within(table).getByRole('button', { name: 'Next hearing' }));
    await waitFor(() => expect(lastListQuery(api).get('sort')).toBe('next_hearing'));
    expect(within(table).getByRole('columnheader', { name: 'Next hearing' })).toHaveAttribute('aria-sort', 'ascending');
    unmount();

    // A Hungarian firm has no such column: an address with it lists by the default order.
    const hungarian = setup();
    render(makeMe(), '/cases?sort=next_hearing');
    await screen.findAllByTestId('case-row');
    expect(lastListQuery(hungarian).has('sort')).toBe(false);
  });

  it('lists cases with localised taxonomy labels, my role and a link to each case', async () => {
    const api = setup([
      makeCaseSummary(),
      makeCaseSummary({
        id: 'c2',
        title: 'Munkaügyi vita',
        reference_no: null,
        client_name: null,
        case_type: 'munkajog',
        procedural_stage: 'elsofoku',
        my_role: null,
        status: 'closed',
      }),
    ]);
    render(makeAdmin());
    const rows = await screen.findAllByTestId('case-row');
    expect(rows).toHaveLength(2);
    const first = within(rows[0]!);
    expect(first.getByRole('link', { name: /Építő-Mester Kft\. kontra/ })).toHaveAttribute(
      'href',
      '/cases/c0ffee00-0000-4000-8000-000000000001',
    );
    expect(first.getByText('KT/2026/0412')).toBeInTheDocument();
    expect(await first.findByText('Polgári jog')).toBeInTheDocument();
    expect(first.getByText('Peren kívüli szakasz')).toBeInTheDocument();
    // The role is a badge under the title, in the title's cell, read out with its label (OB-28).
    const firstTitleCell = within(first.getAllByRole('cell')[0]!);
    expect(firstTitleCell.getByText('Tulajdonos')).toBeInTheDocument();
    expect(firstTitleCell.getByText('Saját szerepkör: Tulajdonos')).toBeInTheDocument();
    expect(firstTitleCell.getByText('Tulajdonos').closest('[aria-hidden="true"]')).not.toBeNull();
    const second = within(rows[1]!);
    expect(second.getByText('Munkajog')).toBeInTheDocument();
    const secondTitleCell = within(second.getAllByRole('cell')[0]!);
    expect(secondTitleCell.getByText('Nem tag')).toBeInTheDocument();
    expect(secondTitleCell.getByText('Lezárt')).toBeInTheDocument();
    expect(second.getAllByRole('cell')).toHaveLength(7);
    expect(screen.getByText('Összesen: 2 ügy')).toBeInTheDocument();

    const query = lastListQuery(api);
    expect(query.get('status')).toBe('open');
    expect(query.get('limit')).toBe('25');
    expect(query.get('offset')).toBe('0');
  });

  it('searches (debounced) and filters by status through the URL', async () => {
    const api = setup();
    const { user, router } = render();
    await screen.findAllByTestId('case-row');

    await fill(user, screen.getByRole('searchbox', { name: 'Keresés az ügyek között' }), 'Mester');
    await waitFor(() => expect(lastListQuery(api).get('q')).toBe('Mester'));
    expect(router.state.location.search).toContain('q=Mester');

    await user.click(screen.getByText('Összes'));
    await waitFor(() => expect(lastListQuery(api).has('status')).toBe(false));
    expect(lastListQuery(api).get('q')).toBe('Mester');
    expect(router.state.location.search).toContain('status=all');
  });

  it('shows an empty state with a clear-filters action when nothing matches', async () => {
    setup([]);
    const { user, router } = render(makeMe(), '/cases?q=nincs&status=archived');
    expect(await screen.findByText('Nincs a szűrésnek megfelelő ügy.')).toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: 'Szűrők törlése' }));
    await waitFor(() => expect(router.state.location.search).toBe(''));
  });

  it('moves a page past the last one to the last page instead of saying "No cases yet"', async () => {
    // 30 open cases: page 2 holds five of them, page 99 none.
    const lastPage = Array.from({ length: 5 }, (_, index) =>
      makeCaseSummary({ id: `c-${index}`, title: `Ügy ${26 + index}` }),
    );
    const api = installFetchMock()
      .on('GET', '/api/meta', makeMeta())
      .on('GET', '/api/taxonomy', makeTaxonomy())
      .on('GET', '/api/cases', (request) =>
        jsonResponse({ items: request.url.searchParams.get('offset') === '25' ? lastPage : [], total: 30 }),
      );
    const { router } = render(makeMe({ role: 'assistant' }), '/cases?page=99');
    expect(await screen.findAllByTestId('case-row')).toHaveLength(5);
    expect(router.state.location.search).toBe('?page=2');
    expect(lastListQuery(api).get('offset')).toBe('25');
    expect(screen.getByText('Összesen: 30 ügy')).toBeInTheDocument();
    expect(screen.getByLabelText('Oldalak')).toBeInTheDocument();
    expect(screen.queryByText(/Még nincs ügy/)).not.toBeInTheDocument();
  });

  it('goes back to page 1 when the cases of a later page are gone', async () => {
    const api = installFetchMock()
      .on('GET', '/api/meta', makeMeta())
      .on('GET', '/api/taxonomy', makeTaxonomy())
      .on('GET', '/api/cases', (request) =>
        jsonResponse({ items: request.url.searchParams.get('offset') === '0' ? [makeCaseSummary()] : [], total: 1 }),
      );
    const { router } = render(makeMe(), '/cases?page=2&status=closed');
    expect(await screen.findAllByTestId('case-row')).toHaveLength(1);
    expect(router.state.location.search).toBe('?status=closed');
    expect(lastListQuery(api).get('offset')).toBe('0');
  });

  it('hides the create button from assistants', async () => {
    setup();
    render(makeMe({ role: 'assistant' }));
    await screen.findAllByTestId('case-row');
    expect(screen.queryByRole('button', { name: 'Új ügy' })).not.toBeInTheDocument();
  });

  it('words the empty list for the role: create a case, or ask a colleague (assistants)', async () => {
    setup([]);
    const { unmount } = render(makeMe({ role: 'assistant' }));
    expect(
      await screen.findByText('Még nincs ügy. Kérje meg egy kollégáját, hogy vegye fel egy ügy tagjai közé.'),
    ).toBeInTheDocument();
    expect(screen.queryByText(/Hozzon létre/)).not.toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'Új ügy' })).not.toBeInTheDocument();
    unmount();

    setup([]);
    render(makeMe({ role: 'lawyer' }));
    expect(await screen.findByText('Még nincs ügy. Hozzon létre egy új ügyet a kezdéshez.')).toBeInTheDocument();
    expect(screen.getAllByRole('button', { name: 'Új ügy' })).toHaveLength(2);
  });

  it('validates the create form client-side before calling the API', async () => {
    const api = setup();
    const { user } = render();
    await user.click(await screen.findByRole('button', { name: 'Új ügy' }));
    const dialog = await screen.findByRole('dialog', { name: 'Új ügy létrehozása' });
    await user.click(within(dialog).getByRole('button', { name: 'Ügy létrehozása' }));
    expect(within(dialog).getByText('Kötelező mező.')).toBeInTheDocument();
    expect(within(dialog).getAllByText('Válasszon a listából.')).toHaveLength(2);

    await fill(user, within(dialog).getByRole('textbox', { name: /Ügy megnevezése/ }), 'x'.repeat(301));
    await user.click(within(dialog).getByRole('button', { name: 'Ügy létrehozása' }));
    expect(within(dialog).getByText('Legfeljebb 300 karakter adható meg.')).toBeInTheDocument();
    expect(api.callsTo('POST', '/api/cases')).toHaveLength(0);
  });

  it('creates a case with taxonomy selections and opens it', async () => {
    const api = setup();
    api.on('POST', '/api/cases', () =>
      jsonResponse(makeCaseDetail({ id: NEW_CASE_ID, created_by: ADMIN }), { status: 201 }),
    );
    const { user } = render();
    await user.click(await screen.findByRole('button', { name: 'Új ügy' }));
    const dialog = await screen.findByRole('dialog', { name: 'Új ügy létrehozása' });
    await fill(user, within(dialog).getByRole('textbox', { name: /Ügy megnevezése/ }), '  Bérleti díj behajtása ');
    await fill(user, within(dialog).getByRole('textbox', { name: 'Ügyszám' }), 'KT/2026/0500');
    await chooseOption(user, 'Ügytípus', 'Polgári jog');
    await chooseOption(user, 'Eljárási szakasz', 'Elsőfokú eljárás');
    await fill(user, within(dialog).getByRole('textbox', { name: 'Ügyfél' }), 'Minta Kft.');
    await user.click(within(dialog).getByRole('button', { name: 'Ügy létrehozása' }));

    expect(await screen.findByTestId('location')).toHaveTextContent(`/cases/${NEW_CASE_ID}`);
    // A Hungarian firm has no case language choice: the request is unchanged (the server uses hu).
    expect(api.callsTo('POST', '/api/cases')[0]?.body).toEqual({
      title: 'Bérleti díj behajtása',
      reference_no: 'KT/2026/0500',
      case_type: 'polgari',
      procedural_stage: 'elsofoku',
      client_name: 'Minta Kft.',
    });
  });

  it('lets an India-profile firm choose the case language, with Indian example placeholders', async () => {
    const api = setup();
    api.on('POST', '/api/cases', () =>
      jsonResponse(makeCaseDetail({ id: NEW_CASE_ID, created_by: ADMIN, content_language: 'mr' }), { status: 201 }),
    );
    const { user } = render(makeMe({ locale: 'en', firm: makeIndiaFirm() }));
    await user.click(await screen.findByRole('button', { name: 'New case' }));
    const dialog = await screen.findByRole('dialog', { name: 'Create a new case' });
    const title = within(dialog).getByRole('textbox', { name: /Case title/ });
    expect(title).toHaveAttribute('placeholder', 'e.g. Complainant Pvt. Ltd. v. Accused (Cheque No. 000000)');
    expect(within(dialog).getByRole('textbox', { name: 'Case number' })).toHaveAttribute(
      'placeholder',
      'e.g. ABC/2026/0001',
    );
    const language = within(dialog).getByRole('combobox', { name: /Case language/ }) as HTMLSelectElement;
    expect([...language.options].map((option) => option.textContent)).toEqual(['English', 'Hindi', 'Marathi']);
    expect(language).toHaveValue('en');
    expect(within(dialog).getByText('Default language of new documents and of AI answers.')).toBeInTheDocument();

    await fill(user, title, 'Mulshi Valley Building Supplies Pvt. Ltd. v. Vikram Kulkarni (Cheque No. 004512)');
    await fill(user, within(dialog).getByRole('textbox', { name: 'Case number' }), 'DA/2026/0138');
    await chooseOption(user, 'Case type', 'Civil law');
    await chooseOption(user, 'Procedural stage', 'Pre-litigation');
    await user.selectOptions(language, 'mr');
    await user.click(within(dialog).getByRole('button', { name: 'Create case' }));

    expect(await screen.findByTestId('location')).toHaveTextContent(`/cases/${NEW_CASE_ID}`);
    expect(api.callsTo('POST', '/api/cases')[0]?.body).toEqual({
      title: 'Mulshi Valley Building Supplies Pvt. Ltd. v. Vikram Kulkarni (Cheque No. 004512)',
      reference_no: 'DA/2026/0138',
      case_type: 'polgari',
      procedural_stage: 'peren_kivuli',
      content_language: 'mr',
    });
  });

  it('shows no case language choice and the Hungarian-firm placeholders to a Hungarian firm', async () => {
    setup();
    const { user } = render(makeMe({ locale: 'en' }));
    await user.click(await screen.findByRole('button', { name: 'New case' }));
    const dialog = await screen.findByRole('dialog', { name: 'Create a new case' });
    expect(within(dialog).queryByRole('combobox', { name: /Case language/ })).not.toBeInTheDocument();
    expect(within(dialog).getByRole('textbox', { name: /Case title/ })).toHaveAttribute(
      'placeholder',
      'e.g. Example Builders Ltd v. Sample Developments plc',
    );
  });

  it('shows taxonomy labels in English when the UI is English', async () => {
    setup();
    const { user } = render(makeMe({ locale: 'en' }));
    const row = (await screen.findAllByTestId('case-row'))[0]!;
    expect(await within(row).findByText('Civil law')).toBeInTheDocument();
    expect(within(row).getByText('Pre-litigation')).toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: 'New case' }));
    await user.click(screen.getByRole('combobox', { name: 'Case type' }));
    expect(await screen.findByRole('option', { name: 'Civil law' })).toBeInTheDocument();
  });

  it('searches the documents of all the cases at once, grouped by case, each hit opening the viewer', async () => {
    const hit = (overrides: Partial<SearchAllHit>): SearchAllHit => ({
      chunk_id: 'ch-1',
      document_id: 'd-1',
      filename: '01_vallalkozasi_szerzodes.pdf',
      page_no: 3,
      label: '3. oldal',
      snippet: 'A késedelmi kötbér napi 242 500 Ft.',
      highlights: [[12, 18]],
      score: 0.9,
      language: 'hu',
      case: { id: 'case-a', title: 'Építő-Mester Kft. kontra Lakóház Zrt.', reference_no: 'KT/2026/0412', status: 'open' },
      ...overrides,
    });
    const archived = { id: 'case-b', title: 'Régi bérleti vita', reference_no: null, status: 'archived' as const };
    const api = setup();
    api.on('GET', '/api/search', () =>
      jsonResponse({
        items: [
          hit({}),
          hit({ chunk_id: 'ch-2', document_id: 'd-2', filename: 'berlet.pdf', page_no: 1, label: '1. oldal', case: archived }),
          hit({ chunk_id: 'ch-3', page_no: 5, label: '5. oldal' }),
        ],
        ignored_words: [],
      }),
    );
    const { user } = render(makeAdmin());
    await screen.findAllByTestId('case-row');
    const form = screen.getByRole('search', { name: 'Keresés az ügyei dokumentumaiban' });
    // An administrator is told that only their own cases are searched.
    expect(screen.getByText(/Azokban az ügyekben, amelyeknek nem tagja, nem keres/)).toBeInTheDocument();
    const input = within(form).getByRole('textbox', { name: 'Keresett kifejezés' });

    await enterText(user, input, 'k');
    await user.click(within(form).getByRole('button', { name: 'Keresés' }));
    expect(within(form).getByText('Legalább 2 karaktert adjon meg.')).toBeInTheDocument();
    expect(api.callsTo('GET', '/api/search')).toHaveLength(0);

    await enterText(user, input, 'ötbér');
    await user.click(within(form).getByRole('button', { name: 'Keresés' }));
    const groups = await screen.findAllByTestId('search-all-case');
    expect(api.callsTo('GET', '/api/search')[0]?.url.search).toBe('?q=k%C3%B6tb%C3%A9r&limit=31');
    // The case list is not filtered by the document search.
    expect(lastListQuery(api).has('q')).toBe(false);
    expect(screen.getByTestId('search-all-summary')).toHaveTextContent('Találatok: 3 · Ügyek: 2');

    expect(groups).toHaveLength(2);
    const first = within(groups[0]!);
    expect(first.getByRole('link', { name: 'Építő-Mester Kft. kontra Lakóház Zrt.' })).toHaveAttribute('href', '/cases/case-a');
    expect(first.getByText('KT/2026/0412')).toBeInTheDocument();
    const firstHits = first.getAllByTestId('search-result');
    expect(firstHits).toHaveLength(2);
    expect(
      within(firstHits[1]!).getByRole('link', { name: 'Megnyitás a dokumentumban: 01_vallalkozasi_szerzodes.pdf, 5. oldal' }),
    ).toHaveAttribute('href', '/cases/case-a/documents/d-1?page=5&chunk=ch-3&from=search&q=k%C3%B6tb%C3%A9r');
    const marks = within(firstHits[0]!).getByTestId('search-snippet').querySelectorAll('mark');
    expect([...marks].map((mark) => mark.textContent)).toEqual(['kötbér']);

    const second = within(groups[1]!);
    expect(second.getByText('Archivált')).toBeInTheDocument();
    expect(second.getByRole('link', { name: 'Megnyitás a dokumentumban: berlet.pdf, 1. oldal' })).toHaveAttribute(
      'href',
      '/cases/case-b/documents/d-2?page=1&chunk=ch-2&from=search&q=k%C3%B6tb%C3%A9r',
    );
    expect(second.getByRole('list', { name: 'Találatok ebben az ügyben: Régi bérleti vita' })).toBeInTheDocument();

    await user.click(screen.getAllByRole('button', { name: 'Keresés törlése' })[0]!);
    expect(screen.queryByTestId('search-all-case')).not.toBeInTheDocument();
    expect(input).toHaveValue('');
  });

  it('says when nothing matches across the cases and why a common word is not searched', async () => {
    const api = setup();
    api.on('GET', '/api/search', () => jsonResponse({ items: [], ignored_words: ['mint'] }));
    const { user } = render();
    await screen.findAllByTestId('case-row');
    const form = screen.getByRole('search', { name: 'Keresés az ügyei dokumentumaiban' });
    expect(screen.queryByText(/nem tagja/)).not.toBeInTheDocument(); // not an administrator
    await enterText(user, within(form).getByRole('textbox', { name: 'Keresett kifejezés' }), 'mint');
    await user.click(within(form).getByRole('button', { name: 'Keresés' }));
    expect(await screen.findByTestId('search-all-summary')).toHaveTextContent('Nincs találat erre: „mint”.');
    expect(screen.getByTestId('search-all-common-words')).toHaveTextContent('mint');
  });

  it('maps server validation errors back onto the form', async () => {
    const api = setup();
    api.on('POST', '/api/cases', () =>
      errorResponse(422, 'validation_error', { details: { fields: { title: ['too long'] } } }),
    );
    const { user } = render();
    await user.click(await screen.findByRole('button', { name: 'Új ügy' }));
    const dialog = await screen.findByRole('dialog', { name: 'Új ügy létrehozása' });
    await fill(user, within(dialog).getByRole('textbox', { name: /Ügy megnevezése/ }), 'Ügy');
    await chooseOption(user, 'Ügytípus', 'Munkajog');
    await chooseOption(user, 'Eljárási szakasz', 'Peren kívüli szakasz');
    await user.click(within(dialog).getByRole('button', { name: 'Ügy létrehozása' }));
    expect(await within(dialog).findByText('Ellenőrizze ezt a mezőt.')).toBeInTheDocument();
    expect(within(dialog).getByRole('alert')).toHaveTextContent('A megadott adatok hibásak vagy hiányosak.');
  });
});
