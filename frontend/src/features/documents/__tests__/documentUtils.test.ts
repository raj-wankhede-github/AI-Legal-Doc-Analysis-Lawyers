import { describe, expect, it } from 'vitest';
import { makeFirm, makeIndiaFirm, makeMeta } from '../../../test/fixtures';
import {
  buildPageSegments,
  checkUploadFile,
  confidencePercent,
  defaultUploadLanguage,
  documentViewerPath,
  isSafeCode,
  KNOWN_WARNINGS,
  maxUploadMb,
  parseIdParam,
  parsePageParam,
  rerunLanguage,
  resolvePage,
  toHighlightRanges,
  uploadLanguageHints,
} from '../documentUtils';

const MB = 1024 * 1024;

describe('upload checks', () => {
  it('accepts PDF and DOCX by extension (case-insensitive) within the size limit', () => {
    expect(checkUploadFile({ name: 'szerzodes.pdf', size: 1000 }, 25 * MB)).toBeNull();
    expect(checkUploadFile({ name: 'JEGYZOKONYV.DOCX', size: 1000 }, 25 * MB)).toBeNull();
  });

  it('rejects other types, empty files and oversized files', () => {
    expect(checkUploadFile({ name: 'makro.docm', size: 1000 }, 25 * MB)).toBe('unsupported_file_type');
    expect(checkUploadFile({ name: 'program.exe', size: 1000 }, 25 * MB)).toBe('unsupported_file_type');
    expect(checkUploadFile({ name: 'noextension', size: 1000 }, 25 * MB)).toBe('unsupported_file_type');
    expect(checkUploadFile({ name: 'ures.pdf', size: 0 }, 25 * MB)).toBe('unsupported_file_type');
    expect(checkUploadFile({ name: 'nagy.pdf', size: 25 * MB + 1 }, 25 * MB)).toBe('file_too_large');
  });

  it('uses max_upload_mb from /api/meta when present, else 25 MB', () => {
    expect(maxUploadMb(undefined)).toBe(25);
    expect(maxUploadMb(makeMeta())).toBe(25);
    expect(maxUploadMb({ ...makeMeta(), max_upload_mb: 50 } as never)).toBe(50);
    expect(maxUploadMb({ ...makeMeta(), max_upload_mb: -1 } as never)).toBe(25);
    expect(maxUploadMb({ ...makeMeta(), max_upload_mb: '50' } as never)).toBe(25);
  });

  it('only treats snake_case strings as translatable codes', () => {
    expect(isSafeCode('ocr_unavailable')).toBe(true);
    expect(isSafeCode('errors:x')).toBe(false);
    expect(isSafeCode('a.b')).toBe(false);
    expect(isSafeCode(42)).toBe(false);
  });
});

describe('document language', () => {
  it('knows exactly the three new warning codes besides the existing ones', () => {
    expect([...KNOWN_WARNINGS].sort()).toEqual(
      [
        'duplicate_document',
        'language_mismatch',
        'ocr_language_unavailable',
        'ocr_low_confidence',
        'ocr_unavailable',
        'text_layer_suspect',
      ].sort(),
    );
  });

  it('preselects the case language when the profile allows it for documents, else the firm default', () => {
    expect(defaultUploadLanguage(makeFirm(), 'hu')).toBe('hu');
    expect(defaultUploadLanguage(makeIndiaFirm(), 'mr')).toBe('mr');
    expect(defaultUploadLanguage(makeIndiaFirm(), 'hi')).toBe('hi');
    // A Hungarian case kept after a switch to the India profile: the firm default.
    expect(defaultUploadLanguage(makeIndiaFirm(), 'hu')).toBe('en');
    expect(defaultUploadLanguage(makeIndiaFirm({ default_content_language: 'mr' }), null)).toBe('mr');
    expect(defaultUploadLanguage(makeIndiaFirm(), 'xx')).toBe('en');
    // A default that is not a document language falls back to the first document language.
    expect(defaultUploadLanguage(makeFirm({ default_content_language: 'hi' }), undefined)).toBe('hu');
    expect(defaultUploadLanguage(undefined, 'mr')).toBeNull();
  });

  it('hints when scans in the language cannot be read in this deployment', () => {
    const tesseractHuEn = makeMeta({ ocr_content_languages: ['hu', 'en'] });
    expect(uploadLanguageHints('hu', tesseractHuEn, makeFirm())).toEqual([]);
    expect(uploadLanguageHints('mr', tesseractHuEn, makeIndiaFirm())).toEqual(['ocr_unavailable', 'vision_off_hint']);
    expect(uploadLanguageHints('en', makeMeta({ ocr_content_languages: [] }), makeIndiaFirm())).toEqual([
      'ocr_unavailable',
    ]);
    // An older server without the field: no OCR hint.
    expect(uploadLanguageHints('en', makeMeta({ ocr_content_languages: undefined }), makeIndiaFirm())).toEqual([]);
    expect(uploadLanguageHints(null, tesseractHuEn, makeIndiaFirm())).toEqual([]);
    expect(uploadLanguageHints('hi', undefined, makeIndiaFirm())).toEqual([]);
  });

  it('says for Hindi and Marathi whether AI vision re-reads low-confidence scans (both switches on)', () => {
    const deploymentOn = makeMeta({ ocr_vision_fallback: true });
    const deploymentOff = makeMeta({ ocr_vision_fallback: false });
    const firmOn = makeIndiaFirm({ ocr_vision_fallback: true });
    const firmOff = makeIndiaFirm({ ocr_vision_fallback: false });
    expect(uploadLanguageHints('hi', deploymentOn, firmOn)).toEqual(['vision_hint']);
    expect(uploadLanguageHints('mr', deploymentOn, firmOff)).toEqual(['vision_off_hint']);
    expect(uploadLanguageHints('mr', deploymentOff, firmOn)).toEqual(['vision_off_hint']);
    // Latin-script languages get no vision hint (as before).
    expect(uploadLanguageHints('en', deploymentOn, firmOn)).toEqual([]);
    expect(uploadLanguageHints('hu', deploymentOn, makeFirm())).toEqual([]);
  });

  it('offers "Re-run OCR as …" only for a mismatch with an allowed detected language', () => {
    const marathiScanAsEnglish = {
      warnings: ['language_mismatch'],
      content_language: 'en' as const,
      detected_language: 'mr' as const,
    };
    expect(rerunLanguage(marathiScanAsEnglish, makeIndiaFirm())).toBe('mr');
    // Hungarian firms cannot upload Marathi documents: the warning keeps its hint only.
    expect(rerunLanguage(marathiScanAsEnglish, makeFirm())).toBeNull();
    expect(rerunLanguage({ ...marathiScanAsEnglish, warnings: [] }, makeIndiaFirm())).toBeNull();
    expect(rerunLanguage({ ...marathiScanAsEnglish, detected_language: null }, makeIndiaFirm())).toBeNull();
    expect(rerunLanguage({ ...marathiScanAsEnglish, detected_language: 'en' }, makeIndiaFirm())).toBeNull();
    expect(rerunLanguage(marathiScanAsEnglish, undefined)).toBeNull();
    // An English document uploaded as Hungarian in a Hungarian firm.
    expect(
      rerunLanguage({ warnings: ['language_mismatch'], content_language: 'hu', detected_language: 'en' }, makeFirm()),
    ).toBe('en');
  });
});

