import { useTranslation } from 'react-i18next';
import { PageHeader } from '../components/PageHeader';

/** Placeholder route component; replaced by the feature implementation. */
export default function AdminSettingsPage() {
  const { t } = useTranslation('admin');
  return <PageHeader title={t('settings.title')} description={t('settings.subtitle')} />;
}
