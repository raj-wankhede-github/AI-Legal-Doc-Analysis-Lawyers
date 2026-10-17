/** Error helpers for analysis runs. */
import { ApiError } from '../../api/client';

/**
 * Wraps a failed run's stored `error_code` (already validated against `^[a-z][a-z0-9_]*$`) in an
 * {@link ApiError}, so the shared `ErrorAlert` translates it through the `errors` namespace
 * (ai_refused, ai_output_truncated, ai_budget_exceeded, …). The English `error_message` of the
 * run is never shown to users.
 */
export function runFailureError(code: string | null): ApiError {
  return new ApiError({ status: 0, code: code ?? 'ai_error' });
}
