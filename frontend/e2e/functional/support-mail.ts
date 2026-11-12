/**
 * The mail catcher of the stack under test, for the step of journey 38 that reads the batch-draft e-mail
 * ([FU-27](../../../docs/follow-ups.md#fu-27-check-the-batch-draft-e-mail-in-a-mail-catcher)).
 *
 * `E2E_MAIL_API` holds the address of the catcher's web page and API, a Mailpit server
 * (<https://mailpit.axllent.org>; its REST API `/api/v1/…`) that receives the stack's outgoing e-mail
 * (`VERDICTUM_SMTP_HOST` pointing at its SMTP port, `VERDICTUM_SMTP_SECURITY=none`), for example
 * `http://127.0.0.1:8025` (the `mailpit` service of `docker-compose.yml`, compose profile `mail`). A test stack
 * only: the catcher keeps every message the stack sends and shows it to anyone who can reach its port.
 *
 * When `E2E_MAIL_API` is unset (or blank), {@link mailCatcherAvailable} records the annotation `E2E_MAIL_API`
 * naming the step it skips, and the journey passes without it. The helpers read only the messages to an
 * address the journey gives (its fresh users, whose addresses are unique to the run), so messages of other
 * runs or other journeys never confuse them, and they delete only messages they read. Nothing here prints a
 * message: it holds a link to a draft.
 *
 * {@link draftEmailTexts} reads the backend's own texts of the e-mail (`TEXTS` of
 * `backend/verdictum/services/draft_emails.py`), so that the journey compares the message with what the
 * backend means to send instead of a copy of it, as `tr()` reads the interface's locale bundles.
 */
import { readFileSync } from 'node:fs';
import type { Language } from '../support/i18n';
import { expect, test } from './support';

/** The environment variable with the address of the mail catcher's API. */
export const MAIL_VARIABLE = 'E2E_MAIL_API';

/** How long a step waits for a message after the event that sends it (the worker sends it within seconds). */
export const MAIL_TIMEOUT = 60_000;

/** Upper bound for one call of the catcher's API. */
const MAIL_REQUEST_TIMEOUT = 10_000;

/** A message as the catcher received it (`GET /api/v1/message/{id}` and its headers). */
export interface CaughtMessage {
  id: string;
  /** The addresses of the `To`, `Cc` and `Bcc` fields (`Bcc`: envelope recipients not in a header). */
  to: string[];
  cc: string[];
  bcc: string[];
  subject: string;
  /** The plain-text body, with `\n` line ends (SMTP's `\r\n` normalised). */
  text: string;
  /** The HTML body (empty for a plain-text message). */
  html: string;
  /** The message's headers, each with its values. */
  headers: Record<string, string[]>;
}

/** The catcher's base URL from `E2E_MAIL_API` (without a trailing slash), or `null` when unset or blank. */
export function mailApiBase(): string | null {
  const value = (process.env[MAIL_VARIABLE] ?? '').trim();
  if (value === '') return null;
  let url: URL;
  try {
    url = new URL(value);
  } catch {
    throw new Error(`${MAIL_VARIABLE} is not a URL: use the catcher's address, e.g. http://127.0.0.1:8025`);
  }
  if (url.protocol !== 'http:' && url.protocol !== 'https:') {
    throw new Error(`${MAIL_VARIABLE} must be an http or https address, e.g. http://127.0.0.1:8025`);
  }
  return value.replace(/\/+$/, '');
}

/**
 * Whether the stack's mail catcher can be read (`E2E_MAIL_API` is set). When it is not, records the annotation
 * `E2E_MAIL_API` saying that `what` is skipped, so the journey's report shows the step that did not run.
 */
export function mailCatcherAvailable(what: string): boolean {
  if (mailApiBase() !== null) return true;
  test.info().annotations.push({
    type: MAIL_VARIABLE,
    description: `${what}: skipped, ${MAIL_VARIABLE} is unset (the address of the stack's mail catcher, e.g. http://127.0.0.1:8025)`,
  });
  return false;
}

