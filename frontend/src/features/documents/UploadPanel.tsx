import { ActionIcon, Button, Group, NativeSelect, Paper, Progress, Stack, Text, ThemeIcon, Tooltip } from '@mantine/core';
import { Dropzone, type FileRejection } from '@mantine/dropzone';
import { useWindowEvent } from '@mantine/hooks';
import {
  IconAlertCircle,
  IconAlertTriangle,
  IconCircleCheck,
  IconCloudUpload,
  IconFileTypePdf,
  IconFileTypeDocx,
  IconFileUpload,
  IconInfoCircle,
  IconUpload,
  IconX,
} from '@tabler/icons-react';
import { useState } from 'react';
import { useTranslation } from 'react-i18next';
import { useFirm, useMeta } from '../../api/auth';
import { isContentLanguage, type ContentLanguage } from '../../api/types';
import { useFormatters } from '../../i18n/format';
import { defaultUploadLanguage, fileExtension, UPLOAD_ACCEPT, uploadLanguageHints } from './documentUtils';
import { useUploadQueue, type UploadItem } from './useUploadQueue';

export interface UploadPanelProps {
  caseId: string;
  maxMb: number;
  /** The case language: preselected when the firm's profile allows it for documents. */
  defaultLanguage?: string | null;
}

/**
 * Document language of the next uploads (OCR models, search and page labels): one of the firm
 * profile's document languages, chosen explicitly (there is no automatic detection; a mismatch is
 * flagged after processing). Hints say when scans in the language cannot be read here.
 */
function UploadLanguageField({
  value,
  options,
  onChange,
}: {
  value: ContentLanguage | null;
  options: readonly ContentLanguage[];
  onChange: (language: ContentLanguage) => void;
}) {
  const { t } = useTranslation('documents');
  const firm = useFirm();
  const { data: meta } = useMeta();
  const name = (code: string): string => t(`common:content_languages.${code}`);
  const hints = uploadLanguageHints(value, meta, firm);
  return (
    <Stack gap={4}>
      <NativeSelect
        label={t('upload_language.label')}
        description={t('upload_language.hint')}
        data={options.map((code) => ({ value: code, label: name(code) }))}
        value={value ?? ''}
        onChange={(event) => {
          const next = event.currentTarget.value;
          if (isContentLanguage(next)) onChange(next);
        }}
        maw={320}
        data-testid="upload-language"
      />
      {hints.map((hint) => {
        const warning = hint === 'ocr_unavailable';
        const Icon = warning ? IconAlertTriangle : IconInfoCircle;
        return (
          <Group key={hint} gap={6} wrap="nowrap" align="flex-start" data-testid="upload-language-hint" data-hint={hint}>
            <Icon
              size={14}
              color={warning ? 'var(--mantine-color-orange-6)' : 'var(--mantine-color-dimmed)'}
              aria-hidden="true"
              style={{ flexShrink: 0, marginTop: 2 }}
            />
            <Text size="xs" c={warning ? 'orange.8' : 'dimmed'}>
              {t(`upload_language.${hint}`, { language: value ? name(value) : '' })}
            </Text>
          </Group>
        );
      })}
    </Stack>
  );
}

function FileIcon({ name }: { name: string }) {
  return fileExtension(name) === '.docx' ? (
    <IconFileTypeDocx size={20} aria-hidden="true" />
  ) : (
    <IconFileTypePdf size={20} aria-hidden="true" />
  );
}

function UploadRow({ item, onCancel }: { item: UploadItem; onCancel: (id: string) => void }) {
  const { t } = useTranslation('documents');
  const format = useFormatters();
  const active = item.status === 'pending' || item.status === 'uploading';
  const failed = item.status === 'error';

  let statusText: string;
  switch (item.status) {
    case 'pending':
      statusText = t('uploads.pending');
      break;
    case 'uploading':
      statusText = t('uploads.uploading', { percent: item.percent });
      break;
    case 'done':
      statusText = t('uploads.done');
      break;
    case 'cancelled':
      statusText = t('uploads.cancelled');
      break;
    default:
      statusText = t(`errors:${item.errorCode ?? 'unknown'}`, { defaultValue: t('errors:unknown') });
  }

  return (
    <Paper
      component="li"
      withBorder
      p="sm"
      radius="md"
      data-testid="upload-item"
      data-status={item.status}
      style={{ listStyle: 'none' }}
    >
      <Group gap="sm" wrap="nowrap" align="flex-start">
        <ThemeIcon
          variant="light"
          color={failed ? 'red' : item.status === 'done' ? 'teal' : 'navy'}
          size="lg"
          radius="md"
        >
          {failed ? (
            <IconAlertCircle size={18} aria-hidden="true" />
          ) : item.status === 'done' ? (
            <IconCircleCheck size={18} aria-hidden="true" />
          ) : (
            <FileIcon name={item.name} />
          )}
        </ThemeIcon>
        <Stack gap={4} style={{ flex: 1, minWidth: 0 }}>
          <Group justify="space-between" gap="xs" wrap="nowrap">
            <Text size="sm" fw={600} truncate="end" title={item.name}>
              {item.name}
            </Text>
            <Text size="xs" c="dimmed" style={{ flexShrink: 0 }}>
              {format.bytes(item.size)}
            </Text>
          </Group>
          {active && (
            <Progress
              value={item.status === 'pending' ? 0 : item.percent}
              size="sm"
              animated={item.status === 'uploading'}
              aria-label={t('uploads.progress_label', { name: item.name })}
            />
          )}
          <Text size="xs" c={failed ? 'red.7' : 'dimmed'} role={failed ? 'alert' : undefined}>
            {statusText}
          </Text>
          {failed && item.errorCode === 'file_too_large' && (
            <Text size="xs" c="dimmed">
              {t('uploads.max_size', { max: item.maxMb })}
            </Text>
          )}
          {failed && item.requestId && (
            <Text size="xs" c="dimmed">
              {t('errors:alert.request_id', { id: item.requestId })}
            </Text>
          )}
        </Stack>
        {active && (
          <Tooltip label={t('uploads.cancel')}>
            <ActionIcon
              variant="subtle"
              color="gray"
              onClick={() => onCancel(item.id)}
              aria-label={t('uploads.cancel_label', { name: item.name })}
            >
              <IconX size={16} />
            </ActionIcon>
          </Tooltip>
        )}
      </Group>
    </Paper>
  );
}

