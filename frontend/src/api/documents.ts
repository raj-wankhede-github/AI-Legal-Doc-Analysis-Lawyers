/**
 * Documents, pages and case search endpoints (spec §5 "Documents & search") plus hooks.
 *
 * Uploads use `XMLHttpRequest` so the UI can show per-file progress (fetch has no upload
 * progress events). The request follows the same security rules as `client.ts`: the path is
 * built with `apiPath`, the headers the client manages (`X-CSRF-Token` from the `vd_csrf` cookie,
 * `X-Verdictum-User`) come from `managedHeaders`, errors are normalised into `ApiError` and raise the
 * same auth events (`dispatchApiErrorEvents`: session loss, `409 account_changed`).
 */
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import {
  api,
  ApiError,
  apiPath,
  dispatchApiErrorEvents,
  hasErrorCode,
  managedHeaders,
  parseErrorResponse,
  REQUEST_ID_HEADER,
} from './client';
import { caseKeys } from './cases';
import { isContentLanguage, type ContentLanguage, type Id, type IsoDateTime, type UserRef } from './types';

// ---------------------------------------------------------------------------------------------
// Types (field names mirror the backend JSON)
// ---------------------------------------------------------------------------------------------

export type DocumentStatus = 'uploaded' | 'processing' | 'ready' | 'failed';
export type PageMethod = 'text' | 'ocr' | 'vision' | 'docx';

/** Statuses that mean ingestion is still running (the UI polls while any is present). */
export const DOCUMENT_PENDING_STATUSES: readonly string[] = ['uploaded', 'processing'];

/** `Document` in the API contract (named `CaseDocument` to avoid the DOM `Document` type). */
export interface CaseDocument {
  id: Id;
  case_id: Id;
  filename: string;
  mime_type: string;
  size_bytes: number;
  status: DocumentStatus;
  error_code: string | null;
  warnings: string[];
  page_count: number | null;
  ocr_used: boolean;
  created_at: IsoDateTime;
  processed_at: IsoDateTime | null;
  uploaded_by: UserRef | null;
  /**
   * Language chosen at upload: decides the OCR models, the stored page labels and the search
   * configuration. Changed only with `PATCH /api/documents/{id}` (the document is processed again).
   */
  content_language: ContentLanguage;
  /**
   * Language detected in the extracted text (`null`: not sure). A clear disagreement with
   * `content_language` comes with the warning `language_mismatch`; the language never changes by itself.
   */
  detected_language: ContentLanguage | null;
}

export interface DocumentPageInfo {
  page_no: number;
  label: string;
  method: PageMethod;
  ocr_confidence: number | null;
  char_count: number;
}

/** `GET /api/documents/{id}`. */
export interface DocumentDetail extends CaseDocument {
  pages: DocumentPageInfo[];
}

/** Chunk boundaries within a page (offsets into the page `text`, half-open). */
export interface PageChunk {
  id: Id;
  chunk_index: number;
  char_start: number;
  char_end: number;
  /**
   * Only when the page was asked for with a search query (`?q=`): the `[start, end)` spans of the words the
   * search matches in this passage, as offsets into the page `text`, computed by the server's search matching.
   */
  matches?: [number, number][];
}

/** `GET /api/documents/{id}/pages/{page_no}`. */
export interface DocumentPageText {
  page_no: number;
  label: string;
  method: PageMethod;
  ocr_confidence: number | null;
  text: string;
  chunks: PageChunk[];
}

export interface SearchHit {
  chunk_id: Id;
  document_id: Id;
  filename: string;
  page_no: number;
  label: string;
  /** Plain text (never HTML). */
  snippet: string;
  /** `[start, end)` offsets into `snippet`. */
  highlights: [number, number][];
  score: number;
  /** Content language of the passage (its document's language), for `lang` on the snippet. */
  language: ContentLanguage;
}

export interface SearchResponse {
  items: SearchHit[];
  /**
   * Query words that were not searched because they are too common (stopwords such as "the"), as typed.
   * Optional: older servers do not send it.
   */
  ignored_words?: string[];
}

/** The case of a hit of `GET /api/search`. */
export interface SearchHitCase {
  id: Id;
  title: string;
  reference_no: string | null;
  status: 'open' | 'closed' | 'archived';
}

/** A hit of `GET /api/search`: a case search hit with its case. */
export interface SearchAllHit extends SearchHit {
  case: SearchHitCase;
}

/** `GET /api/search`: the best hits across the documents of the user's cases, best first (no total). */
export interface SearchAllResponse {
  items: SearchAllHit[];
  ignored_words?: string[];
}

/** Server-side limits mirrored for client-side validation (the server stays authoritative). */
export const SEARCH_MIN_LENGTH = 2;
export const SEARCH_MAX_LENGTH = 200;
/**
 * Hits shown per search. One more is requested ({@link SEARCH_FETCH_LIMIT}), so the list can say that
 * more passages match than are shown (the API returns no total).
 */
