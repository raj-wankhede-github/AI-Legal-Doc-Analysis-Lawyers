/**
 * Global Vitest setup (jsdom). Loaded via `test.setupFiles` in vite.config.ts.
 * - jest-dom matchers (`toBeInTheDocument`, …)
 * - jsdom polyfills Mantine needs (matchMedia, ResizeObserver, scrollIntoView)
 * - per-test reset: DOM cleanup, cookies, local/sessionStorage, notifications, language = hu (the app
 *   defaults to English; the suite asserts the Hungarian strings unless a test switches)
 * - no `BroadcastChannel` (the cross-tab account sync) unless a test installs the in-memory one
 *   (`installBroadcastChannelMock` in `broadcastChannel.ts`): Node's real one would carry one test
 *   file's messages to the other files running in the same process
 */
import '@testing-library/jest-dom/vitest';
import { cleanNotifications } from '@mantine/notifications';
import { cleanup, configure } from '@testing-library/react';
import { afterEach, beforeEach, vi } from 'vitest';
import i18n from '../i18n';

// findBy*/waitFor default to 1s, which flakes when the suite shares the CPU with other
// test runs (CI, parallel builds). Assertions still resolve as soon as they pass.
configure({ asyncUtilTimeout: 5000 });

const { getComputedStyle } = window;
window.getComputedStyle = (element: Element) => getComputedStyle(element);

if (!window.HTMLElement.prototype.scrollIntoView) {
  window.HTMLElement.prototype.scrollIntoView = function scrollIntoView() {};
}

Object.defineProperty(window, 'matchMedia', {
  writable: true,
  configurable: true,
  value: (query: string): MediaQueryList =>
    ({
      matches: false,
      media: query,
      onchange: null,
      addListener: () => {},
      removeListener: () => {},
      addEventListener: () => {},
      removeEventListener: () => {},
      dispatchEvent: () => false,
    }) as MediaQueryList,
});

// CSS Font Loading API: Mantine's autosizing Textarea (enabled theme-wide) subscribes to it.
if (!('fonts' in document)) {
  Object.defineProperty(document, 'fonts', {
    configurable: true,
    value: { addEventListener: () => {}, removeEventListener: () => {}, ready: Promise.resolve() },
  });
}

// Blob URLs for file downloads (jsdom has no implementation).
if (typeof URL.createObjectURL !== 'function') {
  URL.createObjectURL = () => 'blob:http://localhost:5173/test';
}
if (typeof URL.revokeObjectURL !== 'function') {
  URL.revokeObjectURL = () => {};
}

class ResizeObserverStub implements ResizeObserver {
  observe(): void {}
  unobserve(): void {}
  disconnect(): void {}
}
window.ResizeObserver = ResizeObserverStub;

/** Expires every cookie visible to `document.cookie`. */
export function clearCookies(): void {
  for (const part of document.cookie.split(';')) {
    const name = part.split('=')[0]?.trim();
    if (name) document.cookie = `${name}=; expires=Thu, 01 Jan 1970 00:00:00 GMT; path=/`;
  }
}

beforeEach(async () => {
  vi.stubGlobal('BroadcastChannel', undefined);
  await i18n.changeLanguage('hu');
});

afterEach(() => {
  cleanup();
  cleanNotifications();
  clearCookies();
  try {
    window.localStorage.clear();
    window.sessionStorage.clear();
  } catch {
    // ignore
  }
});
