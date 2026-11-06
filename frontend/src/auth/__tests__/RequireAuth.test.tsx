import { act, render, screen, waitFor } from '@testing-library/react';
import { createMemoryRouter, RouterProvider, type RouteObject } from 'react-router';
import { describe, expect, it } from 'vitest';
import { authKeys, markSignedOutHere, rememberShownUser } from '../../api/auth';
import { AUTH_INVALID_EVENT, AUTH_REFRESH_EVENT } from '../../api/client';
import { errorResponse, installFetchMock } from '../../test/fetchMock';
import { makeAdmin, makeMe, makeMfaPendingMe } from '../../test/fixtures';
import { stubNavigationType, unstubNavigationType } from '../../test/navigation';
import { createTestQueryClient, LocationDisplay, renderWithRouter, TestProviders } from '../../test/utils';
import { RequireAuth } from '../RequireAuth';
import { RequireRole } from '../RequireRole';

const routes: RouteObject[] = [
  { path: '/login', element: <LocationDisplay /> },
  { path: '/login/mfa', element: <LocationDisplay /> },
  {
    element: <RequireAuth />,
    children: [
      { path: '/cases/:caseId', element: <div>PROTECTED CASE</div> },
      { path: '/account/security', element: <div>ACCOUNT SECURITY</div> },
      {
        element: <RequireRole roles={['admin']} />,
        children: [{ path: '/admin/users', element: <div>ADMIN AREA</div> }],
      },
    ],
  },
];

