import { act, renderHook } from '@testing-library/react';
import { createElement, type ReactNode } from 'react';
import { describe, expect, it, vi } from 'vitest';
import { installFetchMock, jsonResponse } from '../../test/fetchMock';
import { makeAdmin, makeIndiaFirm } from '../../test/fixtures';
import { createTestQueryClient, TestProviders } from '../../test/utils';
import {
  adminKeys,
  useInstallDefaults,
  useUpdateFirmSettings,
  type FirmSettings,
  type InstalledDefaults,
} from '../admin';
import { authKeys, metaKeys } from '../auth';
import { templateKeys } from '../templates';

const SETTINGS: FirmSettings = {
  name: 'Deshpande & Associates, Advocates',
  mfa_required: false,
  monthly_ai_budget_usd: 30,
  legal_profile: 'in',
  default_content_language: 'en',
  ocr_vision_fallback: false,
};

function setup() {
  const queryClient = createTestQueryClient();
  queryClient.setQueryData(authKeys.me, makeAdmin({ firm: makeIndiaFirm() }));
  const wrapper = ({ children }: { children: ReactNode }) => createElement(TestProviders, { queryClient, children });
  const invalidated = vi.spyOn(queryClient, 'invalidateQueries');
  const keys = (): unknown[] => invalidated.mock.calls.map(([filters]) => filters?.queryKey);
  return { queryClient, wrapper, keys };
}

describe('firm settings: legal profile', () => {
  it('installs the missing defaults and refreshes categories and templates', async () => {
    document.cookie = 'vd_csrf=tok-admin; path=/';
    const api = installFetchMock().on('POST', '/api/admin/settings/install-defaults', {
      taxonomy_keys: ['case_type:cheque_dishonour'],
      template_names: ['Legal notice u/s 138 NI Act (Marathi)'],
    });
    const { wrapper, keys } = setup();
    const { result } = renderHook(() => useInstallDefaults(), { wrapper });
    let installed: InstalledDefaults | undefined;
    await act(async () => {
      installed = await result.current.mutateAsync();
    });
    expect(installed?.template_names).toEqual(['Legal notice u/s 138 NI Act (Marathi)']);
    const call = api.callsTo('POST', '/api/admin/settings/install-defaults')[0];
    expect(call?.headers.get('X-CSRF-Token')).toBe('tok-admin');
    expect(keys()).toEqual(expect.arrayContaining([adminKeys.taxonomy, metaKeys.taxonomy, templateKeys.all]));
  });

  it('refreshes categories and templates after a profile switch, and `me` after every change', async () => {
    const api = installFetchMock().on('PATCH', '/api/admin/settings', (request) =>
      jsonResponse({ ...SETTINGS, ...(request.body as object) }),
    );
    const { queryClient, wrapper, keys } = setup();
    const { result } = renderHook(() => useUpdateFirmSettings(), { wrapper });

    await act(async () => {
      await result.current.mutateAsync({ default_content_language: 'mr' });
    });
    expect(api.callsTo('PATCH', '/api/admin/settings')[0]?.body).toEqual({ default_content_language: 'mr' });
    expect(queryClient.getQueryData(adminKeys.settings)).toMatchObject({ default_content_language: 'mr' });
    expect(keys()).toContainEqual(authKeys.me);
    expect(keys()).not.toContainEqual(templateKeys.all);

    await act(async () => {
      await result.current.mutateAsync({ legal_profile: 'hu' });
    });
    expect(keys()).toEqual(expect.arrayContaining([adminKeys.taxonomy, metaKeys.taxonomy, templateKeys.all]));
  });
});
