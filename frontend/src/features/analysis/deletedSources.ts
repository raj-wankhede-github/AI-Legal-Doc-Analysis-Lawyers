/**
 * Sources of an analysis result whose document was deleted from the case after the run.
 *
 * A run stores its verified sources (quote, chunk and document id). Deleting a document deletes its passages, so
 * such a source can no longer open its passage: its chip turns grey and says so, the drawer shows the stored quote,
 * and the review banner counts the statements concerned.
 */
import { createContext } from 'react';
import type { AnalysisResult, Sourced } from '../../api/analysis';
import type { VerifiedSource } from '../../api/types';

/**
 * Ids of the case's documents, once loaded. `undefined` (still loading, or the list failed): every source looks
 * available, as before.
 */
export const CaseDocumentIdsContext = createContext<ReadonlySet<string> | undefined>(undefined);

/** The source points to a passage of a document that is no longer in the case. */
export function isDeletedSource(source: VerifiedSource, documentIds: ReadonlySet<string> | undefined): boolean {
  return (
    documentIds !== undefined && !!source.chunk_id && !!source.document_id && !documentIds.has(source.document_id)
  );
}

/** Every item of a result that carries sources (the statements the review banner counts). */
export function sourcedItems(result: AnalysisResult): Sourced[] {
  switch (result.step) {
    case 'facts':
      return [...result.data.parties, ...result.data.timeline, ...result.data.amounts, ...result.data.claims];
    case 'issues':
      return result.data.issues.flatMap((issue) => [...issue.supporting_points, ...issue.counter_arguments]);
    case 'evidence':
      return [...result.data.items, ...result.data.contradictions];
  }
}

/** Number of statements with at least one source of a deleted document (0 while the documents are unknown). */
export function countDeletedSourceStatements(
  result: AnalysisResult,
  documentIds: ReadonlySet<string> | undefined,
): number {
  if (documentIds === undefined) return 0;
  return sourcedItems(result).filter((item) => item.sources.some((source) => isDeletedSource(source, documentIds)))
    .length;
}
