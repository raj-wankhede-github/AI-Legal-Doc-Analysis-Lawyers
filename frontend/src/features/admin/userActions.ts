/** Confirmable actions on a firm user (users table → confirmation modal). */
import type { AdminUser } from '../../api/admin';
import type { FirmRole } from '../../api/types';

export type SimpleUserActionType = 'deactivate' | 'activate' | 'reset_mfa' | 'revoke_sessions' | 'unlock';

export type UserAction =
  | { type: 'role'; user: AdminUser; role: FirmRole }
  | { type: SimpleUserActionType; user: AdminUser };

/** Stable identity of an action (used as a React key so each modal opening starts fresh). */
export function userActionKey(action: UserAction): string {
  return action.type === 'role' ? `${action.user.id}:role:${action.role}` : `${action.user.id}:${action.type}`;
}
