import {
  Alert,
  Avatar,
  Badge,
  Button,
  Card,
  Group,
  NativeSelect,
  Select,
  Stack,
  Table,
  Text,
  Title,
  Tooltip,
} from '@mantine/core';
import { IconInfoCircle, IconLogout, IconTrash, IconUserPlus, IconUserShield } from '@tabler/icons-react';
import { useMemo, useState, type FormEvent } from 'react';
import { useTranslation } from 'react-i18next';
import { useNavigate } from 'react-router';
import { useDirectory } from '../../api/auth';
import {
  useAddCaseMember,
  useRemoveCaseMember,
  useUpdateCaseMember,
  type CaseDetail,
  type CaseMember,
} from '../../api/cases';
import type { CaseRole } from '../../api/types';
import { useAuth } from '../../auth/context';
import { ConfirmButton } from '../../components/ConfirmButton';
import { ErrorAlert } from '../../components/ErrorAlert';
import { notifySuccess } from '../../components/notify';
import { isCaseRole, ROLE_OPTIONS } from './caseUtils';

function useRoleOptions(): { value: CaseRole; label: string }[] {
  const { t } = useTranslation();
  return ROLE_OPTIONS.map((role) => ({ value: role, label: t(`case_roles.${role}`) }));
}

/** Lets a firm admin who is not a member add themselves (audited server-side). */
function AddMyselfCard({ caseId, userId }: { caseId: string; userId: string }) {
  const { t } = useTranslation('cases');
  const roleOptions = useRoleOptions();
  const addMember = useAddCaseMember(caseId);
  const [role, setRole] = useState<CaseRole>('viewer');

  const submit = (event: FormEvent<HTMLFormElement>): void => {
    event.preventDefault();
    addMember.mutate(
      { user_id: userId, role },
      { onSuccess: () => notifySuccess(t('non_member.added')) },
    );
  };

  return (
    <Alert
      color="orange"
      variant="light"
      icon={<IconUserShield size={20} />}
      title={t('non_member.title')}
      data-testid="add-myself"
    >
      <Stack gap="sm">
        <Text size="sm">{t('non_member.text')}</Text>
        <form onSubmit={submit} aria-label={t('non_member.add_me')}>
          <Group align="flex-end" gap="sm" wrap="wrap">
            <NativeSelect
              label={t('non_member.add_me_role')}
              value={role}
              onChange={(event) => {
                const value = event.currentTarget.value;
                if (isCaseRole(value)) setRole(value);
              }}
              data={roleOptions}
            />
            <Button type="submit" color="orange" loading={addMember.isPending} leftSection={<IconUserPlus size={16} />}>
              {t('non_member.add_me')}
            </Button>
          </Group>
        </form>
        <Text size="xs" c="dimmed">
          {t('non_member.add_me_hint')}
        </Text>
        <ErrorAlert error={addMember.error} />
      </Stack>
    </Alert>
  );
}

