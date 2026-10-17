"""Password hashing (Argon2id) and the NIST SP 800-63B password policy.

* Hashing: ``argon2-cffi`` ``PasswordHasher()`` defaults (Argon2id). Passwords are NFKC-normalised first so
  the same visible password always hashes the same way (e.g. Hungarian ``ő`` typed via different input
  methods).
* Policy: 12–128 characters, not equal to / containing the e-mail local part, not on the bundled blocklist,
  not a single repeated character. No composition rules (per NIST).
* Timing: :func:`dummy_verify` runs a full verification against a throw-away hash so that unknown e-mails take
  as long as wrong passwords.
"""

from __future__ import annotations

import unicodedata
from functools import lru_cache
from importlib import resources

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError, VerifyMismatchError

from verdictum.errors import AppError

MIN_LENGTH = 12
MAX_LENGTH = 128
_MIN_LOCAL_PART_FOR_CONTAINS = 4

_hasher = PasswordHasher()


def normalize_password(password: str) -> str:
    return unicodedata.normalize("NFKC", password)


def hash_password(password: str) -> str:
    return _hasher.hash(normalize_password(password))


def verify_password(password_hash: str, password: str) -> bool:
    """Constant-time verification; never raises for malformed hashes (returns ``False``)."""
    try:
        return _hasher.verify(password_hash, normalize_password(password))
    except (VerifyMismatchError, VerificationError, InvalidHashError):
        return False


def needs_rehash(password_hash: str) -> bool:
    try:
        return _hasher.check_needs_rehash(password_hash)
    except (InvalidHashError, ValueError):
        return True


@lru_cache(maxsize=1)
def _dummy_hash() -> str:
    return _hasher.hash("verdictum-dummy-password-for-timing-equalisation")


def dummy_verify(password: str) -> None:
    """Spend the same time as a real verification (used when the account does not exist)."""
    verify_password(_dummy_hash(), password)


@lru_cache(maxsize=1)
def common_passwords() -> frozenset[str]:
    text = resources.files("verdictum.security").joinpath("common_passwords.txt").read_text(encoding="utf-8")
    entries = (normalize_password(line.strip()).casefold() for line in text.splitlines())
    return frozenset(e for e in entries if e and not e.startswith("#"))


def password_policy_violations(password: str, *, email: str | None = None) -> list[str]:
    """Return policy violation codes (empty list = acceptable).

    Codes: ``password_too_short``, ``password_too_long``, ``password_contains_email``,
    ``password_too_common``, ``password_repetitive``.
    """
    normalized = normalize_password(password)
    folded = normalized.casefold()
    violations: list[str] = []
    if len(normalized) < MIN_LENGTH:
        violations.append("password_too_short")
    if len(normalized) > MAX_LENGTH:
        violations.append("password_too_long")
    if email:
        local = normalize_password(email.split("@", 1)[0]).casefold()
        contains_local = bool(local) and (
            folded == local or (len(local) >= _MIN_LOCAL_PART_FOR_CONTAINS and local in folded)
        )
        if contains_local or folded == normalize_password(email).casefold():
            violations.append("password_contains_email")
    if folded in common_passwords() or folded.strip() in common_passwords():
        violations.append("password_too_common")
    if normalized and len(set(normalized)) == 1:
        violations.append("password_repetitive")
    return violations


def ensure_password_policy(password: str, *, email: str | None = None, field: str = "password") -> None:
    """Raise ``AppError(weak_password, 422)`` with ``details={"field", "reasons"}`` when the policy fails."""
    violations = password_policy_violations(password, email=email)
    if violations:
        raise AppError(
            "weak_password",
            422,
            "The password does not meet the password policy",
            {"field": field, "reasons": violations},
        )
