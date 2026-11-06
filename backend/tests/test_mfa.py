"""TOTP MFA: enrolment, verification, recovery codes, replay protection and enforcement gating."""

from __future__ import annotations

import re
from datetime import timedelta
from urllib.parse import parse_qs, urlparse

import pyotp
import pytest
from sqlalchemy import select

from tests.factories import (
    DEFAULT_PASSWORD,
    enable_mfa,
    login,
    login_with_mfa,
    make_firm,
    make_user,
    totp_code,
)
from verdictum.models import AuditEvent, AuthSession, User
from verdictum.security import mfa


# --------------------------------------------------------------------------- unit level
def test_verify_totp_window_and_replay(frozen_time):
    secret = mfa.generate_secret()
    now = frozen_time.now
    totp = pyotp.TOTP(secret)
    step = mfa.time_step(now)

    assert mfa.verify_totp(secret, totp.at(now), now=now, last_step=None) == step
    assert mfa.verify_totp(secret, totp.at(now.timestamp() - 30), now=now, last_step=None) == step - 1
    assert mfa.verify_totp(secret, totp.at(now.timestamp() + 30), now=now, last_step=None) == step + 1
    assert mfa.verify_totp(secret, totp.at(now.timestamp() - 90), now=now, last_step=None) is None
    # replay of the same or an older step is refused
    assert mfa.verify_totp(secret, totp.at(now), now=now, last_step=step) is None
    assert mfa.verify_totp(secret, totp.at(now.timestamp() - 30), now=now, last_step=step - 1) is None
    # malformed input
    for bad in ("", "12345", "1234567", "abcdef", "12 34 5x"):
        assert mfa.verify_totp(secret, bad, now=now, last_step=None) is None
    assert (
        mfa.verify_totp(secret, " " + totp.at(now)[:3] + " " + totp.at(now)[3:], now=now, last_step=None)
        == step
    )


def test_recovery_codes_format_hashing_and_single_use(settings):
    codes = mfa.generate_recovery_codes()
    assert len(codes) == 10 and len(set(codes)) == 10
    assert all(re.fullmatch(r"[a-z2-9]{4}-[a-z2-9]{4}", c) for c in codes)
    hashes = [mfa.hash_recovery_code(c, settings) for c in codes]
    assert all(len(h) == 64 for h in hashes)
    assert codes[0] not in "".join(hashes)

    remaining = mfa.consume_recovery_code(hashes, codes[3].upper().replace("-", " "), settings)
    assert remaining is not None and len(remaining) == 9
    assert mfa.consume_recovery_code(remaining, codes[3], settings) is None
    assert mfa.consume_recovery_code(hashes, "zzzz-zzzz", settings) is None
    assert mfa.consume_recovery_code(hashes, "not a code", settings) is None
    assert mfa.consume_recovery_code(None, codes[0], settings) is None


def test_secret_encryption_is_bound_to_user(settings):
    import uuid

    from verdictum.security.crypto import DecryptionError

    user_id = uuid.uuid4()
    blob = mfa.encrypt_secret("JBSWY3DPEHPK3PXP", user_id=user_id, settings=settings)
    assert mfa.decrypt_secret(blob, user_id=user_id, settings=settings) == "JBSWY3DPEHPK3PXP"
    with pytest.raises(DecryptionError):
        mfa.decrypt_secret(blob, user_id=uuid.uuid4(), settings=settings)


