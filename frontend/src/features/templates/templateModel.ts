/**
 * Template editor model: form values, client-side validation mirroring
 * `backend/verdictum/schemas/templates.py` + `services/templates.validate_template`, the request
 * payload, and the mapping of server-side 422 field errors back onto the form.
 */
import { isApiError } from '../../api/client';
import {
  ALLOWED_PLACEHOLDERS,
  MAX_SECTION_FIXED_TEXT,
  MAX_SECTION_INSTRUCTIONS,
  MAX_SECTION_TITLE,
  MAX_TEMPLATE_DESCRIPTION,
  MAX_TEMPLATE_NAME,
  MAX_TEMPLATE_SECTIONS,
  SECTION_KEY_PATTERN,
  type SectionKind,
  type Template,
  type TemplateFilters,
  type TemplateInput,
} from '../../api/templates';
import { isContentLanguage, type MeFirm } from '../../api/types';
import { cleanLine, cleanMultiline } from '../drafts/draftUtils';

export interface SectionFormValue {
  /** Client-only identity for React keys while sections are reordered. */
  uid: string;
  key: string;
  title: string;
  kind: SectionKind;
  instructions: string;
  fixed_text: string;
  required: boolean;
}

export interface TemplateFormValues {
  name: string;
  description: string;
  /** '' = not restricted. */
  case_type: string;
  procedural_stage: string;
  objective: string;
  /** Language of the drafts (content language code); '' = not known yet, the backend picks the firm default. */
  language: string;
  /** Starter template of a legal profile, not yet reviewed by an advocate (shown, never sent by the form). */
  is_starter: boolean;
  is_active: boolean;
  sections: SectionFormValue[];
}

export type ValidationCode =
  | 'required'
  | 'too_long'
  | 'invalid_key'
  | 'duplicate_key'
  | 'required_for_ai'
  | 'required_for_fixed'
  | 'no_sections'
  | 'too_many_sections'
  | 'unknown_taxonomy'
  | 'invalid';

export interface FieldError {
  code: ValidationCode;
  max?: number;
}

/** Errors keyed by field path: `name`, `case_type`, `sections`, `sections.2.key`, … */
export type FormErrors = Record<string, FieldError>;

let sectionCounter = 0;

/** New client-side section identity (used only as a React key). */
export function newSectionUid(): string {
  sectionCounter += 1;
  return `section-${sectionCounter}`;
}

export function emptySection(uid: string): SectionFormValue {
  return { uid, key: '', title: '', kind: 'ai', instructions: '', fixed_text: '', required: true };
}

/** A new template's form; `language` is the firm's default ({@link defaultTemplateLanguage}). */
export function emptyTemplateForm(language: string = ''): TemplateFormValues {
  return {
    name: '',
    description: '',
    case_type: '',
    procedural_stage: '',
    objective: '',
    language,
    is_starter: false,
    is_active: true,
    sections: [emptySection(newSectionUid())],
  };
}

export function formFromTemplate(template: Template): TemplateFormValues {
  return {
    name: template.name,
    description: template.description ?? '',
    case_type: template.case_type ?? '',
    procedural_stage: template.procedural_stage ?? '',
    objective: template.objective ?? '',
    language: template.language,
    is_starter: template.is_starter,
    is_active: template.is_active,
    sections: template.sections.map((section) => ({ uid: newSectionUid(), ...section })),
  };
}

// ---------------------------------------------------------------------------------------------
// Template language (content language of the drafts, not the interface language)
// ---------------------------------------------------------------------------------------------

/**
 * Language of a new template, as the backend's `default_output_language`: the firm's default
 * content language when its legal profile allows it for drafts, else the profile's first output
 * language ('' when the firm is unknown; the backend then picks the same default).
 */
export function defaultTemplateLanguage(firm: MeFirm | null | undefined): string {
  if (!firm) return '';
  const allowed = firm.output_languages ?? [];
  return allowed.includes(firm.default_content_language) ? firm.default_content_language : (allowed[0] ?? '');
}

