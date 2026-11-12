/**
 * Journeys 36 to 38: firm templates, the review workflow of a draft, and batch drafting, in firm A
 * (Kovács & Társai, the Hungarian demo firm) with the offline demo provider.
 *
 * - 36: firm A's admin creates a firm template on *Templates > New template*: refused while
 *   incomplete (nothing sent), a duplicate section key refused, an unknown placeholder pointed out;
 *   created with an AI section and a fixed-text section for one case type and stage (version 1; a
 *   third section is moved up and removed again on the way). The
 *   new-draft dialog of a case of that type and stage offers it (with its sections), a filter for
 *   another case type does not, clearing the filters does again; the API filters the same way. The
 *   admin edits it (version 2, the dialog shows the new name), then deactivates it (not while there
 *   are unsaved changes): it leaves the list (shown with *Include inactive templates*), the dialog
 *   no longer offers it, and a draft from it is refused (409 `template_inactive`). A lawyer sees the
 *   templates read-only and may not create one (403). Finally the admin deletes it permanently (FU-25;
 *   no draft was made from it; not while there are unsaved changes): gone from the list, inactive
 *   templates included, and from the API (404), audited as `template.deleted`. The seeded
 *   payment-demand template, which the sample case's draft uses, offers no permanent delete and says why.
 * - 37: on a draft of the payment-demand starter template (the sample documents, so the demo
 *   provider writes the sample case's draft), the admin, its case owner, moves through the flagged
 *   paragraphs with *Next flagged paragraph* (it wraps around), clears a flag in edit mode (a new
 *   version; a paragraph with a missing-data marker stays flagged although ticked), starts *Revise with
 *   AI* on one section (refused without feedback; a new version with the feedback in the history),
 *   compares the two versions word by word (only the revised section changed), and takes the draft
 *   through its statuses: an editor (firm A's lawyer) may send it to review but not finalise it (403);
 *   the owner finalises it (confirmation; editing and revision locked, 409 `draft_final` for an edit,
 *   the Word export still works) and reopens it. Leaving the editor with unsaved edits asks first; a
 *   save on a base that another session has meanwhile replaced is refused as a conflict (409) and the
 *   latest version loads; the title is renamed inline (an empty one refused). Finally the owner deletes the draft: gone
 *   from the list and the API, its address shows "Draft not found".
 * - 38: firm A's admin switches batch drafting on in *Admin > Settings* (confirmation, demo note), and
 *   a fresh firm A lawyer, an editor of the admin's case, starts a draft of a one-AI-section template,
 *   which waits for its simulated batch ("Batch" in the list, the batch banner in the editor with the line
 *   that says whether an e-mail will be sent) until version 1 is ready, with the fixed text's placeholders
 *   filled in; the admin switches batch drafting off again (also restored by the file's `afterEach`). The
 *   wait follows the deployment's batch poll (`poll_seconds` of the AI settings: 5 s on a development
 *   stack, 60 s on the Docker stack and in CI). With the stack's mail catcher (`E2E_MAIL_API`,
 *   `support-mail.ts`; FU-27) a second fresh lawyer, in the Hungarian interface, starts a second batch
 *   draft, and each lawyer's e-mail is read there: to that lawyer only, the subject and text the backend's
 *   own in the lawyer's interface language (English, Hungarian), the link opens the draft in the lawyer's
 *   signed-in page, and no text of the case, its document or the draft is in it. Without the catcher that
 *   step is skipped with the annotation `E2E_MAIL_API`.
 *
 * Data: every journey creates its own cases (deleted at the end, also after a failure or a timeout:
 * `deferCleanup`, the file's `afterEach`). 36 and 38 delete their templates permanently (unique names
 * `E2E template <stamp>`; FU-25): 36 in the editor, 38 after its case, which takes the template's draft
 * along; the restore does it should a journey stop early, so no template stays behind. 38 restores the
 * firm's batch-drafting switch (firm-wide state). 38's fresh lawyers are deactivated at the end (the
 * file's `afterEach` too), and its step with the mail catcher deletes the messages it read, no others.
 *
 * AI (30 requests per hour and user): firm A's admin makes 3 per run here (36: the refused draft of
 * the inactive template; 37: the draft and its revision); journeys 04 and 28 add 3. 38's batch draft is
 * the fresh lawyer's (with the mail catcher one more of the Hungarian one's).
 * Uploads: 37 four of the admin's, 38 one.
 */
import type { Locator, Page, Response } from '@playwright/test';
import { CONTENT_TIMEOUT } from '../support/app';
import { CONTRACT_FILE } from '../support/demo';
import { escapeRegExp, tr, type Language } from '../support/i18n';
import {
  aiSettings,
  api,
  apiJson,
  apiResponse,
  closePage,
  createUser,
  deferAiSettingsRestore,
  downloadBytes,
  expect,
  failOnRateLimit,
  formField,
  mainNavigation,
  me,
  newSignedInPage,
  type NewUser,
  nextFrames,
  notificationWith,
  pageHeading,
  recordRequests,
  runCleanup,
  runDeferredCleanups,
  settleCleanup,
  signInAs,
  taxonomy,
  taxonomyLabel,
  test,
  trySignOut,
  uniqueName,
  waitForDownload,
} from './support';
import {
  AI_TIMEOUT,
  caseWithDocuments,
  cleanUpNow,
  confirmDialog,
  deferTemplateDeletion,
  dialogNamed,
  draftDetail,
  type DraftParagraphRow,
  type DraftRow,
  type DraftVersionRow,
  FIRM_A_ADMIN,
  FIRM_A_LAWYER,
  PAYMENT_DEMAND_TEMPLATE,
  SAMPLE_TEXT_FILES,
  startDraft,
  templateNamed,
  type TemplateRow,
  waitForDraft,
} from './support-g3';
import {
  checkMailCatcher,
  deleteMessages,
  draftEmailTexts,
  MAIL_TIMEOUT,
  MAIL_VARIABLE,
  mailCatcherAvailable,
  readyDraftEmail,
  utcDay,
  waitForMessagesTo,
} from './support-mail';

/** Opens the new-draft dialog on the open Drafts tab and returns it. */
async function openNewDraftDialog(page: Page): Promise<Locator> {
  await page
    .getByTestId('drafts-tab')
    .getByRole('button', { name: tr('drafts:new_draft'), exact: true })
    .first()
    .click();
  const dialog = dialogNamed(page, tr('drafts:new.title'));
  await expect(dialog).toBeVisible();
  await expect(dialog.getByTestId('template-picker').or(dialog.getByText(tr('drafts:new.no_templates')))).toBeVisible({
    timeout: CONTENT_TIMEOUT,
  });
  return dialog;
}

/** The template card `name` in the new-draft dialog. */
function templateOption(dialog: Locator, name: string): Locator {
  return dialog.getByRole('radio', { name, exact: true });
}

/** The `n`-th section card (0-based) of the template form. */
function sectionCard(page: Page, n: number): Locator {
  return page.getByTestId('template-section').nth(n);
}

test.afterEach(({ browser }) => runDeferredCleanups(browser));

// ---------------------------------------------------------------------------------------------
// 36 Firm templates
// ---------------------------------------------------------------------------------------------

