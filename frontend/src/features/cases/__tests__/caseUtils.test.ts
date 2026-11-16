import { describe, expect, it } from 'vitest';
import { makeFirm, makeIndiaFirm } from '../../../test/fixtures';
import {
  caseFormFromDetail,
  caseLanguageOptions,
  casePath,
  caseTabsFor,
  computeWorkflow,
  defaultCaseLanguage,
  EMPTY_CASE_FORM,
  greetingKey,
  hasCaseLanguageChoice,
  isCaseTab,
  isValidCnr,
  newCaseForm,
  normalizeCnr,
  serverFieldErrors,
  sortByUpdatedDesc,
  toCreateCaseRequest,
  toUpdateCaseRequest,
  validateCaseForm,
  type CaseFormValues,
} from '../caseUtils';

const filled: CaseFormValues = {
  ...EMPTY_CASE_FORM,
  title: '  Építő-Mester Kft. kontra Lakóház Beruházó Zrt.  ',
  case_type: 'gazdasagi',
  procedural_stage: 'peren_kivuli',
};

describe('case tabs and paths', () => {
  it('accepts only known tab names', () => {
    expect(isCaseTab('documents')).toBe(true);
    expect(isCaseTab('members')).toBe(true);
    expect(isCaseTab('bogus')).toBe(false);
    expect(isCaseTab('__proto__')).toBe(false);
    expect(isCaseTab(undefined)).toBe(false);
  });

  it('builds encoded case paths with the overview as canonical URL', () => {
    expect(casePath('abc')).toBe('/cases/abc');
    expect(casePath('abc', 'overview')).toBe('/cases/abc');
    expect(casePath('abc', 'qa')).toBe('/cases/abc/qa');
    expect(casePath('a/b?c', 'documents')).toBe('/cases/a%2Fb%3Fc/documents');
  });
});

describe('validateCaseForm', () => {
  it('requires a title, a case type and a procedural stage', () => {
    expect(validateCaseForm(EMPTY_CASE_FORM)).toEqual({
      title: { key: 'validation.required' },
      case_type: { key: 'validation.select_required' },
      procedural_stage: { key: 'validation.select_required' },
    });
    expect(validateCaseForm({ ...filled, title: '   ' }).title).toEqual({ key: 'validation.required' });
  });

  it('enforces length limits', () => {
    const errors = validateCaseForm({ ...filled, title: 'x'.repeat(301), description: 'y'.repeat(20_001) });
    expect(errors.title).toEqual({ key: 'validation.too_long', values: { max: 300 } });
    expect(errors.description).toEqual({ key: 'validation.too_long', values: { max: 20_000 } });
    expect(validateCaseForm({ ...filled, title: 'x'.repeat(300) })).toEqual({});
  });
});

describe('request serialisation', () => {
  it('trims values and omits empty optional fields on create', () => {
    expect(toCreateCaseRequest({ ...filled, client_name: ' Építő-Mester Kft. ', reference_no: '   ' })).toEqual({
      title: 'Építő-Mester Kft. kontra Lakóház Beruházó Zrt.',
      case_type: 'gazdasagi',
      procedural_stage: 'peren_kivuli',
      client_name: 'Építő-Mester Kft.',
    });
  });

  it('sends only changed fields on update and clears emptied fields with null', () => {
    const original: CaseFormValues = { ...filled, title: filled.title.trim(), reference_no: 'KT/2026/0412' };
    expect(toUpdateCaseRequest(original, original)).toEqual({});
    expect(
      toUpdateCaseRequest({ ...original, reference_no: '', status: 'closed', description: 'Új leírás' }, original),
    ).toEqual({ reference_no: null, status: 'closed', description: 'Új leírás' });
  });

  it('maps server validation field paths to form fields', () => {
    expect(serverFieldErrors(['body.title', 'reference_no', 'unknown_field', 'title'])).toEqual(['title', 'reference_no']);
    expect(serverFieldErrors(['body.content_language'])).toEqual(['content_language']);
  });
});

