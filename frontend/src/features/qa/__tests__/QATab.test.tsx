import { screen, waitFor, within } from '@testing-library/react';
import { describe, expect, it, vi } from 'vitest';
import type { QAExchange } from '../../../api/qa';
import type { CaseRole } from '../../../api/types';
import { errorResponse, installFetchMock, jsonResponse } from '../../../test/fetchMock';
import { makeChunk, makeFirm, makeIndiaFirm, makeMe } from '../../../test/fixtures';
import { renderWithProviders } from '../../../test/utils';
import { makeDocument } from '../../documents/__tests__/documentFixtures';
import { QATab } from '../QATab';
import { CASE_ID, feeExchange, handoverCitation, handoverExchange, LAWYER } from './fixtures';

const QA_PATH = `/api/cases/${CASE_ID}/qa`;

function renderTab(role: CaseRole | null = 'editor') {
  return renderWithProviders(<QATab caseId={CASE_ID} myRole={role} />, {
    me: makeMe(),
    route: `/cases/${CASE_ID}/qa`,
    path: '/cases/:caseId/:tab?',
  });
}

/** Fills a textarea quickly (typing long text key by key is slow under CI load). */
async function fill(user: ReturnType<typeof renderTab>['user'], element: HTMLElement, text: string) {
  await user.click(element);
  await user.paste(text);
}

function exchangeByQuestion(question: string): HTMLElement {
  const exchange = screen
    .getAllByTestId('qa-exchange')
    .find((element) => within(element).queryByTestId('qa-question')?.textContent?.includes(question));
  if (!exchange) throw new Error(`Exchange not found: ${question}`);
  return exchange;
}

describe('QATab – empty state and permissions', () => {
  it('shows Hungarian example questions; clicking one fills in the question box (editor)', async () => {
    installFetchMock().on('GET', QA_PATH, []);
    const { user } = renderTab();
    expect(await screen.findByText('Még nem tettek fel kérdést ebben az ügyben')).toBeInTheDocument();
    expect(screen.getByTestId('ai-disclaimer')).toHaveTextContent(
      'Az MI által generált tartalom ügyvédi felülvizsgálatot igényel.',
    );
    const example = screen.getByRole('button', { name: 'Mikor történt a műszaki átadás-átvétel?' });
    await user.click(example);
    const input = screen.getByLabelText('Kérdés');
    expect(input).toHaveValue('Mikor történt a műszaki átadás-átvétel?');
    expect(input).toHaveFocus();
    expect(input).toHaveAttribute('maxlength', '2000');
  });

  it('shows Indian example questions (cheque dishonour) to an India-profile firm', async () => {
    installFetchMock().on('GET', QA_PATH, []);
    const { user } = renderWithProviders(<QATab caseId={CASE_ID} myRole="editor" />, {
      me: makeMe({ locale: 'en', firm: makeIndiaFirm() }),
      route: `/cases/${CASE_ID}/qa`,
      path: '/cases/:caseId/:tab?',
    });
    const examples = await screen.findByTestId('qa-examples');
    expect(within(examples).getAllByRole('button').map((button) => button.textContent)).toEqual([
      'When was the cheque returned unpaid, and why?',
      'When was the legal notice served on the drawer?',
      'Does the drawer claim the cheque was only a security cheque?',
      'Is there proof of the alleged cash payment of ₹50,000?',
    ]);
    await user.click(within(examples).getByRole('button', { name: 'When was the cheque returned unpaid, and why?' }));
    expect(screen.getByRole('textbox', { name: 'Question' })).toHaveValue('When was the cheque returned unpaid, and why?');
  });

  it('shows the Indian examples in Marathi in the Marathi interface', async () => {
    installFetchMock().on('GET', QA_PATH, []);
    renderWithProviders(<QATab caseId={CASE_ID} myRole="viewer" />, {
      me: makeMe({ locale: 'mr', firm: makeIndiaFirm() }),
      route: `/cases/${CASE_ID}/qa`,
      path: '/cases/:caseId/:tab?',
    });
    const examples = await screen.findByTestId('qa-examples');
    await waitFor(() => expect(examples.textContent).toMatch(/[\u0900-\u097F]/));
    // Marathi sentences end with a full stop or a question mark, never with the danda.
    expect(examples.textContent).not.toMatch(/।/);
    expect(examples.textContent).not.toMatch(/átadás/);
  });

  it.each<CaseRole | null>(['viewer', null])('role %s can read the history but cannot ask', async (role) => {
    const api = installFetchMock().on('GET', QA_PATH, []);
    renderTab(role);
    expect(await screen.findByTestId('qa-read-only')).toHaveTextContent(
      'Megtekintő jogosultsággal a korábbi kérdéseket és válaszokat láthatja, de új kérdést nem tehet fel.',
    );
    expect(screen.queryByLabelText('Kérdés')).not.toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'Kérdés küldése' })).not.toBeInTheDocument();
    // Examples are shown as plain text, not as actions.
    expect((await screen.findByText('Mikor történt a műszaki átadás-átvétel?')).closest('button')).toBeNull();
    expect(api.callsTo('POST', QA_PATH)).toHaveLength(0);
  });

  it('shows the translated error when the history cannot be loaded', async () => {
    installFetchMock().on('GET', QA_PATH, () => errorResponse(404, 'not_found'));
    renderTab();
    expect(
      await screen.findByText('A keresett elem nem található, vagy nincs jogosultsága a megtekintéséhez.'),
    ).toBeInTheDocument();
  });
});

