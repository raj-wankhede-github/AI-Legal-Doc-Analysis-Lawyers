/**
 * The advocate's own details for court papers (migration 0012):
 * - `GET /api/auth/me/advocate-profile` → {@link AdvocateProfile} of the signed-in user
 * - `PUT /api/auth/me/advocate-profile` (every field; left out, `null` or blank = cleared) → the saved profile
 *
 * The court-paper templates of the India profile print these values through the `{{advocate.…}}`
 * placeholders; an empty field becomes a `[[MISSING: …]]` marker in the draft.
 */
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { api } from './client';

/** The fields in display order (`{{advocate.<field>}}` in fixed template text). */
export const ADVOCATE_PROFILE_FIELDS = [
  'name',
  'designation',
  'enrolment_no',
  'phone',
  'email',
  'office_address',
] as const;

export type AdvocateProfileField = (typeof ADVOCATE_PROFILE_FIELDS)[number];

export type AdvocateProfile = Record<AdvocateProfileField, string | null>;

/** Server limits (`schemas/advocate_profile.py`). */
export const ADVOCATE_PROFILE_MAX_LENGTH: Record<AdvocateProfileField, number> = {
  name: 200,
  designation: 120,
  enrolment_no: 60,
  phone: 120,
  email: 254,
  office_address: 600,
};

/** Under `auth`, so switching accounts drops it with the other per-account data. */
export const advocateProfileKeys = {
  profile: ['auth', 'advocate-profile'] as const,
};

/** A profile with every field present (`null` = not set), whatever the server left out. */
export function normalizeAdvocateProfile(raw: unknown): AdvocateProfile {
  const source = raw && typeof raw === 'object' ? (raw as Record<string, unknown>) : {};
  const result = {} as AdvocateProfile;
  for (const field of ADVOCATE_PROFILE_FIELDS) {
    const value = source[field];
    result[field] = typeof value === 'string' && value.trim() !== '' ? value : null;
  }
  return result;
}

export const advocateProfileApi = {
  get: async (signal?: AbortSignal): Promise<AdvocateProfile> =>
    normalizeAdvocateProfile(await api.get<unknown>('/api/auth/me/advocate-profile', { signal })),
  put: async (body: AdvocateProfile): Promise<AdvocateProfile> =>
    normalizeAdvocateProfile(await api.put<unknown>('/api/auth/me/advocate-profile', body)),
};

export function useAdvocateProfile({ enabled = true }: { enabled?: boolean } = {}) {
  return useQuery({
    queryKey: advocateProfileKeys.profile,
    queryFn: ({ signal }) => advocateProfileApi.get(signal),
    enabled,
  });
}

export function useSaveAdvocateProfile() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (body: AdvocateProfile) => advocateProfileApi.put(body),
    onSuccess: (saved) => queryClient.setQueryData(advocateProfileKeys.profile, saved),
  });
}
