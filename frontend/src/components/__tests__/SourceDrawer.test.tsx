import { screen } from '@testing-library/react';
import { describe, expect, it } from 'vitest';
import type { Citation, VerifiedSource } from '../../api/types';
import { errorResponse, installFetchMock } from '../../test/fetchMock';
import { makeChunk, makeMe } from '../../test/fixtures';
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
