/**
 * Reads the text of an eCourts case status page (FU-47): what a lawyer copies from the official page
 * (Ctrl+A, Ctrl+C) or what *Send to Verdictum* takes from it. Plain text matching in the browser: no
 * AI call, nothing is sent anywhere. The labels are those of the eCourts case status pages of district
 * and taluka courts (`services.ecourts.gov.in`) and of the High Courts (`hcservices.ecourts.gov.in`):
 * *Case Type*, *Registration Number*, *CNR Number*, *Next Hearing Date*, *Case Stage* (or *Stage of
 * Case*), *Court Number and Judge* (or *Coram*), *Decision Date* and so on. They were written from the
 * pages' published layout, not from a recorded page: what is not recognised is left out, never guessed,
 * and the lawyer confirms every value before it is saved.
 */
import type { IsoDate } from '../../api/types';
import { HEARING_LIMITS } from '../../api/hearings';
import { isHearingDay } from './hearingUtils';

/** The court details and the next date read from an eCourts page; `null` where the page says nothing. */
export interface EcourtsResult {
  /** The 16-character CNR number of the page, upper case. */
  cnr: string | null;
  courtName: string | null;
  /** The case number and year, with the case type's short code when the page gives one: `CC/412/2026`. */
  caseNumber: string | null;
  judge: string | null;
  courtHall: string | null;
  filingDate: IsoDate | null;
  nextHearing: IsoDate | null;
  /** The stage of the case, used as the purpose of the next hearing. */
  stage: string | null;
  /** Set when the page lists the case as disposed. */
  disposed: { date: IsoDate | null; nature: string | null } | null;
}

/** At most this much pasted text is read (an eCourts page is a few thousand characters). */
export const MAX_ECOURTS_TEXT = 200_000;

/** Lengths the API accepts for the court details (`OptionalLine` and `ShortLine` of `schemas/cases.py`). */
const MAX_LINE = 300;
const MAX_SHORT_LINE = 100;

const CNR_PATTERN = /\b([A-Z]{4}\d{12})\b/;

type Field =
  | 'caseType'
  | 'filingNumber'
  | 'filingDate'
  | 'registrationNumber'
  | 'registrationDate'
  | 'cnr'
  | 'firstHearing'
  | 'nextHearing'
  | 'stage'
  | 'courtAndJudge'
  | 'coram'
  | 'decisionDate'
  | 'caseStatus'
  | 'disposal';

/** The page's labels per field; longer labels first, so that *Next Hearing Date* wins over shorter ones. */
const LABELS: Record<Field, readonly string[]> = {
  caseType: ['Case Type'],
  filingNumber: ['Filing Number', 'Filing No.', 'Filing No'],
  filingDate: ['Filing Date', 'Date of Filing'],
  registrationNumber: ['Registration Number', 'Registration No.', 'Registration No'],
  registrationDate: ['Registration Date', 'Date of Registration'],
  cnr: ['CNR Number', 'CNR No.', 'CNR No'],
  firstHearing: ['First Hearing Date'],
  nextHearing: ['Next Hearing Date', 'Next Date of Hearing', 'Next Date'],
  stage: ['Stage of Case', 'Case Stage'],
  courtAndJudge: ['Court Number and Judge', 'Court No. and Judge', 'Court No and Judge'],
  coram: ['Coram'],
  decisionDate: ['Decision Date', 'Date of Decision', 'Disposal Date'],
  caseStatus: ['Case Status'],
  disposal: ['Nature of Disposal'],
};

const ALL_LABELS: readonly { field: Field; label: string }[] = (Object.keys(LABELS) as Field[])
  .flatMap((field) => LABELS[field].map((label) => ({ field, label })))
  .sort((a, b) => b.label.length - a.label.length);

const MONTHS: Record<string, number> = {
  jan: 1,
  feb: 2,
  mar: 3,
  apr: 4,
  may: 5,
  jun: 6,
  jul: 7,
  aug: 8,
  sep: 9,
  sept: 9,
  oct: 10,
  nov: 11,
  dec: 12,
};

function escapeRegExp(text: string): string {
  return text.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
}

/** A label at the start of a line or after a gap, followed by an optional colon. */
const LABEL_PATTERN = new RegExp(
  `(^|\\s)(${ALL_LABELS.map(({ label }) => escapeRegExp(label)).join('|')})(?=\\s|:|$)\\s*:?`,
  'gi',
);

