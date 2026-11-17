import { describe, expect, it } from 'vitest';
import { cnrCheck, courtProposals, courtUpdate, nextHearingProposal } from '../ecourtsImport';
import type { EcourtsResult } from '../ecourtsParse';

const RESULT: EcourtsResult = {
  cnr: 'MHPU010099992026',
  courtName: 'District and Sessions Court,  Pune',
  caseNumber: 'SCC/567/2026',
  judge: 'Civil Judge Senior Division',
  courtHall: '12',
  filingDate: '2026-03-02',
  nextHearing: '2026-11-25',
  stage: 'Evidence',
  disposed: null,
};

const CASE = {
  court_name: 'district and sessions court, pune',
  court_case_number: null,
  judge_name: 'Civil Judge Junior Division',
  court_hall: '12',
  filing_date: null,
};

describe('courtProposals', () => {
  it('proposes what differs and lists what is the same (ignoring case and spaces)', () => {
    const { changes, same } = courtProposals(RESULT, CASE);
    expect(same).toEqual(['court_name', 'court_hall']);
    expect(changes).toEqual([
      { field: 'court_case_number', current: null, proposed: 'SCC/567/2026' },
      { field: 'judge_name', current: 'Civil Judge Junior Division', proposed: 'Civil Judge Senior Division' },
      { field: 'filing_date', current: null, proposed: '2026-03-02' },
    ]);
    expect(courtUpdate(changes, new Set(['judge_name', 'filing_date']))).toEqual({
      judge_name: 'Civil Judge Senior Division',
      filing_date: '2026-03-02',
    });
  });

  it('proposes nothing the page does not give', () => {
    expect(courtProposals({ ...RESULT, courtName: null, caseNumber: null, judge: null, courtHall: null, filingDate: null }, CASE)).toEqual({
      changes: [],
      same: [],
    });
  });
});

describe('nextHearingProposal', () => {
  it('is new, past or already in the diary', () => {
    expect(nextHearingProposal(RESULT, [], '2026-11-17')).toEqual({ date: '2026-11-25', purpose: 'Evidence', state: 'new' });
    expect(nextHearingProposal(RESULT, [], '2026-11-30')?.state).toBe('past');
    expect(nextHearingProposal(RESULT, [{ hearing_date: '2026-11-25' }], '2026-11-17')?.state).toBe('exists');
    expect(nextHearingProposal({ ...RESULT, nextHearing: null }, [], '2026-11-17')).toBeNull();
  });
});

describe('cnrCheck', () => {
  it('matches the case, refuses another case and notes a page without a CNR number', () => {
    expect(cnrCheck(RESULT, 'mhpu010099992026')).toBe('match');
    expect(cnrCheck(RESULT, 'MHPU010011112026')).toBe('mismatch');
    expect(cnrCheck({ ...RESULT, cnr: null }, 'MHPU010099992026')).toBe('missing');
  });
});
