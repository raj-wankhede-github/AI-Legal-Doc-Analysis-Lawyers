/** Source passage lookup used by citation chips and the source drawer. */
import { useQuery } from '@tanstack/react-query';
import { api, apiPath } from './client';
import type { ChunkDetail } from './types';

export const chunkKeys = {
  detail: (chunkId: string) => ['chunks', chunkId] as const,
};

export const sourcesApi = {
  chunk: (chunkId: string, signal?: AbortSignal) =>
    api.get<ChunkDetail>(apiPath`/api/chunks/${chunkId}`, { signal }),
};

/** Loads one chunk (passage) by id; disabled while `chunkId` is null. Chunks are immutable. */
export function useChunk(chunkId: string | null | undefined) {
  return useQuery({
    queryKey: chunkKeys.detail(chunkId ?? ''),
    queryFn: ({ signal }) => sourcesApi.chunk(chunkId ?? '', signal),
    enabled: !!chunkId,
    staleTime: Infinity,
  });
}
