/** Colour maps shared by status and grounding badges (Mantine colour names). */
import type { Support } from '../api/types';

/** Colour per status value used anywhere in the API (cases, documents, jobs, drafts, usage…). */
export const STATUS_COLORS: Record<string, string> = {
  open: 'blue',
  closed: 'gray',
  archived: 'dark',
  uploaded: 'gray',
  processing: 'blue',
  ready: 'teal',
  failed: 'red',
  queued: 'gray',
  running: 'blue',
  succeeded: 'teal',
  draft: 'gray',
  in_review: 'yellow',
  final: 'teal',
  idle: 'gray',
  active: 'teal',
  inactive: 'gray',
  pending: 'yellow',
  accepted: 'teal',
  revoked: 'red',
  expired: 'gray',
  ok: 'teal',
  error: 'red',
  refusal: 'orange',
  truncated: 'orange',
};

/** Grounding colours: supported = green, unverified = orange, no source = red. */
export const SUPPORT_COLORS: Record<Support, string> = {
  supported: 'green',
  unverified: 'orange',
  no_source: 'red',
};
