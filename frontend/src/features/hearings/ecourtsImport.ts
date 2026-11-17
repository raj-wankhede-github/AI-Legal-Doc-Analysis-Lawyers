/**
 * What the details read from an eCourts page would change on a case (FU-47): the court details that
 * differ, those already the same, the next date as a new hearing, and whether the page is the case's
 * own (its CNR number). Pure functions; the dialog is `EcourtsImportModal.tsx`.
 */
import type { CaseDetail, UpdateCaseRequest } from '../../api/cases';
import type { Hearing } from '../../api/hearings';
import type { IsoDate } from '../../api/types';
import type { EcourtsResult } from './ecourtsParse';

export type CourtField = 'court_name' | 'court_case_number' | 'judge_name' | 'court_hall' | 'filing_date';

/** The court details eCourts can fill in, in the order of the court details card. */
export const COURT_FIELDS: readonly CourtField[] = ['court_name', 'court_case_number', 'judge_name', 'court_hall', 'filing_date'];

const FROM_RESULT: Record<CourtField, (result: EcourtsResult) => string | null> = {
  court_name: (result) => result.courtName,
  court_case_number: (result) => result.caseNumber,
  judge_name: (result) => result.judge,
  court_hall: (result) => result.courtHall,
  filing_date: (result) => result.filingDate,
};

export interface CourtProposal {
  field: CourtField;
  current: string | null;
  proposed: string;
}

/** Text compared without case, outer spaces and runs of spaces. */
function sameText(a: string | null, b: string): boolean {
  const norm = (value: string): string => value.trim().replace(/\s+/g, ' ').toLowerCase();
  return a !== null && norm(a) === norm(b);
}

/** The court details eCourts gives that differ from the case's, and those already the same. */
export function courtProposals(
  result: EcourtsResult,
  caseData: Pick<CaseDetail, CourtField>,
): { changes: CourtProposal[]; same: CourtField[] } {
  const changes: CourtProposal[] = [];
  const same: CourtField[] = [];
  for (const field of COURT_FIELDS) {
    const proposed = FROM_RESULT[field](result);
    if (!proposed) continue;
    const current = caseData[field] ?? null;
    if (sameText(current, proposed)) same.push(field);
    else changes.push({ field, current, proposed });
  }
  return { changes, same };
}

/** The request of the chosen court details (`PATCH /api/cases/{id}`, case owners only). */
export function courtUpdate(changes: readonly CourtProposal[], chosen: ReadonlySet<CourtField>): UpdateCaseRequest {
  const body: UpdateCaseRequest = {};
  for (const change of changes) {
    if (chosen.has(change.field)) body[change.field] = change.proposed;
  }
  return body;
}

export interface NextHearingProposal {
  date: IsoDate;
  purpose: string | null;
  /** `new`: not in the diary; `past`: not in the diary but before today; `exists`: the diary has that day. */
  state: 'new' | 'past' | 'exists';
}

/** The next date of the eCourts page as a hearing to add, unless the diary already has a hearing that day. */
export function nextHearingProposal(
  result: EcourtsResult,
  hearings: readonly Pick<Hearing, 'hearing_date'>[],
  today: IsoDate,
): NextHearingProposal | null {
  if (!result.nextHearing) return null;
  const date = result.nextHearing;
  const state = hearings.some((hearing) => hearing.hearing_date === date) ? 'exists' : date < today ? 'past' : 'new';
  return { date, purpose: result.stage, state };
}

/** `match`, `mismatch` (the page is another case's: nothing may be applied) or `missing` (no CNR on the page). */
export function cnrCheck(result: EcourtsResult, caseCnr: string | null): 'match' | 'mismatch' | 'missing' {
  if (!result.cnr) return 'missing';
  if (caseCnr && result.cnr !== caseCnr.toUpperCase()) return 'mismatch';
  return 'match';
}
