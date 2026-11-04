/**
 * Auth, account, invitation, meta, taxonomy and directory endpoints (spec §5) plus React Query hooks.
 *
 * Conventions every feature module follows (see handoff notes):
 * - Endpoint functions are plain async functions grouped in an `xxxApi` object; hooks wrap them.
 * - Query keys are hierarchical arrays starting with the resource family, e.g. `['auth', 'me']`,
 *   `['cases', caseId, 'documents']`. Export them from a `xxxKeys` object for invalidation.
 * - Paths are built with `apiPath` so ids are percent-encoded.
 */
import {
  useMutation,
  useQuery,
  useQueryClient,
  type QueryClient,
} from '@tanstack/react-query';
import { useCallback } from 'react';
import { useTranslation } from 'react-i18next';
import { postAccountChanged } from './authBroadcast';
import { api, apiPath, apiRequest, hasErrorCode, isApiError, setExpectedUserId } from './client';
import type {
  BrowserAccounts,
  ChangePasswordRequest,
  DirectoryUser,
  InvitationAcceptRequest,
  InvitationInfo,
  LoginRequest,
  LoginResponse,
  Me,
  MeFirm,
  Meta,
  MfaDisableRequest,
  MfaEnableResponse,
  MfaSetupResponse,
  MfaVerifyRequest,
  SessionInfo,
  SwitchAccountRequest,
  Tax,
  Taxonomy,
  TaxonomyGroups,
  TaxonomyKind,
  TaxonomyLabels,
  UpdateMeRequest,
  UserResponse,
} from './types';

// ---------------------------------------------------------------------------------------------
// Query keys
// ---------------------------------------------------------------------------------------------

export const authKeys = {
  me: ['auth', 'me'] as const,
  /** The accounts signed in to this browser (`GET /api/auth/accounts`). */
  accounts: ['auth', 'accounts'] as const,
  sessions: ['auth', 'sessions'] as const,
  invitation: (token: string) => ['invitations', token] as const,
};

/** How many accounts one browser may be signed in to, until `GET /api/auth/accounts` says (owner, 2026-11-04). */
export const DEFAULT_MAX_ACCOUNTS = 3;

export const metaKeys = {
  meta: ['meta'] as const,
  taxonomy: ['taxonomy'] as const,
  directory: ['directory'] as const,
};

// ---------------------------------------------------------------------------------------------
// Endpoint functions
// ---------------------------------------------------------------------------------------------

/**
 * `GET /api/auth/me`. Resolves to `null` when there is no session (401) instead of throwing,
 * so "logged out" is a normal data state for the auth query. It asks which account the browser is
 * signed in to, so it never sends the tab's expected user (`skipUserCheck`).
 */
export async function fetchMe(signal?: AbortSignal): Promise<Me | null> {
  try {
    return await apiRequest<Me>('/api/auth/me', { signal, skipAuthEvents: true, skipUserCheck: true });
  } catch (error) {
    if (isApiError(error) && error.status === 401) return null;
    throw error;
  }
}

export const authApi = {
  login: (body: LoginRequest) => api.post<LoginResponse>('/api/auth/login', body),
  verifyMfa: (body: MfaVerifyRequest) => api.post<UserResponse>('/api/auth/mfa/verify', body),
  logout: () => api.post<void>('/api/auth/logout'),
  /** Ends every account signed in to this browser. */
  logoutAll: () => api.post<void>('/api/auth/logout-all'),
  /** The accounts signed in to this browser; works signed out too (then lists the background accounts only). */
  accounts: (signal?: AbortSignal) =>
    api.get<BrowserAccounts>('/api/auth/accounts', { signal, skipUserCheck: true }),
  /** Makes one of the browser's background accounts the active one. */
  switchAccount: (sessionId: string) => {
    const body: SwitchAccountRequest = { session_id: sessionId };
    return api.post<UserResponse>('/api/auth/accounts/switch', body);
  },
  me: fetchMe,
  updateMe: (body: UpdateMeRequest) => api.patch<Me>('/api/auth/me', body),
  changePassword: (body: ChangePasswordRequest) => api.post<void>('/api/auth/password', body),
  mfaSetup: () => api.post<MfaSetupResponse>('/api/auth/mfa/setup'),
  mfaEnable: (body: MfaVerifyRequest) => api.post<MfaEnableResponse>('/api/auth/mfa/enable', body),
  mfaDisable: (body: MfaDisableRequest) => api.post<void>('/api/auth/mfa/disable', body),
  listSessions: (signal?: AbortSignal) => api.get<SessionInfo[]>('/api/auth/sessions', { signal }),
  revokeSession: (sessionId: string) => api.delete<void>(apiPath`/api/auth/sessions/${sessionId}`),
  getInvitation: (token: string, signal?: AbortSignal) =>
    api.get<InvitationInfo>(apiPath`/api/invitations/${token}`, { signal }),
  acceptInvitation: (token: string, body: InvitationAcceptRequest) =>
    api.post<UserResponse>(apiPath`/api/invitations/${token}/accept`, body),
};

