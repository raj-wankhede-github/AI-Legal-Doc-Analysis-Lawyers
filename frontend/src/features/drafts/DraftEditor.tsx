import {
  Alert,
  Anchor,
  Breadcrumbs,
  Button,
  Grid,
  Group,
  NativeSelect,
  Paper,
  Stack,
  Text,
  Tooltip,
} from '@mantine/core';
import {
  IconAlertTriangle,
  IconDeviceFloppy,
  IconEye,
  IconFileTypeDocx,
  IconHistory,
  IconInfoCircle,
  IconLock,
  IconPencil,
  IconRefresh,
  IconTrash,
} from '@tabler/icons-react';
import { useQueryClient } from '@tanstack/react-query';
import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { Link, useNavigate, useSearchParams } from 'react-router';
import { useFirm, useMeta } from '../../api/auth';
import { hasErrorCode } from '../../api/client';
import { useCaseDocuments } from '../../api/documents';
import {
  draftKeys,
  draftsApi,
  isGenerating,
  MAX_PARAGRAPH_TEXT,
  useCreateDraftVersion,
  useDeleteDraft,
  useDraftVersion,
  useDraftVersionReceivedAt,
  type DraftDetail,
  type DraftVersion,
} from '../../api/drafts';
import type { CaseRole } from '../../api/types';
import { caseRoleAtLeast } from '../../auth/context';
import {
  ConfirmButton,
  LoadingState,
  notifySuccess,
  notifyWarning,
  useDocumentTitle,
  useNotifyError,
} from '../../components';
import { useFormatters } from '../../i18n/format';
import { CaseDocumentIdsContext } from '../analysis/deletedSources';
import { DraftErrorAlert } from './DraftErrorAlert';
import { DraftExportMenu } from './DraftExportMenu';
import { DraftSectionView } from './DraftSectionView';
import { DraftStatusControl } from './DraftStatusControl';
import { DraftTitle } from './DraftTitle';
import {
  aiSections,
  buildEditPlan,
  caseDraftsPath,
  countDeletedSourceParagraphs,
  draftLanguage,
  flaggedParagraphDomIds,
  initialParagraphState,
  paragraphKey,
  parseVersionParam,
  type ParagraphDraftState,
} from './draftUtils';
import { GenerationBanner } from './GenerationIndicator';
import { ReviewPanel } from './ReviewPanel';
import { RevisionBox } from './RevisionBox';
import { UnsavedChangesDialog } from './UnsavedChangesDialog';
import { useUnsavedChangesGuard } from './useUnsavedChangesGuard';
import { VersionDiffModal } from './VersionDiffModal';
import { VersionHistory } from './VersionHistory';

export interface DraftEditorProps {
  draft: DraftDetail;
  caseId: string;
  caseTitle: string | null;
  /** The user's case role (`null` while unknown → read-only). */
  role: CaseRole | null;
}

function initialEdits(version: DraftVersion): Map<string, ParagraphDraftState> {
  const edits = new Map<string, ParagraphDraftState>();
  for (const section of version.content.sections) {
    for (const paragraph of section.paragraphs) {
      edits.set(paragraphKey(section.key, paragraph.id), initialParagraphState(paragraph));
    }
  }
  return edits;
}

/**
 * Draft editor: header (title, status, version, Word export; for India-profile firms an export menu of the
 * review and filing copies as Word and PDF), the sections with review flags,
 * manual editing that saves a new version (optimistic concurrency), the review summary, AI
 * revision and the version history with a word-level diff.
 */
