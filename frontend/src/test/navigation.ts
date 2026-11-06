/**
 * The navigation type of the current page load (`performance.getEntriesByType('navigation')[0].type`), stubbed for a
 * test: `navigate` (a link, an address typed or pasted in), `reload`, or `back_forward` (Back or Forward). jsdom
 * reports no navigation entry. Call {@link unstubNavigationType} afterwards (in `finally` or `afterEach`).
 */
export function stubNavigationType(type: NavigationTimingType): void {
  Object.defineProperty(window.performance, 'getEntriesByType', {
    configurable: true,
    writable: true,
    value: (entryType: string) => (entryType === 'navigation' ? [{ type }] : []),
  });
}

/** Removes the stub of {@link stubNavigationType}. */
export function unstubNavigationType(): void {
  Reflect.deleteProperty(window.performance, 'getEntriesByType');
}
