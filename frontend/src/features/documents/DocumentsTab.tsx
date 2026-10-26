import { Badge, Card, Group, Loader, Stack, Text, Title } from '@mantine/core';
import { IconFiles } from '@tabler/icons-react';
import { useTranslation } from 'react-i18next';
import { useMeta } from '../../api/auth';
import { hasPendingDocuments, useCaseDocuments } from '../../api/documents';
import type { CaseRole } from '../../api/types';
import { caseRoleAtLeast } from '../../auth/context';
import { EmptyState } from '../../components/EmptyState';
import { ErrorAlert } from '../../components/ErrorAlert';
import { LoadingState } from '../../components/LoadingState';
import { DocumentSearch } from './DocumentSearch';
import { DocumentsTable } from './DocumentsTable';
import { maxUploadMb } from './documentUtils';
import { UploadPanel } from './UploadPanel';

export interface DocumentsTabProps {
  caseId: string;
  myRole: CaseRole | null;
  /** The case language: the default document language of new uploads. */
  caseLanguage?: string | null;
}

/** Case "documents" tab: upload (editors), search, and the processed document list. */
export function DocumentsTab({ caseId, myRole, caseLanguage }: DocumentsTabProps) {
  const { t } = useTranslation('documents');
  const { data: meta } = useMeta();
  const documentsQuery = useCaseDocuments(caseId);
  const canUpload = caseRoleAtLeast(myRole, 'editor');
  const canDelete = caseRoleAtLeast(myRole, 'owner');
  const documents = documentsQuery.data ?? [];
  const polling = hasPendingDocuments(documentsQuery.data);

  return (
    <Stack gap="lg">
      {canUpload && (
        <Card>
          <Stack gap="sm">
            <Title order={3} size="h4">
              {t('upload')}
            </Title>
            <UploadPanel caseId={caseId} maxMb={maxUploadMb(meta)} defaultLanguage={caseLanguage} />
          </Stack>
        </Card>
      )}

      {documents.length > 0 && (
        <Card>
          <Stack gap="sm">
            <Title order={3} size="h4">
              {t('search.title')}
            </Title>
            <DocumentSearch caseId={caseId} />
          </Stack>
        </Card>
      )}

      <Card>
        <Stack gap="md">
          <Group justify="space-between" wrap="wrap" gap="xs">
            <Group gap="xs">
              <Title order={3} size="h4">
                {t('list.title')}
              </Title>
              {documents.length > 0 && (
                <Badge variant="light" color="gray">
                  {t('list.count', { count: documents.length })}
                </Badge>
              )}
            </Group>
            {polling && (
              <Group gap={6} data-testid="documents-polling">
                <Loader size="xs" type="oval" aria-hidden="true" />
                <Text size="xs" c="dimmed">
                  {t('list.polling')}
                </Text>
              </Group>
            )}
          </Group>

          {documentsQuery.isPending && <LoadingState />}
          {documentsQuery.isError && (
            <ErrorAlert error={documentsQuery.error} onRetry={() => void documentsQuery.refetch()} />
          )}
          {documentsQuery.isSuccess && documents.length === 0 && (
            <EmptyState
              framed={false}
              icon={<IconFiles size={28} stroke={1.5} />}
              title={t('empty')}
              description={canUpload ? t('empty_hint_editor') : t('empty_hint_viewer')}
            />
          )}
          {documents.length > 0 && <DocumentsTable caseId={caseId} documents={documents} canDelete={canDelete} />}
        </Stack>
      </Card>
    </Stack>
  );
}