# --------------------------------------------------------------------------- enrolment via API
def test_setup_and_enable_flow(make_client, db, settings, frozen_time):
    firm = make_firm(db)
    user = make_user(db, firm, email="anna@kovacs.hu")
    browser, other_device = make_client(), make_client()
    login(browser, user)
    login(other_device, user)

    setup = browser.post("/api/auth/mfa/setup")
    assert setup.status_code == 200
    secret = setup.json()["secret"]
    uri = urlparse(setup.json()["otpauth_uri"])
    assert uri.scheme == "otpauth" and "anna%40kovacs.hu" in uri.path
    assert parse_qs(uri.query)["issuer"] == ["Verdictum"]
    db.expire_all()
    stored = db.get(User, user.id)
    assert stored.mfa_pending_secret_enc is not None
    assert secret.encode() not in stored.mfa_pending_secret_enc
    assert stored.mfa_enabled is False

    wrong = browser.post("/api/auth/mfa/enable", json={"code": "000000"})
    assert wrong.status_code == 400
    assert wrong.json()["error"]["code"] == "invalid_mfa_code"

    old_token = browser.session_token
    enabled = browser.post("/api/auth/mfa/enable", json={"code": totp_code(secret)})
    assert enabled.status_code == 200, enabled.text
    codes = enabled.json()["recovery_codes"]
    assert len(codes) == 10
    assert browser.session_token != old_token  # rotated
    assert browser.get("/api/auth/me").json()["mfa_enabled"] is True
    assert other_device.get("/api/auth/me").status_code == 401  # other sessions revoked

    db.expire_all()
    stored = db.get(User, user.id)
    assert stored.mfa_enabled and stored.mfa_pending_secret_enc is None
    assert stored.mfa_secret_enc is not None and len(stored.mfa_recovery_hashes) == 10
    actions = {e.action for e in db.scalars(select(AuditEvent))}
    assert {"auth.mfa.enabled", "auth.mfa.failure"} <= actions

    assert browser.post("/api/auth/mfa/setup").json()["error"]["code"] == "mfa_already_enabled"


def test_enable_without_setup_is_rejected(client, db):
    firm = make_firm(db)
    user = make_user(db, firm)
    login(client, user)
    response = client.post("/api/auth/mfa/enable", json={"code": "123456"})
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "mfa_setup_required"


# --------------------------------------------------------------------------- login with MFA
def test_login_with_mfa_requires_second_factor_and_restricts_pending_session(
    client, db, settings, frozen_time
):
    firm = make_firm(db)
    user = make_user(db, firm)
    enrollment = enable_mfa(db, user, settings)

    body = login(client, user)
    assert body == {"mfa_required": True, "user": None}
    pending_token = client.session_token

    me = client.get("/api/auth/me")
    assert me.status_code == 200
    assert me.json()["mfa_verified"] is False
    for method, path, payload in [
        ("get", "/api/users/directory", None),
        ("get", "/api/auth/sessions", None),
        ("patch", "/api/auth/me", {"locale": "en"}),
        ("post", "/api/auth/password", {"current_password": DEFAULT_PASSWORD, "new_password": "x" * 20}),
        ("post", "/api/auth/mfa/setup", None),
    ]:
        response = getattr(client, method)(path, **({"json": payload} if payload is not None else {}))
        assert response.status_code == 403, path
        assert response.json()["error"]["code"] == "mfa_required"

    verified = client.post("/api/auth/mfa/verify", json={"code": totp_code(enrollment.secret)})
    assert verified.status_code == 200
    assert verified.json()["user"]["mfa_verified"] is True
    assert client.session_token != pending_token
    assert client.get("/api/users/directory").status_code == 200

    # the pre-MFA token is dead
    db.expire_all()
    old = db.scalars(select(AuthSession).where(AuthSession.revoked_at.is_not(None))).all()
    assert len(old) == 1

    again = client.post("/api/auth/mfa/verify", json={"code": totp_code(enrollment.secret)})
    assert again.status_code == 409
    assert again.json()["error"]["code"] == "mfa_not_pending"


