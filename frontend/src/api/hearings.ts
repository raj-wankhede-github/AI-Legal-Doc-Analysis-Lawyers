/**
 * Hearing diary and calendar endpoints (India profile; the owner's decision of 2026-11-16) plus
 * React Query hooks.
 *
 * Every endpoint answers 404 in a firm whose legal profile keeps no hearing diary (Hungary), so the
 * interface shows these screens only in India-profile firms ({@link hasHearingDiary}). Case members
 * read the hearings, editors and owners change them. Days and times are the court's local ones
 * (Asia/Kolkata); `today` in the answers is that day, so the interface splits upcoming and past
 * hearings as the server does, whatever the browser's time zone.
 *
 * Each user keeps their own calendar (FU-50): the cases they added on a case's Hearings tab
 * (`PUT`/`DELETE /api/cases/{id}/calendar`), and every case whose hearing they added. The Calendar
 * page, the `.ics` file of upcoming hearings, the subscription link and the reminder e-mails hold
 * the hearings of those cases only; the case's own views stay the same for every member.
 */
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { caseKeys, invalidateCase, type CaseStatus } from './cases';
import { apiPath, api, downloadAndSave } from './client';
import type { Id, IsoDate, IsoDateTime, MeFirm, UserRef } from './types';

// ---------------------------------------------------------------------------------------------
// Types (field names mirror the backend JSON)
// ---------------------------------------------------------------------------------------------

export interface Hearing {
  id: Id;
  case_id: Id;
  hearing_date: IsoDate;
  /** `HH:MM`, the court's local time; `null` when not known. */
  hearing_time: string | null;
  purpose: string | null;
  outcome: string | null;
  created_by: UserRef;
  created_at: IsoDateTime;
  updated_at: IsoDateTime;
}

/** `GET /api/cases/{id}/hearings`: latest first. */
export interface HearingList {
  items: Hearing[];
  /** Today in the firm's timezone. */
  today: IsoDate;
  next_hearing_id: Id | null;
  /** Whether the caller put the case into their own calendar (FU-50). */
  in_my_calendar: boolean;
}

export interface HearingRequest {
  hearing_date: IsoDate;
  hearing_time?: string | null;
  purpose?: string | null;
  outcome?: string | null;
}

/** Partial update: only the fields present change; `null` clears time, purpose or outcome. */
export type HearingUpdate = Partial<HearingRequest>;

export interface CalendarCase {
  id: Id;
  title: string;
  reference_no: string | null;
  status: CaseStatus;
  court_name: string | null;
  court_case_number: string | null;
  court_hall: string | null;
}

export interface CalendarHearing {
  id: Id;
  hearing_date: IsoDate;
  hearing_time: string | null;
  purpose: string | null;
  outcome: string | null;
  case: CalendarCase;
}

/**
 * `GET /api/hearings`: the hearings of the cases in the caller's own calendar, by day and time
 * (untimed ones first on a day).
 */
export interface CalendarResponse {
  items: CalendarHearing[];
  today: IsoDate;
  date_from: IsoDate;
  date_to: IsoDate;
  /** How many cases the caller put into their calendar (0: the calendar is empty, not just the month). */
  calendar_cases: number;
}

/** `GET /api/hearings/feed`: whether the caller has a calendar subscription link (never the link itself). */
export interface HearingFeedStatus {
  active: boolean;
  created_at: IsoDateTime | null;
  /** When a calendar last fetched the link; `null` before the first fetch. */
  last_used_at: IsoDateTime | null;
}

/** `POST /api/hearings/feed`: the new link, shown this once (only its hash is stored). */
export interface HearingFeedCreated {
  url: string;
  created_at: IsoDateTime;
}

/** Length limits mirroring the API schema (the API validates again and stays authoritative). */
export const HEARING_LIMITS = { purpose: 300, outcome: 5_000 } as const;

/**
 * Whether the firm's legal profile keeps court details and a hearing diary: India
 * (`ProfileSpec.hearing_diary` in `backend/verdictum/languages.py`).
 */
export function hasHearingDiary(firm: Pick<MeFirm, 'legal_profile'> | null | undefined): boolean {
  return firm?.legal_profile === 'in';
}

// ---------------------------------------------------------------------------------------------
// Query keys and endpoints
// ---------------------------------------------------------------------------------------------

export const hearingKeys = {
  all: ['hearings'] as const,
  forCase: (caseId: string) => [...caseKeys.detail(caseId), 'hearings'] as const,
  calendar: (from: IsoDate, to: IsoDate) => ['hearings', 'calendar', from, to] as const,
  feed: ['hearings', 'feed'] as const,
};

