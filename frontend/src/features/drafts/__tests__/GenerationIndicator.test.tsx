import { screen } from '@testing-library/react';
import { describe, expect, it } from 'vitest';
import { BATCH_DRAFT_POLL_INTERVAL_MS, DRAFT_POLL_INTERVAL_MS, draftPollInterval } from '../../../api/drafts';
import { ensureLanguageLoaded } from '../../../i18n';
import { installFetchMock } from '../../../test/fetchMock';
import { makeMe, makeMeta } from '../../../test/fixtures';
import { renderWithProviders } from '../../../test/utils';
import { GenerationBanner, GenerationCell } from '../GenerationIndicator';
import { normalizeDraftSummary } from '../normalize';
import { makeSummary } from './draftFixtures';

const BATCH_RUNNING = makeSummary({
  current_version_no: 0,
  generation_state: 'running',
  generation_mode: 'batch',
  generation_progress: { done: 2, total: 9 },
});

function render(ui: React.ReactElement, { locale = 'en', email = false } = {}) {
  installFetchMock().on('GET', '/api/meta', makeMeta({ email_enabled: email }));
  return renderWithProviders(ui, { me: makeMe({ locale: locale as 'en' }) });
}

describe('batch drafts (FU-8)', () => {
  it('tells the lawyer the draft is prepared at half price and that an e-mail follows', async () => {
    render(<GenerationBanner draft={BATCH_RUNNING} />, { email: true });
    const banner = await screen.findByTestId('generation-banner');
    expect(banner).toHaveAttribute('data-mode', 'batch');
    expect(banner).toHaveTextContent('The draft is being prepared in batch mode');
    expect(banner).toHaveTextContent('Prepared at half price: usually ready within an hour, at the latest within 24 hours.');
    expect(banner).toHaveTextContent('2 / 9 sections done.');
    expect(await screen.findByTestId('generation-batch-email')).toHaveTextContent('You will get an e-mail when it is ready.');
  });

  it('promises no e-mail where the installation sends none', async () => {
    render(<GenerationBanner draft={BATCH_RUNNING} />, { email: false });
    expect(await screen.findByTestId('generation-batch-email')).toHaveTextContent(
      'the draft is prepared in the background',
    );
  });

  it.each([
    ['hu', 'A tervezet kötegelt módban készül'],
    ['hi', 'मसौदा बैच मोड में तैयार हो रहा है'],
    ['mr', 'मसुदा बॅच पद्धतीने तयार होत आहे'],
  ] as const)('is translated (%s)', async (locale, title) => {
    await ensureLanguageLoaded(locale);
    render(<GenerationBanner draft={BATCH_RUNNING} />, { locale });
    expect(await screen.findByTestId('generation-banner')).toHaveTextContent(title);
  });

  it('marks a batch draft in the list', async () => {
    render(<GenerationCell draft={BATCH_RUNNING} />);
    expect(await screen.findByTestId('draft-generation-batch')).toHaveTextContent('Batch');
    expect(screen.getByTestId('draft-generation-running')).toHaveTextContent('2 / 9 sections');
  });

  it('keeps the normal banner for a normal generation', async () => {
    render(<GenerationBanner draft={{ ...BATCH_RUNNING, generation_mode: 'standard' }} />);
    const banner = await screen.findByTestId('generation-banner');
    expect(banner).not.toHaveAttribute('data-mode');
    expect(banner).toHaveTextContent('The draft is being written');
    expect(screen.queryByTestId('generation-batch-email')).not.toBeInTheDocument();
  });

  it('polls slowly while only batch drafts are pending', () => {
    const idle = makeSummary();
    const normal = { ...BATCH_RUNNING, generation_mode: 'standard' as const };
    expect(draftPollInterval([idle])).toBe(false);
    expect(draftPollInterval(null)).toBe(false);
    expect(draftPollInterval([idle, BATCH_RUNNING])).toBe(BATCH_DRAFT_POLL_INTERVAL_MS);
    expect(draftPollInterval([BATCH_RUNNING, normal])).toBe(DRAFT_POLL_INTERVAL_MS);
    expect(draftPollInterval([normal])).toBe(DRAFT_POLL_INTERVAL_MS);
  });

  it('reads the mode from the server and defaults to standard', () => {
    const raw = { ...BATCH_RUNNING } as Record<string, unknown>;
    expect(normalizeDraftSummary(raw)?.generation_mode).toBe('batch');
    expect(normalizeDraftSummary({ ...raw, generation_mode: 'overnight' })?.generation_mode).toBe('standard');
    delete raw.generation_mode;
    expect(normalizeDraftSummary(raw)?.generation_mode).toBe('standard');
  });
});