function AddMemberForm({ caseId, members }: { caseId: string; members: CaseMember[] }) {
  const { t } = useTranslation('cases');
  const roleOptions = useRoleOptions();
  const directory = useDirectory();
  const addMember = useAddCaseMember(caseId);
  const [userId, setUserId] = useState<string | null>(null);
  const [role, setRole] = useState<CaseRole>('editor');

  const options = useMemo(() => {
    const memberIds = new Set(members.map((member) => member.user.id));
    return (directory.data ?? [])
      .filter((user) => !memberIds.has(user.id))
      .map((user) => ({ value: user.id, label: `${user.full_name} (${user.email})` }));
  }, [directory.data, members]);

  const submit = (event: FormEvent<HTMLFormElement>): void => {
    event.preventDefault();
    if (!userId) return;
    const name = directory.data?.find((user) => user.id === userId)?.full_name ?? '';
    addMember.mutate(
      { user_id: userId, role },
      {
        onSuccess: () => {
          notifySuccess(t('members.added', { name }));
          setUserId(null);
          addMember.reset();
        },
      },
    );
  };

  return (
    <Card>
      <Stack gap="sm">
        <Title order={3} size="h4">
          {t('members.add_title')}
        </Title>
        <form onSubmit={submit} aria-label={t('members.add_title')}>
          <Group align="flex-end" gap="sm" wrap="wrap">
            <Select
              style={{ flex: '1 1 280px' }}
              label={t('members.user')}
              placeholder={t('members.user_placeholder')}
              data={options}
              value={userId}
              onChange={setUserId}
              searchable
              clearable
              nothingFoundMessage={t('members.no_users')}
              disabled={directory.isPending || addMember.isPending}
              comboboxProps={{ withinPortal: true }}
            />
            <NativeSelect
              label={t('members.role')}
              value={role}
              onChange={(event) => {
                const value = event.currentTarget.value;
                if (isCaseRole(value)) setRole(value);
              }}
              data={roleOptions}
              disabled={addMember.isPending}
            />
            <Button
              type="submit"
              disabled={!userId}
              loading={addMember.isPending}
              leftSection={<IconUserPlus size={16} />}
            >
              {t('members.add')}
            </Button>
          </Group>
        </form>
        {directory.isError && <ErrorAlert error={directory.error} title={t('members.directory_error')} />}
        <ErrorAlert error={addMember.error} />
        <Group gap={6} wrap="nowrap" align="flex-start">
          <IconInfoCircle size={16} color="var(--mantine-color-dimmed)" aria-hidden="true" style={{ flexShrink: 0, marginTop: 2 }} />
          <Text size="xs" c="dimmed">
            {t('members.roles_help')}
          </Text>
        </Group>
      </Stack>
    </Card>
  );
}

export interface MembersTabProps {
  caseData: CaseDetail;
}

/**
 * Case members: list, change role, remove (owners and firm admins), add member. The only owner of a case can be
 * neither demoted nor removed (the server answers `409 last_owner`), so their row offers only *Owner* and a
 * disabled *Remove*, with the hint to make another member owner first.
 */
