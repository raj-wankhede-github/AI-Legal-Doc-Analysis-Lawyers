/**
 * The audit log (`/api/admin/audit`) and its CSV export.
 *
 * The CSV export is a plain GET (cookies + SameSite=Strict); it is downloaded through
 * {@link downloadAuditCsv} so errors (rate limit, expired session) are reported in the UI.
 */
import { keepPreviousData, useQuery } from '@tanstack/react-query';
import { api, apiFetch, buildQuery, parseContentDispositionFilename, type QueryParams } from '../client';
import type { Id, IsoDate, IsoDateTime, Paginated, UserRef } from '../types';
import { adminKeys } from './keys';

export interface AuditEntry {
  id: Id;
  created_at: IsoDateTime;
  action: string;
  actor: UserRef | null;
  target_type: string | null;
  target_id: string | null;
  case_id: Id | null;
  ip: string | null;
  details: Record<string, unknown> | null;
}

/** Audit log filters (all optional; dates are inclusive UTC days). */
export interface AuditFilters {
  /** Case-insensitive action prefix, e.g. `auth.`. */
  action?: string;
  actor_id?: Id;
  from?: IsoDate;
  to?: IsoDate;
}

export interface AuditQuery extends AuditFilters {
  limit: number;
  offset: number;
}

export interface AuditExportResult {
  /** True when the server capped the export (`X-Export-Truncated: true`). */
  truncated: boolean;
  /** Number of matching rows reported by the server (`X-Total-Count`), when present. */
  total: number | null;
}

export const AUDIT_EXPORT_PATH = '/api/admin/audit/export.csv';

function auditFilterParams(filters: AuditFilters): QueryParams {
  return { action: filters.action, actor_id: filters.actor_id, from: filters.from, to: filters.to };
}

/** Relative URL of the CSV export for the given filters (used as the link `href`). */
export function auditExportUrl(filters: AuditFilters): string {
  return AUDIT_EXPORT_PATH + buildQuery(auditFilterParams(filters));
}

export const auditApi = {
  audit: (query: AuditQuery, signal?: AbortSignal) =>
    api.get<Paginated<AuditEntry>>('/api/admin/audit', {
      signal,
      query: { ...auditFilterParams(query), limit: query.limit, offset: query.offset },
    }),
};

/**
 * Downloads the audit CSV for the given filters and hands it to `save` (default: browser
 * download). Throws `ApiError` on failure so the caller can show a translated message.
 */
export async function downloadAuditCsv(
  filters: AuditFilters,
  save: (blob: Blob, filename: string) => void,
): Promise<AuditExportResult> {
  const response = await apiFetch(AUDIT_EXPORT_PATH, {
    method: 'GET',
    query: auditFilterParams(filters),
    timeoutMs: 0,
  });
  const blob = await response.blob();
  const filename =
    parseContentDispositionFilename(response.headers.get('Content-Disposition')) ?? 'verdictum-audit.csv';
  save(blob, filename.toLowerCase().endsWith('.csv') ? filename : `${filename}.csv`);
  const totalHeader = Number(response.headers.get('X-Total-Count'));
  return {
    truncated: response.headers.get('X-Export-Truncated') === 'true',
    total: Number.isFinite(totalHeader) && response.headers.has('X-Total-Count') ? totalHeader : null,
  };
}

export function useAuditLog(query: AuditQuery | null) {
  return useQuery({
    queryKey: adminKeys.audit(query ?? { limit: 0, offset: 0 }),
    queryFn: ({ signal }) => {
      if (!query) throw new Error('useAuditLog: query is required');
      return auditApi.audit(query, signal);
    },
    enabled: query !== null,
    placeholderData: keepPreviousData,
  });
}
