import { screen } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import {
  ECOURTS_CHANNEL,
  type EcourtsAckMessage,
  type EcourtsTextMessage,
} from '../../features/hearings/ecourtsBridge';
import i18n from '../../i18n';
import { installBroadcastChannelMock } from '../../test/broadcastChannel';
import { installFetchMock } from '../../test/fetchMock';
import { makeMeta } from '../../test/fixtures';
import { renderWithProviders } from '../../test/utils';
import EcourtsReceivePage from '../EcourtsReceivePage';

const channels: BroadcastChannel[] = [];

function arriveWith(text: string): void {
  window.history.replaceState(null, '', `/ecourts-receive#${encodeURIComponent(JSON.stringify({ v: 1, t: text }))}`);
}

function setReferrer(value: string): void {
  Object.defineProperty(document, 'referrer', { configurable: true, get: () => value });
}

/** A case page that waits for eCourts: it records what arrives and acknowledges it. */
function waitingCasePage(): EcourtsTextMessage[] {
  const received: EcourtsTextMessage[] = [];
  const channel = new BroadcastChannel(ECOURTS_CHANNEL);
  channels.push(channel);
  channel.addEventListener('message', (event: Event) => {
    const data = (event as MessageEvent<EcourtsTextMessage>).data;
    received.push(data);
    const ack: EcourtsAckMessage = { kind: 'ecourts-ack', id: data.id };
    channel.postMessage(ack);
  });
  return received;
}

function render() {
  installFetchMock().on('GET', '/api/meta', makeMeta());
  return renderWithProviders(<EcourtsReceivePage />, { route: '/ecourts-receive', path: '/ecourts-receive', me: null });
}

beforeEach(async () => {
  await i18n.changeLanguage('en');
  setReferrer('');
  installBroadcastChannelMock();
  vi.spyOn(window, 'close').mockImplementation(() => {});
});

afterEach(() => {
  channels.splice(0).forEach((channel) => channel.close());
  vi.restoreAllMocks();
  window.history.replaceState(null, '', '/');
});

describe('EcourtsReceivePage', () => {
  it('hands the text to the waiting case page, drops it from the address and closes its window', async () => {
    const received = waitingCasePage();
    setReferrer('https://services.ecourts.gov.in/ecourtindia_v6/');
    arriveWith('Case Details\nCNR Number : MHPU010099992026');
    render();
    expect(await screen.findByText('Sent to Verdictum')).toBeInTheDocument();
    expect(received).toHaveLength(1);
    expect(received[0]?.text).toBe('Case Details\nCNR Number : MHPU010099992026');
    expect(window.location.hash).toBe('');
    await vi.waitFor(() => expect(window.close).toHaveBeenCalled(), { timeout: 2_000 });
  });

  it('says so when no case page is waiting', async () => {
    arriveWith('Case Details');
    render();
    expect(await screen.findByText('No Verdictum page is waiting', {}, { timeout: 5_000 })).toBeInTheDocument();
    expect(window.location.hash).toBe('');
  });

  it('refuses text from another site, and an address without text', async () => {
    const received = waitingCasePage();
    setReferrer('https://phishing.example/');
    arriveWith('Case Details');
    const { unmount } = render();
    expect(await screen.findByText('Nothing arrived from eCourts')).toBeInTheDocument();
    unmount();

    setReferrer('');
    window.history.replaceState(null, '', '/ecourts-receive');
    render();
    expect(await screen.findByText('Nothing arrived from eCourts')).toBeInTheDocument();
    expect(received).toHaveLength(0);
  });
});
