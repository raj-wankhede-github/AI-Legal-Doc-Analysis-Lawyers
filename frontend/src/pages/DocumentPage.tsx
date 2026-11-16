import { Alert, Button, Grid, Group, NativeSelect, Paper, ScrollArea, Stack, Switch, Text, Title, Tooltip } from '@mantine/core';
import { IconAlertCircle, IconArrowLeft, IconDownload, IconLoader2 } from '@tabler/icons-react';
import { useMemo, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { Link, Navigate, useLocation, useParams, useSearchParams } from 'react-router';
import { useFirm } from '../api/auth';
import { useCase } from '../api/cases';
import { downloadAndSave, isApiError } from '../api/client';
import { documentsApi, useDocument, useDocumentPage, type DocumentDetail } from '../api/documents';
import { useChunk } from '../api/sources';
import { isContentLanguage } from '../api/types';
import { caseRoleAtLeast } from '../auth/context';
import { EmptyState } from '../components/EmptyState';
import { ErrorAlert } from '../components/ErrorAlert';
import { FileName } from '../components/FileName';
import { LoadingState } from '../components/LoadingState';
import { useNotifyError } from '../components/notify';
import { PageHeader } from '../components/PageHeader';
import { casePath } from '../features/cases/caseUtils';
import { ChangeLanguageButton, RerunAsButton } from '../features/documents/ChangeLanguage';
import { DocumentStatusBadge, DocumentWarnings, LanguageBadge, OcrBadge } from '../features/documents/DocumentBadges';
import {
  canFlowText,
  documentViewerPath,
  isSafeCode,
  isSettled,
  isWordDocument,
  parseHighlightKind,
  parseIdParam,
  parsePageParam,
  parseSearchQueryParam,
  rerunLanguage,
  resolvePage,
} from '../features/documents/documentUtils';
import { PageList, PageMeta, PageNavigator, PageTextView } from '../features/documents/DocumentViewer';
import { useFlowText } from '../features/documents/useFlowText';
import classes from '../features/documents/DocumentViewer.module.css';
import { useFormatters } from '../i18n/format';
import { usePageLabel } from '../i18n/pageLabel';

function DownloadOriginalButton({ document }: { document: DocumentDetail }) {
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
    <Button variant="default" leftSection={<IconDownload size={16} />} loading={busy} onClick={() => void download()}>
      {t('viewer.download')}
    </Button>
  );
}