def test_password_step_of_an_mfa_user_is_not_recorded_as_a_sign_in(client, db, settings, frozen_time):
    """A correct password without the second factor leaves "last sign-in" alone and is audited apart."""
    firm = make_firm(db)
    user = make_user(db, firm)
    enrollment = enable_mfa(db, user, settings)

    def login_events() -> list[tuple[str, dict[str, object] | None]]:
        db.expire_all()
        rows = db.scalars(
            select(AuditEvent)
            .where(AuditEvent.actor_user_id == user.id, AuditEvent.action.like("auth.login.%"))
            .order_by(AuditEvent.created_at)
        )
        return [(row.action, row.details) for row in rows]

    assert login(client, user) == {"mfa_required": True, "user": None}
    assert db.get(User, user.id).last_login_at is None
    assert login_events() == [("auth.login.mfa_pending", {"mfa_pending": True})]
    assert client.get("/api/users/directory").status_code == 403

    frozen_time.advance(minutes=1)
    verified = client.post("/api/auth/mfa/verify", json={"code": totp_code(enrollment.secret)})
    assert verified.status_code == 200, verified.text
    db.expire_all()
    assert db.get(User, user.id).last_login_at == frozen_time.now
    assert login_events() == [
        ("auth.login.mfa_pending", {"mfa_pending": True}),
        ("auth.login.success", {"mfa_pending": False, "mfa_method": "totp"}),
    ]

    # A later password-only attempt keeps the completed sign-in as the last one.
    assert client.post("/api/auth/logout").status_code == 204
    frozen_time.advance(minutes=5)
    assert login(client, user)["mfa_required"] is True
    db.expire_all()
    assert db.get(User, user.id).last_login_at == frozen_time.now - timedelta(minutes=5)
    assert [action for action, _ in login_events()][-1] == "auth.login.mfa_pending"


def test_login_without_mfa_is_a_sign_in_at_once(client, db, frozen_time):
    firm = make_firm(db)
    user = make_user(db, firm)
    assert login(client, user)["mfa_required"] is False
    db.expire_all()
    assert db.get(User, user.id).last_login_at == frozen_time.now
    events = db.scalars(select(AuditEvent).where(AuditEvent.action.like("auth.login.%"))).all()
    assert [(event.action, event.details) for event in events] == [
        ("auth.login.success", {"mfa_pending": False})
    ]


def test_totp_code_cannot_be_replayed(make_client, db, settings, frozen_time):
    firm = make_firm(db)
    user = make_user(db, firm)
    enrollment = enable_mfa(db, user, settings)
    first, second = make_client(), make_client()
    code = totp_code(enrollment.secret)

    login(first, user)
    assert first.post("/api/auth/mfa/verify", json={"code": code}).status_code == 200

    login(second, user)
    replay = second.post("/api/auth/mfa/verify", json={"code": code})
    assert replay.status_code == 400
    assert replay.json()["error"]["code"] == "invalid_mfa_code"

    frozen_time.advance(seconds=30)
    assert second.post("/api/auth/mfa/verify", json={"code": totp_code(enrollment.secret)}).status_code == 200


def test_recovery_code_is_single_use(make_client, db, settings):
    firm = make_firm(db)
    user = make_user(db, firm)
    enrollment = enable_mfa(db, user, settings)
    code = enrollment.recovery_codes[0]

    a = make_client()
    login(a, user)
    ok = a.post("/api/auth/mfa/verify", json={"code": code})
    assert ok.status_code == 200
    db.expire_all()
    assert len(db.get(User, user.id).mfa_recovery_hashes) == 9
    event = db.scalars(select(AuditEvent).where(AuditEvent.action == "auth.mfa.verified")).one()
    assert event.details == {"method": "recovery_code", "recovery_codes_remaining": 9}

    b = make_client()
    login(b, user)
    reuse = b.post("/api/auth/mfa/verify", json={"code": code})
    assert reuse.status_code == 400
    assert b.post("/api/auth/mfa/verify", json={"code": enrollment.recovery_codes[1]}).status_code == 200


