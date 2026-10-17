import { useTranslation } from 'react-i18next';
import { PageHeader } from '../components/PageHeader';

/** Placeholder route component; replaced by the feature implementation. */
export default function AdminUsagePage() {
  const { t } = useTranslation('admin');
  return <PageHeader title={t('usage.title')} description={t('usage.subtitle')} />;
}
