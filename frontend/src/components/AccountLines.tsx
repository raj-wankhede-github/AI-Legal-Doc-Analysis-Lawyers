import { Stack, Text } from '@mantine/core';
import type { BrowserAccount } from '../api/types';

export interface AccountLinesProps {
  account: Pick<BrowserAccount, 'full_name' | 'email' | 'firm'>;
  /** Show the name in bold (the sign-in page's "Continue as" entries). */
  boldName?: boolean;
  /** Leave the name out (the phone drawer's `NavLink` shows it as its label). */
  withoutName?: boolean;
}

/**
 * One signed-in account of the browser, as the switcher lists it: the name, then the **firm on a line of its
 * own**, then the e-mail. The firm is what tells two accounts of the same person apart, so it never shares a
 * line with the e-mail, where a long address would cut it off (FU-22). Every line is truncated so a long name,
 * firm or e-mail never widens a menu or the page; the full text is in a native tooltip.
 *
 * The caller's flex container must let this shrink (`minWidth: 0`), e.g. Mantine's menu-item label.
 */
export function AccountLines({ account, boldName = false, withoutName = false }: AccountLinesProps) {
  return (
    <Stack gap={0} miw={0} data-testid="account-lines">
      {!withoutName && (
        <Text size="sm" fw={boldName ? 600 : undefined} truncate="end" title={account.full_name}>
          {account.full_name}
        </Text>
      )}
      <Text size="xs" c="dimmed" truncate="end" title={account.firm.name} data-testid="account-firm">
        {account.firm.name}
      </Text>
      <Text size="xs" c="dimmed" truncate="end" title={account.email} data-testid="account-email">
        {account.email}
      </Text>
    </Stack>
  );
}
