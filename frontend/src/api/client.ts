/**
 * Verdictum HTTP client.
 *
 * Security properties (spec §4/§5):
 * - Cookie-based auth only (`vd_session` is HttpOnly, never readable here); `credentials: 'include'`.
 * - CSRF double-submit: the non-HttpOnly `vd_csrf` cookie is echoed in `X-CSRF-Token` on every
 *   unsafe method (POST/PUT/PATCH/DELETE) and never on safe ones.
 * - Stale-tab guard: `X-Verdictum-User` names the user the tab shows. Both headers are managed here only
 *   ({@link managedHeaders}); the upload with progress (`api/documents.ts`, `XMLHttpRequest`) takes them from here
 *   too, and raises the same auth events ({@link dispatchApiErrorEvents}).
 * - `referrerPolicy: 'same-origin'` on every request: the document itself uses `no-referrer`
 *   (protects invite tokens in URLs), but with that policy browsers send `Origin: null` on POST,
 *   which the backend Origin check would rightly reject.
 * - Paths are restricted to `/api/...` and must be built with {@link apiPath}, which
 *   percent-encodes every interpolated value and rejects `.`/`..` segments (no path traversal
 *   via crafted ids).
 * - Errors are normalised into {@link ApiError} carrying only the machine-readable `code`;
 *   the UI translates codes through the `errors` i18n namespace.
 */
import type { ApiErrorBody } from './types';

export const CSRF_COOKIE_NAME = 'vd_csrf';
export const CSRF_HEADER_NAME = 'X-CSRF-Token';
export const REQUEST_ID_HEADER = 'X-Request-ID';
/**
 * The user this tab shows (`me.id`), sent with every request: a browser can be signed in to several accounts and
 * switch between them in any tab, so a tab that still shows the previous account gets `409 account_changed`
 * instead of acting as the account the browser has switched to.
 */
export const EXPECTED_USER_HEADER = 'X-Verdictum-User';

/** Dispatched on `window` when the session is gone (401 not_authenticated / session_expired). */
export const AUTH_INVALID_EVENT = 'verdictum:auth-invalid';
/**
 * Dispatched on `window` when the server says something `GET /api/auth/me` describes has changed: the auth state
 * (403 MFA pending / enrollment) or the firm's AI budget (402 `ai_budget_exceeded`, `me.firm.ai_available`).
 */
export const AUTH_REFRESH_EVENT = 'verdictum:auth-refresh';
/**
 * Dispatched on `window` on `409 account_changed`: the browser switched to another account (in another tab) since
 * this tab loaded its user, so `me` and the list of signed-in accounts are reloaded.
 */
export const AUTH_ACCOUNT_CHANGED_EVENT = 'verdictum:account-changed';

export interface AuthEventDetail {
  code: string;
  path: string;
}

export const DEFAULT_TIMEOUT_MS = 60_000;

const UNSAFE_METHODS = new Set(['POST', 'PUT', 'PATCH', 'DELETE']);
const SESSION_INVALID_CODES = new Set(['not_authenticated', 'session_expired']);
const AUTH_REFRESH_CODES = new Set(['mfa_required', 'mfa_enrollment_required']);
/** The firm's AI budget is used up: `me.firm.ai_available` is out of date, so `me` is reloaded too. */
const BUDGET_EXCEEDED_CODE = 'ai_budget_exceeded';
/** The request named a user ({@link EXPECTED_USER_HEADER}) that is no longer the browser's active account. */
const ACCOUNT_CHANGED_CODE = 'account_changed';
/** User ids are UUIDs; anything else is never put into a header. */
const USER_ID_PATTERN = /^[0-9A-Za-z-]{1,64}$/;
const ERROR_CODE_PATTERN = /^[a-z][a-z0-9_]{0,63}$/;
const MAX_MESSAGE_LENGTH = 500;

export type HttpMethod = 'GET' | 'POST' | 'PUT' | 'PATCH' | 'DELETE';

export interface ApiErrorInit {
  status: number;
  code: string;
  message?: string;
  details?: Record<string, unknown> | null;
  requestId?: string | null;
  retryAfterSeconds?: number | null;
}

/** Normalised API failure. `status` is 0 for network errors and timeouts. */
export class ApiError extends Error {
  readonly status: number;
  readonly code: string;
  readonly details: Record<string, unknown> | null;
  readonly requestId: string | null;
  readonly retryAfterSeconds: number | null;

  constructor(init: ApiErrorInit) {
    super(init.message || init.code);
    this.name = 'ApiError';
    this.status = init.status;
    this.code = init.code;
    this.details = init.details ?? null;
    this.requestId = init.requestId ?? null;
    this.retryAfterSeconds = init.retryAfterSeconds ?? null;
  }

