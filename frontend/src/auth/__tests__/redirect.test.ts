import { describe, expect, it } from 'vitest';
import { normalizeRecoveryCode, RECOVERY_CODE_PATTERN, TOTP_CODE_PATTERN } from '../codes';
import { allChecksPass, checkPassword } from '../passwordPolicy';
import { loginPath, mfaPath, returnPathFor, safeNextPath } from '../redirect';

describe('safeNextPath (open-redirect protection)', () => {
  it.each([
    ['/cases/123', '/cases/123'],
    ['/cases/123/documents?page=2#p3', '/cases/123/documents?page=2#p3'],
    ['/admin/usage?from=2026-01-01', '/admin/usage?from=2026-01-01'],
  ])('accepts in-app path %s', (raw, expected) => {
    expect(safeNextPath(raw)).toBe(expected);
  });

  it.each([
    'https://evil.example/phish',
    '//evil.example/phish',
    '/\\evil.example',
    '\\\\evil.example',
    '/\t/evil.example',
    '/\n/evil.example',
    ['javascript', 'alert(1)'].join(':'), // built at runtime to satisfy no-script-url
    'cases/123',
    '/login',
    '/login/mfa?next=/x',
    '/invite/abc',
    '',
    `/${'a'.repeat(3000)}`,
  ])('rejects %j', (raw) => {
    expect(safeNextPath(raw)).toBe('/');
  });

  it('uses the provided fallback and handles null', () => {
    expect(safeNextPath(null, '/cases')).toBe('/cases');
    expect(safeNextPath(undefined)).toBe('/');
  });

  it('builds login/MFA paths with an encoded next parameter only when useful', () => {
    expect(loginPath('/cases/1?tab=x')).toBe('/login?next=%2Fcases%2F1%3Ftab%3Dx');
    expect(loginPath('/')).toBe('/login');
    expect(loginPath('//evil.example')).toBe('/login');
    expect(mfaPath('/admin/users')).toBe('/login/mfa?next=%2Fadmin%2Fusers');
  });
});

describe('returnPathFor (a return path belongs to the account it was captured for)', () => {
  const A = '11111111-1111-4111-8111-111111111111';
  const B = '44444444-4444-4444-8444-444444444444';

  it('keeps next for the account the tab showed, and when it showed none', () => {
    expect(returnPathFor('/cases/1', A, A)).toBe('/cases/1');
    expect(returnPathFor('/cases/1', B, null)).toBe('/cases/1');
    expect(returnPathFor('/cases/1', undefined, A)).toBe('/cases/1');
  });

  it("sends another account to the dashboard instead of the previous account's page", () => {
    expect(returnPathFor('/cases/1', B, A)).toBe('/');
  });
});

describe('MFA code helpers', () => {
  it('validates TOTP codes', () => {
    expect(TOTP_CODE_PATTERN.test('123456')).toBe(true);
    expect(TOTP_CODE_PATTERN.test('12345')).toBe(false);
    expect(TOTP_CODE_PATTERN.test('12345a')).toBe(false);
  });

  it('normalises recovery codes', () => {
    expect(normalizeRecoveryCode('  AB12-CD34 ')).toBe('ab12-cd34');
    expect(normalizeRecoveryCode('ab12cd34')).toBe('ab12-cd34');
    expect(normalizeRecoveryCode('ab12 cd34')).toBe('ab12-cd34');
    expect(RECOVERY_CODE_PATTERN.test(normalizeRecoveryCode('ab12-cd3'))).toBe(false);
  });
});

describe('password policy hints', () => {
  it('requires 12–128 characters and matching confirmation', () => {
    expect(checkPassword('rövid', 'rövid')).toMatchObject({ minLength: false, match: true });
    expect(checkPassword('hosszú-jelmondat-2026', 'hosszú-jelmondat-2026')).toEqual({
      minLength: true,
      maxLength: true,
      notEmail: true,
      match: true,
    });
    expect(checkPassword('x'.repeat(129), 'x'.repeat(129)).maxLength).toBe(false);
    expect(checkPassword('hosszú-jelmondat-2026', 'mas').match).toBe(false);
  });

  it('counts accented characters as single characters', () => {
    expect(checkPassword('őűáéíóöüőűáé', 'őűáéíóöüőűáé').minLength).toBe(true);
  });

  it('rejects passwords containing the e-mail local part (case-insensitive)', () => {
    const email = 'szabo.peter@kovacs-tarsai.hu';
    expect(checkPassword('Szabo.Peter-2026-tavasz', 'Szabo.Peter-2026-tavasz', email).notEmail).toBe(false);
    expect(allChecksPass(checkPassword('teljesen-mas-jelmondat', 'teljesen-mas-jelmondat', email))).toBe(true);
  });
});
