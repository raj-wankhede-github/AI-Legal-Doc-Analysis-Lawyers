import { screen, waitFor, within } from '@testing-library/react';
import { describe, expect, it } from 'vitest';
import type { DocumentDetail } from '../../api/documents';
import { makeCaseDetail } from '../../features/cases/__tests__/caseFixtures';
import {
  DOC_CASE_ID,
  DOCUMENT_ID,
  makeDocumentDetail,
  makePage,
  PAGE_ONE_TEXT,
} from '../../features/documents/__tests__/documentFixtures';
import { errorResponse, installFetchMock, jsonResponse, type FetchMock } from '../../test/fetchMock';
import { IN_SAMPLE_TEXT, makeChunk, makeIndiaFirm, makeMe, makeMeta } from '../../test/fixtures';
import { LocationDisplay, renderWithProviders } from '../../test/utils';
import DocumentPage from '../DocumentPage';

const DOC_PATH = `/api/documents/${DOCUMENT_ID}`;

function setup(detail: DocumentDetail | (() => Response) = makeDocumentDetail()): FetchMock {
  return installFetchMock()
    .on('GET', '/api/meta', makeMeta())
    .on('GET', `/api/cases/${DOC_CASE_ID}`, makeCaseDetail())
    .on('GET', DOC_PATH, typeof detail === 'function' ? detail : () => jsonResponse(detail))
    .on('GET', `${DOC_PATH}/pages/1`, makePage(1))
    .on('GET', `${DOC_PATH}/pages/2`, makePage(2));
}

function render(search = '', caseId = DOC_CASE_ID) {
  return renderWithProviders(
    <>
      <DocumentPage />
      <LocationDisplay />
    </>,
    {
      route: `/cases/${caseId}/documents/${DOCUMENT_ID}${search}`,
      path: '/cases/:caseId/documents/:documentId',
      me: makeMe(),
    },
  );
}

function pageText(): HTMLElement {
  return screen.getByTestId('page-text');
}

/** A Marathi reply uploaded as English in an India-profile firm (English interface). */
function marathiAsEnglish(overrides: Partial<DocumentDetail> = {}): DocumentDetail {
  return makeDocumentDetail({
    filename: '04_reply_notice_mr.docx',
    content_language: 'en',
    detected_language: 'mr',
    warnings: ['language_mismatch'],
    pages: [{ page_no: 1, label: '¶ 1–12', method: 'docx', ocr_confidence: null, char_count: 140 }],
    ...overrides,
  });
}

function setupIndia(detail: DocumentDetail, role: 'owner' | 'editor' | 'viewer' = 'editor'): FetchMock {
  return installFetchMock()
    .on('GET', '/api/meta', makeMeta())
    .on('GET', `/api/cases/${DOC_CASE_ID}`, makeCaseDetail({ my_role: role, content_language: 'en' }))
    .on('GET', DOC_PATH, () => jsonResponse(detail))
    .on('GET', `${DOC_PATH}/pages/1`, makePage(1, { label: '¶ 1–12', method: 'text', text: IN_SAMPLE_TEXT.mr, chunks: [] }));
}

function renderIndia() {
  return renderWithProviders(<DocumentPage />, {
    route: `/cases/${DOC_CASE_ID}/documents/${DOCUMENT_ID}`,
    path: '/cases/:caseId/documents/:documentId',
    me: makeMe({ locale: 'en', firm: makeIndiaFirm() }),
  });
}

