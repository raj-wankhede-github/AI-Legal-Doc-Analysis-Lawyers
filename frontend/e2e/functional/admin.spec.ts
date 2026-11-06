/**
 * Journeys 20, 22, 23 and 29: *Admin > Settings* of firm B (Horváth Legal Kft.), whose settings the
 * whole firm shares. Each journey reads the setting first, registers its restore with
 * `deferCleanup` before the change (the file's `afterEach` runs it after a failure or a timeout) and
 * puts it back itself at the end.
 *
 * - 20: AI vision for scans is read-only while the deployment has it off (the note says whether the
 *   firm's own setting is on). The legal profile switch to India: *Install missing defaults* is
 *   disabled while the switch is unsaved, the default document language offers the profile's
 *   languages, the confirmation (with the side effect on AI vision) can be cancelled without a
 *   request; once confirmed, the server installs exactly the India categories and starter templates
 *   the firm did not have (audited as `firm.legal_profile_changed`, the default language with the
 *   other settings), the categories table shows the Hindi and Marathi labels, and *Install missing
 *   defaults* then finds nothing to install (nothing audited). Switched back to Hungary in the page
 *   (AI vision restored through the API: the deployment switch keeps it read-only in the page).
 *   Then a renamed Hungarian default template is reinstalled by *Install missing defaults*
 *   (`firm.defaults_installed`), and a second click installs nothing.
 * - 22: *AI model and effort per feature*: the Q&A feature moved off the deployment default (the
 *   Haiku warning while Haiku is chosen), the confirmation lists the change and can be cancelled; the
 *   saved override, its audit entry with the previous and the new values (API and the audit page),
 *   invalid choices refused with `422` past the UI, back to the default. *Batch drafting* switched on
 *   and off through its confirmation (cancel sends nothing), each change audited.
 * - 23: the firm name refused in the form when empty or longer than 200 characters (nothing sent);
 *   the monthly AI budget: typed in whole rupees in English (the rate hint, an amount above the
 *   maximum refused in the form, a minus sign not accepted), saved in US$, shown in rupees on the
 *   usage page and in US$ in Hungarian; a negative, a too large and a three-decimal budget refused
 *   with `422` past the UI; back to unlimited.
 * - 29: *Categories*: a new case type validated in the form (empty labels, an invalid key, a key
 *   that exists), added, offered in the new-case dialog, edited, deactivated (no longer offered,
 *   listed as inactive); the changes are audited.
 *
 * Data: 20 leaves firm B with the India categories and starter templates (a restore cannot remove
 * them; the API never deletes categories or templates) and one renamed, inactive copy of a
 * Hungarian default template per run; 29 leaves one inactive case type per run; 22 and 23 leave
 * nothing changed. Each test signs out at the end.
 */
import type { Page } from '@playwright/test';
import { CONTENT_TIMEOUT, ensureLanguage } from '../support/app';
import { escapeRegExp, tr } from '../support/i18n';
import {
  type AiChoice,
  aiSettings,
  type AiSettings,
  api,
  apiJson,
  apiResponse,
  budgetValue,
  cleanupPending,
  deferAiSettingsRestore,
  deferCleanup,
  deferFirmSettingsRestore,
  dismissNotifications,
  expect,
  type FirmSettings,
  firmSettings,
  flipSwitch,
  formField,
  mainNavigation,
  me,
  monthlyBudget,
  nextFrames,
  notificationWith,
  pageHeading,
  recordRequests,
  restoreFirmSettings,
  restoreUiLanguage,
  RUN_STAMP,
  runCleanup,
  runDeferredCleanups,
  settleCleanup,
  signInAs,
  test,
  trySignOut,
  uniqueName,
  updateFirmSettings,
  usageReport,
} from './support';
import {
  auditIds,
  FIRM_B_ADMIN,
  hungarianUsdText,
  newAuditEntries,
  openAdminPage,
  rateText,
  rupeesText,
  SEEDED_LOCALE,
  usdInrRate,
} from './support-g2';

// Every test of this file: what a failed, timed-out or interrupted journey left changed is put back
// in a browser of its own (see `deferCleanup`).
test.afterEach(({ browser }) => runDeferredCleanups(browser));

/** The firm settings form, the AI model card and the batch card of the settings page. */
function settingsForm(page: Page) {
  return page.getByTestId('firm-settings');
}

/**
 * The answer to the write `method path` that `action` (a click) sends. The notifications still shown
 * are closed first, so a notification asserted afterwards is the one this write caused.
 */
async function savedWith(
  page: Page,
  method: 'PATCH' | 'POST',
  path: string | RegExp,
  action: () => Promise<unknown>,
) {
  await dismissNotifications(page);
  const [response] = await Promise.all([apiResponse(page, method, path), action()]);
  return response;
}

// ---------------------------------------------------------------------------------------------
// 20 Legal profile switch and Install missing defaults
// ---------------------------------------------------------------------------------------------

/** Firm B's profile settings in the seed (`FIRM_B`; a Hungarian firm has AI vision on). */
const FIRM_B_SEED_PROFILE = { legal_profile: 'hu', default_content_language: 'hu', ocr_vision_fallback: true } as const;

/**
 * Defaults of the India profile the journey looks for (`backend/verdictum/legal_content/in_taxonomy.py`
 * and `in_templates.py`): a case type and a starter template.
 */
const INDIA_CASE_TYPE = 'cheque_dishonour';
const INDIA_STARTER_TEMPLATE = 'Complaint – cheque dishonour (NI Act ss.138/142) – English';

/**
 * The Hungarian default template that is renamed (and deactivated) so that *Install missing defaults*
 * has something to reinstall (`services/template_library.py`; firm B has it from the seed, and no
 * journey uses it). Each run leaves one inactive renamed copy in firm B. `null` leaves the step out
 * (product owner's choice; default: checked).
 */
const RENAMED_TEMPLATE: string | null = 'Munkajogi jogi vélemény';

/** Keys of the deferred restores of journey 20. */
const RESTORE_PROFILE = '20 firm B legal profile';
const REINSTALL_TEMPLATE = '20 firm B renamed template';

/** A row of `GET /api/admin/taxonomy`. */
interface AdminTaxonomyItem {
  id: string;
  kind: string;
  key: string;
  label_hu: string;
  label_en: string;
  is_active: boolean;
}

/** A row of `GET /api/templates` (the fields the journeys read and send back). */
interface TemplateRow {
  id: string;
  name: string;
  description: string | null;
  case_type: string | null;
  procedural_stage: string | null;
  objective: string | null;
  language: string;
  is_active: boolean;
  is_starter: boolean;
  sections: { key: string; title: string; kind: string; instructions: string; fixed_text: string; required: boolean }[];
}

async function adminTaxonomy(page: Page): Promise<AdminTaxonomyItem[]> {
  return apiJson<AdminTaxonomyItem[]>(page, '/api/admin/taxonomy');
}

