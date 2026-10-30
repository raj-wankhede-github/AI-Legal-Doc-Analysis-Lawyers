import { notifications } from '@mantine/notifications';
import { useQueryClient } from '@tanstack/react-query';
import { useEffect, useMemo, useRef, type ReactNode } from 'react';
import { useTranslation } from 'react-i18next';
import { authKeys, deriveAuthStatus, isFullySignedIn, resetUserScopedCache, useMe, useUpdateMe } from '../api/auth';
import { AUTH_INVALID_EVENT, AUTH_REFRESH_EVENT, type AuthEventDetail } from '../api/client';
import type { Me } from '../api/types';
import { notifyWarning } from '../components/notify';
import i18n, { forgetSignInLanguage, isLocale, setLanguage, signInLanguage } from '../i18n';
import { AuthContext, type AuthContextValue } from './context';

/**
 * Owns the client-side auth state:
 * - `me` query (single source of truth for who is signed in),
 * - reacts to `AUTH_INVALID_EVENT` (401 from any request): wipes all cached user data and
 *   marks the user as signed out, so route guards redirect to the login page,
 * - reacts to `AUTH_REFRESH_EVENT` (403 mfa_required / mfa_enrollment_required, 402 ai_budget_exceeded):
 *   re-probes `me`, so route guards and the AI buttons (`me.firm.ai_available`) follow without a reload,
 * - applies the user's saved UI language, or saves a language picked on the sign-in pages in
 *   this tab to the account instead (see `rememberSignInLanguage`).
 */
export function AuthProvider({ children }: { children: ReactNode }) {
  const queryClient = useQueryClient();
  const { t } = useTranslation();
  const meQuery = useMe();
  const { mutate: saveLocale } = useUpdateMe();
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
  const fullySignedIn = isFullySignedIn(me);
  useEffect(() => {
    if (!isLocale(savedLocale)) return;
    const chosen = signInLanguage();
    if (chosen === null) {
      // No choice on the sign-in pages: the account's language wins (and is remembered on the device).
      void setLanguage(savedLocale);
      return;
    }
    // The language picked before sign-in stays; it is saved to the account once that is allowed
    // (after MFA verification / enrolment). The account's language does not replace it.
    void setLanguage(chosen);
    if (chosen === savedLocale) {
      forgetSignInLanguage();
      return;
    }
    if (!fullySignedIn) return;
    forgetSignInLanguage();
    // `i18n` is the module instance: the hook's one changes with the language and, as a dependency,
    // would re-run this effect (re-applying the account's language) on every switch.
    saveLocale({ locale: chosen }, { onError: () => notifyWarning(i18n.t('common:language_save_failed')) });
  }, [savedLocale, fullySignedIn, saveLocale]);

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
