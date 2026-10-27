import { act, renderHook, waitFor } from '@testing-library/react';
import { createElement, type ReactNode } from 'react';
import { describe, expect, it } from 'vitest';
import { CASE_ID, DRAFT_ID, makeDetail } from '../../features/drafts/__tests__/draftFixtures';
import { emptyResponse, installFetchMock, jsonResponse } from '../../test/fetchMock';
import { createTestQueryClient, TestProviders } from '../../test/utils';
import { draftKeys, useDeleteDraft, useDraft } from '../drafts';

const DETAIL_PATH = `/api/drafts/${DRAFT_ID}`;

describe('useDeleteDraft', () => {
  it('does not read the deleted draft again while its editor is still shown, and drops it on unmount', async () => {
    // The editor reads the draft (useDraft) and deletes it (useDeleteDraft). Dropping the cached
    // draft right after the DELETE made the still-mounted editor fetch it again: a 404 in the
    // browser console (UI check of 2026-10-27).
    const api = installFetchMock()
      .on('GET', DETAIL_PATH, () => jsonResponse(makeDetail()))
      .on('DELETE', DETAIL_PATH, () => emptyResponse())
      .on('GET', `/api/cases/${CASE_ID}/drafts`, [])
      .on('GET', `/api/cases/${CASE_ID}`, {});
    const queryClient = createTestQueryClient();
    const wrapper = ({ children }: { children: ReactNode }) => createElement(TestProviders, { queryClient, children });
    const { result, unmount } = renderHook(
      () => ({ draft: useDraft(DRAFT_ID), remove: useDeleteDraft(DRAFT_ID, CASE_ID) }),
      { wrapper },
    );
    await waitFor(() => expect(result.current.draft.isSuccess).toBe(true));
    expect(api.callsTo('GET', DETAIL_PATH)).toHaveLength(1);

    await act(async () => {
      await result.current.remove.mutateAsync();
    });
    // Re-renders after the mutation settled read nothing more.
    await act(async () => {
      await new Promise((resolve) => setTimeout(resolve, 50));
    });
    expect(api.callsTo('DELETE', DETAIL_PATH)).toHaveLength(1);
    expect(api.callsTo('GET', DETAIL_PATH)).toHaveLength(1);
    expect(queryClient.getQueryData(draftKeys.detail(DRAFT_ID))).toBeDefined();

    // Once the editor is gone, the cached draft is dropped: the old address shows "not found".
    unmount();
    expect(queryClient.getQueryData(draftKeys.detail(DRAFT_ID))).toBeUndefined();
  });

  it('keeps the cached draft when the editor unmounts without a deletion', async () => {
    installFetchMock().on('GET', DETAIL_PATH, () => jsonResponse(makeDetail()));
    const queryClient = createTestQueryClient();
    const wrapper = ({ children }: { children: ReactNode }) => createElement(TestProviders, { queryClient, children });
    const { result, unmount } = renderHook(
      () => ({ draft: useDraft(DRAFT_ID), remove: useDeleteDraft(DRAFT_ID, CASE_ID) }),
      { wrapper },
    );
    await waitFor(() => expect(result.current.draft.isSuccess).toBe(true));
    unmount();
    expect(queryClient.getQueryData(draftKeys.detail(DRAFT_ID))).toBeDefined();
  });
});
