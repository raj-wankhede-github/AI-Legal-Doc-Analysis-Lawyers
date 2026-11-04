/**
 * Translation of API errors into user-facing text (`errors` namespace).
 * The backend only sends machine-readable codes; English `message`s are never shown to users.
 */
import type { TFunction } from 'i18next';
import { useCallback } from 'react';
import { useTranslation } from 'react-i18next';
import { DEFAULT_MAX_ACCOUNTS } from '../api/auth';
import { isApiError } from '../api/client';
import { formatWaitDuration } from '../i18n/format';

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

/** Values a code's message names (`{{max}}` of `account_limit_reached`). */
function messageValues(code: string, details: Record<string, unknown> | null): Record<string, unknown> {
  if (code !== 'account_limit_reached') return {};
  const max = details?.['max_accounts'];
  return { max: typeof max === 'number' && Number.isInteger(max) && max > 0 ? max : DEFAULT_MAX_ACCOUNTS };
}

/**
 * Builds a translated description of any thrown value. `language` (the UI language `t` belongs to)
 * formats numbers in the hints, such as the wait of a `Retry-After` ("15 minutes").
 */
export function describeError(error: unknown, t: TFunction, language: string | undefined): ErrorDescription {
  if (!isApiError(error)) {
    return { code: 'unknown', message: t('errors:unknown'), hints: [], requestId: null };
  }
  const message = t(`errors:${error.code}`, {
    defaultValue: t('errors:unknown'),
    ...messageValues(error.code, error.details),
  });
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
    hints.push(t('errors:alert.retry_after', { duration: formatWaitDuration(error.retryAfterSeconds, language) }));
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
  const { t, i18n } = useTranslation();
  const language = i18n.resolvedLanguage ?? i18n.language;
  return useCallback((error: unknown) => describeError(error, t, language).message, [t, language]);
}
