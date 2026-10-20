import { screen, waitFor } from '@testing-library/react';
import { beforeEach, describe, expect, it } from 'vitest';
import i18n, { LANGUAGE_STORAGE_KEY, SIGN_IN_LANGUAGE_KEY, signInLanguage } from '../../i18n';
import { errorResponse, installFetchMock, jsonResponse } from '../../test/fetchMock';
import { makeMe, makeMfaPendingMe } from '../../test/fixtures';
import { renderWithProviders } from '../../test/utils';
import type { Me } from '../../api/types';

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
