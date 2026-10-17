import { act, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, describe, expect, it, vi } from 'vitest';
import type { CaseDocument } from '../../../api/documents';
import type { CaseRole } from '../../../api/types';
import { errorResponse, installFetchMock, jsonResponse, type FetchMock } from '../../../test/fetchMock';
import { makeMe, makeMeta } from '../../../test/fixtures';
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
    // Failed documents cannot be opened in the viewer.
    expect(within(failed).queryByRole('link')).not.toBeInTheDocument();
  });

  it('hides upload for viewers and delete for non-owners; owners can delete after confirming', async () => {
    const api = setup([makeDocument()]);
    api.on('DELETE', '/api/documents/d0c00000-0000-4000-8000-000000000001', () => new Response(null, { status: 204 }));
    const { user, unmount } = render('viewer');
    await screen.findAllByTestId('document-row');
    expect(document.querySelector('input[type="file"]')).toBeNull();
    expect(screen.queryByRole('button', { name: /törlése$/ })).not.toBeInTheDocument();
    unmount();

    render('owner');
    await user.click(await screen.findByRole('button', { name: '01_vallalkozasi_szerzodes.pdf törlése' }));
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
    ]);
    const items = await screen.findAllByTestId('upload-item');
    expect(items).toHaveLength(2);
    expect(within(items[0]!).getByRole('alert')).toHaveTextContent('Nem támogatott fájltípus.');
    expect(within(items[1]!).getByRole('alert')).toHaveTextContent('A fájl túl nagy.');
    expect(within(items[1]!).getByText('A megengedett legnagyobb fájlméret 25 MB.')).toBeInTheDocument();
    expect(Xhr.instances).toHaveLength(0);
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
    expect(api.callsTo('GET', `/api/cases/${DOC_CASE_ID}/search`)[0]?.url.search).toBe('?q=k%C3%B6tb%C3%A9r&limit=20');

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
    ).toHaveAttribute('href', `/cases/${DOC_CASE_ID}/documents/d0c00000-0000-4000-8000-000000000001?page=3&chunk=ch-77`);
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
