/**
 * i18next setup. Hungarian (`hu`) is the default and fallback language; English (`en`) is a
 * full translation. All bundles are imported statically (they are small) so the UI never
 * flashes untranslated keys. Namespaces: see {@link NAMESPACES}.
 *
 * Usage: `const { t } = useTranslation('cases'); t('title')`, or cross-namespace
 * `t('errors:not_found')`. React escapes output, so interpolation escaping is disabled.
 */
import dayjs from 'dayjs';
import 'dayjs/locale/hu';
import i18n from 'i18next';
import { initReactI18next } from 'react-i18next';
import type { Locale } from '../api/types';

import enAccount from './locales/en/account.json';
import enAdmin from './locales/en/admin.json';
import enAnalysis from './locales/en/analysis.json';
import enAuth from './locales/en/auth.json';
import enCases from './locales/en/cases.json';
import enCommon from './locales/en/common.json';
import enDocuments from './locales/en/documents.json';
import enDrafts from './locales/en/drafts.json';
import enErrors from './locales/en/errors.json';
import enQa from './locales/en/qa.json';
import enTemplates from './locales/en/templates.json';
import huAccount from './locales/hu/account.json';
import huAdmin from './locales/hu/admin.json';
import huAnalysis from './locales/hu/analysis.json';
import huAuth from './locales/hu/auth.json';
import huCases from './locales/hu/cases.json';
import huCommon from './locales/hu/common.json';
import huDocuments from './locales/hu/documents.json';
import huDrafts from './locales/hu/drafts.json';
import huErrors from './locales/hu/errors.json';
import huQa from './locales/hu/qa.json';
import huTemplates from './locales/hu/templates.json';

export const NAMESPACES = [
  'common',
  'auth',
  'errors',
  'cases',
  'documents',
  'analysis',
  'qa',
  'drafts',
  'templates',
  'admin',
  'account',
] as const;
export type Namespace = (typeof NAMESPACES)[number];

export const DEFAULT_LANGUAGE: Locale = 'hu';
export const LANGUAGE_STORAGE_KEY = 'verdictum.lang';

export const resources = {
  hu: {
    common: huCommon,
    auth: huAuth,
    errors: huErrors,
    cases: huCases,
    documents: huDocuments,
    analysis: huAnalysis,
    qa: huQa,
    drafts: huDrafts,
    templates: huTemplates,
    admin: huAdmin,
    account: huAccount,
  },
  en: {
    common: enCommon,
    auth: enAuth,
    errors: enErrors,
    cases: enCases,
    documents: enDocuments,
    analysis: enAnalysis,
    qa: enQa,
    drafts: enDrafts,
    templates: enTemplates,
    admin: enAdmin,
    account: enAccount,
  },
} as const;

export function isLocale(value: unknown): value is Locale {
  return value === 'hu' || value === 'en';
}

/** Language remembered on this device (pre-login preference); defaults to Hungarian. */
export function storedLanguage(): Locale {
  try {
    const stored = window.localStorage.getItem(LANGUAGE_STORAGE_KEY);
    return isLocale(stored) ? stored : DEFAULT_LANGUAGE;
  } catch {
    return DEFAULT_LANGUAGE;
  }
}

/** Current UI language as a {@link Locale}. */
export function currentLanguage(): Locale {
  const language = i18n.resolvedLanguage ?? i18n.language;
  return isLocale(language) ? language : DEFAULT_LANGUAGE;
}

/** Switches the UI language and remembers it on this device. */
export async function setLanguage(language: Locale): Promise<void> {
  try {
    window.localStorage.setItem(LANGUAGE_STORAGE_KEY, language);
  } catch {
    // Storage may be unavailable (private mode); the switch still applies for this session.
  }
  if (i18n.language !== language) {
    await i18n.changeLanguage(language);
  }
}

function applyDocumentLanguage(language: string): void {
  const locale = isLocale(language) ? language : DEFAULT_LANGUAGE;
  dayjs.locale(locale);
  if (typeof document !== 'undefined') document.documentElement.lang = locale;
}

i18n.on('languageChanged', applyDocumentLanguage);

void i18n.use(initReactI18next).init({
  resources,
  lng: typeof window === 'undefined' ? DEFAULT_LANGUAGE : storedLanguage(),
  fallbackLng: DEFAULT_LANGUAGE,
  supportedLngs: ['hu', 'en'],
  nonExplicitSupportedLngs: false,
  load: 'languageOnly',
  ns: NAMESPACES,
  defaultNS: 'common',
  fallbackNS: false,
  returnNull: false,
  returnEmptyString: false,
  initAsync: false,
  interpolation: { escapeValue: false },
  react: { useSuspense: false },
});

applyDocumentLanguage(i18n.language);

export default i18n;
