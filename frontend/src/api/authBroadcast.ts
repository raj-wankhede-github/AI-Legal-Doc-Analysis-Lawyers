/**
 * Cross-tab notice that the browser's signed-in account changed. Every tab shares the session cookies, so after a
 * sign-in, an added account, an account switch or a sign-out in one tab, the other tabs re-probe
 * `GET /api/auth/me` (`AuthProvider`) and follow: the whole browser has one active account (product owner,
 * 2026-11-04). Where the browser has no `BroadcastChannel` the other tabs still catch up, through
 * `409 account_changed` on their next request and the `me` re-probe when they get the focus.
 */

/** Name of the `BroadcastChannel` every tab of the application listens on. */
export const AUTH_CHANNEL_NAME = 'verdictum-auth';

export interface AccountChangedMessage {
  type: 'account-changed';
  /** The tab that posted it: a tab ignores its own messages (it already shows the new account). */
  sender: string;
}

function randomTabId(): string {
  try {
    if (typeof crypto !== 'undefined' && typeof crypto.randomUUID === 'function') return crypto.randomUUID();
  } catch {
    // fall through (insecure context)
  }
  return `${Date.now().toString(36)}-${Math.random().toString(36).slice(2)}`;
}

/** Identifies this tab's messages (one value per page load). */
const TAB_ID = randomTabId();

function openChannel(): BroadcastChannel | null {
  if (typeof BroadcastChannel === 'undefined') return null;
  try {
    return new BroadcastChannel(AUTH_CHANNEL_NAME);
  } catch {
    return null;
  }
}

export function isAccountChangedMessage(value: unknown): value is AccountChangedMessage {
  if (!value || typeof value !== 'object') return false;
  const message = value as Record<string, unknown>;
  return message['type'] === 'account-changed' && typeof message['sender'] === 'string';
}

/** Tells the other tabs that the browser's account changed. Does nothing without `BroadcastChannel`. */
export function postAccountChanged(): void {
  const channel = openChannel();
  if (!channel) return;
  try {
    const message: AccountChangedMessage = { type: 'account-changed', sender: TAB_ID };
    channel.postMessage(message);
  } catch {
    // A closed channel or a browser that refuses the message: the other tabs catch up on their next request.
  } finally {
    channel.close();
  }
}

/**
 * Calls `listener` whenever another tab reports an account change; returns the unsubscribe function (which also
 * closes the channel). Without `BroadcastChannel` it does nothing.
 */
export function subscribeAccountChanged(listener: () => void): () => void {
  const channel = openChannel();
  if (!channel) return () => {};
  const onMessage = (event: MessageEvent<unknown>): void => {
    if (isAccountChangedMessage(event.data) && event.data.sender !== TAB_ID) listener();
  };
  channel.addEventListener('message', onMessage);
  return () => {
    channel.removeEventListener('message', onMessage);
    channel.close();
  };
}
