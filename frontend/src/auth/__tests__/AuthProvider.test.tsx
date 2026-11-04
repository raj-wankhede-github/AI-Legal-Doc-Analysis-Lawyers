import { act, screen, waitFor } from '@testing-library/react';
import { beforeEach, describe, expect, it } from 'vitest';
import { authKeys, useAccounts } from '../../api/auth';
import { postAccountChanged } from '../../api/authBroadcast';
import { AUTH_ACCOUNT_CHANGED_EVENT, getExpectedUserId } from '../../api/client';
import i18n, { LANGUAGE_STORAGE_KEY, SIGN_IN_LANGUAGE_KEY, signInLanguage } from '../../i18n';
import { installBroadcastChannelMock } from '../../test/broadcastChannel';
import { errorResponse, installFetchMock, jsonResponse } from '../../test/fetchMock';
import {
  makeBrowserAccount,
  makeBrowserAccounts,
  makeIndiaMe,
  makeMe,
  makeMfaPendingMe,
} from '../../test/fixtures';
import { renderWithProviders } from '../../test/utils';
import type { Me } from '../../api/types';
import { useAuth } from '../context';

/** A language picked on the sign-in pages of this tab (what LanguageSwitch stores). */
function pickBeforeSignIn(language: string): void {
  window.sessionStorage.setItem(SIGN_IN_LANGUAGE_KEY, language);
}

function patchMeMock() {
  return installFetchMock().on('PATCH', '/api/auth/me', (request) =>
    jsonResponse(makeMe({ ...(request.body as Partial<Me>) })),
  );
}

