/**
 * Users and invitations of the firm (`/api/admin/users`, `/api/admin/invitations`).
 *
 * `invite_url` (contains the one-time invitation token) is returned only by the create call. It is
 * never written to the query cache; the invitations list never contains tokens.
 */
import { useMutation, useQuery, useQueryClient, type QueryClient } from '@tanstack/react-query';
import { authKeys, metaKeys } from '../auth';
import { api, apiPath } from '../client';
import type { FirmRole, Id, IsoDateTime, Locale, Me, UserRef } from '../types';
import { adminKeys } from './keys';

/** A firm user as seen by an administrator (no hashes, secrets or tokens). */
export interface AdminUser {
  id: Id;
  email: string;
  full_name: string;
  role: FirmRole;
  locale: Locale;
  is_active: boolean;
  mfa_enabled: boolean;
  /** Non-null only while a login lockout is in effect. */
  locked_until: IsoDateTime | null;
  failed_login_count: number;
  /** Sessions that are neither revoked nor expired. */
  active_sessions: number;
  last_login_at: IsoDateTime | null;
  created_at: IsoDateTime;
}

export interface UpdateAdminUserRequest {
  role?: FirmRole;
  is_active?: boolean;
  /** The new sign-in address (409 `email_in_use` when an account of any firm has it). */
  email?: string;
}

/** A pending invitation (never contains the token). */
export interface AdminInvitation {
  id: Id;
  email: string;
  role: FirmRole;
  expires_at: IsoDateTime;
  created_at: IsoDateTime;
  invited_by: UserRef | null;
}

export interface CreateInvitationRequest {
  email: string;
  role: FirmRole;
}

/** Returned once by `POST /api/admin/invitations`; `invite_url` is never shown again. */
export interface InvitationCreated {
  id: Id;
  email: string;
  role: FirmRole;
  expires_at: IsoDateTime;
  invite_url: string;
}

export const usersApi = {
  listUsers: (signal?: AbortSignal) => api.get<AdminUser[]>('/api/admin/users', { signal }),
  updateUser: (userId: Id, body: UpdateAdminUserRequest) =>
    api.patch<AdminUser>(apiPath`/api/admin/users/${userId}`, body),
  resetUserMfa: (userId: Id) => api.post<AdminUser>(apiPath`/api/admin/users/${userId}/reset-mfa`),
  revokeUserSessions: (userId: Id) => api.post<AdminUser>(apiPath`/api/admin/users/${userId}/revoke-sessions`),
  unlockUser: (userId: Id) => api.post<AdminUser>(apiPath`/api/admin/users/${userId}/unlock`),

  listInvitations: (signal?: AbortSignal) => api.get<AdminInvitation[]>('/api/admin/invitations', { signal }),
  createInvitation: (body: CreateInvitationRequest) => api.post<InvitationCreated>('/api/admin/invitations', body),
  revokeInvitation: (invitationId: Id) => api.delete<void>(apiPath`/api/admin/invitations/${invitationId}`),
};

/** Writes an updated user into the cached list and refreshes everything derived from users. */
function applyUserUpdate(queryClient: QueryClient, updated: AdminUser): void {
  queryClient.setQueryData<AdminUser[]>(adminKeys.users, (list) =>
    list?.map((user) => (user.id === updated.id ? updated : user)),
  );
  void queryClient.invalidateQueries({ queryKey: adminKeys.users });
  // Role / active changes affect the user directory (member pickers, audit actor filter).
  void queryClient.invalidateQueries({ queryKey: metaKeys.directory });
  const me = queryClient.getQueryData<Me | null>(authKeys.me);
  if (me && me.id === updated.id) void queryClient.invalidateQueries({ queryKey: authKeys.me });
}

export function useAdminUsers() {
  return useQuery({
    queryKey: adminKeys.users,
    queryFn: ({ signal }) => usersApi.listUsers(signal),
    staleTime: 30_000,
  });
}

export function useUpdateAdminUser() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: ({ userId, body }: { userId: Id; body: UpdateAdminUserRequest }) => usersApi.updateUser(userId, body),
    onSuccess: (user) => applyUserUpdate(queryClient, user),
  });
}

export function useResetUserMfa() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (userId: Id) => usersApi.resetUserMfa(userId),
    onSuccess: (user) => applyUserUpdate(queryClient, user),
  });
}

export function useRevokeUserSessions() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (userId: Id) => usersApi.revokeUserSessions(userId),
    onSuccess: (user) => {
      applyUserUpdate(queryClient, user);
      // The admin may have revoked their own other sessions.
      void queryClient.invalidateQueries({ queryKey: authKeys.sessions });
    },
  });
}

export function useUnlockUser() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (userId: Id) => usersApi.unlockUser(userId),
    onSuccess: (user) => applyUserUpdate(queryClient, user),
  });
}

export function useAdminInvitations() {
  return useQuery({
    queryKey: adminKeys.invitations,
    queryFn: ({ signal }) => usersApi.listInvitations(signal),
    staleTime: 30_000,
  });
}

/**
 * Creates an invitation. The response (with the one-time `invite_url`) is returned to the
 * caller only; callers should `reset()` the mutation once they copied the link into local state.
 */
export function useCreateInvitation() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (body: CreateInvitationRequest) => usersApi.createInvitation(body),
    // The response holds the one-time token: drop it from the MutationCache once unobserved.
    gcTime: 0,
    onSuccess: () => queryClient.invalidateQueries({ queryKey: adminKeys.invitations }),
  });
}

export function useRevokeInvitation() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (invitationId: Id) => usersApi.revokeInvitation(invitationId),
    onSuccess: (_data, invitationId) => {
      queryClient.setQueryData<AdminInvitation[]>(adminKeys.invitations, (list) =>
        list?.filter((invitation) => invitation.id !== invitationId),
      );
      void queryClient.invalidateQueries({ queryKey: adminKeys.invitations });
    },
  });
}