export const SEARCH_LIMIT = 20;
export const SEARCH_FETCH_LIMIT = SEARCH_LIMIT + 1;
/** Hits shown by the search across the user's cases; one more is requested, as for a case search. */
export const SEARCH_ALL_LIMIT = 30;
export const SEARCH_ALL_FETCH_LIMIT = SEARCH_ALL_LIMIT + 1;
export const DOCUMENT_POLL_INTERVAL_MS = 2_000;

// ---------------------------------------------------------------------------------------------
// Query keys
// ---------------------------------------------------------------------------------------------

export const documentKeys = {
  list: (caseId: string) => ['cases', caseId, 'documents'] as const,
  detail: (documentId: string) => ['documents', documentId] as const,
  /**
   * One page of one processing run. `processedAt` is the document's `processed_at`: ingestion sets it whenever it
   * stores new pages (a language change, a retried job), so text cached for an earlier run is never shown for a
   * newer one, in this tab or after another tab or user had the document processed again.
   */
  page: (documentId: string, pageNo: number, processedAt: string | null, q = '') =>
    ['documents', documentId, 'pages', pageNo, processedAt, q] as const,
  search: (caseId: string, q: string) => ['cases', caseId, 'search', q] as const,
  /** The search across the user's cases (`GET /api/search`); `searchAllPrefix` matches every query of it. */
  searchAll: (q: string) => ['search-all', q] as const,
  searchAllPrefix: ['search-all'] as const,
};

// ---------------------------------------------------------------------------------------------
// Upload
// ---------------------------------------------------------------------------------------------

export interface UploadOptions {
  /** Called with the uploaded fraction (0–1) as the request body is sent. */
  onProgress?: (fraction: number) => void;
  signal?: AbortSignal;
  /**
   * Content language of the document (multipart field `language`). Sent only when it is a known
   * content language; without it the server uses the case language.
   */
  language?: string | null;
  /**
   * The user the upload is made for (`X-Verdictum-User`), captured when the file was queued (`null`: none);
   * default: the user the tab shows now. Once the browser has switched to another account, the server refuses the
   * upload with `409 account_changed`, so a queued file is never stored as another account.
   */
  expectedUserId?: string | null;
}

function abortError(): DOMException {
  return new DOMException('Upload aborted', 'AbortError');
}

/** Converts a finished non-2xx XHR into an `ApiError` using the shared envelope parser. */
async function xhrError(xhr: XMLHttpRequest): Promise<ApiError> {
  const status = xhr.status;
  if (status < 200 || status > 599) {
    return new ApiError({ status: 0, code: 'network_error', message: 'Network request failed' });
  }
  const headers = new Headers();
  for (const name of ['Content-Type', REQUEST_ID_HEADER, 'Retry-After']) {
    const value = xhr.getResponseHeader(name);
    if (value) headers.set(name, value);
  }
  const nullBodyStatus = status === 204 || status === 205 || status === 304;
  const body = !nullBodyStatus && typeof xhr.responseText === 'string' && xhr.responseText ? xhr.responseText : null;
  return parseErrorResponse(new Response(body, { status, headers }));
}

function uploadWithXhr<T>(path: string, form: FormData, options: UploadOptions): Promise<T> {
  const { onProgress, signal, expectedUserId } = options;
  return new Promise<T>((resolve, reject) => {
    if (signal?.aborted) {
      reject(abortError());
      return;
    }
    const xhr = new XMLHttpRequest();
    const onAbortSignal = (): void => xhr.abort();
    const cleanup = (): void => signal?.removeEventListener('abort', onAbortSignal);

    xhr.open('POST', path, true);
    xhr.withCredentials = true;
    xhr.responseType = 'text';
    xhr.setRequestHeader('Accept', 'application/json');
    for (const [name, value] of Object.entries(managedHeaders('POST', { expectedUserId }))) {
      xhr.setRequestHeader(name, value);
    }

    xhr.upload.onprogress = (event: ProgressEvent) => {
      if (event.lengthComputable && event.total > 0) onProgress?.(Math.min(1, event.loaded / event.total));
    };
    xhr.onload = () => {
      cleanup();
      if (xhr.status >= 200 && xhr.status < 300) {
        onProgress?.(1);
        try {
          resolve(JSON.parse(xhr.responseText) as T);
        } catch {
          reject(
            new ApiError({
              status: xhr.status,
              code: 'unknown',
              message: 'Malformed JSON response',
              requestId: xhr.getResponseHeader(REQUEST_ID_HEADER),
            }),
          );
        }
        return;
      }
      void xhrError(xhr).then((error) => {
        dispatchApiErrorEvents(error, path);
        reject(error);
      });
    };
    xhr.onerror = () => {
      cleanup();
      reject(new ApiError({ status: 0, code: 'network_error', message: 'Network request failed' }));
    };
    xhr.ontimeout = () => {
      cleanup();
      reject(new ApiError({ status: 0, code: 'timeout', message: 'Request timed out' }));
    };
    xhr.onabort = () => {
      cleanup();
      reject(abortError());
    };
    signal?.addEventListener('abort', onAbortSignal, { once: true });
    xhr.send(form);
  });
}

