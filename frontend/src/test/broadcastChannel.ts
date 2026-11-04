/**
 * In-memory `BroadcastChannel` for the cross-tab tests. `setup.ts` removes the global before each test (Node's
 * real one would carry one test file's messages to other files in the same process); a test of the cross-tab
 * sync installs this one:
 *
 * ```ts
 * const bus = installBroadcastChannelMock();
 * bus.deliver('verdictum-auth', { type: 'account-changed', sender: 'another-tab' });   // another tab posts
 * expect(bus.sent).toEqual([{ name: 'verdictum-auth', data: { type: 'account-changed', sender: expect.any(String) } }]);
 * ```
 * Restored after each test (`unstubGlobals: true`).
 */
import { vi } from 'vitest';

export interface SentMessage {
  name: string;
  data: unknown;
}

export interface BroadcastBus {
  /** Every message this tab's code posted, in order. */
  readonly sent: SentMessage[];
  /** Delivers `data` to every open channel named `name`, as a post from another tab would. */
  deliver(name: string, data: unknown): void;
  /** Number of channels open now (a listener that unsubscribed closes its channel). */
  openChannels(name?: string): number;
}

export function installBroadcastChannelMock(): BroadcastBus {
  const open = new Set<FakeBroadcastChannel>();
  const sent: SentMessage[] = [];

  const dispatch = (name: string, data: unknown, except?: FakeBroadcastChannel): void => {
    for (const channel of [...open]) {
      if (channel !== except && channel.name === name) {
        channel.dispatchEvent(new MessageEvent('message', { data: structuredClone(data) }));
      }
    }
  };

  class FakeBroadcastChannel extends EventTarget {
    readonly name: string;
    private closed = false;

    constructor(name: string) {
      super();
      this.name = name;
      open.add(this);
    }

    postMessage(data: unknown): void {
      if (this.closed) throw new DOMException('The channel is closed.', 'InvalidStateError');
      sent.push({ name: this.name, data: structuredClone(data) });
      dispatch(this.name, data, this);
    }

    close(): void {
      this.closed = true;
      open.delete(this);
    }
  }

  vi.stubGlobal('BroadcastChannel', FakeBroadcastChannel);
  return {
    sent,
    deliver: (name, data) => dispatch(name, data),
    openChannels: (name) => [...open].filter((channel) => name === undefined || channel.name === name).length,
  };
}
