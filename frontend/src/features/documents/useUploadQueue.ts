/**
 * Sequential upload queue with per-file progress for the documents tab.
 *
 * Files are validated client-side first (extension, size) — rejected files never reach the
 * network — and then uploaded one at a time so progress is meaningful and the server's upload
 * rate limit is respected. Each file keeps the document language chosen when it was added. Uploads keep running if the tab is left; the document list is
 * invalidated after every successful upload, and failures that complete after the tab was
 * left are reported as notifications.
 *
 * Each file also keeps the account it was added as (the user the tab showed, `X-Verdictum-User`). When the browser
 * switches to another account meanwhile (here, in another tab, or a sign-out that hands over to the next account),
 * the server refuses that file with `409 account_changed`, so it is never stored as the other account; the files
 * still waiting for the same account are not sent either, and one notification says how many were not uploaded.
 */
import { useQueryClient } from '@tanstack/react-query';
import { useCallback, useEffect, useRef, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { invalidateCase } from '../../api/cases';
import { getExpectedUserId, hasErrorCode, isApiError } from '../../api/client';
import { documentKeys, uploadDocument, type CaseDocument } from '../../api/documents';
import type { ContentLanguage } from '../../api/types';
import { notifyWarning, useNotifyError } from '../../components/notify';
import { checkUploadFile, uploadErrorCode } from './documentUtils';

export type UploadStatus = 'pending' | 'uploading' | 'done' | 'error' | 'cancelled';

export interface UploadItem {
  id: string;
  name: string;
  size: number;
  status: UploadStatus;
  /** 0–100. */
  percent: number;
  /** Error code (API code or a client-side check code) when `status === 'error'`. */
  errorCode: string | null;
  /** Backend request id for support, when the server answered. */
  requestId: string | null;
  /** Upload size limit in MB that applied (for the "too large" hint). */
  maxMb: number;
  /** Document language sent with the file (`null`: the server uses the case language). */
  language: ContentLanguage | null;
  document: CaseDocument | null;
}

interface QueueEntry {
  id: string;
  /** Case captured when the file was added: a queued file can never go to another case. */
  caseId: string;
  /** Language captured when the file was added: changing the select later does not affect it. */
  language: ContentLanguage | null;
  /**
   * Account captured when the file was added (the user the tab showed; `null`: none): a queued file is never
   * uploaded as another account, even after the browser has switched to one.
   */
  userId: string | null;
  file: File;
}

/** Error code of the files that were not uploaded because the browser switched to another account. */
const ACCOUNT_CHANGED = 'account_changed';

function isAbortError(error: unknown): boolean {
  return error instanceof DOMException && error.name === 'AbortError';
}

export interface UploadQueue {
  items: UploadItem[];
  /** True while any file is waiting or uploading. */
  busy: boolean;
  /** Queues files with the document language chosen for them (`null`: the case language). */
  add: (files: readonly File[], language?: ContentLanguage | null) => void;
  cancel: (id: string) => void;
  clearFinished: () => void;
}

export function useUploadQueue(caseId: string, maxMb: number): UploadQueue {
  const queryClient = useQueryClient();
  const { t } = useTranslation('documents');
  const notifyError = useNotifyError();
  const [items, setItems] = useState<UploadItem[]>([]);
  const queueRef = useRef<QueueEntry[]>([]);
  const runningRef = useRef(false);
  const controllersRef = useRef(new Map<string, AbortController>());
  const counterRef = useRef(0);
  const mountedRef = useRef(true);

  useEffect(() => {
    mountedRef.current = true;
    return () => {
      mountedRef.current = false;
    };
  }, []);

  const patch = useCallback((id: string, changes: Partial<UploadItem>) => {
    setItems((current) => current.map((item) => (item.id === id ? { ...item, ...changes } : item)));
  }, []);

  /**
   * The browser is signed in to another account than `userId` now: the files still waiting for `userId` cannot be
   * uploaded either. They leave the queue marked like the refused one; returns how many there were.
   */
  const dropQueuedFor = useCallback(
    (userId: string | null): number => {
      const dropped = queueRef.current.filter((entry) => entry.userId === userId);
      queueRef.current = queueRef.current.filter((entry) => entry.userId !== userId);
      for (const entry of dropped) patch(entry.id, { status: 'error', errorCode: ACCOUNT_CHANGED, requestId: null });
      return dropped.length;
    },
    [patch],
  );

  const processQueue = useCallback(async () => {
    if (runningRef.current) return;
    runningRef.current = true;
    try {
      for (let entry = queueRef.current.shift(); entry; entry = queueRef.current.shift()) {
        const { id, file, caseId: targetCaseId, language, userId } = entry;
        const controller = new AbortController();
        controllersRef.current.set(id, controller);
        patch(id, { status: 'uploading', percent: 0 });
        let lastPercent = 0;
        try {
          const created = await uploadDocument(targetCaseId, file, {
            signal: controller.signal,
            language,
            expectedUserId: userId,
            onProgress: (fraction) => {
              const percent = Math.floor(fraction * 100);
              if (percent !== lastPercent) {
                lastPercent = percent;
                patch(id, { percent });
              }
            },
          });
          patch(id, { status: 'done', percent: 100, document: created });
          await Promise.all([
            queryClient.invalidateQueries({ queryKey: documentKeys.list(targetCaseId) }),
            invalidateCase(queryClient, targetCaseId),
          ]);
        } catch (error) {
          if (isAbortError(error)) {
            patch(id, { status: 'cancelled' });
          } else if (hasErrorCode(error, ACCOUNT_CHANGED)) {
            patch(id, { status: 'error', errorCode: ACCOUNT_CHANGED, requestId: error.requestId });
            // Said once, whether or not the tab is still shown: it moves to the dashboard of the new account.
            const count = 1 + dropQueuedFor(userId);
            notifyWarning(t('uploads.stopped_account_changed', { count }), t('uploads.title'));
          } else {
            patch(id, {
              status: 'error',
              errorCode: isApiError(error) ? uploadErrorCode(error) : 'unknown',
              requestId: isApiError(error) ? error.requestId : null,
            });
            if (!mountedRef.current) notifyError(error, t('uploads.failed_title', { name: file.name }));
          }
        } finally {
          controllersRef.current.delete(id);
        }
      }
    } finally {
      runningRef.current = false;
    }
  }, [dropQueuedFor, notifyError, patch, queryClient, t]);

  const add = useCallback(
    (files: readonly File[], language: ContentLanguage | null = null) => {
      const maxBytes = maxMb * 1024 * 1024;
      const added: UploadItem[] = [];
      for (const file of files) {
        counterRef.current += 1;
        const id = `upload-${counterRef.current}`;
        const problem = checkUploadFile(file, maxBytes);
        added.push({
          id,
          name: file.name,
          size: file.size,
          status: problem ? 'error' : 'pending',
          percent: 0,
          errorCode: problem,
          requestId: null,
          maxMb,
          language,
          document: null,
        });
        if (!problem) queueRef.current.push({ id, caseId, language, userId: getExpectedUserId(), file });
      }
      if (added.length === 0) return;
      setItems((current) => [...current, ...added]);
      void processQueue();
    },
    [caseId, maxMb, processQueue],
  );

  const cancel = useCallback(
    (id: string) => {
      const controller = controllersRef.current.get(id);
      if (controller) {
        controller.abort();
        return;
      }
      const before = queueRef.current.length;
      queueRef.current = queueRef.current.filter((entry) => entry.id !== id);
      if (queueRef.current.length !== before) patch(id, { status: 'cancelled' });
    },
    [patch],
  );

  const clearFinished = useCallback(() => {
    setItems((current) => current.filter((item) => item.status === 'pending' || item.status === 'uploading'));
  }, []);

  const busy = items.some((item) => item.status === 'pending' || item.status === 'uploading');
  return { items, busy, add, cancel, clearFinished };
}
