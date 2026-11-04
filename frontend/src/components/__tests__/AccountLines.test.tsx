import { screen } from '@testing-library/react';
import { describe, expect, it } from 'vitest';
import { renderWithProviders } from '../../test/utils';
import { AccountLines } from '../AccountLines';

const ACCOUNT = {
  full_name: 'Adv. Example Advocate',
  email: 'a.very.long.address.of.the.advocate@example-legal-and-partners.in',
  firm: { id: 'f-1', name: 'Example Legal LLP', legal_profile: 'in' as const },
};

describe('AccountLines', () => {
  it('shows the name, then the firm on a line of its own, then the e-mail', () => {
    renderWithProviders(<AccountLines account={ACCOUNT} />);
    const lines = screen.getByTestId('account-lines').children;
    expect([...lines].map((line) => line.textContent)).toEqual([
      'Adv. Example Advocate',
      'Example Legal LLP',
      'a.very.long.address.of.the.advocate@example-legal-and-partners.in',
    ]);
    // The firm never shares a line with the e-mail, where a long address would cut it off (FU-22).
    expect(screen.getByTestId('account-firm')).toHaveTextContent(/^Example Legal LLP$/);
    expect(screen.getByTestId('account-email')).not.toHaveTextContent('Example Legal LLP');
  });

  it('truncates every line and keeps the full text in a tooltip', () => {
    renderWithProviders(<AccountLines account={ACCOUNT} />);
    for (const [line, text] of [
      [screen.getByText(ACCOUNT.full_name), ACCOUNT.full_name],
      [screen.getByTestId('account-firm'), ACCOUNT.firm.name],
      [screen.getByTestId('account-email'), ACCOUNT.email],
    ] as const) {
      expect(line).toHaveAttribute('data-truncate', 'end');
      expect(line).toHaveAttribute('title', text);
    }
    // The block may shrink inside its flex parent instead of widening it.
    expect(screen.getByTestId('account-lines')).toHaveStyle({ minWidth: '0px' });
  });

  it('can leave the name out for a navigation link that shows it as its label', () => {
    renderWithProviders(<AccountLines account={ACCOUNT} withoutName />);
    expect(screen.queryByText(ACCOUNT.full_name)).not.toBeInTheDocument();
    expect(screen.getByTestId('account-firm')).toBeInTheDocument();
    expect(screen.getByTestId('account-email')).toBeInTheDocument();
  });
});
