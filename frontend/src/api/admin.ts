/**
 * Firm administration endpoints (`/api/admin/*`, spec §5 "Admin") plus React Query hooks.
 *
 * Shapes follow `backend/verdictum/schemas/admin.py`. Money values arrive as JSON numbers
 * (aggregates 4 decimals, single calls 6 decimals, budgets 2 decimals); the UI still formats
 * them defensively because they are rendered as text.
 *
 * Security notes:
 * - `invite_url` (contains the one-time invitation token) is returned only by the create call.
 *   It is never written to the query cache; the invitations list never contains tokens.
 * - The audit CSV export is a plain GET (cookies + SameSite=Strict); it is downloaded through
 *   {@link downloadAuditCsv} so errors (rate limit, expired session) are reported in the UI.
 */
import { keepPreviousData, useMutation, useQuery, useQueryClient, type QueryClient } from '@tanstack/react-query';
import { authKeys, metaKeys } from './auth';
import { api, apiFetch, apiPath, buildQuery, parseContentDispositionFilename, type QueryParams } from './client';
import { templateKeys } from './templates';
import type {
  ContentLanguage,
  FirmRole,
  Id,
  IsoDate,
  IsoDateTime,
  LegalProfile,
  Locale,
  Me,
  Paginated,
  TaxonomyKind,
  UserRef,
} from './types';

// ---------------------------------------------------------------------------------------------
// Types
// ---------------------------------------------------------------------------------------------

/** A firm user as seen by an administrator (no hashes, secrets or tokens). */
export interface AdminUser {
  id: Id;
  email: string;
  full_name: string;
  role: FirmRole;
  locale: Locale;
  is_active: boolean;
  mfa_enabled: boolean;
  /** Non-null only while a login lockout is in effect. */
  locked_until: IsoDateTime | null;
  failed_login_count: number;
  /** Sessions that are neither revoked nor expired. */
  active_sessions: number;
  last_login_at: IsoDateTime | null;
  created_at: IsoDateTime;
}

export interface UpdateAdminUserRequest {
  role?: FirmRole;
  is_active?: boolean;
}

/** A pending invitation (never contains the token). */
export interface AdminInvitation {
  id: Id;
  email: string;
  role: FirmRole;
  expires_at: IsoDateTime;
  created_at: IsoDateTime;
  invited_by: UserRef | null;
}

export interface CreateInvitationRequest {
  email: string;
  role: FirmRole;
}

/** Returned once by `POST /api/admin/invitations`; `invite_url` is never shown again. */
export interface InvitationCreated {
  id: Id;
  email: string;
  role: FirmRole;
  expires_at: IsoDateTime;
  invite_url: string;
}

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

export type AiUsageStatus = 'ok' | 'error' | 'refusal' | 'truncated';

export interface UsagePeriodParams {
  from: IsoDate;
  to: IsoDate;
}

export interface UsagePeriod extends UsagePeriodParams {
  days?: number;
}

export interface UsageTotals {
  cost_usd: number;
  input_tokens: number;
  output_tokens: number;
  cache_read_input_tokens: number;
  cache_creation_input_tokens?: number;
  runs: number;
  /** Calls whose status is not `ok` (error, refusal, truncated). */
  errors: number;
}

export interface UsageBudget {
  /** `null` = unlimited. */
  monthly_usd: number | null;
  /** Always the current UTC month, independent of the selected period. */
  spent_this_month_usd: number;
  remaining_usd?: number | null;
  /** True when new AI work is refused (402 `ai_budget_exceeded`). */
  exceeded?: boolean;
}

export interface UsageDay {
  date: IsoDate;
  cost_usd: number;
  runs: number;
}

export interface CaseRef {
  id: Id;
  title: string;
}

export interface UsageByUser {
  user: UserRef | null;
  cost_usd: number;
  runs: number;
}

export interface UsageByCase {
  case: CaseRef | null;
  cost_usd: number;
  runs: number;
}

export interface UsageByPurpose {
  purpose: string;
  cost_usd: number;
  runs: number;
}

