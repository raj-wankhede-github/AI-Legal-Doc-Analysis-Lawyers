/**
 * The firm's hearing reminder times (`/api/admin/hearing-reminders`; India profile, firm administrators only;
 * follow-up FU-51): the hour of the reminder the evening before a hearing, whether the reminder on its morning
 * is sent, and that one's hour. Whole local hours in the profile's timezone (Asia/Kolkata), within bounds the
 * server sends along; `null` returns an hour to the deployment default. A firm without a hearing diary
 * (Hungary) gets 404.
 */
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { authKeys } from '../auth';
import { api } from '../client';
import { adminKeys } from './keys';

/** One reminder's hour: the one in use, the deployment default, the firm's own (or `null`) and the bounds. */
export interface HearingReminderTime {
  hour: number;
  default_hour: number;
  override: number | null;
  min_hour: number;
  max_hour: number;
}

export interface HearingReminderSettings {
  timezone: string;
  /** `VERDICTUM_HEARING_REMINDERS_ENABLED`: `false` sends no reminder in this deployment. */
  deployment_enabled: boolean;
  /** Whether this deployment sends e-mail at all. */
  email_enabled: boolean;
  evening: HearingReminderTime;
  morning_enabled: boolean;
  morning: HearingReminderTime;
}

/** Partial update; at least one field. An hour outside its bounds is refused with 422 `out_of_range`. */
export interface UpdateHearingReminderSettingsRequest {
  evening_hour?: number | null;
  morning_enabled?: boolean;
  morning_hour?: number | null;
}

export const hearingRemindersApi = {
  getHearingReminders: (signal?: AbortSignal) =>
    api.get<HearingReminderSettings>('/api/admin/hearing-reminders', { signal }),
  updateHearingReminders: (body: UpdateHearingReminderSettingsRequest) =>
    api.patch<HearingReminderSettings>('/api/admin/hearing-reminders', body),
};

/** The firm's reminder times; `enabled` is false for anyone but an administrator of an India-profile firm. */
export function useHearingReminderSettings(enabled = true) {
  return useQuery({
    queryKey: adminKeys.hearingReminders,
    queryFn: ({ signal }) => hearingRemindersApi.getHearingReminders(signal),
    enabled,
  });
}

/** Saves a change; `/api/auth/me` carries the times to every user's *Account security* page, so it refreshes. */
export function useUpdateHearingReminderSettings() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (body: UpdateHearingReminderSettingsRequest) => hearingRemindersApi.updateHearingReminders(body),
    onSuccess: (settings) => {
      queryClient.setQueryData(adminKeys.hearingReminders, settings);
      void queryClient.invalidateQueries({ queryKey: adminKeys.auditAll });
      void queryClient.invalidateQueries({ queryKey: authKeys.me });
    },
  });
}
