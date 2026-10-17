import { useTranslation } from 'react-i18next';
import { PageHeader } from '../components/PageHeader';

/** Placeholder route component; replaced by the feature implementation. */
export default function CasesPage() {
  const { t } = useTranslation('cases');
  return <PageHeader title={t('title')} description={t('subtitle')} />;
}