async function allTemplates(page: Page): Promise<TemplateRow[]> {
  return apiJson<TemplateRow[]>(page, '/api/templates?include_inactive=true');
}

/** `POST /api/admin/settings/install-defaults` (for a clean-up). */
async function installDefaults(page: Page): Promise<{ taxonomy_keys: string[]; template_names: string[] }> {
  return apiJson(page, '/api/admin/settings/install-defaults', { method: 'POST' });
}

test('20 legal profile switch and install missing defaults', async ({ page }) => {
  await signInAs(page, FIRM_B_ADMIN);
  try {
    // Before: firm B is a Hungarian firm. A profile left on India by a run killed outright is reset first.
    let before: FirmSettings = await firmSettings(page);
    if (before.legal_profile !== 'hu') {
      test.info().annotations.push({ type: 'cleanup', description: "firm B's legal profile was India; reset first" });
      await restoreFirmSettings(page, FIRM_B_SEED_PROFILE);
      before = await firmSettings(page);
    }
    const meta = await apiJson<{ ocr_vision_fallback: boolean }>(page, '/api/meta');
    const taxonomyBefore = new Set((await adminTaxonomy(page)).map((item) => `${item.kind}:${item.key}`));
    const templatesBefore = new Set((await allTemplates(page)).map((template) => template.name));
    const switchesBefore = await auditIds(page, 'firm.legal_profile_changed');
    const installsBefore = await auditIds(page, 'firm.defaults_installed');
    const updatesBefore = await auditIds(page, 'settings.updated');

    await test.step('India chosen: the form follows the profile, the confirmation can be cancelled', async () => {
      await openAdminPage(page, 'settings');
      const form = settingsForm(page);
      const profile = formField(form, tr('admin:settings.profile'));
      const install = form.getByRole('button', { name: tr('admin:settings.install_defaults'), exact: true });
      const save = form.getByRole('button', { name: tr('admin:settings.save'), exact: true });
      await expect(profile).toHaveValue('hu');
      // A Hungarian firm has one document language: no default language to choose.
      await expect(formField(form, tr('admin:settings.default_language'))).toHaveCount(0);
      await expect(install).toBeEnabled();
      await expect(save).toBeDisabled();
      // AI vision for scans: the deployment switch is the master switch. While it is off, the firm's
      // switch is shown off and read-only, and the note says whether the firm's own setting is on.
      const vision = form.getByRole('switch', {
        name: new RegExp(`^${escapeRegExp(tr('admin:settings.vision_fallback'))}`),
      });
      if (meta.ocr_vision_fallback) {
        await expect(vision).toBeEnabled();
        await expect(vision).toBeChecked({ checked: before.ocr_vision_fallback });
      } else {
        await expect(vision).toBeDisabled();
        await expect(vision).not.toBeChecked();
        await expect(form.getByTestId('vision-deployment-off')).toHaveText(
          tr(
            before.ocr_vision_fallback
              ? 'admin:settings.vision_fallback_deployment_off_firm_on'
              : 'admin:settings.vision_fallback_deployment_off',
          ),
        );
      }

      await profile.selectOption('in');
      await expect(form.getByText(tr('admin:settings.unsaved'), { exact: true })).toBeVisible();
      // Installing the current profile's defaults waits until the switch is saved.
      await expect(install).toBeDisabled();
      const language = formField(form, tr('admin:settings.default_language'));
      await expect(language).toHaveValue('en');
      await expect(language.locator('option')).toHaveText(
        ['en', 'hi', 'mr'].map((code) => tr(`content_languages.${code}`)),
      );

      // The confirmation names what the switch adds; cancelled, nothing is sent.
      const patches = recordRequests(page, 'PATCH', '/api/admin/settings');
      await save.click();
      const confirm = page.getByRole('dialog', { name: tr('admin:settings.profile_confirm_title'), exact: true });
      await expect(confirm).toBeVisible();
      await expect(confirm).toContainText(tr('admin:settings.profile_confirm_text'));
      const visionOff = confirm.getByTestId('profile-confirm-vision-off');
      if (before.ocr_vision_fallback) {
        // India firms start without AI vision, so the switch turns the firm's own switch off.
        await expect(visionOff).toHaveText(
          tr(
            meta.ocr_vision_fallback
              ? 'admin:settings.profile_confirm_vision_off'
              : 'admin:settings.profile_confirm_vision_off_deployment_off',
          ),
        );
      } else {
        await expect(visionOff).toHaveCount(0);
      }
      await confirm.getByRole('button', { name: tr('actions.cancel'), exact: true }).click();
      await expect(confirm).toBeHidden();
      await nextFrames(page);
      expect(patches, 'a cancelled profile switch was sent').toEqual([]);
      expect((await firmSettings(page)).legal_profile).toBe('hu');
    });

    await test.step('the switch saved: exactly the missing India defaults installed and audited', async () => {
      deferFirmSettingsRestore(
        RESTORE_PROFILE,
        FIRM_B_ADMIN,
        {
          legal_profile: before.legal_profile,
          default_content_language: before.default_content_language,
          ocr_vision_fallback: before.ocr_vision_fallback,
        },
        "firm B's legal profile back to Hungary",
      );
      const form = settingsForm(page);
      await form.getByRole('button', { name: tr('admin:settings.save'), exact: true }).click();
      const confirm = page.getByRole('dialog', { name: tr('admin:settings.profile_confirm_title'), exact: true });
      const patched = await savedWith(page, 'PATCH', '/api/admin/settings', () =>
        confirm.getByRole('button', { name: tr('admin:settings.save'), exact: true }).click(),
      );
      expect(patched.status(), 'PATCH /api/admin/settings').toBe(200);
      expect(patched.request().postDataJSON(), 'the switch saved more than the profile').toEqual({
        legal_profile: 'in',
        default_content_language: 'en',
      });
      await expect(notificationWith(page, tr('admin:settings.saved'))).toBeVisible();

      const after = await firmSettings(page);
      expect(after.legal_profile).toBe('in');
      expect(after.default_content_language).toBe('en');
      expect(after.ocr_vision_fallback, 'AI vision after the switch to India').toBe(false);

      // What the switch installed is what the firm did not have, and the audit entry says so.
      const taxonomyAfter = await adminTaxonomy(page);
      const templatesAfter = await allTemplates(page);
      const addedKeys = taxonomyAfter.map((item) => `${item.kind}:${item.key}`).filter((key) => !taxonomyBefore.has(key));
      const addedTemplates = templatesAfter.map((item) => item.name).filter((name) => !templatesBefore.has(name));
      const [switched, ...more] = await newAuditEntries(page, 'firm.legal_profile_changed', switchesBefore);
      expect(more, 'one firm.legal_profile_changed entry for one switch').toEqual([]);
      expect(switched?.actor?.email).toBe(FIRM_B_ADMIN);
      const details = switched?.details ?? {};
      expect(details['from']).toBe('hu');
      expect(details['to']).toBe('in');
      expect([...((details['taxonomy_keys'] as string[] | undefined) ?? [])].sort()).toEqual(addedKeys.sort());
      expect([...((details['template_names'] as string[] | undefined) ?? [])].sort()).toEqual(addedTemplates.sort());
      // AI vision is a side effect of the switch (audited with it); the default language was part of
      // the request, so it is audited with the other settings.
      if (before.ocr_vision_fallback) expect(details['ocr_vision_fallback']).toEqual({ from: true, to: false });
      expect(details['default_content_language']).toBeUndefined();
      const [updated] = await newAuditEntries(page, 'settings.updated', updatesBefore);
      expect(updated?.details).toEqual({ changes: { default_content_language: { from: 'hu', to: 'en' } } });
      test.info().annotations.push({
        type: 'profile switch',
        description:
          `installed ${addedKeys.length} categories and ${addedTemplates.length} templates ` +
          '(none once a run has installed them)',
      });

      // The India defaults are there and usable: a case type and a starter template, active.
      const caseType = taxonomyAfter.find((item) => item.kind === 'case_type' && item.key === INDIA_CASE_TYPE);
      expect(caseType?.is_active, `the India case type ${INDIA_CASE_TYPE}`).toBe(true);
      const starter = templatesAfter.find((item) => item.name === INDIA_STARTER_TEMPLATE);
      expect(starter?.is_active, `the India starter template ${INDIA_STARTER_TEMPLATE}`).toBe(true);
      expect(starter?.is_starter).toBe(true);
      expect(starter?.language).toBe('en');

      // The page follows: India in the form, the categories table with the Hindi and Marathi labels.
      await expect(formField(form, tr('admin:settings.profile'))).toHaveValue('in');
      await expect(form.getByText(tr('admin:settings.unsaved'), { exact: true })).toHaveCount(0);
      const categories = page.getByTestId('taxonomy-manager');
      for (const column of ['label_en', 'label_hi', 'label_mr'] as const) {
        await expect(
          categories.getByRole('columnheader', { name: tr(`admin:taxonomy.columns.${column}`), exact: true }),
        ).toBeVisible({ timeout: CONTENT_TIMEOUT });
      }
      await expect(
        categories.getByRole('columnheader', { name: tr('admin:taxonomy.columns.label_hu'), exact: true }),
      ).toHaveCount(0);
      const row = categories.locator(`[data-testid="taxonomy-row"][data-key="${INDIA_CASE_TYPE}"]`);
      await expect(row).toHaveAttribute('data-active', 'true');
      await expect(row).toContainText(caseType?.label_en ?? INDIA_CASE_TYPE);
    });

    await test.step('Install missing defaults finds nothing missing after the switch', async () => {
      const form = settingsForm(page);
      const install = form.getByRole('button', { name: tr('admin:settings.install_defaults'), exact: true });
      await expect(install).toBeEnabled();
      const installed = await savedWith(page, 'POST', '/api/admin/settings/install-defaults', () => install.click());
      expect(installed.status()).toBe(200);
      expect(await installed.json()).toEqual({ taxonomy_keys: [], template_names: [] });
      await expect(notificationWith(page, tr('admin:settings.installed', { taxonomy: 0, templates: 0 }))).toBeVisible();
      const audited = await newAuditEntries(page, 'firm.defaults_installed', installsBefore);
      expect(audited, 'an empty install is not audited').toEqual([]);
    });

    await test.step('back to Hungary in the page', async () => {
      const form = settingsForm(page);
      const profile = formField(form, tr('admin:settings.profile'));
      await profile.selectOption('hu');
      await expect(formField(form, tr('admin:settings.default_language'))).toHaveCount(0);
      await form.getByRole('button', { name: tr('admin:settings.save'), exact: true }).click();
      const confirm = page.getByRole('dialog', { name: tr('admin:settings.profile_confirm_title'), exact: true });
      // A Hungarian firm keeps the firm's AI vision setting: no side effect to warn about.
      await expect(confirm.getByTestId('profile-confirm-vision-off')).toHaveCount(0);
      const patched = await savedWith(page, 'PATCH', '/api/admin/settings', () =>
        confirm.getByRole('button', { name: tr('admin:settings.save'), exact: true }).click(),
      );
      expect(patched.status()).toBe(200);
      expect(patched.request().postDataJSON()).toEqual({ legal_profile: 'hu', default_content_language: 'hu' });
      await expect(notificationWith(page, tr('admin:settings.saved'))).toBeVisible();
      await expect(profile).toHaveValue('hu');
      // A switch never turns AI vision on again: the restore sets it through the API (the page keeps the
      // switch read-only while the deployment has AI vision off) and reads every value back.
      await runCleanup(page, RESTORE_PROFILE);
      const restored = await firmSettings(page);
      expect(restored.legal_profile).toBe(before.legal_profile);
      expect(restored.default_content_language).toBe(before.default_content_language);
      expect(restored.ocr_vision_fallback).toBe(before.ocr_vision_fallback);
      const [back] = await newAuditEntries(page, 'firm.legal_profile_changed', switchesBefore);
      expect(back?.details?.['to']).toBe('hu');
    });

    await test.step('a renamed default template is reinstalled; a second click installs nothing', async () => {
      const name = RENAMED_TEMPLATE;
      if (name === null) {
        test.info().annotations.push({ type: 'reinstall', description: 'left out (RENAMED_TEMPLATE is null)' });
        return;
      }
      // The Hungarian default template renamed (and deactivated) as an administrator might: the firm
      // now lacks a default by its name.
      const original = (await allTemplates(page)).find((template) => template.name === name && template.is_active);
      if (!original) throw new Error(`Firm B has no active template "${name}" (the demo seed installs it)`);
      deferCleanup(REINSTALL_TEMPLATE, FIRM_B_ADMIN, `reinstall the default template ${name}`, async (p) => {
        await installDefaults(p);
      });
      const renamed = `${name} (${uniqueName('e2e-renamed')})`;
      const replaced = await api(page, `/api/templates/${original.id}`, {
        method: 'PUT',
        json: {
          name: renamed,
          description: original.description,
          case_type: original.case_type,
          procedural_stage: original.procedural_stage,
          objective: original.objective,
          language: original.language,
          is_active: false,
          sections: original.sections.map(({ key, title, kind, instructions, fixed_text, required }) => ({
            key,
            title,
            kind,
            instructions,
            fixed_text,
            required,
          })),
        },
      });
      expect(replaced.status, 'PUT /api/templates/{id} (rename and deactivate)').toBe(200);

      await page.reload();
      await expect(pageHeading(page, tr('admin:settings.title'))).toBeVisible({ timeout: CONTENT_TIMEOUT });
      const install = settingsForm(page).getByRole('button', {
        name: tr('admin:settings.install_defaults'),
        exact: true,
      });
      const first = await savedWith(page, 'POST', '/api/admin/settings/install-defaults', () => install.click());
      expect(first.status()).toBe(200);
      expect(await first.json()).toEqual({ taxonomy_keys: [], template_names: [name] });
      await expect(notificationWith(page, tr('admin:settings.installed', { taxonomy: 0, templates: 1 }))).toBeVisible();
      settleCleanup(REINSTALL_TEMPLATE);
      const reinstalled = (await allTemplates(page)).find((template) => template.name === name && template.is_active);
      expect(reinstalled, 'the reinstalled default template').toBeDefined();
      expect(reinstalled?.id, 'the reinstalled template is a new one').not.toBe(original.id);
      const [audited, ...others] = await newAuditEntries(page, 'firm.defaults_installed', installsBefore);
      expect(others, 'one firm.defaults_installed entry').toEqual([]);
      expect(audited?.details).toEqual({ legal_profile: 'hu', taxonomy_keys: [], template_names: [name] });

      const second = await savedWith(page, 'POST', '/api/admin/settings/install-defaults', () => install.click());
      expect(await second.json()).toEqual({ taxonomy_keys: [], template_names: [] });
      await expect(notificationWith(page, tr('admin:settings.installed', { taxonomy: 0, templates: 0 }))).toBeVisible();
      expect(await newAuditEntries(page, 'firm.defaults_installed', installsBefore)).toHaveLength(1);
    });
  } finally {
    await trySignOut(page);
  }
});