def test_mfa_verify_is_rate_limited_per_session(client, db, settings):
    firm = make_firm(db)
    user = make_user(db, firm)
    enable_mfa(db, user, settings)
    login(client, user)
    for _ in range(10):
        assert client.post("/api/auth/mfa/verify", json={"code": "000000"}).status_code == 400
    blocked = client.post("/api/auth/mfa/verify", json={"code": "000000"})
    assert blocked.status_code == 429
    assert blocked.json()["error"]["code"] == "too_many_attempts"
    assert "Retry-After" in blocked.headers
    db.expire_all()
    failures = db.scalars(select(AuditEvent).where(AuditEvent.action == "auth.mfa.failure")).all()
    assert len(failures) == 10


def test_mfa_attempt_budget_is_per_user_across_new_logins(make_client, db, settings):
    firm = make_firm(db)
    user = make_user(db, firm)
    enable_mfa(db, user, settings)
    attempts = 0
    blocked = None
    for _ in range(3):  # each fresh login gets a new session, but the per-user budget (20) persists
        c = make_client()
        login(c, user)
        for _ in range(10):
            response = c.post("/api/auth/mfa/verify", json={"code": "000000"})
            if response.status_code == 429:
                blocked = response
                break
            attempts += 1
        if blocked is not None:
            break
    assert blocked is not None
    assert attempts == 20


def test_signed_in_mfa_limits_do_not_claim_a_locked_account(make_client, db, settings):
    """Setup, enable and disable count requests and lock nothing: ``rate_limited``, whose text says just that,
    not the sign-in path's ``too_many_attempts`` ("the account has been temporarily locked")."""
    firm = make_firm(db)
    enrolling = make_client()
    login(enrolling, make_user(db, firm))
    for _ in range(10):
        assert enrolling.post("/api/auth/mfa/setup").status_code == 200
    setup = enrolling.post("/api/auth/mfa/setup")
    assert (setup.status_code, setup.json()["error"]["code"]) == (429, "rate_limited")
    for _ in range(20):
        assert enrolling.post("/api/auth/mfa/enable", json={"code": "000000"}).status_code == 400
    enable = enrolling.post("/api/auth/mfa/enable", json={"code": "000000"})
    assert (enable.status_code, enable.json()["error"]["code"]) == (429, "rate_limited")
    assert enrolling.get("/api/auth/me").status_code == 200

    user = make_user(db, firm)
    enrollment = enable_mfa(db, user, settings)
    disabling = make_client()
    login_with_mfa(disabling, user, enrollment.secret)  # uses one unit of the per-user MFA budget (20)
    wrong = {"password": DEFAULT_PASSWORD, "code": "000000"}
    for _ in range(19):
        assert disabling.post("/api/auth/mfa/disable", json=wrong).status_code == 400
    disable = disabling.post("/api/auth/mfa/disable", json=wrong)
    assert (disable.status_code, disable.json()["error"]["code"]) == (429, "rate_limited")


# --------------------------------------------------------------------------- firm enforcement
def test_firm_mfa_enforcement_gates_everything_until_enrolled(client, db, frozen_time):
    firm = make_firm(db, mfa_required=True)
    user = make_user(db, firm)

    body = login(client, user)
    assert body["mfa_required"] is False
    assert body["user"]["mfa_enrollment_required"] is True

    blocked = client.get("/api/users/directory")
    assert blocked.status_code == 403
    assert blocked.json()["error"]["code"] == "mfa_enrollment_required"
    assert (
        client.patch("/api/auth/me", json={"locale": "en"}).json()["error"]["code"]
        == "mfa_enrollment_required"
    )
    assert client.get("/api/auth/me").status_code == 200

    secret = client.post("/api/auth/mfa/setup").json()["secret"]
    assert client.post("/api/auth/mfa/enable", json={"code": totp_code(secret)}).status_code == 200
    assert client.get("/api/users/directory").status_code == 200
    assert client.get("/api/auth/me").json()["mfa_enrollment_required"] is False

    disable = client.post("/api/auth/mfa/disable", json={"password": DEFAULT_PASSWORD, "code": "123456"})
    assert disable.status_code == 400
    assert disable.json()["error"]["code"] == "mfa_required_by_firm"


