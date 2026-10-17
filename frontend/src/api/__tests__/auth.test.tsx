import { renderHook, waitFor } from '@testing-library/react';
import type { ReactNode } from 'react';
import { describe, expect, it } from 'vitest';
import { errorResponse, installFetchMock } from '../../test/fetchMock';
import { makeMe, makeMfaPendingMe, makeTaxonomy } from '../../test/fixtures';
import { createTestQueryClient, TestProviders } from '../../test/utils';
import {
  authKeys,
  deriveAuthStatus,
  fetchMe,
  findTaxonomyItem,
  isFullySignedIn,
  taxonomyLabel,
  useMeta,
  useTaxonomyLabel,
} from '../auth';
import { ApiError } from '../client';
import { shouldRetryQuery } from '../queryClient';

describe('auth state helpers', () => {
  it('derives the auth status from me', () => {
    expect(deriveAuthStatus(undefined)).toBe('loading');
    expect(deriveAuthStatus(null)).toBe('anonymous');
    expect(deriveAuthStatus(makeMfaPendingMe())).toBe('mfa_pending');
    expect(deriveAuthStatus(makeMe({ mfa_enrollment_required: true }))).toBe('enrollment_required');
    expect(deriveAuthStatus(makeMe())).toBe('authenticated');
    expect(deriveAuthStatus(makeMe({ mfa_enabled: true, mfa_verified: true }))).toBe('authenticated');
    expect(isFullySignedIn(makeMfaPendingMe())).toBe(false);
  });

  it('fetchMe maps 401 to null and propagates other errors', async () => {
    installFetchMock().once('GET', '/api/auth/me', () => errorResponse(401, 'not_authenticated'));
    await expect(fetchMe()).resolves.toBeNull();
    installFetchMock().once('GET', '/api/auth/me', () => errorResponse(500, 'internal_error'));
    await expect(fetchMe()).rejects.toBeInstanceOf(ApiError);
  });
});

describe('query retry policy', () => {
  it('never retries client errors and retries server/network errors twice', () => {
    expect(shouldRetryQuery(0, new ApiError({ status: 404, code: 'not_found' }))).toBe(false);
    expect(shouldRetryQuery(0, new ApiError({ status: 429, code: 'rate_limited' }))).toBe(false);
    expect(shouldRetryQuery(0, new ApiError({ status: 503, code: 'service_unavailable' }))).toBe(true);
    expect(shouldRetryQuery(1, new ApiError({ status: 0, code: 'network_error' }))).toBe(true);
    expect(shouldRetryQuery(2, new ApiError({ status: 500, code: 'internal_error' }))).toBe(false);
  });
});

describe('meta and taxonomy hooks', () => {
  function wrapper(me: ReturnType<typeof makeMe> | null) {
    const queryClient = createTestQueryClient();
    queryClient.setQueryData(authKeys.me, me);
    return function Wrapper({ children }: { children: ReactNode }) {
      return <TestProviders queryClient={queryClient}>{children}</TestProviders>;
    };
  }

  it('does not call /api/meta before the user is fully signed in', async () => {
    const api = installFetchMock();
    renderHook(() => useMeta(), { wrapper: wrapper(makeMfaPendingMe()) });
    await new Promise((resolve) => setTimeout(resolve, 20));
    expect(api.callsTo('GET', '/api/meta')).toHaveLength(0);
  });

  it('localises taxonomy labels', async () => {
    installFetchMock().on('GET', '/api/taxonomy', makeTaxonomy());
    const { result } = renderHook(() => useTaxonomyLabel(), { wrapper: wrapper(makeMe()) });
    await waitFor(() => expect(result.current('case_type', 'polgari')).toBe('Polgári jog'));
    expect(result.current('case_type', 'ismeretlen')).toBe('ismeretlen');
    expect(result.current('objective', null)).toBe('');
    const taxonomy = makeTaxonomy();
    expect(taxonomyLabel(findTaxonomyItem(taxonomy, 'procedural_stage', 'elsofoku'), 'en')).toBe('First instance');
  });
});
