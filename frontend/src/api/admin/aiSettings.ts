/** The Claude model and effort per AI feature (`/api/admin/ai-settings`, firm administrators only). */
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { api } from '../client';
import { adminKeys } from './keys';

/** The AI features whose Claude model and effort a firm administrator can choose (`/api/admin/ai-settings`). */
export const AI_FEATURES = ['analysis', 'draft', 'revise', 'qa', 'ocr'] as const;
export type AiFeature = (typeof AI_FEATURES)[number];

/** A Claude model id (Claude API form; on Amazon Bedrock the server adds `anthropic.`) and an effort level. */
export interface AiChoice {
  model: string;
  effort: string;
}

export interface AiFeatureSettings {
  feature: AiFeature;
  /** The firm's choice; `null` = the deployment default applies. */
  override: AiChoice | null;
  /** `VERDICTUM_AI_MODEL_*` (else `VERDICTUM_ANTHROPIC_MODEL`) and `VERDICTUM_AI_EFFORT_*`. */
  default: AiChoice;
  /** What new AI work of this feature runs with. */
  effective: AiChoice;
  /** Whether a refusal is retried server-side on another model (Claude API; never Claude Haiku 5.5). */
  server_fallback: boolean;
  /**
   * Output cap of every call of the feature, thinking included (`VERDICTUM_AI_MAX_OUTPUT_TOKENS_*`, set by the
   * deployment). An answer that reaches it is cut off (`ai_output_truncated`) and still charged.
   */
  max_output_tokens: number;
}

export interface AiModelOption {
  model: string;
  /** Effort levels the model accepts. */
  efforts: string[];
  /** Whether this deployment would retry the model's refusals server-side (same check as the features'). */
  server_fallback: boolean;
}

/** `GET /api/admin/ai-settings` (firm administrators only; nothing of it reaches other roles). */
export interface AiModelSettings {
  /** `demo`, `anthropic` or `bedrock`; the demo provider never calls Claude. */
  llm_provider: string;
  features: AiFeatureSettings[];
  /** The models a firm may choose. */
  models: AiModelOption[];
}

/** Partial update: `{model, effort}` sets a feature, `null` returns it to the deployment default. */
export interface UpdateAiModelSettingsRequest {
  features: Partial<Record<AiFeature, AiChoice | null>>;
}

export const aiSettingsApi = {
  getAiSettings: (signal?: AbortSignal) => api.get<AiModelSettings>('/api/admin/ai-settings', { signal }),
  updateAiSettings: (body: UpdateAiModelSettingsRequest) =>
    api.patch<AiModelSettings>('/api/admin/ai-settings', body),
};

/** Model and effort per AI feature; `enabled` is false for anyone but a firm administrator. */
export function useAiModelSettings(enabled = true) {
  return useQuery({
    queryKey: adminKeys.aiSettings,
    queryFn: ({ signal }) => aiSettingsApi.getAiSettings(signal),
    enabled,
  });
}

export function useUpdateAiModelSettings() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (body: UpdateAiModelSettingsRequest) => aiSettingsApi.updateAiSettings(body),
    onSuccess: (settings) => {
      queryClient.setQueryData(adminKeys.aiSettings, settings);
      void queryClient.invalidateQueries({ queryKey: adminKeys.auditAll });
    },
  });
}
