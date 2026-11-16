/**
 * Cases and case membership endpoints (spec §5 "Cases") plus React Query hooks.
 *
 * Authorization is enforced by the API (404 for cases the user cannot see, 403 for an
 * insufficient case role); the UI only hides actions the user cannot perform.
 */
import {
  keepPreviousData,
  useMutation,
  useQuery,
  useQueryClient,
  type QueryClient,
} from '@tanstack/react-query';
import { api, apiPath } from './client';
import type { CaseRole, ContentLanguage, Id, IsoDate, IsoDateTime, Paginated, UserRef } from './types';

// ---------------------------------------------------------------------------------------------
// Types (field names mirror the backend JSON)
// ---------------------------------------------------------------------------------------------

export type CaseStatus = 'open' | 'closed' | 'archived';
export const CASE_STATUSES: readonly CaseStatus[] = ['open', 'closed', 'archived'];

export function isCaseStatus(value: unknown): value is CaseStatus {
  return typeof value === 'string' && (CASE_STATUSES as readonly string[]).includes(value);
}

/**
 * The first hearing of a case from today on (India profile; `null` elsewhere and when none is
 * scheduled): the court's local day and, when known, its time `HH:MM`.
 */
export interface NextHearing {
  id: Id;
  hearing_date: IsoDate;
  hearing_time: string | null;
}

/** Row of `GET /api/cases`. `my_role` is `null` for firm admins who are not members. */
export interface CaseSummary {
  id: Id;
  title: string;
  reference_no: string | null;
  case_type: string;
  procedural_stage: string;
  status: CaseStatus;
  client_name: string | null;
  my_role: CaseRole | null;
  document_count: number;
  /**
   * Case language: the default language of new documents and, in India-profile firms, the language
   * of AI answers (one of the firm's output languages; always `hu` in Hungarian firms).
   */
  content_language: ContentLanguage;
  next_hearing: NextHearing | null;
  created_at: IsoDateTime;
  updated_at: IsoDateTime;
}

export interface CaseMember {
  user: UserRef;
  role: CaseRole;
}

export interface CaseCounts {
  documents: number;
  analyses: number;
  drafts: number;
  questions: number;
}

/** Court details of a case (India profile; always `null` in Hungarian firms). */
export interface CourtDetails {
  court_name: string | null;
  court_case_number: string | null;
  /** The 16-character CNR number of eCourts, in capitals without separators. */
  cnr_number: string | null;
  judge_name: string | null;
  court_hall: string | null;
  filing_date: IsoDate | null;
  opposing_advocate: string | null;
}

export type CourtField = keyof CourtDetails;

export const COURT_FIELDS: readonly CourtField[] = [
  'court_name',
  'court_case_number',
  'cnr_number',
  'judge_name',
  'court_hall',
  'filing_date',
  'opposing_advocate',
];

/** `GET /api/cases/{id}`. */
export interface CaseDetail extends CaseSummary, CourtDetails {
  opposing_party: string | null;
  description: string | null;
  created_by: UserRef | null;
  members: CaseMember[];
  counts: CaseCounts;
}

/**
 * Sort keys of `GET /api/cases` (`?sort=`). `next_hearing` (soonest first, cases without one last) exists only in
 * firms with a hearing diary (India); the server refuses it elsewhere.
 */
export type CaseSort = 'updated' | 'title' | 'reference_no' | 'client' | 'case_type' | 'stage' | 'next_hearing';
export const CASE_SORTS: readonly CaseSort[] = [
  'updated',
  'title',
  'reference_no',
  'client',
  'case_type',
  'stage',
  'next_hearing',
];
export type SortOrder = 'asc' | 'desc';

export function isCaseSort(value: unknown): value is CaseSort {
  return typeof value === 'string' && (CASE_SORTS as readonly string[]).includes(value);
}

/** The order a sort key starts with (and the server's default for it): newest first by last change, else ascending. */
export function defaultSortOrder(sort: CaseSort): SortOrder {
  return sort === 'updated' ? 'desc' : 'asc';
}

