/** Formats of second-factor codes (spec §4: 6-digit TOTP, recovery codes `xxxx-xxxx`). */
export const TOTP_CODE_PATTERN = /^\d{6}$/;
export const RECOVERY_CODE_PATTERN = /^[a-z0-9]{4}-[a-z0-9]{4}$/;

/**
 * Normalises a user-typed recovery code: trims, removes inner whitespace, lowercases and
 * inserts the dash when the user typed the 8 characters without it.
 */
export function normalizeRecoveryCode(raw: string): string {
  const compact = raw.trim().toLowerCase().replace(/\s+/g, '');
  if (/^[a-z0-9]{8}$/.test(compact)) return `${compact.slice(0, 4)}-${compact.slice(4)}`;
  return compact;
}
