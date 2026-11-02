import { screen, waitFor } from '@testing-library/react';
import { describe, expect, it } from 'vitest';
import type { Locale, Me } from '../../api/types';
import i18n, { ensureLanguageLoaded, LANGUAGE_STORAGE_KEY, signInLanguage, storedLanguage } from '../../i18n';
import { errorResponse, installFetchMock, jsonResponse } from '../../test/fetchMock';
import { makeMe, makeMfaPendingMe } from '../../test/fixtures';
import { enterText, LocationDisplay, renderWithProviders } from '../../test/utils';
import LoginPage from '../LoginPage';

function renderLogin(route = '/login') {
  return renderWithProviders(<LoginPage />, {
    route,
    path: '/login',
    routes: [
      { path: '/login/mfa', element: <LocationDisplay /> },
      { path: '/', element: <LocationDisplay /> },
      { path: '/cases/:caseId', element: <LocationDisplay /> },
    ],
  });
}

/**
 * Enters the e-mail address and the password (one input event each: typing them key by key re-rendered the whole
 * sign-in page 43 times, most of the time of these tests, FU-18) and submits the form.
 */
async function fillAndSubmit(user: ReturnType<typeof renderLogin>['user'], email: string, password: string) {
  await enterText(user, await screen.findByLabelText(/^E-mail-cím/), email);
  await enterText(user, screen.getByLabelText(/^Jelszó/), password);
  await user.click(screen.getByRole('button', { name: 'Bejelentkezés' }));
}

