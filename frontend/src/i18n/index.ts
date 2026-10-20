/**
 * i18next setup. English (`en`) is the default and fallback language; Hungarian (`hu`), Hindi
 * (`hi`) and Marathi (`mr`) are full translations (hi and mr machine-translated, see
 * docs/translations.md). The UI starts in the language remembered on this device (see
 * {@link storedLanguage}), else English; after sign-in the account's saved locale wins
 * (AuthProvider), unless the language was picked on the sign-in pages in the same tab: that choice
 * is saved to the account instead ({@link rememberSignInLanguage}). The English and Hungarian
 * bundles are imported statically (they are small) so the UI never flashes untranslated keys. The
 * Hindi and Marathi bundles are separate chunks, loaded on first use by
 * {@link ensureLanguageLoaded}; until a bundle has loaded, i18next shows the English text.
 * Namespaces: see {@link NAMESPACES}.
 *
 * Usage: `const { t } = useTranslation('cases'); t('title')`, or cross-namespace
 * `t('errors:not_found')`. React escapes output, so interpolation escaping is disabled.
 */
import dayjs from 'dayjs';
// English is built into dayjs; the other UI locales need registering (they are tiny).
import 'dayjs/locale/hi';
import 'dayjs/locale/hu';
import 'dayjs/locale/mr';
import i18n from 'i18next';
import { initReactI18next } from 'react-i18next';
import type { Locale } from '../api/types';
import { UI_LOCALES } from './languages';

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

/** Initial language when nothing is stored on this device, and the i18next fallback. */
export const DEFAULT_LANGUAGE: Locale = 'en';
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

/** UI locales with a translation ({@link UI_LOCALES}, listed in `./languages`). */
export function isLocale(value: unknown): value is Locale {
  return typeof value === 'string' && (UI_LOCALES as readonly string[]).includes(value);
}

/** Language remembered on this device (pre-login preference); defaults to English. */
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

/**
 * Hindi and Marathi bundles, one lazily imported chunk per namespace (no file is a build error:
 * the glob then matches nothing). English and Hungarian are in {@link resources}.
 * The result is cast instead of typed as `import.meta.glob<T>(…)`: Vitest's file-system module
 * cache skips only sources containing `import.meta.glob(`, and a cached transform would keep
 * the file list of an earlier run.
 */
const lazyBundles = import.meta.glob('./locales/{hi,mr}/*.json', { import: 'default' }) as Record<
  string,
  () => Promise<Record<string, unknown>>
>;
const bundleLoads = new Map<Locale, Promise<void>>();

/**
 * Makes sure every namespace of `language` is registered with i18next, loading the lazy (hi, mr)
 * bundles on first use; resolves at once for the static ones (en, hu). Callers await it before
 * `changeLanguage` ({@link setLanguage} does). When the language is already active (switched
 * before its bundle arrived, e.g. remembered on this device), it is re-applied once loaded, so
 * the UI re-renders in that language. A failed load (offline chunk) rejects and is retried on the
 * next call; the UI keeps the English text meanwhile.
 */
export function ensureLanguageLoaded(language: Locale): Promise<void> {
  if (NAMESPACES.every((namespace) => i18n.hasResourceBundle(language, namespace))) return Promise.resolve();
  const pending = bundleLoads.get(language);
  if (pending) return pending;
  const load = Promise.all(
    NAMESPACES.map(async (namespace) => {
      const loader = lazyBundles[`./locales/${language}/${namespace}.json`];
      if (!loader) throw new Error(`No ${language} bundle for the "${namespace}" namespace`);
      i18n.addResourceBundle(language, namespace, await loader(), true, true);
    }),
  ).then(
    async () => {
      if (i18n.language === language && i18n.resolvedLanguage !== language) {
        await i18n.changeLanguage(language);
      }
    },
    (error: unknown) => {
      bundleLoads.delete(language);
      throw error;
    },
  );
  bundleLoads.set(language, load);
  return load;
}

/** Counts {@link setLanguage} calls, so a slow bundle load never overrides a later choice. */
let languageRequest = 0;

/** Switches the UI language (loading its bundle first) and remembers it on this device. */
export async function setLanguage(language: Locale): Promise<void> {
  try {
    window.localStorage.setItem(LANGUAGE_STORAGE_KEY, language);
  } catch {
    // Storage may be unavailable (private mode); the switch still applies for this session.
  }
  const request = ++languageRequest;
  try {
    await ensureLanguageLoaded(language);
  } catch {
    // The bundle could not be loaded: switch anyway; i18next shows the English text until a retry.
  }
  if (request !== languageRequest) return;
  if (i18n.language !== language) {
    await i18n.changeLanguage(language);
  }
}

/**
 * `sessionStorage` key of a language picked on the sign-in pages (login, MFA, invitation) in this
 * tab. After sign-in it is saved to the account instead of being replaced by the account's
 * language (AuthProvider); the key is removed once that has happened.
 */
export const SIGN_IN_LANGUAGE_KEY = 'verdictum.lang.sign-in-choice';

/** Remembers an explicit language choice made before sign-in (this tab only). */
export function rememberSignInLanguage(language: Locale): void {
  try {
    window.sessionStorage.setItem(SIGN_IN_LANGUAGE_KEY, language);
  } catch {
    // Storage unavailable: after sign-in the account's language applies, as without a choice.
  }
}

/** The language picked before sign-in in this tab, if any (see {@link rememberSignInLanguage}). */
export function signInLanguage(): Locale | null {
  try {
    const stored = window.sessionStorage.getItem(SIGN_IN_LANGUAGE_KEY);
    return isLocale(stored) ? stored : null;
  } catch {
    return null;
  }
}

export function forgetSignInLanguage(): void {
  try {
    window.sessionStorage.removeItem(SIGN_IN_LANGUAGE_KEY);
  } catch {
    // ignore
  }
}

function applyDocumentLanguage(language: string): void {
  const locale = isLocale(language) ? language : DEFAULT_LANGUAGE;
  dayjs.locale(locale);
  if (typeof document !== 'undefined') document.documentElement.lang = locale;
  // Covers switches that bypass setLanguage (start-up from storage, direct changeLanguage calls).
  ensureLanguageLoaded(locale).catch(() => {
    // Shown in English until the next switch retries the load.
  });
}

i18n.on('languageChanged', applyDocumentLanguage);

void i18n.use(initReactI18next).init({
  resources,
  lng: typeof window === 'undefined' ? DEFAULT_LANGUAGE : storedLanguage(),
  fallbackLng: DEFAULT_LANGUAGE,
  supportedLngs: [...UI_LOCALES],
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
