/**
 * Rendering helpers for component tests.
 *
 * ```tsx
 * const api = installFetchMock();
 * const { user, queryClient } = renderWithProviders(<CasesPage />, {
 *   route: '/cases',
 *   me: makeMe(),                         // seeded auth state (default: null = signed out)
 *   routes: [{ path: '/login', element: <div>LOGIN</div> }],   // extra routes (redirect targets)
 * });
 * expect(await screen.findByText('Ügyek')).toBeInTheDocument();
 * ```
 * Providers match production (i18n, Mantine theme with `env="test"` — no transitions, no
 * portals — React Query, modals, notifications, AuthProvider) with a memory router. The UI
 * language is Hungarian (setup.ts switches to `hu` before each test; the app itself defaults to
 * English). Use `<LocationDisplay />` (testid `location`) to assert redirects.
 */
import { MantineProvider } from '@mantine/core';
import { ModalsProvider } from '@mantine/modals';
import { Notifications } from '@mantine/notifications';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { render, type RenderResult } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import type { ReactElement, ReactNode } from 'react';
import { I18nextProvider } from 'react-i18next';
import { createMemoryRouter, RouterProvider, useLocation, type RouteObject } from 'react-router';
import { authKeys } from '../api/auth';
import type { Me } from '../api/types';
import { AuthProvider } from '../auth/AuthProvider';
import i18n from '../i18n';
import { theme } from '../theme';

/** QueryClient for tests: no retries, no garbage collection during a test. */
export function createTestQueryClient(): QueryClient {
  return new QueryClient({
    defaultOptions: {
      queries: { retry: false, gcTime: Infinity, refetchOnWindowFocus: false },
      mutations: { retry: false },
    },
  });
}

export function TestProviders({ children, queryClient }: { children: ReactNode; queryClient: QueryClient }) {
  return (
    <I18nextProvider i18n={i18n}>
      <MantineProvider theme={theme} env="test">
        <QueryClientProvider client={queryClient}>
          <ModalsProvider>
            <Notifications />
            <AuthProvider>{children}</AuthProvider>
          </ModalsProvider>
        </QueryClientProvider>
      </MantineProvider>
    </I18nextProvider>
  );
}

export interface RenderWithRouterOptions {
  /** Initial URL (default `/`). */
  route?: string;
  /**
   * Seeded `me` query data: a user, `null` (signed out, default) or `'fetch'` to leave the
   * cache empty so `GET /api/auth/me` is actually requested (mock it!).
   */
  me?: Me | null | 'fetch';
  queryClient?: QueryClient;
}

export interface RenderWithRouterResult extends RenderResult {
  user: ReturnType<typeof userEvent.setup>;
  queryClient: QueryClient;
  router: ReturnType<typeof createMemoryRouter>;
}

/** Renders a full route table inside the test providers. */
export function renderWithRouter(routes: RouteObject[], options: RenderWithRouterOptions = {}): RenderWithRouterResult {
  const queryClient = options.queryClient ?? createTestQueryClient();
  const me = options.me === undefined ? null : options.me;
  if (me !== 'fetch') queryClient.setQueryData(authKeys.me, me);
  const router = createMemoryRouter(routes, { initialEntries: [options.route ?? '/'] });
  const user = userEvent.setup();
  const result = render(
    <TestProviders queryClient={queryClient}>
      <RouterProvider router={router} />
    </TestProviders>,
  );
  return { ...result, user, queryClient, router };
}

export interface RenderWithProvidersOptions extends RenderWithRouterOptions {
  /** Route pattern the element is mounted at (default `*`), e.g. `/cases/:caseId/:tab?`. */
  path?: string;
  /** Additional routes, typically redirect targets rendering a marker element. */
  routes?: RouteObject[];
}

/** Renders one element at `path` (default: every URL) with all providers and a memory router. */
export function renderWithProviders(ui: ReactElement, options: RenderWithProvidersOptions = {}): RenderWithRouterResult {
  const { path = '*', routes = [], ...rest } = options;
  return renderWithRouter([...routes, { path, element: ui }], rest);
}

/** Renders the current location (`pathname + search`) for redirect assertions. */
export function LocationDisplay() {
  const location = useLocation();
  return <div data-testid="location">{`${location.pathname}${location.search}`}</div>;
}
