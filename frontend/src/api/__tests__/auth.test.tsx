import { act, renderHook, waitFor } from '@testing-library/react';
import type { ReactNode } from 'react';
import { afterEach, describe, expect, it, vi } from 'vitest';
import i18n, { setLanguage } from '../../i18n';
import { installBroadcastChannelMock } from '../../test/broadcastChannel';
import { emptyResponse, errorResponse, installFetchMock, jsonResponse } from '../../test/fetchMock';
import {
  makeBrowserAccount,
  makeBrowserAccounts,
  makeIndiaMe,
  makeMe,
  makeMfaPendingMe,
  makeTaxonomy,
} from '../../test/fixtures';
import { stubNavigationType, unstubNavigationType } from '../../test/navigation';
import { createTestQueryClient, TestProviders } from '../../test/utils';
import {
  authKeys,
  deriveAuthStatus,
  endAllSessions,
  endSession,
  fetchMe,
  findTaxonomyItem,
  isFullySignedIn,
  lastShownUser,
  rememberShownUser,
  replaceMe,
  resetUserScopedCache,
  RETURN_PATH_OWNER_KEY,
  returnPathOwner,
  setMe,
  SIGNED_OUT_HERE_KEY,
  signedOutHere,
  takeCacheResetMark,
  taxonomyLabel,
  useAccounts,
  useLogin,
  useLogout,
  useLogoutAll,
  useMeta,
  useSwitchAccount,
  useTaxonomyLabel,
  type SignOutResult,
} from '../auth';
import {
  api as apiClient,
  ApiError,
  AUTH_ACCOUNT_CHANGED_EVENT,
  getExpectedUserId,
  setExpectedUserId,
} from '../client';
import { shouldRetryQuery } from '../queryClient';
import type { Me } from '../types';

describe('auth state helpers', () => {
  it('derives the auth status from me', () => {
    expect(deriveAuthStatus(undefined)).toBe('loading');
    expect(deriveAuthStatus(null)).toBe('anonymous');
    expect(deriveAuthStatus(makeMfaPendingMe())).toBe('mfa_pending');
    expect(deriveAuthStatus(makeMe({ mfa_enrollment_required: true }))).toBe('enrollment_required');
    expect(deriveAuthStatus(makeMe())).toBe('authenticated');
    expect(deriveAuthStatus(makeMe({ mfa_enabled: true, mfa_verified: true }))).toBe('authenticated');
    expect(isFullySignedIn(makeMfaPendingMe())).toBe(false);
  });

  it('fetchMe maps 401 to null and propagates other errors', async () => {
    installFetchMock().once('GET', '/api/auth/me', () => errorResponse(401, 'not_authenticated'));
    await expect(fetchMe()).resolves.toBeNull();
    installFetchMock().once('GET', '/api/auth/me', () => errorResponse(500, 'internal_error'));
    await expect(fetchMe()).rejects.toBeInstanceOf(ApiError);
  });
});

describe('endSession (sign-out)', () => {
  it('resolves once the session is gone: revoked now (204) or already ended (401)', async () => {
    installFetchMock().once('POST', '/api/auth/logout', () => emptyResponse());
    await expect(endSession()).resolves.toBeUndefined();
    installFetchMock().once('POST', '/api/auth/logout', () => errorResponse(401, 'session_expired'));
    await expect(endSession()).resolves.toBeUndefined();
  });

  it('rejects while the session may still be valid (offline, 5xx)', async () => {
    installFetchMock().on('POST', '/api/auth/logout', () => {
      throw new TypeError('Failed to fetch');
    });
    await expect(endSession()).rejects.toMatchObject({ code: 'network_error' });
    installFetchMock().on('POST', '/api/auth/logout', () => errorResponse(503, 'service_unavailable'));
    await expect(endSession()).rejects.toMatchObject({ status: 503 });
  });

  it('on csrf_failed lets GET /api/auth/me re-issue the token and tries once more', async () => {
    const api = installFetchMock()
      .on('POST', '/api/auth/logout', () => errorResponse(403, 'csrf_failed'))
      .on('GET', '/api/auth/me', () => jsonResponse(makeMe()));
    await expect(endSession()).rejects.toMatchObject({ code: 'csrf_failed' });
    expect(api.callsTo('POST', '/api/auth/logout')).toHaveLength(2);
    expect(api.callsTo('GET', '/api/auth/me')).toHaveLength(1);

    // The session ended meanwhile: nothing left to sign out of.
    const gone = installFetchMock()
      .on('POST', '/api/auth/logout', () => errorResponse(403, 'csrf_failed'))
      .on('GET', '/api/auth/me', () => errorResponse(401, 'not_authenticated'));
    await expect(endSession()).resolves.toBeUndefined();
    expect(gone.callsTo('POST', '/api/auth/logout')).toHaveLength(1);
  });
});

