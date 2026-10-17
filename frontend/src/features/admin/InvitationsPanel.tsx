import {
  Alert,
  Button,
  Card,
  Group,
  NativeSelect,
  Skeleton,
  Stack,
  Table,
  Text,
  TextInput,
  Title,
} from '@mantine/core';
import { IconAlertTriangle, IconCheck, IconMailPlus, IconSend } from '@tabler/icons-react';
import { useState, type FormEvent } from 'react';
import { useTranslation } from 'react-i18next';
import {
  useAdminInvitations,
  useCreateInvitation,
  useRevokeInvitation,
  type AdminInvitation,
  type InvitationCreated,
} from '../../api/admin';
import type { FirmRole } from '../../api/types';
import { ConfirmButton } from '../../components/ConfirmButton';
import { CopyTextButton } from '../../components/CopyTextButton';
import { ErrorAlert } from '../../components/ErrorAlert';
import { notifySuccess } from '../../components/notify';
import { useFormatters } from '../../i18n/format';
import { FIRM_ROLE_OPTIONS, isFirmRole, isPlausibleEmail } from './adminUtils';

const EMAIL_MAX_LENGTH = 320;

/** The one-time link panel. The link exists only in the parent's state and disappears on "Done". */
function InviteLinkResult({ invitation, onDone }: { invitation: InvitationCreated; onDone: () => void }) {
  const { t } = useTranslation('admin');
  const format = useFormatters();
  return (
    <Alert
      color="orange"
      variant="light"
      icon={<IconAlertTriangle size={18} />}
      title={t('invitations.created_title', { email: invitation.email })}
      data-testid="invite-link-result"
    >
      <Stack gap="sm">
        <Text size="sm" fw={500}>
          {t('invitations.link_once_warning')}
        </Text>
        <Group gap="xs" wrap="nowrap" align="flex-end">
          <TextInput
            label={t('invitations.link_label')}
            value={invitation.invite_url}
            readOnly
            onFocus={(event) => event.currentTarget.select()}
            style={{ flex: 1, minWidth: 0 }}
            styles={{ input: { fontFamily: 'var(--mantine-font-family-monospace)' } }}
            data-testid="invite-link"
          />
          <CopyTextButton value={invitation.invite_url} label={t('invitations.copy_link')} />
        </Group>
        <Text size="xs" c="dimmed">
          {t('invitations.link_expires', { date: format.dateTime(invitation.expires_at) })}
        </Text>
        <Group>
          <Button size="xs" variant="light" leftSection={<IconCheck size={14} />} onClick={onDone}>
            {t('invitations.done')}
          </Button>
        </Group>
      </Stack>
    </Alert>
  );
}

function InviteForm({ onCreated }: { onCreated: (invitation: InvitationCreated) => void }) {
  const { t } = useTranslation('admin');
  const { t: tc } = useTranslation();
  const createInvitation = useCreateInvitation();
  const [email, setEmail] = useState('');
  const [role, setRole] = useState<FirmRole>('lawyer');
  const [submitted, setSubmitted] = useState(false);

  const trimmed = email.trim();
  const emailError = !submitted
    ? undefined
    : trimmed.length === 0
      ? t('invitations.email_required')
      : !isPlausibleEmail(trimmed)
        ? t('invitations.email_invalid')
        : undefined;

  const submit = async (event: FormEvent<HTMLFormElement>): Promise<void> => {
    event.preventDefault();
    setSubmitted(true);
    if (!isPlausibleEmail(trimmed) || createInvitation.isPending) return;
    try {
      const created = await createInvitation.mutateAsync({ email: trimmed, role });
      // Keep the token-bearing URL out of the mutation cache: the parent holds it until "Done".
      createInvitation.reset();
      setEmail('');
      setSubmitted(false);
      onCreated(created);
    } catch {
      // Translated through `createInvitation.error` (email_in_use, rate_limited, validation_error…).
    }
  };

  return (
    <form onSubmit={(event) => void submit(event)} noValidate aria-label={t('invitations.form_label')}>
      <Stack gap="sm">
        <Group align="flex-start" gap="sm" wrap="wrap">
          <TextInput
            style={{ flex: '1 1 280px' }}
            type="email"
            label={t('invitations.email')}
            placeholder={t('invitations.email_placeholder')}
            name="invite-email"
            autoComplete="off"
            maxLength={EMAIL_MAX_LENGTH}
            value={email}
            onChange={(event) => setEmail(event.currentTarget.value)}
            error={emailError}
          />
          <NativeSelect
            label={t('invitations.role')}
            value={role}
            onChange={(event) => {
              const value = event.currentTarget.value;
              if (isFirmRole(value)) setRole(value);
            }}
            data={FIRM_ROLE_OPTIONS.map((value) => ({ value, label: tc(`roles.${value}`) }))}
            w={180}
          />
          <Button type="submit" mt={25} loading={createInvitation.isPending} leftSection={<IconSend size={16} />}>
            {t('invitations.submit')}
          </Button>
        </Group>
        <ErrorAlert error={createInvitation.error} />
      </Stack>
    </form>
  );
}

