import { screen, waitFor } from '@testing-library/react';
import { describe, expect, it } from 'vitest';
import type { Locale } from '../../api/types';
import i18n, { LANGUAGE_STORAGE_KEY, signInLanguage, storedLanguage } from '../../i18n';
import { errorResponse, installFetchMock, jsonResponse } from '../../test/fetchMock';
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
      locale: 'hu',
    });
    expect(queryClient.getQueryData(['auth', 'me'])).toMatchObject({ email: invitation.email });
  });

  it('creates the account in the language picked on the invitation page and stays in it', async () => {
    window.localStorage.removeItem(LANGUAGE_STORAGE_KEY);
    await i18n.changeLanguage(storedLanguage());
    const api = installFetchMock()
      .on('GET', INVITE_PATH, invitation)
      .on('POST', `${INVITE_PATH}/accept`, (request) =>
        jsonResponse({ user: makeMe({ email: invitation.email, locale: (request.body as { locale: Locale }).locale }) }),
      );
    const { user } = renderInvite();
    // English by default; the invitee switches to Magyar before filling in the form.
    await user.click(await screen.findByRole('combobox', { name: 'Language' }));
    await user.click(await screen.findByRole('option', { name: 'Magyar' }));
    await user.click(await screen.findByLabelText(/^Teljes név/));
    await user.paste('Dr. Új Ügyvéd');
    await user.click(screen.getByLabelText(/^Jelszó$|^Jelszó \*/));
    await user.paste('hosszú-jelmondat-2026');
    await user.click(screen.getByLabelText(/^Jelszó megerősítése/));
    await user.paste('hosszú-jelmondat-2026');
    await user.click(screen.getByRole('button', { name: 'Fiók létrehozása' }));
    expect(await screen.findByTestId('location')).toHaveTextContent('/');
    expect(api.callsTo('POST', `${INVITE_PATH}/accept`)[0]?.body).toMatchObject({ locale: 'hu' });
    await waitFor(() => expect(signInLanguage()).toBeNull());
    expect(i18n.language).toBe('hu');
    expect(storedLanguage()).toBe('hu');
    expect(api.callsTo('PATCH', '/api/auth/me')).toHaveLength(0);
  });

  it('creates the account in English when the page was left in English', async () => {
    window.localStorage.removeItem(LANGUAGE_STORAGE_KEY);
    await i18n.changeLanguage(storedLanguage());
    const api = installFetchMock()
      .on('GET', INVITE_PATH, invitation)
      .on('POST', `${INVITE_PATH}/accept`, { user: makeMe({ email: invitation.email, locale: 'en' }) });
    const { user } = renderInvite();
    await user.click(await screen.findByLabelText(/^Full name/));
    await user.paste('Dr. New Lawyer');
    await user.click(screen.getByLabelText(/^Password$|^Password \*/));
    await user.paste('a-long-passphrase-2026');
    await user.click(screen.getByLabelText(/^Confirm password/));
    await user.paste('a-long-passphrase-2026');
    await user.click(screen.getByRole('button', { name: 'Create account' }));
    expect(await screen.findByTestId('location')).toHaveTextContent('/');
    expect(api.callsTo('POST', `${INVITE_PATH}/accept`)[0]?.body).toMatchObject({ locale: 'en' });
    expect(i18n.language).toBe('en');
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
