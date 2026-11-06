import { Box, Center } from '@mantine/core';
import { useQueryClient } from '@tanstack/react-query';
import type { ReactNode } from 'react';
import { Navigate, Outlet, useLocation } from 'react-router';
import { signedOutHere } from '../api/auth';
import { ErrorAlert } from '../components/ErrorAlert';
import { LoadingState } from '../components/LoadingState';
import { useAuth } from './context';
import { loginPath, mfaPath } from './redirect';

export const ACCOUNT_SECURITY_PATH = '/account/security';

/**
 * Route guard for the authenticated application.
 * - no session → `/login?next=<current path>`; after this tab signed out itself and nobody is left, `/login`
 *   alone (`signedOutHere`): the sign-out's own move to `/login` and this redirect agree, whichever comes first,
 *   and the address bar keeps no page or case id of the account that signed out (Back included)
 * - MFA pending (password ok, TOTP not yet verified) → `/login/mfa?next=…`
 * - firm enforces MFA but the user is not enrolled → `/account/security` (the only allowed page)
 * Client-side guards are UX only; the API enforces the same rules (spec §4).
 *
 * Each redirect is keyed by the location (OB-21): React Router's `<Navigate>` redirects from an effect that runs
 * again only when its target changes. Back pressed while the move to the target is still waiting for the page's code
 * would otherwise leave the earlier `<Navigate>` mounted, with the same target, and the tab blank at the old address.
 */
export function RequireAuth({ children }: { children?: ReactNode }) {
  const { status, error, refetch } = useAuth();
  const queryClient = useQueryClient();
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
  if (status === 'anonymous') {
    return <Navigate key={location.key} to={loginPath(signedOutHere(queryClient) ? null : returnTo)} replace />;
  }
  if (status === 'mfa_pending') return <Navigate key={location.key} to={mfaPath(returnTo)} replace />;
  if (status === 'enrollment_required' && location.pathname !== ACCOUNT_SECURITY_PATH) {
    return <Navigate key={location.key} to={ACCOUNT_SECURITY_PATH} replace />;
  }
  return <>{children ?? <Outlet />}</>;
}
