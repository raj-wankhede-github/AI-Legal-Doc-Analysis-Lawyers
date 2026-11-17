import { afterEach, describe, expect, it, vi } from 'vitest';
import { routes } from '../../../router';
import {
  bookmarkletHref,
  bookmarkletSource,
  decodeReceivedHash,
  ECOURTS_RECEIVE_PATH,
  isAllowedReferrer,
  MAX_SENT_TEXT,
  openEcourtsWindow,
} from '../ecourtsBridge';

const ORIGIN = 'https://verdictum.example';
const SCHEME = `${'javascript'}:`;

/** Runs the bookmarklet's script on a fake page and returns where it sent its window. */
function runBookmarklet(pageText: string): string {
  const location = { href: 'https://services.ecourts.gov.in/ecourtindia_v6/' };
  const document = { body: { innerText: pageText } };
  // eslint-disable-next-line no-new-func -- runs the script as a browser runs it from the bookmark
  new Function('document', 'location', bookmarkletSource(ORIGIN))(document, location);
  return location.href;
}

afterEach(() => {
  vi.restoreAllMocks();
});

describe('the Send to Verdictum bookmarklet', () => {
  it("moves its window to Verdictum's receiving page with the page's text in the fragment", () => {
    const target = runBookmarklet('Case Details\nCNR Number : MHPU010099992026\nनिर्णय');
    expect(target.startsWith(`${ORIGIN}${ECOURTS_RECEIVE_PATH}#`)).toBe(true);
    expect(decodeReceivedHash(new URL(target).hash)).toBe('Case Details\nCNR Number : MHPU010099992026\nनिर्णय');
  });

  it('sends at most the limit of text', () => {
    const target = runBookmarklet('x'.repeat(MAX_SENT_TEXT + 500));
    expect(decodeReceivedHash(new URL(target).hash)).toHaveLength(MAX_SENT_TEXT);
  });

  it('is a javascript: address of the percent-encoded script', () => {
    const href = bookmarkletHref(ORIGIN);
    expect(href.startsWith(SCHEME)).toBe(true);
    expect(decodeURIComponent(href.slice(SCHEME.length))).toBe(bookmarkletSource(ORIGIN));
    expect(href).not.toMatch(/[\s#"]/);
  });

  it('lands on a public route of the app', () => {
    expect(routes.some((route) => route.path === ECOURTS_RECEIVE_PATH)).toBe(true);
  });
});

describe('decodeReceivedHash', () => {
  it.each(['', '#', '#not-json', `#${encodeURIComponent('{"v":2,"t":"x"}')}`, `#${encodeURIComponent('{"v":1,"t":"  "}')}`, '#%E0%A4'])(
    'finds no text in %s',
    (hash) => {
      expect(decodeReceivedHash(hash)).toBeNull();
    },
  );
});

describe('isAllowedReferrer', () => {
  it.each([
    ['', true],
    ['https://services.ecourts.gov.in/ecourtindia_v6/', true],
    ['https://hcservices.ecourts.gov.in/hcservices/main.php', true],
    ['https://ecourts.example/', false],
    ['http://services.ecourts.gov.in/', false],
    ['not a url', false],
  ])('%s → %s', (referrer, allowed) => {
    expect(isAllowedReferrer(referrer)).toBe(allowed);
  });
});

describe('openEcourtsWindow', () => {
  it('opens a small window cut off from Verdictum', () => {
    const open = vi.spyOn(window, 'open').mockReturnValue(null);
    openEcourtsWindow('https://services.ecourts.gov.in/');
    expect(open).toHaveBeenCalledTimes(1);
    const [url, target, features] = open.mock.calls[0] ?? [];
    expect(url).toBe('https://services.ecourts.gov.in/');
    expect(target).toBe('_blank');
    expect(features).toMatch(/popup=yes/);
    expect(features).toMatch(/noopener/);
    expect(features).toMatch(/width=\d+,height=\d+/);
  });
});
