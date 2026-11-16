/**
 * Journeys 30 to 32: cases and the case team, in firm A (Kovács & Társai, the Hungarian demo firm).
 *
 * - 30: firm A's lawyer creates a case on *Cases > New case* (refused while the required fields are
 *   empty, nothing sent), sees it on its overview, edits its details (nothing to save without a
 *   change, an emptied title refused, only the changed fields sent), closes, reopens and archives it
 *   through the status field and finds it each time under the matching status filter of the case list,
 *   searches the list by case number, client and title (a term that matches nothing gives the empty
 *   state with *Clear filters*), and deletes the case: it is gone from the list and the API, and its
 *   old address shows "Case not found".
 * - 31: the lawyer adds firm A's assistant to a case of the run as a viewer, then makes them an
 *   editor, then removes them, on the Members tab. At each stage the assistant's own browser shows
 *   what the role allows (viewer: no upload, the analysis and drafts read-only, no management; editor:
 *   the upload area, still no deletion and no management) and the API agrees (403 for what the role
 *   may not do); the assistant's case list holds only the cases they belong to, and once removed the
 *   case is "not found" for them (404). The last owner cannot give up the owner role (409). Added
 *   again as a viewer, the assistant leaves the case with *Leave the case* and loses it the same way.
 * - 32: two cases of access the role decides. The assistant, a viewer of the sample case, opens its
 *   seeded statement of claim: they can read it, show older versions and compare them, but they get
 *   no editing, no revision, no status change and no Word export. The API refuses each (403) on a
 *   draft of a case of the run that the assistant views (firm A's lawyer writes it), so that a
 *   regression of the role checks could change only that draft, never the seeded one.
 *   Firm A's admin, who is not a member of a case of the run, sees its details but not its content
 *   (the member-only tabs are locked, the API answers 404), adds themselves as a viewer (audited as a
 *   self-addition) and then reads the documents.
 *
 * Data: each journey works on cases it creates (unique names) and deletes them at the end; the
 * deletion is kept with `deferCleanup`, so the file's `afterEach` makes it after a failure or a
 * timeout too. 32 only reads the sample case. Every test signs out at the end.
 *
 * Limits: AI work only in 32: the lawyer's draft (one AI request) and the assistant's refused revision
 * start, which counts one AI request of the assistant (the rate limit is checked before the role);
 * uploads: 31 one of the lawyer's and one of the assistant's, 32 one of the lawyer's.
 */
import type { Locator, Page } from '@playwright/test';
import { CONTENT_TIMEOUT } from '../support/app';
import { CONTRACT_FILE, SAMPLE_CASE_REFERENCE } from '../support/demo';
import { tr } from '../support/i18n';
import {
  api,
  apiJson,
  apiResponse,
  type CaseDetail,
  type CaseSummary,
  caseTab,
  closePage,
  documentRow,
  expect,
  failOnRateLimit,
  formField,
  mainNavigation,
  me,
  newSignedInPage,
  nextFrames,
  notificationWith,
  openCase,
  pageHeading,
  recordRequests,
  runDeferredCleanups,
  selectCaseTab,
  signInAs,
  taxonomy,
  taxonomyLabel,
  test,
  trySignOut,
  uniqueName,
  uploadDocument,
} from './support';
import {
  caseWithDocuments,
  cleanUpNow,
  confirmDialog,
  deferCaseDeletion,
  dialogNamed,
  FIRM_A_ADMIN,
  FIRM_A_ASSISTANT,
  FIRM_A_LAWYER,
  PAYMENT_DEMAND_TEMPLATE,
  startDraft,
  templateNamed,
  waitForDraft,
} from './support-g3';

const CASE_PATH = /\/cases\/([0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12})$/;

/** The case list of the page's account, filtered as the case list does it (`GET /api/cases`). */
async function listCases(page: Page, query: Record<string, string> = {}): Promise<CaseSummary[]> {
  const params = new URLSearchParams({ limit: '50', ...query });
  return (await apiJson<{ items: CaseSummary[] }>(page, `/api/cases?${params.toString()}`)).items;
}

/** The rows of the case list table. */
function caseRows(page: Page): Locator {
  return page.getByTestId('case-row');
}

/** The case list's row of the case titled `title`. */
function caseRow(page: Page, title: string): Locator {
  return caseRows(page).filter({ has: page.getByRole('link', { name: title, exact: true }) });
}

/** Picks the option `option` of the Mantine select `name` (a combobox) in `scope`. */
async function chooseOption(page: Page, scope: Locator, name: string, option: string): Promise<void> {
  const select = scope.getByRole('combobox', { name, exact: true });
  await select.click();
  const listbox = page.getByRole('listbox').filter({ visible: true });
  await expect(listbox).toHaveCount(1);
  await listbox.getByRole('option', { name: option, exact: true }).click();
  await expect(listbox).toHaveCount(0);
  await expect(select).toHaveValue(option);
}

/** Opens *Edit details* on the case overview and returns the dialog. */
async function openEditDialog(page: Page): Promise<Locator> {
  await page.getByRole('button', { name: tr('cases:overview.edit'), exact: true }).click();
  const dialog = dialogNamed(page, tr('cases:overview.edit_title'));
  await expect(dialog).toBeVisible();
  return dialog;
}

/**
 * Sets the case status in the edit dialog and saves; expects the `PATCH` to send only the status and
 * the header's status badge to follow.
 */