/**
 * `POST /api/cases/{id}/documents` (multipart field `file`) with upload progress.
 *
 * Falls back to the fetch-based client when `XMLHttpRequest` is unavailable. If the server's
 * Origin check rejects the XHR (`origin_rejected` is raised by middleware before the upload is
 * processed, so nothing was stored), the upload is retried once through the fetch client, which
 * pins `referrerPolicy: 'same-origin'`.
 */
export async function uploadDocument(caseId: string, file: File, options: UploadOptions = {}): Promise<CaseDocument> {
  const path = apiPath`/api/cases/${caseId}/documents`;
  const form = new FormData();
  form.append('file', file, file.name);
  if (isContentLanguage(options.language)) form.append('language', options.language);
  const fetchOptions = { signal: options.signal, expectedUserId: options.expectedUserId };
  if (typeof XMLHttpRequest === 'undefined') {
    const created = await api.upload<CaseDocument>(path, form, fetchOptions);
    options.onProgress?.(1);
    return created;
  }
  try {
    return await uploadWithXhr<CaseDocument>(path, form, options);
  } catch (error) {
    if (error instanceof ApiError && error.code === 'origin_rejected' && !options.signal?.aborted) {
      const created = await api.upload<CaseDocument>(path, form, fetchOptions);
      options.onProgress?.(1);
      return created;
    }
    throw error;
  }
}

// ---------------------------------------------------------------------------------------------
// Endpoint functions
// ---------------------------------------------------------------------------------------------

export const documentsApi = {
  list: (caseId: string, signal?: AbortSignal) =>
    api.get<CaseDocument[]>(apiPath`/api/cases/${caseId}/documents`, { signal }),
  get: (documentId: string, signal?: AbortSignal) =>
    api.get<DocumentDetail>(apiPath`/api/documents/${documentId}`, { signal }),
  /** A page's text and passages; with `q` (a search hit's query) each passage also carries its search `matches`. */
  page: (documentId: string, pageNo: number, signal?: AbortSignal, q?: string) =>
    api.get<DocumentPageText>(apiPath`/api/documents/${documentId}/pages/${pageNo}`, {
      query: q ? { q } : undefined,
      signal,
    }),
  remove: (documentId: string) => api.delete(apiPath`/api/documents/${documentId}`),
  /**
   * `PATCH /api/documents/{id}`: process the document again in another content language (OCR,
   * page labels, search). 409 `conflict` while it is being processed.
   */
  updateLanguage: (documentId: string, contentLanguage: ContentLanguage) =>
    api.patch<CaseDocument>(apiPath`/api/documents/${documentId}`, { content_language: contentLanguage }),
  filePath: (documentId: string) => apiPath`/api/documents/${documentId}/file`,
  search: (caseId: string, q: string, signal?: AbortSignal) =>
    api.get<SearchResponse>(apiPath`/api/cases/${caseId}/search`, {
      query: { q, limit: SEARCH_FETCH_LIMIT },
      signal,
    }),
  /** `GET /api/search`: the documents of every case the user is a member of. */
  searchAll: (q: string, signal?: AbortSignal) =>
    api.get<SearchAllResponse>('/api/search', { query: { q, limit: SEARCH_ALL_FETCH_LIMIT }, signal }),
  upload: uploadDocument,
};

// ---------------------------------------------------------------------------------------------
// Hooks
// ---------------------------------------------------------------------------------------------

/**
 * True for the `409 conflict` of a document that is being processed (a concurrent request or the worker), not for
 * the other 409s: `account_changed` (the browser switched to another account) says nothing about the document.
 */
export function isDocumentBusy(error: unknown): error is ApiError {
  return hasErrorCode(error, 'conflict') && error.status === 409;
}

export function hasPendingDocuments(documents: readonly Pick<CaseDocument, 'status'>[] | undefined): boolean {
  return !!documents?.some((document) => DOCUMENT_PENDING_STATUSES.includes(document.status));
}

/** Case documents; polls every 2 s while any document is still being processed. */
export function useCaseDocuments(caseId: string, options: { enabled?: boolean } = {}) {
  return useQuery({
    queryKey: documentKeys.list(caseId),
    queryFn: ({ signal }) => documentsApi.list(caseId, signal),
    enabled: (options.enabled ?? true) && !!caseId,
    refetchInterval: (query) => (hasPendingDocuments(query.state.data) ? DOCUMENT_POLL_INTERVAL_MS : false),
  });
}