/** Calls per AI feature and how many of them were cut off at the output cap (status `truncated`). */
export interface UsageByFeature {
  feature: AiFeature;
  runs: number;
  truncated: number;
}

export interface UsageCall {
  id: Id;
  purpose: string;
  model: string;
  status: AiUsageStatus;
  cost_usd: number;
  input_tokens: number;
  output_tokens: number;
  cache_read_input_tokens?: number;
  latency_ms: number;
  created_at: IsoDateTime;
  user: UserRef | null;
  case: CaseRef | null;
  error_code: string | null;
}

export interface UsageReport {
  period: UsagePeriod;
  totals: UsageTotals;
  budget: UsageBudget;
  by_day: UsageDay[];
  by_user: UsageByUser[];
  by_case: UsageByCase[];
  by_purpose: UsageByPurpose[];
  /** Only features with calls in the period, in the order of `AI_FEATURES`. */
  by_feature: UsageByFeature[];
  recent: UsageCall[];
}

export interface AuditEntry {
  id: Id;
  created_at: IsoDateTime;
  action: string;
  actor: UserRef | null;
  target_type: string | null;
  target_id: string | null;
  case_id: Id | null;
  ip: string | null;
  details: Record<string, unknown> | null;
}

/** Audit log filters (all optional; dates are inclusive UTC days). */
export interface AuditFilters {
  /** Case-insensitive action prefix, e.g. `auth.`. */
  action?: string;
  actor_id?: Id;
  from?: IsoDate;
  to?: IsoDate;
}

export interface AuditQuery extends AuditFilters {
  limit: number;
  offset: number;
}

export type JobStatus = 'queued' | 'running' | 'succeeded' | 'failed';
export const JOB_STATUSES: readonly JobStatus[] = ['queued', 'running', 'failed', 'succeeded'];

export interface AdminJob {
  id: Id;
  kind: string;
  status: JobStatus;
  attempts: number;
  max_attempts: number;
  /** `"code: short message"`; never contains secrets or document text. */
  last_error: string | null;
  case_id: Id | null;
  run_after?: IsoDateTime | null;
  created_at: IsoDateTime;
  finished_at: IsoDateTime | null;
}

export interface JobsQuery {
  status?: JobStatus;
  limit: number;
  offset: number;
}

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

export interface AuditExportResult {
  /** True when the server capped the export (`X-Export-Truncated: true`). */
  truncated: boolean;
  /** Number of matching rows reported by the server (`X-Total-Count`), when present. */
  total: number | null;
}

// ---------------------------------------------------------------------------------------------
// Query keys
// ---------------------------------------------------------------------------------------------

export const adminKeys = {
  all: ['admin'] as const,
  users: ['admin', 'users'] as const,
  invitations: ['admin', 'invitations'] as const,
  settings: ['admin', 'settings'] as const,
  aiSettings: ['admin', 'ai-settings'] as const,
  usageAll: ['admin', 'usage'] as const,
  usage: (period: UsagePeriodParams) => ['admin', 'usage', { from: period.from, to: period.to }] as const,
  /** The report without a period: the current UTC month (dashboard tile, budget notice). */
  currentMonthUsage: ['admin', 'usage', { scope: 'current_month' }] as const,
  auditAll: ['admin', 'audit'] as const,
  audit: (query: AuditQuery) => ['admin', 'audit', query] as const,
  jobsAll: ['admin', 'jobs'] as const,
  jobs: (query: JobsQuery) => ['admin', 'jobs', query] as const,
  taxonomy: ['admin', 'taxonomy'] as const,
};

// ---------------------------------------------------------------------------------------------
// Endpoint functions
// ---------------------------------------------------------------------------------------------

export const AUDIT_EXPORT_PATH = '/api/admin/audit/export.csv';

function auditFilterParams(filters: AuditFilters): QueryParams {
  return { action: filters.action, actor_id: filters.actor_id, from: filters.from, to: filters.to };
}

