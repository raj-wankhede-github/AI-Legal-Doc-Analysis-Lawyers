/**
 * Local QR code rendering for MFA enrolment. The provisioning URI contains the TOTP secret, so it
 * is encoded in the browser (`qrcode` library) and never sent to any third-party QR service.
 */
import QRCode from 'qrcode';
import { isOtpauthUri, isPngDataUrl } from './accountUtils';

/** PNG data URL of the QR code for `otpauthUri`, or `null` when it cannot be produced. */
export async function otpauthQrDataUrl(otpauthUri: string): Promise<string | null> {
  if (!isOtpauthUri(otpauthUri)) return null;
  try {
    const dataUrl = await QRCode.toDataURL(otpauthUri, {
      errorCorrectionLevel: 'M',
      margin: 2,
      width: 220,
      type: 'image/png',
    });
    return isPngDataUrl(dataUrl) ? dataUrl : null;
  } catch {
    return null;
  }
}
