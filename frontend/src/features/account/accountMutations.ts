/**
 * Account mutations that carry credentials or one-time secrets (passwords, the TOTP secret,
 * recovery codes). They call the foundation's `authApi` and invalidate the same keys as the
 * `api/auth.ts` hooks, but use `gcTime: 0`: TanStack Query keeps a mutation's `variables` and
 * `data` in its MutationCache for 5 minutes by default, and these values must not outlive the
 * component that displays them. Components additionally `reset()` once the data was taken over.
 */
import { useMutation, useQueryClient } from '@tanstack/react-query';
import { authApi, authKeys } from '../../api/auth';
import type { ChangePasswordRequest, MfaDisableRequest, MfaVerifyRequest } from '../../api/types';

const SENSITIVE_GC_TIME = 0;

/** `POST /api/auth/password` (rotates the session server-side; other sessions are revoked). */
export function usePasswordChange() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (body: ChangePasswordRequest) => authApi.changePassword(body),
    gcTime: SENSITIVE_GC_TIME,
    onSuccess: () => queryClient.invalidateQueries({ queryKey: authKeys.sessions }),
  });
}

/** `POST /api/auth/mfa/setup` → `{secret, otpauth_uri}`. */
export function useMfaEnrolmentStart() {
  return useMutation({
    mutationFn: () => authApi.mfaSetup(),
    gcTime: SENSITIVE_GC_TIME,
  });
}

/** `POST /api/auth/mfa/enable` → `{recovery_codes}` (session rotated, other sessions revoked). */
export function useMfaEnrolmentConfirm() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (body: MfaVerifyRequest) => authApi.mfaEnable(body),
    gcTime: SENSITIVE_GC_TIME,
    onSuccess: async () => {
      await queryClient.invalidateQueries({ queryKey: authKeys.me });
      void queryClient.invalidateQueries({ queryKey: authKeys.sessions });
    },
  });
}

/** `POST /api/auth/mfa/disable` with password + TOTP / recovery code. */
export function useMfaDisableAction() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (body: MfaDisableRequest) => authApi.mfaDisable(body),
    gcTime: SENSITIVE_GC_TIME,
    onSuccess: () => queryClient.invalidateQueries({ queryKey: authKeys.me }),
  });
}
