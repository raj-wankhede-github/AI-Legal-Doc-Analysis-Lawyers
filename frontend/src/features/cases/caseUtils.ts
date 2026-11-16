/**
 * Pure helpers for the cases feature: tab routing, form validation/serialisation,
 * workflow progress and greeting selection. Kept free of React so they are easy to test.
 */
import type { CaseDetail, CaseStatus, CreateCaseRequest, UpdateCaseRequest } from '../../api/cases';
import { hasHearingDiary } from '../../api/hearings';
import { isContentLanguage, type CaseRole, type MeFirm } from '../../api/types';

// ---------------------------------------------------------------------------------------------
// Tabs / paths
// ---------------------------------------------------------------------------------------------

/** Tab segment values accepted by `/cases/:caseId/:tab` (mirrors `CASE_TABS` in router.tsx). */
export const CASE_TAB_KEYS = ['overview', 'hearings', 'documents', 'analysis', 'qa', 'drafts', 'members'] as const;
export type CaseTab = (typeof CASE_TAB_KEYS)[number];

/** Tabs whose content requires case membership (firm admins without membership see a notice). */
export const MEMBER_ONLY_TABS: ReadonlySet<CaseTab> = new Set(['hearings', 'documents', 'analysis', 'qa', 'drafts']);

/**
 * The tabs a firm's cases show: every tab, but *Hearings* only where the legal profile keeps a
 * hearing diary (India), so Hungarian firms keep exactly their six tabs.
 */
export function caseTabsFor(firm: Pick<MeFirm, 'legal_profile'> | null | undefined): readonly CaseTab[] {
  return hasHearingDiary(firm) ? CASE_TAB_KEYS : CASE_TAB_KEYS.filter((tab) => tab !== 'hearings');
}

export function isCaseTab(value: string | undefined | null): value is CaseTab {
  return typeof value === 'string' && (CASE_TAB_KEYS as readonly string[]).includes(value);
}

/** In-app path of a case (overview is the canonical `/cases/:caseId`). Segments are encoded. */
export function casePath(caseId: string, tab: CaseTab = 'overview'): string {
  const base = `/cases/${encodeURIComponent(caseId)}`;
  return tab === 'overview' ? base : `${base}/${tab}`;
}

// ---------------------------------------------------------------------------------------------
// Case form
// ---------------------------------------------------------------------------------------------

export interface CaseFormValues {
  title: string;
  reference_no: string;
  case_type: string;
  procedural_stage: string;
  client_name: string;
  opposing_party: string;
  description: string;
  status: CaseStatus;
  /** Case language (content language code); '' = not chosen, the server uses the firm default. */
  content_language: string;
  // Court details (India profile only; '' = not set).
  court_name: string;
  court_case_number: string;
  cnr_number: string;
  judge_name: string;
  court_hall: string;
  /** `YYYY-MM-DD` or ''. */
  filing_date: string;
  opposing_advocate: string;
}

export type CaseFormField = keyof CaseFormValues;

/** Client-side length limits mirroring the API schema (the API validates again and stays authoritative). */
export const CASE_FIELD_LIMITS = {
  title: 300,
  reference_no: 100,
  client_name: 300,
  opposing_party: 300,
  description: 20_000,
  court_name: 300,
  court_case_number: 100,
  judge_name: 300,
  court_hall: 100,
  opposing_advocate: 300,
} as const;

/**
 * The CNR number of eCourts as the API stores it: spaces, hyphens and slashes removed, letters in
 * capitals (`mhpu-0100-1234-2026` → `MHPU010012342026`).
 */
export function normalizeCnr(value: string): string {
  return value.replace(/[\s/-]/g, '').toUpperCase();
}

/** A CNR number is 16 Latin letters and digits (after {@link normalizeCnr}). */
export function isValidCnr(value: string): boolean {
  return /^[A-Z0-9]{16}$/.test(normalizeCnr(value));
}

export interface FieldError {
  /** i18n key in the `cases` namespace. */
  key: string;
  values?: Record<string, string | number>;
}

export type CaseFormErrors = Partial<Record<CaseFormField, FieldError>>;

export const EMPTY_CASE_FORM: CaseFormValues = {
  title: '',
  reference_no: '',
  case_type: '',
  procedural_stage: '',
  client_name: '',
  opposing_party: '',
  description: '',
  status: 'open',
  content_language: '',
  court_name: '',
  court_case_number: '',
  cnr_number: '',
  judge_name: '',
  court_hall: '',
  filing_date: '',
  opposing_advocate: '',
};

// ---------------------------------------------------------------------------------------------
// Case language
// ---------------------------------------------------------------------------------------------

