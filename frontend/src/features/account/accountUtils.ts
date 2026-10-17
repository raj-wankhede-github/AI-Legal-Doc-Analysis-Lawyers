/**
 * Pure helpers for the account security page: MFA enrolment data checks, recovery code export
 * and a coarse user-agent description for the sessions list. Nothing here logs or persists
 * secrets; callers keep MFA secrets and recovery codes in component state only.
 */
import type { SessionInfo } from '../../api/types';

/** Scheme + type the backend uses for TOTP provisioning URIs (pyotp). */
const OTPAUTH_PREFIX = 'otpauth://totp/';
const MAX_OTPAUTH_LENGTH = 2048;
const BASE32_SECRET_PATTERN = /^[A-Z2-7]+=*$/;

/** True for a plausible TOTP provisioning URI (rendered only into a locally generated QR code). */
export function isOtpauthUri(value: unknown): value is string {
  return (
    typeof value === 'string' &&
    value.length <= MAX_OTPAUTH_LENGTH &&
    value.startsWith(OTPAUTH_PREFIX) &&
    // eslint-disable-next-line no-control-regex
    !/[\u0000-\u001f\u007f\s]/.test(value)
  );
}

/** True for a base32 TOTP secret as returned by `POST /api/auth/mfa/setup`. */
export function isBase32Secret(value: unknown): value is string {
  return typeof value === 'string' && value.length >= 16 && value.length <= 128 && BASE32_SECRET_PATTERN.test(value);
}

/** Groups a secret in blocks of four characters for manual entry (`ABCD EFGH …`). */
export function groupSecret(secret: string): string {
  return secret.replace(/=+$/, '').match(/.{1,4}/g)?.join(' ') ?? secret;
}

/** Only PNG data URLs produced by the QR encoder are rendered as `<img src>`. */
export function isPngDataUrl(value: unknown): value is string {
  return typeof value === 'string' && value.startsWith('data:image/png;base64,') && /^[A-Za-z0-9+/=]+$/.test(value.slice(22));
}

/** Keeps only well-formed recovery codes (defence in depth before rendering / saving). */
export function sanitizeRecoveryCodes(codes: unknown): string[] {
  if (!Array.isArray(codes)) return [];
  return codes.filter((code): code is string => typeof code === 'string' && /^[A-Za-z0-9-]{4,32}$/.test(code));
}

/** Plain-text file content for the recovery code download. */
export function recoveryCodesText(codes: readonly string[], header: string, note: string): string {
  return [header, '', ...codes, '', note, ''].join('\r\n');
}

// ---------------------------------------------------------------------------------------------
// Sessions
// ---------------------------------------------------------------------------------------------

export interface DeviceDescription {
  browser: string | null;
  os: string | null;
}

const BROWSERS: [RegExp, string][] = [
  [/Edg(?:e|A|iOS)?\//, 'Edge'],
  [/OPR\/|Opera/, 'Opera'],
  [/Firefox\/|FxiOS\//, 'Firefox'],
  [/Chrome\/|CriOS\//, 'Chrome'],
  [/Safari\//, 'Safari'],
];

const SYSTEMS: [RegExp, string][] = [
  [/Windows/, 'Windows'],
  [/iPhone|iPad|iPod/, 'iOS'],
  [/Android/, 'Android'],
  [/Mac OS X|Macintosh/, 'macOS'],
  [/CrOS/, 'ChromeOS'],
  [/Linux/, 'Linux'],
];

/** Coarse browser / OS guess from a user-agent string (display only). */
export function describeUserAgent(userAgent: string | null | undefined): DeviceDescription {
  if (!userAgent) return { browser: null, os: null };
  const browser = BROWSERS.find(([pattern]) => pattern.test(userAgent))?.[1] ?? null;
  const os = SYSTEMS.find(([pattern]) => pattern.test(userAgent))?.[1] ?? null;
  return { browser, os };
}

/** Current session first, then most recently active. */
export function sortSessions(sessions: readonly SessionInfo[]): SessionInfo[] {
  return [...sessions].sort((a, b) => {
    if (a.current !== b.current) return a.current ? -1 : 1;
    return Date.parse(b.last_seen_at) - Date.parse(a.last_seen_at);
  });
}

/** Mirrors the backend limit for display names. */
export const FULL_NAME_MAX_LENGTH = 200;
