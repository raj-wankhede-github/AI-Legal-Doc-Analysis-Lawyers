import { screen, waitFor, within } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import type { UsageBudget, UsageReport } from '../../api/admin';
import type { Locale } from '../../api/types';
import { CASE_ID, makeUsageReport, plain } from '../../features/admin/__tests__/adminFixtures';
import i18n from '../../i18n';
import { pickDay } from '../../test/dates';
import { errorResponse, installFetchMock, jsonResponse, type FetchMock } from '../../test/fetchMock';
import { makeAdmin, makeMeta } from '../../test/fixtures';
import { renderWithProviders } from '../../test/utils';
import AdminUsagePage from '../AdminUsagePage';

/** ResizeObserver that reports a real size, so recharts' ResponsiveContainer renders the SVG. */
class SizedResizeObserver implements ResizeObserver {
  private readonly callback: ResizeObserverCallback;
  constructor(callback: ResizeObserverCallback) {
    this.callback = callback;
  }
  observe(target: Element): void {
    const entry = { target, contentRect: { width: 800, height: 260 } } as unknown as ResizeObserverEntry;
    queueMicrotask(() => this.callback([entry], this));
  }
  unobserve(): void {}
  disconnect(): void {}
}

function setup(report: UsageReport = makeUsageReport()): FetchMock {
  return installFetchMock()
    .on('GET', '/api/meta', makeMeta())
    .on('GET', '/api/admin/usage', () => jsonResponse(report));
}

function render() {
  return renderWithProviders(<AdminUsagePage />, { me: makeAdmin() });
}

function lastUsageQuery(api: FetchMock): Record<string, string> {
  const calls = api.callsTo('GET', '/api/admin/usage');
  return Object.fromEntries(calls[calls.length - 1]?.url.searchParams ?? []);
}

beforeEach(() => {
  vi.useFakeTimers({ toFake: ['Date'] });
  vi.setSystemTime(new Date('2026-10-17T10:00:00Z'));
  vi.stubGlobal('ResizeObserver', SizedResizeObserver);
});

afterEach(() => {
  vi.useRealTimers();
});

