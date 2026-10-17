"""Password hashing and NIST-style password policy."""

from __future__ import annotations

import pytest

from verdictum.errors import AppError
from verdictum.security import passwords


def test_hash_is_argon2id_and_verifies():
    hashed = passwords.hash_password("Egészen-Biztos-Jelmondat-2026")
    assert hashed.startswith("$argon2id$")
    assert passwords.verify_password(hashed, "Egészen-Biztos-Jelmondat-2026")
    assert not passwords.verify_password(hashed, "Egészen-Biztos-Jelmondat-2027")


def test_unicode_normalisation_makes_equivalent_input_verify():
    composed = "Ügyvéd-Jelszó-ő-2026"  # precomposed characters
    decomposed = "Ügyvéd-Jelszó-ő-2026"  # combining marks
    hashed = passwords.hash_password(composed)
    assert passwords.verify_password(hashed, decomposed)


def test_verify_never_raises_on_garbage_hash():
    assert passwords.verify_password("not-a-hash", "whatever") is False
    assert passwords.verify_password("", "whatever") is False


def test_needs_rehash_detects_weak_parameters_and_garbage():
    from argon2 import PasswordHasher

    weak = PasswordHasher(time_cost=1, memory_cost=8, parallelism=1).hash("x" * 12)
    assert passwords.needs_rehash(weak) is True
    assert passwords.needs_rehash(passwords.hash_password("y" * 12 + "Z1")) is False
    assert passwords.needs_rehash("garbage") is True


def test_dummy_verify_runs_without_error():
    passwords.dummy_verify("anything at all")


def test_common_password_list_is_large_and_includes_hungarian_entries():
    blocklist = passwords.common_passwords()
    assert len(blocklist) >= 500
    for entry in ("jelszo123", "123456", "password", "szeretlek", "ferencvaros", "magyarorszag"):
        assert entry in blocklist
    assert not any(e.startswith("#") for e in blocklist)


@pytest.mark.parametrize(
    ("password", "email", "expected"),
    [
        ("short", None, ["password_too_short"]),
        ("a" * 129 + "b", None, ["password_too_long"]),
        ("jelszo123456", None, ["password_too_common"]),
        ("JELSZO123456", None, ["password_too_common"]),
        ("Magyarorszag2024", None, ["password_too_common"]),
        ("aaaaaaaaaaaaaaaa", None, ["password_repetitive"]),
        ("kovacs.anna-titkos-2026", "kovacs.anna@example.hu", ["password_contains_email"]),
        ("Kovacs.Anna", "kovacs.anna@example.hu", ["password_too_short", "password_contains_email"]),
        ("anna@example.hu", "anna@example.hu", ["password_contains_email"]),
        ("Correct-Horse-Battery-42", "anna@example.hu", []),
        ("hosszú magyar jelmondat ékezetekkel", None, []),
    ],
)
def test_policy_violations(password, email, expected):
    assert passwords.password_policy_violations(password, email=email) == expected


def test_short_local_part_is_not_checked_for_containment():
    # "ab" is too short to be meaningfully "contained"; only equality is rejected
    assert passwords.password_policy_violations("Szabadab-Jelszo-77", email="ab@example.hu") == []


def test_policy_allows_no_composition_rules():
    assert passwords.password_policy_violations("all lowercase words here") == []


def test_ensure_password_policy_raises_structured_error():
    with pytest.raises(AppError) as excinfo:
        passwords.ensure_password_policy("jelszo123", email="x@y.hu", field="new_password")
    err = excinfo.value
    assert err.code == "weak_password"
    assert err.status_code == 422
    assert err.details == {"field": "new_password", "reasons": ["password_too_short", "password_too_common"]}
    passwords.ensure_password_policy("Correct-Horse-Battery-42", email="x@y.hu")