  /** True for 4xx responses (client errors that retrying will not fix). */
  get isClientError(): boolean {
    return this.status >= 400 && this.status < 500;
  }

  /**
   * Field names reported by a 422 `validation_error` (`details.fields`). The backend may send
   * either an object keyed by field or a list of `{field|loc}` entries; both are supported.
   */
  get fieldNames(): string[] {
    const fields = this.details?.['fields'];
    if (Array.isArray(fields)) {
      return fields
        .map((entry: unknown) => {
          if (typeof entry === 'string') return entry;
          if (entry && typeof entry === 'object') {
            const record = entry as Record<string, unknown>;
            if (typeof record['field'] === 'string') return record['field'];
            if (Array.isArray(record['loc'])) return record['loc'].map(String).join('.');
          }
          return null;
        })
        .filter((name): name is string => typeof name === 'string' && name.length > 0);
    }
    if (fields && typeof fields === 'object') return Object.keys(fields);
    return [];
  }
}

export function isApiError(error: unknown): error is ApiError {
  return error instanceof ApiError;
}

/** True when `error` is an {@link ApiError} with one of the given codes. */
export function hasErrorCode(error: unknown, ...codes: string[]): error is ApiError {
  return isApiError(error) && codes.includes(error.code);
}

// ---------------------------------------------------------------------------------------------
// Paths and query strings
// ---------------------------------------------------------------------------------------------

export type PathValue = string | number;

/**
 * Tagged template that builds an API path, percent-encoding every interpolated value:
 * ``apiPath`/api/cases/${caseId}/documents` ``. Rejects empty, `.` and `..` values.
 */
export function apiPath(strings: TemplateStringsArray, ...values: PathValue[]): string {
  let result = strings[0] ?? '';
  values.forEach((value, index) => {
    const raw = String(value);
    if (raw === '' || raw === '.' || raw === '..') {
      throw new Error(`apiPath: invalid path segment ${JSON.stringify(raw)}`);
    }
    result += encodeURIComponent(raw) + (strings[index + 1] ?? '');
  });
  return result;
}

