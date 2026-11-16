import { describe, expect, it } from 'vitest';
import type { Hearing } from '../../../api/hearings';
import { hasHearingDiary } from '../../../api/hearings';
import { makeFirm, makeIndiaFirm } from '../../../test/fixtures';
import {
  addMonths,
  browserToday,
  courtLine,
  formatHearingDay,
  formatHearingTime,
  hearingFormFrom,
  hearingServerFields,
  monthGrid,
  parseMonthParam,
  splitHearings,
  toHearingRequest,
  toHearingUpdate,
  validateHearingForm,
  weekdayNames,
} from '../hearingUtils';

function hearing(day: string, time: string | null = null, overrides: Partial<Hearing> = {}): Hearing {
  return {
    id: `${day}-${time ?? 'none'}`,
    case_id: 'c1',
    hearing_date: day,
    hearing_time: time,
    purpose: null,
    outcome: null,
    created_by: { id: 'u1', full_name: 'Adv. Meera Deshpande', email: 'admin@deshpande-advocates.example' },
    created_at: '2026-11-01T05:00:00Z',
    updated_at: '2026-11-01T05:00:00Z',
    ...overrides,
  };
}

describe('hearing diary helpers', () => {
  it('belongs to the India profile only', () => {
    expect(hasHearingDiary(makeIndiaFirm())).toBe(true);
    expect(hasHearingDiary(makeFirm())).toBe(false);
    expect(hasHearingDiary(undefined)).toBe(false);
  });

  it('formats the court day and time in the interface language without shifting the day', () => {
    expect(formatHearingDay('2026-11-20', 'en')).toBe('Fri, 20 Nov 2026');
    expect(formatHearingDay('1998-03-14', 'en')).toBe('Sat, 14 Mar 1998');
    expect(formatHearingDay('not a day', 'en')).toBe('not a day');
    expect(formatHearingTime('10:30', 'en')).toBe('10:30');
    expect(formatHearingTime('14:05', 'hu')).toBe('14:05');
    expect(formatHearingTime(null, 'en')).toBe('');
    expect(formatHearingTime('25:00', 'en')).toBe('');
  });

  it('splits upcoming (soonest first, untimed first on a day) and past hearings (latest first)', () => {
    const items = [
      hearing('2026-11-10'),
      hearing('2026-11-20', '10:30'),
      hearing('2026-11-16', '15:00'),
      hearing('2026-11-20'),
      hearing('2026-10-01', '11:00'),
    ];
    const { upcoming, past } = splitHearings(items, '2026-11-16');
    expect(upcoming.map((h) => h.id)).toEqual(['2026-11-16-15:00', '2026-11-20-none', '2026-11-20-10:30']);
    expect(past.map((h) => h.id)).toEqual(['2026-11-10-none', '2026-10-01-11:00']);
  });

  it('builds whole weeks of a month from the first day of the week', () => {
    const monday = monthGrid('2026-11-01', 1); // 1 November 2026 is a Sunday
    expect(monday[0]?.[0]).toBe('2026-10-26');
    expect(monday.at(-1)?.[6]).toBe('2026-12-06');
    expect(monday.every((week) => week.length === 7)).toBe(true);
    const sunday = monthGrid('2026-11-01', 0);
    expect(sunday[0]?.[0]).toBe('2026-11-01');
    expect(sunday.at(-1)?.[6]).toBe('2026-12-05');
    expect(weekdayNames('en', 1)[0]).toBe('Mon');
    expect(weekdayNames('en', 0)[0]).toBe('Sun');
  });

  it('pages months and reads the month of the URL', () => {
    expect(addMonths('2026-11-20', 1)).toBe('2026-12-01');
    expect(addMonths('2026-01-31', -1)).toBe('2025-12-01');
    expect(parseMonthParam('2026-11')).toBe('2026-11-01');
    expect(parseMonthParam('2026-13')).toBeNull();
    expect(parseMonthParam('november')).toBeNull();
    expect(parseMonthParam(null)).toBeNull();
    expect(browserToday(new Date(2026, 10, 6, 23, 30))).toBe('2026-11-06');
  });

  it('joins the court and court hall', () => {
    const hall = (value: string): string => `Court hall ${value}`;
    expect(courtLine({ court_name: 'Sessions Court, Pune', court_hall: '12' }, hall)).toBe(
      'Sessions Court, Pune · Court hall 12',
    );
    expect(courtLine({ court_name: null, court_hall: '4' }, hall)).toBe('Court hall 4');
    expect(courtLine({ court_name: null, court_hall: null }, hall)).toBe('');
  });
});

describe('the hearing form', () => {
  const filled = { hearing_date: '2026-11-20', hearing_time: '10:30', purpose: ' Evidence ', outcome: '' };

  it('needs a day in range and a valid time, and limits the texts', () => {
    expect(validateHearingForm(filled)).toEqual({});
    expect(validateHearingForm({ ...filled, hearing_date: '' }).hearing_date?.key).toBe('validation.select_required');
    expect(validateHearingForm({ ...filled, hearing_date: '' }, false)).toEqual({});
    expect(validateHearingForm({ ...filled, hearing_date: '1949-12-31' }).hearing_date?.key).toBe('validation.hearing_day');
    expect(validateHearingForm({ ...filled, hearing_time: '9:5' }).hearing_time?.key).toBe('validation.hearing_time');
    expect(validateHearingForm({ ...filled, purpose: 'x'.repeat(301) }).purpose?.values).toEqual({ max: 300 });
    expect(validateHearingForm({ ...filled, outcome: 'x'.repeat(5001) }).outcome?.values).toEqual({ max: 5000 });
  });

  it('sends a new hearing without empty fields and an update with the changed fields only', () => {
    expect(toHearingRequest(filled)).toEqual({ hearing_date: '2026-11-20', hearing_time: '10:30', purpose: 'Evidence' });
    const original = hearingFormFrom(hearing('2026-11-20', '10:30', { purpose: 'Evidence' }));
    expect(toHearingUpdate(original, original)).toEqual({});
    expect(toHearingUpdate({ ...original, hearing_time: '', outcome: 'Adjourned.' }, original)).toEqual({
      hearing_time: null,
      outcome: 'Adjourned.',
    });
    expect(toHearingUpdate({ ...original, purpose: '' }, original)).toEqual({ purpose: null });
  });

  it('maps the API field names to form fields', () => {
    expect(hearingServerFields(['body.hearing_date', 'query.x', 'outcome', 'outcome'])).toEqual(['hearing_date', 'outcome']);
  });
});