/** Relative URL of the CSV export for the given filters (used as the link `href`). */
export function auditExportUrl(filters: AuditFilters): string {
  return AUDIT_EXPORT_PATH + buildQuery(auditFilterParams(filters));
}

export const adminApi = {
  listUsers: (signal?: AbortSignal) => api.get<AdminUser[]>('/api/admin/users', { signal }),
  updateUser: (userId: Id, body: UpdateAdminUserRequest) =>
    api.patch<AdminUser>(apiPath`/api/admin/users/${userId}`, body),
  resetUserMfa: (userId: Id) => api.post<AdminUser>(apiPath`/api/admin/users/${userId}/reset-mfa`),
  revokeUserSessions: (userId: Id) => api.post<AdminUser>(apiPath`/api/admin/users/${userId}/revoke-sessions`),
  unlockUser: (userId: Id) => api.post<AdminUser>(apiPath`/api/admin/users/${userId}/unlock`),

  listInvitations: (signal?: AbortSignal) => api.get<AdminInvitation[]>('/api/admin/invitations', { signal }),
  createInvitation: (body: CreateInvitationRequest) => api.post<InvitationCreated>('/api/admin/invitations', body),
  revokeInvitation: (invitationId: Id) => api.delete<void>(apiPath`/api/admin/invitations/${invitationId}`),

  getSettings: (signal?: AbortSignal) => api.get<FirmSettings>('/api/admin/settings', { signal }),
  updateSettings: (body: UpdateFirmSettingsRequest) => api.patch<FirmSettings>('/api/admin/settings', body),
  installDefaults: () => api.post<InstalledDefaults>('/api/admin/settings/install-defaults'),
  getAiSettings: (signal?: AbortSignal) => api.get<AiModelSettings>('/api/admin/ai-settings', { signal }),
  updateAiSettings: (body: UpdateAiModelSettingsRequest) =>
    api.patch<AiModelSettings>('/api/admin/ai-settings', body),

  usage: (period: UsagePeriodParams, signal?: AbortSignal) =>
    api.get<UsageReport>('/api/admin/usage', { signal, query: { from: period.from, to: period.to } }),
  /** Without a period the server reports the current UTC month. */
  currentMonthUsage: (signal?: AbortSignal) => api.get<UsageReport>('/api/admin/usage', { signal }),

  audit: (query: AuditQuery, signal?: AbortSignal) =>
    api.get<Paginated<AuditEntry>>('/api/admin/audit', {
      signal,
      query: { ...auditFilterParams(query), limit: query.limit, offset: query.offset },
    }),

  jobs: (query: JobsQuery, signal?: AbortSignal) =>
    api.get<Paginated<AdminJob>>('/api/admin/jobs', {
      signal,
      query: { status: query.status, limit: query.limit, offset: query.offset },
    }),
  retryJob: (jobId: Id) => api.post<AdminJob>(apiPath`/api/admin/jobs/${jobId}/retry`),

  listTaxonomy: (signal?: AbortSignal) => api.get<AdminTaxonomyItem[]>('/api/admin/taxonomy', { signal }),
  createTaxonomyItem: (body: CreateTaxonomyItemRequest) => api.post<AdminTaxonomyItem>('/api/admin/taxonomy', body),
  updateTaxonomyItem: (itemId: Id, body: UpdateTaxonomyItemRequest) =>
    api.patch<AdminTaxonomyItem>(apiPath`/api/admin/taxonomy/${itemId}`, body),
};

/**
 * Downloads the audit CSV for the given filters and hands it to `save` (default: browser
 * download). Throws `ApiError` on failure so the caller can show a translated message.
 */
