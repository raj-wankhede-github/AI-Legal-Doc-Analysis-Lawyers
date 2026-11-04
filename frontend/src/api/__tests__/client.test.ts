import { afterEach, describe, expect, it, vi } from 'vitest';
import { emptyResponse, errorResponse, installFetchMock, jsonResponse } from '../../test/fetchMock';
import {
  api,
  ApiError,
  apiPath,
  AUTH_ACCOUNT_CHANGED_EVENT,
  AUTH_INVALID_EVENT,
  AUTH_REFRESH_EVENT,
  buildQuery,
  CSRF_HEADER_NAME,
  EXPECTED_USER_HEADER,
  getExpectedUserId,
  hasErrorCode,
  managedHeaders,
  parseContentDispositionFilename,
  readCookie,
  sanitizeFilename,
  setExpectedUserId,
  type AuthEventDetail,
} from '../client';

function setCookie(value: string): void {
  document.cookie = `${value}; path=/`;
}

function listen(type: string) {
  const handler = vi.fn<(event: Event) => void>();
  window.addEventListener(type, handler);
  return {
    handler,
    details: () => handler.mock.calls.map(([event]) => (event as CustomEvent<AuthEventDetail>).detail),
    stop: () => window.removeEventListener(type, handler),
  };
}

async function captureError(promise: Promise<unknown>): Promise<ApiError> {
  try {
    await promise;
  } catch (error) {
    if (error instanceof ApiError) return error;
    throw error;
  }
  throw new Error('expected the request to fail');
}

describe('api client: request construction', () => {
  it('sends cookies (credentials include), JSON accept header and same-origin referrer policy', async () => {
    const mock = installFetchMock().on('GET', '/api/meta', { version: '0.1.0' });
    const data = await api.get<{ version: string }>('/api/meta');
    expect(data).toEqual({ version: '0.1.0' });
    const call = mock.calls[0];
    expect(call?.init.credentials).toBe('include');
    expect(call?.init.cache).toBe('no-store');
    expect(call?.init.referrerPolicy).toBe('same-origin');
    expect(call?.headers.get('Accept')).toBe('application/json');
  });

  it('never sends the CSRF header on safe methods, even when the cookie exists', async () => {
    setCookie('vd_csrf=token-123');
    const mock = installFetchMock().on('GET', '/api/cases', { items: [], total: 0 });
    await api.get('/api/cases', { headers: { [CSRF_HEADER_NAME]: 'injected' } });
    expect(mock.calls[0]?.headers.has(CSRF_HEADER_NAME)).toBe(false);
  });

  it.each(['POST', 'PUT', 'PATCH', 'DELETE'] as const)(
    'adds X-CSRF-Token from the vd_csrf cookie on %s',
    async (method) => {
      setCookie('vd_csrf=abc%2Fdef');
      const mock = installFetchMock().on(method, '/api/cases/1', () => emptyResponse());
      const path = '/api/cases/1';
      if (method === 'POST') await api.post(path, { a: 1 });
      if (method === 'PUT') await api.put(path, { a: 1 });
      if (method === 'PATCH') await api.patch(path, { a: 1 });
      if (method === 'DELETE') await api.delete(path);
      expect(mock.calls[0]?.headers.get(CSRF_HEADER_NAME)).toBe('abc/def');
    },
  );

  it('omits the CSRF header when no cookie is present (e.g. before login)', async () => {
    const mock = installFetchMock().on('POST', '/api/auth/login', { mfa_required: false, user: null });
    await api.post('/api/auth/login', { email: 'a@b.hu', password: 'x' });
    expect(mock.calls[0]?.headers.has(CSRF_HEADER_NAME)).toBe(false);
  });

  it('serialises JSON bodies with a JSON content type', async () => {
    const mock = installFetchMock().on('POST', '/api/cases', { id: '1' }, 1);
    await api.post('/api/cases', { title: 'Építő-Mester Kft.' });
    expect(mock.calls[0]?.headers.get('Content-Type')).toBe('application/json');
    expect(mock.calls[0]?.body).toEqual({ title: 'Építő-Mester Kft.' });
  });

  it('sends multipart uploads without forcing a content type', async () => {
    const mock = installFetchMock().on('POST', '/api/cases/1/documents', { id: 'd1' });
    const form = new FormData();
    form.append('file', new Blob(['%PDF-1.7'], { type: 'application/pdf' }), 'a.pdf');
    await api.upload('/api/cases/1/documents', form);
    expect(mock.calls[0]?.body).toBeInstanceOf(FormData);
    expect(mock.calls[0]?.headers.has('Content-Type')).toBe(false);
  });

  it('serialises query parameters, skipping empty values and repeating arrays', async () => {
    const mock = installFetchMock().on('GET', '/api/cases', { items: [], total: 0 });
    await api.get('/api/cases', { query: { q: 'kft & zrt', status: undefined, limit: 50, tag: ['a', 'b'], empty: '' } });
    expect(mock.calls[0]?.url.search).toBe('?q=kft+%26+zrt&limit=50&tag=a&tag=b');
    expect(buildQuery({})).toBe('');
  });

  it('rejects paths outside /api and dot segments before any request is made', async () => {
    const mock = installFetchMock();
    await expect(api.get('https://evil.example/api/x')).rejects.toThrow(/Invalid API path/);
    await expect(api.get('//evil.example/api/x')).rejects.toThrow(/Invalid API path/);
    await expect(api.get('/api/cases/../admin/users')).rejects.toThrow(/dot segment/);
    await expect(api.get('/api/cases?x=1')).rejects.toThrow(/Invalid API path/);
    expect(mock.calls).toHaveLength(0);
  });
});

