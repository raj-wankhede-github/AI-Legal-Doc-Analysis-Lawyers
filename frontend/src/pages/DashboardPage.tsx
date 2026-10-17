import { useTranslation } from 'react-i18next';
import { useAuth } from '../auth/context';
import { PageHeader } from '../components/PageHeader';

/** Placeholder route component; replaced by the feature implementation. */
export default function DashboardPage() {
  const { t } = useTranslation();
  const { me } = useAuth();
  return <PageHeader title={t('dashboard.title')} description={me ? t('dashboard.welcome', { name: me.full_name }) : undefined} />;
}
