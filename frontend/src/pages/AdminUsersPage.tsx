import { useTranslation } from 'react-i18next';
import { PageHeader } from '../components/PageHeader';

/** Placeholder route component; replaced by the feature implementation. */
export default function AdminUsersPage() {
  const { t } = useTranslation('admin');
  return <PageHeader title={t('users.title')} description={t('users.subtitle')} />;
}
