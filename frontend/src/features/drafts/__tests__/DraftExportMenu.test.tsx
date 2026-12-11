import { screen, waitFor, within } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';
import type { DraftContent } from '../../../api/drafts';
import { errorResponse, installFetchMock, type FetchMock } from '../../../test/fetchMock';
import { makeIndiaFirm, makeMe } from '../../../test/fixtures';
import { renderWithProviders } from '../../../test/utils';
import { DraftExportMenu } from '../DraftExportMenu';
import { filingCheck } from '../filingCheck';
import { DRAFT_ID, makeContent, makeParagraph, makeSection } from './draftFixtures';

const BASE = `/api/drafts/${DRAFT_ID}/versions/2`;
const DOCX_TYPE = 'application/vnd.openxmlformats-officedocument.wordprocessingml.document';

function fileResponse(name: string, type: string): Response {
  return new Response('file', {
    status: 200,
    headers: { 'Content-Type': type, 'Content-Disposition': `attachment; filename="${name}"` },
  });
}

/** Every export answers with a file named after the request (path and query). */
function mockExports(): FetchMock {
  return installFetchMock().on('GET', /\/export\.(docx|pdf)/, (request) => {
    const pdf = request.path.endsWith('.pdf');
    const filing = request.url.search === '?mode=filing';
    return fileResponse(`Notice_v2${filing ? '_filing' : ''}.${pdf ? 'pdf' : 'docx'}`, pdf ? 'application/pdf' : DOCX_TYPE);
  });
}

function captureDownloads(): string[] {
  const downloads: string[] = [];
  vi.spyOn(HTMLAnchorElement.prototype, 'click').mockImplementation(function (this: HTMLAnchorElement) {
    downloads.push(this.download);
  });
  return downloads;
}

/** Content with nothing to report: supported paragraphs, no missing information. */
function cleanContent(): DraftContent {
  const content = makeContent([
    makeSection({ key: 'cause_title', title: 'Cause title', kind: 'fixed', paragraphs: [makeParagraph({ sources: [], support: 'no_source' })] }),
    makeSection({ key: 'facts', title: 'Facts', paragraphs: [makeParagraph({ id: 'p-00000002' })] }),
  ]);
  return { ...content, missing_information: [] };
}

function renderMenu(props: { content?: DraftContent | null; pdfAvailable?: boolean; versionNo?: number | null } = {}) {
  return renderWithProviders(
    <DraftExportMenu
      draftId={DRAFT_ID}
      draftTitle="Notice"
      versionNo={props.versionNo === undefined ? 2 : props.versionNo}
      content={props.content === undefined ? makeContent() : props.content}
      pdfAvailable={props.pdfAvailable ?? true}
    />,
    { me: makeMe({ firm: makeIndiaFirm() }) },
  );
}

afterEach(() => {
  vi.restoreAllMocks();
});

