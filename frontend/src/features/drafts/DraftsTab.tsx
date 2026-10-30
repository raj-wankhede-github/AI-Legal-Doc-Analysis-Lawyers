import { Alert, Button, Group, Loader, Stack, Text, Title } from '@mantine/core';
import { IconEye, IconFileText, IconPlus } from '@tabler/icons-react';
import { useState } from 'react';
import { useTranslation } from 'react-i18next';
import { useCase } from '../../api/cases';
import { isGenerating, useCaseDrafts } from '../../api/drafts';
import type { CaseRole } from '../../api/types';
import { caseRoleAtLeast } from '../../auth/context';
import { EmptyState, LoadingState } from '../../components';
import { AiPausedNotice } from '../../components/AiPaused';
import { DraftErrorAlert } from './DraftErrorAlert';
import { DraftList } from './DraftList';
import { NewDraftModal } from './NewDraftModal';

export interface DraftsTabProps {
  caseId: string;
  myRole: CaseRole | null;
}

/** Case "Tervezetek" tab: draft list with live generation progress and the new-draft dialog. */
export function DraftsTab({ caseId, myRole }: DraftsTabProps) {
  const { t } = useTranslation('drafts');
  const canCreate = caseRoleAtLeast(myRole, 'editor');
  const [modalOpened, setModalOpened] = useState(false);
  const draftsQuery = useCaseDrafts(caseId);
  // Already cached by the case page; used to pre-fill the template filters.
  const caseQuery = useCase(caseId);
  const drafts = draftsQuery.data ?? [];
  const polling = drafts.some((draft) => isGenerating(draft));

  const newDraftButton = canCreate ? (
    <Button leftSection={<IconPlus size={16} />} onClick={() => setModalOpened(true)}>
      {t('new_draft')}
    </Button>
  ) : null;

  return (
    <Stack gap="md" data-testid="drafts-tab">
      <Group justify="space-between" align="flex-start" wrap="wrap" gap="sm">
        <Stack gap={2} style={{ flex: '1 1 320px' }}>
          <Title order={3}>{t('title')}</Title>
          <Text size="sm" c="dimmed">
            {t('subtitle')}
          </Text>
        </Stack>
        {newDraftButton}
      </Group>

      {canCreate ? (
        <AiPausedNotice />
      ) : (
        <Alert role="note" color="gray" variant="light" icon={<IconEye size={18} />} data-testid="drafts-read-only">
          {t('read_only')}
        </Alert>
      )}

      {polling && (
        <Group gap="xs" data-testid="drafts-polling" aria-live="polite">
          <Loader size="xs" type="oval" aria-hidden="true" />
          <Text size="sm" c="dimmed">
            {t('polling')}
          </Text>
        </Group>
      )}

      {draftsQuery.isPending ? (
        <LoadingState />
      ) : draftsQuery.isError ? (
        <DraftErrorAlert error={draftsQuery.error} onRetry={() => void draftsQuery.refetch()} />
      ) : drafts.length === 0 ? (
        <EmptyState
          icon={<IconFileText size={28} stroke={1.5} />}
          title={t('empty')}
          description={canCreate ? t('empty_hint_editor') : t('empty_hint_viewer')}
          action={newDraftButton}
        />
      ) : (
        <DraftList caseId={caseId} drafts={drafts} />
      )}

      {canCreate && (
        <NewDraftModal
          caseId={caseId}
          opened={modalOpened}
          onClose={() => setModalOpened(false)}
          caseType={caseQuery.data?.case_type ?? null}
          proceduralStage={caseQuery.data?.procedural_stage ?? null}
        />
      )}
    </Stack>
  );
}
