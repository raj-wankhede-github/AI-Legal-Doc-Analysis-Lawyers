/** Confirmable actions on a firm user (users table → confirmation modal). */
import type { AdminUser } from '../../api/admin';
import type { FirmRole } from '../../api/types';

export type SimpleUserActionType = 'deactivate' | 'activate' | 'reset_mfa' | 'revoke_sessions' | 'unlock';

export type UserAction =
  | { type: 'role'; user: AdminUser; role: FirmRole }
  | { type: 'change_email'; user: AdminUser }
  | { type: SimpleUserActionType; user: AdminUser };

/** The actions confirmed with one button (all but the e-mail change, which asks for the new address). */
export type ConfirmUserAction = Exclude<UserAction, { type: 'change_email' }>;

/** Stable identity of an action (used as a React key so each modal opening starts fresh). */
export function userActionKey(action: UserAction): string {
  return action.type === 'role' ? `${action.user.id}:role:${action.role}` : `${action.user.id}:${action.type}`;
}
