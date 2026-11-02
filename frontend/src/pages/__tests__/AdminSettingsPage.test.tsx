import { screen, waitFor, within } from '@testing-library/react';
import { describe, expect, it } from 'vitest';
import type { AdminTaxonomyItem, FirmSettings } from '../../api/admin';
import type { Locale } from '../../api/types';
import {
  makeAiSettings,
  makeIndiaTaxonomyItems,
  makeSettings,
  makeTaxonomyItems,
  plain,
} from '../../features/admin/__tests__/adminFixtures';
import i18n, { setLanguage } from '../../i18n';
import { errorResponse, installFetchMock, jsonResponse, type FetchMock } from '../../test/fetchMock';
import { makeAdmin, makeIndiaFirm, makeMeta } from '../../test/fixtures';
import { enterText, renderWithProviders } from '../../test/utils';
import AdminSettingsPage from '../AdminSettingsPage';

function setup(settings: FirmSettings = makeSettings(), taxonomy: AdminTaxonomyItem[] = makeTaxonomyItems()): FetchMock {
  return installFetchMock()
    .on('GET', '/api/meta', makeMeta({ ocr_vision_fallback: true }))
    .on('GET', '/api/admin/settings', settings)
    .on('GET', '/api/admin/ai-settings', makeAiSettings())
    .on('GET', '/api/admin/taxonomy', taxonomy)
    .on('GET', '/api/auth/me', makeAdmin())
    .on('GET', '/api/taxonomy', { case_types: [], procedural_stages: [], objectives: [] });
}

function render(mfaEnabled = true) {
  return renderWithProviders(<AdminSettingsPage />, { me: makeAdmin({ mfa_enabled: mfaEnabled, mfa_verified: mfaEnabled }) });
}

/** An administrator whose account language is `locale` (the account language applies after sign-in). */
function renderInLanguage(locale: Locale) {
  return renderWithProviders(<AdminSettingsPage />, {
    me: makeAdmin({ locale, mfa_enabled: true, mfa_verified: true }),
  });
}