describe('DraftExportMenu', () => {
  it('offers the review and the filing copy as Word and PDF', async () => {
    const api = mockExports();
    const downloads = captureDownloads();
    const { user } = renderMenu({ content: cleanContent() });

    await user.click(screen.getByRole('button', { name: 'Exportálás' }));
    const menu = await screen.findByRole('menu');
    expect(within(menu).getAllByRole('menuitem').map((item) => item.textContent)).toEqual([
      'Felülvizsgálati példány (Word)',
      'Felülvizsgálati példány (PDF)',
      'Benyújtási példány (Word)',
      'Benyújtási példány (PDF)',
    ]);
    expect(within(menu).getByText(/a benyújtási példány a bíróságnak szánt tiszta példány/)).toBeInTheDocument();

    await user.click(within(menu).getByRole('menuitem', { name: 'Felülvizsgálati példány (PDF)' }));
    await waitFor(() => expect(downloads).toEqual(['Notice_v2.pdf']));
    expect(api.callsTo('GET', `${BASE}/export.pdf`)[0]!.url.search).toBe('');

    await user.click(screen.getByRole('button', { name: 'Exportálás' }));
    await user.click(await screen.findByRole('menuitem', { name: 'Felülvizsgálati példány (Word)' }));
    await waitFor(() => expect(downloads).toEqual(['Notice_v2.pdf', 'Notice_v2.docx']));
    // the review copy in Word is the request the single Word button sends
    expect(api.callsTo('GET', `${BASE}/export.docx`)[0]!.url.search).toBe('');

    // nothing open: the filing copy downloads at once, without the check
    await user.click(screen.getByRole('button', { name: 'Exportálás' }));
    await user.click(await screen.findByRole('menuitem', { name: 'Benyújtási példány (PDF)' }));
    await waitFor(() => expect(downloads).toEqual(['Notice_v2.pdf', 'Notice_v2.docx', 'Notice_v2_filing.pdf']));
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument();
    expect(api.callsTo('GET', /\/export\.pdf\?mode=filing$/)).toHaveLength(1);
  });

  it('disables the PDF items, with a tooltip, where the server has no LibreOffice', async () => {
    const api = mockExports();
    const { user } = renderMenu({ content: cleanContent(), pdfAvailable: false });

    await user.click(screen.getByRole('button', { name: 'Exportálás' }));
    const reviewPdf = await screen.findByRole('menuitem', { name: 'Felülvizsgálati példány (PDF)' });
    const filingPdf = screen.getByRole('menuitem', { name: 'Benyújtási példány (PDF)' });
    for (const item of [reviewPdf, filingPdf]) {
      expect(item).toHaveAttribute('aria-disabled', 'true');
      expect(item).toHaveAttribute('data-disabled');
    }
    expect(screen.getByRole('menuitem', { name: 'Benyújtási példány (Word)' })).not.toHaveAttribute('aria-disabled');

    await user.hover(reviewPdf);
    expect(await screen.findByRole('tooltip')).toHaveTextContent(
      'A PDF-exportálás ezen a szerveren nem érhető el (nincs telepítve LibreOffice).',
    );
    await user.click(reviewPdf);
    await user.click(filingPdf);
    expect(api.calls).toHaveLength(0);
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument();
  });

  it('lists the missing information and the paragraphs to review before the filing copy', async () => {
    const api = mockExports();
    const downloads = captureDownloads();
    const { user } = renderMenu();

    await user.click(screen.getByRole('button', { name: 'Exportálás' }));
    await user.click(await screen.findByRole('menuitem', { name: 'Benyújtási példány (Word)' }));
    const dialog = await screen.findByRole('dialog', { name: 'A benyújtási példány letöltése előtt' });
    expect(within(within(dialog).getByTestId('filing-check-missing')).getAllByRole('listitem').map((item) => item.textContent)).toEqual([
      'a kijavítás határideje',
      'a közös bejárási jegyzőkönyv',
    ]);
    expect(within(within(dialog).getByTestId('filing-check-paragraphs')).getAllByRole('listitem').map((item) => item.textContent)).toEqual([
      'Tényállás: A vállalkozói díj 48 500 000 Ft.',
      'Tényállás: Az alperes a teljesítést nem vitatta.',
      'Tényállás: A kijavítás határideje [[HIÁNYZÓ: a kijavítás határideje]] volt.',
    ]);

    await user.click(within(dialog).getByRole('button', { name: 'Mégse' }));
    await waitFor(() => expect(screen.queryByRole('dialog')).not.toBeInTheDocument());
    expect(api.calls).toHaveLength(0);

    await user.click(screen.getByRole('button', { name: 'Exportálás' }));
    await user.click(await screen.findByRole('menuitem', { name: 'Benyújtási példány (Word)' }));
    const again = await screen.findByRole('dialog', { name: 'A benyújtási példány letöltése előtt' });
    await user.click(within(again).getByRole('button', { name: 'Letöltés mégis' }));
    await waitFor(() => expect(downloads).toEqual(['Notice_v2_filing.docx']));
    expect(api.callsTo('GET', /\/versions\/2\/export\.docx\?mode=filing$/)).toHaveLength(1);
  });

  it('waits for the displayed version before it offers the filing copy', async () => {
    const { user } = renderMenu({ content: null });
    await user.click(screen.getByRole('button', { name: 'Exportálás' }));
    expect(await screen.findByRole('menuitem', { name: 'Benyújtási példány (Word)' })).toBeDisabled();
    expect(screen.getByRole('menuitem', { name: 'Felülvizsgálati példány (Word)' })).toBeEnabled();
  });

  it('is disabled without a version', () => {
    renderMenu({ versionNo: null, content: null });
    expect(screen.getByRole('button', { name: 'Exportálás' })).toBeDisabled();
  });

  it('shows the translated error when the PDF cannot be created', async () => {
    installFetchMock().on('GET', `${BASE}/export.pdf`, () => errorResponse(503, 'pdf_failed'));
    const { user } = renderMenu({ content: cleanContent() });
    await user.click(screen.getByRole('button', { name: 'Exportálás' }));
    await user.click(await screen.findByRole('menuitem', { name: 'Felülvizsgálati példány (PDF)' }));
    expect(await screen.findByText('A PDF nem készült el. Próbálja újra, vagy exportálja Word-dokumentumként.')).toBeInTheDocument();
  });
});

describe('filingCheck', () => {
  it('cuts long paragraphs at a word and names untitled sections by their key', () => {
    const long = `${'word '.repeat(30)}end`;
    const content = makeContent([
      makeSection({ key: 'prayer', title: '  ', paragraphs: [makeParagraph({ text: long, needs_review: true })] }),
      makeSection({ key: 'fixed', kind: 'fixed', paragraphs: [makeParagraph({ sources: [], support: 'no_source' })] }),
    ]);
    const check = filingCheck({ ...content, missing_information: ['date of notice', ' '] });
    expect(check.missing).toEqual(['date of notice']);
    expect(check.paragraphs).toHaveLength(1); // fixed template text needs no source
    expect(check.paragraphs[0]!.section).toBe('prayer');
    expect(check.paragraphs[0]!.excerpt).toBe(`${'word '.repeat(19)}word…`);
    expect(filingCheck(null)).toEqual({ missing: [], paragraphs: [] });
  });
});