export const metaApi = {
  meta: (signal?: AbortSignal) => api.get<Meta>('/api/meta', { signal }),
  taxonomy: (signal?: AbortSignal) => api.get<Taxonomy>('/api/taxonomy', { signal }),
  directory: (signal?: AbortSignal) => api.get<DirectoryUser[]>('/api/users/directory', { signal }),
};

// ---------------------------------------------------------------------------------------------
// Auth state helpers
// ---------------------------------------------------------------------------------------------

export type AuthStatus =
  | 'loading'
  | 'anonymous'
  | 'mfa_pending'
  | 'enrollment_required'
  | 'authenticated';

/** Derives the coarse auth state used by route guards. */
export function deriveAuthStatus(me: Me | null | undefined): AuthStatus {
  if (me === undefined) return 'loading';
  if (me === null) return 'anonymous';
  if (me.mfa_enabled && !me.mfa_verified) return 'mfa_pending';
  if (me.mfa_enrollment_required) return 'enrollment_required';
  return 'authenticated';
}

/** True when the session may call regular (non-auth) endpoints. */
export function isFullySignedIn(me: Me | null | undefined): me is Me {
  return deriveAuthStatus(me) === 'authenticated';
}

/** True for the `me` probe's query key. */
export function isMeQueryKey(queryKey: readonly unknown[]): boolean {
  return queryKey.length === authKeys.me.length && queryKey[0] === authKeys.me[0] && queryKey[1] === authKeys.me[1];
}

/**
 * Removes every cached query except the `me` probe (the list of the browser's accounts too). Called on login,
 * logout, account switch, invitation accept and session invalidation so one user's data can never be shown to
 * the next user of a browser.
 */
export async function resetUserScopedCache(queryClient: QueryClient): Promise<void> {
  const notMe = (query: { queryKey: readonly unknown[] }): boolean => !isMeQueryKey(query.queryKey);
  await queryClient.cancelQueries({ predicate: notMe });
  queryClient.removeQueries({ predicate: notMe });
}

/**
 * Writes the signed-in identity: the API client's expected user (`X-Verdictum-User`) first, then the `me` cache,
 * in the same synchronous step, so no request made for the new identity carries the previous one's id.
 */
export function setMe(queryClient: QueryClient, me: Me | null): void {
  setExpectedUserId(me?.id ?? null);
  queryClient.setQueryData<Me | null>(authKeys.me, me);
}

/** Per client: the identity {@link replaceMe} last dropped the previous user's cache for. */
const cacheResetFor = new WeakMap<QueryClient, string | null>();

/**
 * Replaces the signed-in identity (sign-in, account switch, sign-out): stops a `me` probe in flight, drops every
 * cached query of the previous user, then sets `me`. The `AuthProvider` would drop the cache again when it sees
 * the identity change; {@link takeCacheResetMark} tells it this was done already, so the queries the pages have
 * just started for the new identity are not cancelled.
 */
export async function replaceMe(queryClient: QueryClient, me: Me | null): Promise<void> {
  await queryClient.cancelQueries({ queryKey: authKeys.me, exact: true });
  await resetUserScopedCache(queryClient);
  cacheResetFor.set(queryClient, me?.id ?? null);
  setMe(queryClient, me);
}

/**
 * The identity whose cache {@link replaceMe} already dropped (`undefined`: none), once: the mark is cleared, so it
 * covers only the identity change it was made for.
 */