async function changeStatus(page: Page, caseId: string, status: 'open' | 'closed' | 'archived'): Promise<void> {
  const dialog = await openEditDialog(page);
  await dialog.getByRole('combobox', { name: tr('cases:fields.status'), exact: true }).selectOption(status);
  const [patched] = await Promise.all([
    apiResponse(page, 'PATCH', `/api/cases/${caseId}`),
    dialog.getByRole('button', { name: tr('actions.save'), exact: true }).click(),
  ]);
  expect(patched.status(), `PATCH /api/cases/${caseId} (status ${status})`).toBe(200);
  expect(patched.request().postDataJSON()).toEqual({ status });
  await expect(dialog).toBeHidden();
  await expect(page.getByTestId('case-details').locator(`[data-status="${status}"]`)).toHaveText(
    tr(`status.${status}`),
  );
}

/** The case list with `q` typed into its search box (debounced into the address) and the status filter `status`. */
async function searchCases(page: Page, q: string, status: 'open' | 'closed' | 'archived' | 'all'): Promise<void> {
  if (new URL(page.url()).pathname !== '/cases') {
    await mainNavigation(page).getByRole('link', { name: tr('nav.cases'), exact: true }).click();
  }
  await expect(pageHeading(page, tr('cases:title'))).toBeVisible({ timeout: CONTENT_TIMEOUT });
  const search = page.getByRole('searchbox', { name: tr('cases:list.search_label'), exact: true });
  await search.fill(q);
  // The search is debounced into the address (`?q=`), which drives the list.
  await expect.poll(() => new URL(page.url()).searchParams.get('q'), { message: 'the search in the address' }).toBe(
    q.trim(),
  );
  const filter = page.getByRole('radiogroup', { name: tr('cases:list.status_filter'), exact: true });
  const option = status === 'all' ? tr('cases:list.status_all') : tr(`status.${status}`);
  await filter.getByText(option, { exact: true }).click();
  await expect(filter.getByRole('radio', { name: option, exact: true })).toBeChecked();
  if (status === 'open') await expect(page).not.toHaveURL(/[?&]status=/);
  else await expect(page).toHaveURL(new RegExp(`[?&]status=${status}(&|$)`));
}

test.afterEach(({ browser }) => runDeferredCleanups(browser));

// ---------------------------------------------------------------------------------------------
// 30 Case lifecycle and the case list
// ---------------------------------------------------------------------------------------------

