import { describe, expect, it } from 'vitest';
import {
  casePath,
  computeWorkflow,
  EMPTY_CASE_FORM,
  greetingKey,
  isCaseTab,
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