describe('AdminUsagePage', () => {
  it('loads this month by default and renders KPI tiles, budget, charts and tables', async () => {
    const api = setup();
    render();
    expect(screen.getByRole('heading', { level: 2, name: 'Használat és költségek' })).toBeInTheDocument();
    expect(screen.getByLabelText('Időszak')).toHaveValue('this_month');

    expect(plain((await screen.findByTestId('kpi-cost-value')).textContent)).toBe('12,35 USD');
    expect(lastUsageQuery(api)).toEqual({ from: '2026-10-01', to: '2026-10-17' });
    expect(screen.getByTestId('kpi-runs-value')).toHaveTextContent('42');
    expect(plain(screen.getByTestId('kpi-input_tokens-value').textContent)).toBe('1 234 567');
    expect(plain(screen.getByTestId('kpi-output_tokens-value').textContent)).toBe('89 012');
    expect(plain(screen.getByTestId('kpi-cache_read_tokens-value').textContent)).toBe('456 789');
    expect(screen.getByTestId('kpi-errors-value')).toHaveTextContent('3');
    expect(plain(screen.getByTestId('usage-period').textContent)).toBe('2026. okt. 1. – 2026. okt. 17. (UTC)');

    // Budget: 50 of 100 USD.
    const budget = screen.getByTestId('budget-card');
    expect(plain(budget.textContent)).toContain('50,00 USD / 100,00 USD');
    expect(budget).toHaveTextContent('A keret 50%-a felhasználva');
    expect(within(budget).getByRole('link', { name: 'Keret módosítása' })).toHaveAttribute('href', '/admin/settings');

    // Daily bar chart (recharts renders once the container has a size).
    const byDay = screen.getByTestId('usage-by-day-chart');
    expect(byDay).toHaveAccessibleName('Napi bontás diagram, 3 nap');
    await waitFor(() => expect(byDay.querySelectorAll('.recharts-bar-rectangle').length).toBeGreaterThan(0));

    // Donut by purpose + legend with translated purposes and shares.
    const donut = screen.getByTestId('usage-by-purpose-chart');
    await waitFor(() => expect(donut.querySelectorAll('.recharts-pie-sector').length).toBe(3));
    const legend = screen.getByTestId('usage-by-purpose-legend');
    const facts = within(legend).getByText('Elemzés – tények és felek').closest('tr');
    expect(facts).toHaveTextContent('49%');
    expect(within(legend).getByText('Kérdés-válasz')).toBeInTheDocument();
    expect(within(legend).getByText('Tervezet generálása')).toBeInTheDocument();

    // By user / by case.
    const byUser = screen.getByTestId('usage-by-user');
    expect(within(byUser).getByText('Dr. Szabó Péter')).toBeInTheDocument();
    expect(within(byUser).getByText('Rendszer / törölt felhasználó')).toBeInTheDocument();
    const byCase = screen.getByTestId('usage-by-case');
    expect(within(byCase).getByRole('link', { name: 'Építő-Mester Kft. kontra Lakóház Beruházó Zrt.' })).toHaveAttribute(
      'href',
      `/cases/${CASE_ID}`,
    );
    expect(within(byCase).getByText('Ügyhöz nem köthető')).toBeInTheDocument();

    // Recent calls with status badges, error codes and small costs.
    const rows = screen.getAllByTestId('usage-call-row');
    expect(rows).toHaveLength(2);
    expect(within(rows[0]!).getByText('Rendben')).toBeInTheDocument();
    expect(plain(rows[0]!.textContent)).toContain('0,1235 USD');
    expect(plain(rows[0]!.textContent)).toContain('12,4 s');
    expect(within(rows[1]!).getByText('Elutasítva')).toBeInTheDocument();
    expect(within(rows[1]!).getByTestId('usage-error-code')).toHaveTextContent('ai_refused');
    expect(plain(rows[1]!.textContent)).toContain('< 0,0001 USD');
    expect(within(rows[1]!).getByText('Rendszer')).toBeInTheDocument();
    // Hungarian keeps US$, so there is no rupee rate hint.
    expect(screen.queryByTestId('usage-rate-hint')).not.toBeInTheDocument();
  });

  it.each<Locale>(['en', 'hi', 'mr'])('[%s] shows every amount in rupees at the rate and names the rate', async (locale) => {
    await i18n.changeLanguage(locale);
    setup();
    renderWithProviders(<AdminUsagePage />, { me: makeAdmin({ locale }) });
    // US$12.3456 × 95.95.
    expect((await screen.findByTestId('kpi-cost-value')).textContent).toBe('₹1,184.56');
    expect(screen.getByTestId('budget-card')).toHaveTextContent('₹4,797.50 / ₹9,595.00');
    expect(screen.getByTestId('budget-card')).toHaveTextContent('₹4,797.50');
    const rows = screen.getAllByTestId('usage-call-row');
    expect(rows[0]).toHaveTextContent('₹11.85');
    expect(rows[1]).toHaveTextContent('< ₹0.01');
    expect(screen.getByTestId('usage-by-purpose-legend')).toHaveTextContent('₹575.70');
    expect(screen.getByTestId('usage-by-case')).toHaveTextContent('₹1,055.45');
    expect(screen.getByTestId('usage-rate-hint')).toHaveTextContent('₹95.95');
    // No US$ amount (the rate hint names US$1, the billing currency).
    expect(document.body).not.toHaveTextContent(/\$\d+\.\d|USD/);
  });

  it('[en] waits for the rupee rate instead of showing US$ first', async () => {
    await i18n.changeLanguage('en');
    installFetchMock()
      .on('GET', '/api/meta', () => new Promise<Response>(() => {}))
      .on('GET', '/api/admin/usage', () => jsonResponse(makeUsageReport()));
    renderWithProviders(<AdminUsagePage />, { me: makeAdmin({ locale: 'en' }) });
    expect(await screen.findByTestId('usage-loading')).toBeInTheDocument();
    await new Promise((resolve) => setTimeout(resolve, 50));
    expect(screen.queryByTestId('kpi-cost-value')).not.toBeInTheDocument();
    expect(document.body).not.toHaveTextContent(/US\$|USD/);
  });

  it('does not force the recent calls table wider than its card on a 1366 px desktop', async () => {
    setup();
    render();
    const scroll = await screen.findByTestId('usage-recent-scroll');
    // Mantine writes the minimum as `calc(<n>rem * var(--mantine-scale))` (1 rem = 16 px).
    const minWidth = /^calc\(([\d.]+)rem/.exec(scroll.style.getPropertyValue('--table-min-width'));
    expect(minWidth).not.toBeNull();
    // The card's content is about 1016 px wide at 1366 px (1090 px at 1440 px); a minimum of 1180 px
    // cut off the Cost and Latency columns on every desktop narrower than about 1530 px.
    expect(Number(minWidth![1]) * 16).toBeLessThanOrEqual(960);
    // Narrow cell padding (8 px instead of 10 px) lets the Hungarian headers fit at 1366 px as well.
    const table = within(screen.getByTestId('usage-recent')).getByRole('table');
    expect(table.style.getPropertyValue('--table-horizontal-spacing')).toBe('calc(0.5rem * var(--mantine-scale))');
  });

  it.each([
    [50, 'ok', 'teal', 'Rendben'],
    [74.99, 'ok', 'teal', 'Rendben'],
    [75, 'warning', 'orange', '75% felett'],
    [89, 'warning', 'orange', '75% felett'],
    [90, 'critical', 'red', '90% felett'],
    [99, 'critical', 'red', '90% felett'],
  ])('colours the budget bar at %s %% as %s', async (spent, level, color, label) => {
    setup(makeUsageReport({ budget: { monthly_usd: 100, spent_this_month_usd: spent, remaining_usd: 100 - spent, exceeded: false } }));
    render();
    const budget = await screen.findByTestId('budget-card');
    expect(budget).toHaveAttribute('data-level', level);
    expect(screen.getByTestId('budget-progress')).toHaveAttribute('data-color', color);
    expect(screen.getByTestId('budget-level')).toHaveTextContent(label);
    expect(screen.queryByText(/A keret elfogyott/)).not.toBeInTheDocument();
  });

  it.each<[string, UsageBudget, string]>([
    ['exceeded', { monthly_usd: 100, spent_this_month_usd: 120, remaining_usd: 0, exceeded: true }, 'A keret elfogyott – az új MI-feladatokat a rendszer elutasítja.'],
    ['unlimited', { monthly_usd: null, spent_this_month_usd: 3, remaining_usd: null, exceeded: false }, 'Nincs beállítva havi keret (korlátlan).'],
    ['disabled', { monthly_usd: 0, spent_this_month_usd: 0, remaining_usd: 0, exceeded: true }, 'Az MI-funkciók le vannak tiltva (0 USD-s keret).'],
  ])('explains the %s budget state', async (_name, budget, text) => {
    setup(makeUsageReport({ budget }));
    render();
    expect(await screen.findByText(text)).toBeInTheDocument();
  });

  it('switches presets and rejects an inverted custom period before querying', async () => {
    const api = setup();
    const { user } = render();
    await screen.findByTestId('kpi-cost-value');

    await user.selectOptions(screen.getByLabelText('Időszak'), 'last_month');
    await waitFor(() => expect(lastUsageQuery(api)).toEqual({ from: '2026-09-01', to: '2026-09-30' }));

    await user.selectOptions(screen.getByLabelText('Időszak'), 'custom');
    const form = screen.getByRole('form', { name: 'Egyéni időszak' });
    const callsBefore = api.callsTo('GET', '/api/admin/usage').length;
    await pickDay(user, within(form).getByLabelText('Kezdőnap'), '2026-09-20');
    await pickDay(user, within(form).getByLabelText('Záró nap'), '2026-09-10');
    await user.click(within(form).getByRole('button', { name: 'Alkalmaz' }));
    expect(await screen.findByText('A kezdőnap nem lehet későbbi a záró napnál.')).toBeInTheDocument();
    expect(api.callsTo('GET', '/api/admin/usage')).toHaveLength(callsBefore);
  });

  it('rejects a custom period over 366 days and queries a valid one', async () => {
    const api = setup();
    const { user } = render();
    await screen.findByTestId('kpi-cost-value');

    // The custom period starts as this month (2026-10-01 to 2026-10-17).
    await user.selectOptions(screen.getByLabelText('Időszak'), 'custom');
    const form = screen.getByRole('form', { name: 'Egyéni időszak' });
    const callsBefore = api.callsTo('GET', '/api/admin/usage').length;
    await pickDay(user, within(form).getByLabelText('Kezdőnap'), '2025-09-01');
    await user.click(within(form).getByRole('button', { name: 'Alkalmaz' }));
    expect(await screen.findByText('Az időszak legfeljebb 366 nap lehet.')).toBeInTheDocument();
    expect(api.callsTo('GET', '/api/admin/usage')).toHaveLength(callsBefore);

    await pickDay(user, within(form).getByLabelText('Kezdőnap'), '2026-09-15');
    await user.click(within(form).getByRole('button', { name: 'Alkalmaz' }));
    await waitFor(() => expect(lastUsageQuery(api)).toEqual({ from: '2026-09-15', to: '2026-10-17' }));
    expect(screen.queryByRole('alert')).not.toBeInTheDocument();
  });

  it('shows the split by number of calls when the period cost is zero (demo mode)', async () => {
    setup(
      makeUsageReport({
        by_purpose: [
          { purpose: 'qa', cost_usd: 0, runs: 3 },
          { purpose: 'analysis.issues', cost_usd: 0, runs: 1 },
        ],
      }),
    );
    render();
    expect(await screen.findByText(/a megoszlás a hívások száma szerint látható/)).toBeInTheDocument();
    const legend = screen.getByTestId('usage-by-purpose-legend');
    expect(within(legend).getByText('Kérdés-válasz').closest('tr')).toHaveTextContent('75%');
  });

  it('shows the share of cut-off answers per AI feature', async () => {
    setup(
      makeUsageReport({
        by_feature: [
          { feature: 'analysis', runs: 8, truncated: 2 },
          { feature: 'draft', runs: 300, truncated: 1 },
          { feature: 'qa', runs: 25, truncated: 0 },
        ],
      }),
    );
    renderWithProviders(<AdminUsagePage />, { me: makeAdmin({ locale: 'en' }) });
    const card = await screen.findByTestId('usage-by-feature');
    expect(within(card).getByRole('heading', { name: 'Cut-off answers by feature' })).toBeInTheDocument();
    const rows = within(card).getAllByTestId('usage-feature-row');
    expect(rows.map((row) => row.dataset.feature)).toEqual(['analysis', 'draft', 'qa']);
    expect(rows.map((row) => Array.from(row.querySelectorAll('td'), (cell) => cell.textContent))).toEqual([
      ['Guided analysis', '8', '2', '25%'],
      ['Draft generation', '300', '1', '<1%'],
      ['Questions and answers', '25', '0', '0%'],
    ]);
  });

  it('says so when no feature has calls in the period', async () => {
    setup(makeUsageReport({ by_feature: [] }));
    render();
    const card = await screen.findByTestId('usage-by-feature');
    expect(within(card).getByRole('heading', { name: 'Csonkolt válaszok funkciónként' })).toBeInTheDocument();
    expect(card).toHaveTextContent('Ebben az időszakban nem volt MI-használat.');
  });

  it.each<[Locale, string, RegExp]>([
    ['hu', 'claude-opus-5-5 (illusztratív)', /illustrative/],
    ['en', 'claude-opus-5-5 (illustrative)', /illusztratív/],
  ])(
    "[%s] labels the seed's illustrative usage rows in the interface language, whichever label is stored",
    async (locale, shown, absent) => {
      await i18n.changeLanguage(locale);
      const [first, second] = makeUsageReport().recent;
      setup(
        makeUsageReport({
          recent: [
            { ...first!, model: 'claude-opus-5-5 (illustrative)' },
            // Databases seeded before 2026-10-21 store the Hungarian label.
            { ...second!, model: 'claude-opus-5-5 (illusztratív)' },
            { ...first!, id: '77777777-7777-4777-8777-777777777703', model: 'demo' },
          ],
        }),
      );
      renderWithProviders(<AdminUsagePage />, { me: makeAdmin({ locale }) });
      const rows = await screen.findAllByTestId('usage-call-row');
      expect(rows).toHaveLength(3);
      expect(within(rows[0]!).getByText(shown)).toBeInTheDocument();
      expect(within(rows[1]!).getByText(shown)).toBeInTheDocument();
      expect(within(rows[2]!).getByText('demo')).toBeInTheDocument();
      expect(screen.getByTestId('usage-recent')).not.toHaveTextContent(absent);
    },
  );

  it('translates server errors', async () => {
    installFetchMock().on('GET', '/api/admin/usage', () =>
      errorResponse(422, 'invalid_period', { details: { fields: { from: ['invalid_date'] } } }),
    );
    render();
    const alert = await screen.findByRole('alert');
    expect(alert).toHaveTextContent('A használati adatokat nem sikerült betölteni.');
    expect(alert).toHaveTextContent('Érvénytelen időszak.');
  });

  it('offers a CSV export of the selected period and downloads it (FU-37)', async () => {
    const api = setup();
    api.on(
      'GET',
      '/api/admin/usage/export.csv',
      () =>
        new Response('﻿created_at,case_id\r\n', {
          status: 200,
          headers: {
            'Content-Type': 'text/csv; charset=utf-8',
            'Content-Disposition': 'attachment; filename="verdictum-ai-usage-20260901-20260930.csv"',
            'X-Total-Count': '1',
            'X-Export-Truncated': 'false',
          },
        }),
    );
    const { user } = render();
    await screen.findByTestId('kpi-cost-value');
    const link = screen.getByRole('link', { name: 'CSV exportálás' });
    expect(link).toHaveAttribute('href', '/api/admin/usage/export.csv?from=2026-10-01&to=2026-10-17');

    await user.selectOptions(screen.getByLabelText('Időszak'), 'last_month');
    await waitFor(() =>
      expect(link).toHaveAttribute('href', '/api/admin/usage/export.csv?from=2026-09-01&to=2026-09-30'),
    );
    const clickSpy = vi.spyOn(HTMLAnchorElement.prototype, 'click').mockImplementation(() => {});
    await user.click(link);
    await waitFor(() => expect(api.callsTo('GET', '/api/admin/usage/export.csv')).toHaveLength(1));
    expect(api.callsTo('GET', '/api/admin/usage/export.csv')[0]?.url.search).toBe('?from=2026-09-01&to=2026-09-30');
    expect(await screen.findByText('Az MI-használat CSV-fájlja letöltve.')).toBeInTheDocument();
    expect(clickSpy).toHaveBeenCalled();
  });

  it('warns about a truncated usage export and reports export errors', async () => {
    const api = setup();
    api.once(
      'GET',
      '/api/admin/usage/export.csv',
      () =>
        new Response('x\r\n', {
          status: 200,
          headers: { 'Content-Type': 'text/csv', 'X-Export-Truncated': 'true', 'X-Total-Count': '150000' },
        }),
    );
    vi.spyOn(HTMLAnchorElement.prototype, 'click').mockImplementation(() => {});
    const { user } = render();
    await screen.findByTestId('kpi-cost-value');
    await user.click(screen.getByRole('link', { name: 'CSV exportálás' }));
    expect(await screen.findByText(/nem tartalmaz minden hívást/)).toBeInTheDocument();

    api.on('GET', '/api/admin/usage/export.csv', () => errorResponse(429, 'rate_limited'));
    await user.click(screen.getByRole('link', { name: 'CSV exportálás' }));
    expect(await screen.findByText('A CSV-exportálás nem sikerült')).toBeInTheDocument();
  });

  it('[en] names the usage export and says that its amounts are in USD', async () => {
    setup();
    renderWithProviders(<AdminUsagePage />, { me: makeAdmin({ locale: 'en' }) });
    await screen.findByTestId('kpi-cost-value');
    expect(screen.getByRole('link', { name: 'Export CSV' })).toHaveAttribute(
      'href',
      '/api/admin/usage/export.csv?from=2026-10-01&to=2026-10-17',
    );
    expect(i18n.t('admin:usage.export_hint', { lng: 'en' })).toContain('USD');
  });

  it('marks batch calls in the recent calls', async () => {
    const report = makeUsageReport();
    const [first, second] = report.recent;
    setup({ ...report, recent: [{ ...first!, purpose: 'draft.generate', batch: true }, second!] });
    render();
    const rows = await screen.findAllByTestId('usage-call-row');
    expect(within(rows[0]!).getByTestId('usage-call-batch')).toHaveTextContent('Köteg');
    expect(within(rows[1]!).queryByTestId('usage-call-batch')).not.toBeInTheDocument();
  });
});