test('30 case lifecycle and the case list', async ({ page }) => {
  const CLEANUP = '30 case';
  await signInAs(page, FIRM_A_LAWYER);
  try {
    const items = await taxonomy(page);
    const [typeA, typeB] = items.case_types;
    const [stageA] = items.procedural_stages;
    if (!typeA || !typeB || !stageA) throw new Error('Firm A needs two case types and a procedural stage');
    const stamp = uniqueName('e2e30');
    const title = `E2E lifecycle ${stamp}`;
    const reference = `E2E/${stamp}`;
    const client = `Client ${stamp} Kft.`;
    const opposing = `Opponent ${stamp} Zrt.`;
    const description = `Created by journey 30 (${stamp}).`;
    let caseId = '';

    await test.step('create a case: refused while incomplete, then created and opened', async () => {
      await mainNavigation(page).getByRole('link', { name: tr('nav.cases'), exact: true }).click();
      await expect(pageHeading(page, tr('cases:title'))).toBeVisible({ timeout: CONTENT_TIMEOUT });
      const created = recordRequests(page, 'POST', '/api/cases');
      await page.getByRole('button', { name: tr('cases:new_case'), exact: true }).first().click();
      const dialog = dialogNamed(page, tr('cases:create.title'));
      await expect(dialog).toBeVisible();
      const submit = dialog.getByRole('button', { name: tr('cases:create.submit'), exact: true });

      // Negative: the required fields are checked in the form; nothing reaches the API.
      await submit.click();
      await expect(dialog.getByText(tr('cases:validation.required'), { exact: true })).toBeVisible();
      await expect(dialog.getByText(tr('cases:validation.select_required'), { exact: true })).toHaveCount(2);
      await nextFrames(page);
      expect(created, 'an incomplete case was sent to the server').toEqual([]);

      await formField(dialog, tr('cases:fields.title')).fill(title);
      await chooseOption(page, dialog, tr('cases:fields.case_type'), taxonomyLabel(typeA));
      await chooseOption(page, dialog, tr('cases:fields.procedural_stage'), taxonomyLabel(stageA));
      await formField(dialog, tr('cases:fields.reference_no')).fill(reference);
      await formField(dialog, tr('cases:fields.client_name')).fill(client);
      await formField(dialog, tr('cases:fields.opposing_party')).fill(opposing);
      await formField(dialog, tr('cases:fields.description')).fill(description);
      await expect(dialog.getByText(tr('cases:validation.required'), { exact: true })).toHaveCount(0);
      const [response] = await Promise.all([apiResponse(page, 'POST', '/api/cases'), submit.click()]);
      expect(response.status(), 'POST /api/cases').toBe(201);
      const body = (await response.json()) as CaseDetail;
      caseId = body.id;
      deferCaseDeletion(CLEANUP, FIRM_A_LAWYER, caseId, `the case "${title}"`);
      await expect(notificationWith(page, tr('cases:create.success'))).toBeVisible();
      await expect(page).toHaveURL(CASE_PATH);
      expect(CASE_PATH.exec(new URL(page.url()).pathname)?.[1]).toBe(caseId);
    });

    await test.step('the overview shows the case as entered, with the creator as its owner', async () => {
      await expect(pageHeading(page, title)).toBeVisible({ timeout: CONTENT_TIMEOUT });
      await expect(page.getByTestId('my-role')).toHaveText(
        tr('cases:detail.my_role', { role: tr('case_roles.owner') }),
      );
      const details = page.getByTestId('case-details');
      for (const value of [title, reference, client, opposing, taxonomyLabel(typeA), taxonomyLabel(stageA)]) {
        await expect(details.getByText(value, { exact: true })).toBeVisible();
      }
      await expect(details.locator('[data-status="open"]')).toHaveText(tr('status.open'));
      await expect(page.getByText(description, { exact: true })).toBeVisible();
      for (const key of ['documents', 'analyses', 'questions', 'drafts']) {
        await expect(page.getByTestId(`count-${key}`)).toContainText('0');
      }
      // The workflow starts with the documents.
      const workflow = page.getByTestId('workflow-progress');
      await expect(workflow.locator('[data-step="documents"]')).toHaveAttribute('data-state', 'next');
      await expect(workflow.locator('[data-step="draft"]')).toHaveAttribute('data-state', 'pending');
      const stored = await apiJson<CaseDetail>(page, `/api/cases/${caseId}`);
      expect(stored).toMatchObject({
        title,
        reference_no: reference,
        client_name: client,
        opposing_party: opposing,
        description,
        case_type: typeA.key,
        procedural_stage: stageA.key,
        status: 'open',
        my_role: 'owner',
        content_language: 'hu',
      });
      expect(stored.members.map((member) => [member.user.email, member.role])).toEqual([[FIRM_A_LAWYER, 'owner']]);
    });

    await test.step('edit the details: nothing to save, no empty title, then only the changes sent', async () => {
      const patches = recordRequests(page, 'PATCH', `/api/cases/${caseId}`);
      let dialog = await openEditDialog(page);
      const save = dialog.getByRole('button', { name: tr('actions.save'), exact: true });
      await save.click();
      await expect(dialog.getByRole('status')).toHaveText(tr('cases:overview.no_changes'));
      await formField(dialog, tr('cases:fields.title')).fill('   ');
      await save.click();
      await expect(dialog.getByText(tr('cases:validation.required'), { exact: true })).toBeVisible();
      await nextFrames(page);
      expect(patches, 'an unchanged or invalid case was sent').toEqual([]);
      await dialog.getByRole('button', { name: tr('actions.cancel'), exact: true }).click();
      await expect(dialog).toBeHidden();

      dialog = await openEditDialog(page);
      const newClient = `Renamed client ${stamp} Bt.`;
      await formField(dialog, tr('cases:fields.client_name')).fill(newClient);
      await chooseOption(page, dialog, tr('cases:fields.case_type'), taxonomyLabel(typeB));
      const [patched] = await Promise.all([
        apiResponse(page, 'PATCH', `/api/cases/${caseId}`),
        dialog.getByRole('button', { name: tr('actions.save'), exact: true }).click(),
      ]);
      expect(patched.status()).toBe(200);
      expect(patched.request().postDataJSON(), 'the edit sends only the changed fields').toEqual({
        client_name: newClient,
        case_type: typeB.key,
      });
      await expect(notificationWith(page, tr('cases:overview.saved'))).toBeVisible();
      await expect(dialog).toBeHidden();
      const details = page.getByTestId('case-details');
      await expect(details.getByText(newClient, { exact: true })).toBeVisible();
      await expect(details.getByText(taxonomyLabel(typeB), { exact: true })).toBeVisible();
      await expect(page.getByText(tr('cases:detail.client', { value: newClient }), { exact: false })).toBeVisible();
      expect(await apiJson<CaseDetail>(page, `/api/cases/${caseId}`)).toMatchObject({
        client_name: newClient,
        case_type: typeB.key,
        title,
      });
    });

    await test.step('close, reopen and archive: the status filter of the case list follows', async () => {
      await changeStatus(page, caseId, 'closed');
      await searchCases(page, reference, 'open');
      await expect(page.getByText(tr('cases:list.no_results'), { exact: true })).toBeVisible({
        timeout: CONTENT_TIMEOUT,
      });
      await searchCases(page, reference, 'closed');
      await expect(caseRows(page)).toHaveCount(1, { timeout: CONTENT_TIMEOUT });
      await expect(caseRow(page, title).locator('[data-status="closed"]')).toHaveText(tr('status.closed'));
      await searchCases(page, reference, 'all');
      await expect(caseRow(page, title)).toBeVisible({ timeout: CONTENT_TIMEOUT });
      expect((await listCases(page, { q: reference, status: 'open' })).map((item) => item.id)).toEqual([]);
      expect((await listCases(page, { q: reference, status: 'closed' })).map((item) => item.id)).toEqual([caseId]);

      // Reopened from the list: the row opens the case.
      await caseRow(page, title).getByRole('link', { name: title, exact: true }).click();
      await expect(pageHeading(page, title)).toBeVisible({ timeout: CONTENT_TIMEOUT });
      await changeStatus(page, caseId, 'open');
      await searchCases(page, reference, 'open');
      await expect(caseRows(page)).toHaveCount(1, { timeout: CONTENT_TIMEOUT });
      await expect(caseRow(page, title).locator('[data-status]')).toHaveCount(0); // open cases carry no badge

      await caseRow(page, title).getByRole('link', { name: title, exact: true }).click();
      await expect(pageHeading(page, title)).toBeVisible({ timeout: CONTENT_TIMEOUT });
      await changeStatus(page, caseId, 'archived');
      await searchCases(page, reference, 'archived');
      await expect(caseRows(page)).toHaveCount(1, { timeout: CONTENT_TIMEOUT });
      await expect(caseRow(page, title).locator('[data-status="archived"]')).toHaveText(tr('status.archived'));
      expect((await listCases(page, { q: reference, status: 'archived' })).map((item) => item.id)).toEqual([caseId]);
      // The filters live in the address: a reload keeps them.
      await page.reload();
      await expect(caseRows(page)).toHaveCount(1, { timeout: CONTENT_TIMEOUT });
      await expect(page.getByRole('searchbox', { name: tr('cases:list.search_label') })).toHaveValue(reference);
    });

    await test.step('search the list by client and title; no match gives the empty state', async () => {
      const client2 = (await apiJson<CaseDetail>(page, `/api/cases/${caseId}`)).client_name ?? '';
      await searchCases(page, client2, 'all');
      await expect(caseRows(page)).toHaveCount(1, { timeout: CONTENT_TIMEOUT });
      await expect(caseRow(page, title)).toBeVisible();
      // Case-insensitive, any part of the title.
      await searchCases(page, `LIFECYCLE ${stamp}`.toUpperCase(), 'all');
      await expect(caseRows(page)).toHaveCount(1, { timeout: CONTENT_TIMEOUT });
      await expect(caseRow(page, title)).toBeVisible();
      // Negative: a term no case has.
      await searchCases(page, `nomatch-${stamp}`, 'all');
      await expect(page.getByText(tr('cases:list.no_results'), { exact: true })).toBeVisible({
        timeout: CONTENT_TIMEOUT,
      });
      await expect(page.getByText(tr('cases:list.no_results_hint'), { exact: true })).toBeVisible();
      await page.getByRole('button', { name: tr('cases:list.clear_filters'), exact: true }).click();
      await expect(page.getByRole('searchbox', { name: tr('cases:list.search_label') })).toHaveValue('');
      await expect(page).not.toHaveURL(/[?&](q|status)=/);
      await expect(caseRows(page).first()).toBeVisible({ timeout: CONTENT_TIMEOUT });
    });

    await test.step('delete the case: gone from the list and the API, its address shows "not found"', async () => {
      await page.goto(`/cases/${caseId}`);
      await expect(pageHeading(page, title)).toBeVisible({ timeout: CONTENT_TIMEOUT });
      await page.getByRole('button', { name: tr('cases:overview.delete'), exact: true }).click();
      const dialog = dialogNamed(page, tr('cases:overview.delete_title'));
      await expect(dialog).toContainText(tr('cases:overview.delete_confirm', { title }));
      await expect(dialog).toContainText(tr('confirm.irreversible'));
      const [removed] = await Promise.all([
        apiResponse(page, 'DELETE', `/api/cases/${caseId}`),
        confirmDialog(page, tr('cases:overview.delete_title'), tr('cases:overview.delete')),
      ]);
      expect(removed.status()).toBe(204);
      await expect(notificationWith(page, tr('cases:overview.deleted'))).toBeVisible();
      await expect(page).toHaveURL(/\/cases$/);
      expect((await api(page, `/api/cases/${caseId}`)).status, 'GET of the deleted case').toBe(404);
      expect((await listCases(page, { q: reference, status: 'archived' })).length).toBe(0);
      await page.goto(`/cases/${caseId}`);
      await expect(page.getByText(tr('cases:detail.not_found_title'), { exact: true })).toBeVisible({
        timeout: CONTENT_TIMEOUT,
      });
      await expect(page.getByText(tr('cases:detail.not_found_text'), { exact: true })).toBeVisible();
      await page.getByRole('link', { name: tr('cases:detail.back_to_list'), exact: true }).click();
      await expect(pageHeading(page, tr('cases:title'))).toBeVisible({ timeout: CONTENT_TIMEOUT });
    });
  } finally {
    await cleanUpNow(page, CLEANUP);
    await trySignOut(page);
  }
});

