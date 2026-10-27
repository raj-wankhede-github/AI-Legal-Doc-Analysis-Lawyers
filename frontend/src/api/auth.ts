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
import { api, apiPath, apiRequest, hasErrorCode, isApiError } from './client';
import type {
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
  sessions: ['auth', 'sessions'] as const,
  invitation: (token: string) => ['invitations', token] as const,
};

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
 * so "logged out" is a normal data state for the auth query.
 */
export async function fetchMe(signal?: AbortSignal): Promise<Me | null> {
  try {
    return await apiRequest<Me>('/api/auth/me', { signal, skipAuthEvents: true });
  } catch (error) {
    if (isApiError(error) && error.status === 401) return null;
    throw error;
  }
}

export const authApi = {
  login: (body: LoginRequest) => api.post<LoginResponse>('/api/auth/login', body),
  verifyMfa: (body: MfaVerifyRequest) => api.post<UserResponse>('/api/auth/mfa/verify', body),
  logout: () => api.post<void>('/api/auth/logout'),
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

/**
 * Removes every cached query except the `me` probe. Called on login, logout, invitation accept
 * and session invalidation so one user's data can never be shown to the next user of a browser.
 */
export async function resetUserScopedCache(queryClient: QueryClient): Promise<void> {
  const notMe = (query: { queryKey: readonly unknown[] }): boolean =>
    !(query.queryKey[0] === authKeys.me[0] && query.queryKey[1] === authKeys.me[1]);
  await queryClient.cancelQueries({ predicate: notMe });
  queryClient.removeQueries({ predicate: notMe });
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

// Mutations that carry passwords, TOTP secrets or recovery codes use `gcTime: 0` so their
// variables and results leave the MutationCache as soon as no component observes them.
export function useLogin() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (body: LoginRequest) => authApi.login(body),
    gcTime: 0,
    onSuccess: async (data) => {
      await resetUserScopedCache(queryClient);
      if (data.user) {
        queryClient.setQueryData(authKeys.me, data.user);
      } else {
        // MFA pending: load the partially authenticated `me` so the MFA screen can render.
        await queryClient.fetchQuery({
          queryKey: authKeys.me,
          queryFn: ({ signal }) => fetchMe(signal),
          staleTime: 0,
        });
      }
    },
  });
}

export function useVerifyMfa() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (body: MfaVerifyRequest) => authApi.verifyMfa(body),
    gcTime: 0,
    onSuccess: (data) => {
      queryClient.setQueryData(authKeys.me, data.user);
    },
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
 * the session may still be valid and the browser would be signed in again on the next visit.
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
 * Signs out. Local state (the `me` probe and every cached query) is cleared only once the server
 * has ended the session ({@link endSession}); when that fails the user stays signed in, so the
 * caller can say so instead of confirming a sign-out that did not happen.
 */
export function useLogout() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: endSession,
    onSuccess: async () => {
      await resetUserScopedCache(queryClient);
      queryClient.setQueryData(authKeys.me, null);
    },
  });
}

export function useUpdateMe() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (body: UpdateMeRequest) => authApi.updateMe(body),
    onSuccess: (me) => {
      queryClient.setQueryData(authKeys.me, me);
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
      await resetUserScopedCache(queryClient);
      queryClient.setQueryData(authKeys.me, data.user);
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