describe('AdminSettingsPage — firm settings', () => {
  it('loads the settings and saves only the changed fields', async () => {
    const api = setup();
    api.on('PATCH', '/api/admin/settings', (request) =>
      jsonResponse({ ...makeSettings(), ...(request.body as Partial<FirmSettings>) }),
    );
    const { user } = render();
    expect(screen.getByRole('heading', { level: 2, name: 'Beállítások' })).toBeInTheDocument();
    const name = await screen.findByLabelText(/Az iroda neve/);
    expect(name).toHaveValue('Kovács & Társai Ügyvédi Iroda');
    expect(screen.getByRole('switch', { name: /Kétlépcsős azonosítás kötelező/ })).not.toBeChecked();
    const budget = screen.getByLabelText('Havi MI-költségkeret (USD)');
    expect(plain((budget as HTMLInputElement).value)).toBe('100,00 USD');
    const save = screen.getByRole('button', { name: 'Beállítások mentése' });
    expect(save).toBeDisabled();

    await user.clear(name);
    // One paste into the cleared (focused) field instead of 38 keystrokes: each keystroke re-renders the whole
    // settings form, which took this test past the 15 s limit in loaded full runs.
    await user.paste('  Kovács & Társai Ügyvédi Iroda Kft.  ');
    expect(name).toHaveValue('  Kovács & Társai Ügyvédi Iroda Kft.  ');
    await user.clear(budget);
    expect(save).toBeEnabled();
    expect(screen.getByText('Mentetlen módosítások vannak.')).toBeInTheDocument();
    await user.click(save);

    await waitFor(() => expect(api.callsTo('PATCH', '/api/admin/settings')).toHaveLength(1));
    expect(api.callsTo('PATCH', '/api/admin/settings')[0]?.body).toEqual({
      name: 'Kovács & Társai Ügyvédi Iroda Kft.',
      monthly_ai_budget_usd: null,
    });
    expect(await screen.findByText('A beállítások elmentve.')).toBeInTheDocument();
    // `me.firm` carries the firm name / MFA policy: it is re-fetched.
    await waitFor(() => expect(api.callsTo('GET', '/api/auth/me').length).toBeGreaterThan(0));
  });

  it('validates the firm name and the budget before saving', async () => {
    const api = setup();
    const { user } = render();
    const name = await screen.findByLabelText(/Az iroda neve/);
    const budget = screen.getByLabelText('Havi MI-költségkeret (USD)');
    const save = screen.getByRole('button', { name: 'Beállítások mentése' });

    await user.clear(name);
    await user.click(save);
    expect(await screen.findByText('Adja meg az iroda nevét.')).toBeInTheDocument();

    await enterText(user, name, 'Kovács Iroda');
    await user.clear(budget);
    await user.type(budget, '100001');
    expect(await screen.findByText('A keret 0 és 100 000 USD között lehet.')).toBeInTheDocument();
    await user.click(save);
    expect(api.callsTo('PATCH', '/api/admin/settings')).toHaveLength(0);

    // Two decimals at most (the third one cannot be typed); Hungarian UI uses a decimal comma.
    await user.clear(budget);
    await user.type(budget, '250.555');
    expect(plain((budget as HTMLInputElement).value)).toBe('250,55 USD');
    expect(screen.queryByText('A keret 0 és 100 000 USD között lehet.')).not.toBeInTheDocument();
  });

  it('warns an admin without MFA before enforcing MFA firm-wide', async () => {
    const api = setup();
    api.on('PATCH', '/api/admin/settings', (request) =>
      jsonResponse({ ...makeSettings(), ...(request.body as Partial<FirmSettings>) }),
    );
    const { user } = render(false);
    const toggle = await screen.findByRole('switch', { name: /Kétlépcsős azonosítás kötelező/ });
    expect(screen.getByText(/a következő műveleténél be kell állítania/)).toBeInTheDocument();
    expect(screen.queryByTestId('mfa-self-warning')).not.toBeInTheDocument();
    await user.click(toggle);
    expect(screen.getByTestId('mfa-self-warning')).toHaveTextContent('Önnek még nincs beállítva a kétlépcsős azonosítás.');
    await user.click(screen.getByRole('button', { name: 'Beállítások mentése' }));
    await waitFor(() => expect(api.callsTo('PATCH', '/api/admin/settings')[0]?.body).toEqual({ mfa_required: true }));
  });

  it.each<[Locale, string]>([['hu', '10,50 USD']])('[%s] shows the budget with two decimals and the currency like the usage page (%s)', async (locale, shown) => {
    const api = setup(makeSettings({ monthly_ai_budget_usd: 10.5 }));
    const { user } = renderInLanguage(locale);
    // The Hindi and Marathi bundles load lazily: look the label up again until it is there.
    const budget = await waitFor(
      () => screen.getByLabelText(i18n.t('admin:settings.budget.label', { lng: locale })) as HTMLInputElement,
    );
    await waitFor(() => expect(plain(budget.value)).toBe(shown));
    // Formatting only: the unchanged amount is not a change, and a typed amount is sent as a number.
    expect(screen.getByRole('button', { name: i18n.t('admin:settings.save', { lng: locale }) })).toBeDisabled();
    await user.clear(budget);
    await user.type(budget, '25');
    expect(plain(budget.value)).toBe(shown.replace('10', '25').replace('50', '00'));
    api.on('PATCH', '/api/admin/settings', (request) =>
      jsonResponse({ ...makeSettings(), ...(request.body as Partial<FirmSettings>) }),
    );
    await user.click(screen.getByRole('button', { name: i18n.t('admin:settings.save', { lng: locale }) }));
    await waitFor(() => expect(api.callsTo('PATCH', '/api/admin/settings')[0]?.body).toEqual({ monthly_ai_budget_usd: 25 }));
  });

  it.each<[Locale, string, string]>([['hu', '1 234,50 USD', '12 345,00 USD']])('[%s] groups the thousands of the budget like the usage page (%s)', async (locale, shown, typed) => {
    // The input showed "US$1234.50" while formatUsd elsewhere writes "US$1,234.50" (retest of t6-tenancy-5).
    const api = setup(makeSettings({ monthly_ai_budget_usd: 1234.5 }));
    const { user } = renderInLanguage(locale);
    const budget = await waitFor(
      () => screen.getByLabelText(i18n.t('admin:settings.budget.label', { lng: locale })) as HTMLInputElement,
    );
    await waitFor(() => expect(plain(budget.value)).toBe(shown));
    await user.clear(budget);
    await user.type(budget, '12345');
    expect(plain(budget.value)).toBe(typed);
    api.on('PATCH', '/api/admin/settings', (request) =>
      jsonResponse({ ...makeSettings(), ...(request.body as Partial<FirmSettings>) }),
    );
    await user.click(screen.getByRole('button', { name: i18n.t('admin:settings.save', { lng: locale }) }));
    await waitFor(() =>
      expect(api.callsTo('PATCH', '/api/admin/settings')[0]?.body).toEqual({ monthly_ai_budget_usd: 12345 }),
    );
  });

  /** The budget input of the rupee interface (the Hindi and Marathi bundles load lazily). */
  async function rupeeBudget(locale: Locale): Promise<HTMLInputElement> {
    return waitFor(
      () => screen.getByLabelText(i18n.t('admin:settings.budget.label_inr', { lng: locale })) as HTMLInputElement,
    );
  }

  function answerPatch(api: FetchMock): void {
    api.on('PATCH', '/api/admin/settings', (request) =>
      jsonResponse({ ...makeSettings(), ...(request.body as Partial<FirmSettings>) }),
    );
  }

  it.each<Locale>(['en', 'hi', 'mr'])('[%s] takes the budget in whole rupees and saves it in US$', async (locale) => {
    const api = setup(makeSettings({ monthly_ai_budget_usd: 10.5 }));
    const { user } = renderInLanguage(locale);
    const budget = await rupeeBudget(locale);
    // US$10.50 × 95.95 = ₹1,007.48, shown in whole rupees.
    await waitFor(() => expect(budget.value).toBe('₹1,007'));
    expect(screen.getByTestId('budget-rate-hint')).toHaveTextContent('₹95.95');
    // The unchanged rupee amount is no change, although ₹1,007 converts back to US$10.49.
    expect(screen.getByRole('button', { name: i18n.t('admin:settings.save', { lng: locale }) })).toBeDisabled();
    await user.clear(budget);
    await user.type(budget, '1234567');
    expect(budget.value).toBe('₹12,34,567');
    answerPatch(api);
    await user.click(screen.getByRole('button', { name: i18n.t('admin:settings.save', { lng: locale }) }));
    await waitFor(() =>
      expect(api.callsTo('PATCH', '/api/admin/settings')[0]?.body).toEqual({ monthly_ai_budget_usd: 12866.77 }),
    );
    // The saved US$12,866.77 reads back as the typed rupees.
    await waitFor(() => expect(budget.value).toBe('₹12,34,567'));
  });

  it('[en] bounds the rupee budget by US$100,000 and saves an empty budget as unlimited', async () => {
    const api = setup(makeSettings({ monthly_ai_budget_usd: 10.5 }));
    const { user } = renderInLanguage('en');
    const budget = await rupeeBudget('en');
    await user.clear(budget);
    await user.type(budget, '9595001');
    expect(await screen.findByText('The budget must be between ₹0 and ₹95,95,000.')).toBeInTheDocument();
    await user.clear(budget);
    await user.type(budget, '9595000');
    expect(screen.queryByText('The budget must be between ₹0 and ₹95,95,000.')).not.toBeInTheDocument();
    await user.clear(budget);
    answerPatch(api);
    await user.click(screen.getByRole('button', { name: 'Save settings' }));
    await waitFor(() =>
      expect(api.callsTo('PATCH', '/api/admin/settings')[0]?.body).toEqual({ monthly_ai_budget_usd: null }),
    );
  });

  it('translates server errors', async () => {
    const api = setup();
    api.on('PATCH', '/api/admin/settings', () =>
      errorResponse(422, 'validation_error', { details: { fields: { monthly_ai_budget_usd: ['out_of_range'] } } }),
    );
    const { user } = render();
    const budget = await screen.findByLabelText('Havi MI-költségkeret (USD)');
    await user.clear(budget);
    await user.type(budget, '500');
    await user.click(screen.getByRole('button', { name: 'Beállítások mentése' }));
    const alert = await screen.findByRole('alert');
    expect(alert).toHaveTextContent('A megadott adatok hibásak vagy hiányosak.');
  });
});

