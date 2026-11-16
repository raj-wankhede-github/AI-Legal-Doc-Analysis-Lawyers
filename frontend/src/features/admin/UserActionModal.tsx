import { Alert, Button, Group, Modal, Stack, Text, TextInput } from '@mantine/core';
import { IconAlertTriangle } from '@tabler/icons-react';
import { useState, type FormEvent } from 'react';
import { useTranslation } from 'react-i18next';
import {
  useResetUserMfa,
  useRevokeUserSessions,
  useUnlockUser,
  useUpdateAdminUser,
  type AdminUser,
} from '../../api/admin';
import { ErrorAlert } from '../../components/ErrorAlert';
import { notifySuccess } from '../../components/notify';
import { isPlausibleEmail } from './adminUtils';
import { userActionKey, type ConfirmUserAction, type UserAction } from './userActions';

const EMAIL_MAX_LENGTH = 320;

const DANGEROUS: ReadonlySet<UserAction['type']> = new Set(['deactivate', 'reset_mfa', 'revoke_sessions']);

interface ActionBodyProps {
  action: ConfirmUserAction;
  selfId: string | undefined;
  onDone: (updated: AdminUser, action: UserAction) => void;
  onCancel: () => void;
  onBusyChange: (busy: boolean) => void;
}

function ActionBody({ action, selfId, onDone, onCancel, onBusyChange }: ActionBodyProps) {
  const { t, i18n } = useTranslation('admin');
  const { t: tc } = useTranslation();
  const updateUser = useUpdateAdminUser();
  const resetMfa = useResetUserMfa();
  const revokeSessions = useRevokeUserSessions();
  const unlock = useUnlockUser();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<unknown>(null);
  const { user } = action;
  const name = user.full_name;
  const isSelf = user.id === selfId;

  let message: string;
  const warnings: string[] = [];
  switch (action.type) {
    case 'role':
      message = t('users.action.role.message', {
        name,
        from: tc(`roles.${user.role}`),
        to: tc(`roles.${action.role}`),
      });
      if (isSelf && action.role !== 'admin') warnings.push(t('users.action.role.self_warning'));
      if (action.role === 'admin') warnings.push(t('users.action.role.admin_warning'));
      break;
    case 'revoke_sessions':
      message = isSelf
        ? t('users.action.revoke_sessions.self_message')
        : t('users.action.revoke_sessions.message', { name, count: user.active_sessions });
      break;
    default:
      message = t(`users.action.${action.type}.message`, { name });
  }

  const run = async (): Promise<void> => {
    setBusy(true);
    onBusyChange(true);
    setError(null);
    try {
      let updated: AdminUser;
      switch (action.type) {
        case 'role':
          updated = await updateUser.mutateAsync({ userId: user.id, body: { role: action.role } });
          break;
        case 'deactivate':
          updated = await updateUser.mutateAsync({ userId: user.id, body: { is_active: false } });
          break;
        case 'activate':
          updated = await updateUser.mutateAsync({ userId: user.id, body: { is_active: true } });
          break;
        case 'reset_mfa':
          updated = await resetMfa.mutateAsync(user.id);
          break;
        case 'revoke_sessions':
          updated = await revokeSessions.mutateAsync(user.id);
          break;
        case 'unlock':
          updated = await unlock.mutateAsync(user.id);
          break;
      }
      notifySuccess(i18n.t(`admin:users.action.${action.type}.success`, { name }));
      onDone(updated, action);
    } catch (caught) {
      setError(caught);
    } finally {
      setBusy(false);
      onBusyChange(false);
    }
  };

  const danger = DANGEROUS.has(action.type) || (action.type === 'role' && isSelf);

  return (
    <Stack gap="md" data-testid="user-action-modal" data-action={action.type}>
      <Text size="sm">{message}</Text>
      {warnings.map((warning) => (
        <Alert key={warning} color="orange" variant="light" icon={<IconAlertTriangle size={18} />}>
          {warning}
        </Alert>
      ))}
      <ErrorAlert error={error} />
      <Group justify="flex-end" gap="sm">
        <Button variant="default" onClick={onCancel} disabled={busy}>
          {tc('actions.cancel')}
        </Button>
        <Button color={danger ? 'red' : undefined} loading={busy} onClick={() => void run()}>
          {t(`users.action.${action.type}.confirm`)}
        </Button>
      </Group>
    </Stack>
  );
}

interface ChangeEmailBodyProps {
  user: AdminUser;
  selfId: string | undefined;
  onDone: (updated: AdminUser) => void;
  onCancel: () => void;
  onBusyChange: (busy: boolean) => void;
}