function assertApiPath(path: string): void {
  if (!path.startsWith('/api/') || path.startsWith('//') || /[?#]/.test(path)) {
    throw new Error(`Invalid API path: ${path}`);
  }
  if (/(^|\/)\.{1,2}(\/|$)/.test(path) || path.includes('\\')) {
    throw new Error(`Invalid API path (dot segment): ${path}`);
  }
}

export type QueryValue = string | number | boolean | null | undefined;
export type QueryParams = Record<string, QueryValue | readonly QueryValue[]>;

/** Serialises query params, skipping `undefined`/`null`/empty strings; arrays repeat the key. */
export function buildQuery(params?: QueryParams): string {
  if (!params) return '';
  const search = new URLSearchParams();
  for (const [key, value] of Object.entries(params)) {
    const values = Array.isArray(value) ? value : [value];
    for (const item of values) {
      if (item === undefined || item === null || item === '') continue;
      search.append(key, String(item));
    }
  }
  const serialised = search.toString();
  return serialised ? `?${serialised}` : '';
}

// ---------------------------------------------------------------------------------------------
// Cookies
// ---------------------------------------------------------------------------------------------

/** Reads a (non-HttpOnly) cookie value from `document.cookie`. */
export function readCookie(name: string): string | null {
  if (typeof document === 'undefined' || !document.cookie) return null;
  for (const part of document.cookie.split(';')) {
    const separator = part.indexOf('=');
    if (separator === -1) continue;
    if (part.slice(0, separator).trim() !== name) continue;
    const value = part.slice(separator + 1).trim();
    try {
      return decodeURIComponent(value);
    } catch {
      return value;
    }
  }
  return null;
}

// ---------------------------------------------------------------------------------------------
// Expected user (stale-tab guard)
// ---------------------------------------------------------------------------------------------

let expectedUserId: string | null = null;

/**
 * Sets the user this tab shows, sent as {@link EXPECTED_USER_HEADER} with every later request (`null`: none, for
 * signed-out tabs). Called synchronously wherever the `me` cache is written (`setMe` in `api/auth.ts`, and the
 * `AuthProvider` for every other write), so no request made for a new identity carries the previous one.
 */
export function setExpectedUserId(id: string | null): void {
  expectedUserId = id !== null && USER_ID_PATTERN.test(id) ? id : null;
}

/** The user id sent as {@link EXPECTED_USER_HEADER}, or `null` when none is sent. */
export function getExpectedUserId(): string | null {
  return expectedUserId;
}

// ---------------------------------------------------------------------------------------------
// Request execution
// ---------------------------------------------------------------------------------------------

export interface RequestOptions {
  method?: HttpMethod;
  query?: QueryParams;
  /** JSON request body (serialised with `JSON.stringify`). */
  json?: unknown;
  /** Multipart body; mutually exclusive with `json`. Content-Type is set by the browser. */
  formData?: FormData;
  signal?: AbortSignal;
  /** Client-side timeout in ms (default 60 s); `0` disables it (large uploads). */
  timeoutMs?: number;
  /** Do not broadcast auth events for this request (used by the `me` probe). */
  skipAuthEvents?: boolean;
  /**
   * Do not send {@link EXPECTED_USER_HEADER}: requests that ask which account is signed in (the `me` probe, the
   * list of the browser's accounts) must work whichever account the tab shows.
   */
  skipUserCheck?: boolean;
  /**
   * The user to send as {@link EXPECTED_USER_HEADER} instead of the one the tab shows now (`null`: none). For
   * work bound to the account it was started under, such as a queued upload: once the browser has switched to
   * another account, the server refuses it with `409 account_changed` instead of doing it as that account.
   */
  expectedUserId?: string | null;
  /** Extra request headers (CSRF/expected user/Accept/Content-Type are managed by the client). */
  headers?: Record<string, string>;
}

/**
 * The request headers the client manages itself: {@link CSRF_HEADER_NAME} on unsafe methods (from the `vd_csrf`
 * cookie, when there is one) and {@link EXPECTED_USER_HEADER} (the user the tab shows, or
 * {@link RequestOptions.expectedUserId}; none with {@link RequestOptions.skipUserCheck}). {@link apiFetch} sends
 * them, and so does every request that cannot go through it (the upload with progress, `api/documents.ts`).
 */
export function managedHeaders(
  method: HttpMethod,
  options: Pick<RequestOptions, 'skipUserCheck' | 'expectedUserId'> = {},
): Record<string, string> {
  const headers: Record<string, string> = {};
  if (UNSAFE_METHODS.has(method)) {
    const csrfToken = readCookie(CSRF_COOKIE_NAME);
    if (csrfToken) headers[CSRF_HEADER_NAME] = csrfToken;
  }
  const userId = options.expectedUserId === undefined ? expectedUserId : options.expectedUserId;
  if (userId !== null && USER_ID_PATTERN.test(userId) && !options.skipUserCheck) {
    headers[EXPECTED_USER_HEADER] = userId;
  }
  return headers;
}

function dispatchAuthEvent(type: string, detail: AuthEventDetail): void {
  if (typeof window === 'undefined') return;
  window.dispatchEvent(new CustomEvent<AuthEventDetail>(type, { detail }));
}

/**
 * Raises the window event an API failure stands for: {@link AUTH_INVALID_EVENT} (401 session gone),
 * {@link AUTH_REFRESH_EVENT} (403 MFA pending or enrolment, 402 AI budget used up) or
 * {@link AUTH_ACCOUNT_CHANGED_EVENT} (409 `account_changed`); nothing for any other error. {@link apiFetch} calls
 * it, and so does every request that cannot go through it (the upload with progress).
 */
export function dispatchApiErrorEvents(error: ApiError, path: string): void {
  const detail: AuthEventDetail = { code: error.code, path };
  if (error.status === 401 && SESSION_INVALID_CODES.has(error.code)) {
    dispatchAuthEvent(AUTH_INVALID_EVENT, detail);
  } else if (
    (error.status === 403 && AUTH_REFRESH_CODES.has(error.code)) ||
    (error.status === 402 && error.code === BUDGET_EXCEEDED_CODE)
  ) {
    dispatchAuthEvent(AUTH_REFRESH_EVENT, detail);
  } else if (error.status === 409 && error.code === ACCOUNT_CHANGED_CODE) {
    dispatchAuthEvent(AUTH_ACCOUNT_CHANGED_EVENT, detail);
  }
}

function fallbackCodeForStatus(status: number): string {
  switch (status) {
    case 400:
      return 'bad_request';
    case 422:
      return 'validation_error';
    case 401:
      return 'not_authenticated';
    case 402:
      return 'ai_budget_exceeded';
    case 403:
      return 'forbidden';
    case 404:
      return 'not_found';
    case 409:
      return 'conflict';
    case 413:
      return 'file_too_large';
    case 415:
      return 'unsupported_file_type';
    case 429:
      return 'rate_limited';
    case 502:
    case 503:
    case 504:
      return 'service_unavailable';
    default:
      return status >= 500 ? 'internal_error' : 'unknown';
  }
}

function parseRetryAfter(header: string | null): number | null {
  if (!header) return null;
  const seconds = Number(header);
  if (Number.isFinite(seconds) && seconds >= 0) return Math.ceil(seconds);
  const date = Date.parse(header);
  if (Number.isNaN(date)) return null;
  return Math.max(0, Math.ceil((date - Date.now()) / 1000));
}

function isErrorBody(value: unknown): value is ApiErrorBody {
  if (!value || typeof value !== 'object') return false;
  const error = (value as { error?: unknown }).error;
  return !!error && typeof error === 'object' && typeof (error as { code?: unknown }).code === 'string';
}

async function readBodyText(response: Response): Promise<string> {
  try {
    return await response.text();
  } catch {
    return '';
  }
}

/** Converts a non-2xx response into an {@link ApiError}. Never throws itself. */
export async function parseErrorResponse(response: Response): Promise<ApiError> {
  const headerRequestId = response.headers.get(REQUEST_ID_HEADER);
  const retryAfterSeconds = parseRetryAfter(response.headers.get('Retry-After'));
  const text = await readBodyText(response);
  let body: unknown = null;
  if (text) {
    try {
      body = JSON.parse(text);
    } catch {
      body = null;
    }
  }
  if (isErrorBody(body)) {
    const { code, message, details } = body.error;
    return new ApiError({
      status: response.status,
      code: ERROR_CODE_PATTERN.test(code) ? code : fallbackCodeForStatus(response.status),
      message: typeof message === 'string' ? message.slice(0, MAX_MESSAGE_LENGTH) : undefined,
      details: details && typeof details === 'object' && !Array.isArray(details) ? details : null,
      requestId: typeof body.request_id === 'string' ? body.request_id : headerRequestId,
      retryAfterSeconds,
    });
  }
  return new ApiError({
    status: response.status,
    code: fallbackCodeForStatus(response.status),
    message: `HTTP ${response.status}`,
    requestId: headerRequestId,
    retryAfterSeconds,
  });
}

/**
 * Performs a request and returns the raw `Response` for 2xx statuses.
 * Throws {@link ApiError} for HTTP errors, network failures (`network_error`) and timeouts
 * (`timeout`). Caller-initiated aborts are re-thrown unchanged so React Query can cancel.
 */
export async function apiFetch(path: string, options: RequestOptions = {}): Promise<Response> {
  assertApiPath(path);
  const method: HttpMethod = options.method ?? 'GET';
  if (options.json !== undefined && options.formData !== undefined) {
    throw new Error('apiFetch: pass either json or formData, not both');
  }

  const headers = new Headers(options.headers);
  headers.set('Accept', 'application/json');
  let body: BodyInit | undefined;
  if (options.formData !== undefined) {
    body = options.formData;
  } else if (options.json !== undefined) {
    headers.set('Content-Type', 'application/json');
    body = JSON.stringify(options.json);
  }
  if (!UNSAFE_METHODS.has(method)) headers.delete(CSRF_HEADER_NAME);
  headers.delete(EXPECTED_USER_HEADER);
  for (const [name, value] of Object.entries(managedHeaders(method, options))) headers.set(name, value);

  const controller = new AbortController();
  const callerSignal = options.signal;
  const forwardAbort = (): void => controller.abort(callerSignal?.reason);
  if (callerSignal) {
    if (callerSignal.aborted) controller.abort(callerSignal.reason);
    else callerSignal.addEventListener('abort', forwardAbort, { once: true });
  }
  const timeoutMs = options.timeoutMs ?? DEFAULT_TIMEOUT_MS;
  let timedOut = false;
  const timer =
    timeoutMs > 0
      ? setTimeout(() => {
          timedOut = true;
          controller.abort();
        }, timeoutMs)
      : undefined;

  let response: Response;
  try {
    response = await fetch(path + buildQuery(options.query), {
      method,
      headers,
      body,
      credentials: 'include',
      cache: 'no-store',
      referrerPolicy: 'same-origin',
      signal: controller.signal,
    });
  } catch (error) {
    if (timedOut) throw new ApiError({ status: 0, code: 'timeout', message: 'Request timed out' });
    if (callerSignal?.aborted) throw error;
    throw new ApiError({ status: 0, code: 'network_error', message: 'Network request failed' });
  } finally {
    if (timer !== undefined) clearTimeout(timer);
    callerSignal?.removeEventListener('abort', forwardAbort);
  }

  if (response.ok) return response;

  const apiError = await parseErrorResponse(response);
  if (!options.skipAuthEvents) dispatchApiErrorEvents(apiError, path);
  throw apiError;
}

/** Performs a request and parses the JSON body. 204/empty bodies resolve to `undefined`. */
export async function apiRequest<T>(path: string, options: RequestOptions = {}): Promise<T> {
  const response = await apiFetch(path, options);
  if (response.status === 204) return undefined as T;
  const text = await readBodyText(response);
  if (!text) return undefined as T;
  try {
    return JSON.parse(text) as T;
  } catch {
    throw new ApiError({
      status: response.status,
      code: 'unknown',
      message: 'Malformed JSON response',
      requestId: response.headers.get(REQUEST_ID_HEADER),
    });
  }
}

type MethodOptions = Omit<RequestOptions, 'method' | 'json' | 'formData'>;

export interface DownloadedFile {
  blob: Blob;
  filename: string;
}

/** Thin, typed helpers around {@link apiRequest}. */
export const api = {
  get: <T>(path: string, options?: MethodOptions): Promise<T> =>
    apiRequest<T>(path, { ...options, method: 'GET' }),
  post: <T>(path: string, json?: unknown, options?: MethodOptions): Promise<T> =>
    apiRequest<T>(path, { ...options, method: 'POST', json }),
  put: <T>(path: string, json?: unknown, options?: MethodOptions): Promise<T> =>
    apiRequest<T>(path, { ...options, method: 'PUT', json }),
  patch: <T>(path: string, json?: unknown, options?: MethodOptions): Promise<T> =>
    apiRequest<T>(path, { ...options, method: 'PATCH', json }),
  delete: <T = void>(path: string, options?: MethodOptions): Promise<T> =>
    apiRequest<T>(path, { ...options, method: 'DELETE' }),
  /** Multipart POST (no client timeout by default — large scans may upload slowly). */
  upload: <T>(path: string, formData: FormData, options?: MethodOptions): Promise<T> =>
    apiRequest<T>(path, { timeoutMs: 0, ...options, method: 'POST', formData }),
  /** GET a binary attachment (DOCX/CSV/original file). */
  download: async (path: string, options?: MethodOptions): Promise<DownloadedFile> => {
    const response = await apiFetch(path, { timeoutMs: 0, ...options, method: 'GET' });
    const blob = await response.blob();
    const filename =
      parseContentDispositionFilename(response.headers.get('Content-Disposition')) ?? 'download';
    return { blob, filename };
  },
};

// ---------------------------------------------------------------------------------------------
// Downloads
// ---------------------------------------------------------------------------------------------

/** Strips path components and control/reserved characters from a server-provided filename. */
export function sanitizeFilename(name: string): string {
  const base = name.split(/[/\\]/).pop() ?? '';
  // eslint-disable-next-line no-control-regex
  const cleaned = base.replace(/[\u0000-\u001f\u007f<>:"|?*]/g, '').replace(/^\.+/, '').trim();
  return cleaned.slice(0, 200) || 'download';
}

/** Extracts the filename from a `Content-Disposition` header (RFC 6266 / RFC 5987 aware). */
export function parseContentDispositionFilename(header: string | null): string | null {
  if (!header) return null;
  const extended = /filename\*\s*=\s*([^']*)'[^']*'([^;]+)/i.exec(header);
  if (extended?.[2]) {
    try {
      return sanitizeFilename(decodeURIComponent(extended[2].trim().replace(/^"|"$/g, '')));
    } catch {
      // fall through to the plain parameter
    }
  }
  const plain = /filename\s*=\s*("([^"]*)"|[^;]+)/i.exec(header);
  const value = plain?.[2] ?? plain?.[1];
  return value ? sanitizeFilename(value.trim()) : null;
}

/** Triggers a browser download for an in-memory blob. */
export function saveBlob(blob: Blob, filename: string): void {
  const url = URL.createObjectURL(blob);
  const anchor = document.createElement('a');
  anchor.href = url;
  anchor.download = sanitizeFilename(filename);
  anchor.rel = 'noopener';
  anchor.style.display = 'none';
  document.body.appendChild(anchor);
  anchor.click();
  anchor.remove();
  window.setTimeout(() => URL.revokeObjectURL(url), 1_000);
}

/** Convenience: download an API attachment and save it with its server-provided name. */
export async function downloadAndSave(path: string, fallbackName?: string, query?: QueryParams): Promise<void> {
  const { blob, filename } = await api.download(path, query ? { query } : undefined);
  saveBlob(blob, filename === 'download' && fallbackName ? fallbackName : filename);
}
