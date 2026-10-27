import { renderHook, waitFor } from '@testing-library/react';
import type { ReactNode } from 'react';
import { describe, expect, it } from 'vitest';
import i18n, { setLanguage } from '../../i18n';
import { emptyResponse, errorResponse, installFetchMock, jsonResponse } from '../../test/fetchMock';
import { makeMe, makeMfaPendingMe, makeTaxonomy } from '../../test/fixtures';
import { createTestQueryClient, TestProviders } from '../../test/utils';
import {
  authKeys,
  deriveAuthStatus,
  endSession,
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

describe('endSession (sign-out)', () => {
  it('resolves once the session is gone: revoked now (204) or already ended (401)', async () => {
    installFetchMock().once('POST', '/api/auth/logout', () => emptyResponse());
    await expect(endSession()).resolves.toBeUndefined();
    installFetchMock().once('POST', '/api/auth/logout', () => errorResponse(401, 'session_expired'));
    await expect(endSession()).resolves.toBeUndefined();
  });

  it('rejects while the session may still be valid (offline, 5xx)', async () => {
    installFetchMock().on('POST', '/api/auth/logout', () => {
      throw new TypeError('Failed to fetch');
    });
    await expect(endSession()).rejects.toMatchObject({ code: 'network_error' });
    installFetchMock().on('POST', '/api/auth/logout', () => errorResponse(503, 'service_unavailable'));
    await expect(endSession()).rejects.toMatchObject({ status: 503 });
  });

  it('on csrf_failed lets GET /api/auth/me re-issue the token and tries once more', async () => {
    const api = installFetchMock()
      .on('POST', '/api/auth/logout', () => errorResponse(403, 'csrf_failed'))
      .on('GET', '/api/auth/me', () => jsonResponse(makeMe()));
    await expect(endSession()).rejects.toMatchObject({ code: 'csrf_failed' });
    expect(api.callsTo('POST', '/api/auth/logout')).toHaveLength(2);
    expect(api.callsTo('GET', '/api/auth/me')).toHaveLength(1);

    // The session ended meanwhile: nothing left to sign out of.
    const gone = installFetchMock()
      .on('POST', '/api/auth/logout', () => errorResponse(403, 'csrf_failed'))
      .on('GET', '/api/auth/me', () => errorResponse(401, 'not_authenticated'));
    await expect(endSession()).resolves.toBeUndefined();
    expect(gone.callsTo('POST', '/api/auth/logout')).toHaveLength(1);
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

  it('labels taxonomy items in the UI language, falling back to English before Hungarian', () => {
    const hungarianItem = { label_hu: 'Polgári jog', label_en: 'Civil law', label_hi: null, label_mr: null };
    expect(taxonomyLabel(hungarianItem, 'hu')).toBe('Polgári jog');
    expect(taxonomyLabel(hungarianItem, 'en')).toBe('Civil law');
    // Hindi and Marathi are translations of the English interface: English, never Hungarian.
    expect(taxonomyLabel(hungarianItem, 'hi')).toBe('Civil law');
    expect(taxonomyLabel(hungarianItem, 'mr')).toBe('Civil law');
    expect(taxonomyLabel({ label_hu: 'Polgári jog', label_en: 'Civil law' }, 'hi')).toBe('Civil law');
    expect(taxonomyLabel(hungarianItem, 'de')).toBe('Civil law');

    const indiaItem = {
      label_hu: 'Criminal',
      label_en: 'Criminal',
      label_hi: 'आपराधिक',
      label_mr: 'फौजदारी',
    };
    expect(taxonomyLabel(indiaItem, 'hi')).toBe('आपराधिक');
    expect(taxonomyLabel(indiaItem, 'mr')).toBe('फौजदारी');
    expect(taxonomyLabel(indiaItem, 'en')).toBe('Criminal');
    expect(taxonomyLabel({ ...indiaItem, label_mr: '' }, 'mr')).toBe('Criminal');

    // The Hungarian label is the last resort only.
    expect(taxonomyLabel({ label_hu: 'Munkajog', label_en: '' }, 'hi')).toBe('Munkajog');
    expect(taxonomyLabel(undefined, 'hi')).toBeUndefined();
  });

  it('labels taxonomy pickers in English in the Hindi interface of a Hungarian firm', async () => {
    await setLanguage('hi');
    expect(i18n.resolvedLanguage).toBe('hi');
    installFetchMock().on('GET', '/api/taxonomy', makeTaxonomy());
    const { result } = renderHook(() => useTaxonomyLabel(), { wrapper: wrapper(makeMe({ locale: 'hi' })) });
    await waitFor(() => expect(result.current('case_type', 'polgari')).toBe('Civil law'));
    expect(result.current('procedural_stage', 'elsofoku')).toBe('First instance');
  });
});
