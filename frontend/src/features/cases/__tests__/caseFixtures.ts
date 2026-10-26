/** Test data for the cases feature (mirrors the backend seed, spec §10). */
import type { CaseDetail, CaseSummary } from '../../../api/cases';
import type { UserRef } from '../../../api/types';
import { makeAdmin, makeMe } from '../../../test/fixtures';

export const CASE_ID = 'c0ffee00-0000-4000-8000-000000000001';

export const LAWYER: UserRef = { id: makeMe().id, full_name: makeMe().full_name, email: makeMe().email };
export const ADMIN: UserRef = { id: makeAdmin().id, full_name: makeAdmin().full_name, email: makeAdmin().email };
export const ASSISTANT: UserRef = {
  id: '66666666-6666-4666-8666-666666666666',
  full_name: 'Nagy Eszter',
  email: 'assistant@kovacs-tarsai.hu',
};

export function makeCaseSummary(overrides: Partial<CaseSummary> = {}): CaseSummary {
  return {
    id: CASE_ID,
    title: 'Építő-Mester Kft. kontra Lakóház Beruházó Zrt. — vállalkozási díj',
    reference_no: 'KT/2026/0412',
    case_type: 'polgari',
    procedural_stage: 'peren_kivuli',
    status: 'open',
    client_name: 'Építő-Mester Kft.',
    my_role: 'owner',
    document_count: 5,
    content_language: 'hu',
    created_at: '2026-09-01T08:00:00Z',
    updated_at: '2026-09-12T10:30:00Z',
    ...overrides,
  };
}

export function makeCaseDetail(overrides: Partial<CaseDetail> = {}): CaseDetail {
  return {
    ...makeCaseSummary(),
    opposing_party: 'Lakóház Beruházó Zrt.',
    description: 'Vállalkozási díj megfizetése iránti igény a Mintakert Lakópark kivitelezése kapcsán.',
    created_by: LAWYER,
    members: [
      { user: LAWYER, role: 'owner' },
      { user: ASSISTANT, role: 'editor' },
    ],
    counts: { documents: 5, analyses: 1, drafts: 0, questions: 2 },
    ...overrides,
  };
}
