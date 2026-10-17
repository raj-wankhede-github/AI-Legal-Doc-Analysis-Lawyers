import { describe, expect, it } from 'vitest';
import type { SessionInfo } from '../../../api/types';
import {
  describeUserAgent,
  groupSecret,
  isBase32Secret,
  isOtpauthUri,
  isPngDataUrl,
  recoveryCodesText,
  sanitizeRecoveryCodes,
  sortSessions,
} from '../accountUtils';
import { otpauthQrDataUrl } from '../qr';

const URI = 'otpauth://totp/Verdictum:lawyer%40kovacs-tarsai.hu?secret=JBSWY3DPEHPK3PXPJBSWY3DPEHPK3PXP&issuer=Verdictum';

describe('MFA enrolment helpers', () => {
  it('accepts only TOTP provisioning URIs and base32 secrets', () => {
    expect(isOtpauthUri(URI)).toBe(true);
    expect(isOtpauthUri(['javascript', 'alert(1)'].join(':'))).toBe(false);
    expect(isOtpauthUri('otpauth://hotp/x?secret=A')).toBe(false);
    expect(isOtpauthUri(`${URI}\n`)).toBe(false);
    expect(isOtpauthUri(42)).toBe(false);
    expect(isBase32Secret('JBSWY3DPEHPK3PXPJBSWY3DPEHPK3PXP')).toBe(true);
    expect(isBase32Secret('short')).toBe(false);
    expect(isBase32Secret('jbswy3dpehpk3pxpjbswy3dpehpk3pxp')).toBe(false);
  });

  it('groups the secret for manual entry', () => {
    expect(groupSecret('JBSWY3DPEHPK3PXP')).toBe('JBSW Y3DP EHPK 3PXP');
  });

  it('only renders PNG data URLs', () => {
    expect(isPngDataUrl('data:image/png;base64,iVBORw0KGgo=')).toBe(true);
    expect(isPngDataUrl('data:image/svg+xml;base64,PHN2Zz4=')).toBe(false);
    expect(isPngDataUrl('https://qr.example.com/x.png')).toBe(false);
    expect(isPngDataUrl('data:image/png;base64,"><script>')).toBe(false);
  });

  it('renders the QR code locally as a PNG data URL (no network)', async () => {
    const dataUrl = await otpauthQrDataUrl(URI);
    expect(dataUrl).not.toBeNull();
    expect(isPngDataUrl(dataUrl)).toBe(true);
    await expect(otpauthQrDataUrl('https://evil.example')).resolves.toBeNull();
  });

  it('sanitises recovery codes and builds the download text', () => {
    expect(sanitizeRecoveryCodes(['ab12-cd34', '<img src=x>', 5, 'ef56-gh78'])).toEqual(['ab12-cd34', 'ef56-gh78']);
    expect(sanitizeRecoveryCodes('nope')).toEqual([]);
    expect(recoveryCodesText(['ab12-cd34', 'ef56-gh78'], 'Header', 'Note')).toBe(
      'Header\r\n\r\nab12-cd34\r\nef56-gh78\r\n\r\nNote\r\n',
    );
  });
});

describe('sessions helpers', () => {
  it('describes common user agents', () => {
    expect(
      describeUserAgent(
        'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/141.0 Safari/537.36',
      ),
    ).toEqual({ browser: 'Chrome', os: 'Windows' });
    expect(
      describeUserAgent(
        'Mozilla/5.0 (Macintosh; Intel Mac OS X 14_5) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/18.0 Safari/605.1.15',
      ),
    ).toEqual({ browser: 'Safari', os: 'macOS' });
    expect(
      describeUserAgent('Mozilla/5.0 (Windows NT 10.0) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/141.0 Edg/141.0'),
    ).toEqual({ browser: 'Edge', os: 'Windows' });
    expect(describeUserAgent('Mozilla/5.0 (Android 15; Mobile; rv:131.0) Gecko/131.0 Firefox/131.0')).toEqual({
      browser: 'Firefox',
      os: 'Android',
    });
    expect(describeUserAgent('pytest-verdictum')).toEqual({ browser: null, os: null });
    expect(describeUserAgent(null)).toEqual({ browser: null, os: null });
  });

  it('puts the current session first, then the most recently active', () => {
    const base: SessionInfo = {
      id: 'a',
      created_at: '2026-10-01T00:00:00Z',
      last_seen_at: '2026-10-10T00:00:00Z',
      ip: null,
      user_agent: null,
      current: false,
    };
    const sorted = sortSessions([
      base,
      { ...base, id: 'b', last_seen_at: '2026-10-12T00:00:00Z' },
      { ...base, id: 'c', current: true, last_seen_at: '2026-10-01T00:00:00Z' },
    ]);
    expect(sorted.map((session) => session.id)).toEqual(['c', 'b', 'a']);
  });
});
