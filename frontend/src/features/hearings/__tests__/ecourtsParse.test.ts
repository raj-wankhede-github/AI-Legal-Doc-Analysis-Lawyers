import { describe, expect, it } from 'vitest';
import { hasEcourtsDetails, parseEcourtsDate, parseEcourtsText } from '../ecourtsParse';

// Fictional pages in the layout of the eCourts case status pages, as a browser copies them (Ctrl+A, Ctrl+C):
// table cells separated by tabs, the site's menu above the case.
const DISTRICT = [
  'eCourts Services',
  'Case Status',
  'Court Orders',
  'Cause List',
  'District and Sessions Court, Pune',
  'Case Details',
  'Case Type\t:\tSCC - Summary Civil Suit',
  'Filing Number\t:\t1234/2026\tFiling Date: 02-03-2026',
  'Registration Number\t:\t567/2026\tRegistration Date: 05-03-2026',
  'CNR Number\t:\tMHPU010099992026 (Note the CNR number for future reference)',
  'Case Status',
  'First Hearing Date\t:\t20th March 2026',
  'Next Hearing Date\t:\t25th November 2026',
  'Case Stage\t:\tEvidence',
  'Court Number and Judge\t:\t12-Civil Judge Senior Division',
  'Petitioner and Advocate',
  '1) Mulshi Valley Building Supplies Pvt. Ltd.',
  'Advocate- Meera Deshpande',
  'Respondent and Advocate',
  '1) Vikram Kulkarni',
  'Case History',
  'Judge\tBusiness on Date\tHearing Date\tPurpose of hearing',
  'Civil Judge Senior Division\t20-03-2026\t15-04-2026\tAppearance',
  'Civil Judge Senior Division\t15-04-2026\t25-11-2026\tEvidence',
].join('\n');

const HIGH_COURT = [
  'High Court of Bombay',
  'Case Details',
  'Filing Number : 12345/2025   Filing Date : 10-01-2025',
  'Registration Number : 678/2025   Registration Date : 12-01-2025',
  'CNR Number : HCBM010012342025',
  'Case Status',
  'First Hearing Date : 15th January 2025',
  'Next Hearing Date : 3rd December 2026',
  'Stage of Case : For Admission',
  "Coram : HON'BLE SHRI JUSTICE A. B. EXAMPLE",
  'Bench Type : Single Bench',
].join('\r\n');

const DISPOSED = [
  'Civil Court Junior Division, Mulshi',
  'Case Details',
  'Case Type : RCS - Regular Civil Suit',
  'Registration Number : 12/2019',
  'CNR Number : MHPU020000122019',
  'Case Status',
  'First Hearing Date : 01st February 2019',
  'Decision Date : 14th August 2026',
  'Case Status : Case disposed',
  'Nature of Disposal : Contested--Decreed',
  'Court Number and Judge : 3-Civil Judge Junior Division',
].join('\n');

describe('parseEcourtsText', () => {
  it('reads the court details and the next date of a district court page', () => {
    expect(parseEcourtsText(DISTRICT)).toEqual({
      cnr: 'MHPU010099992026',
      courtName: 'District and Sessions Court, Pune',
      caseNumber: 'SCC/567/2026',
      judge: 'Civil Judge Senior Division',
      courtHall: '12',
      filingDate: '2026-03-02',
      nextHearing: '2026-11-25',
      stage: 'Evidence',
      disposed: null,
    });
  });

  it('reads a High Court page: the judge from the coram, no court hall, the number without a case type', () => {
    expect(parseEcourtsText(HIGH_COURT)).toEqual({
      cnr: 'HCBM010012342025',
      courtName: 'High Court of Bombay',
      caseNumber: '678/2025',
      judge: "HON'BLE SHRI JUSTICE A. B. EXAMPLE",
      courtHall: null,
      filingDate: '2025-01-10',
      nextHearing: '2026-12-03',
      stage: 'For Admission',
      disposed: null,
    });
  });

  it('reports a disposed case with its decision date and the nature of the disposal, and no next date', () => {
    const result = parseEcourtsText(DISPOSED);
    expect(result.disposed).toEqual({ date: '2026-08-14', nature: 'Contested--Decreed' });
    expect(result.nextHearing).toBeNull();
    expect(result.caseNumber).toBe('RCS/12/2019');
    expect(result.courtHall).toBe('3');
    expect(result.courtName).toBe('Civil Court Junior Division, Mulshi');
  });

  it('reads labels and values on lines of their own', () => {
    const text = [
      'Case Type',
      ':',
      'CC - Criminal Case',
      'Registration Number',
      ':',
      '412/2026',
      'CNR Number',
      ':',
      'mhpu130004122026',
      'Next Hearing Date',
      ':',
      '20-11-2026',
      'Case Stage',
      ':',
      'Arguments',
    ].join('\n');
    expect(parseEcourtsText(text)).toMatchObject({
      cnr: 'MHPU130004122026',
      caseNumber: 'CC/412/2026',
      nextHearing: '2026-11-20',
      stage: 'Arguments',
    });
  });

  it('does not take a menu entry of the site for the case status', () => {
    // The menu's *Case Status* has *Court Orders* on the next line; the case's own status is on its line.
    expect(parseEcourtsText(DISPOSED.replace('Civil Court', 'Case Status\nCourt Orders\nCivil Court')).disposed).toEqual({
      date: '2026-08-14',
      nature: 'Contested--Decreed',
    });
    expect(parseEcourtsText(DISTRICT).disposed).toBeNull();
  });

  it('leaves out what it does not recognise, and finds nothing in unrelated text', () => {
    const result = parseEcourtsText('Hello, this is not an eCourts page.\nCourt Orders\nNothing here.');
    expect(result).toEqual({
      cnr: null,
      courtName: null,
      caseNumber: null,
      judge: null,
      courtHall: null,
      filingDate: null,
      nextHearing: null,
      stage: null,
      disposed: null,
    });
    expect(hasEcourtsDetails(result)).toBe(false);
    expect(hasEcourtsDetails(parseEcourtsText(DISTRICT))).toBe(true);
  });

  it('keeps a judge without a court number whole, and drops values longer than the API accepts', () => {
    const result = parseEcourtsText(`Court Number and Judge : Principal District Judge\nCase Stage : ${'x'.repeat(400)}`);
    expect(result.judge).toBe('Principal District Judge');
    expect(result.courtHall).toBeNull();
    expect(result.stage).toHaveLength(300);
    expect(parseEcourtsText(`Court Number and Judge : 4-${'J'.repeat(301)}`).judge).toBeNull();
  });
});

describe('parseEcourtsDate', () => {
  it.each([
    ['25th November 2026', '2026-11-25'],
    ['1st Sept 2026', '2026-09-01'],
    ['3 Dec 2026', '2026-12-03'],
    ['25-Nov-2026', '2026-11-25'],
    ['25-11-2026', '2026-11-25'],
    ['05/03/2026', '2026-03-05'],
    ['05.03.2026', '2026-03-05'],
    ['2026-11-25', '2026-11-25'],
    ['November 25, 2026', '2026-11-25'],
  ])('reads %s', (text, iso) => {
    expect(parseEcourtsDate(text)).toBe(iso);
  });

  it.each(['31st February 2026', '32-01-2026', '13/13/2026', 'soon', '', null, '1st January 1900'])(
    'refuses %s',
    (text) => {
      expect(parseEcourtsDate(text)).toBeNull();
    },
  );
});