test('36 firm template: created, offered for its case type and stage, edited, deactivated, deleted', async ({
  page,
  browser,
}) => {
  const TEMPLATE = '36 template';
  const CASE = '36 case';
  await signInAs(page, FIRM_A_ADMIN);
  let lawyer: Page | null = null;
  try {
    const items = await taxonomy(page);
    const [typeA, typeB] = items.case_types;
    const stage = items.procedural_stages[1] ?? items.procedural_stages[0];
    if (!typeA || !typeB || !stage) throw new Error('Firm A needs two case types and a procedural stage');
    const name = uniqueName('E2E template');
    const fixedText = 'Ügyszám: {{case.reference_no}}\nÜgy: {{case.title}}';
    let templateId = '';

    await test.step('create a template: refused while incomplete, then with an AI and a fixed section', async () => {
      await mainNavigation(page).getByRole('link', { name: tr('nav.templates'), exact: true }).click();
      await expect(pageHeading(page, tr('templates:title'))).toBeVisible({ timeout: CONTENT_TIMEOUT });
      await page.getByRole('link', { name: tr('templates:new_template'), exact: true }).first().click();
      await expect(pageHeading(page, tr('templates:editor.new_title'))).toBeVisible({ timeout: CONTENT_TIMEOUT });
      const created = recordRequests(page, 'POST', '/api/templates');
      const submit = page.getByRole('button', { name: tr('templates:editor.create'), exact: true });

      // Negative: the form's own checks, before any request.
      await submit.click();
      await expect(page.getByTestId('template-form-invalid')).toHaveText(tr('templates:editor.validation_failed'));
      const first = sectionCard(page, 0);
      await expect(first.getByText(tr('templates:validation.required_for_ai'), { exact: true })).toBeVisible();
      await expect(page.getByText(tr('templates:validation.required'), { exact: true }).first()).toBeVisible();
      await nextFrames(page);
      expect(created, 'an incomplete template was sent').toEqual([]);

      await formField(page, tr('templates:fields.name')).fill(name);
      await formField(page, tr('templates:fields.description')).fill(`Journey 36 (${name}).`);
      await page.getByRole('combobox', { name: tr('templates:fields.case_type'), exact: true }).selectOption(typeA.key);
      await page
        .getByRole('combobox', { name: tr('templates:fields.procedural_stage'), exact: true })
        .selectOption(stage.key);
      await formField(first, tr('templates:sections.key')).fill('e2e_tenyek');
      await formField(first, tr('templates:sections.title_label')).fill('Tényállás');
      await formField(first, tr('templates:sections.instructions')).fill(
        'Foglald össze a tényállást a dokumentumok alapján.',
      );

      await page.getByRole('button', { name: tr('templates:sections.add'), exact: true }).click();
      const second = sectionCard(page, 1);
      await expect(second).toBeVisible();
      const fixedKind = new RegExp(`^${escapeRegExp(tr('templates:sections.kind_fixed'))}$`);
      await second.locator('label').filter({ hasText: fixedKind }).click();
      const fixedLabel = new RegExp(`^${escapeRegExp(tr('templates:sections.fixed_text'))}`);
      const fixedField = second.getByRole('textbox', { name: fixedLabel });
      // An unknown placeholder is pointed out (it would stay verbatim in the draft).
      await fixedField.fill(`${fixedText}\n{{case.judge}}`);
      await expect(second.getByTestId('unknown-placeholders')).toHaveText(
        tr('templates:sections.unknown_placeholders', { list: '{{case.judge}}' }),
      );
      await fixedField.fill(fixedText);
      await expect(second.getByTestId('unknown-placeholders')).toHaveCount(0);
      await formField(second, tr('templates:sections.title_label')).fill('Fejléc');
      // Negative: the key of the first section again.
      await formField(second, tr('templates:sections.key')).fill('e2e_tenyek');
      await submit.click();
      await expect(second.getByText(tr('templates:validation.duplicate_key'), { exact: true })).toBeVisible();
      await nextFrames(page);
      expect(created, 'a template with a duplicate key was sent').toEqual([]);
      await formField(second, tr('templates:sections.key')).fill('e2e_fejlec');

      // A third section, moved up and removed again: the order follows.
      const keyOf = (n: number): Locator => formField(sectionCard(page, n), tr('templates:sections.key'));
      const sectionButton = (key: string, index: number): Locator =>
        page.getByRole('button', { name: tr(`templates:sections.${key}`, { index }), exact: true });
      await page.getByRole('button', { name: tr('templates:sections.add'), exact: true }).click();
      await formField(sectionCard(page, 2), tr('templates:sections.key')).fill('e2e_extra');
      await expect(sectionButton('move_up', 1)).toBeDisabled();
      await expect(sectionButton('move_down', 3)).toBeDisabled();
      await sectionButton('move_up', 3).click();
      await expect(keyOf(1)).toHaveValue('e2e_extra');
      await expect(keyOf(2)).toHaveValue('e2e_fejlec');
      await sectionButton('remove', 2).click();
      await expect(page.getByTestId('template-section')).toHaveCount(2);
      await expect(keyOf(0)).toHaveValue('e2e_tenyek');
      await expect(keyOf(1)).toHaveValue('e2e_fejlec');

      const [response] = await Promise.all([apiResponse(page, 'POST', '/api/templates'), submit.click()]);
      expect(response.status(), 'POST /api/templates').toBe(201);
      templateId = ((await response.json()) as TemplateRow).id;
      deferTemplateDeletion(TEMPLATE, FIRM_A_ADMIN, templateId, name);
      await expect(notificationWith(page, tr('templates:editor.created'))).toBeVisible();
      await expect(page).toHaveURL(new RegExp(`/templates/${templateId}$`));
      await expect(pageHeading(page, name)).toBeVisible({ timeout: CONTENT_TIMEOUT });
      await expect(page.locator('[data-status="active"]').first()).toHaveText(tr('status.active'));
      await expect(page.getByTestId('template-version-info')).toHaveText(
        tr('templates:editor.version_info', { version: 1 }),
      );
      const stored = await apiJson<TemplateRow>(page, `/api/templates/${templateId}`);
      expect(stored).toMatchObject({
        name,
        case_type: typeA.key,
        procedural_stage: stage.key,
        objective: null,
        language: 'hu',
        is_active: true,
        version: 1,
      });
      expect(stored.sections.map((section) => [section.key, section.kind, section.required])).toEqual([
        ['e2e_tenyek', 'ai', true],
        ['e2e_fejlec', 'fixed', true],
      ]);
      expect(stored.sections[1]?.fixed_text).toBe(fixedText);
    });

    let caseId = '';
    await test.step('offered for a case of its type and stage, not for another type', async () => {
      const { case: created } = await caseWithDocuments(page, CASE, {
        title: uniqueName('E2E template case'),
        case_type: typeA.key,
        procedural_stage: stage.key,
      });
      caseId = created.id;
      await page.goto(`/cases/${caseId}/drafts`);
      await expect(pageHeading(page, created.title)).toBeVisible({ timeout: CONTENT_TIMEOUT });
      const dialog = await openNewDraftDialog(page);
      const caseType = dialog.getByRole('combobox', { name: tr('templates:fields.case_type'), exact: true });
      await expect(caseType, 'the filter starts from the case').toHaveValue(typeA.key);
      const stageFilter = dialog.getByRole('combobox', { name: tr('templates:fields.procedural_stage'), exact: true });
      await expect(stageFilter).toHaveValue(stage.key);
      const option = templateOption(dialog, name);
      await expect(option).toBeVisible();
      const card = dialog.getByTestId('template-option').filter({ has: page.getByText(name, { exact: true }) });
      await expect(card).toContainText(tr('drafts:new.sections_count', { count: 2, ai: 1 }));
      await expect(card).toContainText(taxonomyLabel(typeA));
      await expect(card).toContainText(taxonomyLabel(stage));
      // Negative: another case type hides it; clearing the filters shows it again.
      await caseType.selectOption(typeB.key);
      const picker = dialog.getByTestId('template-picker').or(dialog.getByText(tr('drafts:new.no_templates')));
      await expect(picker).toBeVisible();
      await expect(option).toHaveCount(0);
      await dialog.getByRole('button', { name: tr('drafts:new.clear_filters'), exact: true }).first().click();
      await expect(caseType).toHaveValue('');
      await expect(option).toBeVisible({ timeout: CONTENT_TIMEOUT });
      await dialog.getByRole('button', { name: tr('actions.cancel'), exact: true }).click();
      await expect(dialog).toBeHidden();

      const ids = async (query: string): Promise<string[]> =>
        (await apiJson<TemplateRow[]>(page, `/api/templates?${query}`)).map((template) => template.id);
      expect(await ids(`case_type=${typeA.key}&procedural_stage=${stage.key}`)).toContain(templateId);
      expect(await ids(`case_type=${typeB.key}&procedural_stage=${stage.key}`)).not.toContain(templateId);
    });

    await test.step('a lawyer sees the templates read-only and may not create one', async () => {
      lawyer = await newSignedInPage(browser, FIRM_A_LAWYER);
      await lawyer.goto(`/templates/${templateId}`);
      await expect(pageHeading(lawyer, name)).toBeVisible({ timeout: CONTENT_TIMEOUT });
      await expect(lawyer.getByRole('button', { name: tr('templates:editor.save'), exact: true })).toHaveCount(0);
      await lawyer.goto('/templates');
      await expect(lawyer.getByTestId('templates-read-only')).toHaveText(tr('templates:list.read_only'));
      await expect(lawyer.getByRole('link', { name: tr('templates:new_template'), exact: true })).toHaveCount(0);
      const refused = await api(lawyer, '/api/templates', {
        method: 'POST',
        json: {
          name: uniqueName('E2E refused'),
          sections: [{ key: 'x_y', title: 'X', kind: 'fixed', fixed_text: 'X' }],
        },
      });
      expect(refused.status, 'POST /api/templates as a lawyer').toBe(403);
      await closePage(lawyer);
      lawyer = null;
    });

    const renamed = `${name} v2`;
    await test.step('edit it: saved as version 2, the dialog shows the new name', async () => {
      await page.goto(`/templates/${templateId}`);
      await expect(pageHeading(page, name)).toBeVisible({ timeout: CONTENT_TIMEOUT });
      await formField(page, tr('templates:fields.name')).fill(renamed);
      const [saved] = await Promise.all([
        apiResponse(page, 'PUT', `/api/templates/${templateId}`),
        page.getByRole('button', { name: tr('templates:editor.save'), exact: true }).click(),
      ]);
      expect(saved.status(), 'PUT /api/templates').toBe(200);
      await expect(notificationWith(page, tr('templates:editor.saved', { version: 2 }))).toBeVisible();
      await expect(page.getByTestId('template-version-info')).toHaveText(
        tr('templates:editor.version_info', { version: 2 }),
      );
      expect((await apiJson<TemplateRow>(page, `/api/templates/${templateId}`)).version).toBe(2);
      await page.goto(`/cases/${caseId}/drafts`);
      const dialog = await openNewDraftDialog(page);
      await expect(templateOption(dialog, renamed)).toBeVisible();
      await expect(templateOption(dialog, name)).toHaveCount(0);
      await dialog.getByRole('button', { name: tr('actions.cancel'), exact: true }).click();
    });

    await test.step('deactivate it: not while edited, then gone from the list, the dialog and drafting', async () => {
      await page.goto(`/templates/${templateId}`);
      await expect(pageHeading(page, renamed)).toBeVisible({ timeout: CONTENT_TIMEOUT });
      const deactivate = page.getByRole('button', { name: tr('templates:editor.deactivate'), exact: true });
      const nameField = formField(page, tr('templates:fields.name'));
      await nameField.fill(`${renamed} (unsaved)`);
      await expect(deactivate, 'deactivation with unsaved changes').toBeDisabled();
      await nameField.fill(renamed);
      await expect(deactivate).toBeEnabled();
      await deactivate.click();
      await expect(dialogNamed(page, tr('templates:editor.deactivate_confirm_title'))).toContainText(
        tr('templates:editor.deactivate_confirm_text'),
      );
      const [removed] = await Promise.all([
        apiResponse(page, 'DELETE', `/api/templates/${templateId}`),
        confirmDialog(page, tr('templates:editor.deactivate_confirm_title'), tr('templates:editor.deactivate')),
      ]);
      expect(removed.status()).toBe(204);
      await expect(notificationWith(page, tr('templates:editor.deactivated'))).toBeVisible();
      await expect(page.getByTestId('template-inactive')).toHaveText(tr('templates:editor.inactive_notice'));
      await expect(page.locator('[data-status="inactive"]').first()).toHaveText(tr('status.inactive'));

      // The list: only with "Include inactive templates".
      await page.goto('/templates');
      const row = page.getByTestId('template-row').filter({ has: page.getByText(renamed, { exact: true }) });
      await expect(page.getByTestId('template-row').first()).toBeVisible({ timeout: CONTENT_TIMEOUT });
      await expect(row).toHaveCount(0);
      const includeInactive = page.getByRole('switch', { name: tr('templates:list.include_inactive'), exact: true });
      await includeInactive.click(); // controlled by the address (`?inactive=1`), so not `check()`
      await expect(includeInactive).toBeChecked();
      await expect(page).toHaveURL(/[?&]inactive=1(&|$)/);
      await expect(row).toBeVisible({ timeout: CONTENT_TIMEOUT });
      await expect(row.locator('[data-status="inactive"]')).toHaveText(tr('status.inactive'));

      // The dialog no longer offers it, and drafting from it is refused.
      await page.goto(`/cases/${caseId}/drafts`);
      const dialog = await openNewDraftDialog(page);
      await dialog.getByRole('button', { name: tr('drafts:new.clear_filters'), exact: true }).first().click();
      await expect(dialog.getByTestId('template-option').first()).toBeVisible({ timeout: CONTENT_TIMEOUT });
      await expect(templateOption(dialog, renamed)).toHaveCount(0);
      await dialog.getByRole('button', { name: tr('actions.cancel'), exact: true }).click();
      expect((await apiJson<TemplateRow[]>(page, '/api/templates')).map((template) => template.id)).not.toContain(
        templateId,
      );
      const refused = await api(page, `/api/cases/${caseId}/drafts`, {
        method: 'POST',
        json: { template_id: templateId, title: uniqueName('E2E refused draft') },
      });
      failOnRateLimit('The draft from the inactive template', 'ai', refused.status, refused.retryAfter);
      expect(refused.status, 'a draft from an inactive template').toBe(409);
      expect(refused.code).toBe('template_inactive');
      expect(await apiJson<unknown[]>(page, `/api/cases/${caseId}/drafts`)).toEqual([]);
    });

    await test.step('delete it permanently (no draft uses it); a template that drafts use says why not', async () => {
      // The seeded payment-demand template has the sample case's draft: a note instead of the button.
      const used = await templateNamed(page, PAYMENT_DEMAND_TEMPLATE);
      const drafts = used.draft_count ?? 0;
      expect(drafts, 'drafts of the seeded payment-demand template').toBeGreaterThan(0);
      await page.goto(`/templates/${used.id}`);
      await expect(pageHeading(page, used.name)).toBeVisible({ timeout: CONTENT_TIMEOUT });
      await expect(page.getByTestId('template-in-use')).toHaveText(tr('templates:editor.in_use', { count: drafts }));
      const remove = page.getByRole('button', { name: tr('templates:editor.delete'), exact: true });
      await expect(remove).toHaveCount(0);

      // The journey's template: no draft was made from it (the one tried was refused).
      await page.goto(`/templates/${templateId}`);
      await expect(pageHeading(page, renamed)).toBeVisible({ timeout: CONTENT_TIMEOUT });
      await expect(page.getByTestId('template-in-use')).toHaveCount(0);
      const nameField = formField(page, tr('templates:fields.name'));
      await nameField.fill(`${renamed} (unsaved)`);
      await expect(remove, 'the permanent delete with unsaved changes').toBeDisabled();
      await nameField.fill(renamed);
      await expect(remove).toBeEnabled();
      await remove.click();
      const confirmTitle = tr('templates:editor.delete_confirm_title');
      const dialog = dialogNamed(page, confirmTitle);
      await expect(dialog).toContainText(tr('templates:editor.delete_confirm_text'));
      await expect(dialog).toContainText(tr('confirm.irreversible'));
      const [deleted] = await Promise.all([
        apiResponse(page, 'DELETE', `/api/templates/${templateId}`),
        confirmDialog(page, confirmTitle, tr('templates:editor.delete')),
      ]);
      expect(deleted.status(), 'DELETE /api/templates/{id}?permanent=true').toBe(204);
      expect(new URL(deleted.url()).searchParams.get('permanent')).toBe('true');
      settleCleanup(TEMPLATE);
      await expect(notificationWith(page, tr('templates:editor.deleted'))).toBeVisible();
      await expect(page).toHaveURL(/\/templates$/);
      await expect(pageHeading(page, tr('templates:title'))).toBeVisible({ timeout: CONTENT_TIMEOUT });

      // Gone from the list, inactive templates included, and from the API; audited with its name.
      const includeInactive = page.getByRole('switch', { name: tr('templates:list.include_inactive'), exact: true });
      await includeInactive.click(); // controlled by the address (`?inactive=1`), so not `check()`
      await expect(includeInactive).toBeChecked();
      await expect(page.getByTestId('template-row').first()).toBeVisible({ timeout: CONTENT_TIMEOUT });
      const row = page.getByTestId('template-row').filter({ has: page.getByText(renamed, { exact: true }) });
      await expect(row).toHaveCount(0);
      const gone = await api(page, `/api/templates/${templateId}`);
      expect(gone.status, 'GET of the deleted template').toBe(404);
      const audit = await apiJson<{ items: { target_id: string | null; details: Record<string, unknown> | null }[] }>(
        page,
        '/api/admin/audit?action=template.deleted&limit=50',
      );
      const entry = audit.items.find((item) => item.target_id === templateId);
      expect(entry?.details, 'the template.deleted audit entry').toEqual({
        name: renamed,
        language: 'hu',
        is_starter: false,
        version: 2,
      });
    });
  } finally {
    if (lawyer) await closePage(lawyer);
    await cleanUpNow(page, CASE);
    await cleanUpNow(page, TEMPLATE);
    await trySignOut(page);
  }
});

