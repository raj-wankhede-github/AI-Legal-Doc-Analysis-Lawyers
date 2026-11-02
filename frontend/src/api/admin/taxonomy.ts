/** The firm's categories: case types, procedural stages and drafting objectives (`/api/admin/taxonomy`). */
import { useMutation, useQuery, useQueryClient, type QueryClient } from '@tanstack/react-query';
import { metaKeys } from '../auth';
import { api, apiPath } from '../client';
import type { Id, TaxonomyKind } from '../types';
import { adminKeys } from './keys';

export interface AdminTaxonomyItem {
  id: Id;
  kind: TaxonomyKind;
  key: string;
  label_hu: string;
  label_en: string;
  /** Set only for India-profile items. */
  label_hi?: string | null;
  label_mr?: string | null;
  sort_order: number;
  is_active: boolean;
}

/**
 * New taxonomy item. Hungarian-profile firms send `label_hu` and `label_en`; India-profile firms
 * send `label_en` (the server mirrors it into `label_hu`) and optionally `label_hi`/`label_mr`.
 */
export interface CreateTaxonomyItemRequest {
  kind: TaxonomyKind;
  key: string;
  label_hu?: string;
  label_en: string;
  label_hi?: string | null;
  label_mr?: string | null;
  sort_order?: number;
}

/** Partial update; `label_hi`/`label_mr`: `null` removes the label. */
export interface UpdateTaxonomyItemRequest {
  label_hu?: string;
  label_en?: string;
  label_hi?: string | null;
  label_mr?: string | null;
  sort_order?: number;
  is_active?: boolean;
}

export const taxonomyApi = {
  listTaxonomy: (signal?: AbortSignal) => api.get<AdminTaxonomyItem[]>('/api/admin/taxonomy', { signal }),
  createTaxonomyItem: (body: CreateTaxonomyItemRequest) => api.post<AdminTaxonomyItem>('/api/admin/taxonomy', body),
  updateTaxonomyItem: (itemId: Id, body: UpdateTaxonomyItemRequest) =>
    api.patch<AdminTaxonomyItem>(apiPath`/api/admin/taxonomy/${itemId}`, body),
};

export function useAdminTaxonomy() {
  return useQuery({
    queryKey: adminKeys.taxonomy,
    queryFn: ({ signal }) => taxonomyApi.listTaxonomy(signal),
  });
}

function invalidateTaxonomy(queryClient: QueryClient): void {
  void queryClient.invalidateQueries({ queryKey: adminKeys.taxonomy });
  // Public taxonomy (case forms, template filters) only lists active items.
  void queryClient.invalidateQueries({ queryKey: metaKeys.taxonomy });
}

export function useCreateTaxonomyItem() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (body: CreateTaxonomyItemRequest) => taxonomyApi.createTaxonomyItem(body),
    onSuccess: (item) => {
      queryClient.setQueryData<AdminTaxonomyItem[]>(adminKeys.taxonomy, (list) => (list ? [...list, item] : list));
      invalidateTaxonomy(queryClient);
    },
  });
}

export function useUpdateTaxonomyItem() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: ({ itemId, body }: { itemId: Id; body: UpdateTaxonomyItemRequest }) =>
      taxonomyApi.updateTaxonomyItem(itemId, body),
    onSuccess: (item) => {
      queryClient.setQueryData<AdminTaxonomyItem[]>(adminKeys.taxonomy, (list) =>
        list?.map((existing) => (existing.id === item.id ? item : existing)),
      );
      invalidateTaxonomy(queryClient);
    },
  });
}
