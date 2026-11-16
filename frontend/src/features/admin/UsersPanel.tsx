import { ActionIcon, Badge, Card, Group, Menu, NativeSelect, Skeleton, Stack, Table, Text, Title, Tooltip } from '@mantine/core';
import {
  IconDots,
  IconLock,
  IconLockOpen,
  IconLogout,
  IconMail,
  IconShieldCheck,
  IconShieldOff,
  IconUserCheck,
  IconUserOff,
  IconUsers,
} from '@tabler/icons-react';
import { useState } from 'react';
import { useTranslation } from 'react-i18next';
import { useNavigate } from 'react-router';
import { useAdminUsers, type AdminUser } from '../../api/admin';
import { useAuth } from '../../auth/context';
import { ErrorAlert } from '../../components/ErrorAlert';
import { useFormatters } from '../../i18n/format';
import { FIRM_ROLE_OPTIONS, isFirmRole, isLocked } from './adminUtils';
import { UserActionModal } from './UserActionModal';
import type { UserAction } from './userActions';

interface UserRowProps {
  user: AdminUser;
  isSelf: boolean;
  onAction: (action: UserAction) => void;
}

function UserRow({ user, isSelf, onAction }: UserRowProps) {
  const { t } = useTranslation('admin');
  const { t: tc } = useTranslation();
  const format = useFormatters();
  const locked = isLocked(user);

  return (
    <Table.Tr data-testid="user-row" data-user-id={user.id} data-active={user.is_active}>
      <Table.Td>
        <Group gap={6} wrap="wrap">
          <Text size="sm" fw={600} c={user.is_active ? undefined : 'dimmed'}>
            {user.full_name}
          </Text>
          {isSelf && (
            <Badge size="xs" color="navy" variant="light">
              {t('users.you')}
            </Badge>
          )}
          {locked && user.locked_until && (
            <Tooltip label={t('users.locked_until', { date: format.dateTime(user.locked_until) })}>
              <Badge size="xs" color="red" variant="light" leftSection={<IconLock size={10} />}>
                {t('users.locked')}
              </Badge>
            </Tooltip>
          )}
        </Group>
      </Table.Td>
      <Table.Td>
        <Text size="sm" style={{ whiteSpace: 'nowrap' }}>
          {user.email}
        </Text>
      </Table.Td>
      <Table.Td>
        <NativeSelect
          size="xs"
          aria-label={t('users.role_select_label', { name: user.full_name })}
          value={user.role}
          data={FIRM_ROLE_OPTIONS.map((role) => ({ value: role, label: tc(`roles.${role}`) }))}
          onChange={(event) => {
            const role = event.currentTarget.value;
            if (isFirmRole(role) && role !== user.role) onAction({ type: 'role', user, role });
          }}
          w={160}
        />
      </Table.Td>
      <Table.Td>
        <Badge color={user.is_active ? 'teal' : 'gray'} variant="light">
          {user.is_active ? t('users.active') : t('users.inactive')}
        </Badge>
      </Table.Td>
      <Table.Td>
        {user.mfa_enabled ? (
          <Badge color="teal" variant="light" leftSection={<IconShieldCheck size={12} />}>
            {t('users.mfa_on')}
          </Badge>
        ) : (
          <Badge color="orange" variant="light" leftSection={<IconShieldOff size={12} />}>
            {t('users.mfa_off')}
          </Badge>
        )}
      </Table.Td>
      <Table.Td>
        <Tooltip label={t('users.sessions_count', { count: user.active_sessions })}>
          <Text size="sm" c={user.last_login_at ? undefined : 'dimmed'}>
            {user.last_login_at ? format.dateTime(user.last_login_at) : t('users.never_logged_in')}
          </Text>
        </Tooltip>
      </Table.Td>
      <Table.Td ta="right">
        <Menu position="bottom-end" withinPortal shadow="md" width={280}>
          <Menu.Target>
            <ActionIcon variant="subtle" color="gray" aria-label={t('users.actions_menu', { name: user.full_name })}>
              <IconDots size={18} />
            </ActionIcon>
          </Menu.Target>
          <Menu.Dropdown>
            {locked && (
              <Menu.Item leftSection={<IconLockOpen size={16} />} onClick={() => onAction({ type: 'unlock', user })}>
                {t('users.action.unlock.menu')}
              </Menu.Item>
            )}
            <Menu.Item leftSection={<IconMail size={16} />} onClick={() => onAction({ type: 'change_email', user })}>
              {t('users.action.change_email.menu')}
            </Menu.Item>
            <Menu.Item
              leftSection={<IconLogout size={16} />}
              onClick={() => onAction({ type: 'revoke_sessions', user })}
              disabled={user.active_sessions === 0 || (isSelf && user.active_sessions <= 1)}
            >
              {t('users.action.revoke_sessions.menu')}
            </Menu.Item>
            {user.mfa_enabled && !isSelf && (
              <Menu.Item
                leftSection={<IconShieldOff size={16} />}
                color="orange"
                onClick={() => onAction({ type: 'reset_mfa', user })}
              >
                {t('users.action.reset_mfa.menu')}
              </Menu.Item>
            )}
            {user.is_active
              ? !isSelf && (
                  <Menu.Item
                    leftSection={<IconUserOff size={16} />}
                    color="red"
                    onClick={() => onAction({ type: 'deactivate', user })}
                  >
                    {t('users.action.deactivate.menu')}
                  </Menu.Item>
                )
              : (
                  <Menu.Item leftSection={<IconUserCheck size={16} />} onClick={() => onAction({ type: 'activate', user })}>
                    {t('users.action.activate.menu')}
                  </Menu.Item>
                )}
          </Menu.Dropdown>
        </Menu>
      </Table.Td>
    </Table.Tr>
  );
}

