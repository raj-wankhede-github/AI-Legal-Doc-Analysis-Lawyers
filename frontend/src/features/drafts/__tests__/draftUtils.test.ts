import { describe, expect, it } from 'vitest';
import {
  buildEditPlan,
  cleanMultiline,
  countDeletedSourceParagraphs,
  countDiffWords,
  diffTexts,
  diffVersions,
  draftEditorPath,
  draftLanguage,
  flaggedParagraphDomIds,
  hasMissingMarker,
  initialParagraphState,
  mergeReplacements,
  paragraphFlag,
  paragraphKey,
  parseVersionParam,
  splitMissingMarkers,
  type DiffPart,
  type ParagraphDraftState,
} from '../draftUtils';
import { normalizeDraftDetail, normalizeDraftList, parseDraftContent } from '../normalize';
import { makeContent, makeParagraph, makeSection, makeSource } from './draftFixtures';

function oldText(parts: DiffPart[]): string {
  return parts.filter((part) => part.kind !== 'added').map((part) => part.value).join('');
}

function newText(parts: DiffPart[]): string {
  return parts.filter((part) => part.kind !== 'removed').map((part) => part.value).join('');
}

describe('paragraphFlag (spec §8)', () => {
  it('flags AI paragraphs by grounding and review state', () => {
    expect(paragraphFlag('ai', { support: 'supported', needs_review: false })).toBe('none');
    expect(paragraphFlag('ai', { support: 'unverified', needs_review: false })).toBe('review');
    expect(paragraphFlag('ai', { support: 'supported', needs_review: true })).toBe('review');
    expect(paragraphFlag('ai', { support: 'no_source', needs_review: false })).toBe('no_source');
    // Red wins over amber for AI text without a source.
    expect(paragraphFlag('ai', { support: 'no_source', needs_review: true })).toBe('no_source');
  });

  it('does not flag fixed template text for missing sources, only for needs_review', () => {
    expect(paragraphFlag('fixed', { support: 'no_source', needs_review: false })).toBe('none');
    expect(paragraphFlag('fixed', { support: 'no_source', needs_review: true })).toBe('review');
  });

  it('lists flagged paragraph DOM ids in document order', () => {
    expect(flaggedParagraphDomIds(makeContent().sections)).toEqual([
      'draft-paragraph-1-1',
      'draft-paragraph-1-2',
      'draft-paragraph-1-3',
    ]);
  });
});

describe('splitMissingMarkers', () => {
  it('splits [[HIÁNYZÓ: …]] markers (case-insensitive) from plain text', () => {
    expect(splitMissingMarkers('Illeték: [[HIÁNYZÓ: összeg]] Ft, bíróság: [[hiányzó:név]].')).toEqual([
      { text: 'Illeték: ', missing: false },
      { text: '[[HIÁNYZÓ: összeg]]', missing: true },
      { text: ' Ft, bíróság: ', missing: false },
      { text: '[[hiányzó:név]]', missing: true },
      { text: '.', missing: false },
    ]);
  });

  it('keeps markup as plain text segments', () => {
    const text = '<img src=x onerror=alert(1)> [[HIÁNYZÓ: <b>x</b>]]';
    const segments = splitMissingMarkers(text);
    expect(segments.map((segment) => segment.text).join('')).toBe(text);
    expect(segments.find((segment) => segment.missing)?.text).toBe('[[HIÁNYZÓ: <b>x</b>]]');
  });

  it('returns an empty list for empty text and a single segment without markers', () => {
    expect(splitMissingMarkers('')).toEqual([]);
    expect(splitMissingMarkers('Nincs jelölés.')).toEqual([{ text: 'Nincs jelölés.', missing: false }]);
  });

  it('splits the [[MISSING: …]] markers of English, Hindi and Marathi drafts', () => {
    expect(splitMissingMarkers('To: Vikram Kulkarni, [[MISSING: postal address of the drawer]].')).toEqual([
      { text: 'To: Vikram Kulkarni, ', missing: false },
      { text: '[[MISSING: postal address of the drawer]]', missing: true },
      { text: '.', missing: false },
    ]);
    expect(splitMissingMarkers('न्यायालय: [[ missing : न्यायालयाचे नाव]]')).toEqual([
      { text: 'न्यायालय: ', missing: false },
      { text: '[[ missing : न्यायालयाचे नाव]]', missing: true },
    ]);
  });

  it('recognises a localised Hindi or Marathi keyword like the backend (MISSING_MARKER_RE)', () => {
    // A mixed probe; the danda ends a Hindi clause (Marathi ends sentences with the full stop).
    const text = 'पता: [[अनुपलब्ध: पत्ता]]; दिनांक: [[माहिती उपलब्ध नाही: तारीख]] बाद में भरें।';
    expect(splitMissingMarkers(text)).toEqual([
      { text: 'पता: ', missing: false },
      { text: '[[अनुपलब्ध: पत्ता]]', missing: true },
      { text: '; दिनांक: ', missing: false },
      { text: '[[माहिती उपलब्ध नाही: तारीख]]', missing: true },
      { text: ' बाद में भरें।', missing: false },
    ]);
    // ZWNJ / ZWJ may sit inside a Devanagari keyword (written as code points: they are invisible).
    const zwnj = String.fromCharCode(0x200c);
    const zwj = String.fromCharCode(0x200d);
    expect(hasMissingMarker(`[[अनु${zwnj}पलब्ध: पत्ता]]`)).toBe(true);
    expect(splitMissingMarkers(`[[माहि${zwj}ती नाही: तारीख]]`)).toEqual([
      { text: `[[माहि${zwj}ती नाही: तारीख]]`, missing: true },
    ]);
    expect(hasMissingMarker('[[HIÁNYZÓ: összeg]]')).toBe(true);
  });

  it('does not treat other bracketed text or plain Devanagari text as a marker', () => {
    expect(hasMissingMarker('[[Note: x]]')).toBe(false);
    expect(hasMissingMarker('[MISSING: x]')).toBe(false);
    expect(hasMissingMarker('धनादेश क्रमांक 004512 दि. 14.08.2026 रोजी परत आला.')).toBe(false);
    // A keyword is at most 40 characters long.
    expect(hasMissingMarker(`[[${'क'.repeat(41)}: x]]`)).toBe(false);
    expect(hasMissingMarker(`[[${'क'.repeat(40)}: x]]`)).toBe(true);
  });
});

