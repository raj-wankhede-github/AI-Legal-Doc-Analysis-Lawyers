/**
 * Translation of API errors into user-facing text (`errors` namespace).
 * The backend only sends machine-readable codes; English `message`s are never shown to users.
 */
import type { TFunction } from 'i18next';
import { useCallback } from 'react';
import { useTranslation } from 'react-i18next';
import { isApiError } from '../api/client';

export interface ErrorDescription {
  /** Error code (`unknown` for non-API errors). */
  code: string;
  /** Main translated message. */
  message: string;
  /** Additional translated hints (password policy reasons, invalid fields, retry delay). */
  hints: string[];
  /** Backend request id for support, when available. */
  requestId: string | null;
}

const PASSWORD_REASON_PATTERN = /^password_[a-z_]+$/;

/** Builds a translated description of any thrown value. */
export function describeError(error: unknown, t: TFunction): ErrorDescription {
  if (!isApiError(error)) {
    return { code: 'unknown', message: t('errors:unknown'), hints: [], requestId: null };
  }
  const message = t(`errors:${error.code}`, { defaultValue: t('errors:unknown') });
  const hints: string[] = [];

  if (error.code === 'weak_password') {
    const reasons = error.details?.['reasons'];
    if (Array.isArray(reasons)) {
      for (const reason of reasons) {
        if (typeof reason === 'string' && PASSWORD_REASON_PATTERN.test(reason)) {
          hints.push(t(`errors:password_reasons.${reason}`, { defaultValue: '' }));
        }
      }
    }
  } else if (error.code === 'validation_error') {
    const fields = error.fieldNames.slice(0, 8);
    if (fields.length > 0) hints.push(t('errors:alert.fields', { fields: fields.join(', ') }));
  }
  if (error.retryAfterSeconds !== null && error.retryAfterSeconds > 0) {
    hints.push(t('errors:alert.retry_after', { seconds: error.retryAfterSeconds }));
  }
  return {
    code: error.code,
    message,
    hints: hints.filter((hint) => hint.length > 0),
    requestId: error.requestId,
  };
}

/** Hook returning `(error) => translated message` (main message only, for notifications). */
export function useErrorMessage(): (error: unknown) => string {
  const { t } = useTranslation();
  return useCallback((error: unknown) => describeError(error, t).message, [t]);
}
