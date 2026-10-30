import { useTranslation } from 'react-i18next';
import { useFirm } from '../api/auth';

/**
 * Why AI work cannot be started right now, or `null` when it can.
 *
 * `me.firm.ai_available` is `false` once the firm's monthly AI budget is used up. It is only a hint for the case
 * screens (no amounts; the server still refuses the work with `402 ai_budget_exceeded`). That response reloads
 * `me` (`AUTH_REFRESH_EVENT`), so the screens follow without a page reload. While `me` is loading, or from a
 * server without the flag, AI counts as available.
 */
export function useAiPaused(): string | null {
  const { t } = useTranslation('common');
  return useFirm()?.ai_available === false ? t('ai_paused') : null;
}
