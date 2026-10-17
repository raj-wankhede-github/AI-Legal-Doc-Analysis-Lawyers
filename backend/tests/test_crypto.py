"""AES-256-GCM encryption at rest: format, integrity, AAD binding, key separation and rotation."""

from __future__ import annotations

import base64
import os
import uuid

import pytest

from verdictum.security import crypto
from verdictum.security.crypto import DecryptionError


@pytest.fixture
def ids():
    return uuid.uuid4(), uuid.uuid4()


def test_document_round_trip_and_blob_format(settings, ids):
    firm_id, document_id = ids
    plaintext = b"%PDF-1.7 titkos szerzodes tartalma" * 100
    blob = crypto.encrypt_document(plaintext, firm_id=firm_id, document_id=document_id, settings=settings)
    assert blob[:4] == b"VDE1"
    assert blob[4] == settings.master_key_id
    assert len(blob) == 4 + 1 + 12 + len(plaintext) + 16
    assert plaintext not in blob
    assert (
        crypto.decrypt_document(blob, firm_id=firm_id, document_id=document_id, settings=settings)
        == plaintext
    )


def test_nonce_is_random_per_encryption(settings, ids):
    firm_id, document_id = ids
    a = crypto.encrypt_document(b"same", firm_id=firm_id, document_id=document_id, settings=settings)
    b = crypto.encrypt_document(b"same", firm_id=firm_id, document_id=document_id, settings=settings)
    assert a != b
    assert a[5:17] != b[5:17]


@pytest.mark.parametrize("position", [0, 4, 6, 20, -1])
def test_tampering_is_detected(settings, ids, position):
    firm_id, document_id = ids
    blob = bytearray(
        crypto.encrypt_document(b"payload" * 10, firm_id=firm_id, document_id=document_id, settings=settings)
    )
    blob[position] ^= 0x01
    with pytest.raises(DecryptionError):
        crypto.decrypt_document(bytes(blob), firm_id=firm_id, document_id=document_id, settings=settings)


def test_truncated_or_foreign_data_is_rejected(settings, ids):
    firm_id, document_id = ids
    blob = crypto.encrypt_document(b"payload", firm_id=firm_id, document_id=document_id, settings=settings)
    for bad in (b"", b"VDE1", blob[:20], b"%PDF-1.7 plain file" * 3):
        with pytest.raises(DecryptionError):
            crypto.decrypt_document(bad, firm_id=firm_id, document_id=document_id, settings=settings)


def test_aad_binds_blob_to_firm_and_document(settings, ids):
    firm_id, document_id = ids
    blob = crypto.encrypt_document(b"payload", firm_id=firm_id, document_id=document_id, settings=settings)
    with pytest.raises(DecryptionError):
        crypto.decrypt_document(blob, firm_id=uuid.uuid4(), document_id=document_id, settings=settings)
    with pytest.raises(DecryptionError):
        crypto.decrypt_document(blob, firm_id=firm_id, document_id=uuid.uuid4(), settings=settings)


def test_wrong_master_key_fails(settings, make_settings, ids):
    firm_id, document_id = ids
    blob = crypto.encrypt_document(b"payload", firm_id=firm_id, document_id=document_id, settings=settings)
    other = make_settings(master_key=base64.b64encode(os.urandom(32)).decode())
    with pytest.raises(DecryptionError):
        crypto.decrypt_document(blob, firm_id=firm_id, document_id=document_id, settings=other)


def test_unknown_key_id_fails(settings, ids):
    firm_id, document_id = ids
    blob = bytearray(
        crypto.encrypt_document(b"payload", firm_id=firm_id, document_id=document_id, settings=settings)
    )
    blob[4] = 77
    with pytest.raises(DecryptionError, match="unknown key id"):
        crypto.decrypt_document(bytes(blob), firm_id=firm_id, document_id=document_id, settings=settings)


def test_key_rotation_keeps_old_blobs_readable(make_settings, ids):
    firm_id, document_id = ids
    old_key = base64.b64encode(os.urandom(32)).decode()
    new_key = base64.b64encode(os.urandom(32)).decode()
    old_settings = make_settings(master_key=old_key, master_key_id=1)
    blob = crypto.encrypt_document(
        b"archived", firm_id=firm_id, document_id=document_id, settings=old_settings
    )

    rotated = make_settings(master_key=new_key, master_key_id=2, previous_master_keys=f"1:{old_key}")
    assert (
        crypto.decrypt_document(blob, firm_id=firm_id, document_id=document_id, settings=rotated)
        == b"archived"
    )
    fresh = crypto.encrypt_document(b"new", firm_id=firm_id, document_id=document_id, settings=rotated)
    assert fresh[4] == 2
    # without the retired key the old blob is unreadable
    with pytest.raises(DecryptionError):
        crypto.decrypt_document(
            blob,
            firm_id=firm_id,
            document_id=document_id,
            settings=make_settings(master_key=new_key, master_key_id=2),
        )


def test_small_secret_purpose_and_aad_separation(settings):
    blob = crypto.encrypt_small("mfa-secrets", b"JBSWY3DPEHPK3PXP", aad=b"mfa:user-1", settings=settings)
    assert (
        crypto.decrypt_small("mfa-secrets", blob, aad=b"mfa:user-1", settings=settings) == b"JBSWY3DPEHPK3PXP"
    )
    with pytest.raises(DecryptionError):
        crypto.decrypt_small("mfa-secrets", blob, aad=b"mfa:user-2", settings=settings)
    with pytest.raises(DecryptionError):
        crypto.decrypt_small("tokens", blob, aad=b"mfa:user-1", settings=settings)


def test_small_secret_uses_global_settings_by_default(settings):
    blob = crypto.encrypt_small("mfa-secrets", b"x")
    assert crypto.decrypt_small("mfa-secrets", blob, settings=settings) == b"x"


def test_encrypt_rejects_bad_keys():
    with pytest.raises(ValueError):
        crypto.encrypt(b"x", key=b"short", key_id=1)
    with pytest.raises(ValueError):
        crypto.encrypt(b"x", key=b"k" * 32, key_id=0)
    with pytest.raises(ValueError):
        crypto.encrypt(b"x", key=b"k" * 32, key_id=256)
