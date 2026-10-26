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
import type { CaseRole, ContentLanguage, Id, IsoDateTime, Paginated, UserRef } from './types';

// ---------------------------------------------------------------------------------------------
// Types (field names mirror the backend JSON)
// ---------------------------------------------------------------------------------------------

export type CaseStatus = 'open' | 'closed' | 'archived';
export const CASE_STATUSES: readonly CaseStatus[] = ['open', 'closed', 'archived'];

export function isCaseStatus(value: unknown): value is CaseStatus {
  return typeof value === 'string' && (CASE_STATUSES as readonly string[]).includes(value);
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

/** `GET /api/cases/{id}`. */
export interface CaseDetail extends CaseSummary {
  opposing_party: string | null;
  description: string | null;
  created_by: UserRef | null;
  members: CaseMember[];
  counts: CaseCounts;
}

export interface CaseListParams {
  status?: CaseStatus;
  q?: string;
  limit?: number;
  offset?: number;
}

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
      await queryClient.invalidateQueries({ queryKey: caseKeys.lists() });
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