export function takeCacheResetMark(queryClient: QueryClient): string | null | undefined {
  const mark = cacheResetFor.get(queryClient);
  cacheResetFor.delete(queryClient);
  return mark;
}

/** Per client (one per tab): the user whose pages the application layout showed last. */
const shownUserFor = new WeakMap<QueryClient, string>();

/**
 * Remembers the user whose pages the application layout shows. It outlives the layout: a tab can pass through the
 * sign-in pages while the browser's account changes (another tab added an account that still needs its second
 * factor, or signed out of every account and signed in as someone else). The layout that mounts afterwards then
 * still sees the change, and the sign-in pages never open the previous account's page as the new one (`next`,
 * `returnPathFor` in `auth/redirect.ts`).
 */
export function rememberShownUser(queryClient: QueryClient, userId: string): void {
  shownUserFor.set(queryClient, userId);
}

/** The user whose pages this tab showed last (`null`: none since the tab was loaded or signed out here). */
export function lastShownUser(queryClient: QueryClient): string | null {
  return shownUserFor.get(queryClient) ?? null;
}

/** Forgets the shown user: this tab signed out and nobody is left, so the next sign-in starts afresh. */
export function forgetShownUser(queryClient: QueryClient): void {
  shownUserFor.delete(queryClient);
}

// ---------------------------------------------------------------------------------------------
// Hooks
// ---------------------------------------------------------------------------------------------

/** Current user (`null` when logged out, `undefined` while the first probe is in flight). */
export function useMe() {
  return useQuery({
    queryKey: authKeys.me,
    queryFn: ({ signal }) => fetchMe(signal),
    staleTime: 60_000,
  });
}

/**
 * The accounts signed in to this browser: the active one first, then the background ones it can switch to.
 * Loaded once the `me` probe has settled, signed out too (the sign-in page offers the accounts still signed in).
 */
export function useAccounts() {
  const { data: me } = useMe();
  return useQuery({
    queryKey: authKeys.accounts,
    queryFn: ({ signal }) => authApi.accounts(signal),
    enabled: me !== undefined,
  });
}

// Mutations that carry passwords, TOTP secrets or recovery codes use `gcTime: 0` so their
// variables and results leave the MutationCache as soon as no component observes them.
/** Signs in; with `add_account: true` the account signed in so far stays signed in in the background. */
export function useLogin() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (body: LoginRequest) => authApi.login(body),
    gcTime: 0,
    onSuccess: async (data) => {
      // MFA pending: load the partially authenticated `me` so the MFA screen can render.
      const me = data.user ?? (await fetchMe());
      await replaceMe(queryClient, me);
      postAccountChanged();
    },
  });
}

export function useVerifyMfa() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (body: MfaVerifyRequest) => authApi.verifyMfa(body),
    gcTime: 0,
    onSuccess: (data) => {
      setMe(queryClient, data.user);
      postAccountChanged();
    },
  });
}

/**
 * Makes one of the browser's background accounts the active one, in every tab. Neither navigates nor notifies:
 * the layout does both when it sees the identity change, here as in the other tabs.
 */
export function useSwitchAccount() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (sessionId: string) => authApi.switchAccount(sessionId),
    onSuccess: async (data) => {
      await replaceMe(queryClient, data.user);
      postAccountChanged();
    },
    // The account may have expired or been signed out elsewhere (404): show the browser's accounts as they are.
    onError: () => queryClient.invalidateQueries({ queryKey: authKeys.accounts }),
  });
}

/** A failed request that still means the session is gone: 401 (expired, revoked elsewhere, no cookie). */
function sessionAlreadyEnded(error: unknown): boolean {
  return isApiError(error) && error.status === 401;
}

/**
 * Ends the server-side session (`POST /api/auth/logout`). Resolves only when the session is gone:
 * revoked now (204) or already ended (401). A `403 csrf_failed` means the `vd_csrf` cookie no
 * longer matches the session (deleted or damaged): `GET /api/auth/me` issues it again and the
 * logout is repeated once. Any other failure (offline, 5xx, a second CSRF failure) rejects, because
 * the session may still be valid and the browser would be signed in again on the next visit; so does
 * `409 account_changed` (the browser switched to another account in another tab: nothing was signed out).
 */
