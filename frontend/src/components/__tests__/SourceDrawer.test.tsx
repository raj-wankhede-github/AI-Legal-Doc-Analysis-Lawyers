import { screen, within } from '@testing-library/react';
import { describe, expect, it } from 'vitest';
import type { Citation, Locale, VerifiedSource } from '../../api/types';
import { makeDocumentDetail } from '../../features/documents/__tests__/documentFixtures';
import { ensureLanguageLoaded } from '../../i18n';
import { errorResponse, installFetchMock } from '../../test/fetchMock';
import { IN_SAMPLE_TEXT, makeChunk, makeIndiaFirm, makeMe } from '../../test/fixtures';
import { renderWithProviders } from '../../test/utils';
import { SourceChip } from '../SourceChip';
import { SourceDrawer } from '../SourceDrawer';

const chunk = makeChunk();
const CHUNK_PATH = `/api/chunks/${chunk.id}`;

function passage(): HTMLElement {
  return screen.getByTestId('passage-text');
}

describe('SourceDrawer', () => {
  it('loads the chunk and highlights the quote with <mark> elements', async () => {
    installFetchMock().on('GET', CHUNK_PATH, chunk);
    renderWithProviders(
      <SourceDrawer opened onClose={() => {}} chunkId={chunk.id} quote="köteles a vállalkozói díjat" verified />,
      { me: makeMe() },
    );
    expect(await screen.findByText('vallalkozasi_szerzodes.pdf')).toBeInTheDocument();
    expect(screen.getByText('3. oldal')).toBeInTheDocument();
    expect(screen.getByText('Ellenőrzött idézet')).toBeInTheDocument();
    const marks = passage().querySelectorAll('mark');
    expect(marks).toHaveLength(1);
    expect(marks[0]).toHaveTextContent('köteles a vállalkozói díjat');
    expect(passage().textContent).toBe(chunk.text);
    expect(screen.queryByTestId('quote-not-found')).not.toBeInTheDocument();
  });

  it('warns when the quote cannot be located in the passage', async () => {
    installFetchMock().on('GET', CHUNK_PATH, chunk);
    renderWithProviders(
      <SourceDrawer opened onClose={() => {}} chunkId={chunk.id} quote="90 napon belül" verified={false} />,
      { me: makeMe() },
    );
    expect(await screen.findByTestId('quote-not-found')).toHaveTextContent(
      'A hivatkozott idézet nem található pontosan ebben a szakaszban.',
    );
    expect(screen.getByText('Nem ellenőrzött idézet')).toBeInTheDocument();
    expect(passage().querySelectorAll('mark')).toHaveLength(0);
  });

  it('renders markup in document text as inert text (no HTML injection)', async () => {
    const hostile = makeChunk({ text: 'Lásd: <img src=x onerror="alert(1)"> és <b>vastag</b> szöveg.' });
    installFetchMock().on('GET', CHUNK_PATH, hostile);
    renderWithProviders(
      <SourceDrawer opened onClose={() => {}} chunkId={chunk.id} quote='<img src=x onerror="alert(1)">' />,
      { me: makeMe() },
    );
    await screen.findByTestId('passage-text');
    expect(passage().querySelector('img')).toBeNull();
    expect(passage().querySelector('b')).toBeNull();
    expect(passage().textContent).toBe(hostile.text);
    expect(passage().querySelector('mark')).toHaveTextContent('<img src=x onerror="alert(1)">');
  });

  it('links to the document page when a case id is given', async () => {
    installFetchMock().on('GET', CHUNK_PATH, chunk);
    renderWithProviders(<SourceDrawer opened onClose={() => {}} chunkId={chunk.id} caseId="case-1" />, {
      me: makeMe(),
    });
    const link = await screen.findByRole('link', { name: /Megnyitás a dokumentumban/ });
    expect(link).toHaveAttribute('href', `/cases/case-1/documents/${chunk.document_id}?page=3&chunk=${chunk.id}`);
  });

  it('shows the translated error when the chunk is not accessible', async () => {
    installFetchMock().on('GET', CHUNK_PATH, () => errorResponse(404, 'not_found'));
    renderWithProviders(<SourceDrawer opened onClose={() => {}} chunkId={chunk.id} />, { me: makeMe() });
    expect(
      await screen.findByText('A keresett elem nem található, vagy nincs jogosultsága a megtekintéséhez.'),
    ).toBeInTheDocument();
    expect(screen.queryByTestId('passage-replaced')).not.toBeInTheDocument();
  });

  it('shows the stored quote and links to the page when the passage was replaced (404)', async () => {
    // A Marathi document processed again (new language): its old passage ids are gone, the document is not.
    const api = installFetchMock()
      .on('GET', CHUNK_PATH, () => errorResponse(404, 'not_found'))
      .on(
        'GET',
        '/api/documents/doc-04',
        makeDocumentDetail({ id: 'doc-04', filename: '04_reply_notice_mr.docx', content_language: 'mr' }),
      );
    renderWithProviders(
      <SourceDrawer
        opened
        onClose={() => {}}
        chunkId={chunk.id}
        quote={IN_SAMPLE_TEXT.mr}
        verified
        caseId="case-1"
        documentId="doc-04"
        pageNo={2}
        filename="04_reply_notice_mr.docx"
        pageLabel="पृष्ठ 2"
      />,
      { me: makeMe({ locale: 'en', firm: makeIndiaFirm() }) },
    );
    const fallback = await screen.findByTestId('passage-replaced');
    expect(fallback).toHaveTextContent(
      'This passage was replaced when the document was processed again. The stored quote is shown; open the page to find it.',
    );
    expect(within(fallback).getByTestId('stored-quote')).toHaveTextContent(IN_SAMPLE_TEXT.mr);
    expect(within(fallback).getByText('04_reply_notice_mr.docx')).toBeInTheDocument();
    // The stored label "पृष्ठ 2" in the English UI.
    expect(within(fallback).getByText('Page 2')).toBeInTheDocument();
    expect(within(fallback).getByRole('link', { name: /Open in document/ })).toHaveAttribute(
      'href',
      '/cases/case-1/documents/doc-04?page=2',
    );
    // No error alert, and no passage text (it no longer exists).
    expect(screen.queryByRole('button', { name: 'Retry' })).not.toBeInTheDocument();
    expect(screen.queryByTestId('passage-text')).not.toBeInTheDocument();
    expect(api.callsTo('GET', CHUNK_PATH)).toHaveLength(1);
    expect(api.callsTo('GET', '/api/documents/doc-04')).toHaveLength(1);
  });

  it('says the document was deleted and shows the stored file name and quote, without a retry', async () => {
    // Deleting a document deletes its passages; analyses, answers and drafts keep their sources. Until
    // 2026-10-27 the drawer showed the generic not-found error ("…or you do not have permission…") with a
    // Retry button that could never succeed.
    const api = installFetchMock()
      .on('GET', CHUNK_PATH, () => errorResponse(404, 'not_found'))
      .on('GET', `/api/documents/${chunk.document_id}`, () => errorResponse(404, 'not_found'));
    renderWithProviders(
      <SourceDrawer
        opened
        onClose={() => {}}
        chunkId={chunk.id}
        quote="köteles a vállalkozói díjat"
        verified
        caseId="case-1"
        documentId={chunk.document_id}
        pageNo={3}
        filename={chunk.filename}
        pageLabel="3. oldal"
      />,
      { me: makeMe() },
    );
    const deleted = await screen.findByTestId('document-deleted');
    expect(deleted).toHaveTextContent('A hivatkozott dokumentumot törölték az ügyből. A tárolt idézet látható.');
    expect(within(deleted).getByText(chunk.filename)).toBeInTheDocument();
    expect(within(deleted).getByText('3. oldal')).toBeInTheDocument();
    expect(within(deleted).getByTestId('stored-quote')).toHaveTextContent('köteles a vállalkozói díjat');
    // The source was verified when it was written, but a deleted document can no longer back the quote:
    // the drawer shows a neutral "Dokumentum törölve" badge, never a green "Ellenőrzött idézet" (t4-analysis-2).
    expect(within(deleted).getByTestId('deleted-badge')).toHaveTextContent('Dokumentum törölve');
    expect(screen.queryByText('Ellenőrzött idézet')).not.toBeInTheDocument();
    expect(screen.queryByText('Nem ellenőrzött idézet')).not.toBeInTheDocument();
    expect(screen.queryByText(/nincs jogosultsága/)).not.toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'Újrapróbálás' })).not.toBeInTheDocument();
    expect(screen.queryByTestId('passage-replaced')).not.toBeInTheDocument();
    expect(screen.queryByRole('link', { name: /Megnyitás a dokumentumban/ })).not.toBeInTheDocument();
    expect(api.callsTo('GET', `/api/documents/${chunk.document_id}`)).toHaveLength(1);
  });

  it('loads nothing when the caller already knows that the document was deleted', async () => {
    const api = installFetchMock();
    renderWithProviders(
      <SourceDrawer
        opened
        onClose={() => {}}
        chunkId={chunk.id}
        quote="köteles a vállalkozói díjat"
        verified
        documentId={chunk.document_id}
        filename={chunk.filename}
        pageLabel="3. oldal"
        documentDeleted
      />,
      { me: makeMe() },
    );
    expect(await screen.findByTestId('document-deleted')).toBeInTheDocument();
    expect(screen.getByTestId('deleted-badge')).toHaveTextContent('Dokumentum törölve');
    expect(screen.queryByText('Ellenőrzött idézet')).not.toBeInTheDocument();
    expect(api.calls).toHaveLength(0);
  });

  it('does not repeat or highlight a quote that is the whole passage', async () => {
    installFetchMock().on('GET', CHUNK_PATH, chunk);
    renderWithProviders(<SourceDrawer opened onClose={() => {}} chunkId={chunk.id} quote={` ${chunk.text}\n`} verified />, {
      me: makeMe(),
    });
    expect(await screen.findByTestId('whole-passage')).toHaveTextContent('A hivatkozás a teljes szakaszra vonatkozik.');
    expect(passage().textContent).toBe(chunk.text);
    expect(passage().querySelectorAll('mark')).toHaveLength(0);
    expect(screen.queryByText('Hivatkozott idézet')).not.toBeInTheDocument();
    expect(screen.queryByTestId('quote-not-found')).not.toBeInTheDocument();
  });

  it('shows the document lookup error when it fails for another reason', async () => {
    installFetchMock()
      .on('GET', CHUNK_PATH, () => errorResponse(404, 'not_found'))
      .on('GET', `/api/documents/${chunk.document_id}`, () => errorResponse(500, 'internal_error'));
    renderWithProviders(
      <SourceDrawer opened onClose={() => {}} chunkId={chunk.id} quote="köteles" documentId={chunk.document_id} pageNo={3} />,
      { me: makeMe() },
    );
    const alert = await screen.findByRole('alert');
    expect(alert).toHaveAttribute('data-error-code', 'internal_error');
    expect(screen.queryByTestId('passage-replaced')).not.toBeInTheDocument();
  });

  it('keeps the error alert for other errors even when the document is known', async () => {
    installFetchMock().on('GET', CHUNK_PATH, () => errorResponse(500, 'internal_error'));
    renderWithProviders(
      <SourceDrawer opened onClose={() => {}} chunkId={chunk.id} quote="köteles" documentId={chunk.document_id} pageNo={3} />,
      { me: makeMe() },
    );
    expect(await screen.findByRole('alert')).toBeInTheDocument();
    expect(screen.queryByTestId('passage-replaced')).not.toBeInTheDocument();
  });

  it('does not fetch while closed', () => {
    const api = installFetchMock();
    renderWithProviders(<SourceDrawer opened={false} onClose={() => {}} chunkId={chunk.id} />, { me: makeMe() });
    expect(api.calls).toHaveLength(0);
  });
});