export interface CaseListParams {
  status?: CaseStatus;
  q?: string;
  /** Only the caller's own cases, for a firm admin too (who otherwise sees every case of the firm). */
  mine?: boolean;
  /** Case type and procedural stage filters (taxonomy keys). */
  case_type?: string;
  stage?: string;
  /** Default: `updated`, newest first. */
  sort?: CaseSort;
  /** Default: the sort key's own order ({@link defaultSortOrder}). */
  order?: SortOrder;
  limit?: number;
  offset?: number;
}

/** Largest page `GET /api/cases` serves (`limit` 1–200). */
export const CASE_LIST_MAX_LIMIT = 200;

export interface CreateCaseRequest {
  title: string;
  reference_no?: string;
  case_type: string;
  procedural_stage: string;
  client_name?: string;
  opposing_party?: string;
  description?: string;
  /** Omitted: the firm's default content language. */
  content_language?: ContentLanguage;
  court_name?: string;
  court_case_number?: string;
  cnr_number?: string;
  judge_name?: string;
  court_hall?: string;
  filing_date?: IsoDate;
  opposing_advocate?: string;
}

/** Partial update (owner). `null` clears an optional field. */
export interface UpdateCaseRequest {
  title?: string;
  reference_no?: string | null;
  case_type?: string;
  procedural_stage?: string;
  client_name?: string | null;
  opposing_party?: string | null;
  description?: string | null;
  status?: CaseStatus;
  content_language?: ContentLanguage;
  court_name?: string | null;
  court_case_number?: string | null;
  cnr_number?: string | null;
  judge_name?: string | null;
  court_hall?: string | null;
  filing_date?: IsoDate | null;
  opposing_advocate?: string | null;
}

export interface AddMemberRequest {
  user_id: Id;
  role: CaseRole;
}

export interface UpdateMemberRequest {
  role: CaseRole;
}

// ---------------------------------------------------------------------------------------------
// Query keys
// ---------------------------------------------------------------------------------------------

export const caseKeys = {
  all: ['cases'] as const,
  lists: () => ['cases', 'list'] as const,
  list: (params: CaseListParams) => ['cases', 'list', params] as const,
  detail: (caseId: string) => ['cases', caseId] as const,
};

// ---------------------------------------------------------------------------------------------
// Endpoint functions
// ---------------------------------------------------------------------------------------------

export const casesApi = {
  list: (params: CaseListParams, signal?: AbortSignal) =>
    api.get<Paginated<CaseSummary>>('/api/cases', {
      query: {
        status: params.status,
        q: params.q?.trim() || undefined,
        mine: params.mine ? true : undefined,
        case_type: params.case_type || undefined,
        stage: params.stage || undefined,
        sort: params.sort,
        order: params.order,
        limit: params.limit,
        offset: params.offset,
      },
      signal,
    }),
  get: (caseId: string, signal?: AbortSignal) => api.get<CaseDetail>(apiPath`/api/cases/${caseId}`, { signal }),
  create: (body: CreateCaseRequest) => api.post<CaseDetail>('/api/cases', body),
  update: (caseId: string, body: UpdateCaseRequest) => api.patch<CaseDetail>(apiPath`/api/cases/${caseId}`, body),
  remove: (caseId: string) => api.delete(apiPath`/api/cases/${caseId}`),
  addMember: (caseId: string, body: AddMemberRequest) =>
    api.post<CaseMember>(apiPath`/api/cases/${caseId}/members`, body),
  updateMember: (caseId: string, userId: string, body: UpdateMemberRequest) =>
    api.patch<CaseMember>(apiPath`/api/cases/${caseId}/members/${userId}`, body),
  removeMember: (caseId: string, userId: string) =>
    api.delete(apiPath`/api/cases/${caseId}/members/${userId}`),
};

// ---------------------------------------------------------------------------------------------
// Cache helpers
// ---------------------------------------------------------------------------------------------

/**
 * Refreshes the case header/overview (exact key, so the documents/analyses sub-queries under
 * `['cases', caseId, …]` are not refetched) and every case list.
 */
