import { describe, expect, it } from 'vitest';
import type { AnalysisResult } from '../../../api/analysis';
import { countDeletedSourceStatements, isDeletedSource, sourcedItems } from '../deletedSources';
import { parseAnalysisResult } from '../normalize';
import { DOCS, evidenceResult, factsResult, issuesResult, src } from './fixtures';

function parsed(step: AnalysisResult['step'], data: unknown): AnalysisResult {
  const result = parseAnalysisResult(step, data);
  if (!result) throw new Error(`fixture of ${step} did not parse`);
  return result;
}

const allExcept = (...deleted: (keyof typeof DOCS)[]) =>
  new Set(
    (Object.keys(DOCS) as (keyof typeof DOCS)[]).filter((key) => !deleted.includes(key)).map((key) => DOCS[key].id),
  );

describe('deleted sources of an analysis result', () => {
  it('lists the sourced statements of each step (the ones the review banner counts)', () => {
    expect(sourcedItems(parsed('facts', factsResult))).toHaveLength(factsResult.review.items_total);
    expect(sourcedItems(parsed('issues', issuesResult))).toHaveLength(issuesResult.review.items_total);
    expect(sourcedItems(parsed('evidence', evidenceResult))).toHaveLength(evidenceResult.review.items_total);
  });

  it('counts the statements with a source of a document that is no longer in the case', () => {
    const facts = parsed('facts', factsResult);
    expect(countDeletedSourceStatements(facts, allExcept())).toBe(0);
    expect(countDeletedSourceStatements(facts, allExcept('handover'))).toBe(2);
    expect(countDeletedSourceStatements(facts, allExcept('emails'))).toBe(4);
    // A statement with two deleted sources counts once.
    const evidence = parsed('evidence', evidenceResult);
    expect(countDeletedSourceStatements(evidence, allExcept('emails'))).toBe(3);
  });

  it('marks nothing while the document list is unknown', () => {
    expect(countDeletedSourceStatements(parsed('facts', factsResult), undefined)).toBe(0);
    expect(isDeletedSource(src('handover', 1, 'quote'), undefined)).toBe(false);
  });

  it('never marks a source without a passage (the unknown-source chip)', () => {
    const unknown = { ...src('handover', 1, 'quote'), chunk_id: null, document_id: null };
    expect(isDeletedSource(unknown, allExcept('handover'))).toBe(false);
    expect(isDeletedSource(src('handover', 1, 'quote'), allExcept('handover'))).toBe(true);
    expect(isDeletedSource(src('contract', 1, 'quote'), allExcept('handover'))).toBe(false);
  });
});
