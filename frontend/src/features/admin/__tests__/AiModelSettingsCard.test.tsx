import { screen, waitFor, within } from '@testing-library/react';
import { describe, expect, it } from 'vitest';
import type { UpdateAiModelSettingsRequest } from '../../../api/admin';
import AdminSettingsPage from '../../../pages/AdminSettingsPage';
import { errorResponse, installFetchMock, jsonResponse, type FetchMock } from '../../../test/fetchMock';
import { makeAdmin, makeMe, makeMeta } from '../../../test/fixtures';
import { renderWithProviders } from '../../../test/utils';
import { AiModelSettingsCard } from '../AiModelSettingsCard';
import { makeAiSettings, makeSettings, makeTaxonomyItems } from './adminFixtures';

const SONNET = 'claude-sonnet-5-5';
const HAIKU = 'claude-haiku-5-5';

function setup(settings = makeAiSettings()): FetchMock {
  return installFetchMock()
    .on('GET', '/api/meta', makeMeta())
    .on('GET', '/api/auth/me', makeAdmin())
    .on('GET', '/api/admin/ai-settings', settings);
}

function renderCard(locale: 'en' | 'hu' = 'en') {
  return renderWithProviders(<AiModelSettingsCard />, {
    me: makeAdmin({ locale, mfa_enabled: true, mfa_verified: true }),
  });
}

async function feature(name: string): Promise<HTMLElement> {
  return screen.findByTestId(`ai-feature-${name}`);
}

