import { Stack } from '@mantine/core';
import { useTranslation } from 'react-i18next';
import { PageHeader } from '../components/PageHeader';
import { InvitationsPanel } from '../features/admin/InvitationsPanel';
import { UsersPanel } from '../features/admin/UsersPanel';

/** `/admin/users`: firm users (roles, activation, MFA reset, sessions) and invitations. */
export default function AdminUsersPage() {
  const { t } = useTranslation('admin');
  return (
    <>
      <PageHeader title={t('users.title')} description={t('users.subtitle')} />
      <Stack gap="lg">
        <UsersPanel />
        <InvitationsPanel />
      </Stack>
    </>
  );
}
