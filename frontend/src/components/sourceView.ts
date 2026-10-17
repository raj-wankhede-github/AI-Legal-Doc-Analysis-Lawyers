import type { Citation, VerifiedSource } from '../api/types';

/** Uniform view over verified sources (analysis/drafts) and native citations (Q&A). */
export interface SourceView {
  chunkId: string | null;
  documentId: string | null;
  filename: string | null;
  pageNo: number | null;
  pageLabel: string | null;
  quote: string;
  verified: boolean;
}

export type SourceLike = VerifiedSource | Citation;

function isCitation(source: SourceLike): source is Citation {
  return 'cited_text' in source;
}

export function toSourceView(source: SourceLike): SourceView {
  if (isCitation(source)) {
    // Native citations are produced by the API from the exact passage text.
    return {
      chunkId: source.chunk_id,
      documentId: source.document_id,
      filename: source.filename,
      pageNo: source.page_no,
      pageLabel: source.label,
      quote: source.cited_text,
      verified: true,
    };
  }
  return {
    chunkId: source.chunk_id,
    documentId: source.document_id,
    filename: source.filename,
    pageNo: source.page_no,
    pageLabel: source.label,
    quote: source.quote,
    verified: source.verified,
  };
}

/** Shortens long file names in the middle, keeping the extension visible. */
export function shortenFilename(name: string, max = 28): string {
  if (name.length <= max) return name;
  const dot = name.lastIndexOf('.');
  const extension = dot > 0 && name.length - dot <= 6 ? name.slice(dot) : '';
  const keep = Math.max(4, max - extension.length - 1);
  return `${name.slice(0, keep)}…${extension}`;
}

/** Truncates a quote for tooltips. */
export function truncateText(text: string, max = 280): string {
  return text.length <= max ? text : `${text.slice(0, max - 1).trimEnd()}…`;
}

/** In-app link to a document page; every segment is percent-encoded. */
export function documentPagePath(
  caseId: string,
  documentId: string,
  pageNo?: number | null,
  chunkId?: string | null,
): string {
  const base = `/cases/${encodeURIComponent(caseId)}/documents/${encodeURIComponent(documentId)}`;
  const params = new URLSearchParams();
  if (pageNo) params.set('page', String(pageNo));
  if (chunkId) params.set('chunk', chunkId);
  const query = params.toString();
  return query ? `${base}?${query}` : base;
}
