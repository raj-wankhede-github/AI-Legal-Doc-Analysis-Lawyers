/**
 * Changing a document's content language (`PATCH /api/documents/{id}`): the document is processed
 * again with the new language (OCR models, page labels, search). The language never changes by
 * itself: a `language_mismatch` warning only offers the one-click "Re-run OCR as …" action, and
 * both actions ask for confirmation first. Editors and owners only (the API enforces it).
 */
import { Alert, Button, Group, Modal, NativeSelect, Stack, Text } from '@mantine/core';
import { IconLanguage, IconRefresh } from '@tabler/icons-react';
import { useState, type FormEvent } from 'react';
import { useTranslation } from 'react-i18next';
import { useFirm } from '../../api/auth';
import { ApiError } from '../../api/client';
import { useUpdateDocumentLanguage, type CaseDocument } from '../../api/documents';
import { isContentLanguage, type ContentLanguage } from '../../api/types';
import { ConfirmButton } from '../../components/ConfirmButton';
import { ErrorAlert } from '../../components/ErrorAlert';
import { notifySuccess, notifyWarning } from '../../components/notify';

type DocumentRef = Pick<CaseDocument, 'id' | 'case_id' | 'content_language'>;

/** 409 `conflict`: the document is being processed (a concurrent request or the worker). */
function isBusy(error: unknown): boolean {
  return error instanceof ApiError && error.status === 409;
}

function ChangeLanguageForm({ document, onDone }: { document: DocumentRef; onDone: () => void }) {
  const { t } = useTranslation('documents');
  const firm = useFirm();
  const mutation = useUpdateDocumentLanguage(document.case_id, document.id);
  const options = firm?.document_languages ?? [];
  const [language, setLanguage] = useState<ContentLanguage | null>(
    () => options.find((code) => code !== document.content_language) ?? null,
  );
  const unchanged = language === null || language === document.content_language;

  const submit = async (event: FormEvent<HTMLFormElement>): Promise<void> => {
    event.preventDefault();
    if (language === null || language === document.content_language || mutation.isPending) return;
    try {
      await mutation.mutateAsync(language);
      notifySuccess(t('change_language.done'));
      onDone();
    } catch {
      // Shown below (`mutation.error`); a 409 refreshed the document already.
    }
  };

  return (
    <form onSubmit={(event) => void submit(event)} noValidate aria-label={t('change_language.title')}>
      <Stack gap="md">
        <Text size="sm">{t('change_language.text')}</Text>
        <NativeSelect
          label={t('change_language.label')}
          data={options.map((code) => ({
            value: code,
            label: t(`common:content_languages.${code}`),
            disabled: code === document.content_language,
          }))}
          value={language ?? ''}
          onChange={(event) => {
            const next = event.currentTarget.value;
            if (isContentLanguage(next)) setLanguage(next);
          }}
          disabled={mutation.isPending}
          data-autofocus
        />
        {isBusy(mutation.error) ? (
          <Alert color="orange" variant="light" data-testid="change-language-busy">
            {t('change_language.busy')}
          </Alert>
        ) : (
          <ErrorAlert error={mutation.error} />
        )}
        <Group justify="flex-end" gap="sm">
          <Button variant="default" onClick={onDone} disabled={mutation.isPending}>
            {t('common:actions.cancel')}
          </Button>
          <Button type="submit" loading={mutation.isPending} disabled={unchanged} leftSection={<IconRefresh size={16} />}>
            {t('change_language.submit')}
          </Button>
        </Group>
      </Stack>
    </form>
  );
}

/**
 * "Change language…" button with its dialog (pick a document language, then process again).
 * `available={false}` (the document is being processed) hides the button but keeps an open dialog
 * open: a 409 that reveals the processing (another tab or user started it) refreshes the document,
 * and the dialog must stay to say so instead of disappearing with the button.
 */
export function ChangeLanguageButton({ document, available = true }: { document: DocumentRef; available?: boolean }) {
  const { t } = useTranslation('documents');
  const [opened, setOpened] = useState(false);
  return (
    <>
      {available && (
        <Button
          variant="default"
          size="xs"
          leftSection={<IconLanguage size={14} aria-hidden="true" />}
          onClick={() => setOpened(true)}
        >
          {t('change_language.action')}
        </Button>
      )}
      <Modal opened={opened} onClose={() => setOpened(false)} title={t('change_language.title')}>
        {/* Mounted only while open: every opening starts from the document's current language. */}
        {opened && <ChangeLanguageForm document={document} onDone={() => setOpened(false)} />}
      </Modal>
    </>
  );
}

/** One-click "Re-run OCR as {language}" for the language detected in a mismatching document. */
export function RerunAsButton({ document, language }: { document: DocumentRef; language: ContentLanguage }) {
  const { t } = useTranslation('documents');
  const mutation = useUpdateDocumentLanguage(document.case_id, document.id);
  const name = t(`common:content_languages.${language}`);
  return (
    <ConfirmButton
      variant="light"
      color="orange"
      size="xs"
      leftSection={<IconRefresh size={14} aria-hidden="true" />}
      confirmTitle={t('change_language.title')}
      confirmMessage={t('change_language.text')}
      confirmLabel={t('change_language.submit')}
      onConfirm={async () => {
        try {
          await mutation.mutateAsync(language);
          notifySuccess(t('change_language.done'));
        } catch (error) {
          // Already being processed (for example after a double click): the document was refreshed.
          if (isBusy(error)) notifyWarning(t('change_language.busy'));
          else throw error;
        }
      }}
      data-testid="rerun-as"
    >
      {t('change_language.rerun_as', { language: name })}
    </ConfirmButton>
  );
}