describe('RequireAuth', () => {
  it('redirects anonymous visitors to /login with the return path', async () => {
    installFetchMock();
    renderWithRouter(routes, { route: '/cases/7?tab=x', me: null });
    expect(await screen.findByTestId('location')).toHaveTextContent('/login?next=%2Fcases%2F7%3Ftab%3Dx');
    expect(screen.queryByText('PROTECTED CASE')).not.toBeInTheDocument();
  });

  it('sends a tab that signed out itself to /login without the page it was on', async () => {
    installFetchMock();
    const queryClient = createTestQueryClient();
    markSignedOutHere(queryClient, makeMe().id);
    const { router } = renderWithRouter(routes, { route: '/cases/7?tab=x', me: null, queryClient });
    await waitFor(() => expect(screen.getByTestId('location')).toHaveTextContent(/^\/login$/));
    expect(router.state.location.search).toBe('');
    expect(screen.queryByText('PROTECTED CASE')).not.toBeInTheDocument();
  });

  it('sends a later page load reached with Back after that sign-out to /login without the page', async () => {
    installFetchMock();
    markSignedOutHere(createTestQueryClient(), makeMe().id);
    stubNavigationType('back_forward');
    try {
      const { router } = renderWithRouter(routes, { route: '/cases/7?tab=x', me: null, queryClient: createTestQueryClient() });
      await waitFor(() => expect(screen.getByTestId('location')).toHaveTextContent(/^\/login$/));
      expect(router.state.location.search).toBe('');
    } finally {
      unstubNavigationType();
    }
  });

  it('keeps the return path of a link typed or pasted into the tab after that sign-out', async () => {
    installFetchMock();
    markSignedOutHere(createTestQueryClient(), makeMe().id);
    stubNavigationType('navigate');
    try {
      renderWithRouter(routes, { route: '/cases/7', me: null, queryClient: createTestQueryClient() });
      expect(await screen.findByTestId('location')).toHaveTextContent('/login?next=%2Fcases%2F7');
    } finally {
      unstubNavigationType();
    }
  });

  it('redirects again when Back reaches a guarded page before the sign-in page has rendered (OB-21)', async () => {
    installFetchMock();
    const queryClient = createTestQueryClient();
    queryClient.setQueryData(authKeys.me, makeMe());
    // The sign-in page is still loading (its code-split module, slow in WebKit): it suspends, and the router's
    // transition keeps the guarded page's tree, the guard's redirect included, on screen meanwhile.
    const loading = new Promise<never>(() => undefined);
    function LoadingSignInPage(): never {
      throw loading;
    }
    // One route for a case and its tabs, as in the application: Back from a tab keeps the same tree.
    const router = createMemoryRouter(
      [
        { path: '/login', element: <LoadingSignInPage /> },
        { element: <RequireAuth />, children: [{ path: '/cases/:caseId/:tab?', element: <div>PROTECTED CASE</div> }] },
      ],
      { initialEntries: ['/cases/7', '/cases/7/documents'], initialIndex: 1 },
    );
    render(
      <TestProviders queryClient={queryClient}>
        <RouterProvider router={router} />
      </TestProviders>,
    );
    expect(await screen.findByText('PROTECTED CASE')).toBeInTheDocument();
    // Signed out here (useLogout): the guard sends the tab to /login, whose page is still loading.
    act(() => {
      markSignedOutHere(queryClient, makeMe().id);
      queryClient.setQueryData(authKeys.me, null);
    });
    await waitFor(() => expect(router.state.location.pathname).toBe('/login'));
    const signInEntry = router.state.location.key;
    // Back before the sign-in page shows: the guard must redirect again, not leave a blank page at /cases/7.
    await act(async () => {
      await router.navigate(-1);
    });
    await waitFor(() => {
      expect(router.state.location.pathname).toBe('/login');
      expect(router.state.location.key).not.toBe(signInEntry);
    });
    expect(router.state.location.search).toBe('');
  });

  it('keeps the return path again once a user was shown after that sign-out', async () => {
    installFetchMock();
    const queryClient = createTestQueryClient();
    markSignedOutHere(queryClient, makeMe().id);
    rememberShownUser(queryClient, makeAdmin().id);
    renderWithRouter(routes, { route: '/cases/7', me: null, queryClient });
    expect(await screen.findByTestId('location')).toHaveTextContent('/login?next=%2Fcases%2F7');
  });

  it('redirects MFA-pending sessions to /login/mfa', async () => {
    installFetchMock();
    renderWithRouter(routes, { route: '/cases/7', me: makeMfaPendingMe() });
    expect(await screen.findByTestId('location')).toHaveTextContent('/login/mfa?next=%2Fcases%2F7');
  });

  it('forces MFA enrollment when the firm requires it', async () => {
    installFetchMock();
    renderWithRouter(routes, { route: '/cases/7', me: makeMe({ mfa_enrollment_required: true }) });
    expect(await screen.findByText('ACCOUNT SECURITY')).toBeInTheDocument();
    expect(screen.queryByText('PROTECTED CASE')).not.toBeInTheDocument();
  });

  it('renders protected content for a fully signed-in user', async () => {
    installFetchMock();
    renderWithRouter(routes, { route: '/cases/7', me: makeMe() });
    expect(await screen.findByText('PROTECTED CASE')).toBeInTheDocument();
  });

  it('treats an MFA user with a verified session as signed in', async () => {
    installFetchMock();
    renderWithRouter(routes, { route: '/cases/7', me: makeMe({ mfa_enabled: true, mfa_verified: true }) });
    expect(await screen.findByText('PROTECTED CASE')).toBeInTheDocument();
  });

  it('shows a loader while the session probe runs, then the content', async () => {
    let release: (() => void) | undefined;
    installFetchMock().on(
      'GET',
      '/api/auth/me',
      () =>
        new Promise<Response>((resolve) => {
          release = () => resolve(new Response(JSON.stringify(makeMe()), { status: 200, headers: { 'Content-Type': 'application/json' } }));
        }),
    );
    renderWithRouter(routes, { route: '/cases/7', me: 'fetch' });
    expect(await screen.findByRole('status')).toHaveTextContent('Betöltés…');
    await waitFor(() => expect(release).toBeDefined());
    act(() => release?.());
    expect(await screen.findByText('PROTECTED CASE')).toBeInTheDocument();
  });

  it('treats a 401 from the session probe as signed out', async () => {
    installFetchMock().on('GET', '/api/auth/me', () => errorResponse(401, 'not_authenticated'));
    renderWithRouter(routes, { route: '/cases/7', me: 'fetch' });
    expect(await screen.findByTestId('location')).toHaveTextContent('/login?next=%2Fcases%2F7');
  });

  it('shows a retryable error when the session probe fails for other reasons', async () => {
    installFetchMock().on('GET', '/api/auth/me', () => errorResponse(500, 'internal_error', { requestId: 'req-500' }));
    renderWithRouter(routes, { route: '/cases/7', me: 'fetch' });
    expect(await screen.findByText(/Váratlan szerverhiba történt/)).toBeInTheDocument();
    expect(screen.getByText('Hivatkozási azonosító: req-500')).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Újrapróbálás' })).toBeInTheDocument();
  });

  it('on session loss (auth-invalid event) wipes cached data, notifies and redirects to login', async () => {
    installFetchMock();
    const { queryClient } = renderWithRouter(routes, { route: '/cases/7', me: makeMe() });
    expect(await screen.findByText('PROTECTED CASE')).toBeInTheDocument();
    queryClient.setQueryData(['cases', '7'], { title: 'Bizalmas ügy' });

    act(() => {
      window.dispatchEvent(
        new CustomEvent(AUTH_INVALID_EVENT, { detail: { code: 'session_expired', path: '/api/cases/7' } }),
      );
    });

    expect(await screen.findByTestId('location')).toHaveTextContent('/login?next=%2Fcases%2F7');
    expect(queryClient.getQueryData(['cases', '7'])).toBeUndefined();
    expect(queryClient.getQueryData(['auth', 'me'])).toBeNull();
    expect(await screen.findByText('A munkamenete lejárt. Kérjük, jelentkezzen be újra.')).toBeInTheDocument();
  });

  it('wipes cached data when a session re-probe reports the user signed out', async () => {
    installFetchMock().on('GET', '/api/auth/me', () => errorResponse(401, 'session_expired'));
    const { queryClient } = renderWithRouter(routes, { route: '/cases/7', me: makeMe() });
    expect(await screen.findByText('PROTECTED CASE')).toBeInTheDocument();
    queryClient.setQueryData(['cases', '7'], { title: 'Bizalmas ügy' });
    await act(async () => {
      await queryClient.refetchQueries({ queryKey: ['auth', 'me'] });
    });
    expect(await screen.findByTestId('location')).toHaveTextContent('/login?next=%2Fcases%2F7');
    await waitFor(() => expect(queryClient.getQueryData(['cases', '7'])).toBeUndefined());
  });

  it('re-probes the session on the auth-refresh event', async () => {
    const api = installFetchMock().on('GET', '/api/auth/me', makeMe({ mfa_enrollment_required: true }));
    renderWithRouter(routes, { route: '/cases/7', me: makeMe() });
    expect(await screen.findByText('PROTECTED CASE')).toBeInTheDocument();
    act(() => {
      window.dispatchEvent(
        new CustomEvent(AUTH_REFRESH_EVENT, { detail: { code: 'mfa_enrollment_required', path: '/api/cases' } }),
      );
    });
    expect(await screen.findByText('ACCOUNT SECURITY')).toBeInTheDocument();
    expect(api.callsTo('GET', '/api/auth/me')).toHaveLength(1);
  });
});

describe('RequireRole', () => {
  it('shows a 403 screen to users without the role', async () => {
    installFetchMock();
    renderWithRouter(routes, { route: '/admin/users', me: makeMe({ role: 'lawyer' }) });
    expect(await screen.findByText('Nincs jogosultsága')).toBeInTheDocument();
    expect(screen.queryByText('ADMIN AREA')).not.toBeInTheDocument();
  });

  it('renders the nested route for admins', async () => {
    installFetchMock();
    renderWithRouter(routes, { route: '/admin/users', me: makeAdmin() });
    expect(await screen.findByText('ADMIN AREA')).toBeInTheDocument();
  });
});