describe('countDeletedSourceParagraphs (OB-3)', () => {
  const kept = makeSource({ document_id: 'doc-kept', chunk_id: 'chunk-kept' });
  const gone = makeSource({ document_id: 'doc-gone', chunk_id: 'chunk-gone' });
  const sections = [
    makeSection({
      paragraphs: [
        makeParagraph({ id: 'p1', sources: [kept] }),
        makeParagraph({ id: 'p2', sources: [gone] }),
        makeParagraph({ id: 'p3', sources: [kept, gone, gone] }),
        makeParagraph({ id: 'p4', sources: [] }),
      ],
    }),
    makeSection({ key: 'b', paragraphs: [makeParagraph({ id: 'p5', sources: [{ ...gone, chunk_id: null }] })] }),
  ];

  it('counts each paragraph with a source of a document that is no longer in the case once', () => {
    expect(countDeletedSourceParagraphs(sections, new Set(['doc-kept']))).toBe(2);
    expect(countDeletedSourceParagraphs(sections, new Set(['doc-kept', 'doc-gone']))).toBe(0);
    // Every document deleted: each paragraph with a passage source counts.
    expect(countDeletedSourceParagraphs(sections, new Set())).toBe(3);
  });

  it('counts nothing while the documents are unknown, and never a source without a passage', () => {
    expect(countDeletedSourceParagraphs(sections, undefined)).toBe(0);
    // p5 cites no passage (the red unknown-source chip): it is not counted as deleted.
    expect(countDeletedSourceParagraphs(sections.slice(1), new Set())).toBe(0);
  });
});

describe('draftLanguage', () => {
  it('is the recorded output language, and Hungarian for a draft without one (as the backend reads it)', () => {
    const hungarian = makeContent();
    expect(hungarian.generation?.output_language).toBeNull();
    expect(draftLanguage(hungarian)).toBe('hu');
    expect(draftLanguage({ generation: null })).toBe('hu');
    expect(draftLanguage(null)).toBe('hu');
    expect(draftLanguage({ generation: { ...hungarian.generation!, output_language: 'hi' } })).toBe('hi');
  });
});

