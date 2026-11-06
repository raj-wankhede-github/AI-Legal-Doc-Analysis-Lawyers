import { screen, waitFor } from '@testing-library/react';
import { describe, expect, it } from 'vitest';
import { markSignedOutHere } from '../../api/auth';
import type { Me } from '../../api/types';
import { emptyResponse, errorResponse, installFetchMock } from '../../test/fetchMock';
import { makeIndiaMe, makeMe, makeMfaPendingMe } from '../../test/fixtures';
import { createTestQueryClient, LocationDisplay, renderWithProviders } from '../../test/utils';
import MfaPage from '../MfaPage';

function renderMfa(me: Me | null = makeMfaPendingMe(), route = '/login/mfa?next=%2Fcases') {
  return renderWithProviders(<MfaPage />, {
    route,
    path: '/login/mfa',
    me,
    routes: [
      { path: '/login', element: <LocationDisplay /> },
      { path: '/cases', element: <LocationDisplay /> },
      { path: '/', element: <LocationDisplay /> },
    ],
  });
}

const verifiedMe = makeMe({ mfa_enabled: true, mfa_verified: true });

describe('MfaPage', () => {
  it('renders six one-time-code inputs in Hungarian', async () => {
    installFetchMock();
    renderMfa();
    expect(await screen.findByRole('heading', { name: 'Kétlépcsős azonosítás' })).toBeInTheDocument();
    const inputs = screen.getAllByLabelText('Hitelesítő kód');
    expect(inputs).toHaveLength(6);
    expect(inputs[0]).toHaveAttribute('autocomplete', 'one-time-code');
  });

  it('submits automatically once 6 digits are entered and continues to next', async () => {
    const api = installFetchMock().on('POST', '/api/auth/mfa/verify', { user: verifiedMe });
    const { user } = renderMfa();
    const [first] = await screen.findAllByLabelText('Hitelesítő kód');
    await user.type(first!, '123456');
    expect(await screen.findByTestId('location')).toHaveTextContent('/cases');
    expect(api.callsTo('POST', '/api/auth/mfa/verify')).toHaveLength(1);
    expect(api.callsTo('POST', '/api/auth/mfa/verify')[0]?.body).toEqual({ code: '123456' });
  });

  it('shows a friendly message for a wrong code and stays on the page', async () => {
    installFetchMock().on('POST', '/api/auth/mfa/verify', () => errorResponse(401, 'invalid_mfa_code'));
    const { user } = renderMfa();
    const [first] = await screen.findAllByLabelText('Hitelesítő kód');
    await user.type(first!, '000000');
    expect(await screen.findByText('A megadott kód érvénytelen vagy lejárt. Próbálja újra.')).toBeInTheDocument();
    expect(screen.queryByTestId('location')).not.toBeInTheDocument();
    expect(screen.getAllByLabelText('Hitelesítő kód')[0]).toHaveValue('');
  });

  it('shows the lockout error from the server (not the wrong-code message) on rate limiting', async () => {
    installFetchMock().on('POST', '/api/auth/mfa/verify', () => errorResponse(429, 'rate_limited'));
    const { user } = renderMfa();
    const [first] = await screen.findAllByLabelText('Hitelesítő kód');
    await user.type(first!, '111111');
    expect(await screen.findByText(/Túl sok kérés rövid időn belül/)).toBeInTheDocument();
  });

  it('requires all six digits before submitting manually', async () => {
    const api = installFetchMock();
    const { user } = renderMfa();
    await user.click(await screen.findByRole('button', { name: 'Ellenőrzés' }));
    expect(screen.getByText('Adja meg mind a 6 számjegyet.')).toBeInTheDocument();
    expect(api.calls).toHaveLength(0);
  });

  it('accepts a recovery code (normalised) via the toggle', async () => {
    const api = installFetchMock().on('POST', '/api/auth/mfa/verify', { user: verifiedMe });
    const { user } = renderMfa();
    await user.click(await screen.findByRole('button', { name: 'Helyreállítási kód használata' }));
    await user.type(screen.getByLabelText('Helyreállítási kód'), ' AB12CD34 ');
    await user.click(screen.getByRole('button', { name: 'Ellenőrzés' }));
    expect(await screen.findByTestId('location')).toHaveTextContent('/cases');
    expect(api.callsTo('POST', '/api/auth/mfa/verify')[0]?.body).toEqual({ code: 'ab12-cd34' });
  });

  it('rejects malformed recovery codes client-side', async () => {
    const api = installFetchMock();
    const { user } = renderMfa();
    await user.click(await screen.findByRole('button', { name: 'Helyreállítási kód használata' }));
    await user.type(screen.getByLabelText('Helyreállítási kód'), 'abc');
    await user.click(screen.getByRole('button', { name: 'Ellenőrzés' }));
    expect(screen.getByText('A helyreállítási kód formátuma: xxxx-xxxx.')).toBeInTheDocument();
    expect(api.calls).toHaveLength(0);
  });

  it('cancel logs out and returns to the login page', async () => {
    const api = installFetchMock().on('POST', '/api/auth/logout', () => emptyResponse());
    const { user } = renderMfa();
    await user.click(await screen.findByRole('button', { name: 'Mégse, kijelentkezés' }));
    expect(await screen.findByTestId('location')).toHaveTextContent('/login');
    expect(api.callsTo('POST', '/api/auth/logout')).toHaveLength(1);
  });

  it('cancel with no account left: the sign-in page without the return path, which the next person must not get', async () => {
    installFetchMock()
      .on('POST', '/api/auth/logout', () => emptyResponse())
      .on('GET', '/api/auth/me', () => errorResponse(401, 'not_authenticated'));
    const { user, router } = renderMfa(makeMfaPendingMe(), '/login/mfa?next=%2Fcases%2F42');
    await user.click(await screen.findByRole('button', { name: 'Mégse, kijelentkezés' }));
    await waitFor(() => expect(screen.getByTestId('location')).toHaveTextContent(/^\/login$/));
    await new Promise((resolve) => setTimeout(resolve, 30));
    expect(`${router.state.location.pathname}${router.state.location.search}`).toBe('/login');
  });

  it('cancel while adding an account hands back to the account signed in before: to the application', async () => {
    const previous = makeMe();
    const api = installFetchMock()
      .on('POST', '/api/auth/logout', () => emptyResponse())
      .on('GET', '/api/auth/me', previous);
    const { user, queryClient } = renderMfa(makeIndiaMe({ mfa_enabled: true, mfa_verified: false }));
    await user.click(await screen.findByRole('button', { name: 'Mégse, kijelentkezés' }));
    expect(await screen.findByTestId('location')).toHaveTextContent(/^\/$/);
    expect(api.callsTo('POST', '/api/auth/logout')).toHaveLength(1);
    expect(queryClient.getQueryData(['auth', 'me'])).toEqual(previous);
  });

  it('sends visitors without a session back to the login page', async () => {
    installFetchMock();
    renderMfa(null, '/login/mfa?next=%2Fcases');
    expect(await screen.findByTestId('location')).toHaveTextContent('/login?next=%2Fcases');
  });

  it('sends a tab that signed out itself to the login page without the return path', async () => {
    installFetchMock();
    const queryClient = createTestQueryClient();
    markSignedOutHere(queryClient, makeMe().id);
    const { router } = renderWithProviders(<MfaPage />, {
      route: '/login/mfa?next=%2Fcases',
      path: '/login/mfa',
      me: null,
      queryClient,
      routes: [{ path: '/login', element: <LocationDisplay /> }],
    });
    await waitFor(() => expect(screen.getByTestId('location')).toHaveTextContent(/^\/login$/));
    expect(router.state.location.search).toBe('');
  });

  it('skips the page when the session is already verified', async () => {
    installFetchMock();
    renderMfa(verifiedMe);
    expect(await screen.findByTestId('location')).toHaveTextContent('/cases');
  });
});