describe('DocumentPage', () => {
  it('shows the page list and the first page by default, with breadcrumbs and OCR info', async () => {
    setup();
    render();
    expect(await screen.findByRole('heading', { level: 2, name: '01_vallalkozasi_szerzodes.pdf' })).toBeInTheDocument();
    const nav = screen.getByRole('navigation', { name: 'A dokumentum oldalai' });
    const pageButtons = within(nav).getAllByRole('button');
    expect(pageButtons).toHaveLength(2);
    expect(pageButtons[0]).toHaveAttribute('aria-current', 'page');
    expect(within(nav).getByTestId('ocr-confidence')).toHaveTextContent('OCR 54%');
    await waitFor(() => expect(pageText()).toHaveTextContent('A Felek megállapodnak.'));
    const blocks = pageText().querySelectorAll('[data-chunk-id]');
    expect(blocks).toHaveLength(2);
    expect(screen.getByRole('link', { name: 'Építő-Mester Kft. kontra Lakóház Beruházó Zrt. — vállalkozási díj' })).toHaveAttribute(
      'href',
      `/cases/${DOC_CASE_ID}`,
    );
    expect(screen.getByRole('link', { name: 'Vissza a dokumentumokhoz' })).toHaveAttribute(
      'href',
      `/cases/${DOC_CASE_ID}/documents`,
    );
  });

  it('opens ?page= and highlights and scrolls to ?chunk=', async () => {
    const scrolled: Element[] = [];
    const original = HTMLElement.prototype.scrollIntoView;
    HTMLElement.prototype.scrollIntoView = function scrollIntoView(this: HTMLElement) {
      scrolled.push(this);
    };
    try {
      setup();
      render('?page=2&chunk=ch-2b');
      await waitFor(() => expect(screen.getByTestId('page-text')).toHaveTextContent('Késedelmes fizetés'));
      const highlighted = pageText().querySelector('[data-highlighted="true"]');
      expect(highlighted).toHaveAttribute('data-chunk-id', 'ch-2b');
      expect(highlighted).toHaveTextContent('4.3. Késedelmes fizetés esetén kamat jár.');
      expect(highlighted).toHaveTextContent('Hivatkozott szakasz');
      await waitFor(() => expect(scrolled).toContain(highlighted));
      expect(screen.queryByTestId('chunk-not-found')).not.toBeInTheDocument();
    } finally {
      HTMLElement.prototype.scrollIntoView = original;
    }
  });

  it('finds the page of a ?chunk= link without a page via the chunk endpoint', async () => {
    const api = setup();
    api.on('GET', '/api/chunks/ch-2a', makeChunk({ id: 'ch-2a', document_id: DOCUMENT_ID, page_no: 2 }));
    render('?chunk=ch-2a');
    await waitFor(() => expect(pageText().querySelector('[data-highlighted="true"]')).toHaveAttribute('data-chunk-id', 'ch-2a'));
    expect(api.callsTo('GET', `${DOC_PATH}/pages/1`)).toHaveLength(0);
  });

  it('warns when the referenced chunk is not on the page', async () => {
    setup();
    render('?page=1&chunk=ch-2b');
    expect(await screen.findByTestId('chunk-not-found')).toHaveTextContent('A hivatkozott szakasz ezen az oldalon nem található.');
  });

  it('switches pages from the list and with the previous/next buttons', async () => {
    setup();
    const { user } = render('?page=1');
    await waitFor(() => expect(pageText()).toHaveTextContent('A Felek megállapodnak.'));
    const nav = screen.getByRole('navigation', { name: 'A dokumentum oldalai' });
    await user.click(within(nav).getByRole('button', { name: /2\. oldal/ }));
    await waitFor(() => expect(pageText()).toHaveTextContent('48 500 000 Ft'));
    expect(screen.getByTestId('location')).toHaveTextContent(`?page=2`);
    await user.click(screen.getByRole('button', { name: 'Előző oldal' }));
    await waitFor(() => expect(pageText()).toHaveTextContent('A Felek megállapodnak.'));
    expect(screen.getByRole('button', { name: 'Előző oldal' })).toBeDisabled();
  });

  it('renders document text strictly as text (no HTML injection)', async () => {
    const hostile = '<img src=x onerror="alert(1)"> <script>alert(2)</script> <b>vastag</b>';
    const api = setup();
    api.on('GET', `${DOC_PATH}/pages/1`, makePage(1, { text: hostile, chunks: [{ id: 'h1', chunk_index: 0, char_start: 0, char_end: hostile.length }] }));
    render();
    await waitFor(() => expect(pageText()).toHaveTextContent('<img src=x onerror="alert(1)">'));
    expect(pageText().querySelector('img')).toBeNull();
    expect(pageText().querySelector('script')).toBeNull();
    expect(pageText().querySelector('b')).toBeNull();
  });

  it('keeps every visible character of the page text', async () => {
    setup();
    render();
    await waitFor(() => expect(pageText().querySelectorAll('[data-chunk-id]')).toHaveLength(2));
    const blocks = [...pageText().querySelectorAll('[data-chunk-id]')].map((block) => {
      const clone = block.cloneNode(true) as HTMLElement;
      clone.querySelectorAll('[aria-hidden="true"]').forEach((node) => node.remove());
      return clone.textContent;
    });
    expect(blocks.join('\n\n')).toBe(PAGE_ONE_TEXT);
  });

  it('shows processing and failure states', async () => {
    setup(makeDocumentDetail({ status: 'processing', pages: [] }));
    const { unmount } = render();
    expect(await screen.findByTestId('document-processing')).toHaveTextContent('A dokumentum feldolgozása folyamatban van.');
    unmount();

    setup(makeDocumentDetail({ status: 'failed', error_code: 'too_many_pages', pages: [] }));
    render();
    expect(await screen.findByText('A dokumentum túl sok oldalt tartalmaz.')).toBeInTheDocument();
  });

  it('shows not found for inaccessible documents', async () => {
    setup(() => errorResponse(404, 'not_found'));
    render();
    expect(await screen.findByText('A keresett elem nem található, vagy nincs jogosultsága a megtekintéséhez.')).toBeInTheDocument();
    expect(screen.getByRole('heading', { level: 2, name: 'Dokumentum' })).toBeInTheDocument();
  });

  it('shows the language of the document, and marks the page text with it', async () => {
    setup(makeDocumentDetail({ content_language: 'hu', detected_language: 'hu' }));
    render();
    const bar = await screen.findByTestId('document-language-bar');
    expect(within(bar).getByTestId('language-badge')).toHaveTextContent('Magyar');
    await waitFor(() => expect(pageText()).toHaveAttribute('lang', 'hu'));
    // A Hungarian firm (document languages hu and en): editors may change it; no mismatch, no re-run.
    expect(within(bar).getByRole('button', { name: 'Nyelv módosítása…' })).toBeInTheDocument();
    expect(screen.queryByTestId('rerun-as')).not.toBeInTheDocument();
    expect(screen.queryByTestId('detected-language')).not.toBeInTheDocument();
  });

  it('renders Marathi page text with lang="mr"', async () => {
    setupIndia(marathiAsEnglish({ content_language: 'mr', warnings: [] }));
    renderIndia();
    await waitFor(() => expect(pageText()).toHaveTextContent(IN_SAMPLE_TEXT.mr));
    expect(pageText()).toHaveAttribute('lang', 'mr');
    expect(within(screen.getByTestId('document-language-bar')).getByTestId('language-badge')).toHaveTextContent(
      'Marathi',
    );
  });

  it('offers "Re-run OCR as Marathi" for a mismatch and PATCHes after confirmation', async () => {
    const api = setupIndia(marathiAsEnglish());
    api.on('PATCH', DOC_PATH, (request) =>
      jsonResponse({ ...marathiAsEnglish(), status: 'uploaded', ...(request.body as object) }),
    );
    const { user } = renderIndia();
    expect(await screen.findByText('Language may be wrong')).toBeInTheDocument();
    expect(screen.getByTestId('detected-language')).toHaveTextContent('Detected language: Marathi');
    await user.click(screen.getByRole('button', { name: 'Re-run OCR as Marathi' }));
    const dialog = await screen.findByRole('dialog', { name: 'Change document language' });
    expect(dialog).toHaveTextContent('Source links in existing analyses, answers and drafts will open the page');
    expect(api.callsTo('PATCH', DOC_PATH)).toHaveLength(0);
    await user.click(within(dialog).getByRole('button', { name: 'Process again' }));
    await waitFor(() => expect(api.callsTo('PATCH', DOC_PATH)).toHaveLength(1));
    expect(api.callsTo('PATCH', DOC_PATH)[0]?.body).toEqual({ content_language: 'mr' });
    expect(await screen.findByText('The document is being processed again.')).toBeInTheDocument();
    // The document is fetched again (now being processed).
    await waitFor(() => expect(api.callsTo('GET', DOC_PATH).length).toBeGreaterThan(1));
  });

  it('changes the language from the dialog (current language not selectable) and handles 409', async () => {
    const api = setupIndia(marathiAsEnglish({ warnings: [], detected_language: null }));
    api.on('PATCH', DOC_PATH, () => errorResponse(409, 'conflict'));
    const { user } = renderIndia();
    await user.click(await screen.findByRole('button', { name: 'Change language…' }));
    const dialog = await screen.findByRole('dialog', { name: 'Change document language' });
    const select = within(dialog).getByRole('combobox', { name: 'New language' }) as HTMLSelectElement;
    expect([...select.options].map((option) => [option.value, option.disabled])).toEqual([
      ['en', true],
      ['hi', false],
      ['mr', false],
    ]);
    expect(select).toHaveValue('hi');
    await user.selectOptions(select, 'mr');
    await user.click(within(dialog).getByRole('button', { name: 'Process again' }));
    expect(await within(dialog).findByTestId('change-language-busy')).toHaveTextContent(
      'The document is being processed. Try again when it is ready.',
    );
    expect(api.callsTo('PATCH', DOC_PATH)[0]?.body).toEqual({ content_language: 'mr' });
    // The 409 refreshed the document.
    await waitFor(() => expect(api.callsTo('GET', DOC_PATH).length).toBeGreaterThan(1));
  });

  it('hides the language actions from viewers and while the document is processed', async () => {
    setupIndia(marathiAsEnglish(), 'viewer');
    const { unmount } = renderIndia();
    expect(await screen.findByText('Language may be wrong')).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'Change language…' })).not.toBeInTheDocument();
    expect(screen.queryByTestId('rerun-as')).not.toBeInTheDocument();
    unmount();

    setupIndia(marathiAsEnglish({ status: 'processing', warnings: [], pages: [] }));
    renderIndia();
    expect(await screen.findByTestId('document-processing')).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'Change language…' })).not.toBeInTheDocument();
  });

  it('shows the mismatch hint without the re-run action when the detected language is not allowed', async () => {
    // An English text uploaded as Hindi, detected as Hungarian: not a document language of the firm.
    setupIndia(marathiAsEnglish({ content_language: 'hi', detected_language: 'hu' }));
    renderIndia();
    expect(await screen.findByText('Language may be wrong')).toBeInTheDocument();
    expect(screen.queryByTestId('rerun-as')).not.toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Change language…' })).toBeInTheDocument();
  });

  it('redirects links that name the wrong case to the document\'s real case', async () => {
    setup();
    render('?page=2', 'other-case');
    await waitFor(() =>
      expect(screen.getByTestId('location')).toHaveTextContent(`/cases/${DOC_CASE_ID}/documents/${DOCUMENT_ID}?page=2`),
    );
  });
});
