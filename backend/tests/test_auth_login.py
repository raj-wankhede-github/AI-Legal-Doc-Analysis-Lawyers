"""Login, logout, lockout and brute-force protection."""

from __future__ import annotations

from sqlalchemy import select

from tests.factories import DEFAULT_PASSWORD, login, make_firm, make_user
from verdictum.models import AuditEvent, AuthSession, User
from verdictum.security import passwords


def _audit_actions(db) -> list[str]:
    db.expire_all()
    return [e.action for e in db.scalars(select(AuditEvent).order_by(AuditEvent.created_at))]


def test_login_success_sets_hardened_cookies_and_returns_me(client, db):
    firm = make_firm(db, name="Kovács & Társai")
    user = make_user(db, firm, role="lawyer", email="Anna@Example.hu", full_name="Dr. Kovács Anna")

    response = client.post(
        "/api/auth/login", json={"email": "  ANNA@example.hu ", "password": DEFAULT_PASSWORD}
    )

    assert response.status_code == 200, response.text
    body = response.json()
    assert body["mfa_required"] is False
    me = body["user"]
    assert me["email"] == "anna@example.hu"
    assert me["role"] == "lawyer"
    assert me["mfa_verified"] is True
    assert me["mfa_enrollment_required"] is False
    assert me["firm"] == {
        "id": str(firm.id),
        "name": "Kovács & Társai",
        "mfa_required": False,
        "legal_profile": "hu",
        "default_content_language": "hu",
        "document_languages": ["hu", "en"],
        "output_languages": ["hu"],
        "ocr_vision_fallback": True,
        "ai_available": True,  # no monthly AI budget: unlimited
        "hearing_reminder_times": None,  # no hearing diary (FU-51)
    }

    set_cookies = response.headers.get_list("set-cookie")
    session_cookie = next(c for c in set_cookies if c.startswith("vd_session="))
    csrf_cookie = next(c for c in set_cookies if c.startswith("vd_csrf="))
    assert "HttpOnly" in session_cookie
    assert "samesite=strict" in session_cookie.lower()
    assert "Path=/" in session_cookie
    assert "Max-Age" not in session_cookie  # browser-session cookie
    assert "HttpOnly" not in csrf_cookie
    assert "samesite=strict" in csrf_cookie.lower()

    # only the token hash is stored
    db.expire_all()
    stored = db.scalars(select(AuthSession).where(AuthSession.user_id == user.id)).one()
    assert client.session_token not in stored.token_hash
    assert len(stored.token_hash) == 64
    assert stored.user_agent == "pytest-verdictum"
    assert "auth.login.success" in _audit_actions(db)

    me_response = client.get("/api/auth/me")
    assert me_response.status_code == 200
    assert me_response.json()["id"] == str(user.id)


def test_me_describes_an_india_profile_firm(client, db):
    firm = make_firm(db, name="Deshmukh & Associates", legal_profile="in", default_content_language="mr")
    user = make_user(db, firm, role="lawyer", full_name="Adv. Rohan Kulkarni", locale="mr")
    body = login(client, user)
    assert body["user"]["locale"] == "mr"
    assert body["user"]["firm"] == {
        "id": str(firm.id),
        "name": "Deshmukh & Associates",
        "mfa_required": False,
        "legal_profile": "in",
        "default_content_language": "mr",
        "document_languages": ["en", "hi", "mr"],
        "output_languages": ["en", "hi", "mr"],
        "ocr_vision_fallback": False,  # off for new India-profile firms
        "ai_available": True,
        # the deployment defaults until a firm administrator sets the firm's own hours (FU-51)
        "hearing_reminder_times": {
            "timezone": "Asia/Kolkata",
            "evening_hour": 18,
            "morning_enabled": True,
            "morning_hour": 8,
        },
    }
    assert client.get("/api/auth/me").json()["firm"] == body["user"]["firm"]