/** A call of the catcher's API (`path` below `/api/v1/`); throws unless it answers 2xx. */
async function mailApi(path: string, init: RequestInit = {}): Promise<Response> {
  const base = mailApiBase();
  if (base === null) throw new Error(`${MAIL_VARIABLE} is unset: check mailCatcherAvailable() first`);
  let response: Response;
  try {
    response = await fetch(`${base}/api/v1/${path}`, {
      ...init,
      headers: { Accept: 'application/json', ...init.headers },
      signal: AbortSignal.timeout(MAIL_REQUEST_TIMEOUT),
    });
  } catch (error) {
    const reason = error instanceof Error ? error.message : String(error);
    throw new Error(`${MAIL_VARIABLE}: the mail catcher at ${base} does not answer (${reason})`, { cause: error });
  }
  if (!response.ok) {
    throw new Error(`${MAIL_VARIABLE}: ${init.method ?? 'GET'} /api/v1/${path.split('?')[0]} answered HTTP ${response.status}`);
  }
  return response;
}

/** Fails with a clear message when the catcher does not answer (before a journey waits for a batch). */
export async function checkMailCatcher(): Promise<void> {
  const info = (await (await mailApi('info')).json()) as { Version?: unknown };
  if (typeof info.Version !== 'string') {
    throw new Error(`${MAIL_VARIABLE}: ${mailApiBase()} does not look like a Mailpit API (no version in /api/v1/info)`);
  }
}

interface MailpitAddress {
  Name: string;
  Address: string;
}

interface MailpitSummary {
  ID: string;
  To: MailpitAddress[] | null;
}

interface MailpitMessage {
  ID: string;
  To: MailpitAddress[] | null;
  Cc: MailpitAddress[] | null;
  Bcc: MailpitAddress[] | null;
  Subject: string;
  Text: string;
  HTML: string;
}

function addresses(list: MailpitAddress[] | null): string[] {
  return (list ?? []).map((entry) => entry.Address.toLowerCase());
}

/** The ids of the messages whose `To` holds `address` (the catcher's search, then an exact check). */
async function messageIdsTo(address: string): Promise<string[]> {
  const wanted = address.toLowerCase();
  const query = new URLSearchParams({ query: `to:"${wanted}"`, limit: '50' });
  const found = (await (await mailApi(`search?${query.toString()}`)).json()) as { messages: MailpitSummary[] | null };
  return (found.messages ?? []).filter((message) => addresses(message.To).includes(wanted)).map((message) => message.ID);
}

/** Reads one message with its headers. */
async function readMessage(id: string): Promise<CaughtMessage> {
  const encoded = encodeURIComponent(id);
  const message = (await (await mailApi(`message/${encoded}`)).json()) as MailpitMessage;
  const headers = (await (await mailApi(`message/${encoded}/headers`)).json()) as Record<string, string[]>;
  return {
    id: message.ID,
    to: addresses(message.To),
    cc: addresses(message.Cc),
    bcc: addresses(message.Bcc),
    subject: message.Subject,
    text: message.Text.replace(/\r\n/g, '\n'),
    html: message.HTML,
    headers,
  };
}

/**
 * Waits up to `timeoutMs` for at least one message to `address` and returns all messages to it, read (oldest
 * first). Fails with the wait's own message when none arrives.
 */
export async function waitForMessagesTo(address: string, timeoutMs: number = MAIL_TIMEOUT): Promise<CaughtMessage[]> {
  let ids: string[] = [];
  await expect
    .poll(
      async () => {
        ids = await messageIdsTo(address);
        return ids.length;
      },
      { message: `waiting for an e-mail to ${address} in the mail catcher`, timeout: timeoutMs, intervals: [1_000, 2_000] },
    )
    .toBeGreaterThan(0);
  const messages: CaughtMessage[] = [];
  for (const id of ids.reverse()) messages.push(await readMessage(id)); // the search lists the newest first
  return messages;
}

/** Deletes the messages `ids` (ones the journey read) from the catcher. */
export async function deleteMessages(ids: readonly string[]): Promise<void> {
  if (ids.length === 0) return;
  await mailApi('messages', {
    method: 'DELETE',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ IDs: ids }),
  });
}

// ---------------------------------------------------------------------------------------------
// The backend's texts of the batch-draft e-mail
// ---------------------------------------------------------------------------------------------

/** The fields of `DraftEmailTexts` in `backend/verdictum/services/draft_emails.py`. */
const DRAFT_EMAIL_FIELDS = [
  'ready_title',
  'failed_title',
  'greeting',
  'ready_text',
  'failed_text',
  'firm_label',
  'link_label',
  'privacy_note',
  'footer',
] as const;