// ---------------------------------------------------------------------------------------------
// 31 The case team: viewer, editor, removed
// ---------------------------------------------------------------------------------------------

/** The Members tab's row of the user `userId`. */
function memberRow(page: Page, userId: string): Locator {
  return page.locator(`[data-testid="member-row"][data-user-id="${userId}"]`);
}

/** Opens the case `caseId` on `tab` (full page load) and waits for its title and the selected tab. */
async function gotoCase(
  page: Page,
  caseId: string,
  title: string,
  tab?: 'documents' | 'analysis' | 'drafts' | 'members',
): Promise<void> {
  await page.goto(tab ? `/cases/${caseId}/${tab}` : `/cases/${caseId}`);
  await expect(pageHeading(page, title)).toBeVisible({ timeout: CONTENT_TIMEOUT });
  if (tab) await expect(caseTab(page, tab)).toHaveAttribute('aria-selected', 'true');
}

/** The number of documents of the case (`GET /api/cases/{id}/documents`). */
async function documentCount(page: Page, caseId: string): Promise<number> {
  return (await apiJson<unknown[]>(page, `/api/cases/${caseId}/documents`)).length;
}

/** The case is unknown to the page's account: the "not found" page, and 404 from the API. */
async function expectCaseNotFound(page: Page, caseId: string, documentId: string): Promise<void> {
  await page.goto(`/cases/${caseId}`);
  await expect(page.getByText(tr('cases:detail.not_found_title'), { exact: true })).toBeVisible({
    timeout: CONTENT_TIMEOUT,
  });
  expect((await api(page, `/api/cases/${caseId}`)).status, 'GET the case').toBe(404);
  expect((await api(page, `/api/cases/${caseId}/documents`)).status, 'GET its documents').toBe(404);
  expect((await api(page, `/api/documents/${documentId}`)).status, 'GET its document').toBe(404);
  expect((await listCases(page)).map((item) => item.id)).not.toContain(caseId);
}

