/**
 * Languages offered by the language pickers (header / sign-in dropdown, profile card), in
 * display order. Labels are the `common:languages.<value>` keys (native name, English name in
 * brackets for scripts other than Latin).
 *
 * Only `available` entries are UI locales ({@link UI_LOCALES}, used by `isLocale` and the i18next
 * setup). Hindi and Marathi are listed as "coming soon" and can never be selected: there are no
 * translations, backend locale values or OCR languages for them yet.
 */
import type { Locale } from '../api/types';

export type LanguageChoice =
  | { readonly value: Locale; readonly available: true }
  | { readonly value: 'hi' | 'mr'; readonly available: false };

export const LANGUAGE_CHOICES: readonly LanguageChoice[] = [
  { value: 'en', available: true },
  { value: 'hu', available: true },
  { value: 'hi', available: false },
  { value: 'mr', available: false },
];

/** The selectable UI locales (the `available` choices), in display order. */
export const UI_LOCALES: readonly Locale[] = LANGUAGE_CHOICES.flatMap((choice) =>
  choice.available ? [choice.value] : [],
);