// ---------------------------------------------------------------------------------------------
// 37 The review workflow of a draft
// ---------------------------------------------------------------------------------------------

/** A missing-data marker in Hungarian draft text (`[[HIÁNYZÓ: …]]`). */
const MISSING_MARKER = /\[\[\s*HIÁNYZÓ\s*:/iu;

/** The paragraphs of a version in the editor's order, with their section's kind. */
function paragraphsOf(
  version: DraftVersionRow,
): { kind: 'ai' | 'fixed'; section: string; paragraph: DraftParagraphRow }[] {
  return version.content.sections.flatMap((section) =>
    section.paragraphs.map((paragraph) => ({ kind: section.kind, section: section.key, paragraph })),
  );
}

/** Whether the editor flags the paragraph (`paragraphFlag` of `features/drafts/draftUtils.ts`). */
function isFlagged(kind: 'ai' | 'fixed', paragraph: DraftParagraphRow): boolean {
  if (kind === 'ai' && paragraph.support !== 'supported') return true;
  return paragraph.needs_review;
}

/** The *Next flagged paragraph* button (its name ends with the position once used). */
function nextFlagButton(page: Page): Locator {
  return page.getByRole('button', { name: new RegExp(`^${escapeRegExp(tr('drafts:review.next_flagged'))}`) });
}

/** Sets the draft status with the editor's status select (not *Final*, which asks first). */
async function setStatus(page: Page, draftId: string, status: 'draft' | 'in_review'): Promise<void> {
  const [patched] = await Promise.all([
    apiResponse(page, 'PATCH', `/api/drafts/${draftId}`),
    page.getByTestId('draft-status-select').selectOption(status),
  ]);
  expect(patched.status(), `PATCH the draft status to ${status}`).toBe(200);
  expect(patched.request().postDataJSON()).toEqual({ status });
  await expect(
    notificationWith(page, tr('drafts:status.changed', { status: tr(`status.${status}`) })).first(),
  ).toBeVisible();
}

test('37 draft review: flags, revision, word diff, statuses and deletion', async ({ page, browser }) => {
  // A draft and a revision on four documents, and three browsers: more than the default 180 s on a busy machine.
  test.setTimeout(300_000);
  const CASE = '37 case';
  await signInAs(page, FIRM_A_ADMIN);
  let lawyer: Page | null = null;
  try {
    const title = uniqueName('E2E review');
    const { case: created } = await caseWithDocuments(page, CASE, { title }, SAMPLE_TEXT_FILES);
    const caseId = created.id;
    const template = await templateNamed(page, PAYMENT_DEMAND_TEMPLATE);
    const draftTitle = uniqueName('e2e-review-draft');
    const draftId = await startDraft(page, caseId, template.id, draftTitle);
    const v1 = await waitForDraft(page, draftId, 1);
    if (!v1.current) throw new Error('The draft has no current version');
    const editor = `/cases/${caseId}/drafts/${draftId}`;
    const paragraphs = page.getByTestId('draft-paragraph');
    const flaggedInV1 = paragraphsOf(v1.current).filter(({ kind, paragraph }) => isFlagged(kind, paragraph));
    const reviewFlagged = page.getByTestId('review-flagged');

    await test.step('the review panel and "Next flagged paragraph" through the flags, round the end', async () => {
      await page.goto(editor);
      await expect(pageHeading(page, draftTitle)).toBeVisible({ timeout: CONTENT_TIMEOUT });
      expect(flaggedInV1.length, 'flagged paragraphs in the demo payment demand').toBeGreaterThan(1);
      await expect(paragraphs).toHaveCount(paragraphsOf(v1.current!).length);
      await expect(page.locator('[data-testid="draft-paragraph"]:not([data-flag="none"])')).toHaveCount(
        flaggedInV1.length,
      );
      await expect(reviewFlagged).toHaveText(String(v1.current!.content.review.flagged));
      await expect(page.getByTestId('review-paragraphs_total')).toHaveText(
        String(v1.current!.content.review.paragraphs_total),
      );
      const missing = page.getByTestId('missing-information');
      await expect(missing.getByRole('listitem')).toHaveCount(v1.current!.content.missing_information.length);

      const next = nextFlagButton(page);
      for (let index = 0; index <= flaggedInV1.length; index += 1) {
        const position = index % flaggedInV1.length;
        await next.click();
        await expect(next).toContainText(
          tr('drafts:review.position', { current: position + 1, total: flaggedInV1.length }),
        );
        const active = page.locator('[data-testid="draft-paragraph"][data-active="true"]');
        await expect(active).toHaveCount(1);
        await expect(active).not.toHaveAttribute('data-flag', 'none');
        await expect(active).toBeFocused();
        await expect(active).toContainText(flaggedInV1[position]!.paragraph.text.slice(0, 40));
      }
    });

    await test.step('clear a flag in edit mode: a new version; a missing-data marker keeps its flag', async () => {
      const all = paragraphsOf(v1.current!);
      const plain = all.findIndex(({ paragraph }) => paragraph.needs_review && !MISSING_MARKER.test(paragraph.text));
      const marked = all.findIndex(({ paragraph }) => paragraph.needs_review && MISSING_MARKER.test(paragraph.text));
      if (plain < 0) throw new Error('No paragraph flagged for review without a missing-data marker');
      await page.getByRole('button', { name: tr('drafts:edit.start'), exact: true }).click();
      await expect(page.getByTestId('edit-mode-notice')).toBeVisible();
      const reviewed = tr('drafts:paragraph.reviewed');
      await paragraphs.nth(plain).getByRole('checkbox', { name: reviewed, exact: true }).check();
      let changed = 1;
      if (marked >= 0) {
        await paragraphs.nth(marked).getByRole('checkbox', { name: new RegExp(`^${escapeRegExp(reviewed)}`) }).check();
        await expect(paragraphs.nth(marked)).toContainText(tr('drafts:paragraph.reviewed_marker_hint'));
        changed = 2;
      } else {
        test.info().annotations.push({ type: 'draft', description: 'no flagged paragraph with a missing-data marker' });
      }
      await expect(page.getByTestId('edit-summary')).toHaveText(tr('drafts:edit.summary', { changed, removed: 0 }));
      // Leaving with unsaved changes asks first; "Stay" keeps them.
      await page
        .getByLabel(tr('nav.breadcrumbs'), { exact: true })
        .getByRole('link', { name: tr('drafts:title'), exact: true })
        .click();
      const unsaved = dialogNamed(page, tr('drafts:unsaved.title'));
      await expect(unsaved).toContainText(tr('drafts:unsaved.text'));
      await unsaved.getByRole('button', { name: tr('drafts:unsaved.stay'), exact: true }).click();
      await expect(unsaved).toBeHidden();
      await expect(page).toHaveURL(new RegExp(`/drafts/${draftId}$`));
      await expect(page.getByTestId('edit-summary')).toHaveText(tr('drafts:edit.summary', { changed, removed: 0 }));
      const [saved] = await Promise.all([
        apiResponse(page, 'POST', `/api/drafts/${draftId}/versions`),
        page.getByRole('button', { name: tr('drafts:edit.save'), exact: true }).click(),
      ]);
      expect(saved.status(), 'POST /versions').toBe(201);
      const v2 = (await saved.json()) as DraftVersionRow;
      expect(v2.version_no).toBe(2);
      await expect(page.getByText(tr('drafts:edit.saved', { version: 2 }), { exact: true })).toBeVisible();
      await expect(page.getByTestId('edit-bar')).toHaveCount(0);
      const after = paragraphsOf(v2);
      expect(after[plain]?.paragraph.needs_review, 'the ticked paragraph').toBe(false);
      if (marked >= 0) expect(after[marked]?.paragraph.needs_review, 'the paragraph with a marker').toBe(true);
      await expect(paragraphs.nth(plain)).toHaveAttribute('data-flag', 'none');
      if (marked >= 0) await expect(paragraphs.nth(marked)).not.toHaveAttribute('data-flag', 'none');
      await expect(reviewFlagged).toHaveText(String(v2.content.review.flagged));
      expect(v2.content.review.flagged).toBe(v1.current!.content.review.flagged - 1);
    });

    let section = { key: '', title: '' };
    await test.step('Revise with AI: refused without feedback, then a new version of one section', async () => {
      const box = page.getByTestId('revision-box');
      const revisions = recordRequests(page, 'POST', `/api/drafts/${draftId}/revise`);
      const submit = box.getByRole('button', { name: tr('drafts:revise.submit'), exact: true });
      await submit.click();
      await expect(box.getByText(tr('drafts:revise.feedback_required'), { exact: true })).toBeVisible();
      await nextFrames(page);
      expect(revisions, 'a revision without feedback was sent').toEqual([]);

      const current = await draftDetail(page, draftId);
      const aiSection = current.current?.content.sections.find((item) => item.key === 'tenyallas')
        ?? current.current?.content.sections.find((item) => item.kind === 'ai');
      if (!aiSection) throw new Error('The draft has no AI-written section');
      section = { key: aiSection.key, title: aiSection.title };
      const feedback = `Emeld ki a teljesítés időpontját (${uniqueName('e2e-revise')}).`;
      await box.getByRole('textbox', { name: tr('drafts:revise.feedback_label') }).fill(feedback);
      await box.locator('label').filter({ hasText: new RegExp(`^${escapeRegExp(section.title)}$`) }).click();
      await expect(box.getByRole('checkbox', { name: section.title, exact: true })).toBeChecked();
      const [started] = await Promise.all([apiResponse(page, 'POST', `/api/drafts/${draftId}/revise`), submit.click()]);
      failOnRateLimit('The revision', 'ai', started.status(), started.headers()['retry-after']);
      expect(started.status(), 'POST /revise').toBe(202);
      expect(started.request().postDataJSON()).toEqual({ feedback, section_keys: [section.key] });
      await expect(page.getByText(tr('drafts:revise.started'), { exact: true })).toBeVisible();
      const v3 = await waitForDraft(page, draftId, 3, AI_TIMEOUT);
      expect(v3.current?.source).toBe('ai_revise');
      expect(v3.current?.feedback).toBe(feedback);
      const versionSelect = page.getByRole('combobox', { name: tr('drafts:version_select.label'), exact: true });
      await expect(versionSelect).toHaveValue('3', { timeout: CONTENT_TIMEOUT });
      const newest = page.locator('[data-testid="version-item"][data-version="3"]');
      await expect(newest.locator('[data-source="ai_revise"]')).toHaveText(tr('drafts:source.ai_revise'));
      await expect(newest.getByTestId('version-feedback')).toContainText(feedback);
      await expect(newest).toContainText(tr('drafts:history.current'));
    });

    await test.step('the word diff of the two versions: only the revised section changed', async () => {
      await page.getByRole('button', { name: tr('drafts:history.compare'), exact: true }).click();
      const diff = dialogNamed(page, tr('drafts:diff.title'));
      const from = diff.getByRole('combobox', { name: tr('drafts:diff.from'), exact: true });
      const to = diff.getByRole('combobox', { name: tr('drafts:diff.to'), exact: true });
      await expect(to).toHaveValue('3');
      await expect(from).toHaveValue('2');
      const summary = diff.getByTestId('diff-summary');
      const counts = new RegExp(
        `^${escapeRegExp(tr('drafts:diff.summary', { added: '\u0000', removed: '\u0001' }))
          .replace('\u0000', '(\\d+)')
          .replace('\u0001', '(\\d+)')}$`,
      );
      await expect(summary).toHaveText(counts, { timeout: CONTENT_TIMEOUT });
      const [, added] = counts.exec((await summary.textContent()) ?? '') ?? [];
      expect(Number(added), 'words inserted by the revision').toBeGreaterThan(0);
      // "Changed sections only" (on): just the revised section, with inserted text.
      const sections = diff.getByTestId('diff-section');
      await expect(sections).toHaveCount(1);
      await expect(sections.first()).toHaveAttribute('data-status', 'changed');
      await expect(sections.first()).toContainText(section.title);
      await expect(sections.first().locator('ins').first()).toBeVisible();
      await diff.getByRole('checkbox', { name: tr('drafts:diff.changed_only'), exact: true }).uncheck();
      const total = (await draftDetail(page, draftId)).current?.content.sections.length ?? 0;
      await expect(sections).toHaveCount(total);
      await expect(diff.locator('[data-testid="diff-section"][data-status="unchanged"]')).toHaveCount(total - 1);
      // The same version on both sides.
      await from.selectOption('3');
      await expect(diff.getByText(tr('drafts:diff.same'), { exact: true })).toBeVisible();
      await page.keyboard.press('Escape');
      await expect(diff).toBeHidden();
    });

    await test.step('statuses: an editor sends it to review but may not finalise; the owner finalises', async () => {
      const directory = await apiJson<{ id: string; email: string }[]>(page, '/api/users/directory');
      const lawyerId = directory.find((user) => user.email === FIRM_A_LAWYER)?.id;
      if (!lawyerId) throw new Error(`${FIRM_A_LAWYER} is not in the firm directory`);
      const added = await api(page, `/api/cases/${caseId}/members`, {
        method: 'POST',
        json: { user_id: lawyerId, role: 'editor' },
      });
      expect(added.status, 'adding the lawyer as an editor').toBe(201);

      lawyer = await newSignedInPage(browser, FIRM_A_LAWYER);
      await lawyer.goto(editor);
      await expect(pageHeading(lawyer, draftTitle)).toBeVisible({ timeout: CONTENT_TIMEOUT });
      const select = lawyer.getByTestId('draft-status-select');
      await expect(select).toHaveValue('draft');
      await expect(select.locator('option[value="final"]')).toBeDisabled();
      await expect(lawyer.getByText(tr('drafts:status.owner_only'), { exact: true })).toBeVisible();
      await setStatus(lawyer, draftId, 'in_review');
      const refused = await api(lawyer, `/api/drafts/${draftId}`, { method: 'PATCH', json: { status: 'final' } });
      expect(refused.status, 'finalising as an editor').toBe(403);
      expect((await draftDetail(page, draftId)).status).toBe('in_review');

      await page.reload();
      await expect(page.getByTestId('draft-status-select')).toHaveValue('in_review', { timeout: CONTENT_TIMEOUT });
      await page.getByTestId('draft-status-select').selectOption('final');
      const confirm = dialogNamed(page, tr('drafts:status.final_confirm_title'));
      await expect(confirm).toContainText(tr('drafts:status.final_confirm_text'));
      const [finalised] = await Promise.all([
        apiResponse(page, 'PATCH', `/api/drafts/${draftId}`),
        confirm.getByRole('button', { name: tr('drafts:status.final_confirm'), exact: true }).click(),
      ]);
      expect(finalised.status()).toBe(200);
      expect(finalised.request().postDataJSON()).toEqual({ status: 'final' });
      await expect(confirm).toBeHidden();
      await expect(page.getByTestId('draft-final-notice')).toHaveText(tr('drafts:notices.final'));
    });

    await test.step('final: edits and revisions locked, the Word export works; the owner reopens it', async () => {
      await expect(page.getByRole('button', { name: tr('drafts:edit.start'), exact: true })).toBeDisabled();
      await expect(page.getByTestId('revise-disabled')).toHaveText(tr('drafts:revise.disabled_final'));
      const current = await draftDetail(page, draftId);
      const paragraph = current.current?.content.sections.find((item) => item.paragraphs.length > 0);
      const locked = await api(page, `/api/drafts/${draftId}/versions`, {
        method: 'POST',
        json: {
          base_version_no: current.current_version_no,
          sections: [
            {
              key: paragraph?.key ?? '',
              paragraphs: [{ id: paragraph?.paragraphs[0]?.id ?? '', text: 'Changed after the final status.' }],
            },
          ],
        },
      });
      expect(locked.status, 'a manual edit of a final draft').toBe(409);
      expect(locked.code).toBe('draft_final');
      const download = await waitForDownload(page, () =>
        page.getByRole('button', { name: tr('drafts:export_docx'), exact: true }).click(),
      );
      expect(download.suggestedFilename()).toBe(`${draftTitle}_v3.docx`);
      expect((await downloadBytes(download)).subarray(0, 2).toString('latin1')).toBe('PK');

      // The editor may not reopen it: the select is locked for them, and the API refuses.
      await lawyer!.reload();
      await expect(lawyer!.getByTestId('draft-status-select')).toBeDisabled({ timeout: CONTENT_TIMEOUT });
      const reopenedByEditor = await api(lawyer!, `/api/drafts/${draftId}`, {
        method: 'PATCH',
        json: { status: 'draft' },
      });
      expect(reopenedByEditor.status, 'reopening as an editor').toBe(403);

      await setStatus(page, draftId, 'draft');
      await expect(page.getByTestId('draft-final-notice')).toHaveCount(0);
      await expect(page.getByRole('button', { name: tr('drafts:edit.start'), exact: true })).toBeEnabled();
      await expect(page.getByTestId('revise-disabled')).toHaveCount(0);
    });

    await test.step('a version saved meanwhile elsewhere: a conflict, then the latest loads', async () => {
      await page.getByRole('button', { name: tr('drafts:edit.start'), exact: true }).click();
      const editorField = page.getByTestId('paragraph-editor').first();
      const mine = `${await editorField.inputValue()} (edited here)`;
      await editorField.fill(mine);
      // Meanwhile another session saves a version on the same base (through the API).
      const current = await draftDetail(page, draftId);
      const first = current.current?.content.sections.find((item) => item.paragraphs.length > 0);
      const theirs = await api<DraftVersionRow>(page, `/api/drafts/${draftId}/versions`, {
        method: 'POST',
        json: {
          base_version_no: current.current_version_no,
          sections: [
            {
              key: first?.key ?? '',
              paragraphs: [{ id: first?.paragraphs[0]?.id ?? '', text: 'Saved meanwhile in another session.' }],
            },
          ],
        },
      });
      expect(theirs.status, 'the version saved meanwhile').toBe(201);
      const newest = theirs.body?.version_no ?? 0;
      const [refused] = await Promise.all([
        apiResponse(page, 'POST', `/api/drafts/${draftId}/versions`),
        page.getByRole('button', { name: tr('drafts:edit.save'), exact: true }).click(),
      ]);
      expect(refused.status(), 'saving on an outdated base').toBe(409);
      const conflict = page.getByTestId('version-conflict');
      await expect(conflict).toContainText(tr('drafts:conflict.title'));
      await expect(conflict).toContainText(tr('drafts:conflict.text'));
      await conflict.getByRole('button', { name: tr('drafts:conflict.reload'), exact: true }).click();
      await expect(page.getByTestId('edit-bar')).toHaveCount(0);
      await expect(page.getByRole('combobox', { name: tr('drafts:version_select.label'), exact: true })).toHaveValue(
        String(newest),
        { timeout: CONTENT_TIMEOUT },
      );
      await expect(page.getByTestId('draft-paragraph').first()).toContainText('Saved meanwhile in another session.');
      expect((await draftDetail(page, draftId)).current_version_no, 'no version was added by the refused save').toBe(
        newest,
      );
    });

    await test.step('rename the draft: an empty title refused, then saved', async () => {
      await page.getByRole('button', { name: tr('drafts:title_field.edit'), exact: true }).click();
      const field = page.getByRole('textbox', { name: tr('drafts:title_field.label'), exact: true });
      const save = page.getByRole('button', { name: tr('drafts:title_field.save'), exact: true });
      await field.fill('   ');
      await expect(page.getByText(tr('drafts:title_field.required'), { exact: true })).toBeVisible();
      await expect(save).toBeDisabled();
      const renamed = `${draftTitle} (renamed)`;
      await field.fill(renamed);
      const [patched] = await Promise.all([apiResponse(page, 'PATCH', `/api/drafts/${draftId}`), save.click()]);
      expect(patched.status()).toBe(200);
      expect(patched.request().postDataJSON()).toEqual({ title: renamed });
      await expect(notificationWith(page, tr('drafts:title_field.saved'))).toBeVisible();
      await expect(pageHeading(page, renamed)).toBeVisible();
      expect((await draftDetail(page, draftId)).title).toBe(renamed);
    });

    await test.step('delete the draft: gone from the list and the API, its address shows "not found"', async () => {
      await page.getByRole('button', { name: tr('drafts:delete.button'), exact: true }).click();
      await expect(dialogNamed(page, tr('drafts:delete.confirm_title'))).toContainText(
        tr('drafts:delete.confirm_text'),
      );
      const [removed] = await Promise.all([
        apiResponse(page, 'DELETE', `/api/drafts/${draftId}`),
        confirmDialog(page, tr('drafts:delete.confirm_title'), tr('drafts:delete.button')),
      ]);
      expect(removed.status()).toBe(204);
      await expect(notificationWith(page, tr('drafts:delete.done'))).toBeVisible();
      await expect(page).toHaveURL(new RegExp(`/cases/${caseId}/drafts$`));
      await expect(page.getByTestId('draft-row')).toHaveCount(0);
      await expect(page.getByText(tr('drafts:empty'), { exact: true })).toBeVisible({ timeout: CONTENT_TIMEOUT });
      expect((await api(page, `/api/drafts/${draftId}`)).status, 'GET of the deleted draft').toBe(404);
      await page.goto(editor);
      await expect(pageHeading(page, tr('drafts:not_found_title'))).toBeVisible({ timeout: CONTENT_TIMEOUT });
      await expect(page.getByText(tr('drafts:not_found_text'), { exact: true })).toBeVisible();
      await page.getByRole('link', { name: tr('drafts:back_to_drafts'), exact: true }).click();
      await expect(page).toHaveURL(new RegExp(`/cases/${caseId}/drafts$`));
    });
  } finally {
    if (lawyer) await closePage(lawyer);
    await cleanUpNow(page, CASE);
    await trySignOut(page);
  }
});

// ---------------------------------------------------------------------------------------------
// 38 Batch drafting with the demo provider
// ---------------------------------------------------------------------------------------------

/** How often a page refreshes a draft waiting for a batch (`BATCH_DRAFT_POLL_INTERVAL_MS`, `src/api/drafts.ts`). */
const BATCH_PAGE_POLL = 30_000;

/** Journey 38's timeout (the product owner's answer "9": 6 minutes). */
const BATCH_JOURNEY_TIMEOUT = 360_000;

/**
 * What journey 38 keeps for after the batch draft has arrived: the editor's own check (up to
 * {@link BATCH_PAGE_POLL} and the content timeout), switching batch drafting off and the clean-up.
 */
const AFTER_BATCH_DRAFT = BATCH_PAGE_POLL + CONTENT_TIMEOUT + 40_000;

/**
 * What journey 38 keeps on top with the mail catcher (`E2E_MAIL_API`), for its e-mail step: the wait for the
 * messages ({@link MAIL_TIMEOUT}) and the two drafts opened from their links.
 */
const MAIL_STEP_RESERVE = MAIL_TIMEOUT + 2 * CONTENT_TIMEOUT;

/** Key of the deferred restore of firm A's batch-drafting switch. */
const RESTORE_BATCH = '38 batch drafting';

/** Lines of the case's document at least this long are looked for in the e-mail (shorter ones can be common). */
const DOCUMENT_LINE_MIN = 30;

/** Paragraphs of a draft at least this long are looked for in the e-mail. */
const PARAGRAPH_MIN = 20;

/** A call of `GET /api/admin/usage` (`recent`). */
interface UsageCallRow {
  purpose: string;
  batch: boolean;
  case: { id: string } | null;
}

/** `GET /api/drafts/{id}` with the moment the draft was started, whose day (UTC) its e-mail names. */
interface DatedDraftRow extends DraftRow {
  created_at: string;
}

/** A text the batch-draft e-mail must not hold, and what it is (for the failure message, without the text). */
interface ForbiddenText {
  what: string;
  text: string;
}

/** Adds the firm's user `email` to the case as an editor (who may start drafts); expects `201`. */
async function addCaseEditor(page: Page, caseId: string, email: string): Promise<void> {
  const directory = await apiJson<{ id: string; email: string }[]>(page, '/api/users/directory');
  const userId = directory.find((user) => user.email === email)?.id;
  if (!userId) throw new Error(`${email} is not in the firm directory`);
  const added = await api(page, `/api/cases/${caseId}/members`, {
    method: 'POST',
    json: { user_id: userId, role: 'editor' },
  });
  expect(added.status, `adding ${email} as an editor of the case`).toBe(201);
}

/** White space collapsed to single spaces, so that a document's line matches across line breaks. */
function collapsed(text: string): string {
  return text.replace(/\s+/g, ' ').trim();
}

/**
 * Checks, in the mail catcher, the one e-mail about the ready batch draft `draft` to `user`, who started it:
 * to `user` only (no copy), plain text marked as sent automatically, the subject and text exactly the
 * backend's own in `language` (`TEXTS` of `draft_emails.py`, with the user's name, `firm`, the draft's day and
 * the link), the link the draft's page (ids only), none of `forbidden` in it; then follows the link in the
 * user's signed-in page, which shows the draft's editor in `language`. Adds the ids of the messages it read
 * to `read`.
 */
async function expectDraftEmail(
  user: NewUser,
  language: Language,
  draft: DatedDraftRow,
  firm: string,
  forbidden: readonly ForbiddenText[],
  read: string[],
): Promise<void> {
  const messages = await waitForMessagesTo(user.email);
  read.push(...messages.map((message) => message.id));
  expect(messages.length, `e-mails to ${user.email} (one per draft)`).toBe(1);
  const [message] = messages;
  if (!message) throw new Error(`No e-mail to ${user.email}`);
  expect(message.to, 'the recipient: the lawyer who started the draft').toEqual([user.email.toLowerCase()]);
  expect([...message.cc, ...message.bcc], 'no other recipient').toEqual([]);
  expect(message.headers['Auto-Submitted'], 'marked as sent automatically').toEqual(['auto-generated']);
  expect(message.html, 'plain text only').toBe('');

  const texts = draftEmailTexts(language);
  const values = { name: user.fullName, firm, date: utcDay(draft.created_at) };
  const { subject } = readyDraftEmail(texts, { ...values, link: '' });
  expect(message.subject, `the subject, in the lawyer's interface language (${language})`).toBe(subject);
  const prefix = `${texts.link_label}: `;
  const link = message.text.split('\n').find((line) => line.startsWith(prefix))?.slice(prefix.length) ?? '';
  expect(link, `the line "${prefix}…" with the link`).not.toBe('');
  const url = new URL(link);
  expect(url.pathname, "the link: the draft's page").toBe(`/cases/${draft.case_id}/drafts/${draft.id}`);
  expect(url.search + url.hash, 'the link: ids only').toBe('');
  const { body } = readyDraftEmail(texts, { ...values, link });
  expect(message.text, `the text, in the lawyer's interface language (${language})`).toBe(body);
  const whole = collapsed(`${message.subject}\n${message.text}`);
  for (const { what, text } of forbidden) expect(whole.includes(collapsed(text)), `the e-mail holds ${what}`).toBe(false);

  // The link, followed in the lawyer's signed-in page, opens the draft (the stack's public URL,
  // VERDICTUM_PUBLIC_URL, may name another host than the journeys use: then its path is followed).
  const here = new URL(user.page.url()).origin;
  if (url.origin !== here) {
    test.info().annotations.push({
      type: 'mail',
      description: `the link's origin ${url.origin} is not the stack's ${here} (VERDICTUM_PUBLIC_URL): its path followed`,
    });
  }
  await user.page.goto(url.origin === here ? link : url.pathname);
  await expect(pageHeading(user.page, draft.title)).toBeVisible({ timeout: CONTENT_TIMEOUT });
  await expect(
    user.page.getByRole('combobox', { name: tr('drafts:version_select.label', {}, language), exact: true }),
  ).toHaveValue('1');
}

/** Clicks the batch-drafting switch on Admin > Settings and confirms; expects the saved state `enabled`. */
async function switchBatchDrafting(page: Page, enabled: boolean): Promise<void> {
  const card = page.getByTestId('batch-drafting');
  // The switch's name also holds its description ("Applies to drafts started after the change…").
  const toggle = card.getByRole('switch', {
    name: new RegExp(`^${escapeRegExp(tr('admin:batch_drafting.switch_label'))}`),
  });
  await expect(toggle).toBeChecked({ checked: !enabled, timeout: CONTENT_TIMEOUT });
  await toggle.click();
  const title = enabled ? tr('admin:batch_drafting.confirm_on_title') : tr('admin:batch_drafting.confirm_off_title');
  const dialog = dialogNamed(page, title);
  await expect(dialog).toContainText(
    enabled ? tr('admin:batch_drafting.confirm_on_text') : tr('admin:batch_drafting.confirm_off_text'),
  );
  const [saved] = await Promise.all([
    apiResponse(page, 'PATCH', '/api/admin/ai-settings'),
    dialog
      .getByRole('button', {
        name: enabled ? tr('admin:batch_drafting.turn_on') : tr('admin:batch_drafting.turn_off'),
        exact: true,
      })
      .click(),
  ]);
  expect(saved.status(), 'PATCH /api/admin/ai-settings').toBe(200);
  expect(saved.request().postDataJSON()).toEqual({ batch_drafting: enabled });
  await expect(
    notificationWith(page, enabled ? tr('admin:batch_drafting.saved_on') : tr('admin:batch_drafting.saved_off')),
  ).toBeVisible();
  await expect(toggle).toBeChecked({ checked: enabled });
  expect((await aiSettings(page)).batch_drafting.enabled).toBe(enabled);
}

test('38 batch drafting: a draft waits for its simulated batch', async ({ page, browser }) => {
  // Up to three batch polls of the deployment (60 s on the Docker stack) plus the uploads and pages.
  test.setTimeout(BATCH_JOURNEY_TIMEOUT);
  const deadline = Date.now() + BATCH_JOURNEY_TIMEOUT;
  const TEMPLATE = '38 template';
  const CASE = '38 case';
  // The e-mail step reads the stack's mail catcher (E2E_MAIL_API); without it, it is skipped and annotated.
  const mailOn = mailCatcherAvailable("Journey 38's batch-draft e-mails (recipient, language, link, no document text)");
  const lawyers: NewUser[] = [];
  const readMessages: string[] = [];
  await signInAs(page, FIRM_A_ADMIN);
  try {
    const before = await aiSettings(page);
    if (!before.batch_drafting.available) {
      const reason = before.batch_drafting.unavailable_reason ?? 'no reason';
      throw new Error(`Batch drafting is not available here (${reason})`);
    }
    if (mailOn) {
      await checkMailCatcher();
      if (!before.batch_drafting.email_enabled) {
        // A catcher to read, but a stack that sends nothing: said before the journey waits for a batch.
        throw new Error(`${MAIL_VARIABLE} is set, but the stack sends no e-mail (VERDICTUM_SMTP_HOST is unset)`);
      }
    }
    const pollSeconds = before.batch_drafting.poll_seconds;
    test.info().annotations.push({ type: 'batch', description: `batch poll ${pollSeconds} s` });
    const firmName = (await me(page)).firm.name;
    const name = uniqueName('E2E template');
    const reference = uniqueName('E2E-BATCH');
    const fixedText = 'Ügyszám: {{case.reference_no}}\nÜgy: {{case.title}}';
    // The case before the template, so that the deferred clean-ups delete the case (with the template's
    // draft) before the template, which can then be deleted permanently.
    const title = uniqueName('E2E batch');
    const { case: created, documents } = await caseWithDocuments(
      page,
      CASE,
      { title, reference_no: reference },
      [CONTRACT_FILE],
    );
    const caseId = created.id;
    const template = await apiJson<TemplateRow>(page, '/api/templates', {
      method: 'POST',
      json: {
        name,
        description: 'Journey 38: one AI section, so that the batch draft needs a single batch.',
        sections: [
          { key: 'e2e_fejlec', title: 'Fejléc', kind: 'fixed', fixed_text: fixedText },
          {
            key: 'e2e_tenyek',
            title: 'Tényállás',
            kind: 'ai',
            instructions: 'Foglald össze röviden a szerződés lényegét a dokumentumok alapján.',
          },
        ],
      },
    });
    deferTemplateDeletion(TEMPLATE, FIRM_A_ADMIN, template.id, name);
    // The drafts are started by fresh lawyers of firm A, editors of the case, so that each one's e-mail goes to
    // an address of this run's own (deactivated at the end, also by the file's `afterEach`). With the mail
    // catcher a second one, in the Hungarian interface, starts a second draft, whose e-mail must be Hungarian.
    const lawyer = await createUser(browser, page, { prefix: 'e2e-batch-lawyer' });
    lawyers.push(lawyer);
    expect((await me(lawyer.page)).locale, "the lawyer's interface language").toBe('en');
    const huLawyer = mailOn ? await createUser(browser, page, { prefix: 'e2e-batch-hu', language: 'hu' }) : null;
    if (huLawyer) {
      lawyers.push(huLawyer);
      expect((await me(huLawyer.page)).locale, "the second lawyer's interface language").toBe('hu');
    }
    for (const user of lawyers) await addCaseEditor(page, caseId, user.email);
    const editorPage = lawyer.page;
    let draftId = '';
    let huDraftId = '';

    await test.step('Admin > Settings: batch drafting switched on (confirmed; the demo note)', async () => {
      // Restored by the file's `afterEach` should the journey stop before it switches it off itself: to off, as
      // the seed has it, also when a killed run left it on (which this step then switches off first).
      deferAiSettingsRestore(RESTORE_BATCH, FIRM_A_ADMIN, { batch_drafting: false }, "firm A's batch drafting off");
      await mainNavigation(page).getByRole('link', { name: tr('nav.admin_settings'), exact: true }).click();
      await expect(pageHeading(page, tr('admin:settings.title'))).toBeVisible({ timeout: CONTENT_TIMEOUT });
      const card = page.getByTestId('batch-drafting');
      await expect(card.getByTestId('batch-drafting-demo')).toHaveText(tr('admin:batch_drafting.demo_note'));
      await expect(card.getByTestId('batch-drafting-unavailable')).toHaveCount(0);
      if (before.batch_drafting.enabled) {
        // Left on by a run that was killed outright: switched off first, as the seed has it.
        test.info().annotations.push({ type: 'cleanup', description: 'batch drafting was on; switched off first' });
        await switchBatchDrafting(page, false);
      }
      await switchBatchDrafting(page, true);
    });

    await test.step("the lawyer's new draft waits for its batch: \"Batch\" in the list, the banner in the editor", async () => {
      await editorPage.goto(`/cases/${caseId}/drafts`);
      await expect(pageHeading(editorPage, title)).toBeVisible({ timeout: CONTENT_TIMEOUT });
      const dialog = await openNewDraftDialog(editorPage);
      const option = templateOption(dialog, name);
      await expect(option).toBeVisible();
      await option.click();
      const draftTitle = uniqueName('e2e-batch-draft');
      await dialog.getByRole('textbox', { name: tr('drafts:new.title_label'), exact: true }).fill(draftTitle);
      const draftsPath = `/api/cases/${caseId}/drafts`;
      const [response] = await Promise.all([
        editorPage.waitForResponse(
          (candidate: Response) =>
            candidate.request().method() === 'POST' && new URL(candidate.url()).pathname === draftsPath,
          { timeout: CONTENT_TIMEOUT },
        ),
        dialog.getByRole('button', { name: tr('drafts:new.submit'), exact: true }).click(),
      ]);
      failOnRateLimit('Generating the batch draft', 'ai', response.status(), response.headers()['retry-after']);
      expect(response.status(), 'POST /drafts').toBe(202);
      const summary = (await response.json()) as DraftRow;
      draftId = summary.id;
      expect(summary.generation_mode, 'the new draft is generated in batch mode').toBe('batch');
      await expect(dialog).toBeHidden();

      const row = editorPage.getByTestId('draft-row').filter({
        has: editorPage.getByRole('link', { name: tr('drafts:list.open', { title: draftTitle }), exact: true }),
      });
      await expect(row).toHaveAttribute('data-generation', 'running');
      await expect(row.getByTestId('draft-generation-batch')).toHaveText(tr('drafts:generation.batch_badge'));
      await expect(editorPage.getByTestId('drafts-polling')).toBeVisible();

      await row.getByRole('link', { name: tr('drafts:list.open', { title: draftTitle }), exact: true }).click();
      await expect(pageHeading(editorPage, draftTitle)).toBeVisible({ timeout: CONTENT_TIMEOUT });
      const banner = editorPage.getByTestId('generation-banner');
      await expect(banner).toHaveAttribute('data-mode', 'batch');
      await expect(banner).toContainText(tr('drafts:generation.batch_title'));
      // Whether an e-mail will be sent follows the stack (SMTP configured or not), never an assumption.
      const meta = await apiJson<{ email_enabled: boolean }>(editorPage, '/api/meta');
      await expect(banner.getByTestId('generation-batch-email')).toHaveText(
        meta.email_enabled ? tr('drafts:generation.batch_email') : tr('drafts:generation.batch_no_email'),
      );
      await expect(editorPage.getByText(tr('drafts:generation.no_version_yet'), { exact: true })).toBeVisible();

      if (huLawyer) {
        // The Hungarian lawyer's draft only for its e-mail: started through the API, right after the first.
        huDraftId = await startDraft(huLawyer.page, caseId, template.id, uniqueName('e2e-batch-draft-hu'));
        const huDraft = await draftDetail(huLawyer.page, huDraftId);
        expect(huDraft.generation_mode, "the Hungarian lawyer's draft is generated in batch mode").toBe('batch');
      }
    });

    await test.step('the batch ends: version 1, the placeholders filled in, the call billed as a batch', async () => {
      // Up to three batch polls, but never past the time the rest of the journey needs: a batch that does not
      // arrive fails here, with this wait's own message, not with the test's timeout.
      const wanted = (pollSeconds * 3 + 120) * 1000;
      const left = deadline - Date.now() - AFTER_BATCH_DRAFT - (mailOn ? MAIL_STEP_RESERVE : 0);
      const draft = await waitForDraft(page, draftId, 1, Math.max(Math.min(wanted, left), 1_000));
      // The editor follows by itself, checking a batch draft every 30 s (`BATCH_DRAFT_POLL_INTERVAL_MS`).
      await expect(editorPage.getByTestId('generation-banner')).toHaveCount(0, {
        timeout: BATCH_PAGE_POLL + CONTENT_TIMEOUT,
      });
      const versionSelect = editorPage.getByRole('combobox', { name: tr('drafts:version_select.label'), exact: true });
      await expect(versionSelect).toHaveValue('1');
      expect(draft.current?.source).toBe('ai_generate');
      const sections = draft.current?.content.sections ?? [];
      expect(sections.map((section) => [section.key, section.kind])).toEqual([
        ['e2e_fejlec', 'fixed'],
        ['e2e_tenyek', 'ai'],
      ]);
      const header = sections[0]?.paragraphs.map((paragraph) => paragraph.text).join('\n') ?? '';
      expect(header).toContain(`Ügyszám: ${reference}`);
      expect(header).toContain(`Ügy: ${title}`);
      expect(sections[1]?.paragraphs.length, 'the AI section has text').toBeGreaterThan(0);
      await expect(editorPage.locator('[data-section-key="e2e_fejlec"]')).toContainText(`Ügyszám: ${reference}`);
      if (huDraftId) {
        // Started a moment later, so it may need one more poll; the same bound.
        const huLeft = deadline - Date.now() - AFTER_BATCH_DRAFT - MAIL_STEP_RESERVE;
        await waitForDraft(page, huDraftId, 1, Math.max(Math.min(wanted, huLeft), 1_000));
      }
      const usage = await apiJson<{ recent: UsageCallRow[] }>(page, '/api/admin/usage');
      const calls = usage.recent.filter((call) => call.case?.id === caseId);
      expect(calls.length, 'AI calls of the batch drafts').toBeGreaterThan(0);
      expect(calls.every((call) => call.batch), 'every call of the drafts ran as a batch').toBe(true);
    });

    if (huLawyer) {
      await test.step('the e-mails: to each lawyer only, in their language, the link opens the draft, no case text', async () => {
        const drafts = [
          await apiJson<DatedDraftRow>(page, `/api/drafts/${draftId}`),
          await apiJson<DatedDraftRow>(page, `/api/drafts/${huDraftId}`),
        ];
        // What the e-mail must never hold: the case's and the drafts' names, the document's lines, the drafts' text.
        const forbidden: ForbiddenText[] = [
          { what: "the case's title", text: title },
          { what: "the case's reference", text: reference },
          { what: "the template's name", text: name },
          { what: "the document's file name", text: CONTRACT_FILE },
        ];
        const [document] = documents;
        if (!document) throw new Error('The case has no document');
        let documentLines = 0;
        for (let pageNo = 1; pageNo <= Math.min(document.page_count ?? 1, 3); pageNo += 1) {
          const { text } = await apiJson<{ text: string }>(page, `/api/documents/${document.id}/pages/${pageNo}`);
          for (const line of text.split('\n').map(collapsed)) {
            if (line.length < DOCUMENT_LINE_MIN) continue;
            documentLines += 1;
            forbidden.push({ what: `line ${documentLines} of the case's document (page ${pageNo})`, text: line });
          }
        }
        expect(documentLines, "lines of the case's document looked for").toBeGreaterThan(0);
        for (const [n, draft] of drafts.entries()) {
          forbidden.push({ what: `the title of draft ${n + 1}`, text: draft.title });
          const paragraphs = (draft.current?.content.sections ?? []).flatMap((section) => section.paragraphs);
          const texts = paragraphs.map((paragraph) => collapsed(paragraph.text)).filter((text) => text.length >= PARAGRAPH_MIN);
          expect(texts.length, `paragraphs of draft ${n + 1} looked for`).toBeGreaterThan(0);
          texts.forEach((text, index) => forbidden.push({ what: `paragraph ${index + 1} of draft ${n + 1}`, text }));
        }
        const [englishDraft, hungarianDraft] = drafts;
        if (!englishDraft || !hungarianDraft) throw new Error('A draft is missing');
        await expectDraftEmail(lawyer, 'en', englishDraft, firmName, forbidden, readMessages);
        await expectDraftEmail(huLawyer, 'hu', hungarianDraft, firmName, forbidden, readMessages);
        await deleteMessages(readMessages.splice(0));
      });
    }

    await test.step('batch drafting switched off again', async () => {
      await page.goto('/admin/settings');
      await expect(pageHeading(page, tr('admin:settings.title'))).toBeVisible({ timeout: CONTENT_TIMEOUT });
      await switchBatchDrafting(page, false);
      await runCleanup(page, RESTORE_BATCH); // already off, as the restore wants it: settles the restore
    });
  } finally {
    if (readMessages.length > 0) await deleteMessages(readMessages).catch(() => undefined);
    for (const user of lawyers) await closePage(user.page);
    await cleanUpNow(page, CASE);
    await cleanUpNow(page, TEMPLATE);
    for (const user of lawyers) await cleanUpNow(page, user.cleanupKey);
    await trySignOut(page);
  }
});
