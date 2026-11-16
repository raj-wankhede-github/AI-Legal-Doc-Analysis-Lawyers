/** Query keys of the administration endpoints (shared by the modules of this folder). */
import type { AuditQuery } from './audit';
import type { JobsQuery } from './jobs';
import type { UsagePeriodParams } from './usage';

export const adminKeys = {
  all: ['admin'] as const,
  users: ['admin', 'users'] as const,
  invitations: ['admin', 'invitations'] as const,
  settings: ['admin', 'settings'] as const,
  aiSettings: ['admin', 'ai-settings'] as const,
  hearingReminders: ['admin', 'hearing-reminders'] as const,
  usageAll: ['admin', 'usage'] as const,
  usage: (period: UsagePeriodParams) => ['admin', 'usage', { from: period.from, to: period.to }] as const,
  /** The report without a period: the current UTC month (dashboard tile, budget notice). */
  currentMonthUsage: ['admin', 'usage', { scope: 'current_month' }] as const,
  auditAll: ['admin', 'audit'] as const,
  audit: (query: AuditQuery) => ['admin', 'audit', query] as const,
  jobsAll: ['admin', 'jobs'] as const,
  jobs: (query: JobsQuery) => ['admin', 'jobs', query] as const,
  taxonomy: ['admin', 'taxonomy'] as const,
};