export function MembersTab({ caseData }: MembersTabProps) {
  const { t } = useTranslation('cases');
  const roleOptions = useRoleOptions();
  const navigate = useNavigate();
  const { me, isAdmin } = useAuth();
  const updateMember = useUpdateCaseMember(caseData.id);
  const removeMember = useRemoveCaseMember(caseData.id);
  const [actionError, setActionError] = useState<unknown>(null);
  const isMember = caseData.my_role !== null;
  const canManage = caseData.my_role === 'owner' || isAdmin;
  const ownerCount = caseData.members.filter((member) => member.role === 'owner').length;
  const lastOwnerRoleOptions = roleOptions.map((option) => ({ ...option, disabled: option.value !== 'owner' }));

  const changeRole = (member: CaseMember, role: CaseRole): void => {
    if (role === member.role) return;
    setActionError(null);
    updateMember.mutate(
      { userId: member.user.id, role },
      {
        onSuccess: () => notifySuccess(t('members.role_updated', { name: member.user.full_name })),
        onError: (error) => setActionError(error),
      },
    );
  };

  const remove = async (member: CaseMember): Promise<void> => {
    setActionError(null);
    await removeMember.mutateAsync(member.user.id);
    const self = member.user.id === me?.id;
    notifySuccess(self ? t('members.left') : t('members.removed', { name: member.user.full_name }));
    // Someone who removed themselves (and is not a firm admin) can no longer open the case.
    if (self && !isAdmin) void navigate('/cases', { replace: true });
  };

  return (
    <Stack gap="lg">
      {!isMember && isAdmin && me && <AddMyselfCard caseId={caseData.id} userId={me.id} />}

      <Card>
        <Stack gap="md">
          <Group justify="space-between">
            <Title order={3} size="h4">
              {t('members.title')}
            </Title>
            <Badge variant="light" color="gray">
              {caseData.members.length}
            </Badge>
          </Group>
          {!canManage && (
            <Text size="sm" c="dimmed">
              {t('members.read_only')}
            </Text>
          )}
          <ErrorAlert error={actionError} />
          {caseData.members.length === 0 ? (
            <Text size="sm" c="dimmed">
              {t('members.empty')}
            </Text>
          ) : (
            <Table.ScrollContainer minWidth={560}>
              <Table aria-label={t('members.table_label')}>
                <Table.Thead>
                  <Table.Tr>
                    <Table.Th>{t('members.member')}</Table.Th>
                    <Table.Th>{t('members.role')}</Table.Th>
                    <Table.Th ta="right">{t('members.actions')}</Table.Th>
                  </Table.Tr>
                </Table.Thead>
                <Table.Tbody>
                  {caseData.members.map((member) => {
                    const isMe = member.user.id === me?.id;
                    const lastOwner = member.role === 'owner' && ownerCount === 1;
                    return (
                      <Table.Tr key={member.user.id} data-testid="member-row" data-user-id={member.user.id}>
                        <Table.Td>
                          <Group gap="sm" wrap="nowrap">
                            <Avatar name={member.user.full_name} color="initials" radius="xl" size="md" />
                            <Stack gap={0} style={{ minWidth: 0 }}>
                              <Group gap={6} wrap="nowrap">
                                <Text size="sm" fw={600} truncate="end">
                                  {member.user.full_name}
                                </Text>
                                {isMe && (
                                  <Badge size="xs" variant="light">
                                    {t('members.you')}
                                  </Badge>
                                )}
                              </Group>
                              <Text size="xs" c="dimmed" truncate="end">
                                {member.user.email}
                              </Text>
                            </Stack>
                          </Group>
                        </Table.Td>
                        <Table.Td>
                          {canManage ? (
                            <NativeSelect
                              aria-label={t('members.role_label', { name: member.user.full_name })}
                              value={member.role}
                              onChange={(event) => {
                                const value = event.currentTarget.value;
                                if (isCaseRole(value)) changeRole(member, value);
                              }}
                              data={lastOwner ? lastOwnerRoleOptions : roleOptions}
                              disabled={updateMember.isPending}
                              w={170}
                              description={lastOwner ? t('members.last_owner_hint') : undefined}
                              inputWrapperOrder={['label', 'input', 'description', 'error']}
                            />
                          ) : (
                            <Badge variant="light" color="navy">
                              {t(`common:case_roles.${member.role}`)}
                            </Badge>
                          )}
                        </Table.Td>
                        {canManage ? (
                          <Table.Td ta="right">
                            {/* A disabled button gets no pointer events: the wrapper carries the hint. */}
                            <Tooltip label={t('members.last_owner_hint')} disabled={!lastOwner}>
                              <span style={{ display: 'inline-block' }}>
                                <ConfirmButton
                                  danger
                                  variant="subtle"
                                  size="compact-sm"
                                  leftSection={<IconTrash size={14} aria-hidden="true" />}
                                  aria-label={t('members.remove_label', { name: member.user.full_name })}
                                  confirmTitle={t('members.remove')}
                                  confirmMessage={t('members.remove_confirm', { name: member.user.full_name })}
                                  confirmLabel={t('members.remove')}
                                  onConfirm={() => remove(member)}
                                  disabled={lastOwner}
                                >
                                  {t('members.remove')}
                                </ConfirmButton>
                              </span>
                            </Tooltip>
                          </Table.Td>
                        ) : (
                          <Table.Td ta="right">
                            {isMe && (
                              // Any member may leave a case; the API keeps the last owner in place.
                              <ConfirmButton
                                danger
                                variant="subtle"
                                size="compact-sm"
                                leftSection={<IconLogout size={14} aria-hidden="true" />}
                                confirmTitle={t('members.leave')}
                                confirmMessage={t('members.leave_confirm')}
                                confirmLabel={t('members.leave')}
                                onConfirm={() => remove(member)}
                              >
                                {t('members.leave')}
                              </ConfirmButton>
                            )}
                          </Table.Td>
                        )}
                      </Table.Tr>
                    );
                  })}
                </Table.Tbody>
              </Table>
            </Table.ScrollContainer>
          )}
        </Stack>
      </Card>

      {canManage && <AddMemberForm caseId={caseData.id} members={caseData.members} />}
    </Stack>
  );
}
