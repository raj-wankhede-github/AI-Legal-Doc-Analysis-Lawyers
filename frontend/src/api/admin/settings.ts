/** Firm settings (`/api/admin/settings`) and the installation of the legal profile's missing defaults. */
import { useMutation, useQuery, useQueryClient, type QueryClient } from '@tanstack/react-query';
import { authKeys, metaKeys } from '../auth';
import { api } from '../client';
import { templateKeys } from '../templates';
import type { ContentLanguage, LegalProfile } from '../types';
import { adminKeys } from './keys';

export interface FirmSettings {
  name: string;
  mfa_required: boolean;
  /** USD; `null` = unlimited, `0` = AI disabled. */
  monthly_ai_budget_usd: number | null;
  /** Jurisdiction pack: document and output languages, categories, starter templates, prompts. */
  legal_profile: LegalProfile;
  /** Default language of new cases: one of the profile's output languages (Hungarian profile: `hu`). */
  default_content_language: ContentLanguage;
  /** Firm switch for AI vision re-reading of low-confidence scans (the deployment switch must be on too). */
  ocr_vision_fallback: boolean;
}

/**
 * Partial update. A `legal_profile` change installs the new profile's missing categories and
 * starter templates, moves a default language the new profile does not allow to the profile
 * default and, for the India profile, switches `ocr_vision_fallback` off unless the same request
 * sets it. Nothing existing is changed or deleted.
 */
export type UpdateFirmSettingsRequest = Partial<FirmSettings>;

/** `POST /api/admin/settings/install-defaults`: what was added (empty lists: nothing was missing). */
export interface InstalledDefaults {
  /** Added taxonomy items as `kind:key`. */
  taxonomy_keys: string[];
  /** Names of the added starter templates. */
  template_names: string[];
}

export const settingsApi = {
  getSettings: (signal?: AbortSignal) => api.get<FirmSettings>('/api/admin/settings', { signal }),
  updateSettings: (body: UpdateFirmSettingsRequest) => api.patch<FirmSettings>('/api/admin/settings', body),
  installDefaults: () => api.post<InstalledDefaults>('/api/admin/settings/install-defaults'),
};

export function useFirmSettings() {
  return useQuery({
    queryKey: adminKeys.settings,
    queryFn: ({ signal }) => settingsApi.getSettings(signal),
  });
}

/** Refreshes what a legal-profile change or a defaults installation adds (categories, templates). */
function invalidateProfileDefaults(queryClient: QueryClient): void {
  void queryClient.invalidateQueries({ queryKey: adminKeys.taxonomy });
  void queryClient.invalidateQueries({ queryKey: metaKeys.taxonomy });
  void queryClient.invalidateQueries({ queryKey: templateKeys.all });
}

export function useUpdateFirmSettings() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (body: UpdateFirmSettingsRequest) => settingsApi.updateSettings(body),
    onSuccess: (settings, body) => {
      queryClient.setQueryData(adminKeys.settings, settings);
      // `me.firm` carries the firm name, the MFA policy and the legal profile with its languages;
      // enabling the policy may gate the admin into MFA enrolment on the next request.
      void queryClient.invalidateQueries({ queryKey: authKeys.me });
      void queryClient.invalidateQueries({ queryKey: adminKeys.usageAll });
      if (body.legal_profile !== undefined) invalidateProfileDefaults(queryClient);
    },
  });
}

/** Installs the current legal profile's missing default categories and starter templates. */
export function useInstallDefaults() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: () => settingsApi.installDefaults(),
    onSuccess: () => invalidateProfileDefaults(queryClient),
  });
}
