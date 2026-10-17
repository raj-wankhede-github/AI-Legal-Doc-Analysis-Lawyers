import { useTranslation } from 'react-i18next';
import { PageHeader } from '../components/PageHeader';

/** Placeholder route component; replaced by the feature implementation. */
export default function TemplateEditorPage() {
  const { t } = useTranslation('templates');
  return <PageHeader title={t('editor_title')} />;
}
