import { act, screen, waitFor, within } from '@testing-library/react';
import { describe, expect, it, vi } from 'vitest';
import { documentKeys, type DocumentDetail } from '../../api/documents';
import { makeCaseDetail } from '../../features/cases/__tests__/caseFixtures';
import {
  DOC_CASE_ID,
  DOCUMENT_ID,
  makeDocumentDetail,
  makePage,
  PAGE_ONE_TEXT,
} from '../../features/documents/__tests__/documentFixtures';
import { FLOW_TEXT_STORAGE_KEY } from '../../features/documents/useFlowText';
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

  it('announces a search hit as a search hit, not as a cited passage (?from=search)', async () => {
    setup();
    render('?page=2&chunk=ch-2b&from=search');
    await waitFor(() => expect(screen.getByTestId('page-text')).toHaveTextContent('Késedelmes fizetés'));
    const highlighted = pageText().querySelector('[data-highlighted="true"]');
    expect(highlighted).toHaveAttribute('data-chunk-id', 'ch-2b');
    expect(highlighted).toHaveTextContent('Keresési találat:');
    expect(highlighted).not.toHaveTextContent('Hivatkozott szakasz');
  });

  it("marks the words a search hit's query matched (server ranges), and keeps the query on other pages", async () => {
    const text = makePage(2).text;
    const at = (word: string): [number, number] => [text.indexOf(word), text.indexOf(word) + word.length];
    const api = setup();
    api.on('GET', `${DOC_PATH}/pages/2`, (request) => {
      const base = makePage(2);
      if (!request.url.searchParams.get('q')) return jsonResponse(base);
      const [first, second] = base.chunks;
      return jsonResponse({
        ...base,
        chunks: [
          { ...first!, matches: [at('díj')] },
          { ...second!, matches: [at('Késedelmes'), at('kamat')] },
        ],
      });
    });
    const { user } = render('?page=2&chunk=ch-2b&from=search&q=k%C3%A9sedelmes%20or%20d%C3%ADj%20or%20kamat');
    await waitFor(() => expect(pageText().querySelectorAll('mark[data-search-match]')).toHaveLength(3));
    expect(api.callsTo('GET', `${DOC_PATH}/pages/2`)[0]?.url.searchParams.get('q')).toBe('késedelmes or díj or kamat');
    const marks = [...pageText().querySelectorAll('mark[data-search-match]')].map((mark) => mark.textContent);
    expect(marks).toEqual(['díj', 'Késedelmes', 'kamat']);
    // The opened passage stays highlighted and announced as a search hit; its text is complete.
    const highlighted = pageText().querySelector('[data-highlighted="true"]');
    expect(highlighted).toHaveAttribute('data-chunk-id', 'ch-2b');
    expect(highlighted).toHaveTextContent('Keresési találat:');
    expect(highlighted).toHaveTextContent('4.3. Késedelmes fizetés esetén kamat jár.');
    expect(highlighted?.querySelectorAll('mark[data-search-match]')).toHaveLength(2);

    // Another page keeps the query, so its matches are marked too.
    await user.click(screen.getByRole('button', { name: 'Előző oldal' }));
    await waitFor(() => expect(screen.getByTestId('location')).toHaveTextContent('page=1'));
    expect(screen.getByTestId('location')).toHaveTextContent('q=k%C3%A9sedelmes+or+d%C3%ADj+or+kamat');
    await waitFor(() =>
      expect(api.callsTo('GET', `${DOC_PATH}/pages/1`).at(-1)?.url.searchParams.get('q')).toBe(
        'késedelmes or díj or kamat',
      ),
    );
  });

  it('asks for no matches and marks nothing without a query', async () => {
    const api = setup();
    render('?page=2&chunk=ch-2b&from=search');
    await waitFor(() => expect(pageText()).toHaveTextContent('Késedelmes fizetés'));
    expect(api.callsTo('GET', `${DOC_PATH}/pages/2`)[0]?.url.search).toBe('');
    expect(pageText().querySelectorAll('mark')).toHaveLength(0);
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

  it("writes the page list's methods in the entry's colour, not the dimmed grey on the current page's background", async () => {
    setup();
    render();
    await waitFor(() => expect(pageText()).toHaveTextContent('A Felek megállapodnak.'));
    const nav = screen.getByRole('navigation', { name: 'A dokumentum oldalai' });
    const listed = within(nav).getAllByText('Szövegréteg');
    expect(listed.length).toBeGreaterThan(0);
    // Dimmed grey on the current page's navy-light background reached only 3.7:1 (axe color-contrast).
    for (const method of listed) expect(method.getAttribute('style') ?? '').not.toContain('--mantine-color-dimmed');
    // Under the page title (on the white page) the method stays dimmed.
    const outside = screen.getAllByText('Szövegréteg').filter((element) => !nav.contains(element));
    expect(outside).toHaveLength(1);
    expect(outside[0]!.getAttribute('style')).toContain('--mantine-color-dimmed');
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

  describe('a page without text', () => {
    const EMPTY_PAGE = 'Ezen az oldalon nincs kinyerhető szöveg.';
    const UNREAD_SCAN = 'A szkennelt oldal szövegét nem sikerült felismerni, ezért ez az oldal nem szerepel az elemzésekben.';

    /** A one-page scan whose stored page has no text, read with `method` (what ingestion stored). */
    function scan(method: DocumentDetail['pages'][number]['method'], warnings: string[]) {
      const api = setup(
        makeDocumentDetail({
          page_count: 1,
          warnings,
          pages: [{ page_no: 1, label: '1. oldal', method, ocr_confidence: null, char_count: 0 }],
        }),
      );
      api.on('GET', `${DOC_PATH}/pages/1`, makePage(1, { method, text: '', chunks: [] }));
      render();
    }

    it.each([
      // Without Tesseract, ingestion keeps the page's empty text layer: the method stays `text`.
      ['no Tesseract (method text, ocr_unavailable)', 'text', ['ocr_unavailable']],
      ['no Tesseract model for the language (method text)', 'text', ['ocr_language_unavailable']],
      ['a page read by OCR before Tesseract went missing (method ocr)', 'ocr', ['ocr_unavailable']],
      // Tesseract failed on the page (a timeout or a crash): ingestion keeps its empty text layer, method `text`.
      ['an OCR run that failed on the page (method text, ocr_failed)', 'text', ['ocr_failed']],
    ] as const)('explains an unreadable scan: %s', async (_case, method, warnings) => {
      scan(method, [...warnings]);
      expect(await screen.findByText(EMPTY_PAGE)).toBeInTheDocument();
      expect(screen.getByText(UNREAD_SCAN)).toBeInTheDocument();
    });

    it.each([
      ['a blank page Tesseract read (method ocr)', 'ocr', []],
      ['an empty text-layer page', 'text', []],
      ['a page of a document with only other warnings', 'text', ['ocr_low_confidence', 'no_text']],
      // OCR failed on another page of the document; this blank page Tesseract did read.
      ['a blank page Tesseract read in a document whose OCR failed elsewhere (method ocr, ocr_failed)', 'ocr', ['ocr_failed']],
    ] as const)('says only that there is no text for %s', async (_case, method, warnings) => {
      scan(method, [...warnings]);
      expect(await screen.findByText(EMPTY_PAGE)).toBeInTheDocument();
      expect(screen.queryByText(UNREAD_SCAN)).not.toBeInTheDocument();
    });
  });

  it('leads back to the documents of the case when only the document is missing', async () => {
    setup(() => errorResponse(404, 'not_found'));
    render();
    await screen.findByText('A keresett elem nem található, vagy nincs jogosultsága a megtekintéséhez.');
    // The header's button and the not-found state's: both to the case's documents, which still exist.
    await waitFor(() =>
      expect(screen.getByRole('link', { name: 'Építő-Mester Kft. kontra Lakóház Beruházó Zrt. — vállalkozási díj' })).toBeInTheDocument(),
    );
    const back = screen.getAllByRole('link', { name: 'Vissza a dokumentumokhoz' });
    expect(back).toHaveLength(2);
    for (const link of back) expect(link).toHaveAttribute('href', `/cases/${DOC_CASE_ID}/documents`);
    expect(screen.queryByRole('link', { name: 'Vissza az ügyekhez' })).not.toBeInTheDocument();
  });

  it("leads back to the case list when the link's case is not accessible either (another firm's document)", async () => {
    const api = setup(() => errorResponse(404, 'not_found'));
    api.on('GET', `/api/cases/${DOC_CASE_ID}`, () => errorResponse(404, 'not_found'));
    render();
    await screen.findByText('A keresett elem nem található, vagy nincs jogosultsága a megtekintéséhez.');
    // The case's documents page would only be a second not-found page.
    await waitFor(() => expect(screen.getAllByRole('link', { name: 'Vissza az ügyekhez' })).toHaveLength(2));
    for (const link of screen.getAllByRole('link', { name: 'Vissza az ügyekhez' })) {
      expect(link).toHaveAttribute('href', '/cases');
    }
    expect(screen.queryByRole('link', { name: 'Vissza a dokumentumokhoz' })).not.toBeInTheDocument();
    // Nor do the breadcrumbs lead to the case or its documents.
    expect(screen.queryByRole('link', { name: 'Ügy részletei' })).not.toBeInTheDocument();
    expect(screen.queryByRole('link', { name: 'Dokumentumok' })).not.toBeInTheDocument();
    for (const link of screen.getAllByRole('link')) expect(link.getAttribute('href')).not.toContain(DOC_CASE_ID);
    expect(screen.queryByRole('button', { name: 'Újrapróbálás' })).not.toBeInTheDocument();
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

  it('says that the browser switched accounts, not "being processed", on 409 account_changed', async () => {
    const api = setupIndia(marathiAsEnglish());
    const me = makeMe({ locale: 'en', firm: makeIndiaFirm() });
    api
      .on('PATCH', DOC_PATH, () => errorResponse(409, 'account_changed'))
      .on('GET', '/api/auth/me', me)
      .on('GET', '/api/auth/accounts', { accounts: [], max_accounts: 3 });
    const { user } = renderIndia();
    // The dialog …
    await user.click(await screen.findByRole('button', { name: 'Change language…' }));
    const dialog = await screen.findByRole('dialog', { name: 'Change document language' });
    await user.selectOptions(within(dialog).getByRole('combobox', { name: 'New language' }), 'mr');
    await user.click(within(dialog).getByRole('button', { name: 'Process again' }));
    expect(
      await within(dialog).findByText(/This browser has switched to another account in the meantime\./),
    ).toBeInTheDocument();
    expect(within(dialog).queryByTestId('change-language-busy')).not.toBeInTheDocument();
    await user.click(within(dialog).getByRole('button', { name: 'Cancel' }));
    await waitFor(() => expect(screen.queryByRole('dialog')).not.toBeInTheDocument());

    // … and the one-click re-run.
    await user.click(screen.getByRole('button', { name: 'Re-run OCR as Marathi' }));
    const confirm = await screen.findByRole('dialog', { name: 'Change document language' });
    await user.click(within(confirm).getByRole('button', { name: 'Process again' }));
    await waitFor(() => expect(api.callsTo('PATCH', DOC_PATH)).toHaveLength(2));
    expect(await screen.findByText(/This browser has switched to another account in the meantime\./)).toBeInTheDocument();
    expect(screen.queryByText('The document is being processed. Try again when it is ready.')).not.toBeInTheDocument();
    // Not a reason to reload the document: it was not being processed.
    expect(api.callsTo('GET', DOC_PATH)).toHaveLength(1);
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

  describe('after the document was processed again', () => {
    // The scanned memo: the earlier run read the wrong digits, the new run reads what is stored now.
    const OLD_TEXT = 'Date: 14.08.2026 Cheque No.: 004512';
    const NEW_TEXT = 'Date: 4.08.2026 Cheque No.: 00452';
    type ServerState = 'ready' | 'queued' | 'reprocessed';

    /** A memo first processed as English; `state()` is what the server has at the moment of each request. */
    function setupReprocessing(state: () => ServerState): FetchMock {
      const before = marathiAsEnglish({
        filename: '03_cheque_return_memo_scanned.pdf',
        warnings: [],
        detected_language: null,
        processed_at: '2026-10-27T08:00:00Z',
        pages: [{ page_no: 1, label: 'Page 1', method: 'ocr', ocr_confidence: 91.9, char_count: 40 }],
      });
      const page = (text: string, chunkId: string) =>
        makePage(1, {
          label: 'Page 1',
          method: 'ocr',
          ocr_confidence: 91.9,
          text,
          chunks: [{ id: chunkId, chunk_index: 0, char_start: 0, char_end: text.length }],
        });
      return installFetchMock()
        .on('GET', '/api/meta', makeMeta())
        .on('GET', `/api/cases/${DOC_CASE_ID}`, makeCaseDetail({ my_role: 'editor', content_language: 'en' }))
        .on('GET', DOC_PATH, () => {
          const now = state();
          if (now === 'ready') return jsonResponse(before);
          if (now === 'queued') return jsonResponse({ ...before, status: 'uploaded', content_language: 'mr', pages: [] });
          return jsonResponse({ ...before, content_language: 'mr', processed_at: '2026-10-27T08:05:00Z' });
        })
        .on('GET', `${DOC_PATH}/pages/1`, () =>
          jsonResponse(state() === 'reprocessed' ? page(NEW_TEXT, 'new-chunk') : page(OLD_TEXT, 'old-chunk')),
        );
    }

    it('shows the new page text after "Process again" in this tab, not the cached text of the earlier run', async () => {
      let state: ServerState = 'ready';
      const api = setupReprocessing(() => state);
      api.on('PATCH', DOC_PATH, () => {
        state = 'queued';
        return jsonResponse({ ...marathiAsEnglish(), status: 'uploaded', content_language: 'mr' });
      });
      const { user, queryClient } = renderIndia();
      await waitFor(() => expect(pageText()).toHaveTextContent(OLD_TEXT));
      await user.click(screen.getByRole('button', { name: 'Change language…' }));
      const dialog = await screen.findByRole('dialog', { name: 'Change document language' });
      await user.selectOptions(within(dialog).getByRole('combobox', { name: 'New language' }), 'mr');
      await user.click(within(dialog).getByRole('button', { name: 'Process again' }));
      expect(await screen.findByTestId('document-processing')).toBeInTheDocument();

      // The worker stores the new pages; the next poll of the document finds it ready again.
      state = 'reprocessed';
      await act(() => queryClient.invalidateQueries({ queryKey: documentKeys.detail(DOCUMENT_ID), exact: true }));
      await waitFor(() => expect(pageText()).toHaveTextContent(NEW_TEXT));
      expect(pageText()).not.toHaveTextContent(OLD_TEXT);
      expect(pageText().querySelector('[data-chunk-id="new-chunk"]')).not.toBeNull();
      expect(pageText().querySelector('[data-chunk-id="old-chunk"]')).toBeNull();
      expect(within(screen.getByTestId('document-language-bar')).getByTestId('language-badge')).toHaveTextContent(
        'Marathi',
      );
    });

    it('shows the new page text when another tab or user had the document processed again', async () => {
      let state: ServerState = 'ready';
      setupReprocessing(() => state);
      const { queryClient } = renderIndia();
      await waitFor(() => expect(pageText()).toHaveTextContent(OLD_TEXT));
      // Processed again elsewhere; this tab refetches the document (as on focus) and finds it ready.
      state = 'reprocessed';
      await act(() => queryClient.invalidateQueries({ queryKey: documentKeys.detail(DOCUMENT_ID), exact: true }));
      await waitFor(() => expect(pageText()).toHaveTextContent(NEW_TEXT));
      expect(pageText().querySelector('[data-chunk-id="old-chunk"]')).toBeNull();
    });
  });

  it('keeps the dialog open with the busy message when a 409 shows the document is already being processed', async () => {
    // Another tab started processing the document in Hindi before this tab clicked "Process again".
    let processing = false;
    const ready = marathiAsEnglish({ warnings: [], detected_language: null });
    const api = setupIndia(ready);
    api.on('GET', DOC_PATH, () =>
      jsonResponse(processing ? { ...ready, status: 'uploaded', content_language: 'hi', pages: [] } : ready),
    );
    api.on('PATCH', DOC_PATH, () => {
      processing = true;
      return errorResponse(409, 'conflict');
    });
    const { user } = renderIndia();
    await user.click(await screen.findByRole('button', { name: 'Change language…' }));
    const dialog = await screen.findByRole('dialog', { name: 'Change document language' });
    await user.selectOptions(within(dialog).getByRole('combobox', { name: 'New language' }), 'mr');
    await user.click(within(dialog).getByRole('button', { name: 'Process again' }));

    // The 409 refreshed the document (now being processed, in Hindi) …
    expect(await screen.findByTestId('document-processing')).toBeInTheDocument();
    expect(within(screen.getByTestId('document-language-bar')).getByTestId('language-badge')).toHaveTextContent('Hindi');
    // … and the dialog stays to say why the choice was not applied, instead of vanishing with its button.
    expect(await screen.findByTestId('change-language-busy')).toHaveTextContent(
      'The document is being processed. Try again when it is ready.',
    );
    const open = screen.getByRole('dialog', { name: 'Change document language' });
    expect(screen.queryByRole('button', { name: 'Change language…' })).not.toBeInTheDocument();
    await user.click(within(open).getByRole('button', { name: 'Cancel' }));
    await waitFor(() => expect(screen.queryByRole('dialog')).not.toBeInTheDocument());
  });

  it('names the no_text and pdf_active_content warnings instead of a bare "Warning"', async () => {
    setupIndia(marathiAsEnglish({ content_language: 'mr', detected_language: null, warnings: ['no_text', 'pdf_active_content'] }));
    const { user } = renderIndia();
    const bar = await screen.findByTestId('document-language-bar');
    expect(await within(bar).findByText('No text found')).toBeInTheDocument();
    expect(within(bar).getByText('Active content in the PDF')).toBeInTheDocument();
    expect(within(bar).queryByText('Warning')).not.toBeInTheDocument();
    await user.hover(bar.querySelector('[data-warning="no_text"]')!);
    expect(
      await screen.findByText(
        'No text could be extracted from this document, so search and the AI features cannot use or cite it. Check the original file and the document language.',
      ),
    ).toBeInTheDocument();
  });

  it.each([
    ['mr', true, 'Uncertain recognition – check against the original document.'],
    ['hi', true, 'Uncertain recognition – check against the original document.'],
    ['en', false, 'Estimated accuracy of text recognition'],
  ] as const)(
    'rates a %s OCR page at 62 %% by the language threshold (uncertain: %s)',
    async (language, uncertain, tooltip) => {
      const info = { page_no: 1, label: 'Page 1', method: 'ocr' as const, ocr_confidence: 62.1, char_count: 90 };
      const api = setupIndia(
        marathiAsEnglish({
          content_language: language,
          detected_language: language,
          ocr_used: true,
          warnings: uncertain ? ['ocr_low_confidence'] : [],
          pages: [info],
        }),
      );
      api.on('GET', `${DOC_PATH}/pages/1`, makePage(1, { ...info, text: IN_SAMPLE_TEXT.en, chunks: [] }));
      const { user } = renderIndia();
      await waitFor(() => expect(pageText()).toHaveTextContent(IN_SAMPLE_TEXT.en));
      const badges = screen.getAllByTestId('ocr-confidence');
      expect(badges.length).toBeGreaterThan(0);
      for (const badge of badges) {
        expect(badge).toHaveTextContent('OCR 62%');
        expect(badge.getAttribute('data-low-confidence')).toBe(uncertain ? 'true' : null);
      }
      await user.hover(badges[badges.length - 1]!);
      expect(await screen.findByText(tooltip)).toBeInTheDocument();
    },
  );

  it('flows the line breaks of a PDF page by default, and shows the original lines when switched off', async () => {
    const text = 'Első sor, amely\nfolytatódik.\n\n2. pont\nfolytatása.';
    const split = text.indexOf('\n\n');
    const page = makePage(1, {
      text,
      chunks: [
        { id: 'ch-1a', chunk_index: 0, char_start: 0, char_end: split },
        { id: 'ch-1b', chunk_index: 1, char_start: split + 2, char_end: text.length },
      ],
    });
    setup().on('GET', `${DOC_PATH}/pages/1`, page);
    const { user, unmount } = render('?page=1&chunk=ch-1b');
    const flow = await screen.findByRole('switch', { name: 'Folyó szöveg' });
    expect(flow).toBeChecked();
    await waitFor(() => expect(pageText()).toHaveAttribute('data-flow-text', 'true'));
    const firstBlock = (): string | null | undefined => pageText().querySelector('[data-chunk-id="ch-1a"]')?.textContent;
    expect(firstBlock()).toContain('Első sor, amely folytatódik.');
    // The opened passage is still the one highlighted: the offsets are those of the stored text.
    const highlighted = pageText().querySelector('[data-highlighted="true"]');
    expect(highlighted).toHaveAttribute('data-chunk-id', 'ch-1b');
    expect(highlighted?.textContent).toContain('2. pont folytatása.');

    await user.click(flow);
    expect(flow).not.toBeChecked();
    expect(pageText()).not.toHaveAttribute('data-flow-text');
    expect(firstBlock()).toContain('Első sor, amely\nfolytatódik.');
    expect(window.localStorage.getItem(FLOW_TEXT_STORAGE_KEY)).toBe('0');
    unmount();

    // Remembered on this device.
    setup().on('GET', `${DOC_PATH}/pages/1`, page);
    render('?page=1');
    expect(await screen.findByRole('switch', { name: 'Folyó szöveg' })).not.toBeChecked();
  });

  it('works without browser storage, and offers no flow text for Word paragraphs', async () => {
    const getItem = vi.spyOn(Storage.prototype, 'getItem').mockImplementation(() => {
      throw new Error('blocked');
    });
    const setItem = vi.spyOn(Storage.prototype, 'setItem').mockImplementation(() => {
      throw new Error('blocked');
    });
    try {
      setup();
      const { user, unmount } = render();
      const flow = await screen.findByRole('switch', { name: 'Folyó szöveg' });
      expect(flow).toBeChecked();
      await user.click(flow);
      expect(flow).not.toBeChecked();
      unmount();
    } finally {
      getItem.mockRestore();
      setItem.mockRestore();
    }

    setupIndia(marathiAsEnglish({ warnings: [] }));
    renderIndia();
    await waitFor(() => expect(pageText()).toHaveTextContent(IN_SAMPLE_TEXT.mr));
    expect(screen.queryByRole('switch', { name: 'Flow text' })).not.toBeInTheDocument();
    expect(pageText()).not.toHaveAttribute('data-flow-text');
  });

  it('counts a Word file in paragraph blocks in the header, not pages', async () => {
    setupIndia(
      marathiAsEnglish({
        mime_type: 'application/vnd.openxmlformats-officedocument.wordprocessingml.document',
        page_count: 3,
        warnings: [],
      }),
    );
    renderIndia();
    expect(await screen.findByText(/Paragraph blocks: 3/)).toBeInTheDocument();
    expect(screen.queryByText(/Pages: 3/)).not.toBeInTheDocument();
  });

  it('does not show "Detected language" when it is the document language (a stale mismatch warning)', async () => {
    setupIndia(
      marathiAsEnglish({ status: 'uploaded', content_language: 'mr', detected_language: 'mr', pages: [] }),
    );
    renderIndia();
    expect(await screen.findByTestId('document-processing')).toBeInTheDocument();
    expect(screen.queryByTestId('detected-language')).not.toBeInTheDocument();
  });

  it('redirects links that name the wrong case to the document\'s real case', async () => {
    setup();
    render('?page=2', 'other-case');
    await waitFor(() =>
      expect(screen.getByTestId('location')).toHaveTextContent(`/cases/${DOC_CASE_ID}/documents/${DOCUMENT_ID}?page=2`),
    );
  });
});
