/**
 * The way back from the eCourts window to Verdictum (FU-47), without any server in between.
 *
 * Browsers keep websites apart: Verdictum may open the official eCourts page but never read it, and
 * Verdictum's `Cross-Origin-Opener-Policy: same-origin` (Caddy) also cuts every link between Verdictum
 * and a window it opens. So the text travels like this:
 *
 * 1. *Check on eCourts* opens the official page in a small window (`noopener`).
 * 2. On the result, the lawyer clicks the *Send to Verdictum* bookmark (a bookmarklet, set up once):
 *    it takes the page's visible text and moves that window to Verdictum's `/ecourts-receive` page,
 *    with the text in the address's fragment (`#…`), which browsers never send to a server.
 * 3. That page, on Verdictum's own origin, hands the text to the waiting case page over a
 *    `BroadcastChannel` (same origin only), drops it from the address and closes its window.
 *
 * Only a dialog that is waiting for eCourts takes the text, the receiving page refuses a sender other
 * than the two eCourts sites when the browser names one (`document.referrer`), and nothing is saved
 * until the lawyer confirms each value.
 */
import { MAX_ECOURTS_TEXT } from './ecourtsParse';

/** The official eCourts case status sites; both search by CNR number. */
export const ECOURTS_DISTRICT_URL = 'https://services.ecourts.gov.in/';
export const ECOURTS_HIGH_COURT_URL = 'https://hcservices.ecourts.gov.in/';
export const ECOURTS_ORIGINS: readonly string[] = [
  new URL(ECOURTS_DISTRICT_URL).origin,
  new URL(ECOURTS_HIGH_COURT_URL).origin,
];

/** Verdictum's page that receives the text from the bookmarklet (a public route, `router.tsx`). */
export const ECOURTS_RECEIVE_PATH = '/ecourts-receive';
export const ECOURTS_CHANNEL = 'verdictum-ecourts';
/** Browser storage: the bookmark has delivered once in this browser (the setup then starts folded). */
export const BOOKMARK_USED_KEY = 'verdictum.ecourts.bookmark_used';

/** At most this much page text travels in the address (an eCourts page is a few thousand characters). */
export const MAX_SENT_TEXT = Math.min(100_000, MAX_ECOURTS_TEXT);

export interface EcourtsTextMessage {
  kind: 'ecourts-text';
  id: string;
  text: string;
}

export interface EcourtsAckMessage {
  kind: 'ecourts-ack';
  id: string;
}

export function isTextMessage(data: unknown): data is EcourtsTextMessage {
  if (typeof data !== 'object' || data === null) return false;
  const message = data as Partial<EcourtsTextMessage>;
  return message.kind === 'ecourts-text' && typeof message.id === 'string' && typeof message.text === 'string';
}

export function isAckMessage(data: unknown, id: string): data is EcourtsAckMessage {
  if (typeof data !== 'object' || data === null) return false;
  const message = data as Partial<EcourtsAckMessage>;
  return message.kind === 'ecourts-ack' && message.id === id;
}

/**
 * The bookmarklet's script for a Verdictum at `origin`: the visible text of the page it runs on, moved
 * with its window to Verdictum's receiving page in the address's fragment.
 */
export function bookmarkletSource(origin: string): string {
  const target = JSON.stringify(`${origin}${ECOURTS_RECEIVE_PATH}#`);
  return (
    "(function(){var t=(document.body&&document.body.innerText)||'';" +
    `location.href=${target}+encodeURIComponent(JSON.stringify({v:1,t:t.slice(0,${MAX_SENT_TEXT})}));})();`
  );
}

/** The bookmark's address: `javascript:` and the percent-encoded script. */
export function bookmarkletHref(origin: string): string {
  return `${'javascript'}:${encodeURIComponent(bookmarkletSource(origin))}`;
}

/** The page text in the receiving page's fragment, or `null` when it holds none. */
export function decodeReceivedHash(hash: string): string | null {
  const raw = hash.startsWith('#') ? hash.slice(1) : hash;
  if (!raw) return null;
  try {
    const payload = JSON.parse(decodeURIComponent(raw)) as { v?: unknown; t?: unknown };
    if (payload.v !== 1 || typeof payload.t !== 'string' || !payload.t.trim()) return null;
    return payload.t.slice(0, MAX_SENT_TEXT);
  } catch {
    return null;
  }
}

/**
 * Whether the receiving page may take the text: sent from one of the eCourts sites, or from a page the
 * browser does not name (an HTTPS page does not name itself to a plain-HTTP Verdictum, and a site may
 * withhold it); another named site is refused.
 */
export function isAllowedReferrer(referrer: string): boolean {
  if (!referrer) return true;
  try {
    return ECOURTS_ORIGINS.includes(new URL(referrer).origin);
  } catch {
    return false;
  }
}

/** Opens an eCourts site in a small window over Verdictum, cut off from Verdictum (`noopener`). */
export function openEcourtsWindow(url: string): void {
  const width = Math.max(480, Math.min(1100, window.screen.availWidth - 40));
  const height = Math.max(480, Math.min(860, window.screen.availHeight - 60));
  const left = Math.max(0, Math.round(window.screenX + (window.outerWidth - width) / 2));
  const top = Math.max(0, Math.round(window.screenY + (window.outerHeight - height) / 3));
  window.open(url, '_blank', `popup=yes,noopener,noreferrer,width=${width},height=${height},left=${left},top=${top}`);
}

/** Whether the bookmark has delivered in this browser before (browser storage may be off). */
export function bookmarkUsed(): boolean {
  try {
    return window.localStorage.getItem(BOOKMARK_USED_KEY) === '1';
  } catch {
    return false;
  }
}

export function rememberBookmarkUsed(): void {
  try {
    window.localStorage.setItem(BOOKMARK_USED_KEY, '1');
  } catch {
    // Storage off: the setup stays unfolded next time.
  }
}