def test_disable_mfa_requires_password_and_code(client, db, settings, frozen_time):
    firm = make_firm(db)
    user = make_user(db, firm)
    enrollment = enable_mfa(db, user, settings)
    login_with_mfa(client, user, enrollment.secret)
    frozen_time.advance(seconds=30)

    bad_password = client.post(
        "/api/auth/mfa/disable", json={"password": "Wrong-Password-1", "code": "123456"}
    )
    assert bad_password.status_code == 400
    assert bad_password.json()["error"]["code"] == "invalid_password"

    bad_code = client.post("/api/auth/mfa/disable", json={"password": DEFAULT_PASSWORD, "code": "000000"})
    assert bad_code.status_code == 400
    assert bad_code.json()["error"]["code"] == "invalid_mfa_code"

    ok = client.post(
        "/api/auth/mfa/disable", json={"password": DEFAULT_PASSWORD, "code": totp_code(enrollment.secret)}
    )
    assert ok.status_code == 204
    db.expire_all()
    stored = db.get(User, user.id)
    assert not stored.mfa_enabled
    assert stored.mfa_secret_enc is None and stored.mfa_recovery_hashes is None
    assert (
        client.post(
            "/api/auth/mfa/disable", json={"password": DEFAULT_PASSWORD, "code": "123456"}
        ).status_code
        == 409
    )


# --------------------------------------------------------------------------- new recovery codes
RECOVERY_CODES_PATH = "/api/auth/mfa/recovery-codes"


def _audit_rows(db, action: str) -> list[AuditEvent]:
    db.expire_all()
    return list(db.scalars(select(AuditEvent).where(AuditEvent.action == action)))


def _second_factor_works(make_client, user: User, code: str) -> bool:
    """Signs in as ``user`` in a fresh browser and answers the second-factor step with ``code``."""
    browser = make_client()
    assert login(browser, user)["mfa_required"] is True
    return bool(browser.post("/api/auth/mfa/verify", json={"code": code}).status_code == 200)


def test_new_recovery_codes_replace_every_old_code(make_client, db, settings, frozen_time, caplog):
    caplog.set_level("DEBUG")
    firm = make_firm(db)
    user = make_user(db, firm)
    enrollment = enable_mfa(db, user, settings)
    browser, other_device = make_client(), make_client()
    login_with_mfa(browser, user, enrollment.secret)
    frozen_time.advance(seconds=30)
    login_with_mfa(other_device, user, enrollment.secret)
    frozen_time.advance(seconds=30)
    token = browser.session_token

    response = browser.post(
        RECOVERY_CODES_PATH, json={"password": DEFAULT_PASSWORD, "code": totp_code(enrollment.secret)}
    )
    assert response.status_code == 200, response.text
    assert list(response.json()) == ["recovery_codes"]
    codes = response.json()["recovery_codes"]
    assert len(codes) == 10 and len(set(codes)) == 10
    assert all(re.fullmatch(r"[a-z0-9]{4}-[a-z0-9]{4}", code) for code in codes)
    assert not set(codes) & set(enrollment.recovery_codes)
    # The session stays as it is (no rotation) and so do the user's other sessions.
    assert browser.session_token == token
    assert browser.get("/api/auth/me").json()["mfa_enabled"] is True
    assert other_device.get("/api/auth/me").status_code == 200
    db.expire_all()
    stored = db.get(User, user.id)
    assert stored.mfa_enabled and len(stored.mfa_recovery_hashes) == 10
    assert not any(code in str(stored.mfa_recovery_hashes) for code in codes)  # hashes only

    # The TOTP code just used is spent (replay protection), as at sign-in.
    replay = browser.post(
        RECOVERY_CODES_PATH, json={"password": DEFAULT_PASSWORD, "code": totp_code(enrollment.secret)}
    )
    assert (replay.status_code, replay.json()["error"]["code"]) == (400, "invalid_mfa_code")

    # Every old code is refused at sign-in; a new one is accepted once.
    for old in enrollment.recovery_codes:
        assert _second_factor_works(make_client, user, old) is False
    assert _second_factor_works(make_client, user, codes[0]) is True
    assert _second_factor_works(make_client, user, codes[0]) is False
    assert _second_factor_works(make_client, user, codes[1]) is True

    (event,) = _audit_rows(db, "auth.mfa.recovery_codes_regenerated")
    assert (event.actor_user_id, event.firm_id, event.target_type, event.target_id) == (
        user.id,
        firm.id,
        "user",
        str(user.id),
    )
    assert event.details == {"method": "totp", "new_codes": 10, "unused_codes_replaced": 10}
    # No code, old or new, reaches the audit trail or the logs.
    every_code = [*codes, *enrollment.recovery_codes]
    trail = str([(e.action, e.details) for e in db.scalars(select(AuditEvent))])
    assert not any(code in trail for code in every_code)
    assert not any(code in caplog.text for code in every_code)