/**
 * True when the firm's legal profile offers more than one case language (India: English, Hindi,
 * Marathi). Hungarian firms write every case in Hungarian, so they never see the choice.
 */
export function hasCaseLanguageChoice(firm: Pick<MeFirm, 'output_languages'> | null | undefined): boolean {
  return (firm?.output_languages.length ?? 0) > 1;
}

/**
 * Case language preselected in the new-case form, as the server resolves a missing value: the
 * firm default when the profile allows it for cases, else the profile's first output language.
 * '' when the firm has no choice (the field is then not sent).
 */
export function defaultCaseLanguage(
  firm: Pick<MeFirm, 'output_languages' | 'default_content_language'> | null | undefined,
): string {
  if (!firm || !hasCaseLanguageChoice(firm)) return '';
  const allowed = firm.output_languages;
  return allowed.includes(firm.default_content_language) ? firm.default_content_language : (allowed[0] ?? '');
}

/**
 * Case languages the select offers: the firm profile's output languages, plus the case's current
 * language when the profile no longer allows it (re-sending the stored value is accepted).
 */
export function caseLanguageOptions(firm: Pick<MeFirm, 'output_languages'> | null | undefined, current: string): string[] {
  const options: string[] = [...(firm?.output_languages ?? [])];
  if (isContentLanguage(current) && !options.includes(current)) options.push(current);
  return options;
}

/** An empty new-case form with the firm's default case language. */
export function newCaseForm(firm: Pick<MeFirm, 'output_languages' | 'default_content_language'> | null | undefined): CaseFormValues {
  return { ...EMPTY_CASE_FORM, content_language: defaultCaseLanguage(firm) };
}

export function caseFormFromDetail(detail: CaseDetail): CaseFormValues {
  return {
    title: detail.title,
    reference_no: detail.reference_no ?? '',
    case_type: detail.case_type,
    procedural_stage: detail.procedural_stage,
    client_name: detail.client_name ?? '',
    opposing_party: detail.opposing_party ?? '',
    description: detail.description ?? '',
    status: detail.status,
    content_language: detail.content_language,
    court_name: detail.court_name ?? '',
    court_case_number: detail.court_case_number ?? '',
    cnr_number: detail.cnr_number ?? '',
    judge_name: detail.judge_name ?? '',
    court_hall: detail.court_hall ?? '',
    filing_date: detail.filing_date ?? '',
    opposing_advocate: detail.opposing_advocate ?? '',
  };
}

/** Validates the case form; returns an empty object when valid. */
export function validateCaseForm(values: CaseFormValues): CaseFormErrors {
  const errors: CaseFormErrors = {};
  if (!values.title.trim()) errors.title = { key: 'validation.required' };
  if (!values.case_type) errors.case_type = { key: 'validation.select_required' };
  if (!values.procedural_stage) errors.procedural_stage = { key: 'validation.select_required' };
  for (const [field, max] of Object.entries(CASE_FIELD_LIMITS) as [keyof typeof CASE_FIELD_LIMITS, number][]) {
    if (!errors[field] && values[field].trim().length > max) {
      errors[field] = { key: 'validation.too_long', values: { max } };
    }
  }
  if (values.cnr_number.trim() && !isValidCnr(values.cnr_number)) errors.cnr_number = { key: 'validation.cnr' };
  return errors;
}

/** Optional text fields, sent trimmed (the CNR number normalised); the court details only in India. */
const OPTIONAL_TEXT_FIELDS = [
  'reference_no',
  'client_name',
  'opposing_party',
  'description',
  'court_name',
  'court_case_number',
  'cnr_number',
  'judge_name',
  'court_hall',
  'filing_date',
  'opposing_advocate',
] as const;

function cleaned(field: (typeof OPTIONAL_TEXT_FIELDS)[number], values: CaseFormValues): string {
  const value = values[field].trim();
  return field === 'cnr_number' ? normalizeCnr(value) : value;
}

/** Body for `POST /api/cases`: trimmed, optional empty fields omitted (no case language: the firm default). */
export function toCreateCaseRequest(values: CaseFormValues): CreateCaseRequest {
  const body: CreateCaseRequest = {
    title: values.title.trim(),
    case_type: values.case_type,
    procedural_stage: values.procedural_stage,
  };
  for (const field of OPTIONAL_TEXT_FIELDS) {
    const value = cleaned(field, values);
    if (value) body[field] = value;
  }
  if (isContentLanguage(values.content_language)) body.content_language = values.content_language;
  return body;
}