export const hearingsApi = {
  list: (caseId: string, signal?: AbortSignal) =>
    api.get<HearingList>(apiPath`/api/cases/${caseId}/hearings`, { signal }),
  create: (caseId: string, body: HearingRequest) =>
    api.post<Hearing>(apiPath`/api/cases/${caseId}/hearings`, body),
  update: (caseId: string, hearingId: string, body: HearingUpdate) =>
    api.patch<Hearing>(apiPath`/api/cases/${caseId}/hearings/${hearingId}`, body),
  remove: (caseId: string, hearingId: string) => api.delete(apiPath`/api/cases/${caseId}/hearings/${hearingId}`),
  addToMyCalendar: (caseId: string) => api.put(apiPath`/api/cases/${caseId}/calendar`),
  removeFromMyCalendar: (caseId: string) => api.delete(apiPath`/api/cases/${caseId}/calendar`),
  calendar: (from: IsoDate, to: IsoDate, signal?: AbortSignal) =>
    api.get<CalendarResponse>('/api/hearings', { query: { date_from: from, date_to: to }, signal }),
  feedStatus: (signal?: AbortSignal) => api.get<HearingFeedStatus>('/api/hearings/feed', { signal }),
  createFeed: () => api.post<HearingFeedCreated>('/api/hearings/feed'),
  revokeFeed: () => api.delete('/api/hearings/feed'),
};

/** Downloads one hearing as an `.ics` file for the user's own calendar. */
export function downloadHearingIcs(caseId: string, hearing: Pick<Hearing, 'id' | 'hearing_date'>): Promise<void> {
  return downloadAndSave(
    apiPath`/api/cases/${caseId}/hearings/${hearing.id}/calendar.ics`,
    `hearing-${hearing.hearing_date}.ics`,
  );
}

/** Downloads every upcoming hearing of the cases in the user's own calendar as one `.ics` file. */
export function downloadUpcomingIcs(): Promise<void> {
  return downloadAndSave('/api/hearings/upcoming.ics', 'verdictum-hearings.ics');
}

// ---------------------------------------------------------------------------------------------
// Hooks
// ---------------------------------------------------------------------------------------------

export function useCaseHearings(caseId: string) {
  return useQuery({
    queryKey: hearingKeys.forCase(caseId),
    queryFn: ({ signal }) => hearingsApi.list(caseId, signal),
  });
}

export function useCalendar(from: IsoDate, to: IsoDate, options: { enabled?: boolean } = {}) {
  return useQuery({
    queryKey: hearingKeys.calendar(from, to),
    queryFn: ({ signal }) => hearingsApi.calendar(from, to, signal),
    enabled: options.enabled ?? true,
  });
}

/** After a change: the case's diary, its header and next hearing, the case lists and every calendar. */
async function refreshAfterChange(queryClient: ReturnType<typeof useQueryClient>, caseId: string): Promise<void> {
  await Promise.all([
    queryClient.invalidateQueries({ queryKey: hearingKeys.forCase(caseId) }),
    queryClient.invalidateQueries({ queryKey: hearingKeys.all }),
    invalidateCase(queryClient, caseId),
  ]);
}

export function useCreateHearing(caseId: string) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (body: HearingRequest) => hearingsApi.create(caseId, body),
    onSuccess: () => refreshAfterChange(queryClient, caseId),
  });
}

export function useUpdateHearing(caseId: string) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: ({ hearingId, body }: { hearingId: string; body: HearingUpdate }) =>
      hearingsApi.update(caseId, hearingId, body),
    onSuccess: () => refreshAfterChange(queryClient, caseId),
  });
}

export function useDeleteHearing(caseId: string) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (hearingId: string) => hearingsApi.remove(caseId, hearingId),
    onSuccess: () => refreshAfterChange(queryClient, caseId),
  });
}

/**
 * Puts the case into the caller's own calendar (`true`) or takes it out (`false`), then refreshes the
 * case's diary (its `in_my_calendar`) and every calendar view.
 */
export function useSetInMyCalendar(caseId: string) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (value: boolean) => (value ? hearingsApi.addToMyCalendar(caseId) : hearingsApi.removeFromMyCalendar(caseId)),
    onSuccess: () =>
      Promise.all([
        queryClient.invalidateQueries({ queryKey: hearingKeys.forCase(caseId) }),
        queryClient.invalidateQueries({ queryKey: hearingKeys.all }),
      ]),
  });
}

/** The caller's calendar subscription link (FU-48): whether there is one and since when. */
export function useHearingFeed(options: { enabled?: boolean } = {}) {
  return useQuery({
    queryKey: hearingKeys.feed,
    queryFn: ({ signal }) => hearingsApi.feedStatus(signal),
    enabled: options.enabled ?? true,
  });
}

/**
 * Makes a new subscription link, replacing the old one. The answer holds the secret link: `gcTime: 0`
 * keeps it out of the mutation cache once the component that shows it lets go (`reset()`).
 */
export function useCreateHearingFeed() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: () => hearingsApi.createFeed(),
    gcTime: 0,
    onSuccess: () => queryClient.invalidateQueries({ queryKey: hearingKeys.feed }),
  });
}

export function useRevokeHearingFeed() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: () => hearingsApi.revokeFeed(),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: hearingKeys.feed }),
  });
}