def test_new_recovery_codes_need_the_password_and_a_valid_code(client, db, settings, frozen_time):
    firm = make_firm(db)
    user = make_user(db, firm)
    enrollment = enable_mfa(db, user, settings)
    login_with_mfa(client, user, enrollment.secret)
    frozen_time.advance(seconds=30)

    bad_password = client.post(
        RECOVERY_CODES_PATH, json={"password": "Wrong-Password-1", "code": totp_code(enrollment.secret)}
    )
    assert (bad_password.status_code, bad_password.json()["error"]["code"]) == (400, "invalid_password")
    bad_code = client.post(RECOVERY_CODES_PATH, json={"password": DEFAULT_PASSWORD, "code": "000000"})
    assert (bad_code.status_code, bad_code.json()["error"]["code"]) == (400, "invalid_mfa_code")
    unknown_recovery_code = client.post(
        RECOVERY_CODES_PATH, json={"password": DEFAULT_PASSWORD, "code": "zzzz-zzzz"}
    )
    assert unknown_recovery_code.status_code == 400
    assert unknown_recovery_code.json()["error"]["code"] == "invalid_mfa_code"
    # Still signed in (400, not 401), and nothing changed: the old codes still work.
    assert client.get("/api/auth/me").status_code == 200
    assert not _audit_rows(db, "auth.mfa.recovery_codes_regenerated")
    assert len(db.get(User, user.id).mfa_recovery_hashes) == 10

    failures = [
        e
        for e in _audit_rows(db, "auth.mfa.failure")
        if e.details and e.details.get("stage") == "recovery_codes"
    ]
    assert sorted(e.details["reason"] for e in failures if e.details) == [
        "bad_code",
        "bad_code",
        "bad_password",
    ]
    assert all(e.actor_user_id == user.id and e.target_id == str(user.id) for e in failures)

    # A body without the code is refused by the schema.
    assert client.post(RECOVERY_CODES_PATH, json={"password": DEFAULT_PASSWORD}).status_code == 422


def test_new_recovery_codes_need_two_step_verification_and_a_full_session(make_client, db, settings):
    firm = make_firm(db)
    without_mfa = make_user(db, firm)
    browser = make_client()
    login(browser, without_mfa)
    response = browser.post(RECOVERY_CODES_PATH, json={"password": DEFAULT_PASSWORD, "code": "123456"})
    assert (response.status_code, response.json()["error"]["code"]) == (409, "mfa_not_enabled")
    assert not _audit_rows(db, "auth.mfa.failure")

    user = make_user(db, firm)
    enrollment = enable_mfa(db, user, settings)
    pending = make_client()
    assert login(pending, user)["mfa_required"] is True  # password only: the second factor is missing
    response = pending.post(
        RECOVERY_CODES_PATH, json={"password": DEFAULT_PASSWORD, "code": enrollment.recovery_codes[0]}
    )
    assert (response.status_code, response.json()["error"]["code"]) == (403, "mfa_required")
    signed_out = make_client()
    response = signed_out.post(
        RECOVERY_CODES_PATH, json={"password": DEFAULT_PASSWORD, "code": enrollment.recovery_codes[0]}
    )
    assert response.status_code == 401
    db.expire_all()
    assert len(db.get(User, user.id).mfa_recovery_hashes) == 10  # the code offered was not used up


