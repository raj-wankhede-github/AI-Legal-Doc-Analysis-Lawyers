/** Background jobs of the firm (`/api/admin/jobs`): the list and the retry of a failed job. */
import { keepPreviousData, useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { api, apiPath } from '../client';
import type { Id, IsoDateTime, Paginated, UserRef } from '../types';
import { adminKeys } from './keys';

export type JobStatus = 'queued' | 'running' | 'succeeded' | 'failed';
export const JOB_STATUSES: readonly JobStatus[] = ['queued', 'running', 'failed', 'succeeded'];

/**
 * What a job works on, looked up in the firm: a document (`label` its file name), a draft (its title) or an
 * analysis run (its step code). `deleted` (with `label` null) when it no longer exists.
 */
export interface AdminJobSubject {
  kind: 'document' | 'draft' | 'analysis';
  id: Id | null;
  label: string | null;
  deleted: boolean;
}

export interface AdminJob {
  id: Id;
  kind: string;
  status: JobStatus;
  attempts: number;
  max_attempts: number;
  /** `"code: short message"`; never contains secrets or document text. */
  last_error: string | null;
  case_id: Id | null;
  run_after?: IsoDateTime | null;
  created_at: IsoDateTime;
  finished_at: IsoDateTime | null;
  /** The case's title (null without a case). */
  case_title?: string | null;
  /** The document, draft or analysis the job works on (null for a job without one, e.g. a budget alert). */
  subject?: AdminJobSubject | null;
  /** The user who started the work (null when not known). */
  started_by?: UserRef | null;
}

export interface JobsQuery {
  status?: JobStatus;
  limit: number;
  offset: number;
}

export const jobsApi = {
  jobs: (query: JobsQuery, signal?: AbortSignal) =>
    api.get<Paginated<AdminJob>>('/api/admin/jobs', {
      signal,
      query: { status: query.status, limit: query.limit, offset: query.offset },
    }),
  retryJob: (jobId: Id) => api.post<AdminJob>(apiPath`/api/admin/jobs/${jobId}/retry`),
};

/** Polling interval while the visible page contains queued or running jobs. */
export const JOBS_POLL_INTERVAL_MS = 5_000;

export function useAdminJobs(query: JobsQuery) {
  return useQuery({
    queryKey: adminKeys.jobs(query),
    queryFn: ({ signal }) => jobsApi.jobs(query, signal),
    placeholderData: keepPreviousData,
    refetchInterval: (current) =>
      current.state.data?.items.some((job) => job.status === 'queued' || job.status === 'running')
        ? JOBS_POLL_INTERVAL_MS
        : false,
  });
}

export function useRetryJob() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (jobId: Id) => jobsApi.retryJob(jobId),
    onSettled: () => queryClient.invalidateQueries({ queryKey: adminKeys.jobsAll }),
  });
}