describe('QATab – history and citations', () => {
  it('renders the conversation with the newest exchange at the bottom', async () => {
    installFetchMock().on('GET', QA_PATH, [feeExchange, handoverExchange]); // API: newest first
    renderTab();
    await screen.findByTestId('qa-history');
    const questions = screen.getAllByTestId('qa-question').map((element) => element.textContent ?? '');
    expect(questions[0]).toContain(handoverExchange.question);
    expect(questions[1]).toContain(feeExchange.question);
    expect(questions[0]).toContain('Dr. Szabó Péter');
  });

  it('renders answer blocks as text with inline numbered citation chips', async () => {
    installFetchMock().on('GET', QA_PATH, [feeExchange, handoverExchange]);
    renderTab();
    await screen.findByTestId('qa-history');

    const handover = exchangeByQuestion(handoverExchange.question);
    expect(within(handover).getByTestId('qa-answer-text')).toHaveTextContent(
      'A műszaki átadás-átvétel 2026. július 14-én történt1; a jegyzőkönyv szerint a felek egyéb észrevételt nem tettek.2',
    );
    // Each chip names its source, not only its number (screen readers and keyboard users).
    expect(
      within(handover).getByRole('button', {
        name: '1. forrás megnyitása: 02_atadas_atveteli_jegyzokonyv.docx, ¶ 1–6',
      }),
    ).toBeInTheDocument();
    expect(
      within(handover).getByRole('button', {
        name: '2. forrás megnyitása: 02_atadas_atveteli_jegyzokonyv.docx, ¶ 7–12',
      }),
    ).toBeInTheDocument();
    expect(within(handover).getByTestId('qa-sources')).toHaveTextContent(
      '1. 02_atadas_atveteli_jegyzokonyv.docx · ¶ 1–6',
    );
    expect(within(handover).queryByTestId('uncited-notice')).not.toBeInTheDocument();
    expect(within(handover).queryByTestId('qa-truncated')).not.toBeInTheDocument();
    expect(within(handover).getByText('Modell: claude-opus-5-5')).toBeInTheDocument();

    // The same source cited twice keeps number 1; there is only one entry in the source list.
    const fee = exchangeByQuestion(feeExchange.question);
    expect(
      within(fee).getAllByRole('button', { name: '1. forrás megnyitása: 01_vallalkozasi_szerzodes.pdf, 2. oldal' }),
    ).toHaveLength(2);
    expect(within(fee).queryByRole('button', { name: /^2\. forrás megnyitása/ })).not.toBeInTheDocument();
    expect(within(within(fee).getByTestId('qa-sources')).getAllByText(/^\d+\./)).toHaveLength(1);
  });

  it('opens the source drawer with the cited passage when a citation chip is clicked', async () => {
    const api = installFetchMock().on('GET', QA_PATH, [handoverExchange]);
    api.on(
      'GET',
      `/api/chunks/${handoverCitation.chunk_id}`,
      makeChunk({
        id: handoverCitation.chunk_id,
        document_id: handoverCitation.document_id,
        filename: handoverCitation.filename,
        page_no: 1,
        label: '¶ 1–6',
        text: `ÁTADÁS-ÁTVÉTELI JEGYZŐKÖNYV\n${handoverCitation.cited_text}\nJelen vannak: Kiss Bence, Tóth Krisztina.`,
      }),
    );
    const { user } = renderTab();
    await user.click(await screen.findByRole('button', { name: /^1\. forrás megnyitása/ }));
    const passage = await screen.findByTestId('passage-text');
    expect(passage.querySelector('mark')).toHaveTextContent(handoverCitation.cited_text);
    expect(screen.getByText('Forrásszakasz')).toBeInTheDocument();
    expect(screen.getByRole('link', { name: /Megnyitás a dokumentumban/ })).toHaveAttribute(
      'href',
      `/cases/${CASE_ID}/documents/${handoverCitation.document_id}?page=1&chunk=${handoverCitation.chunk_id}`,
    );
  });

  it('shows the amber notice and marks the uncited part when the answer has uncited content', async () => {
    installFetchMock().on('GET', QA_PATH, [feeExchange]);
    renderTab();
    const notice = await screen.findByTestId('uncited-notice');
    expect(notice).toHaveTextContent('A válasz egyes részei nem hivatkoznak forrásra — ellenőrizze.');
    const fee = exchangeByQuestion(feeExchange.question);
    const marked = within(fee)
      .getByTestId('qa-answer-text')
      .querySelectorAll('[data-uncited="true"]');
    expect(marked).toHaveLength(1);
    expect(marked[0]).toHaveTextContent('A végszámla fizetési határideje 2026. augusztus 14. volt.');
    // The answer could only consider part of the documents.
    expect(within(fee).getByTestId('qa-truncated')).toHaveTextContent(
      'A válasz az ügy 400 iratszakaszából 140 szakasz alapján készült',
    );
  });

  it('renders markup in questions and answers as inert text (no HTML injection)', async () => {
    const hostile: QAExchange = {
      ...handoverExchange,
      question: '<img src=x onerror="alert(1)"> kérdés',
      answer: {
        blocks: [
          { text: '<script>window.__qaPwned = true</script> válasz <b>vastag</b>', citations: [] },
          { text: '<a href="javascript:alert(1)">link</a>', citations: [handoverCitation] },
        ],
        context_info: null,
      },
      has_uncited_content: true,
    };
    installFetchMock().on('GET', QA_PATH, [hostile]);
    const { container } = renderTab();
    const answer = await screen.findByTestId('qa-answer-text');
    expect(answer).toHaveTextContent('<script>window.__qaPwned = true</script> válasz <b>vastag</b>');
    expect(answer).toHaveTextContent('<a href="javascript:alert(1)">link</a>');
    expect(screen.getByTestId('qa-question')).toHaveTextContent('<img src=x onerror="alert(1)"> kérdés');
    expect(container.querySelector('script')).toBeNull();
    expect(container.querySelector('img')).toBeNull();
    expect(container.querySelector('b')).toBeNull();
    expect(container.querySelector('a[href^="javascript"]')).toBeNull();
    expect((window as unknown as { __qaPwned?: boolean }).__qaPwned).toBeUndefined();
  });
});