describe('AiModelSettingsCard', () => {
  it('shows every feature on its deployment default, the demo note and no Haiku warning', async () => {
    setup();
    renderCard();
    expect(await screen.findByRole('heading', { name: 'AI model and effort per feature' })).toBeInTheDocument();
    expect(screen.getByTestId('ai-models-demo')).toHaveTextContent('does not call Claude');
    for (const [name, title, effort] of [
      ['analysis', 'Guided analysis', 'High'],
      ['draft', 'Draft generation', 'High'],
      ['revise', 'Revise with AI', 'High'],
      ['qa', 'Questions and answers', 'Medium'],
      ['ocr', 'AI reading of scanned pages', 'Low'],
    ] as const) {
      const row = await feature(name);
      expect(within(row).getByRole('heading', { name: title })).toBeInTheDocument();
      const checkbox = within(row).getByRole('checkbox', {
        name: `Use the deployment default: Claude Opus 5.5, effort ${effort}`,
      });
      expect(checkbox).toBeChecked();
      expect(within(row).getByRole('combobox', { name: `Model: ${title}` })).toBeDisabled();
      expect(within(row).getByRole('combobox', { name: `Effort: ${title}` })).toBeDisabled();
    }
    expect(screen.queryByTestId(/ai-haiku-warning/)).not.toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Save AI settings' })).toBeDisabled();
  });

  it('saves a changed feature after confirmation and sends only that feature', async () => {
    const api = setup();
    api.on('PATCH', '/api/admin/ai-settings', (request) => {
      const qa = (request.body as UpdateAiModelSettingsRequest).features?.qa ?? { model: '', effort: '' };
      return jsonResponse(makeAiSettings({ features: [{ feature: 'qa', override: qa, effective: qa }] }));
    });
    const { user } = renderCard();
    const row = await feature('qa');
    await user.click(within(row).getByRole('checkbox'));
    await user.selectOptions(within(row).getByRole('combobox', { name: 'Model: Questions and answers' }), SONNET);
    await user.selectOptions(within(row).getByRole('combobox', { name: 'Effort: Questions and answers' }), 'high');
    expect(screen.getByText('There are unsaved changes.')).toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: 'Save AI settings' }));

    const dialog = await screen.findByTestId('ai-models-confirm');
    expect(dialog).toHaveTextContent('every lawyer and assistant');
    expect(dialog).toHaveTextContent(
      'Questions and answers: Claude Opus 5.5, effort Medium (deployment default) → Claude Sonnet 5.5, effort High',
    );
    expect(api.callsTo('PATCH', '/api/admin/ai-settings')).toHaveLength(0);
    await user.click(within(dialog).getByRole('button', { name: 'Save AI settings' }));

    await waitFor(() => expect(api.callsTo('PATCH', '/api/admin/ai-settings')).toHaveLength(1));
    expect(api.callsTo('PATCH', '/api/admin/ai-settings')[0]?.body).toEqual({
      features: { qa: { model: SONNET, effort: 'high' } },
    });
    expect(await screen.findByText('The AI settings were saved.')).toBeInTheDocument();
  });

  it('warns about Haiku and returns an overridden feature to the default with null', async () => {
    const haiku = { model: HAIKU, effort: 'low' };
    const api = setup(makeAiSettings({ features: [{ feature: 'ocr', override: haiku, effective: haiku }] }));
    api.on('PATCH', '/api/admin/ai-settings', () => jsonResponse(makeAiSettings()));
    const { user } = renderCard();
    const ocr = await feature('ocr');
    expect(within(ocr).getByRole('checkbox')).not.toBeChecked();
    expect(within(ocr).getByRole('combobox', { name: 'Model: AI reading of scanned pages' })).toHaveValue(HAIKU);
    expect(screen.getByTestId('ai-haiku-warning-ocr')).toHaveTextContent('five times');
    expect(screen.getByTestId('ai-haiku-warning-ocr')).toHaveTextContent('at most 80,000 tokens of case passages');

    // choosing Haiku for another feature shows the warning there as well
    const draft = await feature('draft');
    await user.click(within(draft).getByRole('checkbox'));
    await user.selectOptions(within(draft).getByRole('combobox', { name: 'Model: Draft generation' }), HAIKU);
    expect(screen.getByTestId('ai-haiku-warning-draft')).toBeInTheDocument();
    await user.click(within(draft).getByRole('checkbox')); // back to the default: no change, no warning
    expect(screen.queryByTestId('ai-haiku-warning-draft')).not.toBeInTheDocument();

    await user.click(within(ocr).getByRole('checkbox'));
    expect(screen.queryByTestId('ai-haiku-warning-ocr')).not.toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: 'Save AI settings' }));
    const dialog = await screen.findByTestId('ai-models-confirm');
    expect(dialog).toHaveTextContent(
      'AI reading of scanned pages: Claude Haiku 5.5, effort Low → Claude Opus 5.5, effort Low (deployment default)',
    );
    await user.click(within(dialog).getByRole('button', { name: 'Save AI settings' }));
    await waitFor(() => expect(api.callsTo('PATCH', '/api/admin/ai-settings')).toHaveLength(1));
    expect(api.callsTo('PATCH', '/api/admin/ai-settings')[0]?.body).toEqual({ features: { ocr: null } });
  });

  it('warns at effort xhigh and max that an answer can be cut off at the feature output cap', async () => {
    const max = { model: SONNET, effort: 'max' };
    setup(makeAiSettings({ features: [{ feature: 'qa', override: max, effective: max }] }));
    const { user } = renderCard();
    expect(await screen.findByTestId('ai-cap-hint-qa')).toHaveTextContent(
      'At effort Maximum Claude thinks longer, and an answer can be cut off at this feature\'s output limit of 16,000 tokens per call',
    );
    // the defaults (high, medium, low) show no hint
    for (const name of ['analysis', 'draft', 'revise', 'ocr']) {
      expect(screen.queryByTestId(`ai-cap-hint-${name}`)).not.toBeInTheDocument();
    }

    const analysis = await feature('analysis');
    await user.click(within(analysis).getByRole('checkbox'));
    await user.selectOptions(within(analysis).getByRole('combobox', { name: 'Effort: Guided analysis' }), 'xhigh');
    expect(screen.getByTestId('ai-cap-hint-analysis')).toHaveTextContent('Extra high');
    expect(screen.getByTestId('ai-cap-hint-analysis')).toHaveTextContent('32,000 tokens');
    await user.selectOptions(within(analysis).getByRole('combobox', { name: 'Effort: Guided analysis' }), 'high');
    expect(screen.queryByTestId('ai-cap-hint-analysis')).not.toBeInTheDocument();
  });

  it('shows the output cap hint in Hungarian', async () => {
    const xhigh = { model: 'claude-opus-5-5', effort: 'xhigh' };
    setup(makeAiSettings({ features: [{ feature: 'analysis', override: xhigh, effective: xhigh }] }));
    renderCard('hu');
    const hint = await screen.findByTestId('ai-cap-hint-analysis');
    expect(hint).toHaveTextContent('Nagyon magas alaposságnál a Claude tovább gondolkodik');
    expect(hint.textContent).toMatch(/32\s000 token/);
  });

  it('shows a server validation error and keeps the form', async () => {
    const api = setup();
    api.on('PATCH', '/api/admin/ai-settings', () =>
      errorResponse(422, 'validation_error', {
        details: { fields: { 'features.analysis.model': ['unknown_model'] } },
      }),
    );
    const { user } = renderCard();
    const row = await feature('analysis');
    await user.click(within(row).getByRole('checkbox'));
    await user.click(screen.getByRole('button', { name: 'Save AI settings' }));
    await user.click(within(await screen.findByTestId('ai-models-confirm')).getByRole('button', { name: 'Save AI settings' }));
    expect(await screen.findByRole('alert')).toBeInTheDocument();
    expect(within(row).getByRole('checkbox')).not.toBeChecked();
  });

  it('is in Hungarian for a Hungarian administrator', async () => {
    setup();
    renderCard('hu');
    expect(await screen.findByRole('heading', { name: 'MI-modell és alaposság funkciónként' })).toBeInTheDocument();
    expect(
      screen.getByRole('checkbox', { name: 'A telepítés alapértelmezése: Claude Opus 5.5, alaposság: Közepes' }),
    ).toBeInTheDocument();
  });

  it.each(['lawyer', 'assistant'] as const)('renders and fetches nothing for a %s', async (role) => {
    const api = setup();
    renderWithProviders(<AiModelSettingsCard />, { me: makeMe({ role, locale: 'en' }) });
    await new Promise((resolve) => setTimeout(resolve, 20));
    expect(screen.queryByTestId('ai-model-settings')).not.toBeInTheDocument();
    expect(screen.queryByText(/model|effort/i)).not.toBeInTheDocument();
    expect(api.callsTo('GET', '/api/admin/ai-settings')).toHaveLength(0);
  });

  it('is part of the administrator settings page', async () => {
    setup()
      .on('GET', '/api/admin/settings', makeSettings())
      .on('GET', '/api/admin/taxonomy', makeTaxonomyItems())
      .on('GET', '/api/taxonomy', { case_types: [], procedural_stages: [], objectives: [] });
    renderWithProviders(<AdminSettingsPage />, { me: makeAdmin({ locale: 'en', mfa_enabled: true, mfa_verified: true }) });
    expect(await screen.findByTestId('ai-model-settings')).toBeInTheDocument();
    expect(await screen.findByTestId('ai-feature-qa')).toBeInTheDocument();
  });
});
