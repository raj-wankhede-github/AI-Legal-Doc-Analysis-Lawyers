import { describe, expect, it, vi } from 'vitest';
import { installBroadcastChannelMock } from '../../test/broadcastChannel';
import {
  AUTH_CHANNEL_NAME,
  isAccountChangedMessage,
  postAccountChanged,
  subscribeAccountChanged,
} from '../authBroadcast';

describe('cross-tab account-change notice', () => {
  it('posts {type: account-changed} on the verdictum-auth channel and closes the channel again', () => {
    const bus = installBroadcastChannelMock();
    postAccountChanged();
    expect(AUTH_CHANNEL_NAME).toBe('verdictum-auth');
    expect(bus.sent).toEqual([
      { name: 'verdictum-auth', data: { type: 'account-changed', sender: expect.any(String) as string } },
    ]);
    expect(bus.openChannels()).toBe(0);
  });

  it("calls the listener for another tab's message, not for this tab's own or malformed ones", () => {
    const bus = installBroadcastChannelMock();
    const listener = vi.fn();
    const unsubscribe = subscribeAccountChanged(listener);
    expect(bus.openChannels('verdictum-auth')).toBe(1);

    postAccountChanged(); // this tab: it already shows the new account
    expect(listener).not.toHaveBeenCalled();

    for (const malformed of [null, 'account-changed', { type: 'account-changed' }, { type: 'other', sender: 'x' }]) {
      bus.deliver('verdictum-auth', malformed);
    }
    bus.deliver('another-channel', { type: 'account-changed', sender: 'another-tab' });
    expect(listener).not.toHaveBeenCalled();

    bus.deliver('verdictum-auth', { type: 'account-changed', sender: 'another-tab' });
    expect(listener).toHaveBeenCalledTimes(1);

    unsubscribe();
    expect(bus.openChannels()).toBe(0);
    bus.deliver('verdictum-auth', { type: 'account-changed', sender: 'another-tab' });
    expect(listener).toHaveBeenCalledTimes(1);
  });

  it('does nothing, and does not fail, where the browser has no BroadcastChannel', () => {
    vi.stubGlobal('BroadcastChannel', undefined);
    const listener = vi.fn();
    expect(() => postAccountChanged()).not.toThrow();
    const unsubscribe = subscribeAccountChanged(listener);
    expect(() => unsubscribe()).not.toThrow();
    expect(listener).not.toHaveBeenCalled();
  });

  it('does not fail when the channel cannot be opened or refuses the message', () => {
    vi.stubGlobal(
      'BroadcastChannel',
      class {
        constructor() {
          throw new DOMException('Blocked', 'SecurityError');
        }
      },
    );
    expect(() => postAccountChanged()).not.toThrow();
    expect(() => subscribeAccountChanged(vi.fn())()).not.toThrow();

    const close = vi.fn();
    vi.stubGlobal(
      'BroadcastChannel',
      class {
        postMessage(): void {
          throw new DOMException('Closed', 'InvalidStateError');
        }
        close = close;
      },
    );
    expect(() => postAccountChanged()).not.toThrow();
    expect(close).toHaveBeenCalledTimes(1);
  });

  it('recognises only well-formed messages', () => {
    expect(isAccountChangedMessage({ type: 'account-changed', sender: 'tab' })).toBe(true);
    expect(isAccountChangedMessage({ type: 'account-changed', sender: 1 })).toBe(false);
    expect(isAccountChangedMessage(undefined)).toBe(false);
  });
});
