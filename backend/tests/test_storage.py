"""Encrypted local blob storage: round trip, atomicity, and path-traversal resistance."""

from __future__ import annotations

import io
import uuid

import pytest

from verdictum.security.crypto import DecryptionError
from verdictum.services.storage import (
    BlobNotFoundError,
    LocalEncryptedStorage,
    StorageError,
    get_storage,
)


@pytest.fixture
def storage(settings):
    return LocalEncryptedStorage(settings.storage_dir, settings)


def test_put_get_delete_round_trip(storage, settings):
    firm_id, document_id = uuid.uuid4(), uuid.uuid4()
    data = b"%PDF-1.7\n" + "Szerződés tárgya: lakóház építése".encode() * 200
    key = storage.put(firm_id, document_id, data)

    assert len(key) == 32 and all(c in "0123456789abcdef" for c in key)
    assert storage.exists(firm_id, key)
    path = settings.storage_dir.resolve() / str(firm_id) / key[:2] / f"{key}.vde"
    assert path.is_file()
    raw = path.read_bytes()
    assert raw.startswith(b"VDE1")
    assert b"Szerz" not in raw  # encrypted at rest

    assert storage.get(firm_id, document_id, key) == data
    storage.delete(firm_id, key)
    assert not storage.exists(firm_id, key)
    storage.delete(firm_id, key)  # idempotent
    with pytest.raises(BlobNotFoundError):
        storage.get(firm_id, document_id, key)


def test_put_accepts_streams_and_leaves_no_temp_files(storage, settings):
    firm_id, document_id = uuid.uuid4(), uuid.uuid4()
    payload = b"x" * (3 * 1024 * 1024 + 17)
    key = storage.put(firm_id, document_id, io.BytesIO(payload))
    assert storage.get(firm_id, document_id, key) == payload
    leftovers = [p for p in settings.storage_dir.rglob("*") if p.name.startswith(".tmp-")]
    assert leftovers == []


def test_keys_are_unique(storage):
    firm_id, document_id = uuid.uuid4(), uuid.uuid4()
    keys = {storage.put(firm_id, document_id, b"same") for _ in range(5)}
    assert len(keys) == 5


def test_blob_cannot_be_read_as_another_document_or_firm(storage):
    firm_id, document_id = uuid.uuid4(), uuid.uuid4()
    key = storage.put(firm_id, document_id, b"secret")
    with pytest.raises(DecryptionError):
        storage.get(firm_id, uuid.uuid4(), key)
    # another firm's directory does not contain it at all
    with pytest.raises(BlobNotFoundError):
        storage.get(uuid.uuid4(), document_id, key)


@pytest.mark.parametrize(
    "bad_key",
    [
        "../../etc/passwd",
        "..\\..\\windows\\win.ini",
        "/absolute/path",
        "C:\\Windows\\system32",
        "a" * 31,
        "a" * 33,
        "ABCDEF0123456789ABCDEF0123456789",
        "0123456789abcdef0123456789abcde/",
        "",
    ],
)
def test_invalid_storage_keys_are_rejected(storage, bad_key):
    firm_id = uuid.uuid4()
    with pytest.raises(StorageError):
        storage.get(firm_id, uuid.uuid4(), bad_key)
    with pytest.raises(StorageError):
        storage.delete(firm_id, bad_key)


@pytest.mark.parametrize("bad_firm", ["..", "../x", "not-a-uuid", "/tmp"])
def test_invalid_firm_ids_are_rejected(storage, bad_firm):
    with pytest.raises(StorageError):
        storage.get(bad_firm, uuid.uuid4(), "0" * 32)  # type: ignore[arg-type]


def test_size_cap_on_input(settings):
    small = LocalEncryptedStorage(settings.storage_dir, settings, max_bytes=10)
    with pytest.raises(StorageError):
        small.put(uuid.uuid4(), uuid.uuid4(), b"x" * 11)
    with pytest.raises(StorageError):
        small.put(uuid.uuid4(), uuid.uuid4(), io.BytesIO(b"x" * 11))


def test_get_storage_factory_uses_settings(settings):
    backend = get_storage(settings)
    assert isinstance(backend, LocalEncryptedStorage)
    assert backend.root == settings.storage_dir.resolve()
