import { act, renderHook, waitFor } from '@testing-library/react';
import { createElement, type ReactNode } from 'react';
import { describe, expect, it, vi } from 'vitest';
import { installFakeXhr } from '../../features/documents/__tests__/fakeXhr';
import { errorResponse, installFetchMock, jsonResponse } from '../../test/fetchMock';
import { makeIndiaFirm, makeMe } from '../../test/fixtures';
import { createTestQueryClient, TestProviders } from '../../test/utils';
import { authKeys } from '../auth';
import { AUTH_INVALID_EVENT, isApiError } from '../client';
import { documentKeys, documentsApi, hasPendingDocuments, uploadDocument, useUpdateDocumentLanguage } from '../documents';
import { chunkKeys } from '../sources';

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

  it('sends the document language as the multipart field `language`', async () => {
    const Xhr = installFakeXhr();
    void uploadDocument(CASE, pdf(), { language: 'mr' }).catch(() => {});
    const form = Xhr.instances[0]!.body as FormData;
    expect(form.get('language')).toBe('mr');
    expect((form.get('file') as File).name).toBe('szerzodes.pdf');
  });

  it('never sends a language that is not a content language (the server then uses the case language)', async () => {
    const Xhr = installFakeXhr();
    for (const language of [undefined, null, '', 'xx', 'HI', 'hun+eng']) {
      void uploadDocument(CASE, pdf(), { language }).catch(() => {});
    }
    expect(Xhr.instances).toHaveLength(6);
    for (const xhr of Xhr.instances) expect((xhr.body as FormData).has('language')).toBe(false);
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

describe('document language change', () => {
  const DOCUMENT = 'd0c00000-0000-4000-8000-000000000004';
  const DOCUMENT_PATH = `/api/documents/${DOCUMENT}`;

  function wrapper({ children }: { children: ReactNode }) {
    return createElement(TestProviders, { queryClient, children });
  }
  let queryClient = createTestQueryClient();

  it('PATCHes the new content language', async () => {
    document.cookie = 'vd_csrf=tok-3; path=/';
    const api = installFetchMock().on('PATCH', DOCUMENT_PATH, (request) =>
      jsonResponse({ id: DOCUMENT, status: 'uploaded', ...(request.body as object) }),
    );
    await expect(documentsApi.updateLanguage(DOCUMENT, 'hi')).resolves.toMatchObject({
      status: 'uploaded',
      content_language: 'hi',
    });
    const call = api.callsTo('PATCH', DOCUMENT_PATH)[0];
    expect(call?.body).toEqual({ content_language: 'hi' });
    expect(call?.headers.get('X-CSRF-Token')).toBe('tok-3');
  });

  it('refreshes the document, the list and the search, and drops cached passages', async () => {
    queryClient = createTestQueryClient();
    queryClient.setQueryData(authKeys.me, makeMe({ firm: makeIndiaFirm() }));
    queryClient.setQueryData(chunkKeys.detail('old-chunk'), { id: 'old-chunk' });
    const api = installFetchMock()
      .on('PATCH', DOCUMENT_PATH, () => jsonResponse({ id: DOCUMENT, status: 'uploaded', content_language: 'mr' }))
      .on('GET', DOCUMENT_PATH, { id: DOCUMENT, status: 'uploaded', content_language: 'mr', pages: [] })
      .on('GET', `/api/cases/${CASE}/documents`, []);
    const invalidate = vi.spyOn(queryClient, 'invalidateQueries');
    const { result } = renderHook(() => useUpdateDocumentLanguage(CASE, DOCUMENT), { wrapper });
    await act(async () => {
      await result.current.mutateAsync('mr');
    });
    expect(api.callsTo('PATCH', DOCUMENT_PATH)[0]?.body).toEqual({ content_language: 'mr' });
    expect(queryClient.getQueryData(chunkKeys.detail('old-chunk'))).toBeUndefined();
    const keys = invalidate.mock.calls.map(([filters]) => filters?.queryKey);
    expect(keys).toContainEqual(documentKeys.detail(DOCUMENT));
    expect(keys).toContainEqual(documentKeys.list(CASE));
    expect(keys).toContainEqual(['cases', CASE, 'search']);
    // Only the detail, not its cached pages: the worker has not replaced them yet (old text would be
    // fetched and kept); the new run's `processed_at` selects new page entries instead.
    expect(invalidate.mock.calls.map(([filters]) => filters)).toContainEqual({
      queryKey: documentKeys.detail(DOCUMENT),
      exact: true,
    });
  });

  it('caches page text per processing run of the document', () => {
    expect(documentKeys.page(DOCUMENT, 1, '2026-10-27T08:00:00Z')).not.toEqual(
      documentKeys.page(DOCUMENT, 1, '2026-10-27T08:05:00Z'),
    );
    expect(documentKeys.page(DOCUMENT, 1, null).slice(0, 2)).toEqual(documentKeys.detail(DOCUMENT));
  });

  it('refreshes the document on 409 (being processed) and keeps cached passages', async () => {
    queryClient = createTestQueryClient();
    queryClient.setQueryData(authKeys.me, makeMe({ firm: makeIndiaFirm() }));
    queryClient.setQueryData(chunkKeys.detail('chunk-1'), { id: 'chunk-1' });
    installFetchMock().on('PATCH', DOCUMENT_PATH, () => errorResponse(409, 'conflict'));
    const invalidate = vi.spyOn(queryClient, 'invalidateQueries');
    const { result } = renderHook(() => useUpdateDocumentLanguage(CASE, DOCUMENT), { wrapper });
    await act(async () => {
      await result.current.mutateAsync('hi').catch(() => undefined);
    });
    await waitFor(() => expect(result.current.isError).toBe(true));
    expect(isApiError(result.current.error) && result.current.error.status).toBe(409);
    expect(invalidate.mock.calls.map(([filters]) => filters?.queryKey)).toContainEqual(documentKeys.detail(DOCUMENT));
    expect(queryClient.getQueryData(chunkKeys.detail('chunk-1'))).toEqual({ id: 'chunk-1' });
  });

  it('does not refresh on other errors', async () => {
    queryClient = createTestQueryClient();
    queryClient.setQueryData(authKeys.me, makeMe({ firm: makeIndiaFirm() }));
    installFetchMock().on('PATCH', DOCUMENT_PATH, () =>
      errorResponse(422, 'validation_error', { details: { fields: { content_language: ['invalid_language'] } } }),
    );
    const invalidate = vi.spyOn(queryClient, 'invalidateQueries');
    const { result } = renderHook(() => useUpdateDocumentLanguage(CASE, DOCUMENT), { wrapper });
    await act(async () => {
      await result.current.mutateAsync('hu').catch(() => undefined);
    });
    await waitFor(() => expect(result.current.isError).toBe(true));
    expect(invalidate).not.toHaveBeenCalled();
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