export function DraftEditor({ draft, caseId, caseTitle, role }: DraftEditorProps) {
  const { t } = useTranslation('drafts');
  const format = useFormatters();
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const notifyError = useNotifyError();
  const [searchParams, setSearchParams] = useSearchParams();
  useDocumentTitle(t('editor_title')); // not the draft title: tab titles reach the browser history

  // ---- permissions and state -------------------------------------------------------------
  const canEdit = caseRoleAtLeast(role, 'editor');
  const isOwner = role === 'owner';
  const running = isGenerating(draft);
  const isFinal = draft.status === 'final';
  const currentNo = draft.current_version_no;

  // ---- displayed version -----------------------------------------------------------------
  const requested = parseVersionParam(searchParams.get('v'));
  const selectedNo =
    requested !== null && draft.versions.some((version) => version.version_no === requested)
      ? requested
      : currentNo > 0
        ? currentNo
        : null;
  const viewingCurrent = selectedNo !== null && selectedNo === currentNo;
  const needsFetch = selectedNo !== null && !(viewingCurrent && draft.current);
  const versionQuery = useDraftVersion(draft.id, needsFetch ? selectedNo : null);
  const displayed: DraftVersion | null = needsFetch ? (versionQuery.data ?? null) : draft.current;

  const selectVersion = useCallback(
    (versionNo: number | null, replace = false) => {
      setSearchParams(
        (current) => {
          const next = new URLSearchParams(current);
          if (versionNo === null || versionNo === currentNo) next.delete('v');
          else next.set('v', String(versionNo));
          return next;
        },
        { replace },
      );
    },
    [setSearchParams, currentNo],
  );

  // ---- manual editing --------------------------------------------------------------------
  const [editBase, setEditBase] = useState<DraftVersion | null>(null);
  const [edits, setEdits] = useState<Map<string, ParagraphDraftState>>(() => new Map());
  const [conflict, setConflict] = useState(false);
  const saveVersion = useCreateDraftVersion(draft.id, caseId);
  const editing = editBase !== null;
  const plan = useMemo(
    () => (editBase ? buildEditPlan(editBase.content, editBase.version_no, edits) : null),
    [editBase, edits],
  );
  const dirty = !!plan?.request;
  const { blocker, release } = useUnsavedChangesGuard(dirty);

  const editBlockedReason = running
    ? t('edit.disabled_running')
    : isFinal
      ? t('edit.disabled_final')
      : !viewingCurrent
        ? t('edit.disabled_old')
        : null;

  const startEditing = (): void => {
    if (!draft.current || editBlockedReason) return;
    saveVersion.reset();
    setConflict(false);
    setEdits(initialEdits(draft.current));
    setEditBase(draft.current);
  };

  const stopEditing = useCallback(() => {
    release();
    setEditBase(null);
    setEdits(new Map());
    setConflict(false);
  }, [release]);

  const onEditChange = useCallback((key: string, state: ParagraphDraftState) => {
    setEdits((previous) => {
      const next = new Map(previous);
      next.set(key, state);
      return next;
    });
  }, []);

  const save = async (): Promise<void> => {
    if (!plan) return;
    if (plan.tooLong.length > 0) return;
    if (!plan.request) {
      notifyWarning(t('edit.no_changes'));
      return;
    }
    setConflict(false);
    try {
      const version = await saveVersion.mutateAsync(plan.request);
      stopEditing();
      selectVersion(null, true);
      notifySuccess(t('edit.saved', { version: version.version_no }));
    } catch (error) {
      if (hasErrorCode(error, 'version_conflict')) setConflict(true);
    }
  };

  const reloadLatest = async (): Promise<void> => {
    stopEditing();
    saveVersion.reset();
    selectVersion(null, true);
    await queryClient.invalidateQueries({ queryKey: draftKeys.detail(draft.id), exact: true });
  };

  // ---- generation finished → announce the new version -------------------------------------
  const previous = useRef({ running, version: currentNo });
  useEffect(() => {
    const before = previous.current;
    if (before.running && !running && currentNo > before.version) {
      notifySuccess(t('generation.finished', { version: currentNo }));
    }
    if (before.running !== running) {
      void queryClient.invalidateQueries({ queryKey: draftKeys.list(draft.case_id || caseId), exact: true });
    }
    previous.current = { running, version: currentNo };
  }, [running, currentNo, t, queryClient, draft.case_id, caseId]);

  // ---- flagged paragraph navigation ------------------------------------------------------
  const shown = editBase ?? displayed;
  const shownNo = shown?.version_no ?? null;
  const sections = useMemo(() => shown?.content.sections ?? [], [shown]);
  const flaggedIds = useMemo(() => flaggedParagraphDomIds(sections), [sections]);
  const [nav, setNav] = useState<{ version: number | null; index: number }>({ version: null, index: -1 });
  const navIndex = nav.version === shownNo && nav.index < flaggedIds.length ? nav.index : -1;
  const activeDomId = navIndex >= 0 ? (flaggedIds[navIndex] ?? null) : null;
  const goToNextFlag = (): void => {
    if (flaggedIds.length === 0) return;
    const next = (navIndex + 1) % flaggedIds.length;
    setNav({ version: shownNo, index: next });
    const target = flaggedIds[next];
    const element = target ? document.getElementById(target) : null;
    element?.scrollIntoView({ behavior: 'smooth', block: 'center' });
    element?.focus({ preventScroll: true });
  };

  // ---- sources of deleted documents -----------------------------------------------------
  // As in analyses (RunResult): the case's documents tell which sources cite a document deleted since the version was
  // written (grey chips, a note in the review panel). A cited document that the list lacks counts as deleted only if
  // the list was loaded after the version reached this client: an older list may lack a document uploaded meanwhile,
  // so it is loaded again first (only then: no extra request while every cited document is in the list).
  const documents = useCaseDocuments(caseId);
  const shownReceivedAt = useDraftVersionReceivedAt(draft.id, shownNo);
  const listedIds = useMemo(
    () => (documents.data ? new Set(documents.data.map((item) => item.id)) : undefined),
    [documents.data],
  );
  const citesUnlisted = useMemo(() => countDeletedSourceParagraphs(sections, listedIds) > 0, [sections, listedIds]);
  const documentsCurrent = documents.isSuccess && documents.dataUpdatedAt >= shownReceivedAt;
  const documentIds = documentsCurrent ? listedIds : undefined;
  const reloadDocuments = citesUnlisted && documents.isSuccess && !documentsCurrent && !documents.isFetching;
  const { refetch: refetchDocuments } = documents;
  useEffect(() => {
    if (reloadDocuments) void refetchDocuments();
  }, [reloadDocuments, refetchDocuments]);
  const deletedSourceParagraphs = useMemo(
    () => countDeletedSourceParagraphs(sections, documentIds),
    [sections, documentIds],
  );

  // ---- export / delete / diff ------------------------------------------------------------
  // India-profile firms choose the review or the filing copy, as Word or PDF; Hungarian firms keep the
  // single Word export button.
  const exportMenu = useFirm()?.legal_profile === 'in';
  const pdfAvailable = useMeta().data?.pdf_export === true;
  const [exporting, setExporting] = useState(false);
  const exportDocx = async (): Promise<void> => {
    if (selectedNo === null) return;
    setExporting(true);
    try {
      await draftsApi.exportDocx(draft.id, selectedNo, `${draft.title}-v${selectedNo}.docx`);
    } catch (error) {
      notifyError(error);
    } finally {
      setExporting(false);
    }
  };
  const deleteDraft = useDeleteDraft(draft.id, draft.case_id || caseId);
  const [diffOpened, setDiffOpened] = useState(false);

  // ---- revision --------------------------------------------------------------------------
  const reviseDisabledReason = running
    ? t('revise.disabled_running')
    : isFinal
      ? t('revise.disabled_final')
      : currentNo < 1 || !draft.current
        ? t('revise.disabled_no_version')
        : editing
          ? t('revise.disabled_editing')
          : !viewingCurrent
            ? t('revise.disabled_old')
            : null;

  const versionOptions = draft.versions.map((version) => ({
    value: String(version.version_no),
    label: t(version.version_no === currentNo ? 'version_select.option_current' : 'version_select.option', {
      version: version.version_no,
      source: t(`source.${version.source}`),
      date: format.dateTime(version.created_at),
    }),
  }));

  const context = displayed?.content.context;

  return (
    <>
      <Breadcrumbs mb="xs" aria-label={t('common:nav.breadcrumbs')} separatorMargin={6}>
        <Anchor component={Link} to="/cases" size="sm">
          {t('common:nav.cases')}
        </Anchor>
        <Anchor component={Link} to={`/cases/${encodeURIComponent(caseId)}`} size="sm">
          {caseTitle ?? t('common:loading')}
        </Anchor>
        <Anchor component={Link} to={caseDraftsPath(caseId)} size="sm">
          {t('title')}
        </Anchor>
        <Text size="sm" c="dimmed" aria-current="page">
          {draft.title}
        </Text>
      </Breadcrumbs>

      <Group justify="space-between" align="flex-end" wrap="wrap" gap="md" mb="md">
        <Stack gap={4} style={{ flex: '1 1 360px', minWidth: 0 }}>
          <DraftTitle key={draft.title} draftId={draft.id} title={draft.title} canEdit={canEdit} />
          <Text size="sm" c="dimmed">
            {t('list.template')}: {draft.template.name}
          </Text>
        </Stack>
        <Group align="flex-end" gap="sm" wrap="wrap">
          {versionOptions.length > 0 && selectedNo !== null && (
            <NativeSelect
              label={t('version_select.label')}
              data={versionOptions}
              value={String(selectedNo)}
              onChange={(event) => selectVersion(Number(event.currentTarget.value))}
              disabled={editing}
              w={{ base: '100%', xs: 440 }}
              leftSection={<IconHistory size={16} />}
            />
          )}
          <DraftStatusControl draft={draft} role={role} />
          {canEdit && exportMenu && (
            <DraftExportMenu
              draftId={draft.id}
              draftTitle={draft.title}
              versionNo={selectedNo}
              content={displayed?.content ?? null}
              pdfAvailable={pdfAvailable}
            />
          )}
          {canEdit && !exportMenu && (
            <Tooltip label={t('export_hint')}>
              <Button
                leftSection={<IconFileTypeDocx size={18} />}
                onClick={() => void exportDocx()}
                loading={exporting}
                disabled={selectedNo === null}
                variant="filled"
                color="navy"
              >
                {t('export_docx')}
              </Button>
            </Tooltip>
          )}
          {isOwner && !editing && (
            <ConfirmButton
              danger
              variant="light"
              leftSection={<IconTrash size={16} />}
              confirmTitle={t('delete.confirm_title')}
              confirmMessage={t('delete.confirm_text')}
              confirmLabel={t('delete.button')}
              onConfirm={async () => {
                await deleteDraft.mutateAsync();
                notifySuccess(t('delete.done'));
                void navigate(caseDraftsPath(draft.case_id || caseId), { replace: true });
              }}
            >
              {t('delete.button')}
            </ConfirmButton>
          )}
        </Group>
      </Group>

      <Stack gap="md">
        <GenerationBanner draft={draft} />
        {!canEdit && (
          <Alert role="note" color="gray" variant="light" icon={<IconEye size={18} />} data-testid="draft-viewer-notice">
            {t('notices.viewer')}
          </Alert>
        )}
        {isFinal && (
          <Alert role="note" color="teal" variant="light" icon={<IconLock size={18} />} data-testid="draft-final-notice">
            {t('notices.final')}
          </Alert>
        )}
        {selectedNo !== null && !viewingCurrent && !editing && (
          <Alert role="note"
            color="blue"
            variant="light"
            icon={<IconHistory size={18} />}
            title={t('notices.older_title')}
            data-testid="older-version-notice"
          >
            <Stack gap="xs" align="flex-start">
              <Text size="sm">{t('notices.older_text', { version: selectedNo, current: currentNo })}</Text>
              <Button size="xs" variant="light" onClick={() => selectVersion(null)}>
                {t('notices.go_to_current')}
              </Button>
            </Stack>
          </Alert>
        )}

        <Grid gap="lg">
          <Grid.Col span={{ base: 12, md: 8 }}>
            <Stack gap="md">
              <Group justify="space-between" wrap="wrap" gap="sm">
                <Text size="xs" c="dimmed" style={{ flex: '1 1 260px' }}>
                  {t('notices.ai')}
                </Text>
                {canEdit && !editing && draft.current && (
                  <Tooltip label={editBlockedReason} disabled={!editBlockedReason}>
                    <Button
                      variant="light"
                      leftSection={<IconPencil size={16} />}
                      onClick={startEditing}
                      disabled={!!editBlockedReason}
                    >
                      {t('edit.start')}
                    </Button>
                  </Tooltip>
                )}
              </Group>
              {context?.truncated && (
                <Alert role="note" color="orange" variant="light" icon={<IconAlertTriangle size={18} />} data-testid="truncated-notice">
                  {t('notices.truncated', { included: context.included_passages, total: context.total_passages })}
                </Alert>
              )}
              {context && context.excluded_duplicates > 0 && (
                <Text size="xs" c="dimmed" data-testid="duplicates-left-out">
                  {t('common:ai_context.duplicates_left_out', { count: context.excluded_duplicates })}
                </Text>
              )}
              {editing && (
                <Alert role="note" color="navy" variant="light" icon={<IconInfoCircle size={18} />} data-testid="edit-mode-notice">
                  {t('edit.mode_notice')}
                </Alert>
              )}

              {shown ? (
                <CaseDocumentIdsContext.Provider value={documentIds}>
                  {sections.map((section, index) => (
                    <DraftSectionView
                      key={`${section.key}-${index}`}
                      section={section}
                      sectionIndex={index}
                      caseId={caseId}
                      activeDomId={activeDomId}
                      lang={draftLanguage(shown.content)}
                      edits={editing ? edits : undefined}
                      onEditChange={editing ? onEditChange : undefined}
                    />
                  ))}
                </CaseDocumentIdsContext.Provider>
              ) : needsFetch && versionQuery.isError ? (
                <DraftErrorAlert error={versionQuery.error} onRetry={() => void versionQuery.refetch()} />
              ) : needsFetch ? (
                <LoadingState />
              ) : (
                <Paper withBorder p="xl">
                  <Text c="dimmed" ta="center">
                    {t('generation.no_version_yet')}
                  </Text>
                </Paper>
              )}

              {editing && plan && (
                <Paper
                  withBorder
                  shadow="md"
                  p="sm"
                  style={{ position: 'sticky', bottom: 16, zIndex: 5 }}
                  data-testid="edit-bar"
                >
                  <Stack gap="xs">
                    {conflict && (
                      <Alert
                        color="orange"
                        variant="light"
                        icon={<IconAlertTriangle size={18} />}
                        title={t('conflict.title')}
                        role="alert"
                        data-testid="version-conflict"
                      >
                        <Stack gap="xs">
                          <Text size="sm">{t('conflict.text')}</Text>
                          <Group gap="xs">
                            <Button
                              size="xs"
                              color="orange"
                              leftSection={<IconRefresh size={14} />}
                              onClick={() => void reloadLatest()}
                            >
                              {t('conflict.reload')}
                            </Button>
                            <Button size="xs" variant="default" onClick={() => setConflict(false)}>
                              {t('conflict.keep')}
                            </Button>
                          </Group>
                        </Stack>
                      </Alert>
                    )}
                    {!conflict && saveVersion.error && <DraftErrorAlert error={saveVersion.error} />}
                    {plan.tooLong.length > 0 && (
                      <Text size="sm" c="red" role="alert">
                        {t('edit.too_long', { max: MAX_PARAGRAPH_TEXT })}
                      </Text>
                    )}
                    <Group justify="space-between" wrap="wrap" gap="sm">
                      <Text size="sm" data-testid="edit-summary">
                        {t('edit.summary', { changed: plan.changed, removed: plan.removed })}
                      </Text>
                      <Group gap="sm">
                        {dirty ? (
                          <ConfirmButton
                            variant="default"
                            confirmTitle={t('edit.cancel_confirm_title')}
                            confirmMessage={t('edit.cancel_confirm_text')}
                            confirmLabel={t('edit.cancel')}
                            onConfirm={stopEditing}
                            disabled={saveVersion.isPending}
                          >
                            {t('edit.cancel')}
                          </ConfirmButton>
                        ) : (
                          <Button variant="default" onClick={stopEditing}>
                            {t('edit.cancel')}
                          </Button>
                        )}
                        <Button
                          leftSection={<IconDeviceFloppy size={16} />}
                          onClick={() => void save()}
                          loading={saveVersion.isPending}
                          disabled={!plan.request || plan.tooLong.length > 0 || conflict}
                        >
                          {t('edit.save')}
                        </Button>
                      </Group>
                    </Group>
                  </Stack>
                </Paper>
              )}
            </Stack>
          </Grid.Col>

          <Grid.Col span={{ base: 12, md: 4 }}>
            <Stack gap="md">
              {shown && (
                <ReviewPanel
                  review={shown.content.review}
                  missingInformation={shown.content.missing_information}
                  flaggedCount={flaggedIds.length}
                  position={navIndex}
                  onNext={goToNextFlag}
                  deletedSources={deletedSourceParagraphs}
                />
              )}
              {canEdit && (
                <RevisionBox
                  draftId={draft.id}
                  sections={aiSections(draft.current?.content)}
                  disabledReason={reviseDisabledReason}
                />
              )}
              <VersionHistory
                versions={draft.versions}
                currentNo={currentNo}
                selectedNo={selectedNo}
                onSelect={(versionNo) => selectVersion(versionNo)}
                onCompare={() => setDiffOpened(true)}
                locked={editing}
              />
            </Stack>
          </Grid.Col>
        </Grid>
      </Stack>

      <VersionDiffModal
        opened={diffOpened}
        onClose={() => setDiffOpened(false)}
        draftId={draft.id}
        versions={draft.versions}
        defaultTo={selectedNo ?? currentNo}
      />
      <UnsavedChangesDialog blocker={blocker} />
    </>
  );
}
