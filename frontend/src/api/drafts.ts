/**
 * Template-based drafts (spec §5 "Drafts", content shape spec §8).
 *
 * - `POST   /api/cases/{id}/drafts` `{template_id, title?, instructions?}` (editor) → 202 {@link DraftSummary}
 * - `GET    /api/cases/{id}/drafts` → {@link DraftSummary}[]
 * - `GET    /api/drafts/{id}` → {@link DraftDetail}
 * - `GET    /api/drafts/{id}/versions/{n}` → {@link DraftVersion}
 * - `POST   /api/drafts/{id}/revise` `{feedback, section_keys?}` (editor) → 202 {@link DraftSummary}
 * - `POST   /api/drafts/{id}/versions` `{base_version_no, sections}` (editor) → 201 {@link DraftVersion}
 *   (409 `version_conflict` when the base is no longer current)
 * - `PATCH  /api/drafts/{id}` `{title?, status?}` (editor; `final` / reopening a final draft: owner)
 * - `DELETE /api/drafts/{id}` (owner) → 204
 * - `GET    /api/drafts/{id}/versions/{n}/export.docx[?mode=filing]` (editor) → DOCX attachment (audited);
 *   `mode=review` (default) the review copy, `mode=filing` the clean court copy
 * - `GET    /api/drafts/{id}/versions/{n}/export.pdf[?mode=filing]` (editor) → the same as PDF (503
 *   `pdf_unavailable` without LibreOffice, see `Meta.pdf_export`; 503 `pdf_failed`)
 *
 * Every response goes through `features/drafts/normalize.ts`: AI output is untrusted, so enum
 * values are checked against allow-lists (they become i18n keys, colours and flags) and
 * malformed shapes degrade to empty values instead of crashing the editor.
 */
import { useMutation, useQuery, useQueryClient, type QueryClient } from '@tanstack/react-query';
import { useEffect, useRef } from 'react';
import {
  normalizeDraftDetailOrThrow,
  normalizeDraftList,
  normalizeDraftSummaryOrThrow,
  normalizeDraftVersionOrThrow,
} from '../features/drafts/normalize';
import { api, apiPath, downloadAndSave } from './client';
import type { ContentLanguage, Id, IsoDateTime, Support, UserRef, VerifiedSource } from './types';
import type { SectionKind } from './templates';

// ---------------------------------------------------------------------------------------------
// Limits mirrored from backend/verdictum/schemas/drafts.py
// ---------------------------------------------------------------------------------------------

export const MAX_DRAFT_TITLE = 300;
export const MAX_DRAFT_INSTRUCTIONS = 4000;
export const MAX_REVISION_FEEDBACK = 4000;
export const MAX_PARAGRAPH_TEXT = 20_000;
export const MAX_REVISE_SECTIONS = 20;
/** Poll interval while a draft is being generated or revised. */
export const DRAFT_POLL_INTERVAL_MS = 2000;
/** Poll interval while only batch drafts are pending: a batch takes minutes to hours, so polling slows down. */
export const BATCH_DRAFT_POLL_INTERVAL_MS = 30_000;

// ---------------------------------------------------------------------------------------------
// Types (field names mirror the backend JSON)
// ---------------------------------------------------------------------------------------------

export type DraftStatus = 'draft' | 'in_review' | 'final';
export type GenerationState = 'idle' | 'running' | 'failed';
/** `batch`: the pending generation runs through the Message Batches API (half price, up to 24 hours). */
export type GenerationMode = 'standard' | 'batch';
export type VersionSource = 'ai_generate' | 'ai_revise' | 'manual_edit';
/** Export file format and copy: the review copy (notice, comments, sources) or the clean filing copy. */
export type ExportFormat = 'docx' | 'pdf';
export type ExportMode = 'review' | 'filing';

export interface GenerationProgress {
  done: number;
  total: number;
}

export interface DraftSummary {
  id: Id;
  case_id: Id;
  title: string;
  template: { id: Id; name: string };
  status: DraftStatus;
  /** 0 until the first version exists. */
  current_version_no: number;
  generation_state: GenerationState;
  generation_progress: GenerationProgress;
  generation_error_code: string | null;
  /** How the pending generation runs; `standard` when idle. */
  generation_mode: GenerationMode;
  created_at: IsoDateTime;
  updated_at: IsoDateTime;
}

export interface DraftVersionInfo {
  version_no: number;
  source: VersionSource;
  /** Lawyer feedback that produced an `ai_revise` version. */
  feedback: string | null;
  created_at: IsoDateTime;
  created_by: UserRef | null;
}