// ---------------------------------------------------------------------------------------------
// 22 AI model and effort per feature, batch drafting
// ---------------------------------------------------------------------------------------------

/** Product names of the models a firm may choose (`aiModelLabel` of `features/admin/adminUtils.ts`). */
const MODEL_LABELS: Readonly<Record<string, string>> = {
  'claude-opus-5-5': 'Claude Opus 5.5',
  'claude-sonnet-5-5': 'Claude Sonnet 5.5',
  'claude-haiku-5-5': 'Claude Haiku 5.5',
};
const HAIKU = 'claude-haiku-5-5';
const SONNET = 'claude-sonnet-5-5';

/** The feature whose model the journey changes (Q&A: the cheapest to get wrong, no job runs on it here). */
const AI_FEATURE = 'qa';

/** Keys of the deferred restores of journey 22. */
const RESTORE_AI_SETTINGS = '22 firm B AI settings';

/** "Claude Opus 5.5, effort Medium" (`ai_models.choice`). */
function choiceText(choice: AiChoice): string {
  return tr('admin:ai_models.choice', {
    model: MODEL_LABELS[choice.model] ?? choice.model,
    effort: tr(`admin:ai_models.efforts.${choice.effort}`),
  });
}

/** One side of a change line: the choice, with "(deployment default)" for the default. */
function sideText(choice: AiChoice, isDefault: boolean): string {
  return isDefault ? tr('admin:ai_models.default_suffix', { choice: choiceText(choice) }) : choiceText(choice);
}

