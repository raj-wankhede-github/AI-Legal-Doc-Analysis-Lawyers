"""Authenticated encryption at rest (AES-256-GCM).

Blob format (spec §4)::

    b"VDE1" | key_id (1 byte) | nonce (12 bytes) | ciphertext || tag (16 bytes)

* Document files: key = HKDF(master, "file-encryption"), AAD = ``f"{firm_id}:{document_id}"`` — a blob copied
  to another document/firm fails authentication.
* Small secrets (MFA TOTP secrets, …): :func:`encrypt_small` with a purpose-specific key and optional AAD
  (callers bind the ciphertext to the owning row, e.g. the user id).
* ``key_id`` selects the master key generation, enabling rotation (see ``verdictum.config``).

Any tampering, wrong key or AAD mismatch raises :class:`DecryptionError` (never returns garbage).
"""

from __future__ import annotations

import os
import uuid
from collections.abc import Mapping

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from verdictum.config import Settings, get_settings

MAGIC = b"VDE1"
NONCE_SIZE = 12
TAG_SIZE = 16
HEADER_SIZE = len(MAGIC) + 1 + NONCE_SIZE
FILE_PURPOSE = "file-encryption"


class DecryptionError(Exception):
    """Ciphertext is malformed, was tampered with, or the key/AAD does not match."""


def encrypt(plaintext: bytes, *, key: bytes, key_id: int, aad: bytes = b"") -> bytes:
    if len(key) != 32:
        raise ValueError("AES-256-GCM requires a 32-byte key")
    if not 0 < key_id < 256:
        raise ValueError("key_id must fit in one byte (1..255)")
    nonce = os.urandom(NONCE_SIZE)
    return MAGIC + bytes([key_id]) + nonce + AESGCM(key).encrypt(nonce, plaintext, aad or None)


def decrypt(blob: bytes, *, keys: Mapping[int, bytes], aad: bytes = b"") -> bytes:
    if len(blob) < HEADER_SIZE + TAG_SIZE or blob[: len(MAGIC)] != MAGIC:
        raise DecryptionError("not a Verdictum ciphertext")
    key_id = blob[len(MAGIC)]
    key = keys.get(key_id)
    if key is None:
        raise DecryptionError("unknown key id")
    nonce = blob[len(MAGIC) + 1 : HEADER_SIZE]
    try:
        return AESGCM(key).decrypt(nonce, blob[HEADER_SIZE:], aad or None)
    except InvalidTag as exc:
        raise DecryptionError("authentication failed") from exc


def document_aad(firm_id: uuid.UUID | str, document_id: uuid.UUID | str) -> bytes:
    return f"{uuid.UUID(str(firm_id))}:{uuid.UUID(str(document_id))}".encode()


def encrypt_document(
    plaintext: bytes,
    *,
    firm_id: uuid.UUID | str,
    document_id: uuid.UUID | str,
    settings: Settings | None = None,
) -> bytes:
    s = settings or get_settings()
    return encrypt(
        plaintext,
        key=s.derived_key(FILE_PURPOSE),
        key_id=s.master_key_id,
        aad=document_aad(firm_id, document_id),
    )


def decrypt_document(
    blob: bytes, *, firm_id: uuid.UUID | str, document_id: uuid.UUID | str, settings: Settings | None = None
) -> bytes:
    s = settings or get_settings()
    return decrypt(blob, keys=s.derived_keys(FILE_PURPOSE), aad=document_aad(firm_id, document_id))


def encrypt_small(
    purpose: str, plaintext: bytes, *, aad: bytes = b"", settings: Settings | None = None
) -> bytes:
    """Encrypt a small secret with the HKDF key for ``purpose`` (e.g. ``"mfa-secrets"``)."""
    s = settings or get_settings()
    return encrypt(plaintext, key=s.derived_key(purpose), key_id=s.master_key_id, aad=aad)


def decrypt_small(purpose: str, blob: bytes, *, aad: bytes = b"", settings: Settings | None = None) -> bytes:
    s = settings or get_settings()
    return decrypt(blob, keys=s.derived_keys(purpose), aad=aad)
