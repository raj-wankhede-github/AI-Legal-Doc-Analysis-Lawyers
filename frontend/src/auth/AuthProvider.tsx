import { notifications } from '@mantine/notifications';
import { useQueryClient } from '@tanstack/react-query';
import { useEffect, useMemo, useRef, type ReactNode } from 'react';
import { useTranslation } from 'react-i18next';
import { authKeys, deriveAuthStatus, resetUserScopedCache, useMe } from '../api/auth';
import { AUTH_INVALID_EVENT, AUTH_REFRESH_EVENT, type AuthEventDetail } from '../api/client';
import type { Me } from '../api/types';
import { isLocale, setLanguage } from '../i18n';
import { AuthContext, type AuthContextValue } from './context';

/**
 * Owns the client-side auth state:
 * - `me` query (single source of truth for who is signed in),
 * - reacts to `AUTH_INVALID_EVENT` (401 from any request): wipes all cached user data and
 *   marks the user as signed out, so route guards redirect to the login page,
 * - reacts to `AUTH_REFRESH_EVENT` (403 mfa_required / mfa_enrollment_required): re-probes `me`,
 * - applies the user's saved UI language.
 */
export function AuthProvider({ children }: { children: ReactNode }) {
  const queryClient = useQueryClient();
  const { t } = useTranslation();
  const meQuery = useMe();
  const me = meQuery.data;
  const refetchMe = meQuery.refetch;

  useEffect(() => {
    const handleInvalid = (event: Event): void => {
      const detail = (event as CustomEvent<AuthEventDetail>).detail;
      const previous = queryClient.getQueryData<Me | null>(authKeys.me);
      void resetUserScopedCache(queryClient).then(() => {
        queryClient.setQueryData(authKeys.me, null);
      });
      if (previous) {
        notifications.show({
          id: 'verdictum-session-expired',
          color: 'orange',
          message: t('auth:session_expired_notice'),
          autoClose: 8_000,
          'data-code': detail?.code ?? 'not_authenticated',
        });
      }
    };
    const handleRefresh = (): void => {
      void queryClient.invalidateQueries({ queryKey: authKeys.me });
    };
    window.addEventListener(AUTH_INVALID_EVENT, handleInvalid);
    window.addEventListener(AUTH_REFRESH_EVENT, handleRefresh);
    return () => {
      window.removeEventListener(AUTH_INVALID_EVENT, handleInvalid);
      window.removeEventListener(AUTH_REFRESH_EVENT, handleRefresh);
    };
  }, [queryClient, t]);

  // Whenever the signed-in identity disappears or changes (e.g. the `me` re-probe on window
  // focus finds the session expired), drop everything cached for the previous user.
  const meId = me === undefined ? undefined : (me?.id ?? null);
  const previousMeId = useRef(meId);
  useEffect(() => {
    const previous = previousMeId.current;
    previousMeId.current = meId;
    if (previous && previous !== meId) void resetUserScopedCache(queryClient);
  }, [meId, queryClient]);

  const savedLocale = me?.locale;
  useEffect(() => {
    if (isLocale(savedLocale)) void setLanguage(savedLocale);
  }, [savedLocale]);

  const value = useMemo<AuthContextValue>(
    () => ({
      me,
      status: deriveAuthStatus(me),
      isAdmin: me?.role === 'admin',
      error: me === undefined ? meQuery.error : null,
      refetch: () => {
        void refetchMe();
      },
    }),
    [me, meQuery.error, refetchMe],
  );

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}
