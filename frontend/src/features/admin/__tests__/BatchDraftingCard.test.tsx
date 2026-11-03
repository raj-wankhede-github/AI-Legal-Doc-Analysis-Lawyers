import { screen, waitFor, within } from '@testing-library/react';
import { describe, expect, it } from 'vitest';
import type { AiModelSettings, BatchDraftingSettings, UpdateAiModelSettingsRequest } from '../../../api/admin';
import AdminSettingsPage from '../../../pages/AdminSettingsPage';
import { errorResponse, installFetchMock, jsonResponse, type FetchMock } from '../../../test/fetchMock';
import { makeAdmin, makeMe, makeMeta } from '../../../test/fixtures';
import { renderWithProviders } from '../../../test/utils';
import { BatchDraftingCard } from '../BatchDraftingCard';
import { makeAiSettings, makeSettings, makeTaxonomyItems } from './adminFixtures';

function withBatch(batch: Partial<BatchDraftingSettings>, rest: Partial<AiModelSettings> = {}): AiModelSettings {
  const base = makeAiSettings(rest);
  return { ...base, batch_drafting: { ...base.batch_drafting, ...batch } };
}

function setup(settings = makeAiSettings()): FetchMock {
  return installFetchMock()
    .on('GET', '/api/meta', makeMeta())
    .on('GET', '/api/auth/me', makeAdmin())
    .on('GET', '/api/admin/ai-settings', settings);
}

function renderCard(locale: 'en' | 'hu' | 'hi' | 'mr' = 'en') {
  return renderWithProviders(<BatchDraftingCard />, {
    me: makeAdmin({ locale, mfa_enabled: true, mfa_verified: true }),
  });
}

async function batchSwitch(): Promise<HTMLElement> {
  return screen.findByRole('switch', { name: /Generate new drafts in batch mode/ });
}