export interface DraftParagraph {
  /** `p-<8 hex>`; stable across versions while the paragraph is kept. */
  id: string;
  text: string;
  sources: VerifiedSource[];
  support: Support;
  needs_review: boolean;
  review_note: string | null;
  /** Changed by a lawyer (manual edit). */
  edited: boolean;
}

export interface DraftSection {
  key: string;
  title: string;
  kind: SectionKind;
  paragraphs: DraftParagraph[];
  /** Gaps reported for this section (also merged into the version-level list). */
  missing_information: string[];
}

/** Review counters (spec §8 + `fixed`/`flagged` from the drafting service). */
export interface DraftReview {
  paragraphs_total: number;
  supported: number;
  unverified: number;
  no_source: number;
  /** Paragraphs of fixed (template) sections. */
  fixed: number;
  needs_review: number;
  /** Paragraphs the UI flags (needs review, or an AI paragraph without a verified source). */
  flagged: number;
}

export interface DraftContextInfo {
  included_passages: number;
  total_passages: number;
  truncated: boolean;
  /** Documents left out as possible duplicates of a document still in the case (0 for drafts before FU-36). */
  excluded_duplicates: number;
}

export interface DraftGenerationInfo {
  model: string | null;
  prompt_version: string | null;
  template_version: number | null;
  /** Language the AI wrote in; stored only for non-Hungarian drafts (null for Hungarian ones). */
  output_language: ContentLanguage | null;
}

export interface DraftContent {
  sections: DraftSection[];
  missing_information: string[];
  review: DraftReview;
  context: DraftContextInfo | null;
  generation: DraftGenerationInfo | null;
}

export interface DraftVersion extends DraftVersionInfo {
  content: DraftContent;
}

export interface DraftDetail extends DraftSummary {
  /** Newest first. */
  versions: DraftVersionInfo[];
  current: DraftVersion | null;
}

export interface CreateDraftRequest {
  template_id: Id;
  title?: string;
  instructions?: string;
}

export interface ReviseDraftRequest {
  feedback: string;
  /** Omitted: every AI section of the current version is revised. */
  section_keys?: string[];
}

export interface ParagraphEdit {
  id: string;
  /** Empty text removes the paragraph. */
  text: string;
  /**
   * `false` marks the paragraph as reviewed (ignored while it has a [[HIÁNYZÓ: …]] marker); `true`
   * flags it for review (with the note "Flagged for review by the advocate", in the draft language).
   */
  needs_review?: boolean;
}

export interface CreateVersionRequest {
  base_version_no: number;
  sections: { key: string; paragraphs: ParagraphEdit[] }[];
}

export interface UpdateDraftRequest {
  title?: string;
  status?: DraftStatus;
}

export function isGenerating(draft: Pick<DraftSummary, 'generation_state'> | null | undefined): boolean {
  return draft?.generation_state === 'running';
}

/**
 * How often to poll drafts: every 2 s while any normal generation or revision runs, every 30 s while only
 * batch drafts are pending (they take minutes to hours), not at all otherwise.
 */
export function draftPollInterval(
  drafts: readonly Pick<DraftSummary, 'generation_state' | 'generation_mode'>[] | null | undefined,
): number | false {
  const running = (drafts ?? []).filter((draft) => isGenerating(draft));
  if (running.length === 0) return false;
  return running.every((draft) => draft.generation_mode === 'batch')
    ? BATCH_DRAFT_POLL_INTERVAL_MS
    : DRAFT_POLL_INTERVAL_MS;
}

// ---------------------------------------------------------------------------------------------
// Keys and endpoints
// ---------------------------------------------------------------------------------------------

export const draftKeys = {
  list: (caseId: Id) => ['cases', caseId, 'drafts'] as const,
  detail: (draftId: Id) => ['drafts', draftId] as const,
  version: (draftId: Id, versionNo: number) => ['drafts', draftId, 'versions', versionNo] as const,
};