function fieldOf(label: string): Field | undefined {
  const lower = label.toLowerCase();
  return ALL_LABELS.find((entry) => entry.label.toLowerCase() === lower)?.field;
}

/** Lines of the text: non-breaking spaces and tabs as spaces, runs of spaces collapsed, empty lines dropped. */
function linesOf(text: string): string[] {
  return text
    .slice(0, MAX_ECOURTS_TEXT)
    .replace(/\r\n?/g, '\n')
    .split('\n')
    .map((line) => line.replace(/[\u00a0\t\u2007\u202f]/g, ' ').replace(/ {2,}/g, ' ').trim())
    .filter((line) => line.length > 0);
}

/**
 * The value of each field: the text after its label up to the next label on the same line, or, when
 * nothing follows the label on its line, the next line (a layout with labels and values on lines of
 * their own). The first occurrence of a field wins, and a value on the label's own line wins over one
 * from the next line: a whole copied page also holds the site's menu (*Case Status*, *Court Orders*, …).
 */
function readFields(lines: string[]): Partial<Record<Field, string>> {
  const sameLine: Partial<Record<Field, string>> = {};
  const nextLine: Partial<Record<Field, string>> = {};
  const startsWithLabel = (text: string): boolean => new RegExp(LABEL_PATTERN.source, 'i').exec(text)?.index === 0;
  lines.forEach((line, index) => {
    const found: { field: Field; start: number; valueStart: number }[] = [];
    for (const match of line.matchAll(LABEL_PATTERN)) {
      const field = fieldOf(match[2] ?? '');
      if (!field) continue;
      const start = (match.index ?? 0) + (match[1]?.length ?? 0);
      found.push({ field, start, valueStart: (match.index ?? 0) + match[0].length });
    }
    found.forEach((entry, position) => {
      const end = found[position + 1]?.start ?? line.length;
      const value = line.slice(entry.valueStart, end).replace(/^[\s:]+/, '').trim();
      if (value) {
        sameLine[entry.field] ??= value;
        return;
      }
      if (position !== found.length - 1 || nextLine[entry.field] !== undefined) return;
      let next = index + 1;
      while (next < lines.length && /^:?$/.test(lines[next] ?? '')) next += 1;
      const candidate = (lines[next] ?? '').replace(/^:\s*/, '').trim();
      if (candidate && !startsWithLabel(candidate)) nextLine[entry.field] = candidate;
    });
  });
  return { ...nextLine, ...sameLine };
}

/**
 * A day as eCourts writes it, as an ISO day: `25th November 2026`, `25 Nov 2026`, `25-11-2026`,
 * `25/11/2026`, `25.11.2026` (day first, as in India), `2026-11-25` or `November 25, 2026`.
 */
export function parseEcourtsDate(value: string | null | undefined): IsoDate | null {
  if (!value) return null;
  const text = value.trim();
  let year: number | undefined;
  let month: number | undefined;
  let day: number | undefined;
  let match = /^(\d{1,2})(?:st|nd|rd|th)?[\s-]+([A-Za-z]{3,9})\.?,?[\s-]+(\d{4})\b/.exec(text);
  if (match) {
    day = Number(match[1]);
    month = MONTHS[(match[2] ?? '').toLowerCase().slice(0, 4)] ?? MONTHS[(match[2] ?? '').toLowerCase().slice(0, 3)];
    year = Number(match[3]);
  } else if ((match = /^(\d{1,2})[-/.](\d{1,2})[-/.](\d{4})\b/.exec(text))) {
    day = Number(match[1]);
    month = Number(match[2]);
    year = Number(match[3]);
  } else if ((match = /^(\d{4})-(\d{2})-(\d{2})\b/.exec(text))) {
    year = Number(match[1]);
    month = Number(match[2]);
    day = Number(match[3]);
  } else if ((match = /^([A-Za-z]{3,9})\.?\s+(\d{1,2})(?:st|nd|rd|th)?,?\s+(\d{4})\b/.exec(text))) {
    month = MONTHS[(match[1] ?? '').toLowerCase().slice(0, 4)] ?? MONTHS[(match[1] ?? '').toLowerCase().slice(0, 3)];
    day = Number(match[2]);
    year = Number(match[3]);
  }
  if (year === undefined || month === undefined || day === undefined) return null;
  const iso = `${String(year).padStart(4, '0')}-${String(month).padStart(2, '0')}-${String(day).padStart(2, '0')}`;
  return isHearingDay(iso) ? iso : null;
}

