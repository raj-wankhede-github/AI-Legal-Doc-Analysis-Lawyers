import { Button, Group, Modal, NativeSelect, Stack, Text } from '@mantine/core';
import { useState } from 'react';
import { useTranslation } from 'react-i18next';
import { useUpdateDraft, type DraftStatus, type DraftSummary } from '../../api/drafts';
import type { CaseRole } from '../../api/types';
import { caseRoleAtLeast } from '../../auth/context';
import { notifySuccess, StatusBadge, useNotifyError } from '../../components';
import { DRAFT_STATUSES } from './normalize';

export interface DraftStatusControlProps {
  draft: DraftSummary;
  role: CaseRole | null;
}

/**
 * Status select (draft → in review → final). Editors move between draft and in review; only a
 * case owner can finalise or reopen a final draft (the API enforces the same rules).
 */
export function DraftStatusControl({ draft, role }: DraftStatusControlProps) {
  const { t } = useTranslation('drafts');
  const notifyError = useNotifyError();
  const update = useUpdateDraft(draft.id);
  const [confirmFinal, setConfirmFinal] = useState(false);
  const isOwner = role === 'owner';
  const canEdit = caseRoleAtLeast(role, 'editor');
  const ready = draft.current_version_no > 0 && draft.generation_state !== 'running';

  if (!canEdit) return <StatusBadge status={draft.status} size="lg" />;

  const lockedFinal = draft.status === 'final' && !isOwner;
  const change = async (status: DraftStatus): Promise<void> => {
    try {
      await update.mutateAsync({ status });
      notifySuccess(t('status.changed', { status: t(`common:status.${status}`) }));
    } catch (error) {
      notifyError(error);
    }
  };

  const hint = lockedFinal || !isOwner ? t('status.owner_only') : !ready ? t('status.needs_version') : undefined;

  return (
    <>
      <NativeSelect
        label={t('status.label')}
        description={hint}
        value={draft.status}
        disabled={lockedFinal || update.isPending}
        onChange={(event) => {
          const next = event.currentTarget.value as DraftStatus;
          if (!DRAFT_STATUSES.includes(next) || next === draft.status) return;
          if (next === 'final') setConfirmFinal(true);
          else void change(next);
        }}
        data={DRAFT_STATUSES.map((status) => ({
          value: status,
          label: t(`common:status.${status}`),
          disabled:
            status !== draft.status &&
            ((status === 'final' && !isOwner) || (status !== 'draft' && !ready)),
        }))}
        w={{ base: '100%', xs: 220 }}
        data-testid="draft-status-select"
      />
      <Modal opened={confirmFinal} onClose={() => setConfirmFinal(false)} title={t('status.final_confirm_title')}>
        <Stack gap="md">
          <Text size="sm">{t('status.final_confirm_text')}</Text>
          <Group justify="flex-end" gap="sm">
            <Button variant="default" onClick={() => setConfirmFinal(false)}>
              {t('common:actions.cancel')}
            </Button>
            <Button
              color="teal"
              loading={update.isPending}
              onClick={async () => {
                await change('final');
                setConfirmFinal(false);
              }}
            >
              {t('status.final_confirm')}
            </Button>
          </Group>
        </Stack>
      </Modal>
    </>
  );
}
