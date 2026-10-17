import { Button, Stack } from '@mantine/core';
import { IconArrowLeft } from '@tabler/icons-react';
import { useTranslation } from 'react-i18next';
import { Link, Navigate, useParams, useSearchParams } from 'react-router';
import { useCase } from '../api/cases';
import { useDraft } from '../api/drafts';
import { ErrorAlert, LoadingState, PageHeader } from '../components';
import { DraftEditor } from '../features/drafts/DraftEditor';
import { caseDraftsPath, draftEditorPath, parseVersionParam } from '../features/drafts/draftUtils';

/** `/cases/:caseId/drafts/:draftId`: the draft editor. */
export default function DraftEditorPage() {
  const { t } = useTranslation('drafts');
  const { caseId = '', draftId = '' } = useParams();
  const draftQuery = useDraft(draftId || undefined);
  const caseQuery = useCase(caseId || undefined);
  const [searchParams] = useSearchParams();
  const draft = draftQuery.data;

  if (!draft) {
    return (
      <>
        <PageHeader
          title={t('editor_title')}
          breadcrumbs={[
            { label: t('common:nav.cases'), to: '/cases' },
            ...(caseId ? [{ label: t('title'), to: caseDraftsPath(caseId) }] : []),
          ]}
        />
        {draftQuery.isError ? (
          <Stack gap="md" align="flex-start">
            <ErrorAlert error={draftQuery.error} onRetry={() => void draftQuery.refetch()} />
            {caseId && (
              <Button
                component={Link}
                to={caseDraftsPath(caseId)}
                variant="default"
                leftSection={<IconArrowLeft size={16} />}
              >
                {t('back_to_drafts')}
              </Button>
            )}
          </Stack>
        ) : (
          <LoadingState />
        )}
      </>
    );
  }

  // A link naming the wrong case is corrected to the draft's real case (keeps ?v=).
  if (draft.case_id && draft.case_id !== caseId) {
    const version = parseVersionParam(searchParams.get('v'));
    return <Navigate replace to={draftEditorPath(draft.case_id, draft.id, version)} />;
  }

  return (
    <DraftEditor
      key={draft.id}
      draft={draft}
      caseId={caseId}
      caseTitle={caseQuery.data?.title ?? null}
      role={caseQuery.data?.my_role ?? null}
    />
  );
}
