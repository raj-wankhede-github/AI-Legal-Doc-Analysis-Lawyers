"""TOTP multi-factor authentication and single-use recovery codes.

* TOTP: RFC 6238, 30 s steps, 6 digits, ±1 step tolerance. Secrets are AES-GCM encrypted (purpose
  ``mfa-secrets``) and bound to the user id via AAD. Replay protection: a code is accepted only if its time
  step is greater than ``User.mfa_last_step``.
* Recovery codes: 10 codes ``xxxx-xxxx`` from an unambiguous alphabet, shown once. They are stored as keyed
  SHA-256 (HMAC with the HKDF ``tokens`` key) so a database dump alone does not allow offline guessing.
"""

from __future__ import annotations

import hashlib
import hmac
import re
import secrets
import uuid
from datetime import datetime

import pyotp

from verdictum.config import Settings
from verdictum.security.crypto import decrypt_small, encrypt_small

ISSUER = "Verdictum"
MFA_PURPOSE = "mfa-secrets"
TOTP_INTERVAL = 30
TOTP_DIGITS = 6
VALID_WINDOW = 1
RECOVERY_CODE_COUNT = 10
RECOVERY_ALPHABET = "abcdefghjkmnpqrstuvwxyz23456789"
_TOTP_RE = re.compile(r"^\d{6}$")
_RECOVERY_RE = re.compile(rf"^[{RECOVERY_ALPHABET}]{{8}}$")


def generate_secret() -> str:
    return pyotp.random_base32()


def provisioning_uri(secret: str, email: str) -> str:
    return pyotp.TOTP(secret, digits=TOTP_DIGITS, interval=TOTP_INTERVAL).provisioning_uri(
        name=email, issuer_name=ISSUER
    )


def _secret_aad(user_id: uuid.UUID) -> bytes:
    return f"mfa:{user_id}".encode()


def encrypt_secret(secret: str, *, user_id: uuid.UUID, settings: Settings) -> bytes:
    return encrypt_small(MFA_PURPOSE, secret.encode("ascii"), aad=_secret_aad(user_id), settings=settings)


def decrypt_secret(blob: bytes, *, user_id: uuid.UUID, settings: Settings) -> str:
    return decrypt_small(MFA_PURPOSE, blob, aad=_secret_aad(user_id), settings=settings).decode("ascii")


def time_step(now: datetime) -> int:
    return int(now.timestamp()) // TOTP_INTERVAL


def normalize_totp(code: str) -> str:
    return re.sub(r"[\s-]", "", code or "")


def looks_like_totp(code: str) -> bool:
    return bool(_TOTP_RE.fullmatch(normalize_totp(code)))


def verify_totp(secret: str, code: str, *, now: datetime, last_step: int | None) -> int | None:
    """Return the matched time step if ``code`` is valid and not replayed, else ``None``."""
    candidate = normalize_totp(code)
    if not _TOTP_RE.fullmatch(candidate):
        return None
    totp = pyotp.TOTP(secret, digits=TOTP_DIGITS, interval=TOTP_INTERVAL)
    current = time_step(now)
    matched: int | None = None
    for step in range(current - VALID_WINDOW, current + VALID_WINDOW + 1):
        # Compare every candidate (no early exit) to keep timing independent of which step matched.
        if hmac.compare_digest(totp.generate_otp(step), candidate):
            matched = step
    if matched is None:
        return None
    if last_step is not None and matched <= last_step:
        return None
    return matched


# --------------------------------------------------------------------------- recovery codes
def generate_recovery_codes(count: int = RECOVERY_CODE_COUNT) -> list[str]:
    codes: set[str] = set()
    while len(codes) < count:
        raw = "".join(secrets.choice(RECOVERY_ALPHABET) for _ in range(8))
        codes.add(f"{raw[:4]}-{raw[4:]}")
    return sorted(codes)


def normalize_recovery_code(code: str) -> str | None:
    raw = re.sub(r"[\s-]", "", (code or "").lower())
    if not _RECOVERY_RE.fullmatch(raw):
        return None
    return f"{raw[:4]}-{raw[4:]}"


def looks_like_recovery_code(code: str) -> bool:
    return normalize_recovery_code(code) is not None


def hash_recovery_code(code: str, settings: Settings) -> str:
    normalized = normalize_recovery_code(code)
    if normalized is None:
        raise ValueError("not a recovery code")
    return hmac.new(settings.derived_key("tokens"), normalized.encode("ascii"), hashlib.sha256).hexdigest()


def consume_recovery_code(hashes: list[str] | None, code: str, settings: Settings) -> list[str] | None:
    """If ``code`` matches one of ``hashes`` return the remaining hashes (code removed), else ``None``."""
    if not hashes or normalize_recovery_code(code) is None:
        return None
    digest = hash_recovery_code(code, settings)
    match: str | None = None
    for stored in hashes:
        if hmac.compare_digest(stored, digest):
            match = stored
    if match is None:
        return None
    return [h for h in hashes if h != match]
