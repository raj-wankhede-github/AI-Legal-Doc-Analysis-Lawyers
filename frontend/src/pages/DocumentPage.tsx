import { useTranslation } from 'react-i18next';
import { PageHeader } from '../components/PageHeader';

/** Placeholder route component; replaced by the feature implementation. */
export default function DocumentPage() {
  const { t } = useTranslation('documents');
  return <PageHeader title={t('document_title')} />;
}