/** The admin of an India-profile firm, English interface. */
function renderIndiaAdmin() {
  return renderWithProviders(<AdminSettingsPage />, {
    me: makeAdmin({ locale: 'en', mfa_enabled: true, mfa_verified: true, firm: makeIndiaFirm() }),
  });
}

const INDIA_SETTINGS = makeSettings({
  name: 'Deshpande & Associates, Advocates',
  legal_profile: 'in',
  default_content_language: 'en',
  ocr_vision_fallback: false,
});

describe('AdminSettingsPage — legal profile, languages and AI vision', () => {
  it('switches a Hungarian firm to the India profile after confirmation, warning that AI vision goes off', async () => {
    const api = setup();
    api.on('PATCH', '/api/admin/settings', (request) =>
      jsonResponse({ ...makeSettings(), ocr_vision_fallback: false, ...(request.body as Partial<FirmSettings>) }),
    );
    const { user } = renderInLanguage('en');
    const profile = await screen.findByRole('combobox', { name: /^Legal profile/ });
    expect(profile).toHaveValue('hu');
    expect([...(profile as HTMLSelectElement).options].map((option) => option.textContent)).toEqual([
      'Hungary (HU)',
      'India (IN)',
    ]);
    // Hungarian firms write in Hungarian only: no default language choice.
    expect(screen.queryByTestId('default-language')).not.toBeInTheDocument();
    expect(screen.getByRole('switch', { name: /AI vision for low-confidence scans/ })).toBeChecked();

    await user.selectOptions(profile, 'in');
    const defaultLanguage = screen.getByTestId('default-language') as HTMLSelectElement;
    expect([...defaultLanguage.options].map((option) => option.textContent)).toEqual(['English', 'Hindi', 'Marathi']);
    expect(defaultLanguage).toHaveValue('en');
    await user.click(screen.getByRole('button', { name: 'Save settings' }));

    const dialog = await screen.findByRole('dialog', { name: 'Switch legal profile?' });
    expect(dialog).toHaveTextContent("The profile's missing default categories and starter templates will be added.");
    expect(within(dialog).getByTestId('profile-confirm-vision-off')).toHaveTextContent(
      'AI vision for low-confidence scans will be switched off for this firm.',
    );
    expect(api.callsTo('PATCH', '/api/admin/settings')).toHaveLength(0);
    await user.click(within(dialog).getByRole('button', { name: 'Save settings' }));
    await waitFor(() => expect(api.callsTo('PATCH', '/api/admin/settings')).toHaveLength(1));
    expect(api.callsTo('PATCH', '/api/admin/settings')[0]?.body).toEqual({
      legal_profile: 'in',
      default_content_language: 'en',
    });
    expect(await screen.findByText('The settings were saved.')).toBeInTheDocument();
  });

  it('cancels a profile switch without saving; no vision warning when the same save sets it', async () => {
    const api = setup();
    const { user } = renderInLanguage('en');
    const profile = await screen.findByRole('combobox', { name: /^Legal profile/ });
    await user.selectOptions(profile, 'in');
    await user.click(screen.getByRole('button', { name: 'Save settings' }));
    let dialog = await screen.findByRole('dialog', { name: 'Switch legal profile?' });
    await user.click(within(dialog).getByRole('button', { name: 'Cancel' }));
    await waitFor(() => expect(screen.queryByRole('dialog')).not.toBeInTheDocument());
    expect(api.callsTo('PATCH', '/api/admin/settings')).toHaveLength(0);

    // Switching AI vision off explicitly in the same save: the dialog has nothing to warn about.
    await user.click(screen.getByRole('switch', { name: /AI vision for low-confidence scans/ }));
    await user.click(screen.getByRole('button', { name: 'Save settings' }));
    dialog = await screen.findByRole('dialog', { name: 'Switch legal profile?' });
    expect(within(dialog).queryByTestId('profile-confirm-vision-off')).not.toBeInTheDocument();
  });

  it('changes the default language and switches AI vision on for an India-profile firm (no confirmation)', async () => {
    const api = setup(INDIA_SETTINGS, makeIndiaTaxonomyItems());
    api.on('PATCH', '/api/admin/settings', (request) =>
      jsonResponse({ ...INDIA_SETTINGS, ...(request.body as Partial<FirmSettings>) }),
    );
    const { user } = renderIndiaAdmin();
    const defaultLanguage = await screen.findByTestId('default-language');
    expect(defaultLanguage).toHaveValue('en');
    await user.selectOptions(defaultLanguage, 'mr');
    const vision = screen.getByRole('switch', { name: /AI vision for low-confidence scans/ });
    expect(vision).not.toBeChecked();
    expect(screen.getByText(/sent as images to the AI provider and re-read\. Charged per page/)).toBeInTheDocument();
    await user.click(vision);
    await user.click(screen.getByRole('button', { name: 'Save settings' }));
    await waitFor(() => expect(api.callsTo('PATCH', '/api/admin/settings')).toHaveLength(1));
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument();
    expect(api.callsTo('PATCH', '/api/admin/settings')[0]?.body).toEqual({
      default_content_language: 'mr',
      ocr_vision_fallback: true,
    });
  });

  it('disables the AI vision switch when the deployment has it off', async () => {
    const api = setup(INDIA_SETTINGS, makeIndiaTaxonomyItems());
    api.on('GET', '/api/meta', makeMeta({ ocr_vision_fallback: false }));
    renderIndiaAdmin();
    expect(await screen.findByTestId('vision-deployment-off')).toHaveTextContent('Switched off for this deployment.');
    expect(screen.getByRole('switch', { name: /AI vision for low-confidence scans/ })).toBeDisabled();
  });

  it('shows the firm switch off when the deployment has AI vision off, and words the profile dialog for it', async () => {
    // A Hungarian firm keeps its own setting on (the default of the profile), the deployment switch is off.
    const api = setup();
    api.on('GET', '/api/meta', makeMeta({ ocr_vision_fallback: false }));
    const { user } = renderInLanguage('en');
    const note = await screen.findByTestId('vision-deployment-off');
    const vision = screen.getByRole('switch', { name: /AI vision for low-confidence scans/ });
    expect(vision).toBeDisabled();
    expect(vision).not.toBeChecked();
    expect(note).toHaveTextContent(
      "Switched off for this deployment. The firm's own setting is on and takes effect once the deployment switch is on.",
    );

    await user.selectOptions(screen.getByRole('combobox', { name: /^Legal profile/ }), 'in');
    await user.click(screen.getByRole('button', { name: 'Save settings' }));
    const dialog = await screen.findByRole('dialog', { name: 'Switch legal profile?' });
    const warning = within(dialog).getByTestId('profile-confirm-vision-off');
    expect(warning).toHaveTextContent("The firm's own setting for AI vision for low-confidence scans will be switched off.");
    expect(warning).toHaveTextContent('once the deployment switch is on, you can switch the firm setting on again');
    expect(warning).not.toHaveTextContent('You can switch it on again in these settings.');
    await user.click(within(dialog).getByRole('button', { name: 'Cancel' }));
    expect(api.callsTo('PATCH', '/api/admin/settings')).toHaveLength(0);
  });

  it('installs the missing defaults of the current profile', async () => {
    const api = setup(INDIA_SETTINGS, makeIndiaTaxonomyItems());
    api.on('POST', '/api/admin/settings/install-defaults', {
      taxonomy_keys: ['case_type:consumer', 'objective:consumer_complaint'],
      template_names: ['Consumer complaint'],
    });
    const { user } = renderIndiaAdmin();
    await user.click(await screen.findByRole('button', { name: 'Install missing defaults' }));
    await waitFor(() => expect(api.callsTo('POST', '/api/admin/settings/install-defaults')).toHaveLength(1));
    expect(await screen.findByText('Installed 2 categories and 1 templates.')).toBeInTheDocument();
    // The category list is reloaded.
    await waitFor(() => expect(api.callsTo('GET', '/api/admin/taxonomy').length).toBeGreaterThan(1));
  });
});