function PendingInvitations() {
  const { t, i18n } = useTranslation('admin');
  const { t: tc } = useTranslation();
  const format = useFormatters();
  const invitations = useAdminInvitations();
  const revoke = useRevokeInvitation();

  const revokeOne = async (invitation: AdminInvitation): Promise<void> => {
    await revoke.mutateAsync(invitation.id);
    notifySuccess(i18n.t('admin:invitations.revoked'));
  };

  if (invitations.isPending) {
    return (
      <Stack gap="xs">
        <Skeleton height={18} />
        <Skeleton height={18} />
      </Stack>
    );
  }
  if (invitations.isError) {
    return (
      <ErrorAlert error={invitations.error} title={t('invitations.load_error')} onRetry={() => void invitations.refetch()} />
    );
  }
  if (invitations.data.length === 0) {
    return (
      <Text size="sm" c="dimmed" data-testid="invitations-empty">
        {t('invitations.pending_empty')}
      </Text>
    );
  }
  return (
    <Table.ScrollContainer minWidth={720}>
      <Table aria-label={t('invitations.table_label')}>
        <Table.Thead>
          <Table.Tr>
            <Table.Th>{t('invitations.columns.email')}</Table.Th>
            <Table.Th>{t('invitations.columns.role')}</Table.Th>
            <Table.Th>{t('invitations.columns.invited_by')}</Table.Th>
            <Table.Th>{t('invitations.columns.created')}</Table.Th>
            <Table.Th>{t('invitations.columns.expires')}</Table.Th>
            <Table.Th ta="right">{t('invitations.columns.actions')}</Table.Th>
          </Table.Tr>
        </Table.Thead>
        <Table.Tbody>
          {invitations.data.map((invitation) => (
            <Table.Tr key={invitation.id} data-testid="invitation-row">
              <Table.Td>
                <Text size="sm" style={{ overflowWrap: 'anywhere' }}>
                  {invitation.email}
                </Text>
              </Table.Td>
              <Table.Td>
                <Text size="sm">{tc(`roles.${invitation.role}`)}</Text>
              </Table.Td>
              <Table.Td>
                <Text size="sm">{invitation.invited_by?.full_name ?? t('invitations.unknown_inviter')}</Text>
              </Table.Td>
              <Table.Td>
                <Text size="sm">{format.dateTime(invitation.created_at)}</Text>
              </Table.Td>
              <Table.Td>
                <Text size="sm">{format.dateTime(invitation.expires_at)}</Text>
              </Table.Td>
              <Table.Td ta="right">
                <ConfirmButton
                  size="xs"
                  variant="subtle"
                  color="red"
                  danger
                  aria-label={t('invitations.revoke_label', { email: invitation.email })}
                  confirmTitle={t('invitations.revoke_title')}
                  confirmMessage={t('invitations.revoke_message', { email: invitation.email })}
                  confirmLabel={t('invitations.revoke')}
                  onConfirm={() => revokeOne(invitation)}
                >
                  {t('invitations.revoke')}
                </ConfirmButton>
              </Table.Td>
            </Table.Tr>
          ))}
        </Table.Tbody>
      </Table>
    </Table.ScrollContainer>
  );
}

/** Invite form, the one-time invitation link and the list of pending invitations. */
export function InvitationsPanel() {
  const { t } = useTranslation('admin');
  const [created, setCreated] = useState<InvitationCreated | null>(null);

  return (
    <Card data-testid="invitations-panel">
      <Stack gap="md">
        <Group gap="xs" wrap="nowrap">
          <IconMailPlus size={20} aria-hidden="true" />
          <Title order={3} size="h4">
            {t('invitations.title')}
          </Title>
        </Group>
        <Text size="sm" c="dimmed">
          {t('invitations.subtitle')}
        </Text>
        <InviteForm onCreated={setCreated} />
        {created && <InviteLinkResult invitation={created} onDone={() => setCreated(null)} />}
        <Title order={4} size="h5" mt="xs">
          {t('invitations.pending_title')}
        </Title>
        <PendingInvitations />
      </Stack>
    </Card>
  );
}
