import { Button, Loader } from '@mantine/core';
import { IconAlertTriangle, IconCircleCheck, IconSend } from '@tabler/icons-react';
import { useEffect, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { StatusPage } from '../components/StatusPage';
import {
  decodeReceivedHash,
  ECOURTS_CHANNEL,
  isAckMessage,
  isAllowedReferrer,
  type EcourtsTextMessage,
} from '../features/hearings/ecourtsBridge';

/** How long the page waits for a case page to take the text. */
const ACK_TIMEOUT_MS = 3_000;

type State = 'sending' | 'sent' | 'nobody' | 'invalid';

function newId(): string {
  return typeof crypto !== 'undefined' && 'randomUUID' in crypto ? crypto.randomUUID() : String(Math.random());
}

/**
 * `/ecourts-receive` (public): where the *Send to Verdictum* bookmark brings the eCourts window with the
 * page's text in the address's fragment (FU-47, `features/hearings/ecourtsBridge.ts`). It hands the
 * text to the case page that waits for it, drops it from the address and closes its window. It sends
 * nothing to the server and needs no sign-in.
 */
export default function EcourtsReceivePage() {
  const { t } = useTranslation('cases');
  // Read once, before the effect drops the text from the address (React's strict mode runs effects twice).
  const [text] = useState(() => (isAllowedReferrer(document.referrer) ? decodeReceivedHash(window.location.hash) : null));
  const [id] = useState(newId);
  const [state, setState] = useState<State>(() =>
    text === null ? 'invalid' : typeof BroadcastChannel === 'undefined' ? 'nobody' : 'sending',
  );

  useEffect(() => {
    if (window.location.hash) window.history.replaceState(null, '', window.location.pathname);
    if (text === null || typeof BroadcastChannel === 'undefined') return undefined;
    const channel = new BroadcastChannel(ECOURTS_CHANNEL);
    let closeTimer: number | undefined;
    channel.addEventListener('message', (event: MessageEvent) => {
      if (!isAckMessage(event.data, id)) return;
      setState('sent');
      closeTimer = window.setTimeout(() => window.close(), 800);
    });
    const message: EcourtsTextMessage = { kind: 'ecourts-text', id, text };
    channel.postMessage(message);
    const timer = window.setTimeout(() => setState((current) => (current === 'sending' ? 'nobody' : current)), ACK_TIMEOUT_MS);
    return () => {
      window.clearTimeout(timer);
      if (closeTimer !== undefined) window.clearTimeout(closeTimer);
      channel.close();
    };
  }, [id, text]);

  const close = (
    <Button variant="light" onClick={() => window.close()}>
      {t('ecourts_import.receive.close')}
    </Button>
  );

  if (state === 'sending') {
    return <StatusPage icon={<Loader size={32} />} title={t('ecourts_import.receive.sending')} />;
  }
  if (state === 'sent') {
    return (
      <StatusPage
        icon={<IconCircleCheck size={32} />}
        title={t('ecourts_import.receive.sent_title')}
        description={t('ecourts_import.receive.sent_text')}
        actions={close}
      />
    );
  }
  return (
    <StatusPage
      icon={state === 'nobody' ? <IconSend size={32} /> : <IconAlertTriangle size={32} />}
      title={t(state === 'nobody' ? 'ecourts_import.receive.nobody_title' : 'ecourts_import.receive.invalid_title')}
      description={t(state === 'nobody' ? 'ecourts_import.receive.nobody_text' : 'ecourts_import.receive.invalid_text')}
      actions={close}
    />
  );
}