describe('QATab – asking questions', () => {
  it('sends the trimmed question with the CSRF header, shows progress and appends the answer at the bottom', async () => {
    document.cookie = 'vd_csrf=csrf-qa-token; path=/';
    const api = installFetchMock();
    let history: QAExchange[] = [handoverExchange];
    const answered: QAExchange = {
      ...feeExchange,
      id: 'e0000003-0000-4000-8000-000000000003',
      created_at: '2026-10-17T12:00:00Z',
      created_by: LAWYER,
    };
    let respond: (() => void) | undefined;
    api.on('GET', QA_PATH, () => jsonResponse(history));
    api.on(
      'POST',
      QA_PATH,
      () =>
        new Promise<Response>((resolve) => {
          respond = () => {
            history = [answered, ...history];
            resolve(jsonResponse(answered));
          };
        }),
    );

    const { user } = renderTab();
    const input = await screen.findByLabelText('Kérdés');
    await fill(user, input, `   ${feeExchange.question}   `);
    await user.click(screen.getByRole('button', { name: 'Kérdés küldése' }));

    const pending = await screen.findByTestId('qa-pending');
    expect(pending).toHaveTextContent(feeExchange.question);
    expect(pending).toHaveTextContent('Az MI az ügy iratai alapján válaszol…');
    expect(input).toHaveValue('');
    expect(input).toBeDisabled();

    const [post] = api.callsTo('POST', QA_PATH);
    expect(post?.body).toEqual({ question: feeExchange.question });
    expect(post?.headers.get('X-CSRF-Token')).toBe('csrf-qa-token');

    respond?.();
    await screen.findByTestId('uncited-notice');
    expect(screen.queryByTestId('qa-pending')).not.toBeInTheDocument();
    const exchanges = screen.getAllByTestId('qa-exchange');
    expect(exchanges).toHaveLength(2);
    expect(within(exchanges[1]!).getByTestId('qa-question')).toHaveTextContent(feeExchange.question);
    expect(screen.getByLabelText('Kérdés')).toBeEnabled();
  });

  it('scrolls to the end when a question is sent and again when its answer arrives (OB-23)', async () => {
    const scroll = vi.fn();
    const original = HTMLElement.prototype.scrollIntoView;
    HTMLElement.prototype.scrollIntoView = scroll;
    try {
      const api = installFetchMock();
      let history: QAExchange[] = [handoverExchange];
      const answered: QAExchange = { ...feeExchange, id: 'e0000004-0000-4000-8000-000000000004' };
      let respond: (() => void) | undefined;
      api.on('GET', QA_PATH, () => jsonResponse(history));
      api.on(
        'POST',
        QA_PATH,
        () =>
          new Promise<Response>((resolve) => {
            respond = () => {
              history = [answered, ...history];
              resolve(jsonResponse(answered));
            };
          }),
      );
      const { user } = renderTab();
      await screen.findByTestId('qa-exchange');
      expect(scroll).not.toHaveBeenCalled();

      await fill(user, screen.getByLabelText('Kérdés'), feeExchange.question);
      await user.click(screen.getByRole('button', { name: 'Kérdés küldése' }));
      await screen.findByTestId('qa-pending');
      await waitFor(() => expect(scroll).toHaveBeenCalledTimes(1));

      respond?.();
      await screen.findByTestId('uncited-notice');
      await waitFor(() => expect(scroll.mock.calls.length).toBeGreaterThanOrEqual(2));
      expect(scroll).toHaveBeenLastCalledWith({ block: 'end', behavior: 'smooth' });
    } finally {
      HTMLElement.prototype.scrollIntoView = original;
    }
  });

  it('keeps showing a question that is still being answered after the tab is re-mounted', async () => {
    const api = installFetchMock().on('GET', QA_PATH, []);
    api.on('POST', QA_PATH, () => new Promise<Response>(() => {}));
    const first = renderTab();
    await fill(first.user, await screen.findByLabelText('Kérdés'), 'Ki a műszaki ellenőr?');
    await first.user.click(screen.getByRole('button', { name: 'Kérdés küldése' }));
    expect(await screen.findByTestId('qa-pending')).toHaveTextContent('Ki a műszaki ellenőr?');
    first.unmount();

    renderWithProviders(<QATab caseId={CASE_ID} myRole="editor" />, {
      me: makeMe(),
      queryClient: first.queryClient,
    });
    expect(await screen.findByTestId('qa-pending')).toHaveTextContent('Ki a műszaki ellenőr?');
    expect(screen.getByLabelText('Kérdés')).toBeDisabled();
    expect(api.callsTo('POST', QA_PATH)).toHaveLength(1);
  });

  it('submits with Ctrl+Enter', async () => {
    let asked = false;
    const api = installFetchMock().on('GET', QA_PATH, () => jsonResponse(asked ? [handoverExchange] : []));
    api.on('POST', QA_PATH, () => {
      asked = true;
      return jsonResponse(handoverExchange);
    });
    const { user } = renderTab();
    await fill(user, await screen.findByLabelText('Kérdés'), 'Ki a műszaki ellenőr?');
    await user.keyboard('{Control>}{Enter}{/Control}');
    expect(await screen.findByTestId('qa-exchange')).toHaveTextContent(handoverExchange.question);
    expect(api.callsTo('POST', QA_PATH)[0]?.body).toEqual({ question: 'Ki a műszaki ellenőr?' });
  });

  it('does not send an empty question', async () => {
    const api = installFetchMock().on('GET', QA_PATH, []);
    const { user } = renderTab();
    await fill(user, await screen.findByLabelText('Kérdés'), '    ');
    await user.click(screen.getByRole('button', { name: 'Kérdés küldése' }));
    expect(await screen.findByText('Írja be a kérdést.')).toBeInTheDocument();
    expect(api.callsTo('POST', QA_PATH)).toHaveLength(0);
  });

  it.each([
    [402, 'ai_budget_exceeded', 'Az iroda havi MI-költségkerete elfogyott. Forduljon az adminisztrátorhoz.'],
    [429, 'rate_limited', 'Túl sok kérés rövid időn belül. Kérjük, várjon, majd próbálja újra.'],
    [503, 'ai_unavailable', 'Az MI-szolgáltatás átmenetileg nem érhető el. Próbálja újra néhány perc múlva.'],
    [409, 'no_documents_ready', 'Az ügyben még nincs feldolgozott dokumentum.'],
  ])('translates %s %s and gives the question back', async (status, code, message) => {
    const api = installFetchMock().on('GET', QA_PATH, []);
    api.on('POST', QA_PATH, () => errorResponse(status, code));
    const { user } = renderTab();
    await fill(user, await screen.findByLabelText('Kérdés'), 'Mikor járt le a fizetési határidő?');
    await user.click(screen.getByRole('button', { name: 'Kérdés küldése' }));
    expect(await screen.findByText(new RegExp(message.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')))).toBeInTheDocument();
    expect(screen.getByLabelText('Kérdés')).toHaveValue('Mikor járt le a fizetési határidő?');
    expect(screen.queryByTestId('qa-pending')).not.toBeInTheDocument();
  });
});

describe('QATab – the firm AI budget is used up', () => {
  const PAUSED = 'Az MI-funkciók szünetelnek, amíg egy adminisztrátor meg nem emeli az iroda MI-költségkeretét.';

  it('says so before the click: the question can be typed but not sent', async () => {
    const api = installFetchMock().on('GET', QA_PATH, []);
    const { user } = renderWithProviders(<QATab caseId={CASE_ID} myRole="editor" />, {
      me: makeMe({ firm: makeFirm({ ai_available: false }) }),
      route: `/cases/${CASE_ID}/qa`,
      path: '/cases/:caseId/:tab?',
    });
    expect(await screen.findByTestId('ai-paused-notice')).toHaveTextContent(PAUSED);
    const send = screen.getByRole('button', { name: 'Kérdés küldése' });
    expect(send).toHaveAttribute('aria-disabled', 'true');

    await fill(user, screen.getByLabelText('Kérdés'), 'Ki a műszaki ellenőr?');
    await user.keyboard('{Control>}{Enter}{/Control}');
    await user.click(send);
    expect(api.callsTo('POST', QA_PATH)).toHaveLength(0);
    expect(screen.getByLabelText('Kérdés')).toHaveValue('Ki a műszaki ellenőr?');
    await user.hover(send);
    expect(await screen.findByRole('tooltip')).toHaveTextContent(PAUSED);
  });

  it('follows a 402 ai_budget_exceeded without a reload: me is fetched again and sending stops', async () => {
    const api = installFetchMock().on('GET', QA_PATH, []);
    api.on('POST', QA_PATH, () => errorResponse(402, 'ai_budget_exceeded'));
    api.on('GET', '/api/auth/me', makeMe({ firm: makeFirm({ ai_available: false }) }));
    const { user } = renderTab();
    await fill(user, await screen.findByLabelText('Kérdés'), 'Mikor járt le a fizetési határidő?');
    expect(screen.queryByTestId('ai-paused-notice')).not.toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: 'Kérdés küldése' }));

    expect(await screen.findByTestId('ai-paused-notice')).toHaveTextContent(PAUSED);
    expect(api.callsTo('GET', '/api/auth/me')).toHaveLength(1);
    expect(screen.getByRole('button', { name: 'Kérdés küldése' })).toHaveAttribute('aria-disabled', 'true');
    // The refused question is still there for later, and the error box explains the refusal.
    expect(screen.getByLabelText('Kérdés')).toHaveValue('Mikor járt le a fizetési határidő?');
    expect(screen.getByText(/havi MI-költségkerete elfogyott/)).toBeInTheDocument();
  });

  it('shows no notice to a viewer, who cannot ask anyway', async () => {
    installFetchMock().on('GET', QA_PATH, []);
    renderWithProviders(<QATab caseId={CASE_ID} myRole="viewer" />, {
      me: makeMe({ firm: makeFirm({ ai_available: false }) }),
      route: `/cases/${CASE_ID}/qa`,
      path: '/cases/:caseId/:tab?',
    });
    expect(await screen.findByTestId('qa-read-only')).toBeInTheDocument();
    expect(screen.queryByTestId('ai-paused-notice')).not.toBeInTheDocument();
  });
});

