import { Button, Stack } from '@mantine/core';
import { IconAlertCircle, IconArrowLeft } from '@tabler/icons-react';
import { useTranslation } from 'react-i18next';
import { Link, Navigate, useParams, useSearchParams } from 'react-router';
import { useCase } from '../api/cases';
import { isApiError } from '../api/client';
import { useDraft } from '../api/drafts';
import { EmptyState, ErrorAlert, LoadingState, PageHeader } from '../components';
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
    // A deleted draft or one the user cannot access: a not-found page with only a way back (a retry
    // could never succeed), like a case that is not found.
    const notFound = draftQuery.isError && isApiError(draftQuery.error) && draftQuery.error.status === 404;
    // When the case in the link is not accessible either (another firm's draft), its drafts page would
    // only be a second not-found page: the way back leads to the case list instead.
    const caseGone = !caseId || (caseQuery.isError && isApiError(caseQuery.error) && caseQuery.error.status === 404);
    const back = (
      <Button
        component={Link}
        to={caseGone ? '/cases' : caseDraftsPath(caseId)}
        variant={notFound ? 'light' : 'default'}
        leftSection={<IconArrowLeft size={16} />}
      >
        {caseGone ? t('cases:detail.back_to_list') : t('back_to_drafts')}
      </Button>
    );
    return (
      <>
        <PageHeader
          title={notFound ? t('not_found_title') : t('editor_title')}
          breadcrumbs={[
            { label: t('common:nav.cases'), to: '/cases' },
            ...(caseGone ? [] : [{ label: t('title'), to: caseDraftsPath(caseId) }]),
          ]}
        />
        {notFound ? (
          <EmptyState icon={<IconAlertCircle size={28} stroke={1.5} />} title={t('not_found_text')} action={back} />
        ) : draftQuery.isError ? (
          <Stack gap="md" align="flex-start">
            <ErrorAlert error={draftQuery.error} onRetry={() => void draftQuery.refetch()} />
            {back}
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