test('31 case team: a viewer, then an editor, then removed', async ({ page, browser }) => {
  const CLEANUP = '31 case';
  await signInAs(page, FIRM_A_LAWYER);
  const assistantPage = await newSignedInPage(browser, FIRM_A_ASSISTANT);
  try {
    const assistant = await me(assistantPage);
    const lawyer = await me(page);
    const title = uniqueName('E2E team');
    const { case: created, documents } = await caseWithDocuments(page, CLEANUP, { title }, [CONTRACT_FILE]);
    const caseId = created.id;
    const contract = documents[0];
    if (!contract) throw new Error('The contract was not uploaded');
    const membersPath = `/api/cases/${caseId}/members`;
    const roleOf = (name: string): Locator =>
      page.getByRole('combobox', { name: tr('cases:members.role_label', { name }), exact: true });

    await test.step('the assistant sees only the cases they belong to, and may not create one', async () => {
      const theirs = await listCases(assistantPage);
      expect(theirs.length, 'the assistant is a member of seeded cases').toBeGreaterThan(0);
      expect(
        theirs.filter((item) => item.my_role === null).map((item) => item.reference_no),
        'cases listed to the assistant without a membership',
      ).toEqual([]);
      expect(theirs.map((item) => item.id)).not.toContain(caseId);
      await expectCaseNotFound(assistantPage, caseId, contract.id);
      await assistantPage.goto('/cases');
      await expect(pageHeading(assistantPage, tr('cases:title'))).toBeVisible({ timeout: CONTENT_TIMEOUT });
      await expect(caseRows(assistantPage)).toHaveCount((await listCases(assistantPage, { status: 'open' })).length);
      await expect(assistantPage.getByRole('button', { name: tr('cases:new_case'), exact: true })).toHaveCount(0);
      const refused = await api(assistantPage, '/api/cases', {
        method: 'POST',
        json: {
          title: uniqueName('E2E refused'),
          case_type: created.case_type,
          procedural_stage: created.procedural_stage,
        },
      });
      expect(refused.status, 'POST /api/cases as an assistant').toBe(403);
      expect(refused.code).toBe('forbidden');
    });

    await test.step('the owner adds the assistant as a viewer on the Members tab', async () => {
      await gotoCase(page, caseId, title, 'members');
      await expect(memberRow(page, lawyer.id)).toContainText(tr('cases:members.you'));
      const form = page.getByRole('form', { name: tr('cases:members.add_title'), exact: true });
      const add = form.getByRole('button', { name: tr('cases:members.add'), exact: true });
      await expect(add).toBeDisabled(); // no user chosen yet
      await chooseOption(page, form, tr('cases:members.user'), `${assistant.full_name} (${assistant.email})`);
      await form.getByRole('combobox', { name: tr('cases:members.role'), exact: true }).selectOption('viewer');
      const [added] = await Promise.all([apiResponse(page, 'POST', membersPath), add.click()]);
      expect(added.status(), 'POST /members').toBe(201);
      expect(added.request().postDataJSON()).toEqual({ user_id: assistant.id, role: 'viewer' });
      await expect(notificationWith(page, tr('cases:members.added', { name: assistant.full_name }))).toBeVisible();
      await expect(memberRow(page, assistant.id)).toBeVisible();
      await expect(roleOf(assistant.full_name)).toHaveValue('viewer');
      // Negative: a second membership is refused.
      const again = await api(page, membersPath, { method: 'POST', json: { user_id: assistant.id, role: 'editor' } });
      expect(again.status, 'adding the member twice').toBe(409);
      expect(again.code).toBe('already_member');
    });

    await test.step('as a viewer the assistant reads the case but changes nothing', async () => {
      const listed = (await listCases(assistantPage)).find((item) => item.id === caseId);
      expect(listed?.my_role).toBe('viewer');
      await gotoCase(assistantPage, caseId, title);
      await expect(assistantPage.getByTestId('my-role')).toHaveText(
        tr('cases:detail.my_role', { role: tr('case_roles.viewer') }),
      );
      await expect(assistantPage.getByRole('button', { name: tr('cases:overview.edit'), exact: true })).toHaveCount(0);
      await expect(assistantPage.getByRole('button', { name: tr('cases:overview.delete'), exact: true })).toHaveCount(
        0,
      );

      await selectCaseTab(assistantPage, 'documents');
      await expect(documentRow(assistantPage, CONTRACT_FILE)).toBeVisible({ timeout: CONTENT_TIMEOUT });
      await expect(assistantPage.getByRole('heading', { name: tr('documents:upload'), exact: true })).toHaveCount(0);
      await expect(
        assistantPage.getByRole('button', { name: tr('documents:list.download_label', { name: CONTRACT_FILE }) }),
      ).toBeVisible();
      await expect(
        assistantPage.getByRole('button', { name: tr('documents:list.delete_label', { name: CONTRACT_FILE }) }),
      ).toHaveCount(0);

      await selectCaseTab(assistantPage, 'analysis');
      await expect(assistantPage.getByTestId('read-only-notice')).toHaveText(tr('analysis:read_only'), {
        timeout: CONTENT_TIMEOUT,
      });
      await expect(assistantPage.getByTestId('run-analysis')).toHaveCount(0);
      await selectCaseTab(assistantPage, 'drafts');
      await expect(assistantPage.getByTestId('drafts-read-only')).toHaveText(tr('drafts:read_only'), {
        timeout: CONTENT_TIMEOUT,
      });
      await expect(assistantPage.getByRole('button', { name: tr('drafts:new_draft'), exact: true })).toHaveCount(0);
      await selectCaseTab(assistantPage, 'members');
      await expect(assistantPage.getByText(tr('cases:members.read_only'), { exact: true })).toBeVisible();
      await expect(
        memberRow(assistantPage, assistant.id).getByRole('button', { name: tr('cases:members.leave') }),
      ).toBeVisible();
      await expect(assistantPage.getByRole('form', { name: tr('cases:members.add_title') })).toHaveCount(0);

      // The API refuses what the role may not do (403, not 404: the case is visible to them).
      const upload = await uploadDocument(assistantPage, caseId, '04_levelezes.docx');
      expect(upload.status, 'an upload by a viewer').toBe(403);
      expect(upload.code).toBe('forbidden');
      const edit = await api(assistantPage, `/api/cases/${caseId}`, { method: 'PATCH', json: { title: 'x' } });
      expect(edit.status, 'editing the case as a viewer').toBe(403);
      const removeDocument = await api(assistantPage, `/api/documents/${contract.id}`, { method: 'DELETE' });
      expect(removeDocument.status, 'deleting a document as a viewer').toBe(403);
      expect(await documentCount(assistantPage, caseId), 'documents after the refused upload').toBe(1);
    });

    await test.step('made an editor: uploads allowed, deleting and managing still not', async () => {
      const [changed] = await Promise.all([
        apiResponse(page, 'PATCH', `${membersPath}/${assistant.id}`),
        roleOf(assistant.full_name).selectOption('editor'),
      ]);
      expect(changed.status(), 'PATCH the member').toBe(200);
      expect(changed.request().postDataJSON()).toEqual({ role: 'editor' });
      await expect(
        notificationWith(page, tr('cases:members.role_updated', { name: assistant.full_name })),
      ).toBeVisible();

      await gotoCase(assistantPage, caseId, title, 'documents');
      await expect(assistantPage.getByTestId('my-role')).toHaveText(
        tr('cases:detail.my_role', { role: tr('case_roles.editor') }),
      );
      await expect(assistantPage.getByRole('heading', { name: tr('documents:upload'), exact: true })).toBeVisible();
      await expect(
        assistantPage.getByRole('button', { name: tr('documents:list.delete_label', { name: CONTRACT_FILE }) }),
      ).toHaveCount(0);
      const upload = await uploadDocument(assistantPage, caseId, '04_levelezes.docx');
      expect(upload.status, 'an upload by an editor').toBe(201);
      await assistantPage.reload(); // the upload went through the API, not the page's upload queue
      await expect(documentRow(assistantPage, '04_levelezes.docx')).toBeVisible({ timeout: CONTENT_TIMEOUT });
      await selectCaseTab(assistantPage, 'analysis');
      await expect(assistantPage.getByTestId('run-analysis')).toBeVisible({ timeout: CONTENT_TIMEOUT });
      await expect(assistantPage.getByTestId('read-only-notice')).toHaveCount(0);
      await selectCaseTab(assistantPage, 'members');
      await expect(assistantPage.getByText(tr('cases:members.read_only'), { exact: true })).toBeVisible();
      const removeDocument = await api(assistantPage, `/api/documents/${contract.id}`, { method: 'DELETE' });
      expect(removeDocument.status, 'deleting a document as an editor').toBe(403);
      const addMember = await api(assistantPage, membersPath, {
        method: 'POST',
        json: { user_id: lawyer.id, role: 'viewer' },
      });
      expect(addMember.status, 'managing members as an editor').toBe(403);
      const edit = await api(assistantPage, `/api/cases/${caseId}`, { method: 'PATCH', json: { title: 'x' } });
      expect(edit.status, 'editing the case as an editor').toBe(403);
    });

    await test.step('the last owner cannot give up the owner role', async () => {
      // The page offers the only owner no lower role and no removal, with a hint (FU-42) ...
      const own = memberRow(page, lawyer.id);
      await expect(roleOf(lawyer.full_name)).toHaveValue('owner');
      for (const role of ['editor', 'viewer']) {
        await expect(roleOf(lawyer.full_name).locator(`option[value="${role}"]`), `the ${role} option`).toBeDisabled();
      }
      await expect(own.getByText(tr('cases:members.last_owner_hint'), { exact: true })).toBeVisible();
      const removeOwn = tr('cases:members.remove_label', { name: lawyer.full_name });
      await expect(own.getByRole('button', { name: removeOwn, exact: true })).toBeDisabled();
      // ... and the server still refuses a request that bypasses the page.
      const demoted = await api(page, `${membersPath}/${lawyer.id}`, { method: 'PATCH', json: { role: 'editor' } });
      expect(demoted.status, 'demoting the only owner').toBe(409);
      expect(demoted.code).toBe('last_owner');
      const removed = await api(page, `${membersPath}/${lawyer.id}`, { method: 'DELETE' });
      expect(removed.status, 'removing the only owner').toBe(409);
      expect(removed.code).toBe('last_owner');
      const stored = await apiJson<CaseDetail>(page, `/api/cases/${caseId}`);
      expect(stored.members.find((member) => member.user.id === lawyer.id)?.role).toBe('owner');
    });

    await test.step('the owner removes the assistant: the case is gone for them', async () => {
      await page.reload();
      await expect(memberRow(page, assistant.id)).toBeVisible({ timeout: CONTENT_TIMEOUT });
      const name = tr('cases:members.remove_label', { name: assistant.full_name });
      await memberRow(page, assistant.id).getByRole('button', { name, exact: true }).click();
      await expect(dialogNamed(page, tr('cases:members.remove'))).toContainText(
        tr('cases:members.remove_confirm', { name: assistant.full_name }),
      );
      const [removed] = await Promise.all([
        apiResponse(page, 'DELETE', `${membersPath}/${assistant.id}`),
        confirmDialog(page, tr('cases:members.remove'), tr('cases:members.remove')),
      ]);
      expect(removed.status()).toBe(204);
      await expect(notificationWith(page, tr('cases:members.removed', { name: assistant.full_name }))).toBeVisible();
      await expect(memberRow(page, assistant.id)).toHaveCount(0);
      await expectCaseNotFound(assistantPage, caseId, contract.id);
    });

    await test.step('added again as a viewer, the assistant leaves the case themselves', async () => {
      const added = await api(page, membersPath, { method: 'POST', json: { user_id: assistant.id, role: 'viewer' } });
      expect(added.status, 'adding the assistant again').toBe(201);
      await gotoCase(assistantPage, caseId, title, 'members');
      await memberRow(assistantPage, assistant.id)
        .getByRole('button', { name: tr('cases:members.leave'), exact: true })
        .click();
      await expect(dialogNamed(assistantPage, tr('cases:members.leave'))).toContainText(
        tr('cases:members.leave_confirm'),
      );
      const [left] = await Promise.all([
        apiResponse(assistantPage, 'DELETE', `${membersPath}/${assistant.id}`),
        confirmDialog(assistantPage, tr('cases:members.leave'), tr('cases:members.leave')),
      ]);
      expect(left.status()).toBe(204);
      await expect(notificationWith(assistantPage, tr('cases:members.left'))).toBeVisible();
      await expect(assistantPage).toHaveURL(/\/cases$/);
      await expectCaseNotFound(assistantPage, caseId, contract.id);
      const stored = await apiJson<CaseDetail>(page, `/api/cases/${caseId}`);
      expect(stored.members.map((member) => member.user.id)).toEqual([lawyer.id]);
    });
  } finally {
    await closePage(assistantPage);
    await cleanUpNow(page, CLEANUP);
    await trySignOut(page);
  }
});

