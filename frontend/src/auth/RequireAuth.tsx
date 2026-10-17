import { Box, Center } from '@mantine/core';
import type { ReactNode } from 'react';
import { Navigate, Outlet, useLocation } from 'react-router';
import { ErrorAlert } from '../components/ErrorAlert';
import { LoadingState } from '../components/LoadingState';
import { useAuth } from './context';
import { loginPath, mfaPath } from './redirect';

export const ACCOUNT_SECURITY_PATH = '/account/security';

/**
 * Route guard for the authenticated application.
 * - no session → `/login?next=<current path>`
 * - MFA pending (password ok, TOTP not yet verified) → `/login/mfa?next=…`
 * - firm enforces MFA but the user is not enrolled → `/account/security` (the only allowed page)
 * Client-side guards are UX only; the API enforces the same rules (spec §4).
 */
export function RequireAuth({ children }: { children?: ReactNode }) {
  const { status, error, refetch } = useAuth();
  const location = useLocation();
  const returnTo = `${location.pathname}${location.search}${location.hash}`;

  if (status === 'loading') {
    if (error) {
      return (
        <Center mih="100vh" p="md">
          <Box maw={480} w="100%">
            <ErrorAlert error={error} onRetry={refetch} />
          </Box>
        </Center>
      );
    }
    return <LoadingState fullScreen />;
  }
  if (status === 'anonymous') return <Navigate to={loginPath(returnTo)} replace />;
  if (status === 'mfa_pending') return <Navigate to={mfaPath(returnTo)} replace />;
  if (status === 'enrollment_required' && location.pathname !== ACCOUNT_SECURITY_PATH) {
    return <Navigate to={ACCOUNT_SECURITY_PATH} replace />;
  }
  return <>{children ?? <Outlet />}</>;
}
