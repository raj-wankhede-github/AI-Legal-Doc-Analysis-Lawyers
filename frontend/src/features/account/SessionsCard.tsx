import { Badge, Card, Group, Skeleton, Stack, Table, Text, Title, Tooltip } from '@mantine/core';
import { IconDevices, IconLogout } from '@tabler/icons-react';
import { useQueryClient } from '@tanstack/react-query';
import { useTranslation } from 'react-i18next';
import { authApi, authKeys, useRevokeSession, useSessions } from '../../api/auth';
import { hasErrorCode } from '../../api/client';
import type { SessionInfo } from '../../api/types';
import { ConfirmButton } from '../../components/ConfirmButton';
import { ErrorAlert } from '../../components/ErrorAlert';
import { notifySuccess } from '../../components/notify';
import { useFormatters } from '../../i18n/format';
import { describeUserAgent, sortSessions } from './accountUtils';

function useDeviceLabel(): (session: SessionInfo) => string {
  const { t } = useTranslation('account');
  return (session) => {
    const { browser, os } = describeUserAgent(session.user_agent);
    if (browser && os) return t('sessions.device_format', { browser, os });
    return browser ?? os ?? t('sessions.unknown_device');
  };
}

/** The user's own active sessions (current one marked) with revoke. */
export function SessionsCard() {
  const { t, i18n } = useTranslation('account');
  const format = useFormatters();
  const queryClient = useQueryClient();
  const sessions = useSessions();
  const revoke = useRevokeSession();
  const deviceLabel = useDeviceLabel();

  const list = sortSessions(sessions.data ?? []);
  const others = list.filter((session) => !session.current);

  const revokeOne = async (session: SessionInfo): Promise<void> => {
    await revoke.mutateAsync(session.id);
    notifySuccess(i18n.t('account:sessions.revoked'));
  };

  const revokeOthers = async (): Promise<void> => {
    try {
      for (const session of others) {
        try {
          await authApi.revokeSession(session.id);
        } catch (error) {
          // A session that expired in the meantime is already gone.
          if (!hasErrorCode(error, 'not_found')) throw error;
        }
      }
      notifySuccess(i18n.t('account:sessions.revoked_others'));
    } finally {
      await queryClient.invalidateQueries({ queryKey: authKeys.sessions });
    }
  };

  return (
    <Card data-testid="sessions-card">
      <Stack gap="md">
        <Group justify="space-between" wrap="wrap" gap="sm">
          <Group gap="xs" wrap="nowrap">
            <IconDevices size={20} aria-hidden="true" />
            <Title order={3} size="h4">
              {t('sessions.title')}
            </Title>
          </Group>
          {others.length > 0 && (
            <ConfirmButton
              size="xs"
              variant="light"
              color="red"
              leftSection={<IconLogout size={14} />}
              confirmTitle={t('sessions.revoke_others')}
              confirmMessage={t('sessions.revoke_others_message', { count: others.length })}
              confirmLabel={t('sessions.revoke_others')}
              onConfirm={revokeOthers}
            >
              {t('sessions.revoke_others')}
            </ConfirmButton>
          )}
        </Group>
        <Text size="sm" c="dimmed">
          {t('sessions.subtitle')}
        </Text>
        {sessions.isPending ? (
          <Stack gap="xs">
            <Skeleton height={18} />
            <Skeleton height={18} />
          </Stack>
        ) : sessions.isError ? (
          <ErrorAlert error={sessions.error} title={t('sessions.load_error')} onRetry={() => void sessions.refetch()} />
        ) : (
          <Table.ScrollContainer minWidth={640}>
            <Table aria-label={t('sessions.table_label')}>
              <Table.Thead>
                <Table.Tr>
                  <Table.Th>{t('sessions.device')}</Table.Th>
                  <Table.Th>{t('sessions.ip')}</Table.Th>
                  <Table.Th>{t('sessions.created')}</Table.Th>
                  <Table.Th>{t('sessions.last_seen')}</Table.Th>
                  <Table.Th ta="right">{t('sessions.actions')}</Table.Th>
                </Table.Tr>
              </Table.Thead>
              <Table.Tbody>
                {list.map((session) => {
                  const device = deviceLabel(session);
                  return (
                    <Table.Tr key={session.id} data-testid="session-row" data-current={session.current}>
                      <Table.Td>
                        <Group gap="xs" wrap="nowrap">
                          <Tooltip label={session.user_agent ?? t('sessions.unknown_device')} disabled={!session.user_agent}>
                            <Text size="sm" fw={500}>
                              {device}
                            </Text>
                          </Tooltip>
                          {session.current && (
                            <Badge color="teal" variant="light" size="sm">
                              {t('sessions.current')}
                            </Badge>
                          )}
                        </Group>
                      </Table.Td>
                      <Table.Td>
                        <Text size="sm" ff="monospace">
                          {session.ip ?? '–'}
                        </Text>
                      </Table.Td>
                      <Table.Td>
                        <Text size="sm">{format.dateTime(session.created_at)}</Text>
                      </Table.Td>
                      <Table.Td>
                        <Text size="sm">{format.dateTime(session.last_seen_at)}</Text>
                      </Table.Td>
                      <Table.Td ta="right">
                        {!session.current && (
                          <ConfirmButton
                            size="xs"
                            variant="subtle"
                            color="red"
                            aria-label={t('sessions.revoke_label', { device })}
                            confirmTitle={t('sessions.revoke_title')}
                            confirmMessage={t('sessions.revoke_message', { device })}
                            confirmLabel={t('sessions.revoke')}
                            onConfirm={() => revokeOne(session)}
                          >
                            {t('sessions.revoke')}
                          </ConfirmButton>
                        )}
                      </Table.Td>
                    </Table.Tr>
                  );
                })}
              </Table.Tbody>
            </Table>
            {others.length === 0 && (
              <Text size="sm" c="dimmed" mt="xs">
                {t('sessions.empty')}
              </Text>
            )}
          </Table.ScrollContainer>
        )}
      </Stack>
    </Card>
  );
}
