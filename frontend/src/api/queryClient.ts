import { QueryClient } from '@tanstack/react-query';
import { isApiError } from './client';

const MAX_QUERY_RETRIES = 2;

/**
 * Retry policy: never retry 4xx (auth, permission, validation, not found, rate limit — retrying
 * cannot help and may worsen rate limiting); retry network errors and 5xx up to twice.
 */
export function shouldRetryQuery(failureCount: number, error: unknown): boolean {
  if (isApiError(error) && error.status >= 400 && error.status < 500) return false;
  return failureCount < MAX_QUERY_RETRIES;
}

/** Creates the application QueryClient with Verdictum defaults. */
export function createQueryClient(): QueryClient {
  return new QueryClient({
    defaultOptions: {
      queries: {
        retry: shouldRetryQuery,
        retryDelay: (attempt) => Math.min(1_000 * 2 ** attempt, 8_000),
        staleTime: 30_000,
        gcTime: 5 * 60_000,
        refetchOnWindowFocus: true,
      },
      mutations: {
        // Mutations are never retried automatically: AI runs, uploads and edits are not idempotent.
        retry: false,
      },
    },
  });
}
