"""Encrypted blob storage for original documents.

Layout: ``<storage_dir>/<firm_id>/<key[:2]>/<key>.vde`` where ``key`` is a random UUID (hex) generated here —
never derived from user input. Every path component is validated and the final path is checked to stay inside
the storage root, so neither keys nor ids can be abused for path traversal. Blobs are AES-256-GCM encrypted
with ``AAD = firm_id:document_id`` (see :mod:`verdictum.security.crypto`), so a blob moved to another document
or firm fails to decrypt. Writes are atomic (temp file + ``os.replace``).
"""

from __future__ import annotations

import contextlib
import os
import re
import tempfile
import uuid
from pathlib import Path
from typing import BinaryIO, Protocol

from verdictum.config import Settings, get_settings
from verdictum.security.crypto import decrypt_document, encrypt_document

_KEY_RE = re.compile(r"^[0-9a-f]{32}$")
_READ_CHUNK = 1024 * 1024


class StorageError(Exception):
    """Invalid key, missing blob or I/O failure."""


class BlobNotFoundError(StorageError):
    pass


class StorageBackend(Protocol):
    def put(self, firm_id: uuid.UUID, document_id: uuid.UUID, data: bytes | BinaryIO) -> str:
        """Encrypt and store ``data``; returns the new storage key."""
        ...

    def get(self, firm_id: uuid.UUID, document_id: uuid.UUID, storage_key: str) -> bytes:
        """Return the decrypted bytes (raises ``DecryptionError`` on tampering, ``BlobNotFoundError``)."""
        ...

    def delete(self, firm_id: uuid.UUID, storage_key: str) -> None:
        """Delete a blob (idempotent)."""
        ...


def validate_storage_key(storage_key: str) -> str:
    if not isinstance(storage_key, str) or not _KEY_RE.fullmatch(storage_key):
        raise StorageError("invalid storage key")
    return storage_key


def _canonical_uuid(value: uuid.UUID | str) -> str:
    try:
        return str(uuid.UUID(str(value)))
    except (ValueError, AttributeError, TypeError) as exc:
        raise StorageError("invalid id") from exc


class LocalEncryptedStorage:
    """Filesystem implementation of :class:`StorageBackend`."""

    def __init__(self, root: Path, settings: Settings, *, max_bytes: int | None = None) -> None:
        self.root = Path(root).expanduser().resolve()
        self.settings = settings
        # Safety cap for stream input (the upload endpoint enforces the user-facing limit first).
        self.max_bytes = max_bytes if max_bytes is not None else settings.max_upload_bytes * 2
        self.root.mkdir(parents=True, exist_ok=True)

    def _path(self, firm_id: uuid.UUID | str, storage_key: str) -> Path:
        key = validate_storage_key(storage_key)
        path = (self.root / _canonical_uuid(firm_id) / key[:2] / f"{key}.vde").resolve()
        if not path.is_relative_to(self.root):
            raise StorageError("path escapes storage root")
        return path

    def _read_input(self, data: bytes | BinaryIO) -> bytes:
        if isinstance(data, bytes | bytearray | memoryview):
            raw = bytes(data)
            if len(raw) > self.max_bytes:
                raise StorageError("blob too large")
            return raw
        chunks: list[bytes] = []
        total = 0
        while True:
            chunk = data.read(_READ_CHUNK)
            if not chunk:
                break
            total += len(chunk)
            if total > self.max_bytes:
                raise StorageError("blob too large")
            chunks.append(chunk)
        return b"".join(chunks)

    def put(self, firm_id: uuid.UUID, document_id: uuid.UUID, data: bytes | BinaryIO) -> str:
        storage_key = uuid.uuid4().hex
        path = self._path(firm_id, storage_key)
        blob = encrypt_document(
            self._read_input(data), firm_id=firm_id, document_id=document_id, settings=self.settings
        )
        path.parent.mkdir(parents=True, exist_ok=True)
        fd, tmp_name = tempfile.mkstemp(dir=path.parent, prefix=".tmp-", suffix=".part")
        try:
            with os.fdopen(fd, "wb") as handle:
                handle.write(blob)
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(tmp_name, path)
        except BaseException:
            with contextlib.suppress(OSError):
                os.unlink(tmp_name)
            raise
        return storage_key

    def get(self, firm_id: uuid.UUID, document_id: uuid.UUID, storage_key: str) -> bytes:
        path = self._path(firm_id, storage_key)
        try:
            blob = path.read_bytes()
        except FileNotFoundError as exc:
            raise BlobNotFoundError("blob not found") from exc
        return decrypt_document(blob, firm_id=firm_id, document_id=document_id, settings=self.settings)

    def delete(self, firm_id: uuid.UUID, storage_key: str) -> None:
        path = self._path(firm_id, storage_key)
        with contextlib.suppress(FileNotFoundError):
            path.unlink()

    def exists(self, firm_id: uuid.UUID, storage_key: str) -> bool:
        return self._path(firm_id, storage_key).is_file()


def get_storage(settings: Settings | None = None) -> StorageBackend:
    """The configured storage backend (local encrypted filesystem)."""
    s = settings or get_settings()
    return LocalEncryptedStorage(s.storage_dir, s)
