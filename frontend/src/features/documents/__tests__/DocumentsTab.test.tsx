import { act, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { setMe } from '../../../api/auth';
import type { CaseDocument } from '../../../api/documents';
import type { CaseRole } from '../../../api/types';
import { errorResponse, installFetchMock, jsonResponse, type FetchMock } from '../../../test/fetchMock';
import { IN_SAMPLE_TEXT, makeIndiaFirm, makeIndiaMe, makeMe, makeMeta } from '../../../test/fixtures';
import { renderWithProviders } from '../../../test/utils';
import { DocumentsTab } from '../DocumentsTab';
import { DOC_CASE_ID, makeDocument } from './documentFixtures';
import { installFakeXhr } from './fakeXhr';

const LIST_PATH = `/api/cases/${DOC_CASE_ID}/documents`;
const MB = 1024 * 1024;

function setup(documents: CaseDocument[] | (() => Response)): FetchMock {
  const api = installFetchMock()
    .on('GET', '/api/meta', makeMeta())
    .on('GET', LIST_PATH, typeof documents === 'function' ? documents : () => jsonResponse(documents));
  return api;
}

function render(role: CaseRole = 'editor') {
  return renderWithProviders(<DocumentsTab caseId={DOC_CASE_ID} myRole={role} />, { me: makeMe() });
}

/** An editor of an India-profile firm, English interface, in a case whose language is `caseLanguage`. */
function renderIndia(caseLanguage: string | null = 'en', firmOverrides: Parameters<typeof makeIndiaFirm>[0] = {}) {
  return renderWithProviders(<DocumentsTab caseId={DOC_CASE_ID} myRole="editor" caseLanguage={caseLanguage} />, {
    me: makeMe({ locale: 'en', firm: makeIndiaFirm(firmOverrides) }),
  });
}

function languageSelect(): HTMLSelectElement {
  return screen.getByRole('combobox', { name: /Document language/ });
}

function fileInput(): HTMLInputElement {
  const input = document.querySelector<HTMLInputElement>('input[type="file"]');
  if (!input) throw new Error('file input not found');
  return input;
}

function pdf(name = 'szerzodes.pdf', size?: number): File {
  const file = new File(['%PDF-1.7 minta'], name, { type: 'application/pdf' });
  if (size !== undefined) Object.defineProperty(file, 'size', { value: size });
  return file;
}

afterEach(() => {
  vi.useRealTimers();
});

describe('DocumentsTab – list', () => {
  it('shows documents with translated status, OCR marker, warnings and page counts', async () => {
    setup([
      makeDocument(),
      makeDocument({
        id: 'd2',
        filename: '03_vegszamla_szkennelt.pdf',
        ocr_used: true,
        page_count: 1,
        warnings: ['ocr_unavailable', 'duplicate_document', 'ocr_low_confidence', 'Bad.Code'],
      }),
      makeDocument({ id: 'd3', filename: 'titkositott.pdf', status: 'failed', error_code: 'pdf_encrypted', page_count: null }),
    ]);
    render();
    const rows = await screen.findAllByTestId('document-row');
    expect(rows).toHaveLength(3);
    expect(within(rows[0]!).getByText('Kész')).toBeInTheDocument();
    expect(within(rows[0]!).getByRole('link', { name: '01_vallalkozasi_szerzodes.pdf megnyitása' })).toHaveAttribute(
      'href',
      `/cases/${DOC_CASE_ID}/documents/d0c00000-0000-4000-8000-000000000001`,
    );
    const scanned = rows[1]!;
    expect(within(scanned).getByText('OCR')).toBeInTheDocument();
    expect(within(scanned).getByText('Szövegfelismerés nem érhető el')).toBeInTheDocument();
    expect(within(scanned).getByText('Lehetséges másolat')).toBeInTheDocument();
    expect(within(scanned).getByText('Bizonytalan szövegfelismerés')).toBeInTheDocument();
    // Codes that are not snake_case are never used as translation keys.
    expect(within(scanned).queryByText('Bad.Code')).not.toBeInTheDocument();
    const failed = rows[2]!;
    expect(within(failed).getByText('Hiba')).toBeInTheDocument();
    expect(within(failed).getByTestId('document-error')).toHaveTextContent('A PDF jelszóval védett vagy titkosított.');
    // A failed document opens in the viewer too: it shows the error and offers "Change language…"
    // (workflows 2.4: failed → uploaded when an editor changes the language).
    expect(within(failed).getByRole('link', { name: 'titkositott.pdf megnyitása' })).toHaveAttribute(
      'href',
      `/cases/${DOC_CASE_ID}/documents/d3`,
    );
  });

  it('links every document, also those still being uploaded or processed', async () => {
    setup([
      makeDocument({ id: 'd1', filename: 'kesz.pdf' }),
      makeDocument({ id: 'd2', filename: 'sorban.pdf', status: 'uploaded', page_count: null }),
      makeDocument({ id: 'd3', filename: 'hibas.docx', status: 'failed', error_code: 'docx_unreadable', page_count: null }),
    ]);
    render();
    const rows = await screen.findAllByTestId('document-row');
    expect(within(rows[0]!).getAllByRole('link')).toHaveLength(1);
    // The viewer shows "being processed" and refreshes itself when the document is ready.
    expect(within(rows[1]!).getByRole('link', { name: 'sorban.pdf megnyitása' })).toHaveAttribute(
      'href',
      `/cases/${DOC_CASE_ID}/documents/d2`,
    );
    expect(within(rows[2]!).getByRole('link', { name: 'hibas.docx megnyitása' })).toHaveAttribute(
      'href',
      `/cases/${DOC_CASE_ID}/documents/d3`,
    );
  });

  it('lets a long file name wrap only after "_", "-" or "." (OB-2)', async () => {
    const name = '02_atadas_atveteli_jegyzokonyv.docx';
    setup([makeDocument({ id: 'd1', filename: name }), makeDocument({ id: 'd2', filename: 'Vertragsunterlagen' })]);
    render();
    const rows = await screen.findAllByTestId('document-row');
    const link = within(rows[0]!).getByRole('link', { name: `${name} megnyitása` });
    expect(link.textContent).toBe(name);
    const before = [...link.querySelectorAll('wbr')].map((wbr) => wbr.previousSibling?.textContent);
    // The extension stays with the last word: "jegyzokonyv.docx", never "docx" or "x" on a line of its own.
    expect(before).toEqual(['02_', 'atadas_', 'atveteli_']);
    expect(link.style.overflowWrap).toBe('break-word');
    // A name without separators gets no break of its own; `break-word` keeps it inside its cell.
    const plain = within(rows[1]!).getByRole('link', { name: 'Vertragsunterlagen megnyitása' });
    expect(plain.querySelectorAll('wbr')).toHaveLength(0);
    expect(plain.style.overflowWrap).toBe('break-word');
  });

  it('counts a Word file in paragraph blocks, not pages', async () => {
    setup([
      makeDocument({ id: 'd1', filename: 'szerzodes.pdf', page_count: 4 }),
      makeDocument({
        id: 'd2',
        filename: '04_levelezes.docx',
        mime_type: 'application/vnd.openxmlformats-officedocument.wordprocessingml.document',
        page_count: 5,
      }),
    ]);
    render();
    const rows = await screen.findAllByTestId('document-row');
    expect(within(rows[0]!).queryByTestId('block-count')).not.toBeInTheDocument();
    expect(within(rows[0]!).getByText('4')).toBeInTheDocument();
    expect(within(rows[1]!).getByTestId('block-count')).toHaveTextContent('Blokkok: 5');
  });

  it('hides upload for viewers and delete for non-owners; owners can delete after confirming', async () => {
    const api = setup([makeDocument()]);
    api.on('DELETE', '/api/documents/d0c00000-0000-4000-8000-000000000001', () => new Response(null, { status: 204 }));
    const { user, unmount } = render('viewer');
    await screen.findAllByTestId('document-row');
    expect(document.querySelector('input[type="file"]')).toBeNull();
    expect(screen.queryByRole('button', { name: /^Törlés: / })).not.toBeInTheDocument();
    unmount();

    render('owner');
    const remove = await screen.findByRole('button', { name: 'Törlés: 01_vallalkozasi_szerzodes.pdf' });
    // WCAG 2.5.3 "label in name": the name starts with the word the button shows, not another form of it (OB-19).
    expect(remove).toHaveTextContent(/^Törlés$/);
    await user.click(remove);
    await user.click(screen.getByRole('button', { name: 'Törlés' }));
    await waitFor(() => expect(api.callsTo('DELETE', /\/api\/documents\//)).toHaveLength(1));
  });

  it('polls while a document is processing and stops once it is ready', async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    let call = 0;
    const api = setup(() => {
      call += 1;
      return jsonResponse([makeDocument({ status: call === 1 ? 'processing' : 'ready', page_count: call === 1 ? null : 4 })]);
    });
    render();
    expect(await screen.findByText('Feldolgozás alatt')).toBeInTheDocument();
    expect(screen.getByTestId('documents-polling')).toBeInTheDocument();

    await act(async () => {
      await vi.advanceTimersByTimeAsync(2_100);
    });
    expect(await screen.findByText('Kész')).toBeInTheDocument();
    expect(api.callsTo('GET', LIST_PATH)).toHaveLength(2);
    expect(screen.queryByTestId('documents-polling')).not.toBeInTheDocument();

    await act(async () => {
      await vi.advanceTimersByTimeAsync(10_000);
    });
    expect(api.callsTo('GET', LIST_PATH)).toHaveLength(2);
  });
});

describe('DocumentsTab – upload', () => {
  it('uploads with the CSRF header, shows progress and refreshes the list', async () => {
    document.cookie = 'vd_csrf=csrf-token-123; path=/';
    let uploaded = false;
    const api = setup(() => jsonResponse(uploaded ? [makeDocument({ status: 'processing' })] : []));
    const Xhr = installFakeXhr();
    const { user } = render();
    expect(await screen.findByText('Ehhez az ügyhöz még nem töltöttek fel dokumentumot.')).toBeInTheDocument();

    await user.upload(fileInput(), pdf());
    await waitFor(() => expect(Xhr.instances).toHaveLength(1));
    const xhr = Xhr.instances[0]!;
    expect(xhr.method).toBe('POST');
    expect(xhr.url).toBe(LIST_PATH);
    expect(xhr.requestHeaders['x-csrf-token']).toBe('csrf-token-123');
    expect(xhr.requestHeaders['accept']).toBe('application/json');
    expect(xhr.withCredentials).toBe(true);
    expect(xhr.body).toBeInstanceOf(FormData);
    expect(((xhr.body as FormData).get('file') as File).name).toBe('szerzodes.pdf');

    act(() => xhr.progress(50, 100));
    expect(await screen.findByText('Feltöltés… 50%')).toBeInTheDocument();

    uploaded = true;
    act(() => xhr.respond(201, makeDocument({ status: 'processing' })));
    expect(await screen.findByText('Feltöltve, a feldolgozás elindult')).toBeInTheDocument();
    expect(await screen.findByText('Feldolgozás alatt')).toBeInTheDocument();
    expect(api.callsTo('GET', LIST_PATH).length).toBeGreaterThanOrEqual(2);
  });

  it.each([
    [413, 'file_too_large', 'A fájl túl nagy.'],
    [415, 'unsupported_file_type', 'Nem támogatott fájltípus. Csak PDF és DOCX fájl tölthető fel.'],
    [422, 'pdf_encrypted', 'A PDF jelszóval védett vagy titkosított. Töltse fel a védelem nélküli változatot.'],
  ])('translates a server rejection (%s %s)', async (status, code, message) => {
    setup([]);
    const Xhr = installFakeXhr();
    Xhr.onSend = (xhr) => setTimeout(() => xhr.respondError(status, code, 'req-42'), 0);
    const { user } = render();
    await screen.findByText('Ehhez az ügyhöz még nem töltöttek fel dokumentumot.');
    await user.upload(fileInput(), pdf('atnevezett.pdf'));
    const item = await screen.findByTestId('upload-item');
    await waitFor(() => expect(item).toHaveAttribute('data-status', 'error'));
    expect(within(item).getByRole('alert')).toHaveTextContent(message);
    expect(within(item).getByText('Hivatkozási azonosító: req-42')).toBeInTheDocument();
  });

  it('rejects unsupported and oversized files client-side without calling the server', async () => {
    setup([]);
    const Xhr = installFakeXhr();
    render();
    await screen.findByText('Ehhez az ügyhöz még nem töltöttek fel dokumentumot.');
    const user = userEvent.setup({ applyAccept: false });
    await user.upload(fileInput(), [
      new File(['MZ'], 'program.exe', { type: 'application/x-msdownload' }),
      pdf('nagy.pdf', 30 * MB),
      pdf('ures.pdf', 0),
    ]);
    const items = await screen.findAllByTestId('upload-item');
    expect(items).toHaveLength(3);
    expect(within(items[0]!).getByRole('alert')).toHaveTextContent('Nem támogatott fájltípus.');
    expect(within(items[1]!).getByRole('alert')).toHaveTextContent('A fájl túl nagy.');
    expect(within(items[1]!).getByText('A megengedett legnagyobb fájlméret 25 MB.')).toBeInTheDocument();
    // An empty .pdf is not an unsupported file type: it is empty.
    expect(within(items[2]!).getByRole('alert')).toHaveTextContent('A fájl üres.');
    expect(within(items[2]!).getByRole('alert')).not.toHaveTextContent('Nem támogatott');
    expect(Xhr.instances).toHaveLength(0);
  });

  it('calls a file the server found empty empty, not unsupported', async () => {
    setup([]);
    const Xhr = installFakeXhr();
    Xhr.onSend = (xhr) =>
      setTimeout(
        () =>
          xhr.respond(
            415,
            {
              error: {
                code: 'unsupported_file_type',
                message: 'x',
                details: { reason: 'empty_file' },
              },
              request_id: 'req-7',
            },
            { 'X-Request-ID': 'req-7' },
          ),
        0,
      );
    const { user } = render();
    await screen.findByText('Ehhez az ügyhöz még nem töltöttek fel dokumentumot.');
    await user.upload(fileInput(), pdf('ures_a_szerveren.pdf'));
    const item = await screen.findByTestId('upload-item');
    await waitFor(() => expect(item).toHaveAttribute('data-status', 'error'));
    expect(within(item).getByRole('alert')).toHaveTextContent('A fájl üres.');
  });

  it('never uploads a queued file as another account: after a switch the rest stop, with one notice', async () => {
    const shown = makeMe();
    const other = makeIndiaMe();
    setup([]).on('GET', '/api/auth/me', other).on('GET', '/api/auth/accounts', { accounts: [], max_accounts: 3 });
    const Xhr = installFakeXhr();
    const { user, queryClient } = render();
    await screen.findByText('Ehhez az ügyhöz még nem töltöttek fel dokumentumot.');
    await user.upload(fileInput(), [pdf('elso.pdf'), pdf('masodik.pdf'), pdf('harmadik.pdf')]);
    await waitFor(() => expect(Xhr.instances).toHaveLength(1));
    expect(Xhr.instances[0]!.requestHeaders['x-verdictum-user']).toBe(shown.id);

    // While the first file is on its way, the browser switches to the other account (here or in another tab). The
    // server now holds the other account's cookie: it refuses a request named for another user, and would accept
    // one that names nobody as the other account.
    act(() => setMe(queryClient, other));
    Xhr.onSend = (xhr) =>
      setTimeout(() => {
        const named = xhr.requestHeaders['x-verdictum-user'];
        if (named !== undefined && named !== other.id) xhr.respondError(409, 'account_changed', 'req-stale');
        else xhr.respond(201, makeDocument({ id: `as-other-${Xhr.instances.length}` }));
      }, 0);
    act(() => Xhr.instances[0]!.respond(201, makeDocument({ status: 'processing' })));

    expect(
      await screen.findByText(
        'A feltöltés leállt, mert ez a böngésző másik fiókra váltott. Fel nem töltött fájlok: 2.',
      ),
    ).toBeInTheDocument();
    expect(Xhr.instances).toHaveLength(2);
    expect(Xhr.instances[1]!.requestHeaders['x-verdictum-user']).toBe(shown.id);
    const items = screen.getAllByTestId('upload-item');
    expect(items.map((item) => item.getAttribute('data-status'))).toEqual(['done', 'error', 'error']);
    for (const item of items.slice(1)) {
      expect(within(item).getByRole('alert')).toHaveTextContent('Ez a böngésző időközben másik fiókra váltott.');
    }
    await new Promise((resolve) => setTimeout(resolve, 30));
    expect(Xhr.instances).toHaveLength(2);
  });

  it('lets the user cancel an upload in progress', async () => {
    setup([]);
    const Xhr = installFakeXhr();
    const { user } = render();
    await screen.findByText('Ehhez az ügyhöz még nem töltöttek fel dokumentumot.');
    await user.upload(fileInput(), pdf());
    await waitFor(() => expect(Xhr.instances).toHaveLength(1));
    await user.click(screen.getByRole('button', { name: 'szerzodes.pdf feltöltésének megszakítása' }));
    expect(Xhr.instances[0]!.aborted).toBe(true);
    expect(await screen.findByText('A feltöltés megszakítva.')).toBeInTheDocument();
  });
});

describe('DocumentsTab – document language', () => {
  it('shows the language of each document and the three language warnings', async () => {
    setup([
      makeDocument({ id: 'd1', filename: '01_legal_notice_s138_en.pdf', content_language: 'en', detected_language: 'en' }),
      makeDocument({
        id: 'd3',
        filename: '03_cheque_return_memo_scanned.pdf',
        content_language: 'mr',
        detected_language: 'mr',
        ocr_used: true,
        warnings: ['ocr_language_unavailable'],
      }),
      makeDocument({
        id: 'd4',
        filename: '04_reply_notice_mr.docx',
        content_language: 'en',
        detected_language: 'mr',
        warnings: ['language_mismatch', 'text_layer_suspect'],
      }),
    ]);
    renderIndia();
    const rows = await screen.findAllByTestId('document-row');
    expect(screen.getByRole('columnheader', { name: 'Language' })).toBeInTheDocument();
    expect(within(rows[0]!).getByTestId('language-badge')).toHaveTextContent('English');
    expect(within(rows[1]!).getByTestId('language-badge')).toHaveTextContent('Marathi');
    expect(within(rows[1]!).getByText('OCR language not available')).toBeInTheDocument();
    expect(within(rows[2]!).getByTestId('language-badge')).toHaveAttribute('data-language', 'en');
    expect(within(rows[2]!).getByText('Language may be wrong')).toBeInTheDocument();
    expect(within(rows[2]!).getByText('Text layer may be unreadable')).toBeInTheDocument();
  });

  it('labels Hungarian and English documents in a Hungarian firm', async () => {
    setup([makeDocument(), makeDocument({ id: 'd2', filename: 'contract_en.pdf', content_language: 'en' })]);
    render();
    const rows = await screen.findAllByTestId('document-row');
    expect(within(rows[0]!).getByTestId('language-badge')).toHaveTextContent('Magyar');
    expect(within(rows[1]!).getByTestId('language-badge')).toHaveTextContent('Angol');
  });

  it('offers the document languages of the firm, preselects the case language and sends it with the file', async () => {
    setup([]);
    const Xhr = installFakeXhr();
    const { user } = renderIndia('mr');
    await screen.findByText('No documents have been uploaded to this case yet.');
    const select = languageSelect();
    expect([...select.options].map((option) => [option.value, option.textContent])).toEqual([
      ['en', 'English'],
      ['hi', 'Hindi'],
      ['mr', 'Marathi'],
    ]);
    expect(select).toHaveValue('mr');
    expect(screen.getByText('Used for OCR, search and page labels.')).toBeInTheDocument();

    await user.upload(fileInput(), new File(['PK'], '04_reply_notice_mr.docx'));
    await waitFor(() => expect(Xhr.instances).toHaveLength(1));
    expect((Xhr.instances[0]!.body as FormData).get('language')).toBe('mr');

    // A later choice applies to files added afterwards only.
    await user.selectOptions(select, 'hi');
    await user.upload(fileInput(), new File(['PK'], '02_delivery_receipt_hi.docx'));
    act(() => Xhr.instances[0]!.respond(201, makeDocument({ status: 'processing', content_language: 'mr' })));
    await waitFor(() => expect(Xhr.instances).toHaveLength(2));
    expect((Xhr.instances[1]!.body as FormData).get('language')).toBe('hi');
  });

  it('uploads Hungarian by default in a Hungarian firm and offers English', async () => {
    setup([]);
    const Xhr = installFakeXhr();
    const { user } = render();
    await screen.findByText('Ehhez az ügyhöz még nem töltöttek fel dokumentumot.');
    const select = screen.getByTestId('upload-language') as HTMLSelectElement;
    expect([...select.options].map((option) => option.value)).toEqual(['hu', 'en']);
    expect(select).toHaveValue('hu');
    // No Devanagari hints for Latin-script languages.
    expect(screen.queryByTestId('upload-language-hint')).not.toBeInTheDocument();
    await user.upload(fileInput(), pdf());
    await waitFor(() => expect(Xhr.instances).toHaveLength(1));
    expect((Xhr.instances[0]!.body as FormData).get('language')).toBe('hu');
  });

  it('hints when scans in the language cannot be read and whether AI vision re-reads them', async () => {
    const api = setup([]);
    api.on('GET', '/api/meta', makeMeta({ ocr_content_languages: ['en', 'hi'], ocr_vision_fallback: true }));
    const { user } = renderIndia('en', { ocr_vision_fallback: true });
    await screen.findByText('No documents have been uploaded to this case yet.');
    expect(screen.queryByTestId('upload-language-hint')).not.toBeInTheDocument();

    await user.selectOptions(languageSelect(), 'mr');
    const hints = await screen.findAllByTestId('upload-language-hint');
    expect(hints.map((hint) => hint.getAttribute('data-hint'))).toEqual(['ocr_unavailable', 'vision_hint']);
    expect(hints[0]).toHaveTextContent(
      'Scanned pages in Marathi cannot be read in this deployment (no OCR language pack). Text-layer PDFs and Word files are fine.',
    );
    expect(hints[1]).toHaveTextContent('Scanned pages that OCR reads with low confidence are re-read by AI vision');

    await user.selectOptions(languageSelect(), 'hi');
    await waitFor(() =>
      expect(screen.getAllByTestId('upload-language-hint').map((hint) => hint.getAttribute('data-hint'))).toEqual([
        'vision_hint',
      ]),
    );
  });

  it('says that AI re-reading is off when the firm switched it off (the India default)', async () => {
    const api = setup([]);
    api.on('GET', '/api/meta', makeMeta({ ocr_vision_fallback: true }));
    renderIndia('hi');
    const hint = await screen.findByTestId('upload-language-hint');
    expect(hint).toHaveAttribute('data-hint', 'vision_off_hint');
    expect(hint).toHaveTextContent('AI re-reading of low-confidence scans is switched off here');
  });
});

describe('DocumentsTab – search', () => {
  it('renders snippet highlights as text-only <mark> slices and links to the viewer page', async () => {
    const snippet = 'Lásd: <img src=x onerror="alert(1)"> a késedelmi kötbér <b>összege</b> napi 242 500 Ft.';
    const start = snippet.indexOf('késedelmi kötbér');
    const imgStart = snippet.indexOf('<img');
    const api = setup([makeDocument()]);
    api.on('GET', `/api/cases/${DOC_CASE_ID}/search`, () =>
      jsonResponse({
        items: [
          {
            chunk_id: 'ch-77',
            document_id: 'd0c00000-0000-4000-8000-000000000001',
            filename: '01_vallalkozasi_szerzodes.pdf',
            page_no: 3,
            label: '3. oldal',
            snippet,
            highlights: [
              [start, start + 'késedelmi kötbér'.length],
              [imgStart, imgStart + 4],
            ],
            score: 0.9,
          },
        ],
      }),
    );
    const { user } = render('viewer');
    const input = await screen.findByRole('textbox', { name: 'Keresett kifejezés' });

    await user.click(input);
    await user.paste('k');
    await user.click(screen.getByRole('button', { name: 'Keresés' }));
    expect(screen.getByText('Legalább 2 karaktert adjon meg.')).toBeInTheDocument();
    expect(api.callsTo('GET', `/api/cases/${DOC_CASE_ID}/search`)).toHaveLength(0);

    await user.click(input);
    await user.paste('ötbér');
    await user.click(screen.getByRole('button', { name: 'Keresés' }));
    const result = await screen.findByTestId('search-result');
    expect(api.callsTo('GET', `/api/cases/${DOC_CASE_ID}/search`)[0]?.url.search).toBe('?q=k%C3%B6tb%C3%A9r&limit=21');

    const snippetElement = within(result).getByTestId('search-snippet');
    expect(snippetElement.textContent).toBe(snippet);
    expect(snippetElement.querySelector('img')).toBeNull();
    expect(snippetElement.querySelector('b')).toBeNull();
    const marks = snippetElement.querySelectorAll('mark');
    expect(marks).toHaveLength(2);
    expect(marks[0]).toHaveTextContent('<img');
    expect(marks[1]).toHaveTextContent('késedelmi kötbér');
    expect(
      within(result).getByRole('link', { name: 'Megnyitás a dokumentumban: 01_vallalkozasi_szerzodes.pdf, 3. oldal' }),
    ).toHaveAttribute(
      'href',
      `/cases/${DOC_CASE_ID}/documents/d0c00000-0000-4000-8000-000000000001?page=3&chunk=ch-77&from=search&q=k%C3%B6tb%C3%A9r`,
    );
    // A hit without a language (older server) gets no `lang` attribute.
    expect(snippetElement).not.toHaveAttribute('lang');
  });

  it('finds Devanagari passages and marks each snippet with its content language', async () => {
    const api = setup([makeDocument({ content_language: 'mr' })]);
    const marathi = IN_SAMPLE_TEXT.mr;
    const start = marathi.indexOf('धनादेश');
    api.on('GET', `/api/cases/${DOC_CASE_ID}/search`, () =>
      jsonResponse({
        items: [
          {
            chunk_id: 'ch-mr',
            document_id: 'doc-04',
            filename: '04_reply_notice_mr.docx',
            page_no: 1,
            label: '¶ 5–7',
            snippet: marathi,
            highlights: [[start, start + 'धनादेश'.length]],
            score: 0.8,
            language: 'mr',
          },
          {
            chunk_id: 'ch-hi',
            document_id: 'doc-02',
            filename: '02_delivery_receipt_hi.docx',
            page_no: 1,
            label: 'पृष्ठ 1',
            snippet: IN_SAMPLE_TEXT.hi,
            highlights: [],
            score: 0.4,
            language: 'hi',
          },
        ],
      }),
    );
    const { user } = renderIndia('en');
    const input = await screen.findByRole('textbox', { name: 'Search term' });
    expect(input).toHaveAttribute('placeholder', 'e.g. dishonour, धनादेश, 004512');
    await user.click(input);
    await user.paste('धनादेश');
    await user.click(screen.getByRole('button', { name: 'Search' }));
    const results = await screen.findAllByTestId('search-result');
    expect(new URLSearchParams(api.callsTo('GET', `/api/cases/${DOC_CASE_ID}/search`)[0]?.url.search).get('q')).toBe(
      'धनादेश',
    );
    const marathiSnippet = within(results[0]!).getByTestId('search-snippet');
    expect(marathiSnippet).toHaveAttribute('lang', 'mr');
    expect(marathiSnippet.textContent).toBe(marathi);
    expect(marathiSnippet.querySelector('mark')).toHaveTextContent('धनादेश');
    expect(within(results[1]!).getByTestId('search-snippet')).toHaveAttribute('lang', 'hi');
    // The stored Hindi page label in the English interface.
    expect(within(results[1]!).getByText('Page 1')).toBeInTheDocument();
  });

  it('keeps the Hungarian example placeholder in a Hungarian firm', async () => {
    setup([makeDocument()]);
    render();
    const input = await screen.findByRole('textbox', { name: 'Keresett kifejezés' });
    expect(input.getAttribute('placeholder')).toBeTruthy();
    expect(input.getAttribute('placeholder')).not.toMatch(/धनादेश/);
  });

  it('shows a friendly message when nothing matches and translates search errors', async () => {
    const api = setup([makeDocument()]);
    api.once('GET', `/api/cases/${DOC_CASE_ID}/search`, { items: [] });
    const { user } = render();
    const input = await screen.findByRole('textbox', { name: 'Keresett kifejezés' });
    await user.click(input);
    await user.paste('nincs ilyen');
    await user.click(screen.getByRole('button', { name: 'Keresés' }));
    expect(await screen.findByText('Nincs találat erre: „nincs ilyen”.')).toBeInTheDocument();

    api.on('GET', `/api/cases/${DOC_CASE_ID}/search`, () => errorResponse(429, 'rate_limited'));
    await user.clear(input);
    await user.click(input);
    await user.paste('másik');
    await user.click(screen.getByRole('button', { name: 'Keresés' }));
    expect(await screen.findByText(/Túl sok kérés rövid időn belül/)).toBeInTheDocument();
  });
});

function hit(index: number) {
  return {
    chunk_id: `ch-${index}`,
    document_id: 'd0c00000-0000-4000-8000-000000000001',
    filename: '01_vallalkozasi_szerzodes.pdf',
    page_no: 1,
    label: '1. oldal',
    snippet: `${index}. kötbér`,
    highlights: [[String(index).length + 2, String(index).length + 8]],
    score: 1 - index / 100,
    language: 'hu',
  };
}

async function searchFor(user: ReturnType<typeof render>['user'], text: string): Promise<HTMLElement> {
  const input = await screen.findByRole('textbox', { name: 'Keresett kifejezés' });
  await user.clear(input);
  await user.click(input);
  await user.paste(text);
  await user.click(screen.getByRole('button', { name: 'Keresés' }));
  return input;
}

describe('DocumentsTab – search results and state', () => {
  it('says that only the first 20 results are shown when more passages match', async () => {
    const api = setup([makeDocument()]);
    api.on('GET', `/api/cases/${DOC_CASE_ID}/search`, () =>
      jsonResponse({
        items: Array.from({ length: 21 }, (_, index) => hit(index + 1)),
        ignored_words: [],
      }),
    );
    const { user } = render();
    await searchFor(user, 'vállalkozó');
    expect(await screen.findByText('Az első 20 találat. További szavakkal szűkítheti a keresést.')).toBeInTheDocument();
    expect(screen.getAllByTestId('search-result')).toHaveLength(20);
    expect(screen.queryByText('Találatok: 20')).not.toBeInTheDocument();
  });

  it('gives the plain count when every match is shown', async () => {
    const api = setup([makeDocument()]);
    api.on('GET', `/api/cases/${DOC_CASE_ID}/search`, () =>
      jsonResponse({
        items: Array.from({ length: 20 }, (_, index) => hit(index + 1)),
        ignored_words: [],
      }),
    );
    const { user } = render();
    await searchFor(user, 'vállalkozó');
    expect(await screen.findByText('Találatok: 20')).toBeInTheDocument();
    expect(screen.getAllByTestId('search-result')).toHaveLength(20);
  });

  it('explains that a too common word is not searched instead of only saying there are no results', async () => {
    const api = setup([makeDocument()]);
    api.on('GET', `/api/cases/${DOC_CASE_ID}/search`, () => jsonResponse({ items: [], ignored_words: ['mint'] }));
    const { user } = render();
    await searchFor(user, 'mint');
    expect(await screen.findByText('Nincs találat erre: „mint”.')).toBeInTheDocument();
    expect(screen.getByTestId('search-common-words')).toHaveTextContent(
      'Önmagában nem kereshető, mert túl gyakori: mint. Adjon meg egy konkrétabb szót.',
    );
  });

  it('shows a quoted phrase in the no-result message without doubled quotes', async () => {
    const api = setup([makeDocument()]);
    api.on('GET', `/api/cases/${DOC_CASE_ID}/search`, () => jsonResponse({ items: [], ignored_words: [] }));
    const { user } = render();
    await searchFor(user, '"műszaki átadás"');
    expect(await screen.findByText('Nincs találat erre: „műszaki átadás”.')).toBeInTheDocument();
    expect(new URLSearchParams(api.callsTo('GET', `/api/cases/${DOC_CASE_ID}/search`)[0]?.url.search).get('q')).toBe(
      '"műszaki átadás"',
    );
    expect(screen.queryByTestId('search-common-words')).not.toBeInTheDocument();
  });

  it('clears the previous results when a too short query is rejected', async () => {
    const api = setup([makeDocument()]);
    api.on('GET', `/api/cases/${DOC_CASE_ID}/search`, () => jsonResponse({ items: [hit(1)], ignored_words: [] }));
    const { user } = render();
    await searchFor(user, 'kötbér');
    expect(await screen.findByText('Találatok: 1')).toBeInTheDocument();
    await searchFor(user, 'a');
    expect(screen.getByText('Legalább 2 karaktert adjon meg.')).toBeInTheDocument();
    expect(screen.queryByTestId('search-result')).not.toBeInTheDocument();
    expect(screen.queryByTestId('search-summary')).not.toBeInTheDocument();
    expect(api.callsTo('GET', `/api/cases/${DOC_CASE_ID}/search`)).toHaveLength(1);
  });

  it('keeps the query and its results after opening a hit and coming back', async () => {
    const api = setup([makeDocument()]);
    api.on('GET', `/api/cases/${DOC_CASE_ID}/search`, () => jsonResponse({ items: [hit(1)], ignored_words: [] }));
    const { user, router } = renderWithProviders(<DocumentsTab caseId={DOC_CASE_ID} myRole="editor" />, {
      me: makeMe(),
      path: '/cases/:caseId/documents',
      route: `/cases/${DOC_CASE_ID}/documents`,
      routes: [
        { path: '/cases/:caseId/documents/:documentId', element: <div>VIEWER</div> },
      ],
    });
    await searchFor(user, 'kötbér');
    await user.click(await screen.findByRole('link', { name: /^Megnyitás a dokumentumban/ }));
    expect(await screen.findByText('VIEWER')).toBeInTheDocument();
    await act(async () => {
      await router.navigate(-1); // browser Back; "Back to documents" and the case tabs remount the tab alike
    });
    expect(await screen.findByRole('textbox', { name: 'Keresett kifejezés' })).toHaveValue('kötbér');
    expect(await screen.findByTestId('search-result')).toBeInTheDocument();
    expect(screen.getByText('Találatok: 1')).toBeInTheDocument();
    expect(api.callsTo('GET', `/api/cases/${DOC_CASE_ID}/search`)).toHaveLength(1); // from the cache

    // Clearing forgets it.
    await user.click(screen.getAllByRole('button', { name: 'Keresés törlése' })[0]!);
    await act(async () => {
      await router.navigate(`/cases/${DOC_CASE_ID}/documents/x`);
    });
    await act(async () => {
      await router.navigate(-1);
    });
    expect(await screen.findByRole('textbox', { name: 'Keresett kifejezés' })).toHaveValue('');
    expect(screen.queryByTestId('search-result')).not.toBeInTheDocument();
  });

  it('suggests how to search, not English terms, in a Hungarian firm with the English interface', async () => {
    setup([makeDocument()]);
    renderWithProviders(<DocumentsTab caseId={DOC_CASE_ID} myRole="editor" />, {
      me: makeMe({ locale: 'en' }),
    });
    const input = await screen.findByRole('textbox', { name: 'Search term' });
    expect(input).toHaveAttribute('placeholder', 'Words as written in the documents, a name or a number');
  });
});
