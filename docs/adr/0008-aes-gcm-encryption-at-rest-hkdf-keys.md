# ADR 0008: AES-256-GCM ciphertext envelope with HKDF-derived keys and key ids

- **Status:** Accepted
- **Date:** 2026-10-17

## Context

Original case documents are the most sensitive asset Verdictum stores. They live on a file volume, which is
copied into backups, may sit on shared storage, and could be read by anyone with access to the host or a backup
medium. Small secrets also need protection at rest: TOTP seeds (which would let an attacker generate MFA codes)
and MFA recovery codes. The client's operators are a small team, so key management must be simple, but it must
still allow rotation without re-encrypting everything at once.

## Decision

**One master key, purpose-specific derived keys** (`backend/verdictum/config.py`)

- `VERDICTUM_MASTER_KEY` (base64, at least 32 bytes) never encrypts anything directly.
- 32-byte keys are derived with **HKDF-SHA256** (salt `verdictum/hkdf/v1`, info `verdictum:<purpose>`) for the
  purposes `file-encryption`, `mfa-secrets`, `csrf` and `tokens`. A compromise of one derived key does not reveal
  the others or the master key.
- Production refuses to start with the public development key or a key shorter than 32 bytes.

**Self-describing ciphertext envelope** (`backend/verdictum/security/crypto.py`)

```
"VDE1" (4 bytes) | key_id (1 byte) | nonce (12 bytes) | ciphertext || GCM tag (16 bytes)
```

- AES-256-GCM with a random 96-bit nonce per encryption.
- **Additional authenticated data binds each ciphertext to its owner**: `"{firm_id}:{document_id}"` for document
  files, `"mfa:{user_id}"` for TOTP secrets. A blob copied to another document, firm or user fails to decrypt.
- Any tampering, wrong key or AAD mismatch raises `DecryptionError`; garbage is never returned.
- "Envelope" here means this versioned, self-describing format. It is **not** KMS-style envelope encryption with
  per-file data keys wrapped by an external key service.

**Rotation**

- New ciphertexts use the active key id `VERDICTUM_MASTER_KEY_ID` (1–255).
- Retired master keys are listed in `VERDICTUM_PREVIOUS_MASTER_KEYS` as `id:base64key` pairs; decryption picks the
  key by the id in the header, so old blobs stay readable.

**Related protections**

- Recovery codes are stored as HMAC-SHA256 with the `tokens` key (8 characters from a 31-character alphabet,
  about 40 bits, which could be brute-forced from a database dump if hashed without a key). Session and invitation tokens are stored as SHA-256 (256-bit random, so an
  unkeyed hash is sufficient).
- Blob storage (`backend/verdictum/services/storage.py`): random storage keys (never derived from user input),
  paths validated to stay inside the storage root, atomic writes (`os.replace`), per-firm directories.

## Consequences

**Easier**

- Stolen volumes or backups of the blob store are useless without the master key.
- Integrity is guaranteed: a modified or swapped blob is detected on read. The ingestion job then fails the
  document with `file_corrupted`; a download answers a generic `500 internal_error` and logs the integrity
  failure (ids only).
- No external key service is required to run Verdictum; the operator manages one secret.
- Rotation is a configuration change plus a restart of `api` and `worker`; original files and TOTP secrets
  remain readable through the key id in their header.

**Harder**

- **The master key is a single point of failure.** Lost key means lost documents and MFA secrets; it must be
  backed up separately from data backups (`deploy/scripts/backup.sh` deliberately does not include it).
- The key lives in the environment of the API and worker containers; anyone with control of the host can read it.
- There is **no re-encryption command yet**: after rotation, old blobs stay encrypted under the retired key until
  they are deleted, so retired keys must be kept.
- Keys that are only *derived*, not stored in a ciphertext header, follow the active master key: after a
  rotation the CSRF cookies of existing sessions stop validating (write requests answer `403 csrf_failed` until
  the app is reloaded, which re-issues the cookie through `GET /api/auth/me`, or the user signs in again), and
  MFA recovery codes hashed under the old `tokens` key stop matching until the user sets up MFA again (an
  administrator can reset MFA). Rotation should therefore be announced to users.
- **Only original files and MFA secrets are encrypted by the application.** Extracted page text, chunks, analysis
  results and drafts are stored in PostgreSQL in plain form, because search, passage selection and verification
  need them. They are protected by RLS, least-privilege roles, an internal-only database network, and should sit
  on an encrypted volume; database backups should be encrypted (the backup script supports `age`).

## Alternatives considered

- **Volume or disk encryption only** (for example LUKS, cloud disk encryption). Protects against stolen disks but
  not against a copied volume on a running host, a misplaced backup, or blob swapping. Recommended **in addition**,
  not instead.
- **External KMS or Vault with per-file data keys.** Stronger key custody and audit, but another critical service
  to run, or a cloud dependency. A natural evolution for larger deployments.
- **Column encryption in PostgreSQL (`pgcrypto`) for extracted text.** Would break full-text search and passage
  selection, and the database would need the key anyway.
- **AES-CBC with HMAC, or a library format such as Fernet.** GCM gives authenticated encryption with AAD in one
  primitive from the `cryptography` package; Fernet has no AAD and no key ids.

## Revisit when

- A client requires hardware-backed or externally audited key custody: wrap the master key (or per-file data keys)
  with a KMS or HSM.
- Key rotation becomes routine: add a re-encryption job that rewrites blobs and MFA secrets under the active
  key, and check recovery codes against every key in the keyring.
- Regulatory guidance requires application-level encryption of extracted text: evaluate searchable or
  per-field encryption and its impact on search.

## References

- `backend/verdictum/security/crypto.py`, `security/mfa.py`, `backend/verdictum/config.py`,
  `backend/verdictum/services/storage.py`, `deploy/scripts/backup.sh`
- Tests: `backend/tests/test_crypto.py`, `test_storage.py`, `test_config.py`, `test_mfa.py`
- [security.md](../security.md), [operations.md](../operations.md) (key rotation)