/**
 * Languages the template-language select offers: the firm profile's output languages, plus the
 * template's current language (a stored language may always be kept).
 */
export function templateLanguageOptions(firm: MeFirm | null | undefined, current: string): string[] {
  const options: string[] = [...(firm?.output_languages ?? [])];
  if (current && !options.includes(current)) options.push(current);
  return options;
}

// ---------------------------------------------------------------------------------------------
// Placeholders
// ---------------------------------------------------------------------------------------------

/** Same candidate pattern as the backend (`{{` + up to 100 chars without braces/newlines + `}}`). */
const PLACEHOLDER_PATTERN = /\{\{([^{}\n]{0,100})\}\}/g;

/** Placeholder-looking tokens that the backend will NOT replace (kept verbatim, paragraph flagged). */
export function unknownPlaceholders(text: string): string[] {
  const allowed = new Set<string>(ALLOWED_PLACEHOLDERS);
  const found: string[] = [];
  for (const match of text.matchAll(PLACEHOLDER_PATTERN)) {
    const name = (match[1] ?? '').trim();
    if (!allowed.has(name) && !found.includes(match[0])) found.push(match[0]);
  }
  return found;
}

/** i18n key suffix of an allowed placeholder (`case.title` → `case_title`). */
export function placeholderLabelKey(placeholder: string): string {
  return placeholder.replace(/\./g, '_');
}

// ---------------------------------------------------------------------------------------------
// Validation
// ---------------------------------------------------------------------------------------------

/** Client-side validation; mirrors the backend rules so most mistakes never reach the API. */
export function validateTemplateForm(values: TemplateFormValues): FormErrors {
  const errors: FormErrors = {};
  const name = cleanLine(values.name);
  if (!name) errors['name'] = { code: 'required' };
  else if (name.length > MAX_TEMPLATE_NAME) errors['name'] = { code: 'too_long', max: MAX_TEMPLATE_NAME };
  if (cleanMultiline(values.description).length > MAX_TEMPLATE_DESCRIPTION) {
    errors['description'] = { code: 'too_long', max: MAX_TEMPLATE_DESCRIPTION };
  }

  if (values.sections.length === 0) errors['sections'] = { code: 'no_sections' };
  else if (values.sections.length > MAX_TEMPLATE_SECTIONS) {
    errors['sections'] = { code: 'too_many_sections', max: MAX_TEMPLATE_SECTIONS };
  }

  const seen = new Set<string>();
  values.sections.forEach((section, index) => {
    const path = `sections.${index}`;
    const key = section.key.trim();
    if (!key) errors[`${path}.key`] = { code: 'required' };
    else if (!SECTION_KEY_PATTERN.test(key)) errors[`${path}.key`] = { code: 'invalid_key' };
    else if (seen.has(key)) errors[`${path}.key`] = { code: 'duplicate_key' };
    if (key) seen.add(key);

    const title = cleanLine(section.title);
    if (!title) errors[`${path}.title`] = { code: 'required' };
    else if (title.length > MAX_SECTION_TITLE) errors[`${path}.title`] = { code: 'too_long', max: MAX_SECTION_TITLE };

    if (section.kind === 'ai') {
      const instructions = cleanMultiline(section.instructions);
      if (!instructions) errors[`${path}.instructions`] = { code: 'required_for_ai' };
      else if (instructions.length > MAX_SECTION_INSTRUCTIONS) {
        errors[`${path}.instructions`] = { code: 'too_long', max: MAX_SECTION_INSTRUCTIONS };
      }
    } else {
      const fixedText = cleanMultiline(section.fixed_text);
      if (!fixedText) errors[`${path}.fixed_text`] = { code: 'required_for_fixed' };
      else if (fixedText.length > MAX_SECTION_FIXED_TEXT) {
        errors[`${path}.fixed_text`] = { code: 'too_long', max: MAX_SECTION_FIXED_TEXT };
      }
    }
  });
  return errors;
}

/**
 * Request body (cleaned like the backend; only the text matching the section kind is sent). The
 * starter flag is not sent: the server keeps it on replace (false on create); only "Mark as
 * reviewed" clears it explicitly.
 */