describe('viewer links and params', () => {
  it('builds encoded viewer links with page and chunk', () => {
    expect(documentViewerPath('c 1', 'd/1')).toBe('/cases/c%201/documents/d%2F1');
    expect(documentViewerPath('c1', 'd1', { page: 3, chunk: 'ch-9' })).toBe('/cases/c1/documents/d1?page=3&chunk=ch-9');
    expect(documentViewerPath('c1', 'd1', { page: 0 })).toBe('/cases/c1/documents/d1');
  });

  it('parses only positive integer pages and id-shaped chunk ids', () => {
    expect(parsePageParam('2')).toBe(2);
    expect(parsePageParam('0')).toBeNull();
    expect(parsePageParam('-1')).toBeNull();
    expect(parsePageParam('2.5')).toBeNull();
    expect(parsePageParam('1e3')).toBeNull();
    expect(parsePageParam(null)).toBeNull();
    expect(parseIdParam('44444444-4444-4444-8444-444444444444')).toBe('44444444-4444-4444-8444-444444444444');
    expect(parseIdParam('<script>')).toBeNull();
    expect(parseIdParam('../x')).toBeNull();
  });

  it('resolves the page to show', () => {
    expect(resolvePage([1, 2, 3], 2, null)).toBe(2);
    expect(resolvePage([1, 2, 3], 9, 3)).toBe(3);
    expect(resolvePage([1, 2, 3], null, 7)).toBe(1);
    expect(resolvePage([], 1, 1)).toBeNull();
  });
});

describe('buildPageSegments', () => {
  const text = 'Első bekezdés.\n\nMásodik bekezdés.\n\nHarmadik.';
  const chunks = [
    { id: 'b', chunk_index: 1, char_start: 16, char_end: 33 },
    { id: 'a', chunk_index: 0, char_start: 0, char_end: 14 },
  ];

  it('splits text along sorted chunk boundaries and keeps uncovered text', () => {
    const segments = buildPageSegments(text, chunks);
    expect(segments.map((segment) => [segment.kind, segment.text])).toEqual([
      ['chunk', 'Első bekezdés.'],
      ['chunk', 'Második bekezdés.'],
      ['gap', '\n\nHarmadik.'],
    ]);
  });

  it('clamps out-of-range and overlapping chunks', () => {
    const segments = buildPageSegments('abcdef', [
      { id: 'x', chunk_index: 0, char_start: 0, char_end: 4 },
      { id: 'y', chunk_index: 1, char_start: 2, char_end: 99 },
    ]);
    expect(segments.map((segment) => segment.text)).toEqual(['abcd', 'ef']);
  });

  it('returns the whole text as a gap when there are no chunks', () => {
    expect(buildPageSegments('csak szöveg', [])).toEqual([{ kind: 'gap', text: 'csak szöveg' }]);
  });
});

describe('misc', () => {
  it('formats OCR confidence as a clamped whole percentage', () => {
    expect(confidencePercent(87.6)).toBe(88);
    expect(confidencePercent(140)).toBe(100);
    expect(confidencePercent(null)).toBeNull();
    expect(confidencePercent(Number.NaN)).toBeNull();
  });

  it('validates highlight offsets from the API', () => {
    expect(toHighlightRanges([[0, 4], [6, 2], ['a', 3], [1.5, 3], [-1, 2], [5, 9, 1], [7, 9]])).toEqual([
      { start: 0, end: 4 },
      { start: 7, end: 9 },
    ]);
    expect(toHighlightRanges('nope')).toEqual([]);
  });
});
