import { describe, expect, it } from 'vitest';
import type { AnalysisRunSummary } from '../../../api/analysis';
import { formatEventDate, sortByPriority } from '../format';
import {
  asDecimal,
  asErrorCode,
  normalizeRun,
  normalizeRunList,
  parseAnalysisResult,
  parseSource,
} from '../normalize';
import {
  activeRunOf,
  defaultRunId,
  missingPrerequisites,
  outdatedPrerequisites,
  stepStateOf,
} from '../runs';
import { evidenceResult, factsResult, issuesResult, makeRunSummary } from './fixtures';

describe('parseAnalysisResult', () => {
  it('keeps well-formed results intact (facts, issues, evidence)', () => {
    const facts = parseAnalysisResult('facts', factsResult);
    expect(facts?.step).toBe('facts');
    if (facts?.step !== 'facts') throw new Error('unexpected step');
    expect(facts.data.parties).toHaveLength(3);
    expect(facts.data.timeline[1]).toMatchObject({ date: '2026-03', date_precision: 'month', support: 'unverified' });
    expect(facts.data.review).toEqual({ items_total: 12, supported: 9, unverified: 2, no_source: 1 });

    const issues = parseAnalysisResult('issues', issuesResult);
    if (issues?.step !== 'issues') throw new Error('unexpected step');
    expect(issues.data.issues.map((issue) => issue.position_strength)).toEqual(['strong', 'moderate', 'weak']);

    const evidence = parseAnalysisResult('evidence', evidenceResult);
    if (evidence?.step !== 'evidence') throw new Error('unexpected step');
    expect(evidence.data.items.map((item) => item.status)).toEqual([
      'supported',
      'partially_supported',
      'unsupported',
      'contradicted',
    ]);
  });

  it('returns null for non-object results', () => {
    expect(parseAnalysisResult('facts', null)).toBeNull();
    expect(parseAnalysisResult('facts', 'text')).toBeNull();
    expect(parseAnalysisResult('issues', [1, 2])).toBeNull();
  });

  it('degrades malformed shapes and rejects values outside the allow-lists', () => {
    const parsed = parseAnalysisResult('facts', {
      case_summary: 42,
      parties: 'not-a-list',
      timeline: [
        null,
        { date: '2026-07-14', date_precision: 'week', description: ['x'], sources: [{ ref: 'S1', verified: 'yes' }] },
      ],
      amounts: [{ amount: 5000000, currency: 'HUF', sources: [{ quote: 'q', verified: true, chunk_id: 7 }] }],
      claims: [{ description: 'd', claimant: 'c', support: 'totally_supported', sources: [] }],
      open_questions: ['  ', 'Valós kérdés?', 3, null],
    });
    if (parsed?.step !== 'facts') throw new Error('unexpected step');
    const { data } = parsed;
    expect(data.case_summary).toBe('42');
    expect(data.parties).toEqual([]);
    expect(data.timeline).toHaveLength(1);
    expect(data.timeline[0]).toMatchObject({ date_precision: 'unknown', description: '', support: 'unverified' });
    expect(data.timeline[0]?.sources[0]).toMatchObject({ ref: 'S1', verified: false, chunk_id: null, score: 0 });
    expect(data.amounts[0]).toMatchObject({ amount: '5000000', support: 'supported' });
    expect(data.amounts[0]?.sources[0]?.chunk_id).toBeNull();
    expect(data.claims[0]?.support).toBe('no_source');
    expect(data.open_questions).toEqual(['Valós kérdés?', '3']);
    expect(data.documents).toEqual([]);
    // No server review → counted from the parsed items.
    expect(data.review).toEqual({ items_total: 3, supported: 1, unverified: 1, no_source: 1 });
  });

  it('maps unknown enum values to cautious defaults', () => {
    const issues = parseAnalysisResult('issues', {
      issues: [{ title: 't', position_strength: 'overwhelming', supporting_points: [{ text: 'p' }] }],
    });
    if (issues?.step !== 'issues') throw new Error('unexpected step');
    expect(issues.data.issues[0]?.position_strength).toBe('unclear');
    expect(issues.data.issues[0]?.supporting_points[0]?.support).toBe('no_source');

    const evidence = parseAnalysisResult('evidence', {
      items: [{ claim: 'c', status: 'proven' }],
      missing_evidence: [{ description: 'd', priority: 'urgent' }],
    });
    if (evidence?.step !== 'evidence') throw new Error('unexpected step');
    expect(evidence.data.items[0]?.status).toBe('unsupported');
    expect(evidence.data.missing_evidence[0]?.priority).toBe('medium');
  });

  it('clamps source scores and keeps only positive integer page numbers', () => {
    expect(parseSource({ score: 250, page_no: 0 })).toMatchObject({ score: 100, page_no: null });
    expect(parseSource({ score: -5, page_no: 2.5 })).toMatchObject({ score: 0, page_no: null });
    expect(parseSource({ score: 91.5, page_no: 3 })).toMatchObject({ score: 91.5, page_no: 3 });
  });
});