/** Document metadata + page list; polls while ingestion is running. */
export function useDocument(documentId: string | undefined) {
  return useQuery({
    queryKey: documentKeys.detail(documentId ?? ''),
    queryFn: ({ signal }) => documentsApi.get(documentId ?? '', signal),
    enabled: !!documentId,
    refetchInterval: (query) =>
      query.state.data && DOCUMENT_PENDING_STATUSES.includes(query.state.data.status)
        ? DOCUMENT_POLL_INTERVAL_MS
        : false,
  });
}

/**
 * Text and chunk boundaries of one page of a processed document. The text of one processing run never changes, so
 * it is cached per run (`processed_at`, see `documentKeys.page`): when the document is processed again, the new
 * `processed_at` of its detail selects a new cache entry and the new text is fetched.
 */
export function useDocumentPage(
  document: Pick<CaseDocument, 'id' | 'processed_at'> | undefined,
  pageNo: number | null,
  enabled = true,
  /** A search query whose matches the passages should carry (`?q=` of a search hit); empty: none. */
  q = '',
) {
  const documentId = document?.id ?? '';
  return useQuery({
    queryKey: documentKeys.page(documentId, pageNo ?? 0, document?.processed_at ?? null, q),
    queryFn: ({ signal }) => documentsApi.page(documentId, pageNo ?? 0, signal, q || undefined),
    enabled: enabled && !!documentId && pageNo !== null && pageNo > 0,
    staleTime: 5 * 60_000,
  });
}

/** Full-text search within a case; disabled until the query is long enough. */
export function useCaseSearch(caseId: string, query: string) {
  const q = query.trim();
  return useQuery({
    queryKey: documentKeys.search(caseId, q),
    queryFn: ({ signal }) => documentsApi.search(caseId, q, signal),
    enabled: !!caseId && q.length >= SEARCH_MIN_LENGTH && q.length <= SEARCH_MAX_LENGTH,
    staleTime: 30_000,
  });
}

/** Full-text search across the documents of the user's cases; disabled until the query is long enough. */
export function useSearchAll(query: string) {
  const q = query.trim();
  return useQuery({
    queryKey: documentKeys.searchAll(q),
    queryFn: ({ signal }) => documentsApi.searchAll(q, signal),
    enabled: q.length >= SEARCH_MIN_LENGTH && q.length <= SEARCH_MAX_LENGTH,
    staleTime: 30_000,
  });
}

/**
 * Changes a document's content language. The server re-processes the document, which replaces all
 * of its pages and passages (new chunk ids), so the document, the case's document list and search
 * are refreshed and cached passages are dropped (source links then open the page, see
 * `SourceDrawer`). A 409 `conflict` means the document is being processed: the cached document is
 * refreshed as well, so the UI shows that (a 409 `account_changed` is not about the document: the tab
 * follows the browser's account instead). Only the detail is refreshed, not its cached pages (`exact`):
 * the worker has not replaced them yet, and the run that does gives the document a new `processed_at`,
 * which fetches its pages afresh (`useDocumentPage`).
 */
export function useUpdateDocumentLanguage(caseId: string, documentId: string) {
  const queryClient = useQueryClient();
  const refresh = async (): Promise<void> => {
    await Promise.all([
      queryClient.invalidateQueries({ queryKey: documentKeys.detail(documentId), exact: true }),
      queryClient.invalidateQueries({ queryKey: documentKeys.list(caseId) }),
      queryClient.invalidateQueries({ queryKey: ['cases', caseId, 'search'] }),
      queryClient.invalidateQueries({ queryKey: documentKeys.searchAllPrefix }),
    ]);
  };
  return useMutation({
    mutationFn: (contentLanguage: ContentLanguage) => documentsApi.updateLanguage(documentId, contentLanguage),
    onSuccess: async () => {
      queryClient.removeQueries({ queryKey: ['chunks'] });
      await refresh();
    },
    onError: async (error) => {
      if (isDocumentBusy(error)) await refresh();
    },
  });
}

export function useDeleteDocument(caseId: string) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (documentId: string) => documentsApi.remove(documentId),
    onSuccess: async (_data, documentId) => {
      queryClient.removeQueries({ queryKey: documentKeys.detail(documentId) });
      await Promise.all([
        queryClient.invalidateQueries({ queryKey: documentKeys.list(caseId) }),
        queryClient.invalidateQueries({ queryKey: ['cases', caseId, 'search'] }),
        queryClient.invalidateQueries({ queryKey: documentKeys.searchAllPrefix }),
        queryClient.invalidateQueries({ queryKey: caseKeys.detail(caseId), exact: true }),
        queryClient.invalidateQueries({ queryKey: caseKeys.lists() }),
      ]);
    },
  });
}