describe('query retry policy', () => {
  it('never retries client errors and retries server/network errors twice', () => {
    expect(shouldRetryQuery(0, new ApiError({ status: 404, code: 'not_found' }))).toBe(false);
    expect(shouldRetryQuery(0, new ApiError({ status: 429, code: 'rate_limited' }))).toBe(false);
    expect(shouldRetryQuery(0, new ApiError({ status: 503, code: 'service_unavailable' }))).toBe(true);
    expect(shouldRetryQuery(1, new ApiError({ status: 0, code: 'network_error' }))).toBe(true);
    expect(shouldRetryQuery(2, new ApiError({ status: 500, code: 'internal_error' }))).toBe(false);
  });
});

describe('meta and taxonomy hooks', () => {
  function wrapper(me: ReturnType<typeof makeMe> | null) {
    const queryClient = createTestQueryClient();
    queryClient.setQueryData(authKeys.me, me);
    return function Wrapper({ children }: { children: ReactNode }) {
      return <TestProviders queryClient={queryClient}>{children}</TestProviders>;
    };
  }

  it('does not call /api/meta before the user is fully signed in', async () => {
    const api = installFetchMock();
    renderHook(() => useMeta(), { wrapper: wrapper(makeMfaPendingMe()) });
    await new Promise((resolve) => setTimeout(resolve, 20));
    expect(api.callsTo('GET', '/api/meta')).toHaveLength(0);
  });

  it('localises taxonomy labels', async () => {
    installFetchMock().on('GET', '/api/taxonomy', makeTaxonomy());
    const { result } = renderHook(() => useTaxonomyLabel(), { wrapper: wrapper(makeMe()) });
    await waitFor(() => expect(result.current('case_type', 'polgari')).toBe('Polgári jog'));
    expect(result.current('case_type', 'ismeretlen')).toBe('ismeretlen');
    expect(result.current('objective', null)).toBe('');
    const taxonomy = makeTaxonomy();
    expect(taxonomyLabel(findTaxonomyItem(taxonomy, 'procedural_stage', 'elsofoku'), 'en')).toBe('First instance');
  });

  it('labels taxonomy items in the UI language, falling back to English before Hungarian', () => {
    const hungarianItem = { label_hu: 'Polgári jog', label_en: 'Civil law', label_hi: null, label_mr: null };
    expect(taxonomyLabel(hungarianItem, 'hu')).toBe('Polgári jog');
    expect(taxonomyLabel(hungarianItem, 'en')).toBe('Civil law');
    // Hindi and Marathi are translations of the English interface: English, never Hungarian.
    expect(taxonomyLabel(hungarianItem, 'hi')).toBe('Civil law');
    expect(taxonomyLabel(hungarianItem, 'mr')).toBe('Civil law');
    expect(taxonomyLabel({ label_hu: 'Polgári jog', label_en: 'Civil law' }, 'hi')).toBe('Civil law');
    expect(taxonomyLabel(hungarianItem, 'de')).toBe('Civil law');

    const indiaItem = {
      label_hu: 'Criminal',
      label_en: 'Criminal',
      label_hi: 'आपराधिक',
      label_mr: 'फौजदारी',
    };
    expect(taxonomyLabel(indiaItem, 'hi')).toBe('आपराधिक');
    expect(taxonomyLabel(indiaItem, 'mr')).toBe('फौजदारी');
    expect(taxonomyLabel(indiaItem, 'en')).toBe('Criminal');
    expect(taxonomyLabel({ ...indiaItem, label_mr: '' }, 'mr')).toBe('Criminal');

    // The Hungarian label is the last resort only.
    expect(taxonomyLabel({ label_hu: 'Munkajog', label_en: '' }, 'hi')).toBe('Munkajog');
    expect(taxonomyLabel(undefined, 'hi')).toBeUndefined();
  });

  it('labels taxonomy pickers in English in the Hindi interface of a Hungarian firm', async () => {
    await setLanguage('hi');
    expect(i18n.resolvedLanguage).toBe('hi');
    installFetchMock().on('GET', '/api/taxonomy', makeTaxonomy());
    const { result } = renderHook(() => useTaxonomyLabel(), { wrapper: wrapper(makeMe({ locale: 'hi' })) });
    await waitFor(() => expect(result.current('case_type', 'polgari')).toBe('Civil law'));
    expect(result.current('procedural_stage', 'elsofoku')).toBe('First instance');
  });
});