describe('run normalisation', () => {
  it('drops entries without id or with an unknown step, and sorts newest first', () => {
    const runs = normalizeRunList([
      { id: 'a', step: 'facts', status: 'succeeded', created_at: '2026-10-17T08:00:00Z' },
      { id: 'b', step: 'strategy', status: 'succeeded', created_at: '2026-10-17T09:00:00Z' },
      { step: 'facts', status: 'succeeded', created_at: '2026-10-17T10:00:00Z' },
      { id: 'c', step: 'issues', status: 'exploded', created_at: '2026-10-17T11:00:00Z', error_code: 'Bad.Code' },
      'garbage',
    ]);
    expect(runs.map((run) => run.id)).toEqual(['c', 'a']);
    // An unknown status must not keep the UI polling.
    expect(runs[0]).toMatchObject({ status: 'failed', error_code: null });
  });

  it('accepts a paginated envelope', () => {
    expect(normalizeRunList({ items: [{ id: 'a', step: 'facts', status: 'queued' }], total: 1 })).toHaveLength(1);
    expect(normalizeRunList(null)).toEqual([]);
  });

  it('normalises run details and rejects malformed ones', () => {
    const run = normalizeRun({
      id: 'r1',
      step: 'facts',
      status: 'succeeded',
      created_at: '2026-10-17T08:00:00Z',
      created_by: { id: 'u1', full_name: 'Dr. Szabó Péter', email: 'x@y.hu' },
      context_info: { included_passages: 10, total_passages: 12.7, truncated: 'yes' },
      usage: { input_tokens: -1, output_tokens: 20, cost_usd: '0.5; DROP' },
    });
    // A run from before FU-36 has no excluded_duplicates: none were left out.
    expect(run.context_info).toEqual({
      included_passages: 10,
      total_passages: 12,
      truncated: false,
      estimated_tokens: 0,
      excluded_duplicates: 0,
    });
    expect(run.usage).toEqual({ input_tokens: 0, output_tokens: 20, cost_usd: null });
    expect(run.created_by?.full_name).toBe('Dr. Szabó Péter');
    expect(() => normalizeRun({ step: 'facts' })).toThrow();
  });

  it('only accepts snake_case error codes (never arbitrary i18n key paths)', () => {
    expect(asErrorCode('ai_refused')).toBe('ai_refused');
    expect(asErrorCode('errors:unknown')).toBeNull();
    expect(asErrorCode('common.status')).toBeNull();
    expect(asErrorCode(42)).toBeNull();
  });

  it('accepts plain decimals for costs only', () => {
    expect(asDecimal('0.159640')).toBe('0.159640');
    expect(asDecimal(1.5)).toBe(1.5);
    expect(asDecimal('1e9')).toBeNull();
    expect(asDecimal(Number.NaN)).toBeNull();
  });
});

