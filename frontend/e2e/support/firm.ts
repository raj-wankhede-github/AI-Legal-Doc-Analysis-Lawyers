/**
 * The demo firm a screenshot run uses, from `E2E_FIRM`:
 *
 * - `hu` (default): the Hungarian demo firm (Kovács & Társai) and its sample case, in English or
 *   Hungarian (`docs/images/screenshots-en/`, `docs/images/screenshots/`);
 * - `in`: the Indian demo firm (Deshpande & Associates, India legal profile) and its cheque
 *   dishonour case, in English, Hindi or Marathi (`docs/images/screenshots-in/<lang>/`).
 *
 * The firm decides the spec (`screenshots.spec.ts` or `screenshots-in.spec.ts`), the UI languages
 * a run may use, the browser time zone and the output folder.
 */
import type { Language } from './i18n';

export type Firm = 'hu' | 'in';

/** Parses `E2E_FIRM`; anything other than empty, `hu` or `in` is a configuration error. */
export function parseFirm(value: string | undefined): Firm {
  const normalized = (value ?? '').trim().toLowerCase();
  if (normalized === '' || normalized === 'hu') return 'hu';
  if (normalized === 'in') return 'in';
  throw new Error(`Unsupported E2E_FIRM "${value}": use "hu" (default) or "in"`);
}

/** Demo firm of this run (`E2E_FIRM`, default the Hungarian firm). */
export const RUN_FIRM: Firm = parseFirm(process.env.E2E_FIRM);

/** UI languages each firm's screenshot set exists in. */
export const FIRM_LANGUAGES: Readonly<Record<Firm, readonly Language[]>> = {
  hu: ['en', 'hu'],
  in: ['en', 'hi', 'mr'],
};

/** Browser time zone per firm (the firms' own: Europe/Budapest, Asia/Kolkata). */
export const FIRM_TIMEZONE: Readonly<Record<Firm, string>> = {
  hu: 'Europe/Budapest',
  in: 'Asia/Kolkata',
};

/** Throws when the run's language has no screenshot set for the run's firm (e.g. `hu` for `in`). */
export function assertFirmLanguage(firm: Firm, language: Language): void {
  if (!FIRM_LANGUAGES[firm].includes(language)) {
    throw new Error(
      `E2E_LANG "${language}" is not a screenshot language of E2E_FIRM "${firm}" (use ${FIRM_LANGUAGES[firm].join(', ')})`,
    );
  }
}