export async function endSession(): Promise<void> {
  try {
    await authApi.logout();
    return;
  } catch (error) {
    if (sessionAlreadyEnded(error)) return;
    if (!hasErrorCode(error, 'csrf_failed')) throw error;
  }
  if ((await fetchMe()) === null) return;
  try {
    await authApi.logout();
  } catch (error) {
    if (!sessionAlreadyEnded(error)) throw error;
  }
}

/**
 * Ends every account signed in to this browser (`POST /api/auth/logout-all`), with the same single retry as
 * {@link endSession} after `403 csrf_failed`. Any other failure rejects: the accounts may still be signed in.
 */
export async function endAllSessions(): Promise<void> {
  try {
    await authApi.logoutAll();
    return;
  } catch (error) {
    if (!hasErrorCode(error, 'csrf_failed')) throw error;
  }
  // Re-issues `vd_csrf` for the active account; with none left, the server asks for no token.
  await fetchMe();
  await authApi.logoutAll();
}

/** What a sign-out did. */
export interface SignOutResult {
  /** The account signed out (`null` when the tab showed none). */
  signedOut: Me | null;
  /** The browser's next signed-in account, which took over; `null` when no account is left. */
  next: Me | null;
}

/**
 * After a sign-out the server makes the browser's next signed-in account the active one, if any: `GET
 * /api/auth/me` tells which. The account just signed out is never the next one, and a failed probe counts as
 * none (the sign-in page then offers the accounts still signed in).
 */
async function nextSignedInAccount(signedOut: Me | null): Promise<Me | null> {
  let me: Me | null;
  try {
    me = await fetchMe();
  } catch {
    return null;
  }
  return me && me.id !== signedOut?.id ? me : null;
}

/**
 * Signs out of the account this tab shows. Local state (the `me` probe and every cached query) is
 * changed only once the server has ended the session ({@link endSession}); when that fails the user
 * stays signed in, so the caller can say so instead of confirming a sign-out that did not happen. When
 * another account of the browser takes over, `me` becomes that account ({@link SignOutResult.next}).
 */
export function useLogout() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async (): Promise<SignOutResult> => {
      const signedOut = queryClient.getQueryData<Me | null>(authKeys.me) ?? null;
      await endSession();
      return { signedOut, next: await nextSignedInAccount(signedOut) };
    },
    onSuccess: async ({ next }) => {
      if (!next) forgetShownUser(queryClient);
      await replaceMe(queryClient, next);
      postAccountChanged();
    },
  });
}

/** Signs out of every account signed in to this browser. */
export function useLogoutAll() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: endAllSessions,
    onSuccess: async () => {
      forgetShownUser(queryClient);
      await replaceMe(queryClient, null);
      postAccountChanged();
    },
  });
}

export function useUpdateMe() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (body: UpdateMeRequest) => authApi.updateMe(body),
    onSuccess: (me) => {
      setMe(queryClient, me);
    },
  });
}

export function useChangePassword() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (body: ChangePasswordRequest) => authApi.changePassword(body),
    gcTime: 0,
    onSuccess: () => queryClient.invalidateQueries({ queryKey: authKeys.sessions }),
  });
}

export function useMfaSetup() {
  return useMutation({ mutationFn: () => authApi.mfaSetup(), gcTime: 0 });
}

export function useMfaEnable() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (body: MfaVerifyRequest) => authApi.mfaEnable(body),
    gcTime: 0,
    onSuccess: () => queryClient.invalidateQueries({ queryKey: authKeys.me }),
  });
}

export function useMfaDisable() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (body: MfaDisableRequest) => authApi.mfaDisable(body),
    gcTime: 0,
    onSuccess: () => queryClient.invalidateQueries({ queryKey: authKeys.me }),
  });
}

export function useSessions() {
  const { data: me } = useMe();
  return useQuery({
    queryKey: authKeys.sessions,
    queryFn: ({ signal }) => authApi.listSessions(signal),
    enabled: isFullySignedIn(me),
  });
}

export function useRevokeSession() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (sessionId: string) => authApi.revokeSession(sessionId),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: authKeys.sessions }),
  });
}

/** Public invitation lookup; never retried (invalid tokens are a normal outcome). */
export function useInvitation(token: string | undefined) {
  return useQuery({
    queryKey: authKeys.invitation(token ?? ''),
    queryFn: ({ signal }) => authApi.getInvitation(token ?? '', signal),
    enabled: !!token,
    retry: false,
    staleTime: Infinity,
  });
}

