import { Stack } from '@mantine/core';
import { useTranslation } from 'react-i18next';
import { PageHeader } from '../components/PageHeader';
import { AiModelSettingsCard } from '../features/admin/AiModelSettingsCard';
import { BatchDraftingCard } from '../features/admin/BatchDraftingCard';
import { FirmSettingsCard } from '../features/admin/FirmSettingsCard';
import { HearingReminderSettingsCard } from '../features/admin/HearingReminderSettingsCard';
import { TaxonomyManager } from '../features/admin/TaxonomyManager';

/**
 * `/admin/settings`: firm name, MFA policy, AI budget, AI model and effort per feature, batch drafting, the
 * hearing reminder times (India profile only), and taxonomy management.
 */
export default function AdminSettingsPage() {
  const { t } = useTranslation('admin');
  return (
    <>
      <PageHeader title={t('settings.title')} description={t('settings.subtitle')} />
      <Stack gap="lg">
        <FirmSettingsCard />
        <AiModelSettingsCard />
        <BatchDraftingCard />
        <HearingReminderSettingsCard />
        <TaxonomyManager />
      </Stack>
    </>
  );
}
