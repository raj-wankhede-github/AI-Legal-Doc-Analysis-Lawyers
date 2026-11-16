/**
 * Q&A with citations (spec §5 "Q&A with citations").
 *
 * - `POST /api/cases/{id}/qa` `{question: str ≤ 2000}` → 200 {@link QAExchange} (synchronous AI call)
 * - `GET  /api/cases/{id}/qa` → {@link QAExchange}[] (newest first)
 * - `GET  /api/cases/{id}/qa/export.docx` (viewer+) → DOCX attachment of every exchange, oldest first (audited)
 *
 * Responses are validated by `features/qa/normalize.ts` before they reach React.
 */
import { useMutation, useMutationState, useQuery, useQueryClient } from '@tanstack/react-query';
import { normalizeExchangeList, normalizeExchangeOrThrow } from '../features/qa/normalize';
import { api, apiPath, downloadAndSave } from './client';
import type { AnalysisContextInfo } from './analysis';
import type { Citation, Id, IsoDateTime, UserRef } from './types';

/** Question limit enforced by the API. */
export const MAX_QUESTION_LENGTH = 2000;
/**
 * The answer is produced synchronously by the model; allow well beyond the default 60 s client
 * timeout (the backend's own provider timeout is the real bound).
 */
export const QA_REQUEST_TIMEOUT_MS = 300_000;

export interface QAAnswerBlock {
  text: string;
  citations: Citation[];
}

export interface QAAnswer {
  blocks: QAAnswerBlock[];
  /** Which part of the case documents the answer could consider (absent on older answers). */
  context_info: AnalysisContextInfo | null;
}

export interface QAExchange {
  id: Id;
  question: string;
  answer: QAAnswer;
  /** True when parts of the answer state facts without citing a source. */
  has_uncited_content: boolean;
  created_at: IsoDateTime;
  created_by: UserRef | null;
  model: string | null;
}

export interface AskQuestionRequest {
  question: string;
}

export const qaKeys = {
  list: (caseId: Id) => ['cases', caseId, 'qa'] as const,
  /** Mutation key of "ask" requests (lets a remounted tab see questions still being answered). */
  ask: (caseId: Id) => ['cases', caseId, 'qa', 'ask'] as const,
};

export const qaApi = {
  list: async (caseId: Id, signal?: AbortSignal): Promise<QAExchange[]> =>
    normalizeExchangeList(await api.get<unknown>(apiPath`/api/cases/${caseId}/qa`, { signal })),

  ask: async (caseId: Id, request: AskQuestionRequest): Promise<QAExchange> =>
    normalizeExchangeOrThrow(
      await api.post<unknown>(
        apiPath`/api/cases/${caseId}/qa`,
        { question: request.question.trim() },
        { timeoutMs: QA_REQUEST_TIMEOUT_MS },
      ),
    ),

  /** API path of the Word export of the case's questions and answers. */
  exportPath: (caseId: Id): string => apiPath`/api/cases/${caseId}/qa/export.docx`,
  /** Downloads the Word export (server file name, or `fallbackName`). */
  exportDocx: (caseId: Id, fallbackName: string): Promise<void> =>
    downloadAndSave(qaApi.exportPath(caseId), fallbackName),
};

/** Q&A history of a case, newest first (as returned by the API). */
export function useQAHistory(caseId: Id) {
  return useQuery({
    queryKey: qaKeys.list(caseId),
    queryFn: ({ signal }) => qaApi.list(caseId, signal),
  });
}

/** Asks a question (editor+). The new exchange is put at the top of the cached history. */
export function useAskQuestion(caseId: Id) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationKey: qaKeys.ask(caseId),
    mutationFn: (request: AskQuestionRequest) => qaApi.ask(caseId, request),
    onSuccess: (exchange) => {
      queryClient.setQueryData<QAExchange[]>(qaKeys.list(caseId), (current) => [
        exchange,
        ...(current ?? []).filter((item) => item.id !== exchange.id),
      ]);
      void queryClient.invalidateQueries({ queryKey: qaKeys.list(caseId) });
      // Case counters (overview tab) include the number of questions.
      void queryClient.invalidateQueries({ queryKey: ['cases', caseId], exact: true });
    },
  });
}

/**
 * Questions of this case that are still being answered, including ones sent before the tab was
 * re-mounted (e.g. after switching tabs during a long answer).
 */
export function usePendingQuestions(caseId: Id): string[] {
  return useMutationState({
    filters: { mutationKey: qaKeys.ask(caseId), status: 'pending' },
    select: (mutation) => {
      const variables = mutation.state.variables as AskQuestionRequest | undefined;
      return variables?.question.trim() ?? '';
    },
  });
}
