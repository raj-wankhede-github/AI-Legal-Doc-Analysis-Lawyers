import { screen, within } from '@testing-library/react';
import { describe, expect, it } from 'vitest';
import type { Citation, VerifiedSource } from '../../api/types';
import { makeDocumentDetail } from '../../features/documents/__tests__/documentFixtures';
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

  it('keeps the not-found error, without the replaced note or a link, when the document was deleted', async () => {
    // Deleting a document deletes its passages; analyses, answers and drafts keep their sources.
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
    expect(
      await screen.findByText('A keresett elem nem található, vagy nincs jogosultsága a megtekintéséhez.'),
    ).toBeInTheDocument();
    expect(screen.queryByTestId('passage-replaced')).not.toBeInTheDocument();
    expect(screen.queryByText(/újrafeldolgozásakor/)).not.toBeInTheDocument();
    expect(screen.queryByRole('link', { name: /Megnyitás a dokumentumban/ })).not.toBeInTheDocument();
    expect(api.callsTo('GET', `/api/documents/${chunk.document_id}`)).toHaveLength(1);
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
