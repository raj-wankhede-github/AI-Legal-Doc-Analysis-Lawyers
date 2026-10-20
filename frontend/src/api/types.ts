/**
 * Shared API types (spec §5). Field names mirror the backend JSON exactly (snake_case);
 * do not rename them on the client. Feature-specific types live in `src/api/<feature>.ts`.
 */

/** UUID string issued by the backend. */
export type Id = string;
/** ISO-8601 UTC datetime string. */
export type IsoDateTime = string;
/** ISO date `YYYY-MM-DD`. */
export type IsoDate = string;

/** UI locales with a translation; the language pickers list them in `src/i18n/languages.ts`. */
export type Locale = 'hu' | 'en' | 'hi' | 'mr';

/** Firm-level role, ordered admin > lawyer > assistant. */
export type FirmRole = 'admin' | 'lawyer' | 'assistant';
export const FIRM_ROLES: readonly FirmRole[] = ['admin', 'lawyer', 'assistant'];

/** Case-level role, ordered owner > editor > viewer. */
export type CaseRole = 'owner' | 'editor' | 'viewer';
export const CASE_ROLES: readonly CaseRole[] = ['owner', 'editor', 'viewer'];

export interface UserRef {
  id: Id;
  full_name: string;
  email: string;
}

export interface MeFirm {
  id: Id;
  name: string;
  mfa_required: boolean;
}

export interface Me {
  id: Id;
  email: string;
  full_name: string;
  role: FirmRole;
  locale: Locale;
  mfa_enabled: boolean;
  mfa_verified: boolean;
  mfa_enrollment_required: boolean;
  firm: MeFirm;
}

export interface Paginated<T> {
  items: T[];
  total: number;
}

export interface PageParams {
  limit?: number;
  offset?: number;
}

export interface ApiErrorPayload {
  code: string;
  message: string;
  details: Record<string, unknown> | null;
}

/** Error envelope returned by every non-2xx response. */
export interface ApiErrorBody {
  error: ApiErrorPayload;
  request_id?: string | null;
}

// ---------------------------------------------------------------------------------------------
// Auth / account
// ---------------------------------------------------------------------------------------------

export interface LoginRequest {
  email: string;
  password: string;
}

export interface LoginResponse {
  mfa_required: boolean;
  user: Me | null;
}

export interface MfaVerifyRequest {
  code: string;
}

export interface UserResponse {
  user: Me;
}

export interface UpdateMeRequest {
  full_name?: string;
  locale?: Locale;
}

export interface ChangePasswordRequest {
  current_password: string;
  new_password: string;
}

export interface MfaSetupResponse {
  secret: string;
  otpauth_uri: string;
}

export interface MfaEnableResponse {
  recovery_codes: string[];
}

export interface MfaDisableRequest {
  password: string;
  code: string;
}

export interface SessionInfo {
  id: Id;
  created_at: IsoDateTime;
  last_seen_at: IsoDateTime;
  ip: string | null;
  user_agent: string | null;
  current: boolean;
}

export interface InvitationInfo {
  email: string;
  firm_name: string;
  role: FirmRole;
  expires_at: IsoDateTime;
}

export interface InvitationAcceptRequest {
  full_name: string;
  password: string;
  /** UI language used on the invitation page; becomes the new account's language (default `en`). */
  locale?: Locale;
}

// ---------------------------------------------------------------------------------------------
// Directory / taxonomy / meta
// ---------------------------------------------------------------------------------------------

export interface DirectoryUser {
  id: Id;
  full_name: string;
  email: string;
  role: FirmRole;
}

export type TaxonomyKind = 'case_type' | 'procedural_stage' | 'objective';

export interface Tax {
  key: string;
  label_hu: string;
  label_en: string;
}

export interface Taxonomy {
  case_types: Tax[];
  procedural_stages: Tax[];
  objectives: Tax[];
}

export interface Meta {
  version: string;
  llm_provider: string;
  model: string;
  demo_mode: boolean;
  ocr_engine: string;
  /** Upload size limit in MB (server-enforced; used for early client-side checks). */
  max_upload_mb?: number;
}

// ---------------------------------------------------------------------------------------------
// Grounding / sources (shared by analysis, Q&A and drafts)
// ---------------------------------------------------------------------------------------------

/** Grounding status of an AI-generated item (spec §8). */
export type Support = 'supported' | 'unverified' | 'no_source';

/** A model-cited source after server-side verification (spec §8 `verify_source`). */
export interface VerifiedSource {
  ref: string;
  quote: string;
  verified: boolean;
  score: number;
  chunk_id: Id | null;
  document_id: Id | null;
  filename: string | null;
  page_no: number | null;
  label: string | null;
}

/** Native Claude citation resolved to a chunk (Q&A, spec §5). */
export interface Citation {
  chunk_id: Id;
  document_id: Id;
  filename: string;
  page_no: number;
  label: string;
  cited_text: string;
}

/** Summary counters attached to verified AI output. */
export interface ReviewSummary {
  items_total: number;
  supported: number;
  unverified: number;
  no_source: number;
}

/** `GET /api/chunks/{id}`. */
export interface ChunkDetail {
  id: Id;
  document_id: Id;
  filename: string;
  page_no: number;
  label: string;
  text: string;
  char_start: number;
  char_end: number;
}