describe('AdminSettingsPage — taxonomy of an India-profile firm', () => {
  it('shows English, Hindi and Marathi labels (no Hungarian column)', async () => {
    setup(INDIA_SETTINGS, makeIndiaTaxonomyItems());
    renderIndiaAdmin();
    const panel = await screen.findByTestId('taxonomy-panel-case_type');
    const headers = within(panel).getAllByRole('columnheader').map((header) => header.textContent);
    expect(headers).toEqual(['Key', 'English label', 'Hindi label', 'Marathi label', 'Order', 'Active', 'Actions']);
    const rows = within(panel).getAllByTestId('taxonomy-row');
    expect(rows[0]).toHaveTextContent('धनादेश अनादर (एनआय कायदा कलम 138)');
    expect(within(rows[1]!).getByText('आपराधिक')).toHaveAttribute('lang', 'hi');
    // A missing Marathi label is shown as a dash.
    expect(within(rows[1]!).getByText('–')).toBeInTheDocument();
  });

  it('adds an item with the English label required and Hindi/Marathi optional', async () => {
    const api = setup(INDIA_SETTINGS, makeIndiaTaxonomyItems());
    api.on('POST', '/api/admin/taxonomy', (request) =>
      jsonResponse({ id: 'cccccccc-cccc-4ccc-8ccc-cccccccccc01', is_active: true, ...(request.body as object) }, { status: 201 }),
    );
    const { user } = renderIndiaAdmin();
    const panel = await screen.findByTestId('taxonomy-panel-case_type');
    const form = within(panel).getByRole('form', { name: 'Add a new item' });
    expect(within(form).queryByLabelText('Hungarian label')).not.toBeInTheDocument();
    await user.click(within(form).getByRole('button', { name: 'Add' }));
    // Only the English label is required.
    expect(within(form).getAllByText('The label must be 1–100 characters.')).toHaveLength(1);

    await enterText(user, within(form).getByLabelText('English label'), 'Arbitration');
    expect(within(form).getByLabelText(/^Key/)).toHaveValue('arbitration');
    await enterText(user, within(form).getByLabelText('Hindi label'), 'मध्यस्थता');
    await user.click(within(form).getByRole('button', { name: 'Add' }));
    await waitFor(() => expect(api.callsTo('POST', '/api/admin/taxonomy')).toHaveLength(1));
    expect(api.callsTo('POST', '/api/admin/taxonomy')[0]?.body).toEqual({
      kind: 'case_type',
      key: 'arbitration',
      label_en: 'Arbitration',
      label_hi: 'मध्यस्थता',
      sort_order: 30,
    });
    expect(await screen.findByText('New item added: Arbitration')).toBeInTheDocument();
  });

  it('edits the Marathi label and removes an emptied Hindi label', async () => {
    const api = setup(INDIA_SETTINGS, makeIndiaTaxonomyItems());
    api.on('PATCH', '/api/admin/taxonomy/bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbb12', (request) =>
      jsonResponse({ ...makeIndiaTaxonomyItems()[1], ...(request.body as object) }),
    );
    const { user } = renderIndiaAdmin();
    const panel = await screen.findByTestId('taxonomy-panel-case_type');
    await user.click(within(panel).getByRole('button', { name: 'Edit Criminal' }));
    const dialog = await screen.findByRole('dialog');
    expect(within(dialog).queryByLabelText('Hungarian label')).not.toBeInTheDocument();
    await user.clear(within(dialog).getByLabelText('Hindi label'));
    await enterText(user, within(dialog).getByLabelText('Marathi label'), 'फौजदारी');
    await user.click(within(dialog).getByRole('button', { name: 'Save' }));
    await waitFor(() =>
      expect(api.callsTo('PATCH', '/api/admin/taxonomy/bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbb12')[0]?.body).toEqual({
        label_hi: null,
        label_mr: 'फौजदारी',
      }),
    );
  });
});

