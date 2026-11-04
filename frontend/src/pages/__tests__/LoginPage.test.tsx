import { screen, waitFor, within } from '@testing-library/react';
import { describe, expect, it } from 'vitest';
import type { Locale, Me } from '../../api/types';
import i18n, { ensureLanguageLoaded, LANGUAGE_STORAGE_KEY, signInLanguage, storedLanguage } from '../../i18n';
import { errorResponse, installFetchMock, jsonResponse } from '../../test/fetchMock';
import {
  makeBrowserAccount,
  makeBrowserAccounts,
  makeIndiaMe,
  makeMe,
  makeMfaPendingMe,
} from '../../test/fixtures';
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

  it('sends a signed-in visitor of /login on to next (only /login/add signs in a second account)', async () => {
    installFetchMock();
    renderWithProviders(<LoginPage />, {
      route: '/login?next=%2Fcases%2F42',
      path: '/login',
      me: makeMe(),
      routes: [{ path: '/cases/:caseId', element: <LocationDisplay /> }],
    });
    expect(await screen.findByTestId('location')).toHaveTextContent('/cases/42');
  });
});

describe('LoginPage: several accounts in one browser', () => {
  const ME = makeMe();
  const OTHER = makeIndiaMe();

  function renderAddAccount(me: Me | null = ME, route = '/login/add') {
    return renderWithProviders(<LoginPage />, {
      route,
      path: '/login/add',
      me,
      routes: [
        { path: '/login', element: <LocationDisplay /> },
        { path: '/login/mfa', element: <LocationDisplay /> },
        { path: '/', element: <LocationDisplay /> },
      ],
    });
  }

  it('adds another account while signed in: the current one stays signed in', async () => {
    const api = installFetchMock().on('POST', '/api/auth/login', { mfa_required: false, user: OTHER });
    const { user, queryClient } = renderAddAccount();
    expect(await screen.findByRole('heading', { name: 'Másik fiók hozzáadása' })).toBeInTheDocument();
    expect(screen.getByText('Továbbra is bejelentkezve marad ezzel a fiókkal: Dr. Szabó Péter.')).toBeInTheDocument();
    expect(screen.getByRole('link', { name: 'Mégse' })).toHaveAttribute('href', '/');
    expect(screen.queryByTestId('continue-as-item')).not.toBeInTheDocument();
    await waitFor(() => expect(document.title).toBe('Másik fiók hozzáadása – Verdictum'));

    await fillAndSubmit(user, 'advocate@example-legal.in', 'Verdictum-Demo-2026!');
    expect(await screen.findByTestId('location')).toHaveTextContent(/^\/$/);
    expect(api.callsTo('POST', '/api/auth/login')[0]?.body).toEqual({
      email: 'advocate@example-legal.in',
      password: 'Verdictum-Demo-2026!',
      add_account: true,
    });
    expect(queryClient.getQueryData(['auth', 'me'])).toEqual(OTHER);
  });

  it('says so when the browser already holds the most accounts (409 account_limit_reached)', async () => {
    installFetchMock().on('POST', '/api/auth/login', () =>
      errorResponse(409, 'account_limit_reached', { details: { max_accounts: 3 } }),
    );
    const { user, queryClient } = renderAddAccount();
    await fillAndSubmit(user, 'advocate@example-legal.in', 'Verdictum-Demo-2026!');
    expect(
      await screen.findByText(
        'Ebben a böngészőben már 3 fiókkal van bejelentkezve, ennél többel egyszerre nem lehet. Előbb jelentkezzen ki valamelyikből.',
      ),
    ).toBeInTheDocument();
    expect(screen.getByLabelText(/^Jelszó/)).toHaveValue('');
    expect(screen.getByRole('heading', { name: 'Másik fiók hozzáadása' })).toBeInTheDocument();
    expect(screen.queryByTestId('location')).not.toBeInTheDocument();
    expect(queryClient.getQueryData(['auth', 'me'])).toEqual(ME);
  });

  it('continues to the second step when the added account uses two-step verification', async () => {
    installFetchMock()
      .on('POST', '/api/auth/login', { mfa_required: true, user: null })
      .on('GET', '/api/auth/me', makeIndiaMe({ mfa_enabled: true, mfa_verified: false }));
    const { user } = renderAddAccount();
    await fillAndSubmit(user, 'advocate@example-legal.in', 'Verdictum-Demo-2026!');
    expect(await screen.findByTestId('location')).toHaveTextContent('/login/mfa');
  });

  it('is the normal sign-in page at /login/add when signed out (no add_account)', async () => {
    const api = installFetchMock().on('POST', '/api/auth/login', { mfa_required: false, user: ME });
    const { user } = renderAddAccount(null);
    expect(await screen.findByRole('heading', { name: 'Bejelentkezés' })).toBeInTheDocument();
    expect(screen.queryByRole('link', { name: 'Mégse' })).not.toBeInTheDocument();
    await fillAndSubmit(user, 'lawyer@kovacs-tarsai.hu', 'Verdictum-Demo-2026!');
    expect(await screen.findByTestId('location')).toHaveTextContent(/^\/$/);
    expect(api.callsTo('POST', '/api/auth/login')[0]?.body).toEqual({
      email: 'lawyer@kovacs-tarsai.hu',
      password: 'Verdictum-Demo-2026!',
    });
  });

  it('offers the accounts still signed in to this browser when signed out ("Continue as")', async () => {
    const target = makeBrowserAccount(OTHER);
    const api = installFetchMock()
      .on('GET', '/api/auth/accounts', makeBrowserAccounts([target]))
      .on('POST', '/api/auth/accounts/switch', { user: OTHER });
    const { user, queryClient } = renderLogin('/login?next=%2Fcases%2F42');
    const group = within(await screen.findByRole('group', { name: 'Folytatás ezzel a fiókkal' }));
    const items = group.getAllByTestId('continue-as-item');
    expect(items).toHaveLength(1);
    expect(items[0]).toHaveTextContent('Adv. Example Advocate');
    expect(within(items[0]!).getByTestId('account-firm')).toHaveTextContent('Example Legal LLP');
    expect(within(items[0]!).getByTestId('account-email')).toHaveTextContent('advocate@example-legal.in');
    expect(screen.getByText('vagy jelentkezzen be másik fiókkal')).toBeInTheDocument();
    // The form stays for any other account.
    expect(screen.getByLabelText(/^E-mail-cím/)).toBeInTheDocument();

    await user.click(items[0]!);
    expect(await screen.findByTestId('location')).toHaveTextContent('/cases/42');
    expect(api.callsTo('POST', '/api/auth/accounts/switch')[0]?.body).toEqual({ session_id: target.session_id });
    expect(api.callsTo('POST', '/api/auth/login')).toHaveLength(0);
    expect(queryClient.getQueryData(['auth', 'me'])).toEqual(OTHER);
  });

  it('shows the error when a "Continue as" account has expired meanwhile, and reloads the list', async () => {
    const api = installFetchMock()
      .on('GET', '/api/auth/accounts', makeBrowserAccounts([makeBrowserAccount(OTHER)]))
      .on('POST', '/api/auth/accounts/switch', () => errorResponse(404, 'not_found'));
    const { user, queryClient } = renderLogin();
    const [item] = await screen.findAllByTestId('continue-as-item');
    await user.click(item!);
    const group = within(screen.getByRole('group', { name: 'Folytatás ezzel a fiókkal' }));
    expect(await group.findByRole('alert')).toHaveAttribute('data-error-code', 'not_found');
    await waitFor(() => expect(api.callsTo('GET', '/api/auth/accounts')).toHaveLength(2));
    expect(queryClient.getQueryData(['auth', 'me'])).toBeNull();
    expect(screen.queryByTestId('location')).not.toBeInTheDocument();
  });

  it.each([
    ['no account is left', () => jsonResponse(makeBrowserAccounts([]))],
    ['the list cannot be loaded', () => errorResponse(503, 'service_unavailable')],
    [
      'only a sign-in waiting for its second step is left',
      () => jsonResponse(makeBrowserAccounts([makeBrowserAccount(OTHER, { active: true, mfa_pending: true })])),
    ],
  ])('offers no "Continue as" when %s', async (_case, reply) => {
    const api = installFetchMock().on('GET', '/api/auth/accounts', reply);
    renderLogin();
    expect(await screen.findByRole('heading', { name: 'Bejelentkezés' })).toBeInTheDocument();
    await waitFor(() => expect(api.callsTo('GET', '/api/auth/accounts')).toHaveLength(1));
    await new Promise((resolve) => setTimeout(resolve, 30));
    expect(screen.queryByTestId('continue-as-item')).not.toBeInTheDocument();
    expect(screen.queryByText('Folytatás ezzel a fiókkal')).not.toBeInTheDocument();
  });
});
