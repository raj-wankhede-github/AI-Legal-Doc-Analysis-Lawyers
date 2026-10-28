import { ActionIcon, Anchor, Group, Stack, Table, Text, Tooltip } from '@mantine/core';
import { IconDownload, IconFileTypeDocx, IconFileTypePdf, IconTrash } from '@tabler/icons-react';
import { useState, type ReactNode } from 'react';
import { useTranslation } from 'react-i18next';
import { Link } from 'react-router';
import { downloadAndSave } from '../../api/client';
import { documentsApi, useDeleteDocument, type CaseDocument } from '../../api/documents';
import { ConfirmButton } from '../../components/ConfirmButton';
import { FileName } from '../../components/FileName';
import { notifySuccess, useNotifyError } from '../../components/notify';
import { useFormatters } from '../../i18n/format';
import { DocumentStatusBadge, DocumentWarnings, LanguageBadge, OcrBadge } from './DocumentBadges';
import { documentViewerPath, fileExtension, isSafeCode, isWordDocument } from './documentUtils';

export interface DocumentsTableProps {
  caseId: string;
  documents: CaseDocument[];
  canDelete: boolean;
}

function FailureReason({ code }: { code: string | null }) {
  const { t } = useTranslation('documents');
  const message = isSafeCode(code)
    ? t(`errors:${code}`, { defaultValue: t('error_fallback') })
    : t('error_fallback');
  return (
    <Text size="xs" c="red.7" data-testid="document-error">
      {message}
    </Text>
  );
}

function DownloadButton({ document }: { document: CaseDocument }) {
  const { t } = useTranslation('documents');
  const notifyError = useNotifyError();
  const [busy, setBusy] = useState(false);
  const download = async (): Promise<void> => {
    setBusy(true);
    try {
      await downloadAndSave(documentsApi.filePath(document.id), document.filename);
    } catch (error) {
      notifyError(error);
    } finally {
      setBusy(false);
    }
  };
  return (
    <Tooltip label={t('list.download')}>
      <ActionIcon
        variant="subtle"
        color="navy"
        loading={busy}
        onClick={() => void download()}
        aria-label={t('list.download_label', { name: document.filename })}
      >
        <IconDownload size={18} />
      </ActionIcon>
    </Tooltip>
  );
}

/** Documents of a case with processing status, language, OCR marker, warnings and actions. */
export function DocumentsTable({ caseId, documents, canDelete }: DocumentsTableProps) {
  const { t } = useTranslation('documents');
  const format = useFormatters();
  const deleteDocument = useDeleteDocument(caseId);

  const rows = documents.map((document) => {
    const ready = document.status === 'ready';
    const Icon = fileExtension(document.filename) === '.docx' ? IconFileTypeDocx : IconFileTypePdf;
    let pageCount: ReactNode = '–';
    if (ready && document.page_count !== null) {
      pageCount = isWordDocument(document) ? (
        <Tooltip label={t('list.blocks_hint')}>
          <Text span size="sm" data-testid="block-count">
            {t('list.blocks', { count: document.page_count })}
          </Text>
        </Tooltip>
      ) : (
        document.page_count
      );
    }
    return (
      <Table.Tr key={document.id} data-testid="document-row" data-document-id={document.id}>
        <Table.Td style={{ minWidth: 240 }}>
          <Stack gap={4}>
            <Group gap={6} wrap="nowrap">
              <Icon size={18} aria-hidden="true" style={{ flexShrink: 0 }} />
              {/* Every document opens: a failed one shows the error and offers "Change language…", one still
                  uploaded or processing shows a notice and refreshes itself when it is ready. A long name wraps
                  only after "_", "-" or "."; `break-word`, unlike `anywhere`, keeps the column at least as wide as
                  the longest part, so the table cannot squeeze the name and break it inside a word. */}
              <Anchor
                component={Link}
                to={documentViewerPath(caseId, document.id)}
                fw={600}
                size="sm"
                style={{ overflowWrap: 'break-word' }}
                aria-label={t('list.open', { name: document.filename })}
              >
                <FileName name={document.filename} />
              </Anchor>
            </Group>
            <DocumentWarnings warnings={document.warnings} />
          </Stack>
        </Table.Td>
        <Table.Td>
          <Stack gap={4} align="flex-start">
            <DocumentStatusBadge status={document.status} />
            {document.status === 'failed' && <FailureReason code={document.error_code} />}
          </Stack>
        </Table.Td>
        <Table.Td>
          <LanguageBadge language={document.content_language} />
        </Table.Td>
        <Table.Td>{document.ocr_used ? <OcrBadge /> : <Text c="dimmed">–</Text>}</Table.Td>
        <Table.Td>{pageCount}</Table.Td>
        <Table.Td style={{ whiteSpace: 'nowrap' }}>{format.bytes(document.size_bytes)}</Table.Td>
        <Table.Td>
          <Text size="sm">{document.uploaded_by?.full_name ?? '–'}</Text>
          <Text size="xs" c="dimmed" style={{ whiteSpace: 'nowrap' }}>
            {format.dateTime(document.created_at)}
          </Text>
        </Table.Td>
        <Table.Td>
          <Group gap={4} wrap="nowrap" justify="flex-end">
            <DownloadButton document={document} />
            {canDelete && (
              <ConfirmButton
                variant="subtle"
                color="red"
                size="compact-sm"
                danger
                leftSection={<IconTrash size={14} aria-hidden="true" />}
                aria-label={t('list.delete_label', { name: document.filename })}
                confirmTitle={t('list.delete_title')}
                confirmMessage={t('list.delete_confirm', { name: document.filename })}
                confirmLabel={t('list.delete')}
                onConfirm={async () => {
                  await deleteDocument.mutateAsync(document.id);
                  notifySuccess(t('list.deleted'));
                }}
              >
                {t('list.delete')}
              </ConfirmButton>
            )}
          </Group>
        </Table.Td>
      </Table.Tr>
    );
  });

  return (
    <Table.ScrollContainer minWidth={960}>
      <Table aria-label={t('list.table_label')} verticalSpacing="sm">
        <Table.Thead>
          <Table.Tr>
            <Table.Th>{t('fields.filename')}</Table.Th>
            <Table.Th>{t('fields.status')}</Table.Th>
            <Table.Th>{t('fields.language')}</Table.Th>
            <Table.Th>{t('fields.ocr')}</Table.Th>
            <Table.Th>{t('fields.pages')}</Table.Th>
            <Table.Th>{t('fields.size')}</Table.Th>
            <Table.Th>{t('fields.uploaded_by')}</Table.Th>
            <Table.Th style={{ textAlign: 'right' }}>{t('fields.actions')}</Table.Th>
          </Table.Tr>
        </Table.Thead>
        <Table.Tbody>{rows}</Table.Tbody>
      </Table>
    </Table.ScrollContainer>
  );
}