export const draftsApi = {
  list: async (caseId: Id, signal?: AbortSignal): Promise<DraftSummary[]> =>
    normalizeDraftList(await api.get<unknown>(apiPath`/api/cases/${caseId}/drafts`, { signal })),
  get: async (draftId: Id, signal?: AbortSignal): Promise<DraftDetail> =>
    normalizeDraftDetailOrThrow(await api.get<unknown>(apiPath`/api/drafts/${draftId}`, { signal })),
  version: async (draftId: Id, versionNo: number, signal?: AbortSignal): Promise<DraftVersion> =>
    normalizeDraftVersionOrThrow(
      await api.get<unknown>(apiPath`/api/drafts/${draftId}/versions/${versionNo}`, { signal }),
    ),
  create: async (caseId: Id, body: CreateDraftRequest): Promise<DraftSummary> =>
    normalizeDraftSummaryOrThrow(await api.post<unknown>(apiPath`/api/cases/${caseId}/drafts`, body)),
  revise: async (draftId: Id, body: ReviseDraftRequest): Promise<DraftSummary> =>
    normalizeDraftSummaryOrThrow(await api.post<unknown>(apiPath`/api/drafts/${draftId}/revise`, body)),
  createVersion: async (draftId: Id, body: CreateVersionRequest): Promise<DraftVersion> =>
    normalizeDraftVersionOrThrow(await api.post<unknown>(apiPath`/api/drafts/${draftId}/versions`, body)),
  update: async (draftId: Id, body: UpdateDraftRequest): Promise<DraftSummary> =>
    normalizeDraftSummaryOrThrow(await api.patch<unknown>(apiPath`/api/drafts/${draftId}`, body)),
  remove: (draftId: Id): Promise<void> => api.delete(apiPath`/api/drafts/${draftId}`),
  /** API path of the Word export of one version. */
  exportPath: (draftId: Id, versionNo: number): string =>
    apiPath`/api/drafts/${draftId}/versions/${versionNo}/export.docx`,
  /** Downloads the Word export (server file name, or `fallbackName`). */
  exportDocx: (draftId: Id, versionNo: number, fallbackName: string): Promise<void> =>
    downloadAndSave(draftsApi.exportPath(draftId, versionNo), fallbackName),
  /** Path of an export in `format` (the review copy in Word is {@link exportPath}; `mode` is a query parameter). */
  exportFilePath: (draftId: Id, versionNo: number, format: ExportFormat): string =>
    format === 'pdf'
      ? apiPath`/api/drafts/${draftId}/versions/${versionNo}/export.pdf`
      : draftsApi.exportPath(draftId, versionNo),
  /**
   * Downloads an export in `format` and `mode` (server file name, or `fallbackName`); the review copy is
   * requested without `mode`, as the Word export always was.
   */
  exportFile: (draftId: Id, versionNo: number, format: ExportFormat, mode: ExportMode, fallbackName: string): Promise<void> =>
    downloadAndSave(
      draftsApi.exportFilePath(draftId, versionNo, format),
      fallbackName,
      mode === 'filing' ? { mode } : undefined,
    ),
};

// ---------------------------------------------------------------------------------------------
// Cache helpers
// ---------------------------------------------------------------------------------------------

/** Applies a summary returned by a mutation to the cached detail and list. */
function applySummary(queryClient: QueryClient, summary: DraftSummary): void {
  queryClient.setQueryData<DraftDetail>(draftKeys.detail(summary.id), (current) =>
    current ? { ...current, ...summary } : current,
  );
  queryClient.setQueryData<DraftSummary[]>(draftKeys.list(summary.case_id), (current) =>
    current?.map((item) => (item.id === summary.id ? summary : item)),
  );
}

async function refreshDraft(queryClient: QueryClient, draftId: Id, caseId: Id | null): Promise<void> {
  await Promise.all([
    queryClient.invalidateQueries({ queryKey: draftKeys.detail(draftId), exact: true }),
    caseId ? queryClient.invalidateQueries({ queryKey: draftKeys.list(caseId), exact: true }) : Promise.resolve(),
  ]);
}

// ---------------------------------------------------------------------------------------------
// Hooks
// ---------------------------------------------------------------------------------------------

/** Drafts of a case; polls while any of them is being generated or revised. */
export function useCaseDrafts(caseId: Id, options: { enabled?: boolean } = {}) {
  return useQuery({
    queryKey: draftKeys.list(caseId),
    queryFn: ({ signal }) => draftsApi.list(caseId, signal),
    enabled: options.enabled ?? true,
    refetchInterval: (query) => draftPollInterval(query.state.data),
  });
}

/** One draft with its version list and current version; polls while generation runs. */
export function useDraft(draftId: Id | undefined) {
  const queryClient = useQueryClient();
  return useQuery({
    queryKey: draftKeys.detail(draftId ?? ''),
    queryFn: async ({ signal }) => {
      const detail = await draftsApi.get(draftId ?? '', signal);
      // Versions are immutable: seed the per-version cache with the current one, once. Its update time then stays
      // the moment the version reached this client (`useDraftVersionReceivedAt`), not the last poll.
      if (detail.current) {
        const versionKey = draftKeys.version(detail.id, detail.current.version_no);
        if (queryClient.getQueryData(versionKey) === undefined) queryClient.setQueryData(versionKey, detail.current);
      }
      return detail;
    },
    enabled: !!draftId,
    refetchInterval: (query) => draftPollInterval(query.state.data ? [query.state.data] : null),
  });
}

