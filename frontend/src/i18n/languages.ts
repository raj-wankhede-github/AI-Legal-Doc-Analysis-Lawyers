/**
 * Languages offered by the language pickers (header / sign-in dropdown, profile card), in
 * display order. Labels are the `common:languages.<value>` keys (native name, English name in
 * brackets for scripts other than Latin).
 *
 * All four are UI locales ({@link UI_LOCALES}, used by `isLocale` and the i18next setup). English
 * and Hungarian are bundled with the app; Hindi and Marathi are loaded on first use
 * (`ensureLanguageLoaded` in `./index`). `review: 'machine'` marks a machine translation that
 * still awaits review by a native speaker: the pickers show an "MT" badge for it (status per
 * namespace in docs/translations.md).
 */
import type { Locale } from '../api/types';

export interface LanguageChoice {
  readonly value: Locale;
  readonly available: true;
  /** Native name for the closed language dropdown (the list shows `common:languages.<value>`). */
  readonly nativeName: string;
  /** `'machine'`: machine-translated, native-speaker review pending. */
  readonly review?: 'machine';
}

export const LANGUAGE_CHOICES: readonly LanguageChoice[] = [
  { value: 'en', available: true, nativeName: 'English' },
  { value: 'hu', available: true, nativeName: 'Magyar' },
  { value: 'hi', available: true, nativeName: 'हिन्दी', review: 'machine' },
  { value: 'mr', available: true, nativeName: 'मराठी', review: 'machine' },
];

/** The selectable UI locales (the `available` choices), in display order. */
export const UI_LOCALES: readonly Locale[] = LANGUAGE_CHOICES.flatMap((choice) =>
  choice.available ? [choice.value] : [],
);