describe('SourceChip', () => {
  const verified: VerifiedSource = {
    ref: 'S3',
    quote: 'köteles a vállalkozói díjat',
    verified: true,
    score: 100,
    chunk_id: chunk.id,
    document_id: chunk.document_id,
    filename: chunk.filename,
    page_no: 3,
    label: '3. oldal',
  };

  it('shows "D1 · 3. oldal" and opens the drawer on click', async () => {
    installFetchMock().on('GET', CHUNK_PATH, chunk);
    const { user } = renderWithProviders(<SourceChip source={verified} documentLabel="D1" />, { me: makeMe() });
    const chip = await screen.findByRole('button', { name: /D1 · 3\. oldal/ });
    expect(chip).toHaveAttribute('data-verified', 'true');
    await user.click(chip);
    expect(await screen.findByTestId('passage-text')).toBeInTheDocument();
    expect(screen.getByTestId('passage-text').querySelector('mark')).toHaveTextContent('köteles a vállalkozói díjat');
  });

  it('shows the page in the English UI ("Page 3") and keeps other labels as stored', async () => {
    installFetchMock().on('GET', CHUNK_PATH, chunk);
    const { user } = renderWithProviders(
      <>
        <SourceChip source={verified} documentLabel="D1" />
        <SourceChip source={{ ...verified, label: '¶ 1–12' }} documentLabel="D2" />
      </>,
      { me: makeMe({ locale: 'en' }) },
    );
    const chip = await screen.findByRole('button', { name: /D1 · Page 3$/ });
    expect(screen.getByRole('button', { name: /D2 · ¶ 1–12$/ })).toBeInTheDocument();
    await user.click(chip);
    expect(await screen.findByTestId('passage-text')).toBeInTheDocument();
    expect(screen.getByText('Page 3')).toBeInTheDocument();
    expect(screen.queryByText(/oldal/)).not.toBeInTheDocument();
  });

  it('marks unverified quotes', async () => {
    installFetchMock();
    renderWithProviders(<SourceChip source={{ ...verified, verified: false, score: 40 }} />, { me: makeMe() });
    const chip = await screen.findByRole('button', { name: /vallalkozasi_szerzodes\.pdf · 3\. oldal/ });
    expect(chip).toHaveAttribute('data-verified', 'false');
  });

  it('names an unnumbered chip with its visible text and describes the whole file name, status and quote (OB-22)', async () => {
    installFetchMock();
    const longName = { ...verified, filename: '01_vallalkozasi_szerzodes.pdf' };
    renderWithProviders(<SourceChip source={longName} />, { me: makeMe({ locale: 'en' }) });
    const chip = await screen.findByRole('button', { name: 'Open source: 01_vallalkozasi_szerzod….pdf · Page 3' });
    expect(chip).toHaveTextContent('01_vallalkozasi_szerzod….pdf · Page 3');
    expect(chip).toHaveAccessibleDescription(
      '01_vallalkozasi_szerzodes.pdf, Page 3. Verified quote: “köteles a vállalkozói díjat”',
    );
  });

  it('tells apart chips that cite two quotes of one passage by their descriptions (OB-22)', async () => {
    installFetchMock();
    renderWithProviders(
      <>
        <SourceChip source={verified} />
        <SourceChip source={{ ...verified, quote: '30 napon belül megfizetni', verified: false, score: 40 }} />
        <SourceChip source={{ ...verified, quote: '' }} deleted />
      </>,
      { me: makeMe() },
    );
    const chips = await screen.findAllByRole('button', { name: /vallalkozasi_szerzodes\.pdf · 3\. oldal/ });
    expect(chips).toHaveLength(3);
    expect(chips[0]).toHaveAccessibleDescription(
      'vallalkozasi_szerzodes.pdf, 3. oldal. Ellenőrzött idézet: „köteles a vállalkozói díjat”',
    );
    expect(chips[1]).toHaveAccessibleDescription(
      'vallalkozasi_szerzodes.pdf, 3. oldal. Nem ellenőrzött idézet: „30 napon belül megfizetni”',
    );
    expect(chips[2]).toHaveAccessibleDescription('vallalkozasi_szerzodes.pdf, 3. oldal. Dokumentum törölve.');
  });

  it('shows the quote when the chip gets the keyboard focus (OB-22)', async () => {
    installFetchMock();
    const { user } = renderWithProviders(<SourceChip source={verified} documentLabel="D1" />, { me: makeMe() });
    await screen.findByRole('button', { name: /D1 · 3\. oldal/ });
    await user.tab();
    expect(await screen.findByTestId('source-chip-quote')).toHaveTextContent('„köteles a vállalkozói díjat”');
  });

  it('renders references to unknown passages as a disabled red chip', async () => {
    const api = installFetchMock();
    const { user } = renderWithProviders(
      <SourceChip source={{ ...verified, chunk_id: null, document_id: null, verified: false, score: 0 }} />,
      { me: makeMe() },
    );
    const chip = await screen.findByRole('button', { name: 'Ismeretlen forrás' });
    expect(chip).toHaveAttribute('aria-disabled', 'true');
    await user.click(chip);
    expect(screen.queryByTestId('passage-text')).not.toBeInTheDocument();
    expect(api.calls).toHaveLength(0);
  });

  it.each<[Locale, string]>([
    ['hu', '„köteles a vállalkozói díjat”'],
    ['en', '“köteles a vállalkozói díjat”'],
    ['hi', '“köteles a vállalkozói díjat”'],
    ['mr', '“köteles a vállalkozói díjat”'],
  ])('[%s] quotes the passage in the tooltip with the quotation marks of the interface language', async (locale, shown) => {
    installFetchMock();
    await ensureLanguageLoaded(locale);
    const { user } = renderWithProviders(<SourceChip source={verified} documentLabel="D1" />, { me: makeMe({ locale }) });
    await user.hover(await screen.findByRole('button', { name: /D1/ }));
    expect(await screen.findByTestId('source-chip-quote')).toHaveTextContent(shown);
  });

  it('names the drawer close button in the interface language', async () => {
    installFetchMock().on('GET', CHUNK_PATH, chunk);
    const { user } = renderWithProviders(<SourceChip source={verified} documentLabel="D1" />, { me: makeMe() });
    await user.click(await screen.findByRole('button', { name: /D1 · 3\. oldal/ }));
    await screen.findByTestId('passage-text');
    expect(screen.getByRole('button', { name: 'Bezárás' })).toHaveClass('mantine-Drawer-close');
  });

  it('accepts Q&A citations', async () => {
    installFetchMock();
    const citation: Citation = {
      chunk_id: chunk.id,
      document_id: chunk.document_id,
      filename: chunk.filename,
      page_no: 3,
      label: '3. oldal',
      cited_text: '30 napon belül megfizetni',
    };
    renderWithProviders(<SourceChip source={citation} documentLabel="D2" />, { me: makeMe() });
    expect(await screen.findByRole('button', { name: /D2 · 3\. oldal/ })).toHaveAttribute('data-verified', 'true');
  });
});