/** One (immutable) version; disabled while `versionNo` is null. */
export function useDraftVersion(draftId: Id, versionNo: number | null) {
  return useQuery({
    queryKey: draftKeys.version(draftId, versionNo ?? 0),
    queryFn: ({ signal }) => draftsApi.version(draftId, versionNo ?? 0, signal),
    enabled: versionNo !== null && versionNo > 0,
    staleTime: Infinity,
  });
}

/**
 * When a version reached this client (the update time of its cache entry; 0 when it is not cached). It never fetches:
 * the draft detail seeds the current version and `useDraftVersion` loads older ones.
 */
export function useDraftVersionReceivedAt(draftId: Id, versionNo: number | null): number {
  return useQuery({
    queryKey: draftKeys.version(draftId, versionNo ?? 0),
    queryFn: ({ signal }) => draftsApi.version(draftId, versionNo ?? 0, signal),
    enabled: false,
    staleTime: Infinity,
  }).dataUpdatedAt;
}

export function useCreateDraft(caseId: Id) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (body: CreateDraftRequest) => draftsApi.create(caseId, body),
    onSuccess: async (summary) => {
      queryClient.setQueryData<DraftSummary[]>(draftKeys.list(caseId), (current) => [
        summary,
        ...(current ?? []).filter((item) => item.id !== summary.id),
      ]);
      await Promise.all([
        queryClient.invalidateQueries({ queryKey: draftKeys.list(caseId), exact: true }),
        // Case counters (overview tab / tab badge) include the number of drafts.
        queryClient.invalidateQueries({ queryKey: ['cases', caseId], exact: true }),
      ]);
    },
  });
}

export function useReviseDraft(draftId: Id) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (body: ReviseDraftRequest) => draftsApi.revise(draftId, body),
    onSuccess: async (summary) => {
      applySummary(queryClient, summary);
      await refreshDraft(queryClient, draftId, summary.case_id);
    },
  });
}

export function useCreateDraftVersion(draftId: Id, caseId: Id | null) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (body: CreateVersionRequest) => draftsApi.createVersion(draftId, body),
    onSuccess: async (version) => {
      queryClient.setQueryData(draftKeys.version(draftId, version.version_no), version);
      queryClient.setQueryData<DraftDetail>(draftKeys.detail(draftId), (current) =>
        current
          ? {
              ...current,
              current_version_no: version.version_no,
              current: version,
              versions: [
                version,
                ...current.versions.filter((item) => item.version_no !== version.version_no),
              ].map(({ version_no, source, feedback, created_at, created_by }) => ({
                version_no,
                source,
                feedback,
                created_at,
                created_by,
              })),
            }
          : current,
      );
      await refreshDraft(queryClient, draftId, caseId);
    },
  });
}

export function useUpdateDraft(draftId: Id) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (body: UpdateDraftRequest) => draftsApi.update(draftId, body),
    onSuccess: async (summary) => {
      applySummary(queryClient, summary);
      await refreshDraft(queryClient, draftId, summary.case_id);
    },
  });
}

/**
 * Deletes a draft. Its cached detail is dropped when the component that deleted it unmounts (the
 * editor leaves for the case's drafts list), so the old address then shows "not found". Dropping it
 * while the editor was still mounted made the editor read the deleted draft once more (a 404 in
 * the browser console, found in the UI check of 2026-10-27).
 */
export function useDeleteDraft(draftId: Id, caseId: Id) {
  const queryClient = useQueryClient();
  const deleted = useRef(false);
  useEffect(
    () => () => {
      if (deleted.current) queryClient.removeQueries({ queryKey: draftKeys.detail(draftId) });
    },
    [queryClient, draftId],
  );
  return useMutation({
    mutationFn: () => draftsApi.remove(draftId),
    onSuccess: async () => {
      deleted.current = true;
      await queryClient.cancelQueries({ queryKey: draftKeys.detail(draftId) });
      queryClient.setQueryData<DraftSummary[]>(draftKeys.list(caseId), (current) =>
        current?.filter((item) => item.id !== draftId),
      );
      await Promise.all([
        queryClient.invalidateQueries({ queryKey: draftKeys.list(caseId), exact: true }),
        queryClient.invalidateQueries({ queryKey: ['cases', caseId], exact: true }),
      ]);
    },
  });
}