describe('buildEditPlan', () => {
  const content = makeContent();

  function editsWith(changes: Record<string, Partial<ParagraphDraftState>>): Map<string, ParagraphDraftState> {
    const edits = new Map<string, ParagraphDraftState>();
    for (const section of content.sections) {
      for (const paragraph of section.paragraphs) {
        const key = paragraphKey(section.key, paragraph.id);
        edits.set(key, { ...initialParagraphState(paragraph), ...changes[key] });
      }
    }
    return edits;
  }

  it('sends nothing when only whitespace changed (the server would store the same text)', () => {
    const plan = buildEditPlan(content, 1, editsWith({ [paragraphKey('tenyallas', 'p-00000011')]: { text: '  A felek 2026. február 10-én vállalkozási szerződést kötöttek.\r\n' } }));
    expect(plan.request).toBeNull();
    expect(plan.changed).toBe(0);
  });

  it('sends changed, removed and confirmed paragraphs only, grouped by section', () => {
    const plan = buildEditPlan(
      content,
      1,
      editsWith({
        [paragraphKey('tenyallas', 'p-00000011')]: { text: 'A felek 2026. február 10-én szerződést kötöttek.' },
        [paragraphKey('tenyallas', 'p-00000013')]: { text: '   ' },
        [paragraphKey('tenyallas', 'p-00000014')]: { reviewed: true },
        // Confirming a paragraph that is not flagged sends nothing.
        [paragraphKey('fejlec', 'p-0f0fc179')]: { reviewed: true },
      }),
    );
    expect(plan.changed).toBe(2);
    expect(plan.removed).toBe(1);
    expect(plan.request).toEqual({
      base_version_no: 1,
      sections: [
        {
          key: 'tenyallas',
          paragraphs: [
            { id: 'p-00000011', text: 'A felek 2026. február 10-én szerződést kötöttek.' },
            { id: 'p-00000013', text: '' },
            {
              id: 'p-00000014',
              text: 'A kijavítás határideje [[HIÁNYZÓ: a kijavítás határideje]] volt.',
              needs_review: false,
            },
          ],
        },
      ],
    });
  });

  it('sends needs_review=true for a paragraph the lawyer flags, with or without a text change', () => {
    const plan = buildEditPlan(
      content,
      1,
      editsWith({
        [paragraphKey('fejlec', 'p-0f0fc179')]: { flagged: true },
        [paragraphKey('tenyallas', 'p-00000011')]: { flagged: true, text: 'A felek szerződést kötöttek.' },
        // A paragraph that is already flagged, or that is removed, cannot be flagged again.
        [paragraphKey('tenyallas', 'p-00000013')]: { flagged: true, text: '' },
        [paragraphKey('tenyallas', 'p-00000014')]: { flagged: true },
      }),
    );
    expect(plan.changed).toBe(2);
    expect(plan.removed).toBe(1);
    expect(plan.request).toEqual({
      base_version_no: 1,
      sections: [
        { key: 'fejlec', paragraphs: [{ id: 'p-0f0fc179', text: content.sections[0]!.paragraphs[0]!.text, needs_review: true }] },
        {
          key: 'tenyallas',
          paragraphs: [
            { id: 'p-00000011', text: 'A felek szerződést kötöttek.', needs_review: true },
            { id: 'p-00000013', text: '' },
          ],
        },
      ],
    });
  });

  it('reports paragraphs over the 20 000 character limit', () => {
    const key = paragraphKey('tenyallas', 'p-00000011');
    const plan = buildEditPlan(content, 1, editsWith({ [key]: { text: 'x'.repeat(20_001) } }));
    expect(plan.tooLong).toEqual([key]);
  });

  it('cleans text like the backend (CRLF, control characters, surrounding whitespace)', () => {
    expect(cleanMultiline(' a\r\nb\u0007\tc \n')).toBe('a\nb\tc');
  });
});