export function toTemplateInput(values: TemplateFormValues): TemplateInput {
  const description = cleanMultiline(values.description);
  return {
    name: cleanLine(values.name),
    description: description || null,
    case_type: values.case_type || null,
    procedural_stage: values.procedural_stage || null,
    objective: values.objective || null,
    language: isContentLanguage(values.language) ? values.language : null,
    is_active: values.is_active,
    sections: values.sections.map((section) => ({
      key: section.key.trim(),
      title: cleanLine(section.title),
      kind: section.kind,
      instructions: section.kind === 'ai' ? cleanMultiline(section.instructions) : '',
      fixed_text: section.kind === 'fixed' ? cleanMultiline(section.fixed_text) : '',
      required: section.required,
    })),
  };
}

/** True when the values differ from `initial` (section uids are ignored). */
export function isFormDirty(values: TemplateFormValues, initial: TemplateFormValues): boolean {
  const strip = (form: TemplateFormValues) =>
    JSON.stringify({ ...form, sections: form.sections.map(({ uid: _uid, ...rest }) => rest) });
  return strip(values) !== strip(initial);
}

// ---------------------------------------------------------------------------------------------
// Server errors
// ---------------------------------------------------------------------------------------------

const SERVER_CODES: Record<string, ValidationCode> = {
  duplicate_section_key: 'duplicate_key',
  required_for_ai_section: 'required_for_ai',
  required_for_fixed_section: 'required_for_fixed',
  unknown_taxonomy_key: 'unknown_taxonomy',
};

const FIELD_PATH = /^(name|description|case_type|procedural_stage|objective|language|sections(\.\d{1,2}\.(key|title|kind|instructions|fixed_text|required))?)$/;

/**
 * Maps a 422 response (`details.fields = {"sections.2.key": ["duplicate_section_key"], …}`) onto
 * form paths. Unknown paths are ignored; unknown messages become a generic "invalid value".
 */
export function serverFieldErrors(error: unknown): FormErrors {
  if (!isApiError(error) || error.status !== 422) return {};
  const fields = error.details?.['fields'];
  if (!fields || typeof fields !== 'object' || Array.isArray(fields)) return {};
  const result: FormErrors = {};
  for (const [rawPath, messages] of Object.entries(fields as Record<string, unknown>)) {
    const path = rawPath.replace(/^body\./, '');
    if (!FIELD_PATH.test(path)) continue;
    const first = Array.isArray(messages) ? messages.find((item) => typeof item === 'string') : undefined;
    const mapped = typeof first === 'string' ? SERVER_CODES[first] : undefined;
    result[path] = { code: mapped ?? (error.code === 'duplicate_section_key' ? 'duplicate_key' : 'invalid') };
  }
  return result;
}

// ---------------------------------------------------------------------------------------------
// List filters in the URL
// ---------------------------------------------------------------------------------------------

const FILTER_KEY = /^[A-Za-z0-9_-]{1,64}$/;

/** Reads template list filters from URL search params (malformed values are ignored). */
export function filtersFromSearch(params: URLSearchParams): TemplateFilters {
  const read = (name: string): string | null => {
    const value = params.get(name);
    return value && FILTER_KEY.test(value) ? value : null;
  };
  const language = params.get('language');
  return {
    case_type: read('case_type'),
    procedural_stage: read('procedural_stage'),
    objective: read('objective'),
    language: isContentLanguage(language) ? language : null,
    include_inactive: params.get('inactive') === '1',
  };
}

/**
 * True when templates of several languages can exist: the firm's profile offers more than one
 * output language, or a listed template has a language outside the profile's (kept from an earlier
 * profile). Hungarian firms then see no language column or filter.
 */
export function showsTemplateLanguages(
  firm: Pick<MeFirm, 'output_languages'> | null | undefined,
  templates: readonly { language: string }[] = [],
): boolean {
  const allowed: readonly string[] = firm?.output_languages ?? [];
  return allowed.length > 1 || templates.some((template) => !!template.language && !allowed.includes(template.language));
}
