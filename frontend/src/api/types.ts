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

/**
 * Language of document text and of AI output (cases, documents, templates, drafts). Independent of
 * the UI {@link Locale}: a Hungarian firm's drafts stay Hungarian whatever the interface language.
 */
export type ContentLanguage = 'hu' | 'en' | 'hi' | 'mr';
export const CONTENT_LANGUAGES: readonly ContentLanguage[] = ['hu', 'en', 'hi', 'mr'];

export function isContentLanguage(value: unknown): value is ContentLanguage {
  return typeof value === 'string' && (CONTENT_LANGUAGES as readonly string[]).includes(value);
}

/** A firm's jurisdiction pack (`firms.legal_profile`): Hungary or India. */
export type LegalProfile = 'hu' | 'in';
export const LEGAL_PROFILES: readonly LegalProfile[] = ['hu', 'in'];

export function isLegalProfile(value: unknown): value is LegalProfile {
  return typeof value === 'string' && (LEGAL_PROFILES as readonly string[]).includes(value);
}

/** What a legal profile allows (mirrors `PROFILES` in backend `verdictum/languages.py`). */
export interface LegalProfileSpec {
  /** Languages a document may be uploaded in. */
  document_languages: readonly ContentLanguage[];
  /** Languages of cases, templates and drafts; the firm default is one of them. */
  output_languages: readonly ContentLanguage[];
  default_content_language: ContentLanguage;
  /** `ocr_vision_fallback` of new firms; a switch to a profile where it is false turns the firm switch off. */
  vision_fallback_default: boolean;
}

/**
 * The profile registry, used where the UI must show a profile the firm does not have yet (the
 * profile switch in the firm settings). The current firm's own lists come from `me.firm`, and the
 * server validates every value again.
 */
export const LEGAL_PROFILE_SPECS: Readonly<Record<LegalProfile, LegalProfileSpec>> = {
  hu: {
    document_languages: ['hu', 'en'],
    output_languages: ['hu'],
    default_content_language: 'hu',
    vision_fallback_default: true,
  },
  in: {
    document_languages: ['en', 'hi', 'mr'],
    output_languages: ['en', 'hi', 'mr'],
    default_content_language: 'en',
    vision_fallback_default: false,
  },
};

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
  legal_profile: LegalProfile;
  /** Default language of new cases and templates (one of {@link MeFirm.output_languages}). */
  default_content_language: ContentLanguage;
  /** Languages a document may be uploaded in. */
  document_languages: ContentLanguage[];
  /** Languages a case, template or draft may be written in (Hungarian profile: `hu` only). */
  output_languages: ContentLanguage[];
  /** The firm's own switch for AI vision re-reading of low-confidence scans (upload hints). */
  ocr_vision_fallback: boolean;
  /**
   * `false` once the firm's monthly AI budget is used up: new AI work is refused with `402 ai_budget_exceeded`
   * until an administrator raises it (or the month ends). A hint only, without amounts; the server decides.
   */
  ai_available: boolean;
  /**
   * When the firm's hearing reminders are sent (FU-51): whole local hours in `timezone`, the firm's own or the
   * deployment defaults. `null` (or missing) in a firm without a hearing diary (Hungary).
   */
  hearing_reminder_times?: HearingReminderTimes | null;
}

/** When a firm's hearing reminders are sent (`firm.hearing_reminder_times` of `GET /api/auth/me`). */
export interface HearingReminderTimes {
  timezone: string;
  evening_hour: number;
  /** `false` when the firm's administrator switched the morning reminder off. */
  morning_enabled: boolean;
  morning_hour: number;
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
  /**
   * Whether the user gets the hearing reminder e-mails (India profile; on until they switch them off
   * on *Account security*). `null` in a firm without a hearing diary (Hungary).
   */
  hearing_reminders: boolean | null;
  /** The same for the reminder on the morning of a hearing (FU-51); `null` in a firm without a hearing diary. */
  hearing_reminders_morning?: boolean | null;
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
  /**
   * "Add another account": the account this browser is signed in to stays signed in as a background account
   * instead of being signed out (`409 account_limit_reached` once the browser holds the maximum).
   */
  add_account?: boolean;
}

export interface LoginResponse {
  mfa_required: boolean;
  user: Me | null;
}

/** The firm of an account signed in to this browser (`GET /api/auth/accounts`). */
export interface BrowserAccountFirm {
  id: Id;
  name: string;
  legal_profile: LegalProfile;
}

/** One account signed in to this browser: the active one or a background one it can switch to. */
export interface BrowserAccount {
  /** The session to pass to `POST /api/auth/accounts/switch`. */
  session_id: Id;
  user_id: Id;
  full_name: string;
  email: string;
  role: FirmRole;
  firm: BrowserAccountFirm;
  /** The account the browser's requests run as (`vd_session`). */
  active: boolean;
  /** Password entered, second factor not yet (only ever the active account). */
  mfa_pending: boolean;
}

/** `GET /api/auth/accounts`: the active account first, then the background ones (most recently used first). */
export interface BrowserAccounts {
  accounts: BrowserAccount[];
  /** How many accounts one browser may be signed in to at once. */
  max_accounts: number;
}

export interface SwitchAccountRequest {
  session_id: Id;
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
  /** India profile only (the server answers 422 `not_available` elsewhere). */
  hearing_reminders?: boolean;
  /** The morning reminder (FU-51); India profile only, like `hearing_reminders`. */
  hearing_reminders_morning?: boolean;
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

/** `POST /api/auth/mfa/recovery-codes`: the password and a TOTP or recovery code, as for disabling. */
export type MfaRecoveryCodesRequest = MfaDisableRequest;

/** The new recovery codes, shown once; every earlier code stops working. */
export interface MfaRecoveryCodesResponse {
  recovery_codes: string[];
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

/** The labels of a taxonomy item; `label_hi` and `label_mr` are set only for India-profile items. */
export interface TaxonomyLabels {
  label_hu: string;
  label_en: string;
  label_hi?: string | null;
  label_mr?: string | null;
}

export interface Tax extends TaxonomyLabels {
  key: string;
}

export interface TaxonomyGroups {
  case_types: Tax[];
  procedural_stages: Tax[];
  objectives: Tax[];
}

/** `GET /api/taxonomy`: the active items, which pickers offer. */
export interface Taxonomy extends TaxonomyGroups {
  /**
   * Deactivated items, only so that an existing case or template that keeps such a key shows its
   * label instead of the key. Never offered in a picker.
   */
  inactive?: TaxonomyGroups;
}

export interface Meta {
  version: string;
  llm_provider: string;
  model: string;
  demo_mode: boolean;
  ocr_engine: string;
  /** Upload size limit in MB (server-enforced; used for early client-side checks). */
  max_upload_mb?: number;
  /**
   * Content languages whose scanned pages this deployment can OCR (upload hints only: text-layer
   * PDFs and DOCX files need no OCR model).
   */
  ocr_content_languages?: ContentLanguage[];
  /** Deployment switch of the AI vision fallback (the demo provider simulates the reading, FU-30). */
  ocr_vision_fallback?: boolean;
  /**
   * Fixed rupees per US$ (`VERDICTUM_USD_INR_RATE`): the English, Hindi and Marathi interface show
   * the stored US$ amounts in rupees at this rate.
   */
  usd_inr_rate?: number;
  /** Whether this deployment sends e-mail (a batch draft's lawyer is mailed only then). */
  email_enabled?: boolean;
  /** Whether drafts can be exported as PDF (LibreOffice is installed on the server). */
  pdf_export?: boolean;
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
