import { screen, waitFor, within } from '@testing-library/react';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import i18n, { LANGUAGE_STORAGE_KEY, SIGN_IN_LANGUAGE_KEY, storedLanguage } from '../../i18n';
import { errorResponse, installFetchMock, jsonResponse } from '../../test/fetchMock';
import { makeMe } from '../../test/fixtures';
import { renderWithProviders } from '../../test/utils';
import { LanguageSwitch } from '../LanguageSwitch';

function storedValue(): string | null {
  return window.localStorage.getItem(LANGUAGE_STORAGE_KEY);
}

async function openDropdown(
  user: ReturnType<typeof renderWithProviders>['user'],
  name = 'Language',
): Promise<HTMLElement> {
  await user.click(screen.getByRole('combobox', { name }));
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

  it('lists all four languages as selectable, Hindi and Marathi with the "MT" badge', async () => {
    installFetchMock();
    const { user } = renderWithProviders(<LanguageSwitch />);
    const listbox = await openDropdown(user);
    const options = within(listbox).getAllByRole('option');
    expect(options.map((option) => option.textContent)).toEqual([
      'English',
      'Magyar',
      'हिन्दी (Hindi)MT',
      'मराठी (Marathi)MT',
    ]);
    const [english, magyar, hindi, marathi] = options;
    expect(english).toHaveAttribute('aria-selected', 'true');
    for (const option of options) expect(option).not.toHaveAttribute('aria-disabled');
    for (const option of [english, magyar]) {
      expect(within(option!).queryByTestId('language-review-badge')).not.toBeInTheDocument();
    }
    for (const option of [hindi, marathi]) {
      expect(within(option!).getByTestId('language-review-badge')).toHaveTextContent('MT');
    }
    expect(within(hindi!).getByText('हिन्दी (Hindi)')).toHaveAttribute('lang', 'hi');
    expect(within(marathi!).getByText('मराठी (Marathi)')).toHaveAttribute('lang', 'mr');
    expect(screen.queryByText(/Coming soon/)).not.toBeInTheDocument();
  });

  it('explains the "MT" badge in a tooltip', async () => {
    installFetchMock();
    const { user } = renderWithProviders(<LanguageSwitch />);
    const listbox = await openDropdown(user);
    const hindi = within(listbox).getByRole('option', { name: /Hindi/ });
    await user.hover(within(hindi).getByTestId('language-review-badge'));
    expect(await screen.findByText('Machine translation – awaiting review by a native speaker.')).toBeInTheDocument();
  });

  it('switches to Hindi: loads the translation, shows the native name and remembers the choice', async () => {
    const api = installFetchMock();
    const { user } = renderWithProviders(<LanguageSwitch />);
    await openDropdown(user);
    await user.click(screen.getByRole('option', { name: /Hindi/ }));
    await waitFor(() => expect(i18n.resolvedLanguage).toBe('hi'));
    expect(storedValue()).toBe('hi');
    expect(window.sessionStorage.getItem(SIGN_IN_LANGUAGE_KEY)).toBe('hi');
    expect(document.documentElement.lang).toBe('hi');
    // Closed state: native name only; the accessible name is now the Hindi word for "Language".
    expect(await screen.findByRole('combobox', { name: 'भाषा' })).toHaveValue('हिन्दी');
    expect(api.callsTo('PATCH', '/api/auth/me')).toHaveLength(0);
  });

  it('selects Hindi with the keyboard', async () => {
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
    await user.keyboard('{ArrowDown}');
    expect(highlighted()).toEqual([hindi]);
    await user.keyboard('{ArrowDown}');
    expect(highlighted()).toEqual([marathi]);
    await user.keyboard('{ArrowUp}');
    expect(highlighted()).toEqual([hindi]);
    await user.keyboard('{Enter}');
    await waitFor(() => expect(i18n.resolvedLanguage).toBe('hi'));
    expect(await screen.findByRole('combobox', { name: 'भाषा' })).toHaveValue('हिन्दी');
  });

  it('switches to Hindi and saves it to the account when persisting', async () => {
    const api = installFetchMock().on('PATCH', '/api/auth/me', (request) =>
      jsonResponse(makeMe({ ...(request.body as object) })),
    );
    const { user } = renderWithProviders(<LanguageSwitch persist />, { me: makeMe({ locale: 'en' }) });
    await openDropdown(user);
    await user.click(screen.getByRole('option', { name: /Hindi/ }));
    await waitFor(() => expect(api.callsTo('PATCH', '/api/auth/me')).toHaveLength(1));
    expect(api.callsTo('PATCH', '/api/auth/me')[0]?.body).toEqual({ locale: 'hi' });
    expect(i18n.resolvedLanguage).toBe('hi');
    expect(storedValue()).toBe('hi');
    expect(window.sessionStorage.getItem(SIGN_IN_LANGUAGE_KEY)).toBeNull();
  });

  it('keeps Hindi but warns (in Hindi) when saving the preference fails', async () => {
    installFetchMock().on('PATCH', '/api/auth/me', () => errorResponse(500, 'internal_error'));
    const { user } = renderWithProviders(<LanguageSwitch persist />, { me: makeMe({ locale: 'en' }) });
    await openDropdown(user);
    await user.click(screen.getByRole('option', { name: /Hindi/ }));
    expect(await screen.findByText('आपकी भाषा प्राथमिकता आपके खाते में सहेजी नहीं जा सकी।')).toBeInTheDocument();
    expect(i18n.resolvedLanguage).toBe('hi');
  });

  it('switches back from Hindi to English', async () => {
    installFetchMock();
    window.localStorage.setItem(LANGUAGE_STORAGE_KEY, 'hi');
    await i18n.changeLanguage('hi');
    await waitFor(() => expect(i18n.resolvedLanguage).toBe('hi'));
    const { user } = renderWithProviders(<LanguageSwitch />);
    await openDropdown(user, 'भाषा');
    await user.click(screen.getByRole('option', { name: 'English' }));
    await waitFor(() => expect(i18n.language).toBe('en'));
    expect(storedValue()).toBe('en');
    expect(await screen.findByRole('combobox', { name: 'Language' })).toHaveValue('English');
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
    await user.click(screen.getByRole('option', { name: /Hindi/ }));
    await waitFor(() => expect(i18n.resolvedLanguage).toBe('hi'));
    expect(await screen.findByRole('combobox', { name: 'भाषा' })).toHaveValue('HI');
  });
});
