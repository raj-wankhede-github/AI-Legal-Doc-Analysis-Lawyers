import { useTranslation } from 'react-i18next';
import { useMeta } from '../api/auth';
import { formatMoney, moneyDisplay, moneyPending, USD_DIGITS, type MoneyDisplay } from './format';

export interface Money extends MoneyDisplay {
  /** `true` while a rupee display waits for the rate: show a skeleton or {@link MONEY_PENDING}. */
  pending: boolean;
  /** A US$ amount in the display currency (see {@link formatMoney}). */
  format: (value: number | string | null | undefined, usdDigits?: number) => string;
}

/**
 * The money display of the current UI language: US$ in Hungarian, rupees at the deployment's rate
 * (`usd_inr_rate` of `/api/meta`) in English, Hindi and Marathi. While `/api/meta` loads, rupee
 * amounts are pending (never shown in US$ first); if it fails, they fall back to US$.
 */
export function useMoney(): Money {
  const { i18n } = useTranslation();
  const language = i18n.resolvedLanguage ?? i18n.language;
  const meta = useMeta();
  const display = moneyDisplay(language, meta.data?.usd_inr_rate, meta.isError);
  return {
    ...display,
    pending: moneyPending(display),
    format: (value, usdDigits = USD_DIGITS.total) => formatMoney(value, display, usdDigits),
  };
}
