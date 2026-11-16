import { readFileSync } from 'node:fs';
import { resolve } from 'node:path';
import { describe, expect, it } from 'vitest';
import i18n, { ensureLanguageLoaded } from '../../../i18n';
import { makeFirm, makeIndiaFirm, makeMeta } from '../../../test/fixtures';
import {
  buildPageSegments,
  canFlowText,
  checkUploadFile,
  confidencePercent,
  defaultUploadLanguage,
  documentViewerPath,
  flowLineBreaks,
  isLowConfidence,
  isSafeCode,
  isSettled,
  isWordDocument,
  KNOWN_WARNINGS,
  LOW_CONFIDENCE_THRESHOLDS,
  lowConfidenceThreshold,
  maxUploadMb,
  parseHighlightKind,
  parseIdParam,
  parsePageParam,
  parseSearchQueryParam,
  rerunLanguage,
  resolvePage,
  segmentMatchRanges,
  toHighlightRanges,
  uploadErrorCode,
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
    // An empty file of an allowed type is empty, not of an unsupported type.
    expect(checkUploadFile({ name: 'ures.pdf', size: 0 }, 25 * MB)).toBe('empty_file');
    expect(checkUploadFile({ name: 'ures.docx', size: 0 }, 25 * MB)).toBe('empty_file');
    expect(checkUploadFile({ name: 'ures.exe', size: 0 }, 25 * MB)).toBe('unsupported_file_type');
    expect(checkUploadFile({ name: 'nagy.pdf', size: 25 * MB + 1 }, 25 * MB)).toBe('file_too_large');
  });

  it('shows the server rejection of an empty file as empty_file', () => {
    expect(uploadErrorCode({ code: 'unsupported_file_type', details: { reason: 'empty_file' } })).toBe('empty_file');
    expect(uploadErrorCode({ code: 'unsupported_file_type', details: { reason: 'content_mismatch' } })).toBe(
      'unsupported_file_type',
    );
    expect(uploadErrorCode({ code: 'unsupported_file_type', details: null })).toBe('unsupported_file_type');
    expect(uploadErrorCode({ code: 'pdf_encrypted', details: { reason: 'empty_file' } })).toBe('pdf_encrypted');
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

/** Values of the `WARNING_*` constants of the backend (`services/ingestion/__init__.py`, read as text). */
function backendWarningCodes(): string[] {
  const source = readFileSync(resolve(process.cwd(), '../backend/verdictum/services/ingestion/__init__.py'), 'utf8');
  return [...source.matchAll(/^WARNING_[A-Z_]+ = "([a-z_]+)"/gm)].map((match) => match[1]!);
}

/** `LOW_CONFIDENCE_THRESHOLDS` of the backend registry (`verdictum/languages.py`, read as text). */
function backendLowConfidenceThresholds(): Record<string, number> {
  const source = readFileSync(resolve(process.cwd(), '../backend/verdictum/languages.py'), 'utf8');
  const block = /^LOW_CONFIDENCE_THRESHOLDS[^{]*\{([^}]*)\}/m.exec(source)?.[1];
  if (!block) throw new Error('LOW_CONFIDENCE_THRESHOLDS not found in languages.py');
  return Object.fromEntries([...block.matchAll(/"([a-z]{2})": ([\d.]+)/g)].map((match) => [match[1]!, Number(match[2])]));
}

describe('warnings', () => {
  it('knows every warning code of the backend, with a label and a hint in every language', async () => {
    const backend = backendWarningCodes();
    // no_text, pdf_active_content and ocr_failed among them: they used to show only "Warning (code)".
    expect(backend).toEqual(expect.arrayContaining(['no_text', 'pdf_active_content', 'ocr_failed']));
    expect([...KNOWN_WARNINGS].sort()).toEqual([...backend].sort());
    await ensureLanguageLoaded('hi');
    await ensureLanguageLoaded('mr');
    for (const language of ['en', 'hu', 'hi', 'mr']) {
      const t = i18n.getFixedT(language, 'documents');
      for (const code of KNOWN_WARNINGS) {
        expect(i18n.exists(`documents:warnings.${code}`, { lng: language }), `${language} warnings.${code}`).toBe(true);
        expect(i18n.exists(`documents:warning_hints.${code}`, { lng: language }), `${language} hint ${code}`).toBe(true);
        expect(t(`warnings.${code}`)).not.toBe(t('warnings.unknown'));
      }
    }
  });
});

describe('OCR confidence thresholds', () => {
  it('mirror the backend registry (60, and 83 for Hindi and Marathi)', () => {
    expect(LOW_CONFIDENCE_THRESHOLDS).toEqual(backendLowConfidenceThresholds());
    expect(LOW_CONFIDENCE_THRESHOLDS).toEqual({ hu: 60, en: 60, hi: 83, mr: 83 });
  });

  it('flag a page by the threshold of the document language, on the unrounded value', () => {
    // A Marathi or Hindi scan at 62 % is uncertain (the document gets ocr_low_confidence); English is not.
    expect(isLowConfidence(62.1, 'mr')).toBe(true);
    expect(isLowConfidence(62.1, 'hi')).toBe(true);
    expect(isLowConfidence(62.1, 'en')).toBe(false);
    expect(isLowConfidence(62.1, 'hu')).toBe(false);
    expect(isLowConfidence(82.6, 'mr')).toBe(true);
    expect(isLowConfidence(83, 'mr')).toBe(false);
    expect(isLowConfidence(59.9, 'hu')).toBe(true);
    // Unknown or missing language: the default threshold; no confidence: never flagged.
    expect(lowConfidenceThreshold('xx')).toBe(60);
    expect(lowConfidenceThreshold(null)).toBe(60);
    expect(isLowConfidence(null, 'mr')).toBe(false);
    expect(isLowConfidence(Number.NaN, 'mr')).toBe(false);
  });
});

describe('document status and kind', () => {
  it('treats ready and failed documents as settled', () => {
    expect(isSettled('ready')).toBe(true);
    expect(isSettled('failed')).toBe(true);
    expect(isSettled('uploaded')).toBe(false);
    expect(isSettled('processing')).toBe(false);
  });

  it('recognises Word files by their MIME type', () => {
    expect(isWordDocument({ mime_type: 'application/vnd.openxmlformats-officedocument.wordprocessingml.document' })).toBe(
      true,
    );
    expect(isWordDocument({ mime_type: 'application/pdf' })).toBe(false);
  });
});

describe('document language', () => {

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
    // A search hit says so (the viewer then announces "Search hit"); without a chunk there is nothing to mark.
    expect(documentViewerPath('c1', 'd1', { page: 3, chunk: 'ch-9', from: 'search' })).toBe(
      '/cases/c1/documents/d1?page=3&chunk=ch-9&from=search',
    );
    expect(documentViewerPath('c1', 'd1', { page: 3, from: 'search' })).toBe('/cases/c1/documents/d1?page=3');
    // The search query travels with a search hit only (trimmed, at most 200 characters), for the viewer's marks.
    expect(documentViewerPath('c1', 'd1', { page: 3, chunk: 'ch-9', from: 'search', q: ' kötbér or "napi díj" ' })).toBe(
      '/cases/c1/documents/d1?page=3&chunk=ch-9&from=search&q=k%C3%B6tb%C3%A9r+or+%22napi+d%C3%ADj%22',
    );
    expect(documentViewerPath('c1', 'd1', { page: 3, chunk: 'ch-9', q: 'kötbér' })).toBe(
      '/cases/c1/documents/d1?page=3&chunk=ch-9',
    );
    expect(documentViewerPath('c1', 'd1', { chunk: 'ch-9', from: 'search', q: 'x'.repeat(250) })).toContain(
      `q=${'x'.repeat(200)}`,
    );
    expect(documentViewerPath('c1', 'd1', { chunk: 'ch-9', from: 'search', q: '   ' })).not.toContain('q=');
    expect(parseSearchQueryParam(null)).toBe('');
    expect(parseSearchQueryParam('  धनादेश ')).toBe('धनादेश');
    expect(parseSearchQueryParam('y'.repeat(300))).toHaveLength(200);
    expect(parseHighlightKind('search')).toBe('search');
    expect(parseHighlightKind(null)).toBe('cited');
    expect(parseHighlightKind('<script>')).toBe('cited');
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
    expect(segments.map((segment) => [segment.kind, segment.text, segment.start])).toEqual([
      ['chunk', 'Első bekezdés.', 0],
      ['chunk', 'Második bekezdés.', 16],
      ['gap', '\n\nHarmadik.', 33],
    ]);
  });

  it("maps a passage's search matches (page offsets) onto its segment", () => {
    expect(segmentMatchRanges([[16, 23], [24, 32]], 16)).toEqual([
      { start: 0, end: 7 },
      { start: 8, end: 16 },
    ]);
    expect(segmentMatchRanges('nope', 16)).toEqual([]);
  });

  it('clamps out-of-range and overlapping chunks', () => {
    const segments = buildPageSegments('abcdef', [
      { id: 'x', chunk_index: 0, char_start: 0, char_end: 4 },
      { id: 'y', chunk_index: 1, char_start: 2, char_end: 99 },
    ]);
    expect(segments.map((segment) => segment.text)).toEqual(['abcd', 'ef']);
  });

  it('returns the whole text as a gap when there are no chunks', () => {
    expect(buildPageSegments('csak szöveg', [])).toEqual([{ kind: 'gap', text: 'csak szöveg', start: 0 }]);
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

describe('flowLineBreaks (the viewer\'s "Flow text")', () => {
  it('joins the layout line breaks of a sentence, one character for one', () => {
    const text =
      '6.2. A késedelmi kötbér mértéke a nettó Vállalkozói Díj 0,5%-a minden késedelmes\nnaptári nap után,\n' +
      'legfeljebb azonban a nettó Vállalkozói Díj 10%-a.';
    const flowed = flowLineBreaks(text);
    expect(flowed).toBe(
      '6.2. A késedelmi kötbér mértéke a nettó Vállalkozói Díj 0,5%-a minden késedelmes naptári nap után, ' +
        'legfeljebb azonban a nettó Vállalkozói Díj 10%-a.',
    );
    expect(flowed).toHaveLength(text.length);
    // Every other character is where it was, so passage and search offsets still fit.
    for (let index = 0; index < text.length; index += 1) {
      if (text[index] !== '\n') expect(flowed[index]).toBe(text[index]);
    }
  });

  it('keeps paragraph breaks, numbered points, list items and headings on their own lines', () => {
    const text = [
      'VÁLLALKOZÁSI SZERZŐDÉS',
      'amely létrejött a felek között',
      '',
      'A felek az alábbiakban',
      'állapodnak meg:',
      '1. A Vállalkozó elvégzi',
      'a munkát.',
      '6.2. Kötbér',
      'a) első eset',
      '(b) második eset',
      '(iv) negyedik',
      'IV. FEJEZET',
      '- felsorolás',
      '• pont',
      '– gondolatjel',
      '§ 5 hivatkozás',
      '2026. február 10-én írták alá,',
      'a felek.',
    ].join('\n');
    expect(flowLineBreaks(text).split('\n')).toEqual([
      'VÁLLALKOZÁSI SZERZŐDÉS', // a heading stays apart from the next line
      'amely létrejött a felek között',
      '',
      'A felek az alábbiakban állapodnak meg:',
      '1. A Vállalkozó elvégzi a munkát.',
      '6.2. Kötbér',
      'a) első eset',
      '(b) második eset',
      '(iv) negyedik',
      'IV. FEJEZET',
      '- felsorolás',
      '• pont',
      '– gondolatjel',
      '§ 5 hivatkozás 2026. február 10-én írták alá, a felek.', // a year is not a numbered point
    ]);
  });

  it('joins Devanagari lines and keeps Devanagari numbered points apart', () => {
    const text = 'धनादेश क्रमांक ००४५१२ हा माझ्या अशिलांनी\nजुलै २०२६ मध्ये दिला होता.\n१. पहिला मुद्दा\nक) उपमुद्दा';
    expect(flowLineBreaks(text)).toBe(
      'धनादेश क्रमांक ००४५१२ हा माझ्या अशिलांनी जुलै २०२६ मध्ये दिला होता.\n१. पहिला मुद्दा\nक) उपमुद्दा',
    );
  });

  it('leaves text without single line breaks as it is', () => {
    expect(flowLineBreaks('Egy sor.')).toBe('Egy sor.');
    expect(flowLineBreaks('Első bekezdés.\n\nMásodik bekezdés.')).toBe('Első bekezdés.\n\nMásodik bekezdés.');
    expect(flowLineBreaks('Sor\n   \nmásik')).toBe('Sor\n   \nmásik'); // a line of spaces is blank
  });

  it('applies to PDF pages only, not to Word paragraphs', () => {
    expect(['text', 'ocr', 'vision'].map(canFlowText)).toEqual([true, true, true]);
    expect(canFlowText('docx')).toBe(false);
  });
});