function featureState(settings: AiSettings, feature: string) {
  const item = settings.features.find((entry) => entry.feature === feature);
  if (!item) throw new Error(`GET /api/admin/ai-settings has no feature ${feature}`);
  return item;
}

test('22 AI model and effort per feature and batch drafting', async ({ page }) => {
  await signInAs(page, FIRM_B_ADMIN);
  try {
    let before = await aiSettings(page);
    if (featureState(before, AI_FEATURE).override !== null || before.batch_drafting.enabled) {
      // Left by a run killed outright: back to the seed (no overrides, batch drafting off) first.
      test.info().annotations.push({ type: 'cleanup', description: "firm B's AI settings were changed; reset first" });
      await apiJson(page, '/api/admin/ai-settings', {
        method: 'PATCH',
        json: { features: { [AI_FEATURE]: null }, batch_drafting: false },
      });
      before = await aiSettings(page);
    }
    const defaultChoice = featureState(before, AI_FEATURE).default;
    const efforts = before.models.find((model) => model.model === SONNET)?.efforts ?? [];
    const effort = defaultChoice.model === SONNET && defaultChoice.effort === 'low' ? 'high' : 'low';
    expect(efforts, `the efforts of ${SONNET}`).toContain(effort);
    const target: AiChoice = { model: SONNET, effort };
    const featureTitle = tr(`admin:ai_models.features.${AI_FEATURE}.title`);
    const changesBefore = await auditIds(page, 'firm.ai_model_settings_changed');
    const batchBefore = await auditIds(page, 'firm.ai_batch_drafting_changed');
    deferAiSettingsRestore(
      RESTORE_AI_SETTINGS,
      FIRM_B_ADMIN,
      { features: { [AI_FEATURE]: null }, batch_drafting: before.batch_drafting.enabled },
      "firm B's Q&A model and batch drafting back to the deployment default and off",
    );

    await test.step('the Q&A feature moved off the deployment default', async () => {
      await openAdminPage(page, 'settings');
      const card = page.getByTestId('ai-model-settings');
      if (before.llm_provider === 'demo') {
        await expect(card.getByTestId('ai-models-demo')).toHaveText(tr('admin:ai_models.demo_note'));
      }
      const section = card.getByTestId(`ai-feature-${AI_FEATURE}`);
      const useDefault = section.getByRole('checkbox', {
        name: tr('admin:ai_models.use_default', { choice: choiceText(defaultChoice) }),
        exact: true,
      });
      const model = section.getByRole('combobox', { name: tr('admin:ai_models.model_label', { feature: featureTitle }) });
      const effortSelect = section.getByRole('combobox', {
        name: tr('admin:ai_models.effort_label', { feature: featureTitle }),
      });
      const save = card.getByRole('button', { name: tr('admin:ai_models.save'), exact: true });
      await expect(useDefault).toBeChecked();
      await expect(model).toBeDisabled();
      await expect(effortSelect).toBeDisabled();
      await expect(save).toBeDisabled();

      await useDefault.uncheck();
      await expect(model).toBeEnabled();
      await expect(save).toBeEnabled();
      // Haiku shows its warning while it is chosen.
      await model.selectOption(HAIKU);
      await expect(section.getByTestId(`ai-haiku-warning-${AI_FEATURE}`)).toHaveText(tr('admin:ai_models.haiku_warning'));
      await model.selectOption(SONNET);
      await expect(section.getByTestId(`ai-haiku-warning-${AI_FEATURE}`)).toHaveCount(0);
      await effortSelect.selectOption(target.effort);

      // The confirmation lists the change; cancelled, nothing is sent.
      const patches = recordRequests(page, 'PATCH', '/api/admin/ai-settings');
      const expectedLine = tr('admin:ai_models.change', {
        feature: featureTitle,
        from: sideText(defaultChoice, true),
        to: sideText(target, false),
      });
      await save.click();
      const confirm = page.getByRole('dialog', { name: tr('admin:ai_models.confirm_title'), exact: true });
      await expect(confirm).toContainText(tr('admin:ai_models.confirm_text'));
      await expect(confirm.getByRole('listitem')).toHaveText([expectedLine]);
      await confirm.getByRole('button', { name: tr('actions.cancel'), exact: true }).click();
      await expect(confirm).toBeHidden();
      await nextFrames(page);
      expect(patches, 'a cancelled AI settings change was sent').toEqual([]);

      await save.click();
      const patched = await savedWith(page, 'PATCH', '/api/admin/ai-settings', () =>
        confirm.getByRole('button', { name: tr('admin:ai_models.save'), exact: true }).click(),
      );
      expect(patched.status()).toBe(200);
      expect(patched.request().postDataJSON()).toEqual({ features: { [AI_FEATURE]: target } });
      await expect(notificationWith(page, tr('admin:ai_models.saved'))).toBeVisible();
      const saved = featureState(await aiSettings(page), AI_FEATURE);
      expect(saved.override).toEqual(target);
      expect(saved.effective).toEqual(target);
      await expect(useDefault).not.toBeChecked();
      await expect(model).toHaveValue(SONNET);
      await expect(effortSelect).toHaveValue(target.effort);

      // The audit entry: previous (the default) and new values.
      const [entry, ...more] = await newAuditEntries(page, 'firm.ai_model_settings_changed', changesBefore);
      expect(more, 'one audit entry for one changed feature').toEqual([]);
      expect(entry?.details).toEqual({
        feature: AI_FEATURE,
        previous_model: defaultChoice.model,
        previous_effort: defaultChoice.effort,
        previous_is_default: true,
        new_model: target.model,
        new_effort: target.effort,
        new_is_default: false,
      });
      expect(entry?.actor?.email).toBe(FIRM_B_ADMIN);

      // ... and the audit page writes it out.
      // A deep link may carry a narrower action prefix than the filter offers.
      await page.goto('/admin/audit?action=firm.ai_');
      await expect(pageHeading(page, tr('admin:audit.title'))).toBeVisible({ timeout: CONTENT_TIMEOUT });
      const row = page.locator('[data-testid="audit-row"][data-action="firm.ai_model_settings_changed"]').first();
      await expect(row.getByTestId('audit-ai-change')).toHaveText(expectedLine, { timeout: CONTENT_TIMEOUT });
      await expect(row).toContainText(tr('admin:audit.actions.firm_ai_model_settings_changed'));
    });

    await test.step('invalid choices are refused past the UI and change nothing', async () => {
      const cases = [
        {
          json: { features: { [AI_FEATURE]: { model: 'gpt-4o', effort: 'low' } } },
          field: `features.${AI_FEATURE}.model`,
          code: 'unknown_model',
        },
        {
          json: { features: { [AI_FEATURE]: { model: SONNET, effort: 'turbo' } } },
          field: `features.${AI_FEATURE}.effort`,
          code: 'unsupported_effort',
        },
        { json: { features: { chat: null } }, field: 'features.chat', code: 'unknown_feature' },
      ];
      for (const item of cases) {
        const refused = await api<{ error?: { details?: { fields?: Record<string, string[]> } } }>(
          page,
          '/api/admin/ai-settings',
          { method: 'PATCH', json: item.json },
        );
        expect(refused.status, JSON.stringify(item.json)).toBe(422);
        expect(refused.code).toBe('validation_error');
        expect(refused.body?.error?.details?.fields?.[item.field]).toEqual([item.code]);
      }
      expect(featureState(await aiSettings(page), AI_FEATURE).override).toEqual(target);
    });

    await test.step('batch drafting switched on and off through its confirmation', async () => {
      await openAdminPage(page, 'settings');
      const card = page.getByTestId('batch-drafting');
      // The switch is named by its label and its description.
      const toggle = card.getByRole('switch', {
        name: new RegExp(`^${escapeRegExp(tr('admin:batch_drafting.switch_label'))}`),
      });
      const flip = (): Promise<void> => flipSwitch(page, toggle);
      await expect(toggle).not.toBeChecked({ timeout: CONTENT_TIMEOUT });
      await expect(card.getByTestId('batch-drafting-tradeoffs')).toContainText(
        tr(
          before.batch_drafting.email_enabled
            ? 'admin:batch_drafting.tradeoff_email'
            : 'admin:batch_drafting.tradeoff_email_off',
        ),
      );
      if (before.llm_provider === 'demo') {
        await expect(card.getByTestId('batch-drafting-demo')).toHaveText(tr('admin:batch_drafting.demo_note'));
      }
      if (!before.batch_drafting.available) {
        // This deployment cannot use batches: the switch stays off and the API refuses it.
        test.info().annotations.push({
          type: 'batch drafting',
          description: `unavailable: ${before.batch_drafting.unavailable_reason}`,
        });
        await expect(card.getByTestId('batch-drafting-unavailable')).toBeVisible();
        await expect(toggle).toBeDisabled();
        const refused = await api(page, '/api/admin/ai-settings', { method: 'PATCH', json: { batch_drafting: true } });
        expect(refused.status).toBe(409);
        expect(refused.code).toBe('ai_batch_unavailable');
        return;
      }
      const patches = recordRequests(page, 'PATCH', '/api/admin/ai-settings');
      await flip();
      const confirmOn = page.getByRole('dialog', { name: tr('admin:batch_drafting.confirm_on_title'), exact: true });
      await expect(confirmOn).toContainText(tr('admin:batch_drafting.confirm_on_text'));
      await confirmOn.getByRole('button', { name: tr('actions.cancel'), exact: true }).click();
      await expect(confirmOn).toBeHidden();
      await nextFrames(page);
      expect(patches, 'a cancelled batch switch was sent').toEqual([]);
      await expect(toggle).not.toBeChecked();

      await flip();
      const on = await savedWith(page, 'PATCH', '/api/admin/ai-settings', () =>
        confirmOn.getByRole('button', { name: tr('admin:batch_drafting.turn_on'), exact: true }).click(),
      );
      expect(on.request().postDataJSON()).toEqual({ batch_drafting: true });
      await expect(notificationWith(page, tr('admin:batch_drafting.saved_on'))).toBeVisible();
      await expect(toggle).toBeChecked();
      expect((await aiSettings(page)).batch_drafting.enabled).toBe(true);

      await flip();
      const confirmOff = page.getByRole('dialog', { name: tr('admin:batch_drafting.confirm_off_title'), exact: true });
      await expect(confirmOff).toContainText(tr('admin:batch_drafting.confirm_off_text'));
      const off = await savedWith(page, 'PATCH', '/api/admin/ai-settings', () =>
        confirmOff.getByRole('button', { name: tr('admin:batch_drafting.turn_off'), exact: true }).click(),
      );
      expect(off.request().postDataJSON()).toEqual({ batch_drafting: false });
      await expect(notificationWith(page, tr('admin:batch_drafting.saved_off'))).toBeVisible();
      await expect(toggle).not.toBeChecked();
      expect((await aiSettings(page)).batch_drafting.enabled).toBe(false);

      const switched = await newAuditEntries(page, 'firm.ai_batch_drafting_changed', batchBefore);
      expect(switched.map((entry) => entry.details)).toEqual([
        { previous: true, new: false },
        { previous: false, new: true },
      ]);
    });

    await test.step('the Q&A feature back on the deployment default', async () => {
      await page.reload();
      const card = page.getByTestId('ai-model-settings');
      const section = card.getByTestId(`ai-feature-${AI_FEATURE}`);
      const useDefault = section.getByRole('checkbox', {
        name: tr('admin:ai_models.use_default', { choice: choiceText(defaultChoice) }),
        exact: true,
      });
      await expect(useDefault).not.toBeChecked({ timeout: CONTENT_TIMEOUT });
      await useDefault.check();
      await card.getByRole('button', { name: tr('admin:ai_models.save'), exact: true }).click();
      const confirm = page.getByRole('dialog', { name: tr('admin:ai_models.confirm_title'), exact: true });
      await expect(confirm.getByRole('listitem')).toHaveText([
        tr('admin:ai_models.change', {
          feature: featureTitle,
          from: sideText(target, false),
          to: sideText(defaultChoice, true),
        }),
      ]);
      const patched = await savedWith(page, 'PATCH', '/api/admin/ai-settings', () =>
        confirm.getByRole('button', { name: tr('admin:ai_models.save'), exact: true }).click(),
      );
      expect(patched.request().postDataJSON()).toEqual({ features: { [AI_FEATURE]: null } });
      await expect(notificationWith(page, tr('admin:ai_models.saved'))).toBeVisible();
      const restored = featureState(await aiSettings(page), AI_FEATURE);
      expect(restored.override).toBeNull();
      expect(restored.effective).toEqual(defaultChoice);
      const [back] = await newAuditEntries(page, 'firm.ai_model_settings_changed', changesBefore);
      expect(back?.details?.['new_is_default']).toBe(true);
      settleCleanup(RESTORE_AI_SETTINGS);
    });
  } finally {
    await trySignOut(page);
  }
});

