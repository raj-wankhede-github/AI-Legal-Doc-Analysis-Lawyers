import { screen } from '@testing-library/react';
import { describe, expect, it } from 'vitest';
import type { Support } from '../../api/types';
import i18n from '../../i18n';
import { renderWithProviders } from '../../test/utils';
import { StatusBadge } from '../StatusBadge';
import { SupportBadge } from '../SupportBadge';

describe('SupportBadge', () => {
  it.each<[Support, string]>([
    ['supported', 'Forrással alátámasztva'],
    ['unverified', 'Ellenőrizendő idézet'],
    ['no_source', 'Nincs forrás'],
  ])('renders %s with the Hungarian label', async (support, label) => {
    renderWithProviders(<SupportBadge support={support} />);
    const badge = (await screen.findByText(label)).closest('[data-support]');
    expect(badge).toHaveAttribute('data-support', support);
  });

  it('uses green / orange / red colours', () => {
    renderWithProviders(
      <>
        <SupportBadge support="supported" withTooltip={false} />
        <SupportBadge support="unverified" withTooltip={false} />
        <SupportBadge support="no_source" withTooltip={false} />
      </>,
    );
    const colorOf = (support: Support) =>
      document.querySelector(`[data-support="${support}"]`)?.getAttribute('style') ?? '';
    expect(colorOf('supported')).toContain('green');
    expect(colorOf('unverified')).toContain('orange');
    expect(colorOf('no_source')).toContain('red');
  });

  it('follows the UI language', async () => {
    await i18n.changeLanguage('en');
    renderWithProviders(<SupportBadge support="unverified" />);
    expect(await screen.findByText('Quote to verify')).toBeInTheDocument();
  });
});

describe('StatusBadge', () => {
  it('translates known statuses and falls back to the raw value', async () => {
    renderWithProviders(
      <>
        <StatusBadge status="processing" />
        <StatusBadge status="in_review" />
        <StatusBadge status="something_new" />
        <StatusBadge status="weird.key:path" />
      </>,
    );
    expect(await screen.findByText('Feldolgozás alatt')).toBeInTheDocument();
    expect(screen.getByText('Felülvizsgálat alatt')).toBeInTheDocument();
    expect(screen.getByText('something_new')).toBeInTheDocument();
    expect(screen.getByText('weird.key:path')).toBeInTheDocument();
  });
});