export async function downloadAuditCsv(
  filters: AuditFilters,
  save: (blob: Blob, filename: string) => void,
): Promise<AuditExportResult> {
  const response = await apiFetch(AUDIT_EXPORT_PATH, {
    method: 'GET',
    query: auditFilterParams(filters),
    timeoutMs: 0,
  });
  const blob = await response.blob();
  const filename =
    parseContentDispositionFilename(response.headers.get('Content-Disposition')) ?? 'verdictum-audit.csv';
  save(blob, filename.toLowerCase().endsWith('.csv') ? filename : `${filename}.csv`);
  const totalHeader = Number(response.headers.get('X-Total-Count'));
  return {
    truncated: response.headers.get('X-Export-Truncated') === 'true',
    total: Number.isFinite(totalHeader) && response.headers.has('X-Total-Count') ? totalHeader : null,
  };
}

// ---------------------------------------------------------------------------------------------
// Cache helpers
// ---------------------------------------------------------------------------------------------

/** Writes an updated user into the cached list and refreshes everything derived from users. */
function applyUserUpdate(queryClient: QueryClient, updated: AdminUser): void {
  queryClient.setQueryData<AdminUser[]>(adminKeys.users, (list) =>
    list?.map((user) => (user.id === updated.id ? updated : user)),
  );
  void queryClient.invalidateQueries({ queryKey: adminKeys.users });
  // Role / active changes affect the user directory (member pickers, audit actor filter).
  void queryClient.invalidateQueries({ queryKey: metaKeys.directory });
  const me = queryClient.getQueryData<Me | null>(authKeys.me);
  if (me && me.id === updated.id) void queryClient.invalidateQueries({ queryKey: authKeys.me });
}

// ---------------------------------------------------------------------------------------------
// Hooks — users & invitations
// ---------------------------------------------------------------------------------------------

export function useAdminUsers() {
  return useQuery({
    queryKey: adminKeys.users,
    queryFn: ({ signal }) => adminApi.listUsers(signal),
    staleTime: 30_000,
  });
}

export function useUpdateAdminUser() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: ({ userId, body }: { userId: Id; body: UpdateAdminUserRequest }) => adminApi.updateUser(userId, body),
    onSuccess: (user) => applyUserUpdate(queryClient, user),
  });
}

export function useResetUserMfa() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (userId: Id) => adminApi.resetUserMfa(userId),
    onSuccess: (user) => applyUserUpdate(queryClient, user),
  });
}

export function useRevokeUserSessions() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (userId: Id) => adminApi.revokeUserSessions(userId),
    onSuccess: (user) => {
      applyUserUpdate(queryClient, user);
      // The admin may have revoked their own other sessions.
      void queryClient.invalidateQueries({ queryKey: authKeys.sessions });
    },
  });
}

export function useUnlockUser() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (userId: Id) => adminApi.unlockUser(userId),
    onSuccess: (user) => applyUserUpdate(queryClient, user),
  });
}

export function useAdminInvitations() {
  return useQuery({
    queryKey: adminKeys.invitations,
    queryFn: ({ signal }) => adminApi.listInvitations(signal),
    staleTime: 30_000,
  });
}

/**
 * Creates an invitation. The response (with the one-time `invite_url`) is returned to the
 * caller only; callers should `reset()` the mutation once they copied the link into local state.
 */
export function useCreateInvitation() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (body: CreateInvitationRequest) => adminApi.createInvitation(body),
    // The response holds the one-time token: drop it from the MutationCache once unobserved.
    gcTime: 0,
    onSuccess: () => queryClient.invalidateQueries({ queryKey: adminKeys.invitations }),
  });
}

export function useRevokeInvitation() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (invitationId: Id) => adminApi.revokeInvitation(invitationId),
    onSuccess: (_data, invitationId) => {
      queryClient.setQueryData<AdminInvitation[]>(adminKeys.invitations, (list) =>
        list?.filter((invitation) => invitation.id !== invitationId),
      );
      void queryClient.invalidateQueries({ queryKey: adminKeys.invitations });
    },
  });
}

// ---------------------------------------------------------------------------------------------
// Hooks — settings & taxonomy
// ---------------------------------------------------------------------------------------------