describe('apiPath', () => {
  it('percent-encodes interpolated segments', () => {
    const id = 'a/b?c#d';
    expect(apiPath`/api/cases/${id}/documents`).toBe('/api/cases/a%2Fb%3Fc%23d/documents');
    expect(apiPath`/api/drafts/${'d1'}/versions/${3}/export.docx`).toBe('/api/drafts/d1/versions/3/export.docx');
  });

  it('rejects traversal and empty segments', () => {
    expect(() => apiPath`/api/cases/${'..'}`).toThrow(/invalid path segment/);
    expect(() => apiPath`/api/cases/${'.'}`).toThrow(/invalid path segment/);
    expect(() => apiPath`/api/cases/${''}`).toThrow(/invalid path segment/);
  });
});

describe('api client: response and error handling', () => {
  afterEach(() => vi.useRealTimers());

  it('resolves 204 responses to undefined', async () => {
    installFetchMock().on('POST', '/api/auth/logout', () => emptyResponse(204));
    await expect(api.post('/api/auth/logout')).resolves.toBeUndefined();
  });

  it('parses the error envelope into an ApiError', async () => {
    installFetchMock().on('POST', '/api/cases', () =>
      errorResponse(422, 'validation_error', {
        message: 'Invalid request',
        details: { fields: { title: ['Field required'] } },
        requestId: 'req-42',
      }),
    );
    const error = await captureError(api.post('/api/cases', {}));
    expect(error).toBeInstanceOf(ApiError);
    expect(error.status).toBe(422);
    expect(error.code).toBe('validation_error');
    expect(error.message).toBe('Invalid request');
    expect(error.requestId).toBe('req-42');
    expect(error.fieldNames).toEqual(['title']);
    expect(error.isClientError).toBe(true);
    expect(hasErrorCode(error, 'validation_error')).toBe(true);
  });

  it('handles non-JSON 500 responses (e.g. proxy HTML) with a generic code and header request id', async () => {
    installFetchMock().on(
      'GET',
      '/api/cases',
      () =>
        new Response('<html><body>Internal Server Error</body></html>', {
          status: 500,
          headers: { 'Content-Type': 'text/html', 'X-Request-ID': 'req-html' },
        }),
    );
    const error = await captureError(api.get('/api/cases'));
    expect(error.status).toBe(500);
    expect(error.code).toBe('internal_error');
    expect(error.requestId).toBe('req-html');
    expect(error.message).not.toContain('<html>');
  });

  it('maps non-JSON gateway errors to service_unavailable', async () => {
    installFetchMock().on('GET', '/api/cases', () => new Response('Bad Gateway', { status: 502 }));
    const error = await captureError(api.get('/api/cases'));
    expect(error.code).toBe('service_unavailable');
  });

  it('ignores malformed error codes from the server (no i18n key injection)', async () => {
    installFetchMock().on('GET', '/api/cases', () =>
      jsonResponse({ error: { code: 'errors:../../x', message: 'x', details: null } }, { status: 404 }),
    );
    const error = await captureError(api.get('/api/cases'));
    expect(error.code).toBe('not_found');
  });

  it('exposes Retry-After seconds on rate limiting', async () => {
    installFetchMock().on('POST', '/api/auth/login', () =>
      errorResponse(429, 'too_many_attempts', { headers: { 'Retry-After': '120' } }),
    );
    const error = await captureError(api.post('/api/auth/login', {}));
    expect(error.code).toBe('too_many_attempts');
    expect(error.retryAfterSeconds).toBe(120);
  });

  it('wraps network failures in an ApiError with code network_error', async () => {
    vi.stubGlobal('fetch', vi.fn(() => Promise.reject(new TypeError('Failed to fetch'))));
    const error = await captureError(api.get('/api/meta'));
    expect(error.status).toBe(0);
    expect(error.code).toBe('network_error');
  });

  it('times out slow requests with code timeout', async () => {
    vi.useFakeTimers();
    vi.stubGlobal(
      'fetch',
      vi.fn(
        (_input: RequestInfo | URL, init?: RequestInit) =>
          new Promise<Response>((_resolve, reject) => {
            init?.signal?.addEventListener('abort', () => reject(new DOMException('Aborted', 'AbortError')));
          }),
      ),
    );
    const pending = captureError(api.get('/api/meta', { timeoutMs: 1_000 }));
    await vi.advanceTimersByTimeAsync(1_001);
    const error = await pending;
    expect(error.code).toBe('timeout');
  });

  it('re-throws caller aborts unchanged so React Query can cancel', async () => {
    vi.stubGlobal(
      'fetch',
      vi.fn(
        (_input: RequestInfo | URL, init?: RequestInit) =>
          new Promise<Response>((_resolve, reject) => {
            init?.signal?.addEventListener('abort', () => reject(new DOMException('Aborted', 'AbortError')));
          }),
      ),
    );
    const controller = new AbortController();
    const pending = api.get('/api/meta', { signal: controller.signal });
    controller.abort();
    await expect(pending).rejects.toMatchObject({ name: 'AbortError' });
  });
});