def test_a_recovery_code_can_prove_the_second_factor_for_new_codes(make_client, db, settings):
    firm = make_firm(db)
    user = make_user(db, firm)
    enrollment = enable_mfa(db, user, settings)
    browser = make_client()
    login_with_mfa(browser, user, enrollment.secret)

    used = enrollment.recovery_codes[3]
    response = browser.post(RECOVERY_CODES_PATH, json={"password": DEFAULT_PASSWORD, "code": used.upper()})
    assert response.status_code == 200, response.text
    codes = response.json()["recovery_codes"]
    (event,) = _audit_rows(db, "auth.mfa.recovery_codes_regenerated")
    assert event.details == {"method": "recovery_code", "new_codes": 10, "unused_codes_replaced": 9}

    # The code used is refused like every other old one; the new set works.
    again = browser.post(RECOVERY_CODES_PATH, json={"password": DEFAULT_PASSWORD, "code": used})
    assert (again.status_code, again.json()["error"]["code"]) == (400, "invalid_mfa_code")
    assert _second_factor_works(make_client, user, used) is False
    assert _second_factor_works(make_client, user, enrollment.recovery_codes[4]) is False
    assert _second_factor_works(make_client, user, codes[9]) is True


def test_new_recovery_codes_count_against_the_per_user_mfa_limit(make_client, db, settings):
    firm = make_firm(db)
    user = make_user(db, firm)
    enrollment = enable_mfa(db, user, settings)
    browser = make_client()
    login_with_mfa(browser, user, enrollment.secret)  # one unit of the per-user MFA budget (20)
    wrong = {"password": DEFAULT_PASSWORD, "code": "000000"}
    for _ in range(19):
        assert browser.post(RECOVERY_CODES_PATH, json=wrong).status_code == 400
    blocked = browser.post(
        RECOVERY_CODES_PATH, json={"password": DEFAULT_PASSWORD, "code": enrollment.recovery_codes[0]}
    )
    # The neutral wording of the signed-in account actions, not "the account has been locked".
    assert (blocked.status_code, blocked.json()["error"]["code"]) == (429, "rate_limited")
    assert "Retry-After" in blocked.headers
    assert browser.get("/api/auth/me").status_code == 200
    db.expire_all()
    assert len(db.get(User, user.id).mfa_recovery_hashes) == 10
    # The budget is shared with the sign-in step: a new sign-in of the user is held back too.
    other = make_client()
    login(other, user)
    held = other.post("/api/auth/mfa/verify", json={"code": totp_code(enrollment.secret)})
    assert (held.status_code, held.json()["error"]["code"]) == (429, "too_many_attempts")


def test_new_recovery_codes_in_a_firm_that_requires_two_step_verification(client, db, settings):
    firm = make_firm(db, mfa_required=True)
    user = make_user(db, firm)
    enrollment = enable_mfa(db, user, settings)
    login_with_mfa(client, user, enrollment.secret)
    disable = client.post(
        "/api/auth/mfa/disable", json={"password": DEFAULT_PASSWORD, "code": enrollment.recovery_codes[0]}
    )
    assert disable.json()["error"]["code"] == "mfa_required_by_firm"

    response = client.post(
        RECOVERY_CODES_PATH, json={"password": DEFAULT_PASSWORD, "code": enrollment.recovery_codes[0]}
    )
    assert response.status_code == 200, response.text
    assert len(response.json()["recovery_codes"]) == 10
    me = client.get("/api/auth/me").json()
    assert (me["mfa_enabled"], me["mfa_enrollment_required"]) == (True, False)
    assert client.get("/api/users/directory").status_code == 200