describe('AuthProvider: UI language after sign-in', () => {
  beforeEach(async () => {
    // A device that shows English (the app default) before sign-in.
    window.localStorage.setItem(LANGUAGE_STORAGE_KEY, 'en');
    await i18n.changeLanguage('en');
  });

  it("applies the account's language when nothing was picked before sign-in", async () => {
    const api = patchMeMock();
    renderWithProviders(<div>app</div>, { me: makeMe({ locale: 'hu' }) });
    await waitFor(() => expect(i18n.language).toBe('hu'));
    expect(window.localStorage.getItem(LANGUAGE_STORAGE_KEY)).toBe('hu');
    expect(api.callsTo('PATCH', '/api/auth/me')).toHaveLength(0);
  });

  it('keeps the language picked on the sign-in page and saves it to the account', async () => {
    const api = patchMeMock();
    pickBeforeSignIn('hu');
    await i18n.changeLanguage('hu');
    const { queryClient } = renderWithProviders(<div>app</div>, { me: makeMe({ locale: 'en' }) });
    await waitFor(() => expect(api.callsTo('PATCH', '/api/auth/me')).toHaveLength(1));
    expect(api.callsTo('PATCH', '/api/auth/me')[0]?.body).toEqual({ locale: 'hu' });
    await waitFor(() => expect(queryClient.getQueryData<Me>(['auth', 'me'])?.locale).toBe('hu'));
    expect(i18n.language).toBe('hu');
    expect(window.localStorage.getItem(LANGUAGE_STORAGE_KEY)).toBe('hu');
    expect(signInLanguage()).toBeNull();
  });

  it('waits for MFA verification before saving the picked language', async () => {
    const api = patchMeMock();
    pickBeforeSignIn('hu');
    const { queryClient } = renderWithProviders(<div>app</div>, { me: makeMfaPendingMe({ locale: 'en' }) });
    await waitFor(() => expect(i18n.language).toBe('hu'));
    expect(api.callsTo('PATCH', '/api/auth/me')).toHaveLength(0);
    expect(signInLanguage()).toBe('hu');

    queryClient.setQueryData(['auth', 'me'], makeMe({ locale: 'en', mfa_enabled: true, mfa_verified: true }));
    await waitFor(() => expect(api.callsTo('PATCH', '/api/auth/me')).toHaveLength(1));
    expect(api.callsTo('PATCH', '/api/auth/me')[0]?.body).toEqual({ locale: 'hu' });
    expect(signInLanguage()).toBeNull();
    expect(i18n.language).toBe('hu');
  });

  it('only forgets the choice when the account already has that language', async () => {
    const api = patchMeMock();
    pickBeforeSignIn('hu');
    renderWithProviders(<div>app</div>, { me: makeMe({ locale: 'hu' }) });
    await waitFor(() => expect(signInLanguage()).toBeNull());
    expect(i18n.language).toBe('hu');
    expect(api.callsTo('PATCH', '/api/auth/me')).toHaveLength(0);
  });

  it('keeps the picked language and warns when saving it fails', async () => {
    const api = installFetchMock().on('PATCH', '/api/auth/me', () => errorResponse(500, 'internal_error'));
    pickBeforeSignIn('hu');
    renderWithProviders(<div>app</div>, { me: makeMe({ locale: 'en' }) });
    expect(await screen.findByText('A nyelvi beállítást nem sikerült menteni a fiókjába.')).toBeInTheDocument();
    expect(api.callsTo('PATCH', '/api/auth/me')).toHaveLength(1);
    expect(i18n.language).toBe('hu');
    expect(signInLanguage()).toBeNull();
  });

  it('ignores anything in storage that is not a UI locale', async () => {
    const api = patchMeMock();
    pickBeforeSignIn('xx');
    renderWithProviders(<div>app</div>, { me: makeMe({ locale: 'hu' }) });
    await waitFor(() => expect(i18n.language).toBe('hu'));
    expect(api.callsTo('PATCH', '/api/auth/me')).toHaveLength(0);
  });

  it("[hi] loads and applies the account's Hindi language", async () => {
    const api = patchMeMock();
    renderWithProviders(<div>app</div>, { me: makeMe({ locale: 'hi' }) });
    await waitFor(() => expect(i18n.resolvedLanguage).toBe('hi'));
    expect(i18n.hasResourceBundle('hi', 'common')).toBe(true);
    expect(i18n.t('nav.cases')).toBe('मामले');
    expect(window.localStorage.getItem(LANGUAGE_STORAGE_KEY)).toBe('hi');
    expect(api.callsTo('PATCH', '/api/auth/me')).toHaveLength(0);
  });

  it('[hi] saves Hindi picked on the sign-in page to the account', async () => {
    const api = patchMeMock();
    pickBeforeSignIn('hi');
    const { queryClient } = renderWithProviders(<div>app</div>, { me: makeMe({ locale: 'en' }) });
    await waitFor(() => expect(api.callsTo('PATCH', '/api/auth/me')).toHaveLength(1));
    expect(api.callsTo('PATCH', '/api/auth/me')[0]?.body).toEqual({ locale: 'hi' });
    await waitFor(() => expect(queryClient.getQueryData<Me>(['auth', 'me'])?.locale).toBe('hi'));
    await waitFor(() => expect(i18n.resolvedLanguage).toBe('hi'));
    expect(signInLanguage()).toBeNull();
  });

  it("[mr] loads and applies the account's Marathi language", async () => {
    renderWithProviders(<div>app</div>, { me: makeMe({ locale: 'mr' }) });
    await waitFor(() => expect(i18n.resolvedLanguage).toBe('mr'));
    expect(i18n.hasResourceBundle('mr', 'common')).toBe(true);
  });
});