describe('AdminSettingsPage — taxonomy', () => {
  it('lists the three taxonomy kinds and toggles items', async () => {
    const api = setup();
    api.on('PATCH', /\/api\/admin\/taxonomy\/.+/, (request) => {
      const id = request.path.split('/').pop();
      const item = makeTaxonomyItems().find((candidate) => candidate.id === id)!;
      return jsonResponse({ ...item, ...(request.body as object) });
    });
    const { user } = render();
    const panel = await screen.findByTestId('taxonomy-panel-case_type');
    const rows = within(panel).getAllByTestId('taxonomy-row');
    expect(rows.map((row) => row.getAttribute('data-key'))).toEqual(['polgari', 'munkajog']);
    expect(screen.getByRole('tab', { name: /Ügytípusok/ })).toHaveAttribute('aria-selected', 'true');

    const toggle = within(panel).getByRole('switch', { name: 'Munkajog aktív' });
    expect(toggle).not.toBeChecked();
    await user.click(toggle);
    await waitFor(() => expect(api.callsTo('PATCH', '/api/admin/taxonomy/aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaa02')).toHaveLength(1));
    expect(api.callsTo('PATCH', /\/api\/admin\/taxonomy\//)[0]?.body).toEqual({ is_active: true });
    expect(await screen.findByText('Munkajog aktiválva.')).toBeInTheDocument();

    await user.click(screen.getByRole('tab', { name: /Eljárási szakaszok/ }));
    const stages = await screen.findByTestId('taxonomy-panel-procedural_stage');
    expect(within(stages).getByText('Elsőfokú eljárás')).toBeInTheDocument();
    await user.click(screen.getByRole('tab', { name: /Célok/ }));
    expect(await screen.findByText('Keresetlevél')).toBeInTheDocument();
  });

  it('adds an item with a suggested key, validating key and labels', async () => {
    const api = setup();
    api.on('POST', '/api/admin/taxonomy', (request) =>
      jsonResponse({ id: 'bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbb01', is_active: true, ...(request.body as object) }, { status: 201 }),
    );
    const { user } = render();
    const panel = await screen.findByTestId('taxonomy-panel-case_type');
    const form = within(panel).getByRole('form', { name: 'Új elem hozzáadása' });
    const add = within(form).getByRole('button', { name: 'Hozzáadás' });

    await user.click(add);
    expect(within(form).getAllByText('A megnevezés 1–100 karakter lehet.')).toHaveLength(2);
    expect(within(form).getByText(/Az azonosító 2–40 karakteres lehet/)).toBeInTheDocument();

    await enterText(user, within(form).getByLabelText('Magyar megnevezés'), 'Gazdasági jog');
    expect(within(form).getByLabelText(/^Azonosító/)).toHaveValue('gazdasagi_jog');
    await enterText(user, within(form).getByLabelText('Angol megnevezés'), 'Commercial law');
    await user.click(add);

    await waitFor(() => expect(api.callsTo('POST', '/api/admin/taxonomy')).toHaveLength(1));
    expect(api.callsTo('POST', '/api/admin/taxonomy')[0]?.body).toEqual({
      kind: 'case_type',
      key: 'gazdasagi_jog',
      label_hu: 'Gazdasági jog',
      label_en: 'Commercial law',
      sort_order: 30,
    });
    expect(await screen.findByText('Új elem hozzáadva: Gazdasági jog')).toBeInTheDocument();
    expect(within(form).getByLabelText('Magyar megnevezés')).toHaveValue('');
  });

  it('names items by their English label in the English interface', async () => {
    await i18n.changeLanguage('en');
    const api = setup();
    api.on('POST', '/api/admin/taxonomy', (request) =>
      jsonResponse({ id: 'bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbb01', is_active: true, ...(request.body as object) }, { status: 201 }),
    );
    const { user } = renderInLanguage('en');
    const panel = await screen.findByTestId('taxonomy-panel-case_type');
    expect(within(panel).getByRole('switch', { name: 'Employment law active' })).toBeInTheDocument();
    const form = within(panel).getByRole('form', { name: 'Add a new item' });
    await enterText(user, within(form).getByLabelText('Hungarian label'), 'Gazdasági jog');
    await enterText(user, within(form).getByLabelText('English label'), 'Commercial law');
    await user.click(within(form).getByRole('button', { name: 'Add' }));
    expect(await screen.findByText('New item added: Commercial law')).toBeInTheDocument();
  });

  it('names items by their English label, never the Hungarian one, in the Hindi interface', async () => {
    await setLanguage('hi');
    setup();
    renderInLanguage('hi');
    const panel = await screen.findByTestId('taxonomy-panel-case_type');
    expect(i18n.resolvedLanguage).toBe('hi');
    expect(within(panel).getByRole('switch', { name: 'Employment law सक्रिय' })).toBeInTheDocument();
    expect(within(panel).getByRole('button', { name: 'Civil law संपादित करें' })).toBeInTheDocument();
  });

  it('maps a duplicate key from the server onto the key field', async () => {
    const api = setup();
    api.on('POST', '/api/admin/taxonomy', () => errorResponse(409, 'taxonomy_key_exists'));
    const { user } = render();
    const panel = await screen.findByTestId('taxonomy-panel-case_type');
    const form = within(panel).getByRole('form', { name: 'Új elem hozzáadása' });
    await enterText(user, within(form).getByLabelText('Magyar megnevezés'), 'Polgári');
    await user.clear(within(form).getByLabelText(/^Azonosító/));
    await enterText(user, within(form).getByLabelText(/^Azonosító/), 'polgari');
    await enterText(user, within(form).getByLabelText('Angol megnevezés'), 'Civil');
    await user.click(within(form).getByRole('button', { name: 'Hozzáadás' }));
    expect(await within(form).findByText('Ilyen azonosítójú elem már létezik.')).toBeInTheDocument();
  });

  it('edits labels and order, sending only the changes', async () => {
    const api = setup();
    api.on('PATCH', '/api/admin/taxonomy/aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaa01', (request) =>
      jsonResponse({ ...makeTaxonomyItems()[0], ...(request.body as object) }),
    );
    const { user } = render();
    const panel = await screen.findByTestId('taxonomy-panel-case_type');
    await user.click(within(panel).getByRole('button', { name: 'Polgári jog szerkesztése' }));
    const dialog = await screen.findByRole('dialog');
    expect(within(dialog).getByText('Elem szerkesztése: polgari')).toBeInTheDocument();
    const english = within(dialog).getByLabelText('Angol megnevezés');
    await user.clear(english);
    await user.click(within(dialog).getByRole('button', { name: 'Mentés' }));
    expect(await within(dialog).findByText('A megnevezés 1–100 karakter lehet.')).toBeInTheDocument();
    await enterText(user, english, 'Civil law (general)');
    const order = within(dialog).getByLabelText('Sorrend');
    await user.clear(order);
    await user.type(order, '5');
    await user.click(within(dialog).getByRole('button', { name: 'Mentés' }));
    await waitFor(() =>
      expect(api.callsTo('PATCH', '/api/admin/taxonomy/aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaa01')[0]?.body).toEqual({
        label_en: 'Civil law (general)',
        sort_order: 5,
      }),
    );
    await waitFor(() => expect(screen.queryByRole('dialog')).not.toBeInTheDocument());
  });
});