describe('api client: auth events', () => {
  it('dispatches the auth-invalid event on 401 session errors', async () => {
    const listener = listen(AUTH_INVALID_EVENT);
    installFetchMock().on('GET', '/api/cases', () => errorResponse(401, 'session_expired'));
    await captureError(api.get('/api/cases'));
    expect(listener.details()).toEqual([{ code: 'session_expired', path: '/api/cases' }]);
    listener.stop();
  });

  it('treats a non-JSON 401 as not_authenticated and dispatches the event', async () => {
    const listener = listen(AUTH_INVALID_EVENT);
    installFetchMock().on('GET', '/api/cases', () => new Response('Unauthorized', { status: 401 }));
    const error = await captureError(api.get('/api/cases'));
    expect(error.code).toBe('not_authenticated');
    expect(listener.handler).toHaveBeenCalledTimes(1);
    listener.stop();
  });

  it('does not dispatch for wrong credentials (login form errors are not session loss)', async () => {
    const listener = listen(AUTH_INVALID_EVENT);
    installFetchMock().on('POST', '/api/auth/login', () => errorResponse(401, 'invalid_credentials'));
    await captureError(api.post('/api/auth/login', {}));
    expect(listener.handler).not.toHaveBeenCalled();
    listener.stop();
  });

  it('does not dispatch when skipAuthEvents is set', async () => {
    const listener = listen(AUTH_INVALID_EVENT);
    installFetchMock().on('GET', '/api/auth/me', () => errorResponse(401, 'not_authenticated'));
    await captureError(api.get('/api/auth/me', { skipAuthEvents: true }));
    expect(listener.handler).not.toHaveBeenCalled();
    listener.stop();
  });

  it('dispatches auth-refresh on 403 mfa_required / mfa_enrollment_required', async () => {
    const listener = listen(AUTH_REFRESH_EVENT);
    installFetchMock()
      .on('GET', '/api/cases', () => errorResponse(403, 'mfa_enrollment_required'))
      .on('GET', '/api/meta', () => errorResponse(403, 'forbidden'));
    await captureError(api.get('/api/cases'));
    await captureError(api.get('/api/meta'));
    expect(listener.details()).toEqual([{ code: 'mfa_enrollment_required', path: '/api/cases' }]);
    listener.stop();
  });

  it('dispatches auth-refresh on 402 ai_budget_exceeded, so me.firm.ai_available is reloaded', async () => {
    const listener = listen(AUTH_REFRESH_EVENT);
    const qaPath = '/api/cases/c1/qa';
    installFetchMock()
      .on('POST', qaPath, () => errorResponse(402, 'ai_budget_exceeded'))
      .on('POST', '/api/cases/c1/drafts', () => errorResponse(409, 'template_inactive'));
    await captureError(api.post(qaPath, { question: 'Mikor?' }));
    await captureError(api.post('/api/cases/c1/drafts', {}));
    await captureError(api.post(qaPath, {}, { skipAuthEvents: true }));
    expect(listener.details()).toEqual([{ code: 'ai_budget_exceeded', path: qaPath }]);
    listener.stop();
  });
});

