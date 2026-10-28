import { screen, waitFor, within } from '@testing-library/react';
import { describe, expect, it } from 'vitest';
import type { Me } from '../../api/types';
import { setLanguage } from '../../i18n';
import { makeCaseSummary } from '../../features/cases/__tests__/caseFixtures';
import { errorResponse, installFetchMock, jsonResponse, type FetchMock } from '../../test/fetchMock';
import { makeAdmin, makeMe, makeMeta, makeTaxonomy } from '../../test/fixtures';
import { renderWithProviders } from '../../test/utils';
import DashboardPage from '../DashboardPage';

const USAGE = {
  period: { from: '2026-10-01', to: '2026-10-17' },
  totals: { cost_usd: 12.3456, input_tokens: 1000, output_tokens: 500, cache_read_input_tokens: 0, runs: 42, errors: 1 },
  budget: { monthly_usd: 100, spent_this_month_usd: 80.5 },
  by_day: [],
  by_user: [],
  by_case: [],
  by_purpose: [],
  recent: [],
};

function setup(): FetchMock {
  return installFetchMock()
    .on('GET', '/api/meta', makeMeta())
    .on('GET', '/api/taxonomy', makeTaxonomy())
    .on('GET', '/api/cases', () =>
      jsonResponse({
        items: [
          makeCaseSummary({ id: 'old', title: 'Régebbi ügy', updated_at: '2026-08-01T10:00:00Z', document_count: 2 }),
          makeCaseSummary({ id: 'new', title: 'Friss ügy', updated_at: '2026-10-10T10:00:00Z', document_count: 3 }),
          makeCaseSummary({ id: 'foreign', title: 'Más ügye', my_role: null }),
        ],
        total: 3,
      }),
    );
}

function render(me: Me) {
  return renderWithProviders(<DashboardPage />, { me });
}