describe('case language', () => {
  it('is a choice only where the profile has several case languages', () => {
    expect(hasCaseLanguageChoice(makeFirm())).toBe(false);
    expect(hasCaseLanguageChoice(makeIndiaFirm())).toBe(true);
    expect(hasCaseLanguageChoice(undefined)).toBe(false);
  });

  it('starts a new case in the firm default, as the server does', () => {
    expect(defaultCaseLanguage(makeIndiaFirm())).toBe('en');
    expect(defaultCaseLanguage(makeIndiaFirm({ default_content_language: 'mr' }))).toBe('mr');
    expect(defaultCaseLanguage(makeIndiaFirm({ default_content_language: 'hu' }))).toBe('en');
    // Hungarian firms have no choice: nothing is sent and the server uses `hu`.
    expect(defaultCaseLanguage(makeFirm())).toBe('');
    expect(newCaseForm(makeFirm())).toEqual(EMPTY_CASE_FORM);
    expect(newCaseForm(makeIndiaFirm({ default_content_language: 'hi' })).content_language).toBe('hi');
  });

  it('offers the output languages plus a stored language the profile no longer allows', () => {
    expect(caseLanguageOptions(makeIndiaFirm(), 'mr')).toEqual(['en', 'hi', 'mr']);
    expect(caseLanguageOptions(makeIndiaFirm(), 'hu')).toEqual(['en', 'hi', 'mr', 'hu']);
    expect(caseLanguageOptions(makeIndiaFirm(), 'xx')).toEqual(['en', 'hi', 'mr']);
  });

  it('sends the case language on create only when chosen, and on update only when changed', () => {
    expect(toCreateCaseRequest({ ...filled, content_language: 'mr' })).toMatchObject({ content_language: 'mr' });
    expect(toCreateCaseRequest({ ...filled, content_language: '' })).not.toHaveProperty('content_language');
    expect(toCreateCaseRequest({ ...filled, content_language: 'xx' })).not.toHaveProperty('content_language');

    const original: CaseFormValues = { ...filled, content_language: 'en' };
    expect(toUpdateCaseRequest(original, original)).toEqual({});
    expect(toUpdateCaseRequest({ ...original, content_language: 'hi' }, original)).toEqual({ content_language: 'hi' });
  });

  it('reads the stored case language into the edit form', () => {
    expect(
      caseFormFromDetail({
        id: 'c1',
        title: 'Mulshi Valley Building Supplies Pvt. Ltd. v. Vikram Kulkarni (Cheque No. 004512)',
        reference_no: 'DA/2026/0138',
        case_type: 'cheque_dishonour',
        procedural_stage: 'pre_litigation',
        status: 'open',
        client_name: null,
        my_role: 'owner',
        document_count: 5,
        content_language: 'mr',
        next_hearing: null,
        created_at: '2026-10-01T08:00:00Z',
        updated_at: '2026-10-01T08:00:00Z',
        court_name: 'Judicial Magistrate First Class, Pune',
        court_case_number: null,
        cnr_number: 'MHPU010012342026',
        judge_name: null,
        court_hall: null,
        filing_date: '2026-10-05',
        opposing_advocate: null,
        opposing_party: null,
        description: null,
        created_by: null,
        members: [],
        counts: { documents: 5, analyses: 0, drafts: 0, questions: 0 },
      }).content_language,
    ).toBe('mr');
  });
});