describe('AuthProvider: the browser switches to another account', () => {
  const ME = makeMe();
  const OTHER = makeIndiaMe();
  const ACCOUNTS = makeBrowserAccounts([makeBrowserAccount(OTHER, { active: true }), makeBrowserAccount(ME)]);

  /** Who the tab shows and how many accounts it lists. */
  function Probe() {
    const { me } = useAuth();
    const accounts = useAccounts();
    return (
      <div>
        <span data-testid="who">{me?.full_name ?? 'none'}</span>
        <span data-testid="accounts">{accounts.data?.accounts.length ?? '-'}</span>
      </div>
    );
  }

  it('keeps the expected user equal to the me cache on every write, at once, and forgets it on unmount', async () => {
    installFetchMock();
    const { queryClient, unmount } = renderWithProviders(<div>app</div>, { me: ME });
    await waitFor(() => expect(getExpectedUserId()).toBe(ME.id));
    act(() => {
      queryClient.setQueryData(authKeys.me, OTHER);
      expect(getExpectedUserId()).toBe(OTHER.id);
      queryClient.setQueryData(authKeys.me, null);
      expect(getExpectedUserId()).toBeNull();
      queryClient.setQueryData(authKeys.me, ME);
    });
    expect(getExpectedUserId()).toBe(ME.id);
    unmount();
    expect(getExpectedUserId()).toBeNull();
  });

  it("follows 409 account_changed: reloads me and the accounts, and drops the previous user's data", async () => {
    const api = installFetchMock().on('GET', '/api/auth/me', OTHER).on('GET', '/api/auth/accounts', ACCOUNTS);
    const { queryClient } = renderWithProviders(<Probe />, { me: ME });
    await waitFor(() => expect(screen.getByTestId('accounts')).toHaveTextContent('2'));
    queryClient.setQueryData(['cases', 'x'], { title: 'Bizalmas' });
    act(() => {
      window.dispatchEvent(
        new CustomEvent(AUTH_ACCOUNT_CHANGED_EVENT, { detail: { code: 'account_changed', path: '/api/cases' } }),
      );
    });
    await waitFor(() => expect(screen.getByTestId('who')).toHaveTextContent(OTHER.full_name));
    expect(getExpectedUserId()).toBe(OTHER.id);
    await waitFor(() => expect(queryClient.getQueryData(['cases', 'x'])).toBeUndefined());
    await waitFor(() => expect(api.callsTo('GET', '/api/auth/accounts').length).toBeGreaterThanOrEqual(2));
    expect(api.callsTo('GET', '/api/auth/me')).toHaveLength(1);
  });

  it("follows another tab's account change (BroadcastChannel) and ignores its own messages", async () => {
    const bus = installBroadcastChannelMock();
    const api = installFetchMock().on('GET', '/api/auth/me', OTHER).on('GET', '/api/auth/accounts', ACCOUNTS);
    renderWithProviders(<Probe />, { me: ME });
    await waitFor(() => expect(bus.openChannels('verdictum-auth')).toBe(1));

    postAccountChanged(); // this tab's own notice: it already shows the new account
    act(() => bus.deliver('verdictum-auth', { type: 'something-else', sender: 'another-tab' }));
    await new Promise((resolve) => setTimeout(resolve, 30));
    expect(api.callsTo('GET', '/api/auth/me')).toHaveLength(0);
    expect(screen.getByTestId('who')).toHaveTextContent(ME.full_name);

    act(() => bus.deliver('verdictum-auth', { type: 'account-changed', sender: 'another-tab' }));
    await waitFor(() => expect(screen.getByTestId('who')).toHaveTextContent(OTHER.full_name));
    expect(api.callsTo('GET', '/api/auth/me')).toHaveLength(1);
    expect(getExpectedUserId()).toBe(OTHER.id);
  });

  it("signs a signed-out tab in when another tab signs in", async () => {
    const bus = installBroadcastChannelMock();
    installFetchMock().on('GET', '/api/auth/me', ME).on('GET', '/api/auth/accounts', ACCOUNTS);
    renderWithProviders(<Probe />, { me: null });
    await waitFor(() => expect(bus.openChannels('verdictum-auth')).toBe(1));
    act(() => bus.deliver('verdictum-auth', { type: 'account-changed', sender: 'another-tab' }));
    await waitFor(() => expect(screen.getByTestId('who')).toHaveTextContent(ME.full_name));
  });

  it('closes its channel when unmounted', async () => {
    const bus = installBroadcastChannelMock();
    installFetchMock();
    const { unmount } = renderWithProviders(<div>app</div>, { me: ME });
    await waitFor(() => expect(bus.openChannels('verdictum-auth')).toBe(1));
    unmount();
    expect(bus.openChannels()).toBe(0);
  });

  it('works without BroadcastChannel: renders, and still follows 409 account_changed', async () => {
    expect(typeof BroadcastChannel).toBe('undefined'); // setup.ts removes it
    const api = installFetchMock().on('GET', '/api/auth/me', OTHER).on('GET', '/api/auth/accounts', ACCOUNTS);
    renderWithProviders(<Probe />, { me: ME });
    expect(screen.getByTestId('who')).toHaveTextContent(ME.full_name);
    expect(() => postAccountChanged()).not.toThrow();
    act(() => {
      window.dispatchEvent(new CustomEvent(AUTH_ACCOUNT_CHANGED_EVENT, { detail: { code: 'account_changed', path: '/' } }));
    });
    await waitFor(() => expect(screen.getByTestId('who')).toHaveTextContent(OTHER.full_name));
    expect(api.callsTo('GET', '/api/auth/me')).toHaveLength(1);
  });
});
