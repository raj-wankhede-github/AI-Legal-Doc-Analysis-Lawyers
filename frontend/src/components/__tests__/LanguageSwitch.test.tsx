import { screen, waitFor, within } from '@testing-library/react';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import i18n, { LANGUAGE_STORAGE_KEY, storedLanguage } from '../../i18n';
import { errorResponse, installFetchMock, jsonResponse } from '../../test/fetchMock';
import { makeMe } from '../../test/fixtures';
import { renderWithProviders } from '../../test/utils';
import { LanguageSwitch } from '../LanguageSwitch';

function storedValue(): string | null {
  return window.localStorage.getItem(LANGUAGE_STORAGE_KEY);
}

async function openDropdown(user: ReturnType<typeof renderWithProviders>['user']): Promise<HTMLElement> {
  await user.click(screen.getByRole('combobox', { name: 'Language' }));
  return screen.findByRole('listbox');
}

describe('LanguageSwitch', () => {
  beforeEach(async () => {
    // setup.ts forces Hungarian; start like a fresh device instead (nothing stored).
    window.localStorage.removeItem(LANGUAGE_STORAGE_KEY);
    await i18n.changeLanguage(storedLanguage());
  });

  it('starts in English when nothing is stored on this device', () => {
    installFetchMock();
    renderWithProviders(<LanguageSwitch />);
    expect(storedLanguage()).toBe('en');
    expect(i18n.language).toBe('en');
    expect(document.documentElement.lang).toBe('en');
    expect(screen.getByRole('combobox', { name: 'Language' })).toHaveValue('English');
  });

  it('lists English, Magyar and the greyed-out "coming soon" Hindi and Marathi', async () => {
    installFetchMock();
    const { user } = renderWithProviders(<LanguageSwitch />);
    const listbox = await openDropdown(user);
    const options = within(listbox).getAllByRole('option');
    expect(options.map((option) => option.textContent)).toEqual([
      'English',
      'Magyar',
      'हिन्दी (Hindi)Coming soon',
      'मराठी (Marathi)Coming soon',
    ]);
    const [english, magyar, hindi, marathi] = options;
    expect(english).toHaveAttribute('aria-selected', 'true');
    expect(magyar).toHaveAttribute('aria-selected', 'false');
    for (const option of [english, magyar]) expect(option).not.toHaveAttribute('aria-disabled');
    for (const option of [hindi, marathi]) {
      expect(option).toHaveAttribute('aria-disabled', 'true');
      expect(within(option!).getByText('Coming soon')).toBeInTheDocument();
    }
    expect(within(hindi!).getByText('हिन्दी (Hindi)')).toHaveAttribute('lang', 'hi');
    expect(within(marathi!).getByText('मराठी (Marathi)')).toHaveAttribute('lang', 'mr');
  });

  it('translates the "coming soon" hint', async () => {
    installFetchMock();
    await i18n.changeLanguage('hu');
    const { user } = renderWithProviders(<LanguageSwitch />);
    await user.click(screen.getByRole('combobox', { name: 'Nyelv' }));
    expect(await screen.findByRole('option', { name: 'हिन्दी (Hindi) Hamarosan' })).toHaveAttribute('aria-disabled', 'true');
    expect(screen.getByRole('option', { name: 'मराठी (Marathi) Hamarosan' })).toHaveAttribute('aria-disabled', 'true');
  });

  it('never selects Hindi or Marathi by mouse', async () => {
    const api = installFetchMock().on('PATCH', '/api/auth/me', (request) =>
      jsonResponse(makeMe({ ...(request.body as object) })),
    );
    const { user } = renderWithProviders(<LanguageSwitch persist />, { me: makeMe({ locale: 'en' }) });
    await openDropdown(user);
    await user.click(screen.getByRole('option', { name: /Hindi/ }));
    await user.click(screen.getByRole('option', { name: /Marathi/ }));
    expect(screen.getByRole('combobox', { name: 'Language' })).toHaveValue('English');
    expect(i18n.language).toBe('en');
    expect(storedValue()).not.toMatch(/^(hi|mr)$/);
    expect(api.callsTo('PATCH', '/api/auth/me')).toHaveLength(0);
  });

  it('skips Hindi and Marathi with the keyboard', async () => {
    installFetchMock();
    const { user } = renderWithProviders(<LanguageSwitch />);
    const combobox = screen.getByRole('combobox', { name: 'Language' });
    combobox.focus();
    await user.keyboard('{ArrowDown}');
    const listbox = await screen.findByRole('listbox');
    const [english, magyar, hindi, marathi] = within(listbox).getAllByRole('option');
    const highlighted = (): HTMLElement[] =>
      [english!, magyar!, hindi!, marathi!].filter((option) => option.hasAttribute('data-combobox-selected'));

    await user.keyboard('{ArrowDown}');
    expect(highlighted()).toEqual([magyar]);
    // Next would be Hindi and Marathi: both are skipped and the list wraps to English.
    await user.keyboard('{ArrowDown}');
    expect(highlighted()).toEqual([english]);
    // Backwards from English wraps past Marathi and Hindi to Magyar.
    await user.keyboard('{ArrowUp}');
    expect(highlighted()).toEqual([magyar]);
    await user.keyboard('{Enter}');
    await waitFor(() => expect(i18n.language).toBe('hu'));
    expect(screen.getByRole('combobox', { name: 'Nyelv' })).toHaveValue('Magyar');
  });

  it('switches to Magyar on this device only when not persisting', async () => {
    const api = installFetchMock();
    const { user } = renderWithProviders(<LanguageSwitch />);
    await openDropdown(user);
    await user.click(screen.getByRole('option', { name: 'Magyar' }));
    await waitFor(() => expect(i18n.language).toBe('hu'));
    expect(storedValue()).toBe('hu');
    expect(document.documentElement.lang).toBe('hu');
    expect(screen.getByRole('combobox', { name: 'Nyelv' })).toHaveValue('Magyar');
    expect(api.callsTo('PATCH', '/api/auth/me')).toHaveLength(0);
  });

  it('switches to Magyar and saves it to the account when persisting', async () => {
    const api = installFetchMock().on('PATCH', '/api/auth/me', (request) =>
      jsonResponse(makeMe({ ...(request.body as object) })),
    );
    const { user } = renderWithProviders(<LanguageSwitch persist />, { me: makeMe({ locale: 'en' }) });
    expect(screen.getByRole('combobox', { name: 'Language' })).toHaveValue('English');
    await openDropdown(user);
    await user.click(screen.getByRole('option', { name: 'Magyar' }));
    await waitFor(() => expect(api.callsTo('PATCH', '/api/auth/me')).toHaveLength(1));
    expect(api.callsTo('PATCH', '/api/auth/me')[0]?.body).toEqual({ locale: 'hu' });
    expect(i18n.language).toBe('hu');
    expect(storedValue()).toBe('hu');
  });

  it('keeps Magyar but warns (in Hungarian) when saving the preference fails', async () => {
    installFetchMock().on('PATCH', '/api/auth/me', () => errorResponse(500, 'internal_error'));
    const { user } = renderWithProviders(<LanguageSwitch persist />, { me: makeMe({ locale: 'en' }) });
    await openDropdown(user);
    await user.click(screen.getByRole('option', { name: 'Magyar' }));
    expect(await screen.findByText('A nyelvi beállítást nem sikerült menteni a fiókjába.')).toBeInTheDocument();
    expect(i18n.language).toBe('hu');
  });

  it('shows the language code on phone-width screens but full names in the list', async () => {
    vi.spyOn(window, 'matchMedia').mockImplementation(
      (query: string) =>
        ({
          matches: query.includes('max-width'),
          media: query,
          onchange: null,
          addListener: () => {},
          removeListener: () => {},
          addEventListener: () => {},
          removeEventListener: () => {},
          dispatchEvent: () => false,
        }) as MediaQueryList,
    );
    installFetchMock();
    const { user } = renderWithProviders(<LanguageSwitch />);
    await waitFor(() => expect(screen.getByRole('combobox', { name: 'Language' })).toHaveValue('EN'));
    await openDropdown(user);
    expect(screen.getByRole('option', { name: 'English' })).toHaveAttribute('aria-selected', 'true');
    expect(screen.getByRole('option', { name: 'Magyar' })).toBeInTheDocument();
  });
});
