/** Test data for the drafting UI (shapes mirror backend/verdictum/schemas/drafts.py). */
import type {
  DraftContent,
  DraftDetail,
  DraftParagraph,
  DraftSection,
  DraftSummary,
  DraftVersion,
  DraftVersionInfo,
} from '../../../api/drafts';
import type { Template } from '../../../api/templates';
import type { VerifiedSource } from '../../../api/types';
import { computeDraftReview } from '../normalize';

export const CASE_ID = 'c0000000-0000-4000-8000-000000000001';
export const DRAFT_ID = 'd0000000-0000-4000-8000-0000000000aa';
export const TEMPLATE_ID = '70000000-0000-4000-8000-000000000001';

export const LAWYER_REF = {
  id: '11111111-1111-4111-8111-111111111111',
  full_name: 'Dr. Szabó Péter',
  email: 'lawyer@kovacs-tarsai.hu',
};

/** `GET /api/cases/{id}` payload of the sample case with the given case role. */
export function makeCase(role: 'owner' | 'editor' | 'viewer' | null = 'editor') {
  return {
    id: CASE_ID,
    title: 'Építő-Mester Kft. kontra Lakóház Beruházó Zrt.',
    reference_no: 'KT/2026/0412',
    case_type: 'polgari',
    procedural_stage: 'peren_kivuli',
    status: 'open',
    client_name: 'Építő-Mester Kft.',
    my_role: role,
    document_count: 5,
    created_at: '2026-10-01T08:00:00Z',
    updated_at: '2026-10-17T08:00:00Z',
    opposing_party: 'Lakóház Beruházó Zrt.',
    description: null,
    created_by: null,
    members: [],
    counts: { documents: 5, analyses: 3, drafts: 1, questions: 0 },
  };
}

export function makeSource(overrides: Partial<VerifiedSource> = {}): VerifiedSource {
  return {
    ref: 'S1',
    quote: 'székhely: 1123 Budapest, Képzelet utca 8.',
    verified: true,
    score: 100,
    chunk_id: '0473dc5b-cefe-47f3-a2f3-9a374dd7eef7',
    document_id: '64d6fd92-6e19-4a90-94e9-fb2a59febef0',
    filename: '01_vallalkozasi_szerzodes.pdf',
    page_no: 1,
    label: '1. oldal',
    ...overrides,
  };
}

export function makeParagraph(overrides: Partial<DraftParagraph> = {}): DraftParagraph {
  return {
    id: 'p-00000001',
    text: 'Lakóház Beruházó Zrt. részére',
    sources: [makeSource()],
    support: 'supported',
    needs_review: false,
    review_note: null,
    edited: false,
    ...overrides,
  };
}

export function makeSection(overrides: Partial<DraftSection> = {}): DraftSection {
  return {
    key: 'cimzett',
    title: 'Címzett',
    kind: 'ai',
    paragraphs: [makeParagraph()],
    missing_information: [],
    ...overrides,
  };
}

/** Version-1 content: a fixed header, a supported, an unverified, a no-source and a marker paragraph. */
export function makeContent(sections?: DraftSection[]): DraftContent {
  const list = sections ?? [
    makeSection({
      key: 'fejlec',
      title: 'Fejléc',
      kind: 'fixed',
      paragraphs: [
        makeParagraph({
          id: 'p-0f0fc179',
          text: 'Kovács & Társai Ügyvédi Iroda\nÜgyszámunk: KT/2026/0412',
          sources: [],
          support: 'no_source',
        }),
      ],
    }),
    makeSection({
      key: 'tenyallas',
      title: 'Tényállás',
      kind: 'ai',
      paragraphs: [
        makeParagraph({ id: 'p-00000011', text: 'A felek 2026. február 10-én vállalkozási szerződést kötöttek.' }),
        makeParagraph({
          id: 'p-00000012',
          text: 'A vállalkozói díj 48 500 000 Ft.',
          sources: [makeSource({ verified: false, score: 71, quote: 'díj 48 000 000 Ft' })],
          support: 'unverified',
        }),
        makeParagraph({
          id: 'p-00000013',
          text: 'Az alperes a teljesítést nem vitatta.',
          sources: [],
          support: 'no_source',
        }),
        makeParagraph({
          id: 'p-00000014',
          text: 'A kijavítás határideje [[HIÁNYZÓ: a kijavítás határideje]] volt.',
          needs_review: true,
          review_note: 'Hiányzó adatot tartalmaz.',
        }),
      ],
      missing_information: ['a kijavítás határideje'],
    }),
  ];
  return {
    sections: list,
    missing_information: ['a kijavítás határideje', 'a közös bejárási jegyzőkönyv'],
    review: computeDraftReview(list),
    context: { included_passages: 108, total_passages: 108, truncated: false, excluded_duplicates: 0 },
    generation: {
      model: 'demo-offline',
      prompt_version: 'draft_section@2026-10-17.2',
      template_version: 1,
      output_language: null,
    },
  };
}

export function makeVersion(versionNo = 1, overrides: Partial<DraftVersion> = {}): DraftVersion {
  return {
    version_no: versionNo,
    source: versionNo === 1 ? 'ai_generate' : 'manual_edit',
    feedback: null,
    created_at: `2026-10-17T1${versionNo}:00:00Z`,
    created_by: LAWYER_REF,
    content: makeContent(),
    ...overrides,
  };
}

export function makeSummary(overrides: Partial<DraftSummary> = {}): DraftSummary {
  return {
    id: DRAFT_ID,
    case_id: CASE_ID,
    title: 'Fizetési felszólítás – Lakóház Beruházó Zrt.',
    template: { id: TEMPLATE_ID, name: 'Fizetési felszólítás (ügyvédi)' },
    status: 'draft',
    current_version_no: 1,
    generation_state: 'idle',
    generation_progress: { done: 2, total: 2 },
    generation_error_code: null,
    generation_mode: 'standard',
    created_at: '2026-10-17T10:00:00Z',
    updated_at: '2026-10-17T11:00:00Z',
    ...overrides,
  };
}

export function versionInfo(version: DraftVersion): DraftVersionInfo {
  const { content: _content, ...info } = version;
  return info;
}

/** Draft detail whose current version is the newest of `versions` (oldest first). */
export function makeDetail(versions: DraftVersion[] = [makeVersion(1)], overrides: Partial<DraftDetail> = {}): DraftDetail {
  const current = versions[versions.length - 1] ?? null;
  return {
    ...makeSummary({ current_version_no: current?.version_no ?? 0 }),
    versions: [...versions].reverse().map(versionInfo),
    current,
    ...overrides,
  };
}

export function makeTemplate(overrides: Partial<Template> = {}): Template {
  return {
    id: TEMPLATE_ID,
    name: 'Fizetési felszólítás (ügyvédi)',
    description: 'Ügyvédi fizetési felszólítás vállalkozási díj megfizetésére.',
    case_type: 'polgari',
    procedural_stage: 'peren_kivuli',
    objective: null,
    language: 'hu',
    is_starter: false,
    is_active: true,
    version: 3,
    sections: [
      { key: 'fejlec', title: 'Fejléc', kind: 'fixed', instructions: '', fixed_text: '{{firm.name}}\nKelt: {{today}}', required: true },
      { key: 'tenyallas', title: 'Tényállás', kind: 'ai', instructions: 'Foglalja össze a tényeket.', fixed_text: '', required: true },
    ],
    updated_at: '2026-10-01T08:00:00Z',
    // Unknown, as a non-admin gets it: neither the permanent delete nor the "used by drafts" note shows.
    draft_count: null,
    ...overrides,
  };
}
