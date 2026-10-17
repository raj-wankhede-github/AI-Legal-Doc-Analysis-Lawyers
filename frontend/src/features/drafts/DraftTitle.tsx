import { ActionIcon, Group, TextInput, Title, Tooltip } from '@mantine/core';
import { IconCheck, IconPencil, IconX } from '@tabler/icons-react';
import { useState } from 'react';
import { useTranslation } from 'react-i18next';
import { MAX_DRAFT_TITLE, useUpdateDraft } from '../../api/drafts';
import { notifySuccess, useNotifyError } from '../../components';
import { cleanLine } from './draftUtils';

export interface DraftTitleProps {
  draftId: string;
  title: string;
  canEdit: boolean;
}

/** Draft title with inline editing (Enter saves, Escape cancels). */
export function DraftTitle({ draftId, title, canEdit }: DraftTitleProps) {
  const { t } = useTranslation('drafts');
  const notifyError = useNotifyError();
  const update = useUpdateDraft(draftId);
  const [editing, setEditing] = useState(false);
  const [value, setValue] = useState(title);
  const cleaned = cleanLine(value);
  const error = !cleaned
    ? t('title_field.required')
    : cleaned.length > MAX_DRAFT_TITLE
      ? t('title_field.too_long')
      : undefined;

  const start = (): void => {
    setValue(title);
    setEditing(true);
  };
  const cancel = (): void => {
    setEditing(false);
    update.reset();
  };
  const save = async (): Promise<void> => {
    if (error) return;
    if (cleaned === title) {
      setEditing(false);
      return;
    }
    try {
      await update.mutateAsync({ title: cleaned });
      setEditing(false);
      notifySuccess(t('title_field.saved'));
    } catch (caught) {
      notifyError(caught);
    }
  };

  if (!editing) {
    return (
      <Group gap="xs" wrap="nowrap" style={{ minWidth: 0 }}>
        <Title order={2} style={{ overflowWrap: 'anywhere' }}>
          {title}
        </Title>
        {canEdit && (
          <Tooltip label={t('title_field.edit')}>
            <ActionIcon variant="subtle" color="gray" onClick={start} aria-label={t('title_field.edit')}>
              <IconPencil size={18} />
            </ActionIcon>
          </Tooltip>
        )}
      </Group>
    );
  }

  return (
    <Group gap="xs" wrap="nowrap" align="flex-start" style={{ flex: 1, minWidth: 0 }}>
      <TextInput
        aria-label={t('title_field.label')}
        value={value}
        onChange={(event) => setValue(event.currentTarget.value)}
        onKeyDown={(event) => {
          if (event.key === 'Enter') {
            event.preventDefault();
            void save();
          } else if (event.key === 'Escape') {
            event.preventDefault();
            cancel();
          }
        }}
        error={error}
        maxLength={MAX_DRAFT_TITLE}
        size="md"
        style={{ flex: 1, minWidth: 0 }}
        autoFocus
      />
      <Tooltip label={t('title_field.save')}>
        <ActionIcon
          size="lg"
          variant="filled"
          onClick={() => void save()}
          loading={update.isPending}
          disabled={!!error}
          aria-label={t('title_field.save')}
        >
          <IconCheck size={18} />
        </ActionIcon>
      </Tooltip>
      <Tooltip label={t('title_field.cancel')}>
        <ActionIcon size="lg" variant="default" onClick={cancel} aria-label={t('title_field.cancel')}>
          <IconX size={18} />
        </ActionIcon>
      </Tooltip>
    </Group>
  );
}