export function useFirmSettings() {
  return useQuery({
    queryKey: adminKeys.settings,
    queryFn: ({ signal }) => adminApi.getSettings(signal),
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
    mutationFn: (body: UpdateFirmSettingsRequest) => adminApi.updateSettings(body),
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
    mutationFn: () => adminApi.installDefaults(),
    onSuccess: () => invalidateProfileDefaults(queryClient),
  });
}

/** Model and effort per AI feature; `enabled` is false for anyone but a firm administrator. */
export function useAiModelSettings(enabled = true) {
  return useQuery({
    queryKey: adminKeys.aiSettings,
    queryFn: ({ signal }) => adminApi.getAiSettings(signal),
    enabled,
  });
}

export function useUpdateAiModelSettings() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (body: UpdateAiModelSettingsRequest) => adminApi.updateAiSettings(body),
    onSuccess: (settings) => {
      queryClient.setQueryData(adminKeys.aiSettings, settings);
      void queryClient.invalidateQueries({ queryKey: adminKeys.auditAll });
    },
  });
}

export function useAdminTaxonomy() {
  return useQuery({
    queryKey: adminKeys.taxonomy,
    queryFn: ({ signal }) => adminApi.listTaxonomy(signal),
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
    mutationFn: (body: CreateTaxonomyItemRequest) => adminApi.createTaxonomyItem(body),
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
      adminApi.updateTaxonomyItem(itemId, body),
    onSuccess: (item) => {
      queryClient.setQueryData<AdminTaxonomyItem[]>(adminKeys.taxonomy, (list) =>
        list?.map((existing) => (existing.id === item.id ? item : existing)),
      );
      invalidateTaxonomy(queryClient);
    },
  });
}

// ---------------------------------------------------------------------------------------------
// Hooks — usage, audit, jobs
// ---------------------------------------------------------------------------------------------

export function useUsageReport(period: UsagePeriodParams | null) {
  return useQuery({
    queryKey: adminKeys.usage(period ?? { from: '', to: '' }),
    queryFn: ({ signal }) => {
      if (!period) throw new Error('useUsageReport: period is required');
      return adminApi.usage(period, signal);
    },
    enabled: period !== null,
    placeholderData: keepPreviousData,
    staleTime: 60_000,
  });
}

/**
 * The current month's usage report, for firm administrators only: pass `enabled = false` for any
 * other role, so that no request is made (the API answers 403). Shared by the dashboard tile and
 * the budget notice of every page, so they make one request. The notice stays mounted while the
 * administrator moves between pages, so the report is also refreshed every five minutes while the
 * window is visible (and, as every query, when it regains focus). No retry: an error only hides them.
 */
export function useCurrentMonthUsage(enabled: boolean) {
  return useQuery({
    queryKey: adminKeys.currentMonthUsage,
    queryFn: ({ signal }) => adminApi.currentMonthUsage(signal),
    enabled,
    retry: false,
    staleTime: 60_000,
    refetchInterval: 5 * 60_000,
  });
}

export function useAuditLog(query: AuditQuery | null) {
  return useQuery({
    queryKey: adminKeys.audit(query ?? { limit: 0, offset: 0 }),
    queryFn: ({ signal }) => {
      if (!query) throw new Error('useAuditLog: query is required');
      return adminApi.audit(query, signal);
    },
    enabled: query !== null,
    placeholderData: keepPreviousData,
  });
}

/** Polling interval while the visible page contains queued or running jobs. */
export const JOBS_POLL_INTERVAL_MS = 5_000;

export function useAdminJobs(query: JobsQuery) {
  return useQuery({
    queryKey: adminKeys.jobs(query),
    queryFn: ({ signal }) => adminApi.jobs(query, signal),
    placeholderData: keepPreviousData,
    refetchInterval: (current) =>
      current.state.data?.items.some((job) => job.status === 'queued' || job.status === 'running')
        ? JOBS_POLL_INTERVAL_MS
        : false,
  });
}

export function useRetryJob() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (jobId: Id) => adminApi.retryJob(jobId),
    onSettled: () => queryClient.invalidateQueries({ queryKey: adminKeys.jobsAll }),
  });
}
