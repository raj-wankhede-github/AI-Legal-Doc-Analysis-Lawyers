import { Alert } from '@mantine/core';
import { IconShieldLock } from '@tabler/icons-react';
import { useTranslation } from 'react-i18next';
import { useAuth } from '../auth/context';
import { PageHeader } from '../components/PageHeader';

/** Placeholder route component; replaced by the feature implementation. */
export default function AccountSecurityPage() {
  const { t } = useTranslation('account');
  const { me } = useAuth();
  return (
    <>
      <PageHeader title={t('security.title')} description={t('security.subtitle')} />
      {me?.mfa_enrollment_required && (
        <Alert color="orange" icon={<IconShieldLock size={18} />}>
          {t('enrollment_required')}
        </Alert>
      )}
    </>
  );
}