/** Drag-and-drop upload area with a per-file progress list. Editors and owners only. */
export function UploadPanel({ caseId, maxMb, defaultLanguage }: UploadPanelProps) {
  const { t } = useTranslation('documents');
  const firm = useFirm();
  const queue = useUploadQueue(caseId, maxMb);
  // `null` until the user picks one: the default follows the case and the firm once they are loaded.
  const [chosenLanguage, setChosenLanguage] = useState<ContentLanguage | null>(null);
  const languageOptions = firm?.document_languages ?? [];
  const language =
    chosenLanguage !== null && languageOptions.includes(chosenLanguage)
      ? chosenLanguage
      : defaultUploadLanguage(firm, defaultLanguage);
  const hasFinished = queue.items.some((item) => item.status !== 'pending' && item.status !== 'uploading');

  // Warn before closing the browser tab while files are still uploading.
  useWindowEvent('beforeunload', (event) => {
    if (queue.busy) event.preventDefault();
  });

  const onReject = (rejections: FileRejection[]): void => {
    // Files rejected by the dropzone are re-checked by the queue, which records the reason.
    queue.add(
      rejections.map((rejection) => rejection.file),
      language,
    );
  };

  return (
    <Stack gap="sm">
      {languageOptions.length > 0 && (
        <UploadLanguageField value={language} options={languageOptions} onChange={setChosenLanguage} />
      )}
      <Dropzone
        onDrop={(files) => queue.add(files, language)}
        onReject={onReject}
        accept={UPLOAD_ACCEPT}
        maxSize={maxMb * 1024 * 1024}
        multiple
        aria-label={t('dropzone.label')}
        inputProps={{ 'aria-label': t('dropzone.label') }}
        radius="md"
        p="lg"
      >
        <Group justify="center" gap="lg" mih={110} style={{ pointerEvents: 'none' }} wrap="nowrap">
          <Dropzone.Accept>
            <IconUpload size={44} stroke={1.5} color="var(--mantine-color-navy-6)" aria-hidden="true" />
          </Dropzone.Accept>
          <Dropzone.Reject>
            <IconX size={44} stroke={1.5} color="var(--mantine-color-red-6)" aria-hidden="true" />
          </Dropzone.Reject>
          <Dropzone.Idle>
            <IconCloudUpload size={44} stroke={1.5} color="var(--mantine-color-dimmed)" aria-hidden="true" />
          </Dropzone.Idle>
          <Stack gap={4} maw={520}>
            <Dropzone.Accept>
              <Text fw={600}>{t('dropzone.accept')}</Text>
            </Dropzone.Accept>
            <Dropzone.Reject>
              <Text fw={600} c="red.7">
                {t('dropzone.reject')}
              </Text>
            </Dropzone.Reject>
            <Dropzone.Idle>
              <Text fw={600}>{t('dropzone.title')}</Text>
            </Dropzone.Idle>
            <Text size="sm" c="dimmed">
              {t('dropzone.hint', { max: maxMb })}
            </Text>
          </Stack>
        </Group>
      </Dropzone>

      {queue.items.length > 0 && (
        <Stack gap="xs">
          <Group justify="space-between">
            <Group gap={6}>
              <IconFileUpload size={16} aria-hidden="true" />
              <Text size="sm" fw={600}>
                {t('uploads.title')}
              </Text>
            </Group>
            {hasFinished && (
              <Button variant="subtle" size="compact-sm" onClick={queue.clearFinished}>
                {t('uploads.clear')}
              </Button>
            )}
          </Group>
          <Stack
            component="ul"
            gap="xs"
            m={0}
            p={0}
            aria-label={t('uploads.list_label')}
            aria-live="polite"
          >
            {queue.items.map((item) => (
              <UploadRow key={item.id} item={item} onCancel={queue.cancel} />
            ))}
          </Stack>
        </Stack>
      )}
    </Stack>
  );
}