/** `12-Additional Sessions Judge` or `Court No. 3 - Civil Judge`: the court hall and the judge. */
function splitCourtAndJudge(value: string): { hall: string | null; judge: string | null } {
  const match = /^(?:Court\s*(?:No\.?|Number)\s*)?(\d{1,4}[A-Za-z]?)\s*[-–—:]\s*(.+)$/i.exec(value);
  if (match) return { hall: match[1] ?? null, judge: (match[2] ?? '').trim() || null };
  return { hall: null, judge: value };
}

/** Menu entries and headings of the eCourts pages that name no court. */
const NOT_A_COURT_NAME = /^(court orders?|court selection|court complex|court establishment|select court|cause list|case status)$/i;

/** The court's name: the heading line above *Case Details* (or near the top) that names a court. */
function courtNameOf(lines: string[]): string | null {
  const details = lines.findIndex((line) => /^case details\b/i.test(line));
  const from = details > 0 ? Math.max(0, details - 6) : 0;
  const to = details > 0 ? details : Math.min(lines.length, 12);
  for (let index = to - 1; index >= from; index -= 1) {
    const line = lines[index] ?? '';
    if (line.includes(':') || line.length < 8 || line.length > MAX_LINE || NOT_A_COURT_NAME.test(line)) continue;
    if (/court number|court no\.? and judge/i.test(line)) continue;
    if (/\b(court|commission|tribunal|forum)\b/i.test(line)) return line;
  }
  return null;
}

function limited(value: string | null | undefined, max: number): string | null {
  const text = value?.trim();
  return text && text.length <= max ? text : null;
}

/** Reads the court details and the next date from the text of an eCourts case status page. */
export function parseEcourtsText(text: string): EcourtsResult {
  const lines = linesOf(text);
  const fields = readFields(lines);

  const cnr =
    CNR_PATTERN.exec((fields.cnr ?? '').toUpperCase())?.[1] ?? CNR_PATTERN.exec(text.slice(0, MAX_ECOURTS_TEXT))?.[1] ?? null;

  const registration = /\d+\s*\/\s*\d{4}/.exec(fields.registrationNumber ?? '')?.[0]?.replace(/\s+/g, '') ?? null;
  // `CC - Criminal Case`: the short code before the dash; a case type without one adds nothing.
  const typeCode = /^(\S{1,15})\s+[-–—]\s+\S/.exec(fields.caseType ?? '')?.[1] ?? '';
  const caseNumber = registration
    ? limited(typeCode && !registration.startsWith(typeCode) ? `${typeCode}/${registration}` : registration, MAX_SHORT_LINE)
    : null;

  let judge: string | null = null;
  let courtHall: string | null = null;
  if (fields.courtAndJudge) {
    const split = splitCourtAndJudge(fields.courtAndJudge);
    judge = split.judge;
    courtHall = split.hall;
  }
  judge = limited(judge ?? fields.coram, MAX_LINE);
  courtHall = limited(courtHall, MAX_SHORT_LINE);

  const decisionDate = parseEcourtsDate(fields.decisionDate);
  const nature = limited(fields.disposal, MAX_LINE);
  const disposedStatus = /dispos/i.test(fields.caseStatus ?? '');
  const disposed = decisionDate || nature || disposedStatus ? { date: decisionDate, nature } : null;

  const stage = fields.stage?.trim().slice(0, HEARING_LIMITS.purpose) || null;

  return {
    cnr,
    courtName: limited(courtNameOf(lines), MAX_LINE),
    caseNumber,
    judge,
    courtHall,
    filingDate: parseEcourtsDate(fields.filingDate),
    nextHearing: parseEcourtsDate(fields.nextHearing),
    stage,
    disposed,
  };
}

/** Whether the text gave anything to propose: a court detail, the next date or the disposal. */
export function hasEcourtsDetails(result: EcourtsResult): boolean {
  return Boolean(
    result.courtName ||
      result.caseNumber ||
      result.judge ||
      result.courtHall ||
      result.filingDate ||
      result.nextHearing ||
      result.disposed,
  );
}