describe('QATab – citations of a deleted document', () => {
  it('greys the chip and shows the stored quote instead of a not-found error', async () => {
    // Only the contract is left in the case; the handover minutes (handoverCitation) were deleted.
    const api = installFetchMock()
      .on('GET', QA_PATH, [handoverExchange])
      .on('GET', `/api/cases/${CASE_ID}/documents`, [
        makeDocument({ id: 'd0000001-0000-4000-8000-000000000001', filename: '01_vallalkozasi_szerzodes.pdf' }),
      ]);
    const { user } = renderTab();
    const chip = await screen.findByRole('button', {
      name: '1. forrás megnyitása (a dokumentumot törölték): 02_atadas_atveteli_jegyzokonyv.docx',
    });
    expect(chip).toHaveAttribute('data-deleted', 'true');
    await user.click(chip);
    const deleted = await screen.findByTestId('document-deleted');
    expect(deleted).toHaveTextContent('A hivatkozott dokumentumot törölték az ügyből. A tárolt idézet látható.');
    expect(within(deleted).getByText('02_atadas_atveteli_jegyzokonyv.docx')).toBeInTheDocument();
    expect(within(deleted).getByTestId('stored-quote')).toHaveTextContent(handoverCitation.cited_text);
    expect(screen.queryByRole('button', { name: 'Újrapróbálás' })).not.toBeInTheDocument();
    expect(screen.queryByText(/nincs jogosultsága/)).not.toBeInTheDocument(); // no not-found or permission error
    expect(api.callsTo('GET', `/api/chunks/${handoverCitation.chunk_id}`)).toHaveLength(0);
  });

  it('keeps every chip normal while the document list is unknown', async () => {
    installFetchMock()
      .on('GET', QA_PATH, [handoverExchange])
      .on('GET', `/api/cases/${CASE_ID}/documents`, () => errorResponse(500, 'internal_error'));
    renderTab();
    const chip = await screen.findByRole('button', { name: /^1\. forrás megnyitása: / });
    expect(chip).not.toHaveAttribute('data-deleted');
  });
});

