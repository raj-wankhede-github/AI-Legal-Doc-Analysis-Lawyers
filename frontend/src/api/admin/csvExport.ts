/**
 * The CSV exports of the admin console (the audit log, the AI usage), shared by their area modules.
 *
 * An export is a plain GET (cookies + SameSite=Strict); it is downloaded through `fetch` rather than
 * by following the link, so errors (rate limit, expired session) are reported in the UI.
 */
import { apiFetch, parseContentDispositionFilename, type QueryParams } from '../client';

export interface CsvExportResult {
  /** True when the server capped the export (`X-Export-Truncated: true`). */
  truncated: boolean;
  /** Number of matching rows reported by the server (`X-Total-Count`), when present. */
  total: number | null;
}

/**
 * Downloads the CSV at `path` with `query` and hands it to `save` (default name `fallbackFilename`
 * when the server names none). Throws `ApiError` on failure so the caller can show a translated message.
 */
export async function downloadCsvExport(
  path: string,
  query: QueryParams,
  fallbackFilename: string,
  save: (blob: Blob, filename: string) => void,
): Promise<CsvExportResult> {
  const response = await apiFetch(path, { method: 'GET', query, timeoutMs: 0 });
  const blob = await response.blob();
  const filename = parseContentDispositionFilename(response.headers.get('Content-Disposition')) ?? fallbackFilename;
  save(blob, filename.toLowerCase().endsWith('.csv') ? filename : `${filename}.csv`);
  const totalHeader = Number(response.headers.get('X-Total-Count'));
  return {
    truncated: response.headers.get('X-Export-Truncated') === 'true',
    total: Number.isFinite(totalHeader) && response.headers.has('X-Total-Count') ? totalHeader : null,
  };
}