/**
 * "Change email address": the new address (checked like an invitation's), `PATCH /api/admin/users/{id}` with
 * `email`. The server ends the user's sessions (an administrator's own current session stays) and answers
 * `409 email_in_use` for an address of any other account, shown translated in the dialog.
 */
function ChangeEmailBody({ user, selfId, onDone, onCancel, onBusyChange }: ChangeEmailBodyProps) {
  const { t, i18n } = useTranslation('admin');
  const { t: tc } = useTranslation();
  const updateUser = useUpdateAdminUser();
  const [email, setEmail] = useState('');
  const [submitted, setSubmitted] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<unknown>(null);
  const isSelf = user.id === selfId;
  const trimmed = email.trim();
  const unchanged = trimmed.toLowerCase() === user.email.toLowerCase();
  const fieldError = !submitted
    ? undefined
    : trimmed.length === 0
      ? t('users.action.change_email.required')
      : !isPlausibleEmail(trimmed)
        ? t('invitations.email_invalid')
        : unchanged
          ? t('users.action.change_email.same')
          : undefined;

  const submit = async (event: FormEvent<HTMLFormElement>): Promise<void> => {
    event.preventDefault();
    setSubmitted(true);
    if (!isPlausibleEmail(trimmed) || unchanged || busy) return;
    setBusy(true);
    onBusyChange(true);
    setError(null);
    try {
      const updated = await updateUser.mutateAsync({ userId: user.id, body: { email: trimmed } });
      notifySuccess(i18n.t('admin:users.action.change_email.success', { name: user.full_name, email: updated.email }));
      onDone(updated);
    } catch (caught) {
      setError(caught);
    } finally {
      setBusy(false);
      onBusyChange(false);
    }
  };

  return (
    <form
      noValidate
      onSubmit={(event) => void submit(event)}
      aria-label={t('users.action.change_email.title')}
      data-testid="user-action-modal"
      data-action="change_email"
    >
      <Stack gap="md">
        <Text size="sm" style={{ overflowWrap: 'anywhere' }}>
          {t('users.action.change_email.current', { email: user.email })}
        </Text>
        <TextInput
          type="email"
          label={t('users.action.change_email.label')}
          name="new-email"
          autoComplete="off"
          maxLength={EMAIL_MAX_LENGTH}
          value={email}
          onChange={(event) => {
            setEmail(event.currentTarget.value);
            if (error) setError(null);
          }}
          error={fieldError}
          data-autofocus
        />
        <Text size="sm">
          {isSelf
            ? t('users.action.change_email.self_message')
            : t('users.action.change_email.message', { name: user.full_name })}
        </Text>
        <ErrorAlert error={error} />
        <Group justify="flex-end" gap="sm">
          <Button variant="default" onClick={onCancel} disabled={busy}>
            {tc('actions.cancel')}
          </Button>
          <Button type="submit" loading={busy}>
            {t('users.action.change_email.confirm')}
          </Button>
        </Group>
      </Stack>
    </form>
  );
}

export interface UserActionModalProps {
  action: UserAction | null;
  selfId: string | undefined;
  onClose: () => void;
  onDone?: (updated: AdminUser, action: UserAction) => void;
}

/**
 * Confirmation dialog for user administration (role change, (de)activation, MFA reset,
 * session revocation, unlock) and the form of the e-mail change. Server errors such as `last_admin`,
 * `cannot_modify_self` or `email_in_use` are shown translated inside the dialog, which stays open.
 */
export function UserActionModal({ action, selfId, onClose, onDone }: UserActionModalProps) {
  const { t } = useTranslation('admin');
  const [busy, setBusy] = useState(false);
  const close = (): void => {
    if (!busy) onClose();
  };

  return (
    <Modal
      opened={action !== null}
      onClose={close}
      closeOnClickOutside={!busy}
      closeOnEscape={!busy}
      title={action ? t(`users.action.${action.type}.title`) : undefined}
    >
      {action && action.type === 'change_email' && (
        <ChangeEmailBody
          key={userActionKey(action)}
          user={action.user}
          selfId={selfId}
          onBusyChange={setBusy}
          onCancel={close}
          onDone={(updated) => {
            onDone?.(updated, action);
            onClose();
          }}
        />
      )}
      {action && action.type !== 'change_email' && (
        <ActionBody
          key={userActionKey(action)}
          action={action}
          selfId={selfId}
          onBusyChange={setBusy}
          onCancel={close}
          onDone={(updated, done) => {
            onDone?.(updated, done);
            onClose();
          }}
        />
      )}
    </Modal>
  );
}
