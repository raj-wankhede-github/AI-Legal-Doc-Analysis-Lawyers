import { screen, waitFor } from '@testing-library/react';
import { describe, expect, it, vi } from 'vitest';
import type { Locale } from '../../../api/types';
import { setLanguage } from '../../../i18n';
import { errorResponse, installFetchMock } from '../../../test/fetchMock';
import { makeMe, makeMeta } from '../../../test/fixtures';
import { renderWithProviders } from '../../../test/utils';
import { RunFooter } from '../RunFooter';
import { makeRun } from './fixtures';

const run = makeRun({ id: 'a0000001-0000-4000-8000-000000000001', step: 'facts' });

describe('RunFooter', () => {
  it('[hu] shows the run cost in US$', async () => {
    installFetchMock().on('GET', '/api/meta', makeMeta());
    renderWithProviders(<RunFooter run={run} />, { me: makeMe() });
    expect(await screen.findByTestId('run-footer')).toHaveTextContent(/Költség: 0,1596\sUSD/);
  });

  it.each<[Locale, string]>([
    ['en', 'Cost: ₹15.32'],
    ['hi', '₹15.32'],
    ['mr', '₹15.32'],
  ])('[%s] shows the run cost in rupees at the rate (%s)', async (locale, shown) => {
    await setLanguage(locale);
    installFetchMock().on('GET', '/api/meta', makeMeta());
    renderWithProviders(<RunFooter run={run} />, { me: makeMe({ locale }) });
    // US$0.15964 × 95.95.
    const footer = await screen.findByTestId('run-footer');
    await waitFor(() => expect(footer).toHaveTextContent(shown));
    expect(screen.getByTestId('run-footer')).not.toHaveTextContent(/US\$|USD/);
  });

  it('[en] leaves the cost out while the rate loads instead of showing US$', async () => {
    await setLanguage('en');
    installFetchMock().on('GET', '/api/meta', () => new Promise<Response>(() => {}));
    renderWithProviders(<RunFooter run={run} />, { me: makeMe({ locale: 'en' }) });
    const footer = await screen.findByTestId('run-footer');
    expect(footer).toHaveTextContent('claude-opus-5-5');
    expect(footer).not.toHaveTextContent(/Cost|US\$|USD/);
  });

  it('[hu] downloads the Word export of a succeeded run', async () => {
    const api = installFetchMock().on('GET', '/api/meta', makeMeta());
    api.on(
      'GET',
      `/api/analyses/${run.id}/export.docx`,
      () =>
        new Response('PK', {
          status: 200,
          headers: {
            'Content-Type': 'application/vnd.openxmlformats-officedocument.wordprocessingml.document',
            'Content-Disposition': 'attachment; filename="Epito-Mester_Tenyek_es_felek.docx"',
          },
        }),
    );
    const downloads: string[] = [];
    vi.spyOn(HTMLAnchorElement.prototype, 'click').mockImplementation(function (this: HTMLAnchorElement) {
      downloads.push(this.download);
    });
    const { user } = renderWithProviders(<RunFooter run={run} />, { me: makeMe() });
    await user.click(await screen.findByRole('button', { name: 'Exportálás Word-be' }));
    await waitFor(() => expect(downloads).toEqual(['Epito-Mester_Tenyek_es_felek.docx']));
    expect(api.callsTo('GET', `/api/analyses/${run.id}/export.docx`)).toHaveLength(1);
  });

  it('[hu] shows the translated error when the export is refused', async () => {
    installFetchMock()
      .on('GET', '/api/meta', makeMeta())
      .on('GET', `/api/analyses/${run.id}/export.docx`, () => errorResponse(409, 'analysis_not_succeeded'));
    const { user } = renderWithProviders(<RunFooter run={run} />, { me: makeMe() });
    await user.click(await screen.findByRole('button', { name: 'Exportálás Word-be' }));
    expect(await screen.findByText('Csak sikeresen lefutott elemzés exportálható.')).toBeInTheDocument();
  });

  it.each(['failed', 'running'] as const)('[hu] offers no export for a %s run', async (status) => {
    installFetchMock().on('GET', '/api/meta', makeMeta());
    const other = makeRun({ id: 'a0000001-0000-4000-8000-000000000002', step: 'facts', status });
    renderWithProviders(<RunFooter run={other} />, { me: makeMe() });
    expect(await screen.findByTestId('run-footer')).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'Exportálás Word-be' })).not.toBeInTheDocument();
  });
});