export async function invalidateCase(queryClient: QueryClient, caseId: string): Promise<void> {
  await Promise.all([
    queryClient.invalidateQueries({ queryKey: caseKeys.detail(caseId), exact: true }),
    queryClient.invalidateQueries({ queryKey: caseKeys.lists() }),
  ]);
}

// ---------------------------------------------------------------------------------------------
// Hooks
// ---------------------------------------------------------------------------------------------

export function useCases(params: CaseListParams, options: { enabled?: boolean } = {}) {
  return useQuery({
    queryKey: caseKeys.list(params),
    queryFn: ({ signal }) => casesApi.list(params, signal),
    placeholderData: keepPreviousData,
    enabled: options.enabled ?? true,
  });
}

/** At most this many pages of 200 (10,000 cases) are read for the dashboard counts. */
const MY_OPEN_CASES_MAX_PAGES = 50;

/**
 * Every open case the user is a member of (`?mine=true`, so a firm admin gets only their own
 * cases), read page by page with the largest page size. `total` is the server's count, exact even
 * past the page cap; `items` (newest activity first) carry the document counts.
 */
export async function fetchMyOpenCases(signal?: AbortSignal): Promise<Paginated<CaseSummary>> {
  const items: CaseSummary[] = [];
  let total = 0;
  for (let page = 0; page < MY_OPEN_CASES_MAX_PAGES; page += 1) {
    const result = await casesApi.list(
      { status: 'open', mine: true, limit: CASE_LIST_MAX_LIMIT, offset: page * CASE_LIST_MAX_LIMIT },
      signal,
    );
    items.push(...result.items);
    total = result.total;
    if (result.items.length < CASE_LIST_MAX_LIMIT || items.length >= total) break;
  }
  return { items, total };
}

/** The dashboard's open cases of the user (see {@link fetchMyOpenCases}); refreshed with every case list. */
export function useMyOpenCases() {
  return useQuery({
    queryKey: [...caseKeys.lists(), 'mine-open'] as const,
    queryFn: ({ signal }) => fetchMyOpenCases(signal),
  });
}

export function useCase(caseId: string | undefined) {
  return useQuery({
    queryKey: caseKeys.detail(caseId ?? ''),
    queryFn: ({ signal }) => casesApi.get(caseId ?? '', signal),
    enabled: !!caseId,
  });
}

export function useCreateCase() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (body: CreateCaseRequest) => casesApi.create(body),
    onSuccess: async (created) => {
      queryClient.setQueryData(caseKeys.detail(created.id), created);
      await queryClient.invalidateQueries({ queryKey: caseKeys.lists() });
    },
  });
}

export function useUpdateCase(caseId: string) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (body: UpdateCaseRequest) => casesApi.update(caseId, body),
    onSuccess: async (updated) => {
      queryClient.setQueryData(caseKeys.detail(caseId), updated);
      await invalidateCase(queryClient, caseId);
    },
  });
}

export function useDeleteCase(caseId: string) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: () => casesApi.remove(caseId),
    onSuccess: async () => {
      await queryClient.cancelQueries({ queryKey: caseKeys.detail(caseId) });
      queryClient.removeQueries({ queryKey: caseKeys.detail(caseId) });
      await Promise.all([
        queryClient.invalidateQueries({ queryKey: caseKeys.lists() }),
        // The search across the user's cases (`documentKeys.searchAllPrefix`) may hold hits of the deleted case.
        queryClient.invalidateQueries({ queryKey: ['search-all'] }),
      ]);
    },
  });
}

export function useAddCaseMember(caseId: string) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (body: AddMemberRequest) => casesApi.addMember(caseId, body),
    onSuccess: () => invalidateCase(queryClient, caseId),
  });
}

export function useUpdateCaseMember(caseId: string) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: ({ userId, role }: { userId: string; role: CaseRole }) =>
      casesApi.updateMember(caseId, userId, { role }),
    onSuccess: () => invalidateCase(queryClient, caseId),
  });
}

export function useRemoveCaseMember(caseId: string) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (userId: string) => casesApi.removeMember(caseId, userId),
    onSuccess: () => invalidateCase(queryClient, caseId),
  });
}
