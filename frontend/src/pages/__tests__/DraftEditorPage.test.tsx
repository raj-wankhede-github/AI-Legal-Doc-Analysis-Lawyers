import { act, screen, waitFor, within } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';
import type { DraftDetail, DraftVersion } from '../../api/drafts';
import type { CaseRole } from '../../api/types';
import {
  CASE_ID,
  DRAFT_ID,
  LAWYER_REF,
  makeCase,
  makeContent,
  makeDetail,
  makeParagraph,
  makeSection,
  makeSource,
  makeSummary,
  makeVersion,
} from '../../features/drafts/__tests__/draftFixtures';
import { makeDocument } from '../../features/documents/__tests__/documentFixtures';
import { emptyResponse, errorResponse, installFetchMock, jsonResponse, type FetchMock } from '../../test/fetchMock';
import { makeFirm, makeIndiaFirm, makeMe, makeMeta } from '../../test/fixtures';
import { enterText, LocationDisplay, renderWithProviders } from '../../test/utils';
import DraftEditorPage from '../DraftEditorPage';

const DETAIL_PATH = `/api/drafts/${DRAFT_ID}`;
const VERSIONS_PATH = `/api/drafts/${DRAFT_ID}/versions`;
const DOCUMENTS_PATH = `/api/cases/${CASE_ID}/documents`;
/** The document every fixture source cites (`makeSource`). */
const CONTRACT = makeDocument({ id: makeSource().document_id!, case_id: CASE_ID });
const TITLE = 'Fizetési felszólítás – Lakóház Beruházó Zrt.';

function setup(detail: DraftDetail | (() => Response), role: CaseRole | null = 'editor'): FetchMock {
  return installFetchMock()
    .on('GET', '/api/meta', makeMeta())
    .on('GET', `/api/cases/${CASE_ID}`, makeCase(role))
    .on('GET', DOCUMENTS_PATH, () => jsonResponse([CONTRACT]))
    .on('GET', DETAIL_PATH, typeof detail === 'function' ? detail : () => jsonResponse(detail));
}

function renderPage(search = '', caseId = CASE_ID, me = makeMe()) {
  return renderWithProviders(<DraftEditorPage />, {
    me,
    route: `/cases/${caseId}/drafts/${DRAFT_ID}${search}`,
    path: '/cases/:caseId/drafts/:draftId',
    routes: [{ path: '/cases/:caseId/:tab?', element: <LocationDisplay /> }],
  });
}

async function waitForEditor(): Promise<void> {
  await screen.findByRole('heading', { level: 2, name: TITLE });
  // The case role arrives with the case query (its title shows in the breadcrumbs).
  await screen.findByRole('link', { name: 'Építő-Mester Kft. kontra Lakóház Beruházó Zrt.' });
  await screen.findByTestId('review-panel');
}

function paragraphs(): HTMLElement[] {
  return screen.getAllByTestId('draft-paragraph');
}

/** v2: the first fact paragraph is changed and the no-source paragraph removed (manual edit). */
function secondVersion(overrides: Partial<DraftVersion> = {}): DraftVersion {
  const base = makeContent();
  const facts = base.sections[1]!;
  const sections = [
    base.sections[0]!,
    makeSection({
      ...facts,
      paragraphs: [
        makeParagraph({
          id: 'p-00000011',
          text: 'A felek 2026. február 10-én írásban vállalkozási szerződést kötöttek.',
          edited: true,
        }),
        facts.paragraphs[1]!,
        facts.paragraphs[3]!,
      ],
    }),
  ];
  return makeVersion(2, { content: makeContent(sections), ...overrides });
}

afterEach(() => {
  vi.useRealTimers();
});

