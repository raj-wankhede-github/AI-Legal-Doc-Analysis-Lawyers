import { screen, waitFor } from '@testing-library/react';
import { describe, expect, it } from 'vitest';
import type { Locale } from '../../../api/types';
import { setLanguage } from '../../../i18n';
import { installFetchMock } from '../../../test/fetchMock';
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
});
