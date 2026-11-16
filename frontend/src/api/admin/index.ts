/**
 * Firm administration endpoints (`/api/admin/*`, spec §5 "Admin") plus React Query hooks.
 *
 * One module per area (`users`, `settings`, `aiSettings`, `hearingReminders`, `taxonomy`, `usage`, `audit`,
 * `jobs`) and
 * `keys` for the query keys; this index re-exports them all, so `import … from '../api/admin'` keeps
 * working, and combines their endpoint functions into `adminApi`.
 *
 * Shapes follow `backend/verdictum/schemas/admin.py`. Money values arrive as JSON numbers
 * (aggregates 4 decimals, single calls 6 decimals, budgets 2 decimals); the UI still formats
 * them defensively because they are rendered as text.
 *
 * Security notes:
 * - `invite_url` (contains the one-time invitation token) is returned only by the create call.
 *   It is never written to the query cache; the invitations list never contains tokens.
 * - The CSV exports (audit log, AI usage) are plain GETs (cookies + SameSite=Strict); they are downloaded
 *   through {@link downloadAuditCsv} and {@link downloadUsageCsv} so errors (rate limit, expired session)
 *   are reported in the UI.
 */
import { aiSettingsApi } from './aiSettings';
import { auditApi } from './audit';
import { hearingRemindersApi } from './hearingReminders';
import { jobsApi } from './jobs';
import { settingsApi } from './settings';
import { taxonomyApi } from './taxonomy';
import { usageApi } from './usage';
import { usersApi } from './users';

export * from './aiSettings';
export * from './audit';
export * from './csvExport';
export * from './hearingReminders';
export * from './jobs';
export * from './keys';
export * from './settings';
export * from './taxonomy';
export * from './usage';
export * from './users';

/** Every endpoint function of `/api/admin/*` in one object (the area modules export their own parts). */
export const adminApi = {
  ...usersApi,
  ...settingsApi,
  ...aiSettingsApi,
  ...hearingRemindersApi,
  ...usageApi,
  ...auditApi,
  ...jobsApi,
  ...taxonomyApi,
};
