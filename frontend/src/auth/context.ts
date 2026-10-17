import { createContext, useContext } from 'react';
import type { AuthStatus } from '../api/auth';
import type { CaseRole, FirmRole, Me } from '../api/types';

export interface AuthContextValue {
  /** `undefined` while loading, `null` when logged out. */
  me: Me | null | undefined;
  status: AuthStatus;
  isAdmin: boolean;
  /** Set when the `me` probe failed for a reason other than "not logged in". */
  error: unknown;
  refetch: () => void;
}

export const AuthContext = createContext<AuthContextValue | null>(null);

/** Access the auth state. Must be used below `<AuthProvider>`. */
export function useAuth(): AuthContextValue {
  const value = useContext(AuthContext);
  if (!value) throw new Error('useAuth must be used within <AuthProvider>');
  return value;
}

/** True when `me` has one of the given firm roles. UI convenience only — the API enforces access. */
export function hasFirmRole(me: Me | null | undefined, roles: readonly FirmRole[]): boolean {
  return !!me && roles.includes(me.role);
}

const CASE_ROLE_RANK: Record<CaseRole, number> = { viewer: 1, editor: 2, owner: 3 };

/** True when `role` is at least `minimum` (viewer < editor < owner). */
export function caseRoleAtLeast(role: CaseRole | null | undefined, minimum: CaseRole): boolean {
  return !!role && CASE_ROLE_RANK[role] >= CASE_ROLE_RANK[minimum];
}