def test_login_cookie_secure_flag_follows_settings(make_settings, make_client, db):
    from verdictum.main import create_app

    app = create_app(make_settings(cookie_secure=True))
    try:
        session = app.state.session_factory()
        firm = make_firm(session)
        user = make_user(session, firm)
        from tests.conftest import ApiClient

        c = ApiClient(app)
        response = c.post("/api/auth/login", json={"email": user.email, "password": DEFAULT_PASSWORD})
        assert response.status_code == 200
        for cookie in response.headers.get_list("set-cookie"):
            assert "Secure" in cookie
        assert "max-age=63072000" in response.headers["strict-transport-security"]
        session.close()
        c.close()
    finally:
        app.state.engine.dispose()


def test_wrong_password_unknown_email_and_inactive_user_are_indistinguishable(client, db):
    firm = make_firm(db)
    user = make_user(db, firm)
    inactive = make_user(db, firm, is_active=False)

    wrong = client.post("/api/auth/login", json={"email": user.email, "password": "Nope-Nope-Nope-1"})
    unknown = client.post(
        "/api/auth/login", json={"email": "ghost@example.hu", "password": "Nope-Nope-Nope-1"}
    )
    disabled = client.post("/api/auth/login", json={"email": inactive.email, "password": DEFAULT_PASSWORD})

    for response in (wrong, unknown, disabled):
        assert response.status_code == 401
        assert response.json()["error"]["code"] == "invalid_credentials"
        assert response.json()["error"]["message"] == wrong.json()["error"]["message"]
        assert "set-cookie" not in response.headers
        assert response.json()["request_id"]

    db.expire_all()
    events = list(db.scalars(select(AuditEvent).where(AuditEvent.action == "auth.login.failure")))
    reasons = sorted(e.details["reason"] for e in events)
    assert reasons == ["bad_password", "inactive", "unknown_account"]
    unknown_event = next(e for e in events if e.details["reason"] == "unknown_account")
    assert unknown_event.firm_id is None and unknown_event.actor_user_id is None


def test_unknown_email_still_runs_password_hash(client, monkeypatch):
    calls: list[str] = []
    original = passwords.dummy_verify

    def spy(password: str) -> None:
        calls.append("dummy")
        original(password)

    monkeypatch.setattr("verdictum.api.auth.dummy_verify", spy)
    response = client.post(
        "/api/auth/login", json={"email": "nobody@example.hu", "password": "whatever-123456"}
    )
    assert response.status_code == 401
    assert calls == ["dummy"]


def test_login_rejects_unknown_fields_and_oversized_password(client):
    extra = client.post("/api/auth/login", json={"email": "a@b.hu", "password": "x" * 12, "role": "admin"})
    assert extra.status_code == 422
    assert extra.json()["error"]["code"] == "validation_error"
    assert "role" in extra.json()["error"]["details"]["fields"]

    huge = client.post("/api/auth/login", json={"email": "a@b.hu", "password": "x" * 5000})
    assert huge.status_code == 422
    # inputs are never echoed back
    assert "xxxx" not in huge.text


def test_account_lockout_after_five_failures_with_doubling(client, db, frozen_time):
    firm = make_firm(db)
    user = make_user(db, firm)

    for _ in range(4):
        login(client, user, "Wrong-Password-11", expect_status=401)
    fifth = client.post("/api/auth/login", json={"email": user.email, "password": "Wrong-Password-11"})
    assert fifth.status_code == 401  # the 5th failure itself still reports invalid credentials

    locked = client.post("/api/auth/login", json={"email": user.email, "password": DEFAULT_PASSWORD})
    assert locked.status_code == 429
    assert locked.json()["error"]["code"] == "too_many_attempts"
    assert locked.headers["Retry-After"] == str(15 * 60)
    assert locked.json()["error"]["details"]["retry_after"] == 15 * 60

    db.expire_all()
    stored = db.get(User, user.id)
    assert stored.failed_login_count == 5
    assert "auth.login.locked" in _audit_actions(db)

    # after the lock expires a further failure doubles the lock (30 min)
    frozen_time.advance(minutes=15, seconds=1)
    login(client, user, "Wrong-Password-11", expect_status=401)
    again = client.post("/api/auth/login", json={"email": user.email, "password": DEFAULT_PASSWORD})
    assert again.status_code == 429
    assert int(again.headers["Retry-After"]) == 30 * 60

    # once unlocked, the correct password works and resets the counter
    frozen_time.advance(minutes=31)
    login(client, user)
    db.expire_all()
    stored = db.get(User, user.id)
    assert stored.failed_login_count == 0
    assert stored.locked_until is None


