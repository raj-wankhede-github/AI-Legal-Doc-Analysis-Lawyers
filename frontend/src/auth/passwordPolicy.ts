/**
 * Client-side password policy hints mirroring the backend (NIST 800-63B, spec §4):
 * 12–128 characters, must not contain the e-mail local part (when it has ≥ 4 characters) or
 * equal it. The common-password check happens server-side only (`weak_password` error).
 * These checks are guidance for the user; the server remains the authority.
 */
export const PASSWORD_MIN_LENGTH = 12;
export const PASSWORD_MAX_LENGTH = 128;
const MIN_LOCAL_PART_FOR_CONTAINS = 4;

export interface PasswordChecks {
  minLength: boolean;
  maxLength: boolean;
  notEmail: boolean;
  match: boolean;
}

function fold(value: string): string {
  return value.normalize('NFKC').toLowerCase();
}

/** Evaluates the policy rules shown next to password fields. */
export function checkPassword(password: string, confirmation: string, email?: string | null): PasswordChecks {
  const normalized = password.normalize('NFKC');
  const length = [...normalized].length;
  let notEmail = true;
  if (email) {
    const folded = fold(password);
    const local = fold(email.split('@', 1)[0] ?? '');
    if (local && (folded === local || (local.length >= MIN_LOCAL_PART_FOR_CONTAINS && folded.includes(local)))) {
      notEmail = false;
    }
    if (folded === fold(email)) notEmail = false;
  }
  return {
    minLength: length >= PASSWORD_MIN_LENGTH,
    maxLength: length <= PASSWORD_MAX_LENGTH,
    notEmail,
    match: password.length > 0 && password === confirmation,
  };
}

export function allChecksPass(checks: PasswordChecks): boolean {
  return checks.minLength && checks.maxLength && checks.notEmail && checks.match;
}