describe('LoginPage', () => {
  it('renders the Hungarian sign-in page with proper autocomplete attributes', async () => {
    installFetchMock();
    renderLogin();
    expect(await screen.findByRole('heading', { name: 'Bejelentkezés' })).toBeInTheDocument();
    expect(screen.getByLabelText(/^E-mail-cím/)).toHaveAttribute('autocomplete', 'username');
    expect(screen.getByLabelText(/^Jelszó/)).toHaveAttribute('autocomplete', 'current-password');
    expect(screen.getByText('Forrásokkal alátámasztott elemzés')).toBeInTheDocument();
    expect(screen.getByText('Sablonalapú beadványtervezés')).toBeInTheDocument();
    expect(screen.getByText('Irodai szintű adatelkülönítés és titkosítás')).toBeInTheDocument();
    expect(document.documentElement.lang).toBe('hu');
    // Accounts come from invitations only: no sign-up link.
    expect(screen.queryByRole('link')).not.toBeInTheDocument();
  });

  it('renders English when the UI language is English', async () => {
    installFetchMock();
    await i18n.changeLanguage('en');
    renderLogin();
    expect(await screen.findByRole('heading', { name: 'Sign in' })).toBeInTheDocument();
  });

  it.each<[Locale, string]>([
    ['hu', 'A jelszó megjelenítése'],
    ['en', 'Show password'],
    ['hi', 'पासवर्ड दिखाएँ'],
    ['mr', 'पासवर्ड दाखवा'],
  ])('[%s] names the password visibility toggle in the interface language', async (locale, name) => {
    installFetchMock();
    await ensureLanguageLoaded(locale);
    await i18n.changeLanguage(locale);
    renderLogin();
    await screen.findAllByRole('heading');
    const toggle = document.querySelector('.mantine-PasswordInput-visibilityToggle');
    expect(toggle).toHaveAttribute('aria-label', name);
    expect(toggle).toHaveAttribute('aria-pressed', 'false');
  });

  it('validates the form client-side before calling the API', async () => {
    const api = installFetchMock();
    const { user } = renderLogin();
    await user.click(await screen.findByRole('button', { name: 'Bejelentkezés' }));
    expect(screen.getByText('Adja meg az e-mail-címét.')).toBeInTheDocument();
    expect(screen.getByText('Adja meg a jelszavát.')).toBeInTheDocument();
    await enterText(user, screen.getByLabelText(/^E-mail-cím/), 'nem-email');
    await user.click(screen.getByRole('button', { name: 'Bejelentkezés' }));
    expect(screen.getByText('Érvénytelen e-mail-cím.')).toBeInTheDocument();
    expect(api.callsTo('POST', '/api/auth/login')).toHaveLength(0);
  });

  it('shows the translated invalid_credentials error and clears the password field', async () => {
    const api = installFetchMock().on('POST', '/api/auth/login', () => errorResponse(401, 'invalid_credentials'));
    const { user } = renderLogin();
    await fillAndSubmit(user, ' lawyer@kovacs-tarsai.hu ', 'rossz-jelszo-123');
    expect(await screen.findByText('Hibás e-mail-cím vagy jelszó.')).toBeInTheDocument();
    expect(screen.getByLabelText(/^Jelszó/)).toHaveValue('');
    expect(api.callsTo('POST', '/api/auth/login')[0]?.body).toEqual({
      email: 'lawyer@kovacs-tarsai.hu',
      password: 'rossz-jelszo-123',
    });
    // Still on the login page.
    expect(screen.getByRole('heading', { name: 'Bejelentkezés' })).toBeInTheDocument();
  });

  it('shows the lockout message on too_many_attempts', async () => {
    installFetchMock().on('POST', '/api/auth/login', () =>
      errorResponse(429, 'too_many_attempts', { headers: { 'Retry-After': '900' } }),
    );
    const { user } = renderLogin();
    await fillAndSubmit(user, 'lawyer@kovacs-tarsai.hu', 'Verdictum-Demo-2026!');
    expect(await screen.findByText(/Túl sok sikertelen próbálkozás/)).toBeInTheDocument();
    // Retry-After 900 s, shown as a duration a person reads at a glance.
    expect(screen.getByText('Próbálja újra 15 perc múlva.')).toBeInTheDocument();
  });

  it('redirects to /login/mfa when the server requires a second factor, keeping next', async () => {
    installFetchMock()
      .on('POST', '/api/auth/login', { mfa_required: true, user: null })
      .on('GET', '/api/auth/me', makeMfaPendingMe());
    const { user } = renderLogin('/login?next=%2Fcases%2F42');
    await fillAndSubmit(user, 'lawyer@kovacs-tarsai.hu', 'Verdictum-Demo-2026!');
    expect(await screen.findByTestId('location')).toHaveTextContent('/login/mfa?next=%2Fcases%2F42');
  });

  it('navigates to the requested in-app page after a successful login', async () => {
    installFetchMock().on('POST', '/api/auth/login', { mfa_required: false, user: makeMe() });
    const { user, queryClient } = renderLogin('/login?next=%2Fcases%2F42');
    await fillAndSubmit(user, 'lawyer@kovacs-tarsai.hu', 'Verdictum-Demo-2026!');
    expect(await screen.findByTestId('location')).toHaveTextContent('/cases/42');
    expect(queryClient.getQueryData(['auth', 'me'])).toMatchObject({ email: 'lawyer@kovacs-tarsai.hu' });
  });

  it('ignores an external next parameter (open redirect protection)', async () => {
    installFetchMock().on('POST', '/api/auth/login', { mfa_required: false, user: makeMe() });
    const { user } = renderLogin('/login?next=https%3A%2F%2Fevil.example%2Fphish');
    await fillAndSubmit(user, 'lawyer@kovacs-tarsai.hu', 'Verdictum-Demo-2026!');
    await waitFor(() => expect(screen.getByTestId('location')).toHaveTextContent(/^\/$/));
  });

  it('keeps Magyar picked on the sign-in page and saves it to the English account', async () => {
    window.localStorage.removeItem(LANGUAGE_STORAGE_KEY);
    await i18n.changeLanguage(storedLanguage());
    const api = installFetchMock()
      .on('POST', '/api/auth/login', { mfa_required: false, user: makeMe({ locale: 'en' }) })
      .on('PATCH', '/api/auth/me', (request) => jsonResponse(makeMe({ ...(request.body as Partial<Me>) })));
    const { user, queryClient } = renderLogin();
    await user.click(await screen.findByRole('combobox', { name: 'Language' }));
    await user.click(await screen.findByRole('option', { name: 'Magyar' }));
    expect(await screen.findByRole('heading', { name: 'Bejelentkezés' })).toBeInTheDocument();
    expect(signInLanguage()).toBe('hu');
    // Picking a language on the sign-in page is not saved anywhere but on this device yet.
    expect(api.callsTo('PATCH', '/api/auth/me')).toHaveLength(0);
    await fillAndSubmit(user, 'lawyer@kovacs-tarsai.hu', 'Verdictum-Demo-2026!');
    expect(await screen.findByTestId('location')).toHaveTextContent('/');
    await waitFor(() => expect(api.callsTo('PATCH', '/api/auth/me')).toHaveLength(1));
    expect(api.callsTo('PATCH', '/api/auth/me')[0]?.body).toEqual({ locale: 'hu' });
    await waitFor(() => expect(queryClient.getQueryData<Me>(['auth', 'me'])?.locale).toBe('hu'));
    expect(i18n.language).toBe('hu');
    expect(storedLanguage()).toBe('hu');
    expect(signInLanguage()).toBeNull();
  });

  it("switches to the account's language after sign-in when none was picked", async () => {
    window.localStorage.removeItem(LANGUAGE_STORAGE_KEY);
    await i18n.changeLanguage(storedLanguage());
    const api = installFetchMock().on('POST', '/api/auth/login', { mfa_required: false, user: makeMe({ locale: 'hu' }) });
    const { user } = renderLogin();
    await enterText(user, await screen.findByLabelText(/^Email address/), 'lawyer@kovacs-tarsai.hu');
    await enterText(user, screen.getByLabelText(/^Password/), 'Verdictum-Demo-2026!');
    await user.click(screen.getByRole('button', { name: 'Sign in' }));
    expect(await screen.findByTestId('location')).toHaveTextContent('/');
    await waitFor(() => expect(i18n.language).toBe('hu'));
    expect(api.callsTo('PATCH', '/api/auth/me')).toHaveLength(0);
  });

  it('wipes cached data from a previous user on login', async () => {
    installFetchMock().on('POST', '/api/auth/login', { mfa_required: false, user: makeMe() });
    const { user, queryClient } = renderLogin();
    queryClient.setQueryData(['cases', 'previous-user-case'], { title: 'Titkos ügy' });
    await fillAndSubmit(user, 'lawyer@kovacs-tarsai.hu', 'Verdictum-Demo-2026!');
    await screen.findByTestId('location');
    expect(queryClient.getQueryData(['cases', 'previous-user-case'])).toBeUndefined();
  });
});