/** Firm users table with role change, e-mail change, (de)activation, MFA reset, session revocation and unlock. */
export function UsersPanel() {
  const { t } = useTranslation('admin');
  const { me } = useAuth();
  const navigate = useNavigate();
  const users = useAdminUsers();
  const [action, setAction] = useState<UserAction | null>(null);

  const handleDone = (updated: AdminUser, done: UserAction): void => {
    // A self-demoted admin can no longer use the administration area.
    if (done.type === 'role' && updated.id === me?.id && updated.role !== 'admin') {
      void navigate('/', { replace: true });
    }
  };

  return (
    <Card data-testid="users-panel">
      <Stack gap="md">
        <Group justify="space-between" wrap="wrap">
          <Group gap="xs" wrap="nowrap">
            <IconUsers size={20} aria-hidden="true" />
            <Title order={3} size="h4">
              {t('users.list_title')}
            </Title>
          </Group>
          {users.data && (
            <Badge variant="light" color="gray">
              {users.data.length}
            </Badge>
          )}
        </Group>
        {users.isPending ? (
          <Stack gap="xs">
            <Skeleton height={20} />
            <Skeleton height={20} />
            <Skeleton height={20} />
          </Stack>
        ) : users.isError ? (
          <ErrorAlert error={users.error} title={t('users.load_error')} onRetry={() => void users.refetch()} />
        ) : users.data.length === 0 ? (
          <Text size="sm" c="dimmed">
            {t('users.empty')}
          </Text>
        ) : (
          <Table.ScrollContainer minWidth={920}>
            <Table aria-label={t('users.table_label')}>
              <Table.Thead>
                <Table.Tr>
                  <Table.Th>{t('users.columns.name')}</Table.Th>
                  <Table.Th>{t('users.columns.email')}</Table.Th>
                  <Table.Th>{t('users.columns.role')}</Table.Th>
                  <Table.Th>{t('users.columns.status')}</Table.Th>
                  <Table.Th>{t('users.columns.mfa')}</Table.Th>
                  <Table.Th>{t('users.columns.last_login')}</Table.Th>
                  <Table.Th ta="right">{t('users.columns.actions')}</Table.Th>
                </Table.Tr>
              </Table.Thead>
              <Table.Tbody>
                {users.data.map((user) => (
                  <UserRow key={user.id} user={user} isSelf={user.id === me?.id} onAction={setAction} />
                ))}
              </Table.Tbody>
            </Table>
          </Table.ScrollContainer>
        )}
        <Text size="xs" c="dimmed">
          {t('users.roles_help')}
        </Text>
      </Stack>
      <UserActionModal action={action} selfId={me?.id} onClose={() => setAction(null)} onDone={handleDone} />
    </Card>
  );
}