describe('diffTexts / diffVersions', () => {
  it('produces a faithful word-level diff for a small example', () => {
    const before = 'A felperes 100 000 Ft-ot követel.';
    const after = 'A felperes 120 000 Ft-ot követel késedelmi kamattal.';
    const parts = diffTexts(before, after);
    expect(oldText(parts)).toBe(before);
    expect(newText(parts)).toBe(after);
    expect(parts.filter((part) => part.kind === 'removed').map((part) => part.value)).toEqual(['100']);
    expect(parts.filter((part) => part.kind === 'added').map((part) => part.value.trim())).toEqual([
      '120',
      'késedelmi kamattal',
    ]);
    expect(parts[0]).toEqual({ kind: 'equal', value: 'A felperes ' });
  });

  it('shows a replaced phrase as one deletion followed by one insertion', () => {
    const before = '[[HIÁNYZÓ: az eljáró bíróság megnevezése]] részére\nÜgyszám: (a bíróság tölti ki)';
    const after = 'Fővárosi Törvényszék részére\nÜgyszám: (a bíróság tölti ki)';
    const parts = diffTexts(before, after);
    expect(oldText(parts)).toBe(before);
    expect(newText(parts)).toBe(after);
    expect(parts.slice(0, 2)).toEqual([
      { kind: 'removed', value: '[[HIÁNYZÓ: az eljáró bíróság megnevezése]]' },
      { kind: 'added', value: 'Fővárosi Törvényszék' },
    ]);
    expect(parts[2]).toEqual({ kind: 'equal', value: ' részére\nÜgyszám: (a bíróság tölti ki)' });
  });

  it('keeps pure insertions and deletions as they are', () => {
    const parts = mergeReplacements([
      { kind: 'equal', value: 'A ' },
      { kind: 'added', value: 'nagyon' },
      { kind: 'equal', value: ' ' },
      { kind: 'added', value: 'fontos' },
      { kind: 'equal', value: ' szöveg.' },
    ]);
    expect(parts.map((part) => part.kind)).toEqual(['equal', 'added', 'equal', 'added', 'equal']);
  });

  it('marks identical text as a single equal part', () => {
    expect(diffTexts('Változatlan.', 'Változatlan.')).toEqual([{ kind: 'equal', value: 'Változatlan.' }]);
    expect(diffTexts('', '')).toEqual([]);
  });

  it('aligns sections by key and reports added, removed, changed and unchanged sections', () => {
    const older = makeContent([
      makeSection({ key: 'a', title: 'A', paragraphs: [makeParagraph({ text: 'Első szöveg.' })] }),
      makeSection({ key: 'b', title: 'B', paragraphs: [makeParagraph({ text: 'Törölt szakasz.' })] }),
      makeSection({ key: 'c', title: 'C', paragraphs: [makeParagraph({ text: 'Azonos.' })] }),
    ]);
    const newer = makeContent([
      makeSection({ key: 'c', title: 'C', paragraphs: [makeParagraph({ text: 'Azonos.' })] }),
      makeSection({ key: 'a', title: 'A', paragraphs: [makeParagraph({ text: 'Első módosított szöveg.' })] }),
      makeSection({ key: 'd', title: 'D', paragraphs: [makeParagraph({ text: 'Új rész.' })] }),
    ]);
    const diffs = diffVersions(older, newer);
    expect(diffs.map((diff) => [diff.key, diff.status])).toEqual([
      ['c', 'unchanged'],
      ['a', 'changed'],
      ['d', 'added'],
      ['b', 'removed'],
    ]);
    expect(diffs[2]?.parts).toEqual([{ kind: 'added', value: 'Új rész.' }]);
    expect(diffs[3]?.parts).toEqual([{ kind: 'removed', value: 'Törölt szakasz.' }]);
    expect(countDiffWords(diffs)).toEqual({ added: 3, removed: 2 });
  });
});

describe('normalisation of untrusted draft payloads', () => {
  it('falls back to safe values for unknown enums and malformed items', () => {
    const content = parseDraftContent({
      sections: [
        {
          key: 'x',
          title: 'X',
          kind: 'evil',
          paragraphs: [
            { id: 'p-1', text: 'Szöveg', sources: [{ ref: 'S1', quote: 'q', verified: 'yes' }], support: 'trusted' },
            'not a paragraph',
          ],
        },
        null,
      ],
      missing_information: ['egy', 7, ''],
      review: { flagged: 999 },
    });
    expect(content.sections).toHaveLength(1);
    const section = content.sections[0]!;
    expect(section.kind).toBe('ai');
    expect(section.paragraphs).toHaveLength(1);
    // `verified: "yes"` is not `true`; the unknown support is derived from the sources.
    expect(section.paragraphs[0]?.sources[0]?.verified).toBe(false);
    expect(section.paragraphs[0]?.support).toBe('unverified');
    expect(content.missing_information).toEqual(['egy']);
    // Review counters are recomputed from what is rendered.
    expect(content.review.flagged).toBe(1);
  });

  it('drops list items without an id and sorts versions newest first', () => {
    expect(normalizeDraftList([{ id: '' }, { title: 'x' }, { id: 'd1', status: 'bogus', generation_state: 'running' }])).toEqual([
      expect.objectContaining({ id: 'd1', status: 'draft', generation_state: 'running' }),
    ]);
    const detail = normalizeDraftDetail({
      id: 'd1',
      current_version_no: 2,
      generation_progress: { done: 9, total: 3 },
      generation_error_code: 'Bad Code!',
      versions: [{ version_no: 1, source: 'ai_generate' }, { version_no: 2, source: 'hacked' }, { version_no: 0 }],
      current: null,
    });
    expect(detail?.versions.map((version) => [version.version_no, version.source])).toEqual([
      [2, 'manual_edit'],
      [1, 'ai_generate'],
    ]);
    expect(detail?.generation_progress).toEqual({ done: 3, total: 3 });
    expect(detail?.generation_error_code).toBe('unknown');
  });
});

describe('paths', () => {
  it('encodes editor paths and validates the version parameter', () => {
    expect(draftEditorPath('c 1', 'd/2', 3)).toBe('/cases/c%201/drafts/d%2F2?v=3');
    expect(parseVersionParam('12')).toBe(12);
    expect(parseVersionParam('0')).toBeNull();
    expect(parseVersionParam('1e3')).toBeNull();
    expect(parseVersionParam(null)).toBeNull();
  });
});