// ---------------------------------------------------------------------------------------------
// 23 AI budget: rupees in English, US$ in Hungarian, validation
// ---------------------------------------------------------------------------------------------

/** Firm B's budget in the seed: unlimited. */
const FIRM_B_SEED_BUDGET: number | null = null;
/** The budget the journey saves, in whole rupees at the default rate (₹9,595 = US$100.00 at 95.95). */
const BUDGET_USD = 100;
/** Upper bound of the budget in US$ (`MAX_BUDGET_USD`, `schemas/admin.py`). */
const MAX_BUDGET_USD = 100_000;

const RESTORE_BUDGET = '23 firm B budget';
const RESTORE_LANGUAGE = '23 firm B admin language';

test('23 AI budget in rupees and US$ with validation', async ({ page }) => {
  await signInAs(page, FIRM_B_ADMIN);
  try {
    let previous = await monthlyBudget(page);
    if (previous === BUDGET_USD) {
      test.info().annotations.push({ type: 'cleanup', description: `firm B's budget was US$${BUDGET_USD}; reset first` });
      await updateFirmSettings(page, { monthly_ai_budget_usd: FIRM_B_SEED_BUDGET });
      previous = FIRM_B_SEED_BUDGET;
    }
    const rate = await usdInrRate(page);
    const rupees = Math.round(BUDGET_USD * rate);
    deferFirmSettingsRestore(
      RESTORE_BUDGET,
      FIRM_B_ADMIN,
      { monthly_ai_budget_usd: previous },
      `firm B's budget back to ${String(previous)}`,
    );

    await test.step('the firm name: required and at most 200 characters, refused in the form', async () => {
      await openAdminPage(page, 'settings');
      const form = settingsForm(page);
      const name = formField(form, tr('admin:settings.firm.name'));
      const save = form.getByRole('button', { name: tr('admin:settings.save'), exact: true });
      const original = await name.inputValue();
      const patches = recordRequests(page, 'PATCH', '/api/admin/settings');
      await name.fill('x'.repeat(201));
      await expect(form.getByText(tr('admin:settings.firm.name_too_long'), { exact: true })).toBeVisible();
      await save.click();
      await name.fill('   ');
      await save.click();
      await expect(form.getByText(tr('admin:settings.firm.name_required'), { exact: true })).toBeVisible();
      await nextFrames(page);
      expect(patches, 'an invalid firm name was sent').toEqual([]);
      // Typed back, it is no change.
      await name.fill(original);
      await expect(form.getByText(tr('admin:settings.firm.name_required'), { exact: true })).toHaveCount(0);
      await expect(save).toBeDisabled();
      expect((await firmSettings(page)).name).toBe(original);
    });

    await test.step('English: whole rupees, the rate hint, values the form refuses', async () => {
      const form = settingsForm(page);
      const input = form.getByRole('textbox', { name: tr('admin:settings.budget.label_inr'), exact: true });
      const save = form.getByRole('button', { name: tr('admin:settings.save'), exact: true });
      await expect(input).toBeVisible({ timeout: CONTENT_TIMEOUT });
      await expect(form.getByTestId('budget-rate-hint')).toHaveText(
        tr('admin:money.rate_hint', { rate: await rateText(page, rate) }),
      );
      if (previous === null) {
        await expect(input).toHaveValue('');
        await expect(input).toHaveAttribute('placeholder', tr('admin:settings.budget.placeholder'));
      }

      // Above the maximum (US$100,000 in rupees): the field says so and there is nothing to save.
      const maxRupees = Math.floor(MAX_BUDGET_USD * rate + 1e-6);
      await input.fill(String(maxRupees + 1));
      const tooLarge = tr('admin:settings.budget.errors.budget_range_inr', { max: await rupeesText(page, maxRupees, 1, 0) });
      await expect(form.getByText(tooLarge, { exact: true })).toBeVisible();
      await expect(save).toBeDisabled();
      // The field takes no minus sign (negative budgets do not exist).
      await input.fill('-500');
      await expect(input).toHaveValue('₹500');

      // A valid amount: whole rupees with Indian grouping, saved as US$.
      await input.fill(String(rupees));
      await expect(input).toHaveValue(await rupeesText(page, rupees, 1, 0));
      await expect(form.getByText(tr('admin:settings.unsaved'), { exact: true })).toBeVisible();
      const patched = await savedWith(page, 'PATCH', '/api/admin/settings', () => save.click());
      expect(patched.status()).toBe(200);
      expect(patched.request().postDataJSON(), 'the budget is sent in US$').toEqual({ monthly_ai_budget_usd: BUDGET_USD });
      await expect(notificationWith(page, tr('admin:settings.saved'))).toBeVisible();
      expect(await monthlyBudget(page), 'the stored budget (US$)').toBe(BUDGET_USD);
      await page.reload();
      await expect(input).toHaveValue(await rupeesText(page, rupees, 1, 0), { timeout: CONTENT_TIMEOUT });
    });

    await test.step('the usage page shows the budget in rupees', async () => {
      const spent = Number((await usageReport(page)).budget.spent_this_month_usd);
      await openAdminPage(page, 'usage');
      const card = page.getByTestId('budget-card');
      await expect(card).toHaveAttribute('data-budget-kind', 'limited', { timeout: CONTENT_TIMEOUT });
      await expect(card).toContainText(
        tr('admin:usage.budget.spent_of', {
          spent: await rupeesText(page, spent, rate),
          limit: await rupeesText(page, BUDGET_USD, rate),
        }),
      );
      await expect(page.getByTestId('usage-rate-hint')).toHaveText(
        tr('admin:money.rate_hint', { rate: await rateText(page, rate) }),
      );
    });

    await test.step('budgets the API refuses: negative, above the maximum, more than two decimals', async () => {
      for (const value of [-1, MAX_BUDGET_USD + 0.01, 12.345]) {
        const refused = await api(page, '/api/admin/settings', { method: 'PATCH', json: { monthly_ai_budget_usd: value } });
        expect(refused.status, `PATCH monthly_ai_budget_usd=${value}`).toBe(422);
        expect(refused.code).toBe('validation_error');
      }
      expect(await monthlyBudget(page), 'a refused budget changed the stored one').toBe(BUDGET_USD);
    });

    await test.step('Hungarian: the same budget in US$', async () => {
      deferCleanup(RESTORE_LANGUAGE, FIRM_B_ADMIN, `the UI language of ${FIRM_B_ADMIN} back to ${SEEDED_LOCALE}`, (p) =>
        restoreUiLanguage(p, SEEDED_LOCALE),
      );
      await ensureLanguage(page, 'hu');
      await openAdminPage(page, 'settings', 'hu');
      const form = settingsForm(page);
      const input = form.getByRole('textbox', { name: tr('admin:settings.budget.label', {}, 'hu'), exact: true });
      await expect(input).toHaveValue(await hungarianUsdText(page, BUDGET_USD), { timeout: CONTENT_TIMEOUT });
      await expect(form.getByTestId('budget-rate-hint')).toHaveCount(0);
      const spent = Number((await usageReport(page)).budget.spent_this_month_usd);
      await openAdminPage(page, 'usage', 'hu');
      const card = page.getByTestId('budget-card');
      await expect(card).toContainText(
        tr(
          'admin:usage.budget.spent_of',
          { spent: await hungarianUsdText(page, spent), limit: await hungarianUsdText(page, BUDGET_USD) },
          'hu',
        ),
        { timeout: CONTENT_TIMEOUT },
      );
      await expect(page.getByTestId('usage-rate-hint')).toHaveCount(0);
      await ensureLanguage(page, SEEDED_LOCALE);
      expect((await me(page)).locale).toBe(SEEDED_LOCALE);
      settleCleanup(RESTORE_LANGUAGE);
    });

    await test.step('back to the previous budget in the page', async () => {
      await openAdminPage(page, 'settings');
      const form = settingsForm(page);
      const input = form.getByRole('textbox', { name: tr('admin:settings.budget.label_inr'), exact: true });
      if (previous === null) {
        await input.fill('');
        const patched = await savedWith(page, 'PATCH', '/api/admin/settings', () =>
          form.getByRole('button', { name: tr('admin:settings.save'), exact: true }).click(),
        );
        expect(patched.request().postDataJSON()).toEqual({ monthly_ai_budget_usd: null });
        await expect(notificationWith(page, tr('admin:settings.saved'))).toBeVisible();
      }
      await runCleanup(page, RESTORE_BUDGET);
      expect(budgetValue((await firmSettings(page)).monthly_ai_budget_usd)).toBe(previous);
    });
  } finally {
    await trySignOut(page);
  }
});