/** Page list + page text of a processed document, driven by `?page=` and `?chunk=`. */
function DocumentReader({ document }: { document: DocumentDetail }) {
  const { t } = useTranslation('documents');
  const pageLabel = usePageLabel();
  const [searchParams, setSearchParams] = useSearchParams();
  const requestedPage = parsePageParam(searchParams.get('page'));
  const chunkId = parseIdParam(searchParams.get('chunk'));
  const highlightKind = parseHighlightKind(searchParams.get('from'));
  // A search hit's query: the passages' matched words are marked, on every page the user turns to.
  const searchQuery = parseSearchQueryParam(searchParams.get('q'));

  const pages = useMemo(() => [...document.pages].sort((a, b) => a.page_no - b.page_no), [document.pages]);
  const pageNumbers = useMemo(() => pages.map((page) => page.page_no), [pages]);

  // A `?chunk=` link without a valid page: look up the chunk to find its page.
  const needsChunkLookup = chunkId !== null && (requestedPage === null || !pageNumbers.includes(requestedPage));
  const chunkQuery = useChunk(needsChunkLookup ? chunkId : null);
  const chunkPage =
    chunkQuery.data && chunkQuery.data.document_id === document.id ? chunkQuery.data.page_no : null;
  const waitingForChunk = needsChunkLookup && chunkQuery.isPending;
  const selected = waitingForChunk ? null : resolvePage(pageNumbers, requestedPage, chunkPage);
  const pageQuery = useDocumentPage(document, selected, true, searchQuery);
  const selectedInfo = pages.find((page) => page.page_no === selected);
  const [flowText, setFlowText] = useFlowText();

  const selectPage = (pageNo: number): void => {
    setSearchParams(searchQuery ? { page: String(pageNo), q: searchQuery } : { page: String(pageNo) }, { replace: true });
  };

  if (pages.length === 0) {
    return <EmptyState title={t('viewer.no_pages')} />;
  }

  return (
    <Grid gap="lg">
      <Grid.Col span={{ base: 12, md: 3 }} visibleFrom="md">
        <Paper withBorder p="xs" radius="md" className={classes.pageList}>
          <Text size="xs" fw={700} tt="uppercase" c="dimmed" px="xs" py={4}>
            {t('viewer.pages')}
          </Text>
          <ScrollArea.Autosize mah="calc(100vh - 220px)" type="auto" offsetScrollbars>
            <PageList pages={pages} selected={selected} onSelect={selectPage} language={document.content_language} />
          </ScrollArea.Autosize>
        </Paper>
      </Grid.Col>
      <Grid.Col span={{ base: 12, md: 9 }}>
        <Paper withBorder radius="md" p={{ base: 'md', sm: 'xl' }}>
          <Stack gap="md">
            <Group justify="space-between" align="center" wrap="wrap" gap="sm">
              <Stack gap={2}>
                <Title order={3} size="h4">
                  {pageLabel(selectedInfo?.label)}
                </Title>
                {selectedInfo && (
                  <PageMeta
                    method={selectedInfo.method}
                    confidence={selectedInfo.ocr_confidence}
                    language={document.content_language}
                  />
                )}
              </Stack>
              <Group gap="md" wrap="wrap" justify="flex-end">
                {selectedInfo && canFlowText(selectedInfo.method) && (
                  <Tooltip label={t('viewer.flow_text_hint')} multiline w={300}>
                    <div>
                      <Switch
                        label={t('viewer.flow_text')}
                        checked={flowText}
                        onChange={(event) => setFlowText(event.currentTarget.checked)}
                        size="sm"
                        data-testid="flow-text"
                      />
                    </div>
                  </Tooltip>
                )}
                <Group gap="sm" wrap="nowrap">
                  <NativeSelect
                    hiddenFrom="md"
                    aria-label={t('viewer.page_select')}
                    value={selected === null ? '' : String(selected)}
                    onChange={(event) => {
                      const value = parsePageParam(event.currentTarget.value);
                      if (value !== null) selectPage(value);
                    }}
                    data={pages.map((page) => ({ value: String(page.page_no), label: pageLabel(page.label) }))}
                  />
                  {selected !== null && (
                    <PageNavigator pageNumbers={pageNumbers} selected={selected} onSelect={selectPage} />
                  )}
                </Group>
              </Group>
            </Group>

            {(waitingForChunk || pageQuery.isPending) && <LoadingState />}
            {pageQuery.isError && <ErrorAlert error={pageQuery.error} onRetry={() => void pageQuery.refetch()} />}
            {pageQuery.data && (
              <PageTextView
                page={pageQuery.data}
                highlightChunkId={chunkId}
                highlightKind={highlightKind}
                ocrUnavailable={
                  document.warnings.includes('ocr_unavailable') || document.warnings.includes('ocr_language_unavailable')
                }
                ocrFailed={document.warnings.includes('ocr_failed')}
                language={document.content_language}
                flowText={flowText && !!selectedInfo && canFlowText(selectedInfo.method)}
              />
            )}
          </Stack>
        </Paper>
      </Grid.Col>
    </Grid>
  );
}

/**
 * Language, OCR marker and warnings of a document, with the language actions for editors: "Change
 * language…" and, when the text looks like another allowed language, "Re-run OCR as …".
 */
function DocumentLanguageBar({ document, canEdit }: { document: DocumentDetail; canEdit: boolean }) {
  const { t } = useTranslation('documents');
  const firm = useFirm();
  const rerun = rerunLanguage(document, firm);
  const detected = document.detected_language;
  const mismatch =
    document.warnings.includes('language_mismatch') &&
    isContentLanguage(detected) &&
    detected !== document.content_language;
  // Only a processed (or failed) document can be processed again; the server answers 409 otherwise.
  const settled = isSettled(document.status);
  return (
    <Group gap="xs" mt={-8} mb="md" wrap="wrap" data-testid="document-language-bar">
      <LanguageBadge language={document.content_language} />
      {document.ocr_used && <OcrBadge />}
      <DocumentWarnings warnings={document.warnings} />
      {mismatch && (
        <Text size="xs" c="dimmed" data-testid="detected-language">
          {t('change_language.detected', { language: t(`common:content_languages.${detected}`) })}
        </Text>
      )}
      {canEdit && settled && rerun && <RerunAsButton document={document} language={rerun} />}
      {/* Mounted while the document is processed too (button hidden), so an open dialog keeps its 409 message. */}
      {canEdit && (firm?.document_languages.length ?? 0) > 1 && (
        <ChangeLanguageButton document={document} available={settled} />
      )}
    </Group>
  );
}

