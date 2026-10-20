/**
 * Hindi and Marathi bundles are separate chunks, loaded on first use (`ensureLanguageLoaded`);
 * English and Hungarian are bundled statically. The tests run in order: the first one sees the
 * Hindi bundle not yet loaded.
 */
import { waitFor } from '@testing-library/react';
import { describe, expect, it, vi } from 'vitest';
import i18n, { ensureLanguageLoaded, LANGUAGE_STORAGE_KEY, NAMESPACES, setLanguage } from '../index';

const hasAllNamespaces = (language: string): boolean =>
  NAMESPACES.every((namespace) => i18n.hasResourceBundle(language, namespace));

describe('lazy Hindi and Marathi bundles', () => {
  it('starts with only English and Hungarian registered', () => {
    expect(hasAllNamespaces('en')).toBe(true);
    expect(hasAllNamespaces('hu')).toBe(true);
    expect(i18n.hasResourceBundle('hi', 'common')).toBe(false);
    expect(i18n.hasResourceBundle('mr', 'common')).toBe(false);
  });

  it('[hi] falls back to English while the bundle is loading, then shows Hindi', async () => {
    const errors = vi.spyOn(console, 'error');
    const warnings = vi.spyOn(console, 'warn');
    // A direct switch (as on start-up with `hi` remembered on the device) before the bundle exists.
    await i18n.changeLanguage('hi');
    expect(i18n.language).toBe('hi');
    expect(i18n.hasResourceBundle('hi', 'common')).toBe(false);
    expect(i18n.t('nav.cases')).toBe('Cases');
    expect(i18n.t('documents:title')).toBe('Documents');
    expect(document.documentElement.lang).toBe('hi');
    // The language switch itself starts the load; once it is in, the language is re-applied.
    await waitFor(() => expect(i18n.resolvedLanguage).toBe('hi'));
    expect(hasAllNamespaces('hi')).toBe(true);
    expect(i18n.t('nav.cases')).toBe('मामले');
    expect(errors).not.toHaveBeenCalled();
    expect(warnings).not.toHaveBeenCalled();
  });

  it('[hi] ensureLanguageLoaded adds all 11 namespaces and resolves at once afterwards', async () => {
    await ensureLanguageLoaded('hi');
    expect(NAMESPACES).toHaveLength(11);
    expect(hasAllNamespaces('hi')).toBe(true);
    expect(i18n.t('common:nav.dashboard', { lng: 'hi' })).toBe('डैशबोर्ड');
    expect(i18n.t('documents:upload_language.label', { lng: 'hi' })).toBe('दस्तावेज़ की भाषा');
    await expect(ensureLanguageLoaded('hi')).resolves.toBeUndefined();
    await expect(ensureLanguageLoaded('en')).resolves.toBeUndefined();
  });

  it('[hi] setLanguage loads the bundle before switching and remembers the choice', async () => {
    await i18n.changeLanguage('en');
    await setLanguage('hi');
    expect(i18n.language).toBe('hi');
    expect(i18n.resolvedLanguage).toBe('hi');
    expect(window.localStorage.getItem(LANGUAGE_STORAGE_KEY)).toBe('hi');
    expect(i18n.t('common:actions.save')).toBe('सहेजें');
  });

  it('[hi] a later switch wins over a slower earlier one', async () => {
    await i18n.changeLanguage('en');
    const first = setLanguage('hi');
    const second = setLanguage('hu');
    await Promise.all([first, second]);
    expect(i18n.language).toBe('hu');
    expect(window.localStorage.getItem(LANGUAGE_STORAGE_KEY)).toBe('hu');
  });

  it('[mr] loads the Marathi bundle', async () => {
    await setLanguage('mr');
    expect(hasAllNamespaces('mr')).toBe(true);
    expect(i18n.resolvedLanguage).toBe('mr');
    expect(i18n.t('common:nav.cases')).not.toBe('Cases');
  });
});