describe('court details (India profile)', () => {
  it('shows the Hearings tab only where the profile keeps a hearing diary', () => {
    expect(caseTabsFor(makeIndiaFirm())).toEqual(['overview', 'hearings', 'documents', 'analysis', 'qa', 'drafts', 'members']);
    expect(caseTabsFor(makeFirm())).toEqual(['overview', 'documents', 'analysis', 'qa', 'drafts', 'members']);
    expect(isCaseTab('hearings')).toBe(true);
  });

  it('normalises and checks the CNR number', () => {
    expect(normalizeCnr(' mhpu-0100 1234/2026 ')).toBe('MHPU010012342026');
    expect(isValidCnr('mhpu-0100-1234-2026')).toBe(true);
    expect(isValidCnr('MHPU01001234202')).toBe(false);
    expect(validateCaseForm({ ...filled, cnr_number: 'MHPU0100' }).cnr_number?.key).toBe('validation.cnr');
    expect(validateCaseForm({ ...filled, cnr_number: '' }).cnr_number).toBeUndefined();
    expect(validateCaseForm({ ...filled, court_hall: 'x'.repeat(101) }).court_hall?.values).toEqual({ max: 100 });
  });

  it('sends the court details that are filled in, and on update only the changed ones', () => {
    const court: CaseFormValues = {
      ...filled,
      court_name: ' Court of Sessions, Pune ',
      cnr_number: 'mhpu-0100-1187-2026',
      filing_date: '2026-10-05',
    };
    expect(toCreateCaseRequest(court)).toMatchObject({
      court_name: 'Court of Sessions, Pune',
      cnr_number: 'MHPU010011872026',
      filing_date: '2026-10-05',
    });
    expect(toCreateCaseRequest(court)).not.toHaveProperty('judge_name');
    expect(toCreateCaseRequest(filled)).not.toHaveProperty('court_name'); // a Hungarian form sends none
    const original: CaseFormValues = { ...court, cnr_number: 'MHPU010011872026' };
    expect(toUpdateCaseRequest(court, original)).toEqual({}); // the same CNR, written differently
    expect(toUpdateCaseRequest({ ...original, court_hall: '12', filing_date: '' }, original)).toEqual({
      court_hall: '12',
      filing_date: null,
    });
  });
});

describe('computeWorkflow', () => {
  it('marks the first missing step as next', () => {
    const steps = computeWorkflow({ documents: 0, drafts: 0 }, []);
    expect(steps.map((step) => step.state)).toEqual(['next', 'pending', 'pending', 'pending', 'pending']);
    expect(steps[0]?.tab).toBe('documents');
  });

  it('uses analysis runs for the analysis steps', () => {
    const steps = computeWorkflow({ documents: 5, drafts: 0 }, [
      { step: 'facts', status: 'succeeded' },
      { step: 'issues', status: 'running' },
      { step: 'evidence', status: 'failed' },
    ]);
    expect(steps.map((step) => [step.key, step.state])).toEqual([
      ['documents', 'done'],
      ['facts', 'done'],
      ['issues', 'in_progress'],
      ['evidence', 'pending'],
      ['draft', 'pending'],
    ]);
  });

  it('never guesses analysis completion without the run list', () => {
    const steps = computeWorkflow({ documents: 2, drafts: 1 }, undefined);
    expect(steps.map((step) => step.state)).toEqual(['done', 'next', 'pending', 'pending', 'done']);
  });

  it('reports everything done when all steps are complete', () => {
    const runs = ['facts', 'issues', 'evidence'].map((step) => ({ step, status: 'succeeded' }));
    expect(computeWorkflow({ documents: 1, drafts: 1 }, runs).every((step) => step.state === 'done')).toBe(true);
  });
});

describe('misc helpers', () => {
  it('picks a greeting by hour', () => {
    expect(greetingKey(new Date(2026, 9, 17, 8))).toBe('greeting_morning');
    expect(greetingKey(new Date(2026, 9, 17, 14))).toBe('greeting_day');
    expect(greetingKey(new Date(2026, 9, 17, 21))).toBe('greeting_evening');
    expect(greetingKey(new Date(2026, 9, 17, 2))).toBe('greeting_evening');
  });

  it('sorts by update time without mutating the input', () => {
    const items = [
      { id: 'a', updated_at: '2026-01-01T00:00:00Z' },
      { id: 'b', updated_at: '2026-03-01T00:00:00Z' },
    ];
    expect(sortByUpdatedDesc(items).map((item) => item.id)).toEqual(['b', 'a']);
    expect(items[0]?.id).toBe('a');
  });
});