/** `/cases/:caseId/documents/:documentId` — document viewer (supports `?page=` and `?chunk=`). */
export default function DocumentPage() {
  const { t } = useTranslation('documents');
  const format = useFormatters();
  const { caseId = '', documentId = '' } = useParams();
  const documentQuery = useDocument(documentId);
  const caseQuery = useCase(caseId);
  const document = documentQuery.data;
  const documentsTab = casePath(caseId, 'documents');
  const location = useLocation();
  // When the case in the link is not accessible either (another firm's document, a deleted case, a case the user
  // is not a member of), its documents page would only be a second not-found page: the ways back lead to the case
  // list instead (as in the draft editor).
  const caseGone = !caseId || (caseQuery.isError && isApiError(caseQuery.error) && caseQuery.error.status === 404);
  const back = caseGone
    ? { to: '/cases', label: t('cases:detail.back_to_list') }
    : { to: documentsTab, label: t('viewer.back') };

  const breadcrumbs = [
    { label: t('cases:title'), to: '/cases' },
    ...(caseGone
      ? []
      : [
          { label: caseQuery.data?.title ?? t('cases:detail_title'), to: casePath(caseId) },
          { label: t('title'), to: documentsTab },
        ]),
    { label: document?.filename ?? t('document_title') },
  ];

  const header = (
    <PageHeader
      breadcrumbs={breadcrumbs}
      title={document ? <FileName name={document.filename} /> : t('document_title')}
      documentTitle={t('document_title')}
      badge={document ? <DocumentStatusBadge status={document.status} /> : undefined}
      description={
        document
          ? [
              document.status === 'ready' && document.page_count !== null
                ? t(isWordDocument(document) ? 'viewer.block_count' : 'viewer.page_count', {
                    count: document.page_count,
                  })
                : null,
              document.uploaded_by
                ? t('viewer.uploaded', {
                    name: document.uploaded_by.full_name,
                    date: format.dateTime(document.created_at),
                  })
                : null,
            ]
              .filter(Boolean)
              .join(' · ')
          : undefined
      }
      actions={
        <>
          <Button component={Link} to={back.to} variant="subtle" leftSection={<IconArrowLeft size={16} />}>
            {back.label}
          </Button>
          {document && <DownloadOriginalButton document={document} />}
        </>
      }
    />
  );

  if (document && document.case_id !== caseId) {
    // Normalise links that name the wrong case so breadcrumbs and tabs point to the real one.
    return <Navigate to={`${documentViewerPath(document.case_id, document.id)}${location.search}`} replace />;
  }

  let body;
  if (documentQuery.isError) {
    body =
      isApiError(documentQuery.error) && documentQuery.error.status === 404 ? (
        <EmptyState
          icon={<IconAlertCircle size={28} stroke={1.5} />}
          title={t('errors:not_found')}
          action={
            <Button component={Link} to={back.to} variant="light">
              {back.label}
            </Button>
          }
        />
      ) : (
        <ErrorAlert error={documentQuery.error} onRetry={() => void documentQuery.refetch()} />
      );
  } else if (!document) {
    body = <LoadingState />;
  } else if (document.status === 'uploaded' || document.status === 'processing') {
    body = (
      <Alert color="blue" variant="light" icon={<IconLoader2 size={18} />} data-testid="document-processing">
        {t('viewer.processing')}
      </Alert>
    );
  } else if (document.status === 'failed') {
    body = (
      <Alert color="red" variant="light" icon={<IconAlertCircle size={18} />} title={t('viewer.failed')}>
        {isSafeCode(document.error_code)
          ? t(`errors:${document.error_code}`, { defaultValue: t('error_fallback') })
          : t('error_fallback')}
      </Alert>
    );
  } else {
    body = <DocumentReader document={document} />;
  }

  return (
    <>
      {header}
      {document && (
        <DocumentLanguageBar document={document} canEdit={caseRoleAtLeast(caseQuery.data?.my_role, 'editor')} />
      )}
      {body}
    </>
  );
}