describe('QATab – copy and Word export', () => {
  it('copies an answer with its citation numbers and its numbered sources', async () => {
    installFetchMock().on('GET', QA_PATH, [feeExchange, handoverExchange]);
    const { user } = renderTab('viewer');
    await screen.findByTestId('qa-history');
    const handover = exchangeByQuestion(handoverExchange.question);
    await user.click(within(handover).getByRole('button', { name: 'A válasz másolása a forrásaival' }));
    await expect(navigator.clipboard.readText()).resolves.toBe(
      [
        'A műszaki átadás-átvétel 2026. július 14-én történt[1]; a jegyzőkönyv szerint a felek egyéb észrevételt nem tettek.[2]',
        '',
        'Források',
        '1. 02_atadas_atveteli_jegyzokonyv.docx · ¶ 1–6',
        '2. 02_atadas_atveteli_jegyzokonyv.docx · ¶ 7–12',
      ].join('\n'),
    );
    // The same source cited twice keeps its number; the uncited sentence has none.
    const fee = exchangeByQuestion(feeExchange.question);
    await user.click(within(fee).getByRole('button', { name: 'A válasz másolása a forrásaival' }));
    await expect(navigator.clipboard.readText()).resolves.toBe(
      [
        'A vállalkozói díj nettó 48 500 000 Ft[1], amely átalánydíjnak minősül.[1] A végszámla fizetési határideje 2026. augusztus 14. volt.',
        '',
        'Források',
        '1. 01_vallalkozasi_szerzodes.pdf · 2. oldal',
      ].join('\n'),
    );
  });

  it('offers no copy button for an answer without text', async () => {
    const empty: QAExchange = {
      ...handoverExchange,
      answer: { blocks: [{ text: '  ', citations: [] }], context_info: null },
    };
    installFetchMock().on('GET', QA_PATH, [empty]);
    renderTab();
    expect(await screen.findByText('A válasz nem tartalmaz szöveget.')).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'A válasz másolása a forrásaival' })).not.toBeInTheDocument();
  });

  it('downloads the Word export of the questions and answers, also for a viewer', async () => {
    const api = installFetchMock().on('GET', QA_PATH, [handoverExchange]);
    api.on(
      'GET',
      `${QA_PATH}/export.docx`,
      () =>
        new Response('PK', {
          status: 200,
          headers: {
            'Content-Type': 'application/vnd.openxmlformats-officedocument.wordprocessingml.document',
            'Content-Disposition': 'attachment; filename="Teszt_ugy_Kerdesek_es_valaszok.docx"',
          },
        }),
    );
    const downloads: string[] = [];
    vi.spyOn(HTMLAnchorElement.prototype, 'click').mockImplementation(function (this: HTMLAnchorElement) {
      downloads.push(this.download);
    });
    const { user } = renderTab('viewer');
    await user.click(await screen.findByRole('button', { name: 'Exportálás Word-be' }));
    await waitFor(() => expect(downloads).toEqual(['Teszt_ugy_Kerdesek_es_valaszok.docx']));
    expect(api.callsTo('GET', `${QA_PATH}/export.docx`)).toHaveLength(1);
  });

  it('shows the translated error when the export fails', async () => {
    installFetchMock()
      .on('GET', QA_PATH, [handoverExchange])
      .on('GET', `${QA_PATH}/export.docx`, () => errorResponse(404, 'not_found'));
    const { user } = renderTab();
    await user.click(await screen.findByRole('button', { name: 'Exportálás Word-be' }));
    expect(
      await screen.findByText('A keresett elem nem található, vagy nincs jogosultsága a megtekintéséhez.'),
    ).toBeInTheDocument();
  });

  it('offers no export before the case has a question', async () => {
    installFetchMock().on('GET', QA_PATH, []);
    renderTab();
    expect(await screen.findByText('Még nem tettek fel kérdést ebben az ügyben')).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'Exportálás Word-be' })).not.toBeInTheDocument();
  });
});