describe('DraftEditorPage – reading and review flags', () => {
  it('renders sections with flags by grounding status, sources, review notes and the review summary', async () => {
    setup(makeDetail());
    renderPage();
    await waitForEditor();

    expect(screen.getByRole('heading', { level: 4, name: 'Fejléc' })).toBeInTheDocument();
    expect(screen.getByRole('heading', { level: 4, name: 'Tényállás' })).toBeInTheDocument();
    const items = paragraphs();
    expect(items.map((item) => item.getAttribute('data-flag'))).toEqual([
      'none', // fixed template text: no source expected
      'none', // supported
      'review', // unverified quote → amber
      'no_source', // AI text without source → red
      'review', // needs_review (missing marker) → amber
    ]);
    expect(within(items[1]!).getByText('Forrással alátámasztva')).toBeInTheDocument();
    expect(within(items[1]!).getAllByRole('button', { name: /^Forrás megnyitása/ })).toHaveLength(1);
    expect(within(items[2]!).getByText('Ellenőrizendő idézet')).toBeInTheDocument();
    expect(within(items[2]!).getByRole('button', { name: /^Forrás megnyitása/ })).toHaveAttribute('data-verified', 'false');
    expect(within(items[3]!).getByText('Nincs forrás')).toBeInTheDocument();
    expect(within(items[4]!).getByTestId('paragraph-review-note')).toHaveTextContent('Hiányzó adatot tartalmaz.');
    expect(within(items[0]!).queryByText('Nincs forrás')).not.toBeInTheDocument();

    expect(screen.getByTestId('review-flagged')).toHaveTextContent('3');
    expect(screen.getByTestId('review-supported')).toHaveTextContent('2');
    expect(screen.getByTestId('review-unverified')).toHaveTextContent('1');
    expect(screen.getByTestId('review-no_source')).toHaveTextContent('1');
    expect(screen.getByTestId('review-fixed')).toHaveTextContent('1');
    expect(screen.getByTestId('review-paragraphs_total')).toHaveTextContent('5');
    const missing = within(screen.getByTestId('missing-information')).getAllByRole('listitem');
    expect(missing.map((item) => item.textContent)).toEqual(['a kijavítás határideje', 'a közös bejárási jegyzőkönyv']);
    expect(screen.queryByTestId('duplicates-left-out')).not.toBeInTheDocument();
  });

  it('says how many possible duplicates the generation left out', async () => {
    const content = { ...makeContent(), context: { ...makeContent().context!, excluded_duplicates: 1 } };
    setup(makeDetail([makeVersion(1, { content })]));
    renderPage();
    await waitForEditor();
    expect(screen.getByTestId('duplicates-left-out')).toHaveTextContent(
      'Lehetséges másolatként kihagyott dokumentumok: 1 (az ügyben még meglévő dokumentum másolatai).',
    );
    expect(screen.queryByTestId('truncated-notice')).not.toBeInTheDocument();
  });

  it('highlights [[HIÁNYZÓ: …]] markers as text only — markup in AI output is never interpreted', async () => {
    const hostile = makeContent([
      makeSection({
        paragraphs: [
          makeParagraph({
            text: '<img src=x onerror="alert(1)"> Az illeték [[HIÁNYZÓ: <b>összeg</b>]] Ft, <script>alert(2)</script>',
            needs_review: true,
          }),
        ],
      }),
    ]);
    setup(makeDetail([makeVersion(1, { content: hostile })]));
    const { container } = renderPage();
    await waitForEditor();

    const paragraph = paragraphs()[0]!;
    expect(container.querySelector('img')).toBeNull();
    expect(container.querySelector('script')).toBeNull();
    expect(paragraph.querySelector('b')).toBeNull();
    const marks = paragraph.querySelectorAll('mark[data-missing="true"]');
    expect(marks).toHaveLength(1);
    expect(marks[0]?.textContent).toBe('[[HIÁNYZÓ: <b>összeg</b>]]');
    expect(paragraph).toHaveTextContent('<img src=x onerror="alert(1)"> Az illeték');
    expect(paragraph).toHaveTextContent('<script>alert(2)</script>');
  });

  it('marks the paragraph text and the edit fields with the draft language, Hungarian drafts too (WCAG 3.1.2)', async () => {
    const marathi = makeContent([
      makeSection({
        paragraphs: [makeParagraph({ text: 'आरोपीने दिनांक १४.०९.२०२६ रोजी नोटीस मिळाल्याचे मान्य केले आहे.' })],
      }),
    ]);
    marathi.generation = { ...marathi.generation!, output_language: 'mr' };
    setup(makeDetail([makeVersion(1, { content: marathi })]));
    const view = renderPage();
    await waitForEditor();
    expect(within(paragraphs()[0]!).getByText(/नोटीस/).closest('[lang]')).toHaveAttribute('lang', 'mr');
    view.unmount();

    // A Hungarian draft records no output language; its text is still Hungarian, whatever the UI
    // language, so screen readers and the spell checker of the edit fields read it as Hungarian.
    setup(makeDetail());
    const { user } = renderPage();
    await waitForEditor();
    expect(paragraphs().every((item) => item.querySelector('[lang]')?.getAttribute('lang') === 'hu')).toBe(true);
    await user.click(screen.getByRole('button', { name: 'Szerkesztés' }));
    expect(screen.getAllByTestId('paragraph-editor').every((field) => field.getAttribute('lang') === 'hu')).toBe(true);
  });

  it('moves focus through the flagged paragraphs with "Következő megjelölt bekezdés"', async () => {
    setup(makeDetail());
    const { user } = renderPage();
    await waitForEditor();
    const next = screen.getByRole('button', { name: /Következő megjelölt bekezdés/ });

    await user.click(next);
    expect(document.getElementById('draft-paragraph-1-1')).toHaveFocus();
    expect(document.getElementById('draft-paragraph-1-1')).toHaveAttribute('data-active', 'true');
    expect(next).toHaveTextContent('1 / 3');
    await user.click(next);
    expect(document.getElementById('draft-paragraph-1-2')).toHaveFocus();
    await user.click(next);
    expect(document.getElementById('draft-paragraph-1-3')).toHaveFocus();
    expect(next).toHaveTextContent('3 / 3');
    await user.click(next);
    expect(document.getElementById('draft-paragraph-1-1')).toHaveFocus();
  });

  it('shows an older version read-only and links back to the current one', async () => {
    const v1 = makeVersion(1);
    const api = setup(makeDetail([v1, secondVersion()]));
    api.on('GET', `${VERSIONS_PATH}/1`, v1);
    const { user } = renderPage('?v=1');
    await screen.findByTestId('older-version-notice');
    expect(screen.getByTestId('older-version-notice')).toHaveTextContent('Ez a v1 verzió; az aktuális a v2.');
    await waitFor(() => expect(paragraphs()).toHaveLength(5));
    expect(api.callsTo('GET', `${VERSIONS_PATH}/1`)).toHaveLength(1);
    expect(screen.getByRole('button', { name: 'Szerkesztés' })).toBeDisabled();
    expect(screen.getByTestId('revise-disabled')).toHaveTextContent('Csak az aktuális verzió dolgozható át.');

    await user.click(screen.getByRole('button', { name: 'Ugrás az aktuális verzióhoz' }));
    await waitFor(() => expect(screen.queryByTestId('older-version-notice')).not.toBeInTheDocument());
    expect(paragraphs()).toHaveLength(4);
  });

  it('is read-only for viewers (no editing, revision, status change or export)', async () => {
    setup(makeDetail(), 'viewer');
    renderPage();
    await waitForEditor();
    expect(await screen.findByTestId('draft-viewer-notice')).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'Szerkesztés' })).not.toBeInTheDocument();
    expect(screen.queryByTestId('revision-box')).not.toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'Exportálás Word-be' })).not.toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'Cím szerkesztése' })).not.toBeInTheDocument();
    expect(screen.queryByLabelText('Állapot')).not.toBeInTheDocument();
    expect(screen.getByTestId('version-history')).toBeInTheDocument();
  });

  it.each<CaseRole>(['editor', 'viewer'])('offers no "Tervezet törlése" to an %s', async (role) => {
    setup(makeDetail(), role);
    renderPage();
    await waitForEditor();
    expect(screen.queryByRole('button', { name: 'Tervezet törlése' })).not.toBeInTheDocument();
  });

  it('lets the owner delete the draft after confirmation, then lists the case drafts', async () => {
    const api = setup(makeDetail(), 'owner')
      .on('DELETE', DETAIL_PATH, () => emptyResponse())
      .on('GET', `/api/cases/${CASE_ID}/drafts`, []);
    const { user } = renderPage();
    await waitForEditor();
    await user.click(screen.getByRole('button', { name: 'Tervezet törlése' }));
    const dialog = await screen.findByRole('dialog', { name: 'Törli a tervezetet?' });
    expect(dialog).toHaveTextContent('A tervezet összes verziója véglegesen törlődik.');
    await user.click(within(dialog).getByRole('button', { name: 'Mégse' }));
    await waitFor(() => expect(screen.queryByRole('dialog')).not.toBeInTheDocument());
    expect(api.callsTo('DELETE', DETAIL_PATH)).toHaveLength(0);

    await user.click(screen.getByRole('button', { name: 'Tervezet törlése' }));
    const confirm = await screen.findByRole('dialog', { name: 'Törli a tervezetet?' });
    const readsBefore = api.callsTo('GET', DETAIL_PATH).length;
    await user.click(within(confirm).getByRole('button', { name: 'Tervezet törlése' }));
    expect(await screen.findByText('A tervezet törölve.')).toBeInTheDocument();
    await waitFor(() => expect(screen.getByTestId('location')).toHaveTextContent(`/cases/${CASE_ID}/drafts`));
    expect(api.callsTo('DELETE', DETAIL_PATH)).toHaveLength(1);
    // The deleted draft is not fetched again (a 404 in the browser console in the 2026-10-27 UI check).
    expect(api.callsTo('GET', DETAIL_PATH)).toHaveLength(readsBefore);
  });

  it('redirects a link naming the wrong case to the draft’s own case', async () => {
    installFetchMock()
      .on('GET', '/api/meta', makeMeta())
      .on('GET', /^\/api\/cases\/[^/]+$/, makeCase('editor'))
      .on('GET', DETAIL_PATH, makeDetail());
    const { router } = renderPage('?v=1', 'other-case');
    await waitFor(() => expect(router.state.location.pathname).toBe(`/cases/${CASE_ID}/drafts/${DRAFT_ID}`));
    expect(router.state.location.search).toBe('?v=1');
  });

  it('shows a not-found page with only a way back when the draft is not accessible', async () => {
    const api = setup(() => errorResponse(404, 'not_found', { requestId: 'req-404' }));
    renderPage();
    expect(await screen.findByRole('heading', { level: 2, name: 'A tervezet nem található' })).toBeInTheDocument();
    expect(screen.getByText('A tervezet nem létezik, vagy nincs hozzáférése a megtekintéséhez.')).toBeInTheDocument();
    expect(screen.getByRole('link', { name: 'Vissza a tervezetekhez' })).toHaveAttribute(
      'href',
      `/cases/${CASE_ID}/drafts`,
    );
    // Not an error to retry or to report: no "Edit draft" title, no retry button, no reference id.
    expect(screen.queryByRole('heading', { name: 'Tervezet szerkesztése' })).not.toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'Újrapróbálás' })).not.toBeInTheDocument();
    expect(screen.queryByRole('alert')).not.toBeInTheDocument();
    expect(screen.queryByText(/Hivatkozási azonosító/)).not.toBeInTheDocument();
    expect(api.callsTo('GET', DETAIL_PATH)).toHaveLength(1);
  });

  it("leads back to the case list when the link's case is not accessible either (another firm's draft)", async () => {
    const api = setup(() => errorResponse(404, 'not_found'));
    api.on('GET', `/api/cases/${CASE_ID}`, () => errorResponse(404, 'not_found'));
    renderPage();
    expect(await screen.findByRole('heading', { level: 2, name: 'A tervezet nem található' })).toBeInTheDocument();
    expect(await screen.findByRole('link', { name: 'Vissza az ügyekhez' })).toHaveAttribute('href', '/cases');
    // The case's drafts page would only be a second not-found page.
    expect(screen.queryByRole('link', { name: 'Vissza a tervezetekhez' })).not.toBeInTheDocument();
    expect(screen.queryByRole('link', { name: 'Tervezetek' })).not.toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'Újrapróbálás' })).not.toBeInTheDocument();
  });

  it('keeps the retry for other errors when the draft cannot be loaded', async () => {
    let calls = 0;
    setup(() => (++calls === 1 ? errorResponse(500, 'internal_error') : jsonResponse(makeDetail())));
    const { user } = renderPage();
    expect(await screen.findByRole('alert')).toHaveTextContent('Váratlan szerverhiba történt.');
    expect(screen.getByRole('heading', { level: 2, name: 'Tervezet szerkesztése' })).toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: 'Újrapróbálás' }));
    await waitForEditor();
  });
});