describe('formatEventDate', () => {
  it('honours the date precision (Hungarian)', () => {
    expect(formatEventDate('2026-07-14', 'day', 'hu')).toBe('2026. július 14.');
    expect(formatEventDate('2026-07', 'month', 'hu')).toBe('2026. július');
    expect(formatEventDate('2026-07-14', 'month', 'hu')).toBe('2026. július');
    expect(formatEventDate('2026-07-14', 'year', 'hu')).toBe('2026');
    expect(formatEventDate('2026', 'day', 'hu')).toBe('2026');
  });

  it('formats in English and never shifts the calendar day', () => {
    expect(formatEventDate('2026-01-01', 'day', 'en')).toBe('1 January 2026');
  });

  it('falls back to the raw text for invalid or free-form dates', () => {
    expect(formatEventDate('', 'unknown', 'hu')).toBeNull();
    expect(formatEventDate('  ', 'day', 'hu')).toBeNull();
    expect(formatEventDate('2026 nyara', 'unknown', 'hu')).toBe('2026 nyara');
    expect(formatEventDate('2026-02-31', 'day', 'hu')).toBe('2026-02-31');
    expect(formatEventDate('2026-13', 'month', 'hu')).toBe('2026-13');
    expect(formatEventDate('július közepe', 'day', 'hu')).toBe('július közepe');
  });
});

describe('sortByPriority', () => {
  it('sorts high → medium → low and keeps the original order within a level', () => {
    const items = [
      { id: 1, priority: 'low' as const },
      { id: 2, priority: 'high' as const },
      { id: 3, priority: 'medium' as const },
      { id: 4, priority: 'high' as const },
    ];
    expect(sortByPriority(items).map((item) => item.id)).toEqual([2, 4, 3, 1]);
  });
});

describe('run selection helpers', () => {
  const run = (overrides: Partial<AnalysisRunSummary> & Pick<AnalysisRunSummary, 'id' | 'step'>) =>
    makeRunSummary(overrides);

  it('defaults to the latest succeeded run, else the newest run', () => {
    const runs = [
      run({ id: 'new-failed', step: 'facts', status: 'failed' }),
      run({ id: 'old-ok', step: 'facts', status: 'succeeded' }),
    ];
    expect(defaultRunId(runs)).toBe('old-ok');
    expect(defaultRunId([run({ id: 'only', step: 'facts', status: 'running' })])).toBe('only');
    expect(defaultRunId([])).toBeNull();
  });

  it('derives the step state', () => {
    expect(stepStateOf([])).toBe('none');
    expect(stepStateOf([run({ id: 'f', step: 'facts', status: 'failed' })])).toBe('failed');
    expect(
      stepStateOf([
        run({ id: 'q', step: 'facts', status: 'queued' }),
        run({ id: 's', step: 'facts', status: 'succeeded' }),
      ]),
    ).toBe('active');
    expect(activeRunOf([run({ id: 's', step: 'facts', status: 'succeeded' })])).toBeNull();
  });

  it('reports missing and outdated prerequisites', () => {
    const facts = run({
      id: 'f',
      step: 'facts',
      created_at: '2026-10-17T10:00:00Z',
      completed_at: '2026-10-17T10:05:00Z',
    });
    const issues = run({ id: 'i', step: 'issues', created_at: '2026-10-17T09:00:00Z' });
    expect(missingPrerequisites('evidence', [facts])).toEqual(['issues']);
    expect(missingPrerequisites('facts', [])).toEqual([]);
    expect(outdatedPrerequisites(issues, [facts, issues])).toEqual(['facts']);
    const laterIssues = run({ id: 'i2', step: 'issues', created_at: '2026-10-17T11:00:00Z' });
    expect(outdatedPrerequisites(laterIssues, [laterIssues, facts])).toEqual([]);
  });
});