describe('accounts of the browser (switch account)', () => {
  const ME = makeMe();
  const OTHER = makeIndiaMe();

  afterEach(() => setExpectedUserId(null));

  /** Providers (AuthProvider included) around a client seeded with `me` (`'probe'`: nothing seeded, the probe runs). */
  function setup(me: Me | null | 'probe' = ME) {
    const queryClient = createTestQueryClient();
    if (me !== 'probe') queryClient.setQueryData(authKeys.me, me);
    function Wrapper({ children }: { children: ReactNode }) {
      return <TestProviders queryClient={queryClient}>{children}</TestProviders>;
    }
    return { queryClient, wrapper: Wrapper };
  }

  it('setMe moves the expected user together with the me cache, before any request of the new identity', async () => {
    const api = installFetchMock().on('GET', '/api/cases', { items: [], total: 0 });
    const queryClient = createTestQueryClient();
    setMe(queryClient, OTHER);
    expect(getExpectedUserId()).toBe(OTHER.id);
    expect(queryClient.getQueryData(authKeys.me)).toEqual(OTHER);
    await apiClient.get('/api/cases');
    setMe(queryClient, null);
    expect(getExpectedUserId()).toBeNull();
    await apiClient.get('/api/cases');
    expect(api.calls.map((call) => call.headers.get('X-Verdictum-User'))).toEqual([OTHER.id, null]);
  });

  it('the me probe never names the expected user (it asks which account is signed in)', async () => {
    const api = installFetchMock().on('GET', '/api/auth/me', OTHER);
    setExpectedUserId(ME.id);
    await expect(fetchMe()).resolves.toEqual(OTHER);
    expect(api.calls[0]?.headers.has('X-Verdictum-User')).toBe(false);
  });

  it('useAccounts loads once the me probe has settled, signed out too, without the expected user', async () => {
    const accounts = makeBrowserAccounts([makeBrowserAccount(OTHER)]);
    const api = installFetchMock()
      .on('GET', '/api/auth/me', () => errorResponse(401, 'not_authenticated'))
      .on('GET', '/api/auth/accounts', accounts);
    const { wrapper } = setup('probe');
    const { result } = renderHook(() => useAccounts(), { wrapper });
    await waitFor(() => expect(result.current.data).toEqual(accounts));
    expect(api.calls.map((call) => call.path)).toEqual(['/api/auth/me', '/api/auth/accounts']);
    expect(api.calls[1]?.headers.has('X-Verdictum-User')).toBe(false);
  });

  it('useAccounts does not load while the me probe is still in flight', async () => {
    const api = installFetchMock().on('GET', '/api/auth/me', () => new Promise<Response>(() => {}));
    const { wrapper } = setup('probe');
    renderHook(() => useAccounts(), { wrapper });
    await waitFor(() => expect(api.callsTo('GET', '/api/auth/me')).toHaveLength(1));
    await new Promise((resolve) => setTimeout(resolve, 20));
    expect(api.callsTo('GET', '/api/auth/accounts')).toHaveLength(0);
  });

  it('useSwitchAccount makes the other account the one shown, drops the previous data and tells the other tabs', async () => {
    const bus = installBroadcastChannelMock();
    const target = makeBrowserAccount(OTHER);
    const api = installFetchMock().on('POST', '/api/auth/accounts/switch', { user: OTHER });
    const { queryClient, wrapper } = setup(ME);
    queryClient.setQueryData(['cases', 'x'], { title: 'Bizalmas' });
    queryClient.setQueryData(authKeys.accounts, makeBrowserAccounts([makeBrowserAccount(ME, { active: true }), target]));
    const { result } = renderHook(() => useSwitchAccount(), { wrapper });
    await waitFor(() => expect(getExpectedUserId()).toBe(ME.id));

    await act(() => result.current.mutateAsync(target.session_id));
    expect(api.callsTo('POST', '/api/auth/accounts/switch')[0]?.body).toEqual({ session_id: target.session_id });
    expect(queryClient.getQueryData(authKeys.me)).toEqual(OTHER);
    expect(getExpectedUserId()).toBe(OTHER.id);
    expect(queryClient.getQueryData(['cases', 'x'])).toBeUndefined();
    expect(queryClient.getQueryData(authKeys.accounts)).toBeUndefined();
    expect(bus.sent).toEqual([
      { name: 'verdictum-auth', data: { type: 'account-changed', sender: expect.any(String) as string } },
    ]);
  });

  it('useSwitchAccount: an account that is gone (404) changes nothing and reloads the list', async () => {
    const bus = installBroadcastChannelMock();
    const api = installFetchMock()
      .on('POST', '/api/auth/accounts/switch', () => errorResponse(404, 'not_found'))
      .on('GET', '/api/auth/accounts', makeBrowserAccounts([makeBrowserAccount(ME, { active: true })]));
    const { queryClient, wrapper } = setup(ME);
    queryClient.setQueryData(['cases', 'x'], { title: 'Bizalmas' });
    const { result } = renderHook(() => ({ switchAccount: useSwitchAccount(), accounts: useAccounts() }), { wrapper });
    await waitFor(() => expect(api.callsTo('GET', '/api/auth/accounts')).toHaveLength(1));
    await act(async () => {
      await expect(
        result.current.switchAccount.mutateAsync(makeBrowserAccount(OTHER).session_id),
      ).rejects.toMatchObject({ code: 'not_found' });
    });
    await waitFor(() => expect(api.callsTo('GET', '/api/auth/accounts')).toHaveLength(2));
    expect(queryClient.getQueryData(authKeys.me)).toEqual(ME);
    expect(getExpectedUserId()).toBe(ME.id);
    expect(queryClient.getQueryData(['cases', 'x'])).toEqual({ title: 'Bizalmas' });
    expect(bus.sent).toEqual([]);
  });

  it('useLogout: the next signed-in account of the browser takes over', async () => {
    const bus = installBroadcastChannelMock();
    const api = installFetchMock()
      .on('POST', '/api/auth/logout', () => emptyResponse())
      .on('GET', '/api/auth/me', OTHER);
    const { queryClient, wrapper } = setup(ME);
    queryClient.setQueryData(['cases', 'x'], { title: 'Bizalmas' });
    const { result } = renderHook(() => useLogout(), { wrapper });
    await waitFor(() => expect(getExpectedUserId()).toBe(ME.id));

    let outcome: SignOutResult | undefined;
    await act(async () => {
      outcome = await result.current.mutateAsync();
    });
    expect(outcome).toEqual({ signedOut: ME, next: OTHER });
    expect(api.callsTo('POST', '/api/auth/logout')[0]?.headers.get('X-Verdictum-User')).toBe(ME.id);
    expect(api.callsTo('GET', '/api/auth/me')[0]?.headers.has('X-Verdictum-User')).toBe(false);
    expect(queryClient.getQueryData(authKeys.me)).toEqual(OTHER);
    expect(getExpectedUserId()).toBe(OTHER.id);
    expect(queryClient.getQueryData(['cases', 'x'])).toBeUndefined();
    expect(bus.sent).toHaveLength(1);
  });

  it.each([
    ['no account is left (401)', () => errorResponse(401, 'not_authenticated')],
    ['the probe fails', () => errorResponse(503, 'service_unavailable')],
    ['the probe names the account just signed out', () => jsonResponse(makeMe())],
  ])('useLogout: signed out when %s', async (_case, reply) => {
    installFetchMock()
      .on('POST', '/api/auth/logout', () => emptyResponse())
      .on('GET', '/api/auth/me', reply);
    const { queryClient, wrapper } = setup(ME);
    const { result } = renderHook(() => useLogout(), { wrapper });
    let outcome: SignOutResult | undefined;
    await act(async () => {
      outcome = await result.current.mutateAsync();
    });
    expect(outcome).toEqual({ signedOut: ME, next: null });
    expect(queryClient.getQueryData(authKeys.me)).toBeNull();
    expect(getExpectedUserId()).toBeNull();
  });

  it('useLogout: a stale tab (409 account_changed) signs nothing out, then follows the browser', async () => {
    const changed = vi.fn();
    window.addEventListener(AUTH_ACCOUNT_CHANGED_EVENT, changed);
    const api = installFetchMock()
      .on('POST', '/api/auth/logout', () => errorResponse(409, 'account_changed'))
      .on('GET', '/api/auth/me', OTHER);
    const { queryClient, wrapper } = setup(ME);
    queryClient.setQueryData(['cases', 'x'], { title: 'Bizalmas' });
    const { result } = renderHook(() => useLogout(), { wrapper });
    await waitFor(() => expect(getExpectedUserId()).toBe(ME.id));
    await act(async () => {
      await expect(result.current.mutateAsync()).rejects.toMatchObject({ status: 409, code: 'account_changed' });
    });
    window.removeEventListener(AUTH_ACCOUNT_CHANGED_EVENT, changed);
    expect(api.callsTo('POST', '/api/auth/logout')).toHaveLength(1);
    expect(changed).toHaveBeenCalledTimes(1);
    // The tab reloads as the browser's active account: never "signed out".
    await waitFor(() => expect(queryClient.getQueryData(authKeys.me)).toEqual(OTHER));
    await waitFor(() => expect(queryClient.getQueryData(['cases', 'x'])).toBeUndefined());
    expect(getExpectedUserId()).toBe(OTHER.id);
  });

  it('useLogoutAll signs out of every account of the browser and tells the other tabs', async () => {
    const bus = installBroadcastChannelMock();
    const api = installFetchMock().on('POST', '/api/auth/logout-all', () => emptyResponse());
    const { queryClient, wrapper } = setup(ME);
    queryClient.setQueryData(['cases', 'x'], { title: 'Bizalmas' });
    const { result } = renderHook(() => useLogoutAll(), { wrapper });
    await act(() => result.current.mutateAsync());
    expect(api.callsTo('POST', '/api/auth/logout-all')).toHaveLength(1);
    expect(queryClient.getQueryData(authKeys.me)).toBeNull();
    expect(getExpectedUserId()).toBeNull();
    expect(queryClient.getQueryData(['cases', 'x'])).toBeUndefined();
    expect(bus.sent).toHaveLength(1);
  });

  it('forgets the user the tab showed only when this tab signs out and no account is left', async () => {
    installFetchMock()
      .on('POST', '/api/auth/logout', () => emptyResponse())
      .on('POST', '/api/auth/logout-all', () => emptyResponse())
      .on('GET', '/api/auth/me', OTHER);
    const { queryClient, wrapper } = setup(ME);
    rememberShownUser(queryClient, ME.id);
    const { result } = renderHook(() => ({ logout: useLogout(), logoutAll: useLogoutAll() }), { wrapper });
    // The next account took over: the tab still knows whose pages it showed (the layout notices the change).
    await act(() => result.current.logout.mutateAsync());
    expect(lastShownUser(queryClient)).toBe(ME.id);
    // Nobody is left: the next sign-in in this tab starts afresh.
    await act(() => result.current.logoutAll.mutateAsync());
    expect(lastShownUser(queryClient)).toBeNull();
    expect(lastShownUser(createTestQueryClient())).toBeNull();
  });

  it('marks the tab as signed out here when nobody is left, keeping whose return paths remain, until a user is shown', async () => {
    installFetchMock()
      .on('POST', '/api/auth/logout', () => emptyResponse())
      .on('POST', '/api/auth/logout-all', () => emptyResponse())
      .on('GET', '/api/auth/me', () => errorResponse(401, 'not_authenticated'));
    const { queryClient, wrapper } = setup(ME);
    rememberShownUser(queryClient, ME.id);
    expect(signedOutHere(queryClient)).toBe(false);
    expect(returnPathOwner(queryClient)).toBe(ME.id);
    const { result } = renderHook(() => ({ logout: useLogout(), logoutAll: useLogoutAll() }), { wrapper });

    await act(() => result.current.logout.mutateAsync());
    expect(signedOutHere(queryClient)).toBe(true);
    // No "now signed in as" notice for the next sign-in, but a `next` still belongs to the account signed out.
    expect(lastShownUser(queryClient)).toBeNull();
    expect(returnPathOwner(queryClient)).toBe(ME.id);
    // The layout shows someone again: the tab's own sign-out is over.
    rememberShownUser(queryClient, OTHER.id);
    expect(signedOutHere(queryClient)).toBe(false);
    expect(returnPathOwner(queryClient)).toBe(OTHER.id);

    // Sign out of all accounts likewise, the shown account owning the return paths.
    act(() => setMe(queryClient, OTHER));
    await act(() => result.current.logoutAll.mutateAsync());
    expect(signedOutHere(queryClient)).toBe(true);
    expect(returnPathOwner(queryClient)).toBe(OTHER.id);
    // A new page load of this tab from a typed or pasted address still knows whose return paths remain, and is
    // not signed out here (its `next` stays for that account; Back and Forward are the next test). A new tab
    // knows nobody.
    expect(signedOutHere(createTestQueryClient())).toBe(false);
    expect(returnPathOwner(createTestQueryClient())).toBe(OTHER.id);
    expect(window.sessionStorage.getItem(RETURN_PATH_OWNER_KEY)).toBe(OTHER.id);
    window.sessionStorage.clear();
    expect(returnPathOwner(createTestQueryClient())).toBeNull();
  });

  it('keeps its own sign-out for a later page load reached with Back or Forward, not for a typed or pasted link', async () => {
    installFetchMock()
      .on('POST', '/api/auth/logout', () => emptyResponse())
      .on('GET', '/api/auth/me', () => errorResponse(401, 'not_authenticated'));
    const { queryClient, wrapper } = setup(ME);
    rememberShownUser(queryClient, ME.id);
    expect(window.sessionStorage.getItem(SIGNED_OUT_HERE_KEY)).toBeNull();
    const { result } = renderHook(() => useLogout(), { wrapper });
    await act(() => result.current.mutateAsync());
    expect(window.sessionStorage.getItem(SIGNED_OUT_HERE_KEY)).not.toBeNull();
    try {
      // A new page load of the tab from an address typed or pasted in: its `next` stays, for the account signed out.
      stubNavigationType('navigate');
      expect(signedOutHere(createTestQueryClient())).toBe(false);
      expect(returnPathOwner(createTestQueryClient())).toBe(ME.id);
      // A new page load reached with Back or Forward: signed out here as well.
      stubNavigationType('back_forward');
      expect(signedOutHere(createTestQueryClient())).toBe(true);
      // A user shown again ends it, for later page loads too.
      rememberShownUser(createTestQueryClient(), OTHER.id);
      expect(window.sessionStorage.getItem(SIGNED_OUT_HERE_KEY)).toBeNull();
      expect(signedOutHere(createTestQueryClient())).toBe(false);
    } finally {
      unstubNavigationType();
    }
  });

  it('does not mark the tab as signed out here when the next account takes over', async () => {
    installFetchMock()
      .on('POST', '/api/auth/logout', () => emptyResponse())
      .on('GET', '/api/auth/me', OTHER);
    const { queryClient, wrapper } = setup(ME);
    rememberShownUser(queryClient, ME.id);
    const { result } = renderHook(() => useLogout(), { wrapper });
    await act(() => result.current.mutateAsync());
    expect(signedOutHere(queryClient)).toBe(false);
    expect(returnPathOwner(queryClient)).toBe(ME.id);
  });

  it('endAllSessions repairs a damaged CSRF cookie once, and fails while the accounts may still be signed in', async () => {
    document.cookie = 'vd_csrf=tampered-token; path=/';
    const api = installFetchMock()
      .on('POST', '/api/auth/logout-all', () => emptyResponse())
      .once('POST', '/api/auth/logout-all', () => errorResponse(403, 'csrf_failed'))
      .on('GET', '/api/auth/me', () => {
        document.cookie = 'vd_csrf=session-token; path=/';
        return jsonResponse(ME);
      });
    await expect(endAllSessions()).resolves.toBeUndefined();
    const attempts = api.callsTo('POST', '/api/auth/logout-all');
    expect(attempts.map((call) => call.headers.get('X-CSRF-Token'))).toEqual(['tampered-token', 'session-token']);

    installFetchMock().on('POST', '/api/auth/logout-all', () => errorResponse(503, 'service_unavailable'));
    await expect(endAllSessions()).rejects.toMatchObject({ status: 503 });
    const twice = installFetchMock()
      .on('POST', '/api/auth/logout-all', () => errorResponse(403, 'csrf_failed'))
      .on('GET', '/api/auth/me', ME);
    await expect(endAllSessions()).rejects.toMatchObject({ code: 'csrf_failed' });
    expect(twice.callsTo('POST', '/api/auth/logout-all')).toHaveLength(2);
  });

  it('useLogin sends add_account when asked, shows the new account and tells the other tabs', async () => {
    const bus = installBroadcastChannelMock();
    const api = installFetchMock().on('POST', '/api/auth/login', { mfa_required: false, user: OTHER });
    const { queryClient, wrapper } = setup(ME);
    const { result } = renderHook(() => useLogin(), { wrapper });
    await act(() =>
      result.current.mutateAsync({ email: OTHER.email, password: 'Verdictum-Demo-2026!', add_account: true }),
    );
    expect(api.callsTo('POST', '/api/auth/login')[0]?.body).toEqual({
      email: OTHER.email,
      password: 'Verdictum-Demo-2026!',
      add_account: true,
    });
    expect(queryClient.getQueryData(authKeys.me)).toEqual(OTHER);
    expect(getExpectedUserId()).toBe(OTHER.id);
    expect(bus.sent).toHaveLength(1);
  });

  it('useLogin with a second factor shows the pending account (its MFA screen comes next)', async () => {
    const pending = makeIndiaMe({ mfa_enabled: true, mfa_verified: false });
    installFetchMock()
      .on('POST', '/api/auth/login', { mfa_required: true, user: null })
      .on('GET', '/api/auth/me', pending);
    const { queryClient, wrapper } = setup(ME);
    const { result } = renderHook(() => useLogin(), { wrapper });
    await act(() => result.current.mutateAsync({ email: OTHER.email, password: 'x', add_account: true }));
    expect(queryClient.getQueryData(authKeys.me)).toEqual(pending);
    expect(getExpectedUserId()).toBe(pending.id);
  });

  it('resetUserScopedCache drops the list of the browser accounts too, never me', async () => {
    const queryClient = createTestQueryClient();
    queryClient.setQueryData(authKeys.me, ME);
    queryClient.setQueryData(authKeys.accounts, makeBrowserAccounts([]));
    queryClient.setQueryData(authKeys.sessions, []);
    await resetUserScopedCache(queryClient);
    expect(queryClient.getQueryData(authKeys.accounts)).toBeUndefined();
    expect(queryClient.getQueryData(authKeys.sessions)).toBeUndefined();
    expect(queryClient.getQueryData(authKeys.me)).toEqual(ME);
  });

  it('replaceMe marks the identity whose cache it dropped, for one identity change only', async () => {
    const queryClient = createTestQueryClient();
    expect(takeCacheResetMark(queryClient)).toBeUndefined();
    await replaceMe(queryClient, OTHER);
    expect(takeCacheResetMark(queryClient)).toBe(OTHER.id);
    expect(takeCacheResetMark(queryClient)).toBeUndefined();
    await replaceMe(queryClient, null);
    expect(takeCacheResetMark(queryClient)).toBeNull();
  });
});