describe('DraftEditorPage – manual edits', () => {
  it('saves the changed paragraphs as a new version based on the current one', async () => {
    document.cookie = 'vd_csrf=csrf-edit; path=/';
    let saved = false;
    const v2 = secondVersion();
    const api = setup(() => jsonResponse(saved ? makeDetail([makeVersion(1), v2]) : makeDetail()));
    api.on('POST', VERSIONS_PATH, () => {
      saved = true;
      return jsonResponse(v2, { status: 201 });
    });
    const { user } = renderPage();
    await waitForEditor();

    await user.click(screen.getByRole('button', { name: 'Szerkesztés' }));
    expect(screen.getByTestId('edit-mode-notice')).toBeInTheDocument();
    const first = screen.getByLabelText('Tényállás – 1. bekezdés');
    await user.clear(first);
    await enterText(user, first, 'A felek 2026. február 10-én írásban vállalkozási szerződést kötöttek.');
    const removed = screen.getByLabelText('Tényállás – 3. bekezdés');
    await user.clear(removed);
    expect(screen.getByText('Üresen hagyva a bekezdés mentéskor törlődik.')).toBeInTheDocument();
    expect(screen.getByTestId('edit-summary')).toHaveTextContent('Módosított bekezdések: 1 · törlendő: 1');
    // Revision is locked while there are manual edits.
    expect(screen.getByTestId('revise-disabled')).toHaveTextContent('Előbb mentse vagy vesse el a kézi módosításokat.');

    await user.click(screen.getByRole('button', { name: 'Mentés új verzióként' }));
    await waitFor(() => expect(api.callsTo('POST', VERSIONS_PATH)).toHaveLength(1));
    const request = api.callsTo('POST', VERSIONS_PATH)[0]!;
    expect(request.headers.get('X-CSRF-Token')).toBe('csrf-edit');
    expect(request.body).toEqual({
      base_version_no: 1,
      sections: [
        {
          key: 'tenyallas',
          paragraphs: [
            { id: 'p-00000011', text: 'A felek 2026. február 10-én írásban vállalkozási szerződést kötöttek.' },
            { id: 'p-00000013', text: '' },
          ],
        },
      ],
    });
    expect(await screen.findByText('Mentve új verzióként (v2).')).toBeInTheDocument();
    await waitFor(() => expect(screen.queryByTestId('edit-bar')).not.toBeInTheDocument());
    await waitFor(() => expect(paragraphs()).toHaveLength(4));
    expect(screen.getByText('Kézzel módosítva')).toBeInTheDocument();
    expect(within(screen.getByTestId('version-history')).getAllByTestId('version-item')).toHaveLength(2);
  });

  it('handles a 409 version_conflict: keeps the text, then reloads the latest version on request', async () => {
    let conflicted = false;
    const newer = makeVersion(2, {
      source: 'ai_revise',
      feedback: 'Legyen határozottabb.',
      content: makeContent([makeSection({ paragraphs: [makeParagraph({ text: 'Valaki más által mentett szöveg.' })] })]),
    });
    const api = setup(() => jsonResponse(conflicted ? makeDetail([makeVersion(1), newer]) : makeDetail()));
    api.on('POST', VERSIONS_PATH, () => {
      conflicted = true;
      return errorResponse(409, 'version_conflict', { details: { current_version_no: 2 } });
    });
    const { user } = renderPage();
    await waitForEditor();

    await user.click(screen.getByRole('button', { name: 'Szerkesztés' }));
    const first = screen.getByLabelText('Tényállás – 1. bekezdés');
    await enterText(user, first, ' Kiegészítés.');
    await user.click(screen.getByRole('button', { name: 'Mentés új verzióként' }));

    const alert = await screen.findByTestId('version-conflict');
    expect(alert).toHaveTextContent('Időközben új verzió készült');
    // The lawyer's text is still there to copy.
    expect(screen.getByLabelText('Tényállás – 1. bekezdés')).toHaveValue(
      'A felek 2026. február 10-én vállalkozási szerződést kötöttek. Kiegészítés.',
    );
    expect(screen.getByRole('button', { name: 'Mentés új verzióként' })).toBeDisabled();
    const detailCalls = api.callsTo('GET', DETAIL_PATH).length;

    await user.click(within(alert).getByRole('button', { name: 'Legfrissebb verzió betöltése' }));
    await waitFor(() => expect(api.callsTo('GET', DETAIL_PATH).length).toBeGreaterThan(detailCalls));
    expect(await screen.findByText('Valaki más által mentett szöveg.')).toBeInTheDocument();
    expect(screen.queryByTestId('edit-bar')).not.toBeInTheDocument();
    expect(screen.queryByLabelText('Tényállás – 1. bekezdés')).not.toBeInTheDocument();
  });

  it('sends needs_review=false when a flagged paragraph is confirmed as reviewed', async () => {
    const api = setup(makeDetail());
    api.on('POST', VERSIONS_PATH, () => jsonResponse(secondVersion(), { status: 201 }));
    const { user } = renderPage();
    await waitForEditor();
    await user.click(screen.getByRole('button', { name: 'Szerkesztés' }));
    const flagged = paragraphs()[4]!;
    await user.click(within(flagged).getByRole('checkbox', { name: 'Ellenőriztem, a jelölés törölhető' }));
    expect(within(flagged).getByText('A [[HIÁNYZÓ: …]] jelölést tartalmazó bekezdés megjelölve marad.')).toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: 'Mentés új verzióként' }));
    await waitFor(() => expect(api.callsTo('POST', VERSIONS_PATH)).toHaveLength(1));
    expect(api.callsTo('POST', VERSIONS_PATH)[0]!.body).toEqual({
      base_version_no: 1,
      sections: [
        {
          key: 'tenyallas',
          paragraphs: [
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

  it('lets the lawyer flag any paragraph that is not flagged for review (needs_review=true)', async () => {
    const api = setup(makeDetail());
    api.on('POST', VERSIONS_PATH, () => jsonResponse(secondVersion(), { status: 201 }));
    const { user } = renderPage();
    await waitForEditor();
    await user.click(screen.getByRole('button', { name: 'Szerkesztés' }));
    const items = paragraphs();
    // Every paragraph has one control: "reviewed" when it is flagged for review, "flag" otherwise.
    for (const [index, item] of items.entries()) {
      const reviewed = within(item).queryByRole('checkbox', { name: 'Ellenőriztem, a jelölés törölhető' });
      const flag = within(item).queryByRole('checkbox', { name: 'Felülvizsgálatra jelölöm a bekezdést' });
      expect([index, reviewed !== null, flag !== null]).toEqual([index, index === 4, index !== 4]);
    }
    await user.click(within(items[0]!).getByRole('checkbox', { name: 'Felülvizsgálatra jelölöm a bekezdést' }));
    await user.click(screen.getByRole('button', { name: 'Mentés új verzióként' }));
    await waitFor(() => expect(api.callsTo('POST', VERSIONS_PATH)).toHaveLength(1));
    expect(api.callsTo('POST', VERSIONS_PATH)[0]!.body).toEqual({
      base_version_no: 1,
      sections: [
        {
          key: 'fejlec',
          paragraphs: [
            { id: 'p-0f0fc179', text: 'Kovács & Társai Ügyvédi Iroda\nÜgyszámunk: KT/2026/0412', needs_review: true },
          ],
        },
      ],
    });
  });

  it('asks before leaving the page with unsaved edits', async () => {
    setup(makeDetail());
    const { user, router } = renderPage();
    await waitForEditor();
    await user.click(screen.getByRole('button', { name: 'Szerkesztés' }));
    await enterText(user, screen.getByLabelText('Tényállás – 1. bekezdés'), ' X');
    await user.click(screen.getByRole('link', { name: 'Tervezetek' }));
    const dialog = await screen.findByRole('dialog', { name: 'Nem mentett módosítások' });
    await user.click(within(dialog).getByRole('button', { name: 'Maradok' }));
    expect(router.state.location.pathname).toBe(`/cases/${CASE_ID}/drafts/${DRAFT_ID}`);
    expect(screen.getByLabelText('Tényállás – 1. bekezdés')).toHaveValue(
      'A felek 2026. február 10-én vállalkozási szerződést kötöttek. X',
    );
    await user.click(screen.getByRole('link', { name: 'Tervezetek' }));
    await user.click(within(await screen.findByRole('dialog', { name: 'Nem mentett módosítások' })).getByRole('button', { name: 'Elhagyom az oldalt' }));
    await waitFor(() => expect(router.state.location.pathname).toBe(`/cases/${CASE_ID}/drafts`));
  });
});

describe('DraftEditorPage – AI revision', () => {
  it('submits feedback for selected sections, shows progress while polling and then the new version', async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    let revised = false;
    let pollsAfterRevise = 0;
    const revisedVersion = secondVersion({
      source: 'ai_revise',
      feedback: 'A tényállás legyen tömörebb.',
    });
    const running = makeDetail([makeVersion(1)], {
      generation_state: 'running',
      generation_progress: { done: 0, total: 1 },
    });
    const api = setup(() => {
      if (!revised) return jsonResponse(makeDetail());
      pollsAfterRevise += 1;
      return jsonResponse(pollsAfterRevise < 2 ? running : makeDetail([makeVersion(1), revisedVersion]));
    });
    api.on('POST', `${DETAIL_PATH}/revise`, () => {
      revised = true;
      return jsonResponse(
        makeSummary({ generation_state: 'running', generation_progress: { done: 0, total: 1 } }),
        { status: 202 },
      );
    });
    const { user } = renderPage();
    await waitForEditor();

    const box = screen.getByTestId('revision-box');
    await user.click(within(box).getByRole('button', { name: 'Átdolgozás indítása' }));
    expect(await within(box).findByText('Adja meg, mit módosítson az MI.')).toBeInTheDocument();
    expect(api.callsTo('POST', `${DETAIL_PATH}/revise`)).toHaveLength(0);

    await enterText(user, within(box).getByLabelText(/Visszajelzés az MI-nek/), 'A tényállás legyen tömörebb.');
    await user.click(within(box).getByRole('checkbox', { name: 'Tényállás' }));
    await user.click(within(box).getByRole('button', { name: 'Átdolgozás indítása' }));

    await waitFor(() => expect(api.callsTo('POST', `${DETAIL_PATH}/revise`)).toHaveLength(1));
    expect(api.callsTo('POST', `${DETAIL_PATH}/revise`)[0]!.body).toEqual({
      feedback: 'A tényállás legyen tömörebb.',
      section_keys: ['tenyallas'],
    });
    const banner = await screen.findByTestId('generation-banner');
    expect(banner).toHaveTextContent('Átdolgozás folyamatban');
    expect(banner).toHaveTextContent('0 / 1 szakasz elkészült.');
    expect(screen.getByTestId('revise-disabled')).toHaveTextContent('Generálás vagy átdolgozás folyamatban.');
    expect(screen.getByRole('button', { name: 'Szerkesztés' })).toBeDisabled();

    await act(async () => {
      await vi.advanceTimersByTimeAsync(2_100);
    });
    await act(async () => {
      await vi.advanceTimersByTimeAsync(2_100);
    });
    expect(await screen.findByText('Elkészült az új verzió (v2).')).toBeInTheDocument();
    await waitFor(() => expect(screen.queryByTestId('generation-banner')).not.toBeInTheDocument());
    const items = within(screen.getByTestId('version-history')).getAllByTestId('version-item');
    expect(items).toHaveLength(2);
    expect(within(items[0]!).getByText('MI-átdolgozás')).toBeInTheDocument();
    expect(within(items[0]!).getByTestId('version-feedback')).toHaveTextContent('A tényállás legyen tömörebb.');
    expect(within(items[0]!).getByText('Aktuális')).toBeInTheDocument();
    expect(within(items[0]!).getByText(new RegExp(`^${LAWYER_REF.full_name} · `))).toBeInTheDocument();
    expect(within(items[1]!).getByText('MI-generálás')).toBeInTheDocument();
    expect(paragraphs()).toHaveLength(4);
  });

  it('says before the click that the AI budget is used up: Start revision is disabled, feedback can be written', async () => {
    const paused = 'Az MI-funkciók szünetelnek, amíg egy adminisztrátor meg nem emeli az iroda MI-költségkeretét.';
    const api = setup(makeDetail());
    const { user } = renderPage('', CASE_ID, makeMe({ firm: makeFirm({ ai_available: false }) }));
    await waitForEditor();
    const box = screen.getByTestId('revision-box');
    expect(within(box).getByTestId('ai-paused-notice')).toHaveTextContent(paused);
    const start = within(box).getByRole('button', { name: 'Átdolgozás indítása' });
    expect(start).toHaveAttribute('aria-disabled', 'true');

    await enterText(user, within(box).getByLabelText(/Visszajelzés az MI-nek/), 'A tényállás legyen tömörebb.');
    expect(within(box).getByLabelText(/Visszajelzés az MI-nek/)).toHaveValue('A tényállás legyen tömörebb.');
    await user.click(start);
    expect(api.callsTo('POST', `${DETAIL_PATH}/revise`)).toHaveLength(0);
    await user.hover(start);
    expect(await screen.findByRole('tooltip')).toHaveTextContent(paused);
  });

  it('disables Start revision after a 402 ai_budget_exceeded without a reload', async () => {
    const api = setup(makeDetail());
    api.on('POST', `${DETAIL_PATH}/revise`, () => errorResponse(402, 'ai_budget_exceeded'));
    api.on('GET', '/api/auth/me', makeMe({ firm: makeFirm({ ai_available: false }) }));
    const { user } = renderPage();
    await waitForEditor();
    const box = screen.getByTestId('revision-box');
    await enterText(user, within(box).getByLabelText(/Visszajelzés az MI-nek/), 'A tényállás legyen tömörebb.');
    await user.click(within(box).getByRole('button', { name: 'Átdolgozás indítása' }));

    expect(await within(box).findByTestId('ai-paused-notice')).toBeInTheDocument();
    expect(within(box).getByRole('button', { name: 'Átdolgozás indítása' })).toHaveAttribute('aria-disabled', 'true');
    expect(within(box).getByText(/havi MI-költségkerete elfogyott/)).toBeInTheDocument();
    expect(api.callsTo('GET', '/api/auth/me')).toHaveLength(1);
  });

  it('shows the failure of the last revision with the translated error code', async () => {
    setup(makeDetail([makeVersion(1)], { generation_state: 'failed', generation_error_code: 'ai_refused' }));
    renderPage();
    await waitForEditor();
    const failed = screen.getByTestId('generation-failed');
    expect(failed).toHaveTextContent('Az MI-modell elutasította a kérés teljesítését.');
    expect(failed).toHaveTextContent('A korábbi verzió változatlanul megmaradt');
  });
});

describe('DraftEditorPage – versions, diff, status and export', () => {
  it('compares two versions word by word (insertions green, deletions struck through)', async () => {
    const v1 = makeVersion(1);
    const api = setup(makeDetail([v1, secondVersion()]));
    api.on('GET', `${VERSIONS_PATH}/1`, v1);
    const { user } = renderPage();
    await waitForEditor();

    await user.click(screen.getByRole('button', { name: 'Összehasonlítás' }));
    const dialog = await screen.findByRole('dialog', { name: 'Verziók összehasonlítása' });
    expect(within(dialog).getByLabelText('Régebbi verzió')).toHaveValue('1');
    expect(within(dialog).getByLabelText('Újabb verzió')).toHaveValue('2');
    const diff = await within(dialog).findByTestId('version-diff');
    // Only changed sections are listed by default.
    const sections = within(diff).getAllByTestId('diff-section');
    expect(sections).toHaveLength(1);
    expect(sections[0]).toHaveAttribute('data-status', 'changed');
    expect(within(sections[0]!).getByText('Tényállás')).toBeInTheDocument();
    const inserted = [...sections[0]!.querySelectorAll('ins[data-diff="added"]')].map((node) => node.textContent ?? '');
    const deleted = [...sections[0]!.querySelectorAll('del[data-diff="removed"]')].map((node) => node.textContent ?? '');
    expect(inserted.join('').trim()).toBe('írásban');
    expect(deleted.join('')).toContain('Az alperes a teljesítést nem vitatta.');
    expect(within(diff).getByTestId('diff-summary')).toHaveTextContent('1 szó beszúrva');

    await user.click(within(dialog).getByRole('checkbox', { name: 'Csak a módosult szakaszok' }));
    expect(within(diff).getAllByTestId('diff-section')).toHaveLength(2);
  });

  it('downloads the Word export of the displayed version from the export endpoint', async () => {
    const api = setup(makeDetail([makeVersion(1), secondVersion()]));
    api.on('GET', `${VERSIONS_PATH}/1/export.docx`, () => new Response('should not be requested', { status: 500 }));
    api.on(
      'GET',
      `${VERSIONS_PATH}/2/export.docx`,
      () =>
        new Response('PK', {
          status: 200,
          headers: {
            'Content-Type': 'application/vnd.openxmlformats-officedocument.wordprocessingml.document',
            'Content-Disposition': 'attachment; filename="fizetesi_felszolitas_v2.docx"',
          },
        }),
    );
    const urlApi = URL as unknown as { createObjectURL?: unknown; revokeObjectURL?: unknown };
    urlApi.createObjectURL = vi.fn(() => 'blob:verdictum-test');
    urlApi.revokeObjectURL = vi.fn();
    const downloads: string[] = [];
    vi.spyOn(HTMLAnchorElement.prototype, 'click').mockImplementation(function (this: HTMLAnchorElement) {
      downloads.push(this.download);
    });

    const { user } = renderPage();
    await waitForEditor();
    await user.click(screen.getByRole('button', { name: 'Exportálás Word-be' }));
    await waitFor(() => expect(downloads).toEqual(['fizetesi_felszolitas_v2.docx']));
    expect(api.callsTo('GET', `${VERSIONS_PATH}/2/export.docx`)).toHaveLength(1);
    expect(api.callsTo('GET', `${VERSIONS_PATH}/1/export.docx`)).toHaveLength(0);
  });

  it('lets editors move between draft and in review, but only owners finalise', async () => {
    const api = setup(makeDetail(), 'editor');
    api.on('PATCH', DETAIL_PATH, () => jsonResponse(makeSummary({ status: 'in_review' })));
    const { user } = renderPage();
    await waitForEditor();
    const select = await screen.findByLabelText('Állapot');
    expect(within(select).getByRole('option', { name: 'Végleges' })).toBeDisabled();
    expect(within(select).getByRole('option', { name: 'Felülvizsgálat alatt' })).toBeEnabled();
    expect(screen.getByText('Véglegesíteni és a végleges tervezetet visszanyitni csak az ügy tulajdonosa tudja.')).toBeInTheDocument();
    await user.selectOptions(select, 'in_review');
    await waitFor(() => expect(api.callsTo('PATCH', DETAIL_PATH)).toHaveLength(1));
    expect(api.callsTo('PATCH', DETAIL_PATH)[0]!.body).toEqual({ status: 'in_review' });
  });

  it('asks the owner to confirm before finalising', async () => {
    let detail = makeDetail();
    const api = setup(() => jsonResponse(detail), 'owner');
    api.on('PATCH', DETAIL_PATH, () => {
      detail = { ...detail, status: 'final' };
      return jsonResponse(makeSummary({ status: 'final' }));
    });
    const { user } = renderPage();
    await waitForEditor();
    const select = await screen.findByLabelText('Állapot');
    await waitFor(() => expect(within(select).getByRole('option', { name: 'Végleges' })).toBeEnabled());
    await user.selectOptions(select, 'final');
    const dialog = await screen.findByRole('dialog', { name: 'Véglegesíti a tervezetet?' });
    expect(api.callsTo('PATCH', DETAIL_PATH)).toHaveLength(0);
    await user.click(within(dialog).getByRole('button', { name: 'Véglegesítés' }));
    await waitFor(() => expect(api.callsTo('PATCH', DETAIL_PATH)).toHaveLength(1));
    expect(api.callsTo('PATCH', DETAIL_PATH)[0]!.body).toEqual({ status: 'final' });
    expect(await screen.findByTestId('draft-final-notice')).toBeInTheDocument();
  });

  it('renames the draft inline', async () => {
    let detail = makeDetail();
    const api = setup(() => jsonResponse(detail));
    api.on('PATCH', DETAIL_PATH, (request) => {
      const { title } = request.body as { title: string };
      detail = { ...detail, title };
      return jsonResponse(makeSummary({ title }));
    });
    const { user } = renderPage();
    await waitForEditor();
    await user.click(screen.getByRole('button', { name: 'Cím szerkesztése' }));
    const input = screen.getByLabelText('A tervezet címe');
    await user.clear(input);
    await enterText(user, input, '  Új cím  ');
    await user.keyboard('{Enter}');
    await waitFor(() => expect(api.callsTo('PATCH', DETAIL_PATH)).toHaveLength(1));
    expect(api.callsTo('PATCH', DETAIL_PATH)[0]!.body).toEqual({ title: 'Új cím' });
    expect(await screen.findByRole('heading', { level: 2, name: 'Új cím' })).toBeInTheDocument();
  });
});

describe('DraftEditorPage – sources of a deleted document (OB-3)', () => {
  // The handover minutes were deleted from the case after the draft was written; two paragraphs cite them.
  const HANDOVER = makeDocument({ id: 'd0c00000-0000-4000-8000-0000000000a2', case_id: CASE_ID });
  const handover = makeSource({
    ref: 'S2',
    chunk_id: 'c4a00000-0000-4000-8000-0000000000a2',
    document_id: HANDOVER.id,
    filename: '02_atadas_atveteli_jegyzokonyv.docx',
    quote: 'a hibákat a vállalkozó 2026. május 31-ig kijavítja',
    label: '2. blokk',
  });
  const deletedChip = /^Forrás megnyitása \(a dokumentumot törölték\): 02_atadas/;

  function citingHandover(versionNo = 1): DraftVersion {
    const sections = [
      makeSection({
        key: 'tenyallas',
        title: 'Tényállás',
        paragraphs: [
          makeParagraph({ id: 'p-00000011' }),
          makeParagraph({ id: 'p-00000012', text: 'A hibák kijavításának határideje lejárt.', sources: [handover] }),
          makeParagraph({ id: 'p-00000013', text: 'A díjat nem fizették meg.', sources: [makeSource(), handover] }),
        ],
      }),
    ];
    return makeVersion(versionNo, { content: makeContent(sections) });
  }

  it('greys their chips, notes them in the review panel and shows the stored quote in the drawer', async () => {
    const api = setup(makeDetail([citingHandover()]));
    const { user } = renderPage();
    await waitForEditor();

    const deletedChips = await screen.findAllByRole('button', { name: deletedChip });
    expect(deletedChips).toHaveLength(2);
    for (const chip of deletedChips) expect(chip).toHaveAttribute('data-deleted', 'true');
    // The chips of the documents still in the case are unchanged.
    const keptChips = screen.getAllByRole('button', { name: /^Forrás megnyitása: 01_vallalkozasi/ });
    expect(keptChips).toHaveLength(2);
    for (const chip of keptChips) expect(chip).not.toHaveAttribute('data-deleted');
    expect(screen.getByTestId('deleted-sources')).toHaveTextContent(
      'A verzió elkészülte óta az ügyből törölt dokumentumra hivatkozó bekezdések: 2. Ezek forrásainál csak a tárolt ' +
        'idézet látható, a hivatkozott szakaszok már nem léteznek.',
    );
    // The version's own counters stay as they were.
    expect(screen.getByTestId('review-supported')).toHaveTextContent('3');
    expect(screen.getByTestId('review-flagged')).toHaveTextContent('0');
    // One document list, no extra request.
    expect(api.callsTo('GET', DOCUMENTS_PATH)).toHaveLength(1);

    await user.click(deletedChips[0]!);
    const deleted = await screen.findByTestId('document-deleted');
    expect(within(deleted).getByTestId('stored-quote')).toHaveTextContent(handover.quote);
    expect(within(deleted).getByTestId('deleted-badge')).toHaveTextContent('Dokumentum törölve');
    expect(api.callsTo('GET', /^\/api\/chunks\//)).toHaveLength(0);
  });

  it('marks nothing and asks for no second list when every cited document is in the case', async () => {
    const api = setup(makeDetail([citingHandover()]));
    api.on('GET', DOCUMENTS_PATH, () => jsonResponse([CONTRACT, HANDOVER]));
    renderPage();
    await waitForEditor();
    await waitFor(() => expect(api.callsTo('GET', DOCUMENTS_PATH)).toHaveLength(1));
    await waitFor(() => expect(screen.getAllByRole('button', { name: /^Forrás megnyitása: / })).toHaveLength(4));
    expect(screen.queryByRole('button', { name: deletedChip })).not.toBeInTheDocument();
    expect(screen.queryByTestId('deleted-sources')).not.toBeInTheDocument();
    expect(api.callsTo('GET', DOCUMENTS_PATH)).toHaveLength(1);
  });

  it('loads a document list older than the shown version again before it calls a document deleted', async () => {
    // The list was loaded before the older version arrived; the handover minutes are missing from it only because
    // they were uploaded after it was loaded.
    const v1 = citingHandover(1);
    const api = setup(makeDetail([v1, secondVersion()]));
    let listCalls = 0;
    let firstListServed: () => void = () => undefined;
    const firstList = new Promise<void>((resolve) => {
      firstListServed = resolve;
    });
    api.on('GET', DOCUMENTS_PATH, () => {
      listCalls += 1;
      if (listCalls === 1) firstListServed();
      return jsonResponse(listCalls === 1 ? [CONTRACT] : [CONTRACT, HANDOVER]);
    });
    // The version arrives only after the first list (however slow the test machine is).
    api.on('GET', `${VERSIONS_PATH}/1`, async () => {
      await firstList;
      await new Promise((resolve) => setTimeout(resolve, 50));
      return jsonResponse(v1);
    });
    renderPage('?v=1');
    await screen.findByTestId('older-version-notice');
    await waitFor(() => expect(paragraphs()).toHaveLength(3));
    await vi.waitFor(() => expect(listCalls).toBe(2));
    await waitFor(() => expect(screen.getAllByRole('button', { name: /^Forrás megnyitása: / })).toHaveLength(4));
    expect(screen.queryByRole('button', { name: deletedChip })).not.toBeInTheDocument();
    expect(screen.queryByTestId('deleted-sources')).not.toBeInTheDocument();
  });

  it('keeps every chip as it was while the document list is unavailable', async () => {
    const api = setup(makeDetail([citingHandover()]));
    api.on('GET', DOCUMENTS_PATH, () => errorResponse(500, 'internal_error'));
    renderPage();
    await waitForEditor();
    await waitFor(() => expect(api.callsTo('GET', DOCUMENTS_PATH)).toHaveLength(1));
    expect(screen.getAllByRole('button', { name: /^Forrás megnyitása: / })).toHaveLength(4);
    expect(screen.queryByRole('button', { name: deletedChip })).not.toBeInTheDocument();
    expect(screen.queryByTestId('deleted-sources')).not.toBeInTheDocument();
  });
});

describe('DraftEditorPage – export', () => {
  it('keeps the single Word export button for a Hungarian firm', async () => {
    const api = setup(makeDetail());
    api.on(
      'GET',
      `${VERSIONS_PATH}/1/export.docx`,
      () =>
        new Response('PK', {
          status: 200,
          headers: {
            'Content-Type': 'application/vnd.openxmlformats-officedocument.wordprocessingml.document',
            'Content-Disposition': 'attachment; filename="Fizetesi_felszolitas_v1.docx"',
          },
        }),
    );
    const downloads: string[] = [];
    vi.spyOn(HTMLAnchorElement.prototype, 'click').mockImplementation(function (this: HTMLAnchorElement) {
      downloads.push(this.download);
    });
    const { user } = renderPage();
    await waitForEditor();
    expect(screen.queryByTestId('draft-export-menu')).not.toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: 'Exportálás Word-be' }));
    await waitFor(() => expect(downloads).toEqual(['Fizetesi_felszolitas_v1.docx']));
    const calls = api.callsTo('GET', `${VERSIONS_PATH}/1/export.docx`);
    expect(calls.map((call) => call.url.search)).toEqual(['']); // the review copy, as before
  });

  it('offers an India-profile firm the export menu, and checks the open points before the filing copy', async () => {
    const api = setup(makeDetail());
    api.on('GET', '/api/meta', makeMeta({ pdf_export: true }));
    const { user } = renderPage('', CASE_ID, makeMe({ firm: makeIndiaFirm() }));
    await waitForEditor();
    expect(screen.queryByRole('button', { name: 'Exportálás Word-be' })).not.toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: 'Exportálás' }));
    const filingPdf = (): HTMLElement => screen.getByRole('menuitem', { name: 'Benyújtási példány (PDF)' });
    await waitFor(() => expect(filingPdf()).not.toHaveAttribute('aria-disabled')); // once the meta has arrived
    await user.click(filingPdf());
    const dialog = await screen.findByRole('dialog', { name: 'A benyújtási példány letöltése előtt' });
    expect(within(dialog).getByTestId('filing-check-missing')).toHaveTextContent('a kijavítás határideje');
    expect(api.callsTo('GET', /\/export\.pdf/)).toHaveLength(0);
  });
});