def test_lock_duration_is_capped_at_four_hours():
    from datetime import timedelta

    from verdictum.api.auth import _lock_duration

    assert _lock_duration(5) == timedelta(minutes=15)
    assert _lock_duration(6) == timedelta(minutes=30)
    assert _lock_duration(9) == timedelta(hours=4)
    assert _lock_duration(500) == timedelta(hours=4)


def test_unknown_email_gets_equivalent_lockout(client):
    for _ in range(5):
        login(client, "ghost@example.hu", "Wrong-Password-11", expect_status=401)
    blocked = client.post(
        "/api/auth/login", json={"email": "ghost@example.hu", "password": "Wrong-Password-11"}
    )
    assert blocked.status_code == 429
    assert blocked.json()["error"]["code"] == "too_many_attempts"
    assert int(blocked.headers["Retry-After"]) > 0


def test_ip_rate_limit_after_twenty_failures(client, db):
    firm = make_firm(db)
    user = make_user(db, firm)
    for i in range(20):
        login(client, f"spray{i}@example.hu", "Wrong-Password-11", expect_status=401)

    blocked = client.post("/api/auth/login", json={"email": user.email, "password": DEFAULT_PASSWORD})
    assert blocked.status_code == 429
    assert blocked.json()["error"]["code"] == "too_many_attempts"
    assert 0 < int(blocked.headers["Retry-After"]) <= 15 * 60


def test_rate_limit_can_be_disabled(make_settings):
    from tests.conftest import ApiClient
    from verdictum.main import create_app

    app = create_app(make_settings(rate_limit_enabled=False))
    c = ApiClient(app)
    try:
        for i in range(25):
            login(c, f"spray{i}@example.hu", "Wrong-Password-11", expect_status=401)
    finally:
        c.close()
        app.state.engine.dispose()


def test_successful_login_rehashes_outdated_hash(client, db):
    from argon2 import PasswordHasher

    firm = make_firm(db)
    user = make_user(db, firm)
    weak = PasswordHasher(time_cost=1, memory_cost=8, parallelism=1)
    user.password_hash = weak.hash(DEFAULT_PASSWORD)
    db.commit()
    old_hash = user.password_hash

    login(client, user)
    db.expire_all()
    new_hash = db.get(User, user.id).password_hash
    assert new_hash != old_hash
    assert passwords.verify_password(new_hash, DEFAULT_PASSWORD)
    assert not passwords.needs_rehash(new_hash)


def test_new_login_revokes_previous_browser_session(client, db):
    firm = make_firm(db)
    user = make_user(db, firm)
    login(client, user)
    first_token = client.session_token
    login(client, user)
    assert client.session_token != first_token
    db.expire_all()
    sessions = list(db.scalars(select(AuthSession).where(AuthSession.user_id == user.id)))
    assert len(sessions) == 2
    assert sum(1 for s in sessions if s.revoked_at is None) == 1


def test_logout_revokes_session_and_clears_cookies(client, db):
    firm = make_firm(db)
    user = make_user(db, firm)
    login(client, user)
    token = client.session_token

    response = client.post("/api/auth/logout")
    assert response.status_code == 204
    cleared = response.headers.get_list("set-cookie")
    assert any(c.startswith("vd_session=") and ("Max-Age=0" in c or "expires" in c.lower()) for c in cleared)
    assert client.get("/api/auth/me").status_code == 401

    # replaying the old cookie does not work either
    client.set_cookie("vd_session", token)
    replay = client.get("/api/auth/me")
    assert replay.status_code == 401
    assert replay.json()["error"]["code"] == "not_authenticated"
    assert "auth.logout" in _audit_actions(db)


def test_me_requires_authentication(client):
    response = client.get("/api/auth/me")
    assert response.status_code == 401
    assert response.json()["error"]["code"] == "not_authenticated"


def test_garbage_session_cookie_is_rejected(client):
    client.set_cookie("vd_session", "x" * 5000)
    assert client.get("/api/auth/me").status_code == 401
    client.set_cookie("vd_session", "not-a-real-token")
    assert client.get("/api/auth/me").status_code == 401