// ---------------------------------------------------------------------------------------------
// 29 Categories (taxonomy)
// ---------------------------------------------------------------------------------------------

const DEACTIVATE_CATEGORY = '29 firm B category';

/** `GET /api/taxonomy` (active items, and the inactive ones apart). */
interface TaxonomyResponse {
  case_types: { key: string }[];
  inactive: { case_types: { key: string }[] };
}

/** Opens *Cases > New case* and reports whether the case type select offers `label` (it is searchable). */
async function newCaseOffers(page: Page, label: string): Promise<void> {
  await mainNavigation(page).getByRole('link', { name: tr('nav.cases'), exact: true }).click();
  await expect(pageHeading(page, tr('cases:title'))).toBeVisible({ timeout: CONTENT_TIMEOUT });
  await page.getByRole('button', { name: tr('cases:new_case'), exact: true }).first().click();
  const dialog = page.getByRole('dialog', { name: tr('cases:create.title'), exact: true });
  await expect(dialog).toBeVisible();
  const select = formField(dialog, tr('cases:fields.case_type'));
  await expect(select).toBeEnabled({ timeout: CONTENT_TIMEOUT });
  await select.fill(label);
}

/** Closes the case type dropdown and the new-case dialog without creating a case. */
async function closeNewCaseDialog(page: Page): Promise<void> {
  const dialog = page.getByRole('dialog', { name: tr('cases:create.title'), exact: true });
  await page.keyboard.press('Escape'); // the dropdown
  await dialog.getByRole('button', { name: tr('actions.cancel'), exact: true }).click();
  await expect(dialog).toBeHidden();
}