describe('api client: expected user (stale-tab guard)', () => {
  const USER_A = '11111111-1111-4111-8111-111111111111';

  afterEach(() => setExpectedUserId(null));

  it('sends X-Verdictum-User with every request once the tab shows a user', async () => {
    const mock = installFetchMock()
      .on('GET', '/api/cases', { items: [], total: 0 })
      .on('POST', '/api/cases', { id: 'c1' });
    setExpectedUserId(USER_A);
    expect(getExpectedUserId()).toBe(USER_A);
    await api.get('/api/cases');
    await api.post('/api/cases', { title: 'x' });
    expect(mock.calls.map((call) => call.headers.get(EXPECTED_USER_HEADER))).toEqual([USER_A, USER_A]);
  });

  it('sends no X-Verdictum-User while no user is shown (signed out)', async () => {
    const mock = installFetchMock().on('POST', '/api/auth/login', { mfa_required: false, user: null });
    await api.post('/api/auth/login', {});
    expect(getExpectedUserId()).toBeNull();
    expect(mock.calls[0]?.headers.has(EXPECTED_USER_HEADER)).toBe(false);
  });

  it('leaves the header out with skipUserCheck (requests that ask which account is signed in)', async () => {
    const mock = installFetchMock().on('GET', '/api/auth/me', { id: USER_A });
    setExpectedUserId(USER_A);
    await api.get('/api/auth/me', { skipUserCheck: true });
    expect(mock.calls[0]?.headers.has(EXPECTED_USER_HEADER)).toBe(false);
  });

  it('manages the header itself: a caller cannot set or override it', async () => {
    const mock = installFetchMock().on('GET', '/api/cases', { items: [], total: 0 });
    await api.get('/api/cases', { headers: { [EXPECTED_USER_HEADER]: 'injected' } });
    setExpectedUserId(USER_A);
    await api.get('/api/cases', { headers: { [EXPECTED_USER_HEADER]: 'injected' } });
    expect(mock.calls.map((call) => call.headers.get(EXPECTED_USER_HEADER))).toEqual([null, USER_A]);
  });

  it('never puts anything but an id into the header', () => {
    setExpectedUserId('a\r\nX-Injected: 1');
    expect(getExpectedUserId()).toBeNull();
    setExpectedUserId('');
    expect(getExpectedUserId()).toBeNull();
    setExpectedUserId(USER_A);
    setExpectedUserId(null);
    expect(getExpectedUserId()).toBeNull();
  });

  it('dispatches the account-changed event on 409 account_changed only', async () => {
    const listener = listen(AUTH_ACCOUNT_CHANGED_EVENT);
    const invalid = listen(AUTH_INVALID_EVENT);
    installFetchMock()
      .on('GET', '/api/cases', () => errorResponse(409, 'account_changed'))
      .on('PATCH', '/api/cases/c1', () => errorResponse(409, 'conflict'));
    const error = await captureError(api.get('/api/cases'));
    expect(error.code).toBe('account_changed');
    await captureError(api.patch('/api/cases/c1', {}));
    expect(listener.details()).toEqual([{ code: 'account_changed', path: '/api/cases' }]);
    expect(invalid.handler).not.toHaveBeenCalled();
    listener.stop();
    invalid.stop();
  });

  it('sends the user a request was started for instead of the one shown now, when one is given', async () => {
    const USER_B = '44444444-4444-4444-8444-444444444444';
    const mock = installFetchMock().on('POST', '/api/cases', { id: 'c1' });
    setExpectedUserId(USER_B);
    await api.post('/api/cases', {}, { expectedUserId: USER_A });
    await api.post('/api/cases', {}, { expectedUserId: null });
    await api.post('/api/cases', {}, { expectedUserId: 'a\r\nX-Injected: 1' });
    await api.post('/api/cases', {}, { expectedUserId: USER_A, skipUserCheck: true });
    expect(mock.calls.map((call) => call.headers.get(EXPECTED_USER_HEADER))).toEqual([USER_A, null, null, null]);
  });

  it('gives the managed headers to requests that cannot use fetch (the upload with progress)', () => {
    setCookie('vd_csrf=tok-managed');
    expect(managedHeaders('GET')).toEqual({});
    setExpectedUserId(USER_A);
    expect(managedHeaders('GET')).toEqual({ [EXPECTED_USER_HEADER]: USER_A });
    expect(managedHeaders('POST')).toEqual({ [CSRF_HEADER_NAME]: 'tok-managed', [EXPECTED_USER_HEADER]: USER_A });
    expect(managedHeaders('POST', { skipUserCheck: true })).toEqual({ [CSRF_HEADER_NAME]: 'tok-managed' });
    expect(managedHeaders('DELETE', { expectedUserId: null })).toEqual({ [CSRF_HEADER_NAME]: 'tok-managed' });
  });

  it('does not dispatch account-changed when skipAuthEvents is set', async () => {
    const listener = listen(AUTH_ACCOUNT_CHANGED_EVENT);
    installFetchMock().on('POST', '/api/auth/logout', () => errorResponse(409, 'account_changed'));
    await captureError(api.post('/api/auth/logout', undefined, { skipAuthEvents: true }));
    expect(listener.handler).not.toHaveBeenCalled();
    listener.stop();
  });
});