export function useAcceptInvitation(token: string) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (body: InvitationAcceptRequest) => authApi.acceptInvitation(token, body),
    gcTime: 0,
    onSuccess: async (data) => {
      await replaceMe(queryClient, data.user);
      postAccountChanged();
    },
  });
}

export function useMeta() {
  const { data: me } = useMe();
  return useQuery({
    queryKey: metaKeys.meta,
    queryFn: ({ signal }) => metaApi.meta(signal),
    enabled: isFullySignedIn(me),
    staleTime: 5 * 60_000,
  });
}

export function useTaxonomy() {
  const { data: me } = useMe();
  return useQuery({
    queryKey: metaKeys.taxonomy,
    queryFn: ({ signal }) => metaApi.taxonomy(signal),
    enabled: isFullySignedIn(me),
    staleTime: 5 * 60_000,
  });
}

export function useDirectory() {
  const { data: me } = useMe();
  return useQuery({
    queryKey: metaKeys.directory,
    queryFn: ({ signal }) => metaApi.directory(signal),
    enabled: isFullySignedIn(me),
    staleTime: 60_000,
  });
}

// ---------------------------------------------------------------------------------------------
// Legal profile
// ---------------------------------------------------------------------------------------------

/** The signed-in user's firm (`undefined` while loading or signed out). */
export function useFirm(): MeFirm | undefined {
  const { data: me } = useMe();
  return me ? me.firm : undefined;
}

/**
 * i18next `context` of profile-specific texts: India-profile firms get the `<key>_in` variant
 * (Indian examples in placeholders and example questions), every other firm the base key.
 * Usage: `t('form.title_placeholder', { context: profileContext(firm) })`.
 */
export function profileContext(firm: Pick<MeFirm, 'legal_profile'> | null | undefined): 'in' | undefined {
  return firm?.legal_profile === 'in' ? 'in' : undefined;
}

/** {@link profileContext} of the signed-in user's firm. */
export function useProfileContext(): 'in' | undefined {
  return profileContext(useFirm());
}

// ---------------------------------------------------------------------------------------------
// Taxonomy labels
// ---------------------------------------------------------------------------------------------

const TAXONOMY_FIELD: Record<TaxonomyKind, keyof TaxonomyGroups> = {
  case_type: 'case_types',
  procedural_stage: 'procedural_stages',
  objective: 'objectives',
};

/**
 * Label of a taxonomy item in the UI language: the label in that language, else the English one,
 * else the Hungarian one (the backend's `TaxItem` chain). Hindi and Marathi therefore fall back to
 * English, never to Hungarian; Hungarian falls back to English, and any other language is English.
 */
export function taxonomyLabel(item: TaxonomyLabels | undefined, language: string): string | undefined {
  if (!item) return undefined;
  const own: Record<string, string | null | undefined> = {
    hu: item.label_hu,
    hi: item.label_hi,
    mr: item.label_mr,
  };
  return own[language.slice(0, 2)] || item.label_en || item.label_hu;
}

/**
 * Finds a taxonomy item by kind and key, for its label: an active item, else a deactivated one
 * (an existing case or template keeps a deactivated key and still shows its label).
 */
export function findTaxonomyItem(
  taxonomy: Taxonomy | undefined,
  kind: TaxonomyKind,
  key: string | null | undefined,
): Tax | undefined {
  if (!taxonomy || !key) return undefined;
  const field = TAXONOMY_FIELD[kind];
  return (
    taxonomy[field].find((item) => item.key === key) ?? taxonomy.inactive?.[field].find((item) => item.key === key)
  );
}

/**
 * Returns `(kind, key) => label` in the current UI language. Unknown keys are returned as-is
 * (they are slugs from our own API, rendered as text).
 */
export function useTaxonomyLabel(): (kind: TaxonomyKind, key: string | null | undefined) => string {
  const { data: taxonomy } = useTaxonomy();
  const { i18n } = useTranslation();
  const language = i18n.resolvedLanguage ?? i18n.language;
  return useCallback(
    (kind, key) => taxonomyLabel(findTaxonomyItem(taxonomy, kind, key), language) ?? key ?? '',
    [taxonomy, language],
  );
}