test('29 categories added, edited and deactivated', async ({ page }) => {
  await signInAs(page, FIRM_B_ADMIN);
  const key = uniqueName('e2e').replace(/-/g, '_');
  const huLabel = `E2E ügytípus ${RUN_STAMP}`;
  const enLabel = `E2E case type ${RUN_STAMP}`;
  const renamed = `${enLabel} (renamed)`;
  try {
    expect(key).toMatch(/^[a-z0-9][a-z0-9_]{1,39}$/);
    // Test case types that a run killed outright left active are deactivated first.
    for (const item of await adminTaxonomy(page)) {
      if (item.kind === 'case_type' && item.key.startsWith('e2e_') && item.is_active) {
        test.info().annotations.push({ type: 'cleanup', description: `the test case type ${item.key} was active` });
        await apiJson(page, `/api/admin/taxonomy/${item.id}`, { method: 'PATCH', json: { is_active: false } });
      }
    }
    const createdBefore = await auditIds(page, 'taxonomy.created');
    const updatedBefore = await auditIds(page, 'taxonomy.updated');
    deferCleanup(DEACTIVATE_CATEGORY, FIRM_B_ADMIN, `deactivate the test case type ${key}`, async (p) => {
      const item = (await adminTaxonomy(p)).find((row) => row.kind === 'case_type' && row.key === key);
      if (item?.is_active) {
        await apiJson(p, `/api/admin/taxonomy/${item.id}`, { method: 'PATCH', json: { is_active: false } });
      }
    });

    const manager = page.getByTestId('taxonomy-manager');
    const addForm = manager.getByRole('form', { name: tr('admin:taxonomy.add_title'), exact: true });
    const huField = formField(addForm, tr('admin:taxonomy.columns.label_hu'));
    const enField = formField(addForm, tr('admin:taxonomy.columns.label_en'));
    const keyField = formField(addForm, tr('admin:taxonomy.columns.key'));
    const add = addForm.getByRole('button', { name: tr('admin:taxonomy.add'), exact: true });

    await test.step('the add form refuses empty labels, an invalid key and an existing key', async () => {
      await openAdminPage(page, 'settings');
      const caseTypes = manager.getByRole('tab', {
        name: new RegExp(`^${escapeRegExp(tr('admin:taxonomy.kinds.case_type'))}`),
      });
      await expect(caseTypes).toHaveAttribute('aria-selected', 'true', { timeout: CONTENT_TIMEOUT });
      const posts = recordRequests(page, 'POST', '/api/admin/taxonomy');
      await add.click();
      await expect(addForm.getByText(tr('admin:taxonomy.errors.label_invalid'), { exact: true })).toHaveCount(2);
      await expect(addForm.getByText(tr('admin:taxonomy.errors.key_invalid'), { exact: true })).toBeVisible();
      // The first label suggests a key; a key with spaces and punctuation is refused in the form.
      await huField.fill(huLabel);
      await expect(keyField).not.toHaveValue('');
      await enField.fill(enLabel);
      await keyField.fill('Bad key!');
      await expect(keyField).toHaveValue('bad key!');
      await add.click();
      await expect(addForm.getByText(tr('admin:taxonomy.errors.label_invalid'), { exact: true })).toHaveCount(0);
      await expect(addForm.getByText(tr('admin:taxonomy.errors.key_invalid'), { exact: true })).toBeVisible();
      await nextFrames(page);
      expect(posts, 'an invalid category was sent').toEqual([]);
      // A key the firm has already (a seeded case type) is refused by the server.
      const existing = (await adminTaxonomy(page)).find((item) => item.kind === 'case_type');
      if (!existing) throw new Error('Firm B has no case type');
      await keyField.fill(existing.key);
      const refused = await savedWith(page, 'POST', '/api/admin/taxonomy', () => add.click());
      expect(refused.status()).toBe(409);
      await expect(addForm.getByText(tr('errors:taxonomy_key_exists'), { exact: true })).toBeVisible();
    });

    await test.step('a new case type added and offered for new cases', async () => {
      await keyField.fill(key);
      const created = await savedWith(page, 'POST', '/api/admin/taxonomy', () => add.click());
      expect(created.status()).toBe(201);
      expect(created.request().postDataJSON()).toMatchObject({
        kind: 'case_type',
        key,
        label_hu: huLabel,
        label_en: enLabel,
      });
      await expect(notificationWith(page, tr('admin:taxonomy.added', { label: enLabel }))).toBeVisible();
      await expect(huField).toHaveValue('');
      const row = manager.locator(`[data-testid="taxonomy-row"][data-key="${key}"]`);
      await expect(row).toHaveAttribute('data-active', 'true');
      await expect(row).toContainText(huLabel);
      await expect(row).toContainText(enLabel);
      const [audited] = await newAuditEntries(page, 'taxonomy.created', createdBefore);
      expect(audited?.actor?.email).toBe(FIRM_B_ADMIN);

      const offered = await apiJson<TaxonomyResponse>(page, '/api/taxonomy');
      expect(offered.case_types.map((item) => item.key)).toContain(key);
      await newCaseOffers(page, enLabel);
      await expect(page.getByRole('option', { name: enLabel, exact: true })).toBeVisible();
      await closeNewCaseDialog(page);
    });

    await test.step('the label edited, then the case type deactivated', async () => {
      await openAdminPage(page, 'settings');
      const row = manager.locator(`[data-testid="taxonomy-row"][data-key="${key}"]`);
      await row.getByRole('button', { name: tr('admin:taxonomy.edit_label', { label: enLabel }), exact: true }).click();
      const editor = page.getByRole('dialog', { name: tr('admin:taxonomy.edit_title', { key }), exact: true });
      await formField(editor, tr('admin:taxonomy.columns.label_en')).fill(renamed);
      const edited = await savedWith(page, 'PATCH', /^\/api\/admin\/taxonomy\/[^/]+$/, () =>
        editor.getByRole('button', { name: tr('actions.save'), exact: true }).click(),
      );
      expect(edited.status()).toBe(200);
      expect(edited.request().postDataJSON()).toEqual({ label_en: renamed });
      await expect(notificationWith(page, tr('admin:taxonomy.updated'))).toBeVisible();
      await expect(editor).toBeHidden();
      await expect(row).toContainText(renamed);

      const toggled = await savedWith(page, 'PATCH', /^\/api\/admin\/taxonomy\/[^/]+$/, () =>
        flipSwitch(
          page,
          row.getByRole('switch', { name: tr('admin:taxonomy.active_toggle', { label: renamed }), exact: true }),
        ),
      );
      expect(toggled.request().postDataJSON()).toEqual({ is_active: false });
      await expect(notificationWith(page, tr('admin:taxonomy.deactivated', { label: renamed }))).toBeVisible();
      await expect(row).toHaveAttribute('data-active', 'false');
      settleCleanup(DEACTIVATE_CATEGORY);
      const updates = await newAuditEntries(page, 'taxonomy.updated', updatedBefore);
      expect(updates, 'two taxonomy.updated entries (the label, the active flag)').toHaveLength(2);

      // Inactive: kept on existing data, no longer offered for new cases.
      const offered = await apiJson<TaxonomyResponse>(page, '/api/taxonomy');
      expect(offered.case_types.map((item) => item.key)).not.toContain(key);
      expect(offered.inactive.case_types.map((item) => item.key)).toContain(key);
      await newCaseOffers(page, renamed);
      await expect(page.getByRole('option', { name: renamed, exact: true })).toHaveCount(0);
      await expect(page.getByText(tr('cases:form.nothing_found'), { exact: true })).toBeVisible();
      await closeNewCaseDialog(page);
    });
    expect(cleanupPending(DEACTIVATE_CATEGORY)).toBe(false);
  } finally {
    await trySignOut(page);
  }
});
