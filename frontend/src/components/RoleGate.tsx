import type { ReactNode } from 'react';
import type { FirmRole } from '../api/types';
import { hasFirmRole, useAuth } from '../auth/context';

export interface RoleGateProps {
  /** Firm roles allowed to see `children`. */
  roles: readonly FirmRole[];
  children: ReactNode;
  /** Rendered for other roles (default: nothing). */
  fallback?: ReactNode;
}

/**
 * Hides UI for users without one of the given firm roles. This is a UX convenience only:
 * every permission is enforced by the API.
 */
export function RoleGate({ roles, children, fallback = null }: RoleGateProps) {
  const { me } = useAuth();
  return <>{hasFirmRole(me, roles) ? children : fallback}</>;
}
