import { useTranslation } from 'react-i18next';
import { Navigate, useParams } from 'react-router';
import { PageHeader } from '../components/PageHeader';

const CASE_TABS = ['overview', 'documents', 'analysis', 'qa', 'drafts', 'members'] as const;
type CaseTab = (typeof CASE_TABS)[number];

function isCaseTab(value: string): value is CaseTab {
  return (CASE_TABS as readonly string[]).includes(value);
}

/** Placeholder route component (`/cases/:caseId/:tab?`); replaced by the feature implementation. */
export default function CaseDetailPage() {
  const { t } = useTranslation('cases');
  const { caseId = '', tab } = useParams();
  if (tab !== undefined && !isCaseTab(tab)) {
    return <Navigate to={`/cases/${encodeURIComponent(caseId)}`} replace />;
  }
  const activeTab: CaseTab = tab ?? 'overview';
  return <PageHeader title={t('detail_title')} description={t(`tabs.${activeTab}`)} />;
}
