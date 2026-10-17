import { Stack } from '@mantine/core';
import { useTranslation } from 'react-i18next';
import { PageHeader } from '../components/PageHeader';
import { FirmSettingsCard } from '../features/admin/FirmSettingsCard';
import { TaxonomyManager } from '../features/admin/TaxonomyManager';

/** `/admin/settings`: firm name, MFA policy, AI budget and taxonomy management. */
export default function AdminSettingsPage() {
  const { t } = useTranslation('admin');
  return (
    <>
      <PageHeader title={t('settings.title')} description={t('settings.subtitle')} />
      <Stack gap="lg">
        <FirmSettingsCard />
        <TaxonomyManager />
      </Stack>
    </>
  );
}
