/**
 * Minimal, explicit fetch mock for component/API tests (no network, no MSW dependency).
 *
 * ```ts
 * const api = installFetchMock();
 * api.on('POST', '/api/auth/login', () => errorResponse(401, 'invalid_credentials'));
 * api.on('GET', '/api/cases', { items: [], total: 0 });           // plain JSON body (200)
 * api.on('GET', /^\/api\/cases\/[^/]+$/, (req) => jsonResponse({ id: req.path.split('/')[3] }));
 * ...
 * expect(api.callsTo('POST', '/api/auth/login')[0]?.body).toEqual({ email, password });
 * expect(api.unhandled).toEqual([]);
 * ```
 * Later registrations take precedence, so a test can override a default handler.
 * `installFetchMock` uses `vi.stubGlobal`; globals are restored automatically after each test
 * (`unstubGlobals: true` in the Vitest config).
 */
import { vi } from 'vitest';

export interface MockRequest {
  method: string;
  url: URL;
  /** Path without query string, e.g. `/api/cases/123`. */
  path: string;
  headers: Headers;
  /** Parsed JSON body, the FormData instance, or the raw body. */
  body: unknown;
  init: RequestInit;
}

export type MockResponder = (request: MockRequest) => Response | Promise<Response>;

interface MockRoute {
  method: string;
  matcher: string | RegExp;
  responder: MockResponder;
  remaining: number;
}

export interface ErrorResponseOptions {
  message?: string;
  details?: Record<string, unknown> | null;
  requestId?: string;
  headers?: Record<string, string>;
}

/** JSON response (default 200). */
export function jsonResponse(
  body: unknown,
  init: { status?: number; headers?: Record<string, string> } = {},
): Response {
  return new Response(body === undefined ? null : JSON.stringify(body), {
    status: init.status ?? 200,
    headers: { 'Content-Type': 'application/json', ...init.headers },
  });
}

/** Empty response (default 204 No Content). */
export function emptyResponse(status = 204, headers: Record<string, string> = {}): Response {
  return new Response(null, { status, headers });
}

/** Backend error envelope `{error: {code, message, details}, request_id}`. */
export function errorResponse(status: number, code: string, options: ErrorResponseOptions = {}): Response {
  const requestId = options.requestId ?? 'req-test';
  return jsonResponse(
    {
      error: { code, message: options.message ?? code, details: options.details ?? null },
      request_id: requestId,
    },
    { status, headers: { 'X-Request-ID': requestId, ...options.headers } },
  );
}

function parseBody(body: BodyInit | null | undefined): unknown {
  if (body === null || body === undefined) return undefined;
  if (typeof body === 'string') {
    try {
      return JSON.parse(body);
    } catch {
      return body;
    }
  }
  return body;
}

export class FetchMock {
  readonly calls: MockRequest[] = [];
  readonly unhandled: MockRequest[] = [];
  private readonly routes: MockRoute[] = [];

  /** The function installed as `globalThis.fetch`. */
  readonly fn = vi.fn((input: RequestInfo | URL, init: RequestInit = {}) => this.handle(input, init));

  /**
   * Registers a handler. `matcher` is an exact path (query ignored) or a RegExp tested against
   * `path + search`. `response` is a responder function or a JSON body returned with status 200.
   */
  on(method: string, matcher: string | RegExp, response: MockResponder | object | null, times = Infinity): this {
    const responder: MockResponder =
      typeof response === 'function' ? (response as MockResponder) : () => jsonResponse(response);
    this.routes.push({ method: method.toUpperCase(), matcher, responder, remaining: times });
    return this;
  }

  /** Like {@link on} but only answers once. */
  once(method: string, matcher: string | RegExp, response: MockResponder | object | null): this {
    return this.on(method, matcher, response, 1);
  }

  /** Recorded requests matching method + matcher. */
  callsTo(method: string, matcher: string | RegExp): MockRequest[] {
    return this.calls.filter((call) => call.method === method.toUpperCase() && this.matches(matcher, call));
  }

  private matches(matcher: string | RegExp, request: MockRequest): boolean {
    return typeof matcher === 'string' ? matcher === request.path : matcher.test(request.path + request.url.search);
  }

  private async handle(input: RequestInfo | URL, init: RequestInit): Promise<Response> {
    const rawUrl = typeof input === 'string' ? input : input instanceof URL ? input.href : input.url;
    const url = new URL(rawUrl, window.location.origin);
    const request: MockRequest = {
      method: (init.method ?? 'GET').toUpperCase(),
      url,
      path: url.pathname,
      headers: new Headers(init.headers),
      body: parseBody(init.body),
      init,
    };
    this.calls.push(request);
    if (init.signal?.aborted) throw new DOMException('Aborted', 'AbortError');
    for (let index = this.routes.length - 1; index >= 0; index -= 1) {
      const route = this.routes[index];
      if (!route || route.remaining <= 0) continue;
      if (route.method !== request.method || !this.matches(route.matcher, request)) continue;
      route.remaining -= 1;
      return route.responder(request);
    }
    this.unhandled.push(request);
    return errorResponse(501, 'internal_error', { message: `Unhandled test request ${request.method} ${request.path}` });
  }
}

/** Installs a fresh {@link FetchMock} as the global `fetch`. */
export function installFetchMock(): FetchMock {
  const mock = new FetchMock();
  vi.stubGlobal('fetch', mock.fn);
  return mock;
}