/** Body for `PATCH /api/cases/{id}` containing only changed fields (`null` clears a field). */
export function toUpdateCaseRequest(values: CaseFormValues, original: CaseFormValues): UpdateCaseRequest {
  const body: UpdateCaseRequest = {};
  const title = values.title.trim();
  if (title !== original.title.trim()) body.title = title;
  if (values.case_type !== original.case_type) body.case_type = values.case_type;
  if (values.procedural_stage !== original.procedural_stage) body.procedural_stage = values.procedural_stage;
  if (values.status !== original.status) body.status = values.status;
  if (values.content_language !== original.content_language && isContentLanguage(values.content_language)) {
    body.content_language = values.content_language;
  }
  for (const field of OPTIONAL_TEXT_FIELDS) {
    const value = cleaned(field, values);
    if (value !== cleaned(field, original)) body[field] = value ? value : null;
  }
  return body;
}

/** Maps API field paths (`details.fields`, e.g. `title` or `body.title`) to form fields. */
export function serverFieldErrors(fieldNames: readonly string[]): CaseFormField[] {
  const known = new Set<string>(Object.keys(EMPTY_CASE_FORM));
  const result: CaseFormField[] = [];
  for (const name of fieldNames) {
    const last = name.split('.').pop() ?? '';
    if (known.has(last) && !result.includes(last as CaseFormField)) result.push(last as CaseFormField);
  }
  return result;
}

// ---------------------------------------------------------------------------------------------
// Workflow progress
// ---------------------------------------------------------------------------------------------

export const WORKFLOW_STEPS = ['documents', 'facts', 'issues', 'evidence', 'draft'] as const;
export type WorkflowStepKey = (typeof WORKFLOW_STEPS)[number];
export type WorkflowStepState = 'done' | 'in_progress' | 'next' | 'pending';

/** Minimal view of `GET /api/cases/{id}/analyses` rows used for progress. */
export interface AnalysisRunLite {
  step: string;
  status: string;
}

export interface WorkflowStep {
  key: WorkflowStepKey;
  state: WorkflowStepState;
  /** Tab where the step is performed. */
  tab: CaseTab;
}

const STEP_TAB: Record<WorkflowStepKey, CaseTab> = {
  documents: 'documents',
  facts: 'analysis',
  issues: 'analysis',
  evidence: 'analysis',
  draft: 'drafts',
};

/**
 * Computes the five-step workflow (documents → facts → issues → evidence → draft) from the
 * case counters and, when available, the analysis run list. Without the run list the analysis
 * steps are never reported as done (no guessing from the aggregate counter).
 */
export function computeWorkflow(
  counts: Pick<CaseDetail['counts'], 'documents' | 'drafts'>,
  analyses: readonly AnalysisRunLite[] | undefined,
): WorkflowStep[] {
  const analysisState = (step: string): 'done' | 'in_progress' | null => {
    if (!analyses) return null;
    if (analyses.some((run) => run.step === step && run.status === 'succeeded')) return 'done';
    if (analyses.some((run) => run.step === step && (run.status === 'queued' || run.status === 'running'))) {
      return 'in_progress';
    }
    return null;
  };
  const raw: Record<WorkflowStepKey, 'done' | 'in_progress' | null> = {
    documents: counts.documents > 0 ? 'done' : null,
    facts: analysisState('facts'),
    issues: analysisState('issues'),
    evidence: analysisState('evidence'),
    draft: counts.drafts > 0 ? 'done' : null,
  };
  let nextAssigned = false;
  return WORKFLOW_STEPS.map((key) => {
    const value = raw[key];
    let state: WorkflowStepState;
    if (value) {
      state = value;
      if (value === 'in_progress') nextAssigned = true;
    } else if (!nextAssigned) {
      state = 'next';
      nextAssigned = true;
    } else {
      state = 'pending';
    }
    return { key, state, tab: STEP_TAB[key] };
  });
}

// ---------------------------------------------------------------------------------------------
// Misc
// ---------------------------------------------------------------------------------------------

/** Greeting key by local hour: morning (< 10), day (< 18), evening. */
export function greetingKey(date: Date = new Date()): 'greeting_morning' | 'greeting_day' | 'greeting_evening' {
  const hour = date.getHours();
  if (hour >= 4 && hour < 10) return 'greeting_morning';
  if (hour >= 10 && hour < 18) return 'greeting_day';
  return 'greeting_evening';
}

/** Sorts newest-updated first without mutating the input. */
export function sortByUpdatedDesc<T extends { updated_at: string }>(items: readonly T[]): T[] {
  return [...items].sort((a, b) => Date.parse(b.updated_at) - Date.parse(a.updated_at));
}

/** Role options in privilege order (viewer first) for role pickers. */
export const ROLE_OPTIONS: readonly CaseRole[] = ['viewer', 'editor', 'owner'];

export function isCaseRole(value: unknown): value is CaseRole {
  return value === 'viewer' || value === 'editor' || value === 'owner';
}