// ---------------------------------------------------------------------------------------------
// 32 A viewer of a draft, and an administrator outside a case
// ---------------------------------------------------------------------------------------------

/** A row of `GET /api/cases/{id}/drafts`. */
interface DraftSummaryRow {
  id: string;
  title: string;
  status: string;
  current_version_no: number;
  generation_state: string;
}

/** An entry of `GET /api/admin/audit`. */
interface AuditRow {
  action: string;
  actor: { id: string } | null;
  target_id: string | null;
  case_id: string | null;
  details: Record<string, unknown> | null;
}

test('32 a viewer of a draft and an administrator outside a case', async ({ page, browser }) => {
  const CLEANUP = '32 case';
  await signInAs(page, FIRM_A_ASSISTANT);
  let admin: Page | null = null;
  let lawyerPage: Page | null = null;
  try {
    await test.step('the assistant, a viewer of the sample case, reads its statement of claim', async () => {
      const sample = await openCase(page, SAMPLE_CASE_REFERENCE, 'drafts');
      expect(sample.my_role, `the assistant's role in ${SAMPLE_CASE_REFERENCE}`).toBe('viewer');
      const drafts = await apiJson<DraftSummaryRow[]>(page, `/api/cases/${sample.id}/drafts`);
      // The seed's statement of claim has versions 1 (AI), 2 (AI revision) and 3 (manual edit).
      const draft = [...drafts].sort((a, b) => b.current_version_no - a.current_version_no)[0];
      if (!draft || draft.current_version_no < 2) throw new Error('The sample case has no draft with two versions');
      await expect(page.getByTestId('drafts-read-only')).toHaveText(tr('drafts:read_only'));
      await expect(page.getByRole('button', { name: tr('drafts:new_draft'), exact: true })).toHaveCount(0);
      await page.getByRole('link', { name: tr('drafts:list.open', { title: draft.title }), exact: true }).click();
      await expect(pageHeading(page, draft.title)).toBeVisible({ timeout: CONTENT_TIMEOUT });

      // Readable, with the viewer notice and none of the controls that change the draft.
      await expect(page.getByTestId('draft-viewer-notice')).toHaveText(tr('drafts:notices.viewer'));
      await expect(page.getByTestId('draft-section').first()).toBeVisible();
      for (const name of [tr('drafts:edit.start'), tr('drafts:export_docx'), tr('drafts:delete.button')]) {
        await expect(page.getByRole('button', { name, exact: true }), `the button "${name}"`).toHaveCount(0);
      }
      await expect(page.getByRole('button', { name: tr('drafts:title_field.edit'), exact: true })).toHaveCount(0);
      await expect(page.getByTestId('revision-box')).toHaveCount(0);
      await expect(page.getByTestId('draft-status-select')).toHaveCount(0);
      await expect(page.locator(`[data-status="${draft.status}"]`).first()).toHaveText(tr(`status.${draft.status}`));

      // Older versions and the comparison are open to a viewer.
      const history = page.getByTestId('version-history');
      await expect(history.getByTestId('version-item')).toHaveCount(draft.current_version_no);
      await page.getByRole('button', { name: tr('drafts:history.compare'), exact: true }).click();
      const diff = dialogNamed(page, tr('drafts:diff.title'));
      await expect(diff.getByTestId('diff-summary')).toBeVisible({ timeout: CONTENT_TIMEOUT });
      await expect(diff.getByRole('combobox', { name: tr('drafts:diff.to'), exact: true })).toHaveValue(
        String(draft.current_version_no),
      );
      await page.keyboard.press('Escape');
      await expect(diff).toBeHidden();
      const showFirst = tr('drafts:history.show', { version: 1, source: tr('drafts:source.ai_generate') });
      await history.getByRole('button', { name: showFirst, exact: true }).click();
      await expect(page.getByTestId('older-version-notice')).toContainText(
        tr('drafts:notices.older_text', { version: 1, current: draft.current_version_no }),
      );
    });

    // A case of the run (firm A's lawyer owns it): the API's refusals below are tried on its draft, which the
    // assistant views, so that a regression of the role checks could change only that draft, never the seeded
    // one. Step 3 uses the case as well.
    const owner = await newSignedInPage(browser, FIRM_A_LAWYER);
    lawyerPage = owner;
    const title = uniqueName('E2E outside');
    const { case: created } = await caseWithDocuments(owner, CLEANUP, { title }, [CONTRACT_FILE]);

    await test.step('the API refuses a viewer every change of a draft and its Word export (403)', async () => {
      const assistant = await me(page);
      const added = await api(owner, `/api/cases/${created.id}/members`, {
        method: 'POST',
        json: { user_id: assistant.id, role: 'viewer' },
      });
      expect(added.status, 'the assistant added as a viewer').toBe(201);
      const template = await templateNamed(owner, PAYMENT_DEMAND_TEMPLATE);
      const draftId = await startDraft(owner, created.id, template.id, uniqueName('e2e-viewer-draft'));
      const draft = await waitForDraft(owner, draftId, 1);

      // The draft is visible to the viewer, so the API answers 403, not 404.
      const base = `/api/drafts/${draftId}`;
      const visible = await api(page, base);
      expect(visible.status, 'the draft read by its viewer').toBe(200);
      const exported = await api(page, `${base}/versions/${draft.current_version_no}/export.docx`);
      expect(exported.status, 'the Word export as a viewer').toBe(403);
      const status = await api(page, base, { method: 'PATCH', json: { status: 'in_review' } });
      expect(status.status, 'a status change as a viewer').toBe(403);
      // A well-formed edit of the first paragraph (the body is validated before the role is checked).
      const section = draft.current?.content.sections.find((item) => item.paragraphs.length > 0);
      const paragraph = section?.paragraphs[0];
      if (!section || !paragraph) throw new Error('The draft has no paragraph');
      const edited = await api(page, `${base}/versions`, {
        method: 'POST',
        json: {
          base_version_no: draft.current_version_no,
          sections: [{ key: section.key, paragraphs: [{ id: paragraph.id, text: `${paragraph.text} (refused)` }] }],
        },
      });
      expect(edited.status, 'a manual edit as a viewer').toBe(403);
      const revised = await api(page, `${base}/revise`, { method: 'POST', json: { feedback: 'Refused.' } });
      failOnRateLimit('The refused revision start', 'ai', revised.status, revised.retryAfter);
      expect(revised.status, 'a revision as a viewer').toBe(403);
      const removed = await api(page, base, { method: 'DELETE' });
      expect(removed.status, 'deleting the draft as a viewer').toBe(403);
      const after = await apiJson<DraftSummaryRow>(owner, base);
      expect(after.current_version_no, 'the draft is unchanged').toBe(draft.current_version_no);
      expect(after.status).toBe(draft.status);
    });

    await test.step('an administrator who is not a member sees the case details, not its content', async () => {
      admin = await newSignedInPage(browser, FIRM_A_ADMIN);
      const adminAccount = await me(admin);

      // The case list shows every case of the firm to an administrator, this one without a role.
      await searchCases(admin, title, 'all');
      await expect(caseRow(admin, title)).toContainText(tr('cases:list.not_member'), { timeout: CONTENT_TIMEOUT });
      await caseRow(admin, title).getByRole('link', { name: title, exact: true }).click();
      await expect(pageHeading(admin, title)).toBeVisible({ timeout: CONTENT_TIMEOUT });
      await expect(admin.getByTestId('my-role')).toHaveText(tr('cases:detail.not_member_badge'));
      await expect(admin.getByTestId('non-member-notice')).toContainText(tr('cases:non_member.title'));
      await expect(admin.getByRole('button', { name: tr('cases:overview.edit'), exact: true })).toHaveCount(0);
      await expect(admin.getByTestId('workflow-progress')).toHaveCount(0);
      for (const tab of ['documents', 'analysis', 'qa', 'drafts'] as const) {
        await selectCaseTab(admin, tab);
        await expect(admin.getByText(tr('cases:non_member.content_locked'), { exact: true })).toBeVisible();
      }
      expect((await api(admin, `/api/cases/${created.id}`)).status, 'the case details').toBe(200);
      for (const path of ['documents', 'analyses', 'drafts', 'qa']) {
        expect((await api(admin, `/api/cases/${created.id}/${path}`)).status, `GET /${path} as a non-member`).toBe(404);
      }

      // "Add me to the case" on the Members tab: as a viewer, audited as a self-addition.
      await admin.getByRole('link', { name: tr('cases:non_member.go_to_members'), exact: true }).click();
      await expect(caseTab(admin, 'members')).toHaveAttribute('aria-selected', 'true');
      const card = admin.getByTestId('add-myself');
      await expect(card.getByRole('combobox', { name: tr('cases:non_member.add_me_role'), exact: true })).toHaveValue(
        'viewer',
      );
      const [added] = await Promise.all([
        apiResponse(admin, 'POST', `/api/cases/${created.id}/members`),
        card.getByRole('button', { name: tr('cases:non_member.add_me'), exact: true }).click(),
      ]);
      expect(added.status()).toBe(201);
      expect(added.request().postDataJSON()).toEqual({ user_id: adminAccount.id, role: 'viewer' });
      await expect(notificationWith(admin, tr('cases:non_member.added'))).toBeVisible();
      await expect(admin.getByTestId('my-role')).toHaveText(
        tr('cases:detail.my_role', { role: tr('case_roles.viewer') }),
      );
      await expect(card).toHaveCount(0);
      const audit = await apiJson<{ items: AuditRow[] }>(admin, '/api/admin/audit?action=case.member.added&limit=20');
      const entry = audit.items.find((item) => item.case_id === created.id && item.target_id === adminAccount.id);
      expect(entry, 'the audit entry of the self-addition').toBeDefined();
      expect(entry?.actor?.id).toBe(adminAccount.id);
      expect(entry?.details).toMatchObject({ role: 'viewer', self_added: true });

      // Now a member: the documents are open to them, as to a viewer.
      await selectCaseTab(admin, 'documents');
      await expect(documentRow(admin, CONTRACT_FILE)).toBeVisible({ timeout: CONTENT_TIMEOUT });
      await expect(admin.getByRole('heading', { name: tr('documents:upload'), exact: true })).toHaveCount(0);
      expect(await documentCount(admin, created.id)).toBe(1);
    });
  } finally {
    if (admin) await closePage(admin);
    if (lawyerPage) {
      await cleanUpNow(lawyerPage, CLEANUP);
      await closePage(lawyerPage);
    }
    await trySignOut(page);
  }
});