describe('BatchDraftingCard', () => {
  it('explains the trade-offs and is off by default', async () => {
    setup();
    renderCard();
    expect(await screen.findByRole('heading', { name: 'Batch drafting (half price)' })).toBeInTheDocument();
    const tradeoffs = screen.getByTestId('batch-drafting-tradeoffs');
    expect(tradeoffs).toHaveTextContent('half the normal price');
    expect(tradeoffs).toHaveTextContent('within an hour and at the latest within 24 hours');
    expect(tradeoffs).toHaveTextContent('no server-side refusal fallback');
    expect(tradeoffs).toHaveTextContent('not covered by zero data retention');
    // e-mail is not set up in this deployment: the card says so instead of promising one
    expect(tradeoffs).toHaveTextContent('E-mail is not set up in this installation');
    expect(screen.getByTestId('batch-drafting-demo')).toHaveTextContent('batches are simulated');
    expect(await batchSwitch()).not.toBeChecked();
    expect(await batchSwitch()).toBeEnabled();
    expect(screen.queryByTestId('batch-drafting-unavailable')).not.toBeInTheDocument();
  });

  it('promises the e-mail where the deployment sends e-mail', async () => {
    setup(withBatch({ email_enabled: true }));
    renderCard();
    expect(await screen.findByTestId('batch-drafting-tradeoffs')).toHaveTextContent(
      'The lawyer who started the draft gets an e-mail',
    );
  });

  it('switches batch drafting on after a confirmation and sends only that setting', async () => {
    const api = setup();
    api.on('PATCH', '/api/admin/ai-settings', (request) => {
      const body = request.body as UpdateAiModelSettingsRequest;
      return jsonResponse(withBatch({ enabled: body.batch_drafting === true }));
    });
    const { user } = renderCard();
    await user.click(await batchSwitch());
    const dialog = await screen.findByTestId('batch-drafting-confirm');
    expect(dialog).toHaveTextContent('half price');
    expect(dialog).toHaveTextContent('not covered by zero data retention');
    expect(api.callsTo('PATCH', '/api/admin/ai-settings')).toHaveLength(0);
    await user.click(within(dialog).getByRole('button', { name: 'Switch on' }));
    await waitFor(() => expect(api.callsTo('PATCH', '/api/admin/ai-settings')).toHaveLength(1));
    expect(api.callsTo('PATCH', '/api/admin/ai-settings')[0]!.body).toEqual({ batch_drafting: true });
    await waitFor(async () => expect(await batchSwitch()).toBeChecked());
  });

  it('cancelling the confirmation changes nothing', async () => {
    const api = setup();
    const { user } = renderCard();
    await user.click(await batchSwitch());
    await user.click(within(await screen.findByTestId('batch-drafting-confirm')).getByRole('button', { name: 'Cancel' }));
    expect(api.callsTo('PATCH', '/api/admin/ai-settings')).toHaveLength(0);
    expect(await batchSwitch()).not.toBeChecked();
  });

  it('switches it off again', async () => {
    const api = setup(withBatch({ enabled: true }));
    api.on('PATCH', '/api/admin/ai-settings', () => jsonResponse(withBatch({ enabled: false })));
    const { user } = renderCard();
    expect(await batchSwitch()).toBeChecked();
    await user.click(await batchSwitch());
    const dialog = await screen.findByTestId('batch-drafting-confirm');
    expect(dialog).toHaveTextContent('generated the normal way again');
    await user.click(within(dialog).getByRole('button', { name: 'Switch off' }));
    await waitFor(() => expect(api.callsTo('PATCH', '/api/admin/ai-settings')[0]!.body).toEqual({ batch_drafting: false }));
  });

  it.each([
    ['bedrock', 'Amazon Bedrock'],
    ['disabled_by_deployment', 'VERDICTUM_AI_BATCH_ENABLED'],
  ] as const)('is disabled with the reason where the deployment cannot use it (%s)', async (reason, text) => {
    setup(withBatch({ available: false, unavailable_reason: reason }, { llm_provider: 'bedrock' }));
    renderCard();
    expect(await screen.findByTestId('batch-drafting-unavailable')).toHaveTextContent(text);
    expect(await batchSwitch()).toBeDisabled();
  });

  it('can still be switched off where a firm had it on before batches became unavailable', async () => {
    setup(withBatch({ enabled: true, available: false, unavailable_reason: 'bedrock' }));
    renderCard();
    expect(await batchSwitch()).toBeEnabled();
  });

  it('shows a refusal of the server', async () => {
    const api = setup();
    api.on('PATCH', '/api/admin/ai-settings', () =>
      errorResponse(409, 'ai_batch_unavailable', { details: { reason: 'disabled_by_deployment' } }),
    );
    const { user } = renderCard();
    await user.click(await batchSwitch());
    await user.click(within(await screen.findByTestId('batch-drafting-confirm')).getByRole('button', { name: 'Switch on' }));
    expect(await screen.findByText('Batch drafting is not available in this installation.')).toBeInTheDocument();
  });

  it.each([
    ['hu', 'Kötegelt tervezetkészítés (fél áron)'],
    ['hi', 'बैच में मसौदा निर्माण (आधी कीमत)'],
    ['mr', 'बॅचमध्ये मसुदा निर्मिती (निम्म्या किमतीत)'],
  ] as const)('is translated (%s)', async (locale, title) => {
    setup();
    renderCard(locale);
    expect(await screen.findByRole('heading', { name: title })).toBeInTheDocument();
  });

  it.each(['lawyer', 'assistant'] as const)('renders and fetches nothing for a %s', async (role) => {
    const api = setup();
    renderWithProviders(<BatchDraftingCard />, { me: makeMe({ role, locale: 'en' }) });
    await new Promise((resolve) => setTimeout(resolve, 20));
    expect(screen.queryByTestId('batch-drafting')).not.toBeInTheDocument();
    expect(api.callsTo('GET', '/api/admin/ai-settings')).toHaveLength(0);
  });

  it('is part of the administrator settings page', async () => {
    setup()
      .on('GET', '/api/admin/settings', makeSettings())
      .on('GET', '/api/admin/taxonomy', makeTaxonomyItems())
      .on('GET', '/api/taxonomy', { case_types: [], procedural_stages: [], objectives: [] });
    renderWithProviders(<AdminSettingsPage />, { me: makeAdmin({ locale: 'en', mfa_enabled: true, mfa_verified: true }) });
    expect(await screen.findByTestId('batch-drafting')).toBeInTheDocument();
    expect(await batchSwitch()).not.toBeChecked();
  });
});