describe('cookies and downloads', () => {
  it('reads cookies by exact name', () => {
    setCookie('vd_csrf_other=nope');
    setCookie('vd_csrf=yes');
    expect(readCookie('vd_csrf')).toBe('yes');
    expect(readCookie('missing')).toBeNull();
  });

  it('parses Content-Disposition filenames safely', () => {
    expect(parseContentDispositionFilename('attachment; filename="keresetlevel.docx"')).toBe('keresetlevel.docx');
    expect(
      parseContentDispositionFilename("attachment; filename=\"x.docx\"; filename*=UTF-8''Keresetlev%C3%A9l%20v2.docx"),
    ).toBe('Keresetlevél v2.docx');
    expect(parseContentDispositionFilename('attachment; filename="../../etc/passwd"')).toBe('passwd');
    expect(parseContentDispositionFilename(null)).toBeNull();
  });

  it('sanitises filenames', () => {
    expect(sanitizeFilename('..\\..\\evil<script>.docx')).toBe('evilscript.docx');
    expect(sanitizeFilename('a\u0000b\u001f.csv')).toBe('ab.csv');
    expect(sanitizeFilename('...')).toBe('download');
  });

  it('downloads attachments as blobs with the server filename', async () => {
    installFetchMock().on(
      'GET',
      '/api/drafts/d1/versions/2/export.docx',
      () =>
        new Response('PK', {
          status: 200,
          headers: { 'Content-Disposition': 'attachment; filename="tervezet_v2.docx"' },
        }),
    );
    const file = await api.download('/api/drafts/d1/versions/2/export.docx');
    expect(file.filename).toBe('tervezet_v2.docx');
    expect(await file.blob.text()).toBe('PK');
  });
});
