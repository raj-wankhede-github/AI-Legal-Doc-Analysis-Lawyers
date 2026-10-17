/**
 * Minimal `XMLHttpRequest` fake for upload tests (jsdom's real XHR would try the network).
 * Records the request (method, URL, headers, body) and lets the test drive progress and the
 * response. Install with {@link installFakeXhr}; globals are restored after each test.
 */
import { vi } from 'vitest';

type Handler = (() => void) | null;

export class FakeXhr {
  static instances: FakeXhr[] = [];
  /** Called right after `send()`; use it to answer automatically. */
  static onSend: ((xhr: FakeXhr) => void) | null = null;

  method = '';
  url = '';
  withCredentials = false;
  responseType = '';
  timeout = 0;
  status = 0;
  responseText = '';
  body: unknown = null;
  aborted = false;
  readonly requestHeaders: Record<string, string> = {};
  private responseHeaders: Record<string, string> = {};

  upload: { onprogress: ((event: ProgressEvent) => void) | null } = { onprogress: null };
  onload: Handler = null;
  onerror: Handler = null;
  ontimeout: Handler = null;
  onabort: Handler = null;

  open(method: string, url: string): void {
    this.method = method;
    this.url = url;
  }

  setRequestHeader(name: string, value: string): void {
    this.requestHeaders[name.toLowerCase()] = value;
  }

  getResponseHeader(name: string): string | null {
    return this.responseHeaders[name.toLowerCase()] ?? null;
  }

  send(body: unknown): void {
    this.body = body;
    FakeXhr.instances.push(this);
    FakeXhr.onSend?.(this);
  }

  abort(): void {
    this.aborted = true;
    this.onabort?.();
  }

  // ----- test controls -----

  progress(loaded: number, total: number): void {
    this.upload.onprogress?.({ lengthComputable: true, loaded, total } as ProgressEvent);
  }

  respond(status: number, body: unknown, headers: Record<string, string> = {}): void {
    this.status = status;
    this.responseText = typeof body === 'string' ? body : JSON.stringify(body);
    this.responseHeaders = Object.fromEntries(
      Object.entries({ 'Content-Type': 'application/json', ...headers }).map(([key, value]) => [key.toLowerCase(), value]),
    );
    this.onload?.();
  }

  respondError(status: number, code: string, requestId = 'req-upload'): void {
    this.respond(
      status,
      { error: { code, message: code, details: null }, request_id: requestId },
      { 'X-Request-ID': requestId },
    );
  }

  fail(): void {
    this.onerror?.();
  }
}

export function installFakeXhr(): typeof FakeXhr {
  FakeXhr.instances = [];
  FakeXhr.onSend = null;
  vi.stubGlobal('XMLHttpRequest', FakeXhr);
  return FakeXhr;
}
