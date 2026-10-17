import { screen } from '@testing-library/react';
import { describe, expect, it } from 'vitest';
import { errorResponse, installFetchMock } from '../../test/fetchMock';
import { makeMe } from '../../test/fixtures';
import { LocationDisplay, renderWithProviders } from '../../test/utils';
import InviteAcceptPage from '../InviteAcceptPage';

const TOKEN = 'Q2xhdWRlLWlzLWEtc2VjdXJlLXRva2VuLTEyMzQ1Ng';
const INVITE_PATH = `/api/invitations/${TOKEN}`;
const invitation = {
  email: 'uj.ugyved@kovacs-tarsai.hu',
  firm_name: 'Kovács & Társai Ügyvédi Iroda',
  role: 'lawyer',
  expires_at: '2026-10-20T10:00:00Z',
};

function renderInvite(token = TOKEN) {
  return renderWithProviders(<InviteAcceptPage />, {
    route: `/invite/${token}`,
    path: '/invite/:token',
    routes: [{ path: '/', element: <LocationDisplay /> }],
  });
}

describe('InviteAcceptPage', () => {
  it('shows the invitation details and live password policy hints', async () => {
    installFetchMock().on('GET', INVITE_PATH, invitation);
    const { user } = renderInvite();
    expect(await screen.findByText('uj.ugyved@kovacs-tarsai.hu')).toBeInTheDocument();
    expect(screen.getAllByText('Kovács & Társai Ügyvédi Iroda').length).toBeGreaterThan(0);
    expect(screen.getByText('Ügyvéd')).toBeInTheDocument();

    const policy = screen.getByTestId('password-policy');
    const minLengthItem = () => screen.getByText('Legalább 12 karakter').closest('[data-ok]');
    expect(minLengthItem()).toHaveAttribute('data-ok', 'false');
    await user.click(screen.getByLabelText(/^Jelszó$|^Jelszó \*/));
    await user.paste('hosszú-jelmondat-2026');
    expect(minLengthItem()).toHaveAttribute('data-ok', 'true');
    expect(policy).toBeInTheDocument();
  });

  it('blocks submission until name and policy are satisfied', async () => {
    const api = installFetchMock().on('GET', INVITE_PATH, invitation);
    const { user } = renderInvite();
    await user.click(await screen.findByRole('button', { name: 'Fiók létrehozása' }));
    expect(screen.getByText('Adja meg a teljes nevét.')).toBeInTheDocument();
    expect(api.callsTo('POST', `${INVITE_PATH}/accept`)).toHaveLength(0);
  });

  it('accepts the invitation and enters the application', async () => {
    const api = installFetchMock()
      .on('GET', INVITE_PATH, invitation)
      .on('POST', `${INVITE_PATH}/accept`, { user: makeMe({ email: invitation.email, full_name: 'Dr. Új Ügyvéd' }) });
    const { user, queryClient } = renderInvite();
    await user.click(await screen.findByLabelText(/^Teljes név/));
    await user.paste('Dr. Új Ügyvéd');
    await user.click(screen.getByLabelText(/^Jelszó$|^Jelszó \*/));
    await user.paste('hosszú-jelmondat-2026');
    await user.click(screen.getByLabelText(/^Jelszó megerősítése/));
    await user.paste('hosszú-jelmondat-2026');
    await user.click(screen.getByRole('button', { name: 'Fiók létrehozása' }));
    expect(await screen.findByTestId('location')).toHaveTextContent('/');
    expect(api.callsTo('POST', `${INVITE_PATH}/accept`)[0]?.body).toEqual({
      full_name: 'Dr. Új Ügyvéd',
      password: 'hosszú-jelmondat-2026',
    });
    expect(queryClient.getQueryData(['auth', 'me'])).toMatchObject({ email: invitation.email });
  });

  it('shows the server password policy error', async () => {
    installFetchMock()
      .on('GET', INVITE_PATH, invitation)
      .on('POST', `${INVITE_PATH}/accept`, () =>
        errorResponse(422, 'weak_password', { details: { field: 'password', reasons: ['password_too_common'] } }),
      );
    const { user } = renderInvite();
    await user.click(await screen.findByLabelText(/^Teljes név/));
    await user.paste('Dr. Új Ügyvéd');
    await user.click(screen.getByLabelText(/^Jelszó$|^Jelszó \*/));
    await user.paste('jelszo123456');
    await user.click(screen.getByLabelText(/^Jelszó megerősítése/));
    await user.paste('jelszo123456');
    await user.click(screen.getByRole('button', { name: 'Fiók létrehozása' }));
    expect(await screen.findByText('Ez a jelszó túl gyakori, könnyen kitalálható.')).toBeInTheDocument();
  });

  it('shows the invalid-invitation screen for unknown or expired tokens', async () => {
    installFetchMock().on('GET', INVITE_PATH, () => errorResponse(404, 'not_found'));
    renderInvite();
    expect(await screen.findByText('A meghívó érvénytelen')).toBeInTheDocument();
  });

  it('rejects malformed tokens without calling the API', async () => {
    const api = installFetchMock();
    renderInvite('short');
    expect(await screen.findByText('A meghívó érvénytelen')).toBeInTheDocument();
    expect(api.calls).toHaveLength(0);
  });
});
