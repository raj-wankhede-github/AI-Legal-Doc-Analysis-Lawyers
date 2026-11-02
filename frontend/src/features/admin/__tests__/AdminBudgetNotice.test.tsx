import { screen, waitFor, within } from '@testing-library/react';
import type { QueryClient } from '@tanstack/react-query';
import type { RouteObject } from 'react-router';
import { describe, expect, it } from 'vitest';
import { adminKeys, type UsageBudget } from '../../../api/admin';
import type { Me } from '../../../api/types';
import { setLanguage } from '../../../i18n';
import { AppLayout } from '../../../layout/AppLayout';
import { installFetchMock, type FetchMock } from '../../../test/fetchMock';
import { makeAdmin, makeMe, makeMeta } from '../../../test/fixtures';
import { renderWithRouter } from '../../../test/utils';
import { makeUsageReport, plain } from './adminFixtures';

// The notice sits in the page layout, so it is tested there: above every page, for administrators only.
const routes: RouteObject[] = [
  {
    path: '/',
    element: <AppLayout />,
    children: [
      { index: true, element: <div>HOME CONTENT</div> },
      { path: 'cases/:caseId', element: <div>CASE CONTENT</div> },
    ],
  },
];

/** The `budget` block as the server sends it: `exceeded` once the spend reaches the budget. */
function budget(monthly: number | null, spent: number): UsageBudget {
  return {
    monthly_usd: monthly,
    spent_this_month_usd: spent,
    remaining_usd: monthly === null ? null : Math.max(0, monthly - spent),
    exceeded: monthly !== null && spent >= monthly,
  };
}

function setup(usageBudget: UsageBudget): FetchMock {
  return installFetchMock()
    .on('GET', '/api/meta', makeMeta())
    .on('GET', '/api/admin/usage', makeUsageReport({ budget: usageBudget }));
}

function render(me: Me, route = '/') {
  return renderWithRouter(routes, { route, me });
}

/** Waits until the usage report has arrived, so that a missing notice is not just a pending one. */
async function usageLoaded(api: FetchMock, queryClient: QueryClient): Promise<void> {
  await waitFor(() => expect(api.callsTo('GET', '/api/admin/usage')).toHaveLength(1));
  await waitFor(() => expect(queryClient.getQueryData(adminKeys.currentMonthUsage)).toBeDefined());
}

describe('AdminBudgetNotice', () => {
  it('shows an administrator nothing at 89% of the budget', async () => {
    const api = setup(budget(100, 89));
    const { queryClient } = render(makeAdmin());
    expect(await screen.findByText('HOME CONTENT')).toBeInTheDocument();
    await usageLoaded(api, queryClient);
    expect(screen.queryByTestId('admin-budget-notice')).not.toBeInTheDocument();
  });

  it('warns an administrator from 90%, on every page, with links to the usage page and the budget setting', async () => {
    const api = setup(budget(100, 90));
    const { router } = render(makeAdmin());
    const notice = await screen.findByTestId('admin-budget-notice');
    expect(notice).toHaveAttribute('data-notice', 'nearly_used');
    expect(notice).toHaveAttribute('role', 'status');
    expect(within(notice).getByText('A havi MI-költségkeret hamarosan elfogy')).toBeInTheDocument();
    expect(plain(notice.textContent)).toContain(
      'Az e havi MI-költségkeret 90%-a már fel van használva (90,00 USD / 100,00 USD).',
    );
    expect(within(notice).getByRole('link', { name: 'Használat és költségek' })).toHaveAttribute('href', '/admin/usage');
    expect(within(notice).getByRole('link', { name: 'Keret módosítása' })).toHaveAttribute('href', '/admin/settings');

    await router.navigate('/cases/case-1');
    expect(await screen.findByText('CASE CONTENT')).toBeInTheDocument();
    expect(screen.getByTestId('admin-budget-notice')).toHaveAttribute('data-notice', 'nearly_used');
    expect(api.callsTo('GET', '/api/admin/usage')).toHaveLength(1); // the report is not requested again
  });

  it('never says 100% before the budget is used up', async () => {
    setup(budget(100, 99.99));
    render(makeAdmin());
    const notice = await screen.findByTestId('admin-budget-notice');
    expect(notice).toHaveAttribute('data-notice', 'nearly_used');
    expect(plain(notice.textContent)).toContain('99%-a');
  });

  it('tells an administrator at 100% that new AI work is refused, and goes once the budget is raised', async () => {
    const api = setup(budget(100, 100));
    const { queryClient } = render(makeAdmin());
    const notice = await screen.findByTestId('admin-budget-notice');
    expect(notice).toHaveAttribute('data-notice', 'used_up');
    expect(notice).toHaveAttribute('role', 'alert');
    expect(within(notice).getByText('A havi MI-költségkeret elfogyott')).toBeInTheDocument();
    expect(plain(notice.textContent)).toContain('Ebben a hónapban felhasználva: 100,00 USD / 100,00 USD.');
    expect(plain(notice.textContent)).toContain('új MI-feladatait');
    expect(within(notice).getByRole('link', { name: 'Keret módosítása' })).toHaveAttribute('href', '/admin/settings');

    // Saving the firm settings invalidates every usage query (`useUpdateFirmSettings`); this one follows.
    api.on('GET', '/api/admin/usage', makeUsageReport({ budget: budget(200, 100) }));
    await queryClient.invalidateQueries({ queryKey: adminKeys.usageAll });
    await waitFor(() => expect(screen.queryByTestId('admin-budget-notice')).not.toBeInTheDocument());
  });

  it('shows English administrators the amounts in rupees', async () => {
    await setLanguage('en');
    setup(budget(50, 45));
    render(makeAdmin({ locale: 'en' }));
    const notice = await screen.findByTestId('admin-budget-notice');
    // US$45 of US$50 at the default rate of 95.95.
    await waitFor(() =>
      expect(plain(notice.textContent)).toContain("90% of this month's AI budget is used (₹4,317.75 of ₹4,797.50)."),
    );
    expect(within(notice).getByText('The monthly AI budget is nearly used up')).toBeInTheDocument();
    expect(notice).not.toHaveTextContent(/US\$|USD/);
  });

  it.each([
    ['without a budget (unlimited)', budget(null, 5_000)],
    ['with a budget of 0 (AI switched off on purpose)', budget(0, 0)],
  ])('shows an administrator nothing %s', async (_case, usageBudget) => {
    const api = setup(usageBudget);
    const { queryClient } = render(makeAdmin());
    await usageLoaded(api, queryClient);
    expect(screen.queryByTestId('admin-budget-notice')).not.toBeInTheDocument();
  });

  it.each([
    ['a lawyer', makeMe({ role: 'lawyer' }), 1],
    ['an assistant', makeMe({ role: 'assistant' }), 1],
    ['an administrator who still has to set up two-step verification', makeAdmin({ mfa_enrollment_required: true }), 0],
  ])('shows %s nothing and makes no admin request', async (_who, me, metaCalls) => {
    const api = setup(budget(100, 100));
    render(me);
    expect(await screen.findByText('HOME CONTENT')).toBeInTheDocument();
    // The layout's own request has been made (only fully signed-in users fetch /api/meta).
    await waitFor(() => expect(api.callsTo('GET', '/api/meta')).toHaveLength(metaCalls));
    expect(screen.queryByTestId('admin-budget-notice')).not.toBeInTheDocument();
    expect(api.calls.filter((call) => call.path.startsWith('/api/admin/'))).toEqual([]);
  });
});
