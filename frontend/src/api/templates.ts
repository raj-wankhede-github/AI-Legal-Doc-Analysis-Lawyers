/**
 * Drafting templates (spec §5 "Templates & taxonomy admin").
 *
 * - `GET    /api/templates?case_type=&procedural_stage=&objective=&language=&include_inactive=` →
 *   {@link Template}[] (a taxonomy filter also matches templates that are not restricted on that axis,
 *   `language` matches exactly; `include_inactive` is honoured for firm admins only)
 * - `GET    /api/templates/{id}` → {@link Template}
 * - `POST   /api/templates` (admin) → 201 {@link Template}
 * - `PUT    /api/templates/{id}` (admin) → {@link Template} (full replacement, bumps `version`)
 * - `DELETE /api/templates/{id}` (admin) → 204 (soft deactivation; existing drafts keep it)
 *
 * Responses are normalised (`normalizeTemplate`) before they reach React: enum values are
 * checked against allow-lists and malformed shapes degrade to empty values.
 */
import { keepPreviousData, useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { api, apiPath } from './client';
import { isContentLanguage, type ContentLanguage, type Id, type IsoDateTime } from './types';

// ---------------------------------------------------------------------------------------------
// Limits mirrored from backend/verdictum/schemas/templates.py
// ---------------------------------------------------------------------------------------------

/** Section keys: lowercase letters, digits and `_`, 2–40 characters, unique within a template. */
export const SECTION_KEY_PATTERN = /^[a-z0-9_]{2,40}$/;
export const MAX_TEMPLATE_SECTIONS = 20;
export const MAX_TEMPLATE_NAME = 200;
export const MAX_TEMPLATE_DESCRIPTION = 2000;
export const MAX_SECTION_TITLE = 200;
export const MAX_SECTION_INSTRUCTIONS = 4000;
export const MAX_SECTION_FIXED_TEXT = 8000;
export const MAX_TAXONOMY_KEY = 64;

/**
 * The only placeholders the backend replaces in fixed text (plain allow-listed string
 * replacement — no template engine). Anything else stays verbatim and is flagged for review.
 */
export const ALLOWED_PLACEHOLDERS = [
  'case.title',
  'case.reference_no',
  'case.client_name',
  'case.opposing_party',
  'today',
  'firm.name',
] as const;
export type AllowedPlaceholder = (typeof ALLOWED_PLACEHOLDERS)[number];

// ---------------------------------------------------------------------------------------------
// Types (field names mirror the backend JSON)
// ---------------------------------------------------------------------------------------------

export type SectionKind = 'ai' | 'fixed';
export const SECTION_KINDS: readonly SectionKind[] = ['ai', 'fixed'];

export interface TemplateSection {
  key: string;
  title: string;
  kind: SectionKind;
  /** Instructions for the model (AI sections). */
  instructions: string;
  /** Literal text with allow-listed `{{placeholders}}` (fixed sections). */
  fixed_text: string;
  required: boolean;
}

export interface Template {
  id: Id;
  name: string;
  description: string | null;
  case_type: string | null;
  procedural_stage: string | null;
  objective: string | null;
  /**
   * Content language of the drafts made from the template, as stored (normally one of the firm's
   * output languages; a template kept from another legal profile may have another one).
   */
  language: string;
  /**
   * A starter template shipped with a legal profile: a starting point that an advocate must review
   * before use. An admin clears it with "Mark as reviewed".
   */
  is_starter: boolean;
  is_active: boolean;
  version: number;
  sections: TemplateSection[];
  updated_at: IsoDateTime;
}

/** Body of `POST /api/templates` and `PUT /api/templates/{id}`. */
export interface TemplateInput {
  name: string;
  description: string | null;
  case_type: string | null;
  procedural_stage: string | null;
  objective: string | null;
  /**
   * Language of the drafts made from the template (content, not interface): one of the firm's
   * output languages, or the stored one. `null` lets the backend choose: the firm's default
   * language on create, the stored language on replace.
   */
  language: ContentLanguage | null;
  /** `null`/omitted: `false` on create, unchanged on replace. */
  is_starter?: boolean | null;
  is_active: boolean;
  sections: TemplateSection[];
}

export interface TemplateFilters {
  case_type?: string | null;
  procedural_stage?: string | null;
  objective?: string | null;
  /** Content language of the drafts (exact match). */
  language?: string | null;
  include_inactive?: boolean;
}

// ---------------------------------------------------------------------------------------------
// Normalisation
// ---------------------------------------------------------------------------------------------

type JsonRecord = Record<string, unknown>;

function asRecord(value: unknown): JsonRecord | null {
  return value !== null && typeof value === 'object' && !Array.isArray(value) ? (value as JsonRecord) : null;
}

function asString(value: unknown): string {
  return typeof value === 'string' ? value : '';
}

function asOptionalKey(value: unknown): string | null {
  return typeof value === 'string' && value.trim() !== '' ? value : null;
}

function normalizeSection(value: unknown): TemplateSection | null {
  const record = asRecord(value);
  if (!record) return null;
  const kind = record['kind'] === 'fixed' ? 'fixed' : 'ai';
  return {
    key: asString(record['key']),
    title: asString(record['title']),
    kind,
    instructions: asString(record['instructions']),
    fixed_text: asString(record['fixed_text']),
    required: record['required'] !== false,
  };
}

/** Validates one template payload; returns `null` when it has no usable id. */
export function normalizeTemplate(value: unknown): Template | null {
  const record = asRecord(value);
  const id = record ? asString(record['id']) : '';
  if (!record || !id) return null;
  const version = record['version'];
  const sections = Array.isArray(record['sections']) ? record['sections'] : [];
  return {
    id,
    name: asString(record['name']),
    description: typeof record['description'] === 'string' ? record['description'] : null,
    case_type: asOptionalKey(record['case_type']),
    procedural_stage: asOptionalKey(record['procedural_stage']),
    objective: asOptionalKey(record['objective']),
    // The stored language as sent: a missing one stays empty (the editor then offers the firm's choices).
    language: asString(record['language']),
    is_starter: record['is_starter'] === true,
    is_active: record['is_active'] !== false,
    version: typeof version === 'number' && Number.isInteger(version) && version > 0 ? version : 1,
    sections: sections.map(normalizeSection).filter((item): item is TemplateSection => item !== null),
    updated_at: asString(record['updated_at']),
  };
}

function normalizeTemplateOrThrow(value: unknown): Template {
  const template = normalizeTemplate(value);
  if (!template) throw new Error('Malformed template response');
  return template;
}

function normalizeTemplateList(value: unknown): Template[] {
  const items = Array.isArray(value) ? value : (asRecord(value)?.['items'] ?? []);
  return (Array.isArray(items) ? items : [])
    .map(normalizeTemplate)
    .filter((item): item is Template => item !== null);
}

// ---------------------------------------------------------------------------------------------
// Keys and endpoints
// ---------------------------------------------------------------------------------------------

/** Canonical filter object (stable query key, empty values dropped). */
export function cleanTemplateFilters(filters: TemplateFilters): TemplateFilters {
  const result: TemplateFilters = {};
  if (filters.case_type) result.case_type = filters.case_type;
  if (filters.procedural_stage) result.procedural_stage = filters.procedural_stage;
  if (filters.objective) result.objective = filters.objective;
  if (isContentLanguage(filters.language)) result.language = filters.language;
  if (filters.include_inactive) result.include_inactive = true;
  return result;
}

export const templateKeys = {
  all: ['templates'] as const,
  lists: () => ['templates', 'list'] as const,
  list: (filters: TemplateFilters) => ['templates', 'list', cleanTemplateFilters(filters)] as const,
  detail: (templateId: Id) => ['templates', templateId] as const,
};

export const templatesApi = {
  list: async (filters: TemplateFilters, signal?: AbortSignal): Promise<Template[]> => {
    const clean = cleanTemplateFilters(filters);
    return normalizeTemplateList(
      await api.get<unknown>('/api/templates', {
        query: {
          case_type: clean.case_type,
          procedural_stage: clean.procedural_stage,
          objective: clean.objective,
          language: clean.language,
          include_inactive: clean.include_inactive ? 'true' : undefined,
        },
        signal,
      }),
    );
  },
  get: async (templateId: Id, signal?: AbortSignal): Promise<Template> =>
    normalizeTemplateOrThrow(await api.get<unknown>(apiPath`/api/templates/${templateId}`, { signal })),
  create: async (body: TemplateInput): Promise<Template> =>
    normalizeTemplateOrThrow(await api.post<unknown>('/api/templates', body)),
  update: async (templateId: Id, body: TemplateInput): Promise<Template> =>
    normalizeTemplateOrThrow(await api.put<unknown>(apiPath`/api/templates/${templateId}`, body)),
  deactivate: (templateId: Id): Promise<void> => api.delete(apiPath`/api/templates/${templateId}`),
};

// ---------------------------------------------------------------------------------------------
// Hooks
// ---------------------------------------------------------------------------------------------

export function useTemplates(filters: TemplateFilters, options: { enabled?: boolean } = {}) {
  return useQuery({
    queryKey: templateKeys.list(filters),
    queryFn: ({ signal }) => templatesApi.list(filters, signal),
    placeholderData: keepPreviousData,
    enabled: options.enabled ?? true,
  });
}

export function useTemplate(templateId: Id | null | undefined) {
  return useQuery({
    queryKey: templateKeys.detail(templateId ?? ''),
    queryFn: ({ signal }) => templatesApi.get(templateId ?? '', signal),
    enabled: !!templateId,
  });
}

export function useCreateTemplate() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (body: TemplateInput) => templatesApi.create(body),
    onSuccess: async (template) => {
      queryClient.setQueryData(templateKeys.detail(template.id), template);
      await queryClient.invalidateQueries({ queryKey: templateKeys.lists() });
    },
  });
}

export function useUpdateTemplate(templateId: Id) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (body: TemplateInput) => templatesApi.update(templateId, body),
    onSuccess: async (template) => {
      queryClient.setQueryData(templateKeys.detail(templateId), template);
      await queryClient.invalidateQueries({ queryKey: templateKeys.lists() });
    },
  });
}

export function useDeactivateTemplate(templateId: Id) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: () => templatesApi.deactivate(templateId),
    onSuccess: async () => {
      queryClient.setQueryData<Template>(templateKeys.detail(templateId), (current) =>
        current ? { ...current, is_active: false } : current,
      );
      await Promise.all([
        queryClient.invalidateQueries({ queryKey: templateKeys.detail(templateId), exact: true }),
        queryClient.invalidateQueries({ queryKey: templateKeys.lists() }),
      ]);
    },
  });
}