describe('DashboardPage', () => {
  it('greets the user and shows their open cases newest first (not cases they are not a member of)', async () => {
    const api = setup();
    render(makeMe());
    expect(screen.getByRole('heading', { level: 2, name: 'Irányítópult' })).toBeInTheDocument();
    expect(screen.getByText(/Dr\. Szabó Péter!$/)).toBeInTheDocument();
    const cards = await screen.findAllByTestId('case-card');
    expect(cards.map((card) => card.getAttribute('aria-label'))).toEqual(['Friss ügy', 'Régebbi ügy']);
    expect(within(cards[0]!).getByText('3 dokumentum')).toBeInTheDocument();
    expect(await within(cards[0]!).findByText('Polgári jog')).toBeInTheDocument();
    expect(screen.queryByText('Más ügye')).not.toBeInTheDocument();
    expect(api.callsTo('GET', '/api/cases')[0]?.url.searchParams.get('status')).toBe('open');
    expect(screen.getByRole('button', { name: 'Új ügy' })).toBeInTheDocument();
    // Lawyers never request admin usage.
    expect(api.callsTo('GET', '/api/admin/usage')).toHaveLength(0);
    expect(screen.queryByTestId('ai-cost-tile')).not.toBeInTheDocument();
  });

  it('shows the monthly AI cost tile to admins', async () => {
    const api = setup();
    api.on('GET', '/api/admin/usage', USAGE);
    render(makeAdmin());
    const tile = await screen.findByTestId('ai-cost-tile');
    await waitFor(() => expect(tile).toHaveTextContent('MI-költség ebben a hónapban'));
    expect(tile).toHaveTextContent('80,50');
    expect(tile).toHaveTextContent('A keret 81%-a felhasználva');
    expect(tile).toHaveTextContent('MI-hívások száma: 42');
    expect(within(tile).getByRole('link', { name: 'Részletek' })).toHaveAttribute('href', '/admin/usage');
  });

  it('shows the monthly AI cost in rupees to English admins', async () => {
    await setLanguage('en');
    const api = setup();
    api.on('GET', '/api/admin/usage', USAGE);
    render(makeAdmin({ locale: 'en' }));
    const tile = await screen.findByTestId('ai-cost-tile');
    // US$80.50 spent of US$100 at the default rate of 95.95.
    await waitFor(() => expect(tile).toHaveTextContent('₹7,723.98'));
    expect(tile).toHaveTextContent('Monthly budget: ₹9,595.00');
    expect(tile).not.toHaveTextContent(/US\$|USD/);
  });

  it('hides the AI cost tile when the usage endpoint is forbidden', async () => {
    const api = setup();
    api.on('GET', '/api/admin/usage', () => errorResponse(403, 'forbidden'));
    render(makeAdmin());
    await screen.findAllByTestId('case-card');
    await waitFor(() => expect(api.callsTo('GET', '/api/admin/usage')).toHaveLength(1));
    await waitFor(() => expect(screen.queryByTestId('ai-cost-tile')).not.toBeInTheDocument());
    expect(screen.queryByRole('alert')).not.toBeInTheDocument();
  });

  it('offers no create action to assistants and explains the empty state', async () => {
    installFetchMock()
      .on('GET', '/api/meta', makeMeta())
      .on('GET', '/api/cases', { items: [], total: 0 });
    render(makeMe({ role: 'assistant' }));
    expect(await screen.findByText('Jelenleg nincs nyitott ügye.')).toBeInTheDocument();
    // Assistants cannot create cases: the hint names only what they can do.
    expect(
      screen.getByText('Kérje meg egy kollégáját, hogy vegye fel egy meglévő ügy tagjai közé.'),
    ).toBeInTheDocument();
    expect(screen.queryByText(/Hozzon létre/)).not.toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'Új ügy' })).not.toBeInTheDocument();
  });

  it('counts every open case of the user and their documents, past the first page of cases', async () => {
    // 202 open cases of the admin (pages of 200 and 2), each with two documents.
    const cases = Array.from({ length: 202 }, (_, index) =>
      makeCaseSummary({ id: `c-${index}`, title: `Ügy ${index}`, document_count: 2 }),
    );
    const api = installFetchMock()
      .on('GET', '/api/meta', makeMeta())
      .on('GET', '/api/taxonomy', makeTaxonomy())
      .on('GET', '/api/admin/usage', USAGE)
      .on('GET', '/api/cases', (request) => {
        const offset = Number(request.url.searchParams.get('offset'));
        const limit = Number(request.url.searchParams.get('limit'));
        return jsonResponse({ items: cases.slice(offset, offset + limit), total: cases.length });
      });
    render(makeAdmin());
    expect(await screen.findByText('202')).toBeInTheDocument(); // my open cases
    expect(screen.getByText('404')).toBeInTheDocument(); // documents in them
    const calls = api.callsTo('GET', '/api/cases');
    expect(calls.map((call) => call.url.searchParams.get('offset'))).toEqual(['0', '200']);
    for (const call of calls) {
      // Only the admin's own cases (not a first page of every firm case), open, at the largest page size.
      expect(call.url.searchParams.get('mine')).toBe('true');
      expect(call.url.searchParams.get('status')).toBe('open');
      expect(call.url.searchParams.get('limit')).toBe('200');
    }
    expect(screen.getAllByTestId('case-card')).toHaveLength(9);
  });

  it('tells assistants in English to ask a colleague, and lawyers that they can create a case', async () => {
    await setLanguage('en');
    installFetchMock()
      .on('GET', '/api/meta', makeMeta())
      .on('GET', '/api/cases', { items: [], total: 0 });
    const { unmount } = render(makeMe({ role: 'assistant', locale: 'en' }));
    expect(await screen.findByText('Ask a colleague to add you to an existing case.')).toBeInTheDocument();
    expect(screen.queryByText(/Create a new case/)).not.toBeInTheDocument();
    unmount();

    render(makeMe({ role: 'lawyer', locale: 'en' }));
    expect(
      await screen.findByText('Create a new case, or ask a colleague to add you to an existing case.'),
    ).toBeInTheDocument();
    expect(screen.getAllByRole('button', { name: 'New case' })).toHaveLength(2);
  });
});