/** The e-mail texts of one interface language, `{placeholders}` unfilled. */
export type DraftEmailTexts = Record<(typeof DRAFT_EMAIL_FIELDS)[number], string>;

const DRAFT_EMAILS_SOURCE = new URL('../../../backend/verdictum/services/draft_emails.py', import.meta.url);

const PYTHON_ESCAPES: Readonly<Record<string, string>> = { '\\': '\\', '"': '"', "'": "'", n: '\n', t: '\t' };

/** The value of a double-quoted Python string literal's body (the few escapes the texts could use). */
function pythonString(body: string): string {
  return body.replace(/\\(.)/g, (match: string, char: string) => {
    const replaced = PYTHON_ESCAPES[char];
    if (replaced === undefined) throw new Error(`draft_emails.py: unsupported escape ${match} in an e-mail text`);
    return replaced;
  });
}

/**
 * The backend's e-mail texts in `language` (`TEXTS` of `backend/verdictum/services/draft_emails.py`), read
 * from the source: each field is one double-quoted string or adjacent ones in parentheses, as Python joins
 * them. Throws when the file no longer has that shape, so that a change there fails loudly here.
 */
export function draftEmailTexts(language: Language): DraftEmailTexts {
  const source = readFileSync(DRAFT_EMAILS_SOURCE, 'utf8').replace(/\r\n/g, '\n');
  const start = source.indexOf(`\n    "${language}": DraftEmailTexts(\n`);
  const end = start < 0 ? -1 : source.indexOf('\n    ),\n', start);
  if (start < 0 || end < 0) throw new Error(`draft_emails.py: no TEXTS entry for "${language}"`);
  const fields: Record<string, string> = {};
  let current: string | null = null;
  for (const line of source.slice(start, end).split('\n').slice(2)) {
    const field = /^ {8}(\w+)=(.*)$/.exec(line);
    if (field) {
      current = field[1] ?? null;
      if (current !== null) fields[current] = '';
    } else if (line.trim() === '),') {
      current = null; // the end of a parenthesised field; the next line starts the next field
    }
    const rest = field ? (field[2] ?? '') : line;
    if (current === null) continue;
    for (const literal of rest.matchAll(/"((?:[^"\\]|\\.)*)"/g)) {
      fields[current] = (fields[current] ?? '') + pythonString(literal[1] ?? '');
    }
  }
  const texts = {} as DraftEmailTexts;
  for (const name of DRAFT_EMAIL_FIELDS) {
    const value = fields[name];
    if (!value) throw new Error(`draft_emails.py: no text "${name}" for "${language}" (support-mail.ts reads it)`);
    texts[name] = value;
  }
  return texts;
}

/** Fills the `{name}` placeholders of a backend text (Python's `str.format` with named fields). */
export function fillPlaceholders(text: string, values: Record<string, string>): string {
  return text.replace(/\{(\w+)\}/g, (match: string, name: string) => values[name] ?? match);
}

/**
 * The subject and body the backend writes for a ready batch draft (`compose_email` of `draft_emails.py`): the
 * recipient's name, the firm, the day the draft was started (UTC) and the link.
 */
export function readyDraftEmail(
  texts: DraftEmailTexts,
  values: { name: string; firm: string; date: string; link: string },
): { subject: string; body: string } {
  const lines = [
    fillPlaceholders(texts.greeting, { name: values.name }),
    '',
    fillPlaceholders(texts.ready_text, { date: values.date }),
    '',
    `${texts.firm_label}: ${values.firm}`,
    `${texts.link_label}: ${values.link}`,
    '',
    texts.privacy_note,
    '',
    texts.footer,
    '',
  ];
  return { subject: `Verdictum: ${texts.ready_title} – ${values.firm}`, body: lines.join('\n') };
}

/** The UTC day (`YYYY-MM-DD`) of an API timestamp; one without a zone is UTC, as the backend stores it. */
export function utcDay(timestamp: string): string {
  const zoned = /(?:[zZ]|[+-]\d\d:?\d\d)$/.test(timestamp) ? timestamp : `${timestamp}Z`;
  const date = new Date(zoned);
  if (Number.isNaN(date.getTime())) throw new Error(`Not a timestamp: ${timestamp}`);
  return date.toISOString().slice(0, 10);
}
