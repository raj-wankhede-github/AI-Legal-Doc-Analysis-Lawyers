import { Badge, Button, ScrollArea, Tabs } from '@mantine/core';
import {
  IconFileText,
  IconFolderOpen,
  IconLayoutDashboard,
  IconMessageQuestion,
  IconReportAnalytics,
  IconUsers,
  type Icon,
} from '@tabler/icons-react';
import type { ReactNode } from 'react';
import { useTranslation } from 'react-i18next';
import { Link, Navigate, useNavigate, useParams } from 'react-router';
import { useCase, type CaseDetail } from '../api/cases';
import { isApiError } from '../api/client';
import { EmptyState } from '../components/EmptyState';
import { ErrorAlert } from '../components/ErrorAlert';
import { LoadingState } from '../components/LoadingState';
import { PageHeader } from '../components/PageHeader';
import { AnalysisTab } from '../features/analysis/AnalysisTab';
import { CaseHeader } from '../features/cases/CaseHeader';
import { CASE_TAB_KEYS, casePath, isCaseTab, MEMBER_ONLY_TABS, type CaseTab } from '../features/cases/caseUtils';
import { MembersTab } from '../features/cases/MembersTab';
import { MemberOnlyPanel } from '../features/cases/NonMemberNotice';
import { OverviewTab } from '../features/cases/OverviewTab';
import { DocumentsTab } from '../features/documents/DocumentsTab';
import { DraftsTab } from '../features/drafts/DraftsTab';
import { QATab } from '../features/qa/QATab';

const TAB_ICONS: Record<CaseTab, Icon> = {
  overview: IconLayoutDashboard,
  documents: IconFolderOpen,
  analysis: IconReportAnalytics,
  qa: IconMessageQuestion,
  drafts: IconFileText,
  members: IconUsers,
};

function tabCount(tab: CaseTab, caseData: CaseDetail | undefined): number | null {
  if (!caseData || caseData.my_role === null) return tab === 'members' && caseData ? caseData.members.length : null;
  switch (tab) {
    case 'documents':
      return caseData.counts.documents;
    case 'qa':
      return caseData.counts.questions;
    case 'drafts':
      return caseData.counts.drafts;
    case 'members':
      return caseData.members.length;
    default:
      return null;
  }
}

function TabContent({ tab, caseData }: { tab: CaseTab; caseData: CaseDetail }) {
  const myRole = caseData.my_role;
  if (MEMBER_ONLY_TABS.has(tab) && myRole === null) return <MemberOnlyPanel caseId={caseData.id} />;
  switch (tab) {
    case 'overview':
      return <OverviewTab caseData={caseData} />;
    case 'documents':
      return (
        <DocumentsTab
          key={caseData.id}
          caseId={caseData.id}
          myRole={myRole}
          caseLanguage={caseData.content_language}
        />
      );
    case 'analysis':
      return <AnalysisTab key={caseData.id} caseId={caseData.id} myRole={myRole} />;
    case 'qa':
      return <QATab key={caseData.id} caseId={caseData.id} myRole={myRole} />;
    case 'drafts':
      return <DraftsTab key={caseData.id} caseId={caseData.id} myRole={myRole} />;
    case 'members':
      return <MembersTab caseData={caseData} />;
  }
}

function CaseView({ caseId, activeTab }: { caseId: string; activeTab: CaseTab }) {
  const { t } = useTranslation('cases');
  const navigate = useNavigate();
  const caseQuery = useCase(caseId);
  const caseData = caseQuery.data;

  if (caseQuery.isError && isApiError(caseQuery.error) && caseQuery.error.status === 404) {
    return (
      <>
        <PageHeader title={t('detail_title')} breadcrumbs={[{ label: t('title'), to: '/cases' }]} />
        <EmptyState
          title={t('detail.not_found_title')}
          description={t('detail.not_found_text')}
          action={
            <Button component={Link} to="/cases" variant="light">
              {t('detail.back_to_list')}
            </Button>
          }
        />
      </>
    );
  }

  let panel: ReactNode;
  if (caseData) panel = <TabContent tab={activeTab} caseData={caseData} />;
  else if (caseQuery.isError) panel = <ErrorAlert error={caseQuery.error} onRetry={() => void caseQuery.refetch()} />;
  else panel = <LoadingState />;

  return (
    <>
      {caseData ? (
        <CaseHeader caseData={caseData} />
      ) : (
        <PageHeader title={t('detail_title')} breadcrumbs={[{ label: t('title'), to: '/cases' }]} />
      )}
      <Tabs
        value={activeTab}
        onChange={(value) => {
          if (isCaseTab(value) && value !== activeTab) void navigate(casePath(caseId, value));
        }}
        keepMounted={false}
        variant="outline"
        radius="md"
      >
        <ScrollArea type="never" offsetScrollbars={false} mb="lg">
          <Tabs.List aria-label={t('detail.tabs_label')} style={{ flexWrap: 'nowrap' }}>
            {CASE_TAB_KEYS.map((tab) => {
              const TabIcon = TAB_ICONS[tab];
              const count = tabCount(tab, caseData);
              return (
                <Tabs.Tab
                  key={tab}
                  value={tab}
                  leftSection={<TabIcon size={16} aria-hidden="true" />}
                  rightSection={
                    count !== null && count > 0 ? (
                      <Badge size="xs" variant="light" color="gray" circle={count < 10}>
                        {count}
                      </Badge>
                    ) : undefined
                  }
                  style={{ whiteSpace: 'nowrap' }}
                >
                  {t(`tabs.${tab}`)}
                </Tabs.Tab>
              );
            })}
          </Tabs.List>
        </ScrollArea>
        {CASE_TAB_KEYS.map((tab) => (
          <Tabs.Panel key={tab} value={tab}>
            {tab === activeTab ? panel : null}
          </Tabs.Panel>
        ))}
      </Tabs>
    </>
  );
}

/** `/cases/:caseId/:tab?` — case header and tabs bound to the URL. */
export default function CaseDetailPage() {
  const { caseId = '', tab } = useParams();
  if (tab !== undefined && !isCaseTab(tab)) {
    return <Navigate to={casePath(caseId)} replace />;
  }
  if (tab === 'overview') {
    // `/cases/:id` is the canonical overview URL.
    return <Navigate to={casePath(caseId)} replace />;
  }
  return <CaseView key={caseId} caseId={caseId} activeTab={tab ?? 'overview'} />;
}
