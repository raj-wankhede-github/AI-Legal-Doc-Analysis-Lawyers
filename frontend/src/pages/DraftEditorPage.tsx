import { useTranslation } from 'react-i18next';
import { PageHeader } from '../components/PageHeader';

/** Placeholder route component; replaced by the feature implementation. */
export default function DraftEditorPage() {
  const { t } = useTranslation('drafts');
  return <PageHeader title={t('editor_title')} />;
}
