import { describe, expect, it, vi } from 'vitest';
import { installFakeXhr } from '../../features/documents/__tests__/fakeXhr';
import { installFetchMock, jsonResponse } from '../../test/fetchMock';
import { AUTH_INVALID_EVENT, isApiError } from '../client';
import { hasPendingDocuments, uploadDocument } from '../documents';

const CASE = 'c0ffee00-0000-4000-8000-000000000001';
const PATH = `/api/cases/${CASE}/documents`;

function pdf(): File {
  return new File(['%PDF-1.7'], 'szerzodes.pdf', { type: 'application/pdf' });
}

describe('uploadDocument', () => {
  it('posts multipart data with the CSRF header and reports progress', async () => {
    document.cookie = 'vd_csrf=tok-1; path=/';
    const Xhr = installFakeXhr();
    const onProgress = vi.fn();
    const promise = uploadDocument(CASE, pdf(), { onProgress });
    const xhr = Xhr.instances[0]!;
    expect(xhr.url).toBe(PATH);
    expect(xhr.requestHeaders['x-csrf-token']).toBe('tok-1');
    xhr.progress(25, 100);
    xhr.respond(201, { id: 'doc-1', status: 'uploaded' });
    await expect(promise).resolves.toEqual({ id: 'doc-1', status: 'uploaded' });
    expect(onProgress).toHaveBeenCalledWith(0.25);
    expect(onProgress).toHaveBeenLastCalledWith(1);
  });

  it('percent-encodes the case id in the path', async () => {
    const Xhr = installFakeXhr();
    void uploadDocument('a/../b', pdf()).catch(() => {});
    expect(Xhr.instances[0]!.url).toBe('/api/cases/a%2F..%2Fb/documents');
  });

  it('normalises error envelopes and raises the session-invalid event on 401', async () => {
    const Xhr = installFakeXhr();
    const listener = vi.fn();
    window.addEventListener(AUTH_INVALID_EVENT, listener);
    const promise = uploadDocument(CASE, pdf());
    Xhr.instances[0]!.respondError(401, 'session_expired', 'req-9');
    const error = await promise.catch((caught: unknown) => caught);
    window.removeEventListener(AUTH_INVALID_EVENT, listener);
    expect(isApiError(error) && error.code).toBe('session_expired');
    expect(isApiError(error) && error.requestId).toBe('req-9');
    expect(listener).toHaveBeenCalledTimes(1);
  });

  it('maps transport failures to network_error', async () => {
    const Xhr = installFakeXhr();
    const promise = uploadDocument(CASE, pdf());
    Xhr.instances[0]!.fail();
    await expect(promise).rejects.toMatchObject({ code: 'network_error', status: 0 });
  });

  it('maps non-JSON error bodies by status', async () => {
    const Xhr = installFakeXhr();
    const promise = uploadDocument(CASE, pdf());
    Xhr.instances[0]!.respond(413, '<html>Request Entity Too Large</html>', { 'Content-Type': 'text/html' });
    await expect(promise).rejects.toMatchObject({ code: 'file_too_large', status: 413 });
  });

  it('aborts via AbortSignal', async () => {
    const Xhr = installFakeXhr();
    const controller = new AbortController();
    const promise = uploadDocument(CASE, pdf(), { signal: controller.signal });
    controller.abort();
    await expect(promise).rejects.toMatchObject({ name: 'AbortError' });
    expect(Xhr.instances[0]!.aborted).toBe(true);
  });

  it('retries once through fetch when the XHR is rejected by the Origin check', async () => {
    document.cookie = 'vd_csrf=tok-2; path=/';
    const Xhr = installFakeXhr();
    const api = installFetchMock().on('POST', PATH, () => jsonResponse({ id: 'doc-2' }, { status: 201 }));
    const promise = uploadDocument(CASE, pdf());
    Xhr.instances[0]!.respondError(403, 'origin_rejected');
    await expect(promise).resolves.toEqual({ id: 'doc-2' });
    const call = api.callsTo('POST', PATH)[0];
    expect(call?.headers.get('X-CSRF-Token')).toBe('tok-2');
    expect(call?.init.referrerPolicy).toBe('same-origin');
    expect(call?.body).toBeInstanceOf(FormData);
  });

  it('uses the fetch client when XMLHttpRequest is unavailable', async () => {
    vi.stubGlobal('XMLHttpRequest', undefined);
    const api = installFetchMock().on('POST', PATH, () => jsonResponse({ id: 'doc-3' }, { status: 201 }));
    const onProgress = vi.fn();
    await expect(uploadDocument(CASE, pdf(), { onProgress })).resolves.toEqual({ id: 'doc-3' });
    expect(api.callsTo('POST', PATH)).toHaveLength(1);
    expect(onProgress).toHaveBeenCalledWith(1);
  });
});

describe('hasPendingDocuments', () => {
  it('is true while any document is uploaded or processing', () => {
    expect(hasPendingDocuments(undefined)).toBe(false);
    expect(hasPendingDocuments([{ status: 'ready' }, { status: 'failed' }])).toBe(false);
    expect(hasPendingDocuments([{ status: 'ready' }, { status: 'uploaded' }])).toBe(true);
    expect(hasPendingDocuments([{ status: 'processing' }])).toBe(true);
  });
});
