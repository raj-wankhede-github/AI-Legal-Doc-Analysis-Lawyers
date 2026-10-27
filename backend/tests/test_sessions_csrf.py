"""Session lifecycle (idle/absolute expiry, rotation, revocation), CSRF and the Origin check."""

from __future__ import annotations

from datetime import timedelta

import pytest
from sqlalchemy import select

from tests.factories import login, make_firm, make_user
from verdictum.models import AuthSession
from verdictum.security import csrf, sessions
from verdictum.security.sessions import SessionStatus


# --------------------------------------------------------------------------- unit level
def test_create_resolve_touch_and_rotate(db, settings, frozen_time):
    firm = make_firm(db)
    user = make_user(db, firm)
    issued = sessions.create_session(
        db, user=user, settings=settings, mfa_verified=True, user_agent="x" * 500
    )
    db.commit()
    assert issued.session.token_hash == sessions.hash_token(issued.token)
    assert issued.token not in issued.session.token_hash
    assert len(issued.session.user_agent) == 300
    assert issued.csrf_token == csrf.csrf_token_for(issued.session.id, settings)

    found, status = sessions.resolve_session(db, issued.token, settings)
    assert status is SessionStatus.VALID and found.id == issued.session.id

    # last_seen_at is refreshed at most once per minute
    frozen_time.advance(seconds=30)
    assert sessions.touch_session(found) is False
    frozen_time.advance(seconds=31)
    assert sessions.touch_session(found) is True
    assert found.last_seen_at == frozen_time.now

    rotated = sessions.rotate_session(db, found, user=user, settings=settings, mfa_verified=True)
    db.commit()
    assert rotated.token != issued.token
    assert rotated.session.expires_at == issued.session.expires_at  # absolute lifetime preserved
    assert sessions.resolve_session(db, issued.token, settings) == (None, SessionStatus.INVALID)
    assert sessions.resolve_session(db, rotated.token, settings)[1] is SessionStatus.VALID


def test_resolve_classifies_missing_invalid_and_expired(db, settings, frozen_time):
    firm = make_firm(db)
    user = make_user(db, firm)
    issued = sessions.create_session(db, user=user, settings=settings, mfa_verified=True)
    db.commit()
    assert sessions.resolve_session(db, None, settings) == (None, SessionStatus.MISSING)
    assert sessions.resolve_session(db, "", settings) == (None, SessionStatus.MISSING)
    assert sessions.resolve_session(db, "t" * 300, settings) == (None, SessionStatus.INVALID)

    frozen_time.advance(minutes=settings.session_idle_minutes, seconds=1)
    assert sessions.resolve_session(db, issued.token, settings)[1] is SessionStatus.EXPIRED


def test_revoke_user_sessions_except_current(db, settings):
    firm = make_firm(db)
    user = make_user(db, firm)
    keep = sessions.create_session(db, user=user, settings=settings, mfa_verified=True)
    for _ in range(3):
        sessions.create_session(db, user=user, settings=settings, mfa_verified=True)
    db.commit()
    assert sessions.revoke_user_sessions(db, user.id, except_session_id=keep.session.id) == 3
    db.commit()
    active = sessions.active_sessions(db, user.id, settings)
    assert [s.id for s in active] == [keep.session.id]


# --------------------------------------------------------------------------- API level
def test_idle_timeout_and_activity_extension(client, db, settings, frozen_time):
    firm = make_firm(db)
    user = make_user(db, firm)
    login(client, user)

    for _ in range(3):  # activity every 20 minutes keeps the session alive past the 30 minute idle limit
        frozen_time.advance(minutes=20)
        assert client.get("/api/auth/me").status_code == 200

    frozen_time.advance(minutes=settings.session_idle_minutes, seconds=1)
    expired = client.get("/api/auth/me")
    assert expired.status_code == 401
    assert expired.json()["error"]["code"] == "session_expired"
    db.expire_all()
    assert db.scalars(select(AuthSession)).one().revoked_at is not None
    # once revoked it is simply invalid
    assert client.get("/api/auth/me").json()["error"]["code"] == "not_authenticated"


def test_absolute_expiry_despite_activity(client, db, settings, frozen_time):
    firm = make_firm(db)
    user = make_user(db, firm)
    login(client, user)
    elapsed = timedelta()
    while elapsed < timedelta(hours=settings.session_absolute_hours) - timedelta(minutes=20):
        frozen_time.advance(minutes=20)
        elapsed += timedelta(minutes=20)
        assert client.get("/api/auth/me").status_code == 200
    frozen_time.advance(minutes=21)
    response = client.get("/api/auth/me")
    assert response.status_code == 401
    assert response.json()["error"]["code"] == "session_expired"


def test_deactivated_user_session_stops_working(client, db):
    firm = make_firm(db)
    user = make_user(db, firm)
    login(client, user)
    user.is_active = False
    db.commit()
    assert client.get("/api/auth/me").status_code == 401


def test_unsafe_request_without_csrf_header_is_rejected(client, db):
    firm = make_firm(db)
    user = make_user(db, firm)
    login(client, user)
    client.auto_csrf = False

    missing = client.patch("/api/auth/me", json={"locale": "en"})
    assert missing.status_code == 403
    assert missing.json()["error"]["code"] == "csrf_failed"

    wrong = client.patch("/api/auth/me", json={"locale": "en"}, headers={"X-CSRF-Token": "forged-token"})
    assert wrong.status_code == 403
    assert wrong.json()["error"]["code"] == "csrf_failed"

    # safe methods do not need the header
    assert client.get("/api/auth/me").status_code == 200

    ok = client.patch("/api/auth/me", json={"locale": "hu"}, headers={"X-CSRF-Token": client.csrf_token})
    assert ok.status_code == 200
    assert ok.json()["locale"] == "hu"


def test_csrf_token_of_another_session_is_rejected(make_client, db):
    firm = make_firm(db)
    alice, bob = make_user(db, firm), make_user(db, firm)
    a, b = make_client(), make_client()
    login(a, alice)
    login(b, bob)
    response = a.patch("/api/auth/me", json={"locale": "en"}, headers={"X-CSRF-Token": b.csrf_token})
    assert response.status_code == 403
    assert response.json()["error"]["code"] == "csrf_failed"


def test_csrf_cookie_tossing_does_not_help(client, db):
    firm = make_firm(db)
    user = make_user(db, firm)
    login(client, user)
    client.set_cookie("vd_csrf", "attacker-chosen")
    response = client.patch("/api/auth/me", json={"locale": "en"})  # header copied from the tossed cookie
    assert response.status_code == 403


def _csrf_set_cookies(response) -> list[str]:
    return [c for c in response.headers.get_list("set-cookie") if c.startswith(f"{csrf.CSRF_COOKIE}=")]


def test_me_reissues_a_damaged_or_missing_csrf_cookie(client, db):
    firm = make_firm(db)
    user = make_user(db, firm)
    login(client, user)
    token = client.csrf_token
    session_token = client.session_token

    # A matching cookie is left alone.
    assert _csrf_set_cookies(client.get("/api/auth/me")) == []

    # Damaged (an extension, a partly cleared cookie store): every change fails, sign-out included ...
    client.set_cookie(csrf.CSRF_COOKIE, "tampered-token")
    assert client.patch("/api/auth/me", json={"full_name": "Új Név"}).json()["error"]["code"] == "csrf_failed"
    assert client.post("/api/auth/logout").json()["error"]["code"] == "csrf_failed"
    # ... until the app is reloaded: GET /me hands out the session's token again, with the usual attributes.
    repaired = client.get("/api/auth/me")
    assert repaired.status_code == 200
    [cookie] = _csrf_set_cookies(repaired)
    attributes = {part.strip().lower() for part in cookie.split(";")[1:]}
    assert {"path=/", "samesite=strict"} <= attributes
    assert "httponly" not in attributes
    assert not any(c.startswith("vd_session=") for c in repaired.headers.get_list("set-cookie"))
    assert client.csrf_token == token and client.session_token == session_token
    assert client.patch("/api/auth/me", json={"full_name": "Új Név"}).status_code == 200

    # Deleted: the same.
    client.cookies.delete(csrf.CSRF_COOKIE, domain=client.COOKIE_DOMAIN, path="/")
    assert client.csrf_token is None
    assert _csrf_set_cookies(client.get("/api/auth/me"))
    assert client.csrf_token == token
    assert client.post("/api/auth/logout").status_code == 204


def test_me_does_not_hand_out_csrf_tokens_without_a_session(client):
    response = client.get("/api/auth/me")
    assert response.status_code == 401
    assert _csrf_set_cookies(response) == []


@pytest.mark.parametrize(
    "headers",
    [
        {"Origin": "https://evil.example.com"},
        {"Origin": "null"},
        {"Origin": "http://localhost:5173.evil.com"},
        {"Origin": "http://localhost:5174"},
    ],
)
def test_cross_origin_unsafe_requests_are_rejected(client, headers):
    response = client.post("/api/auth/login", json={"email": "a@b.hu", "password": "x" * 12}, headers=headers)
    assert response.status_code == 403
    assert response.json()["error"]["code"] == "origin_rejected"
    assert response.json()["request_id"]


def test_missing_origin_requires_same_origin_referer(client):
    del client.headers["Origin"]
    body = {"email": "a@b.hu", "password": "x" * 12}
    assert client.post("/api/auth/login", json=body).json()["error"]["code"] == "origin_rejected"
    evil = client.post("/api/auth/login", json=body, headers={"Referer": "https://evil.example.com/page"})
    assert evil.status_code == 403
    good = client.post("/api/auth/login", json=body, headers={"Referer": "http://localhost:5173/login"})
    assert good.status_code == 401  # passed the origin check, failed authentication


def test_safe_methods_skip_origin_check(client):
    assert client.get("/api/health", headers={"Origin": "https://evil.example.com"}).status_code == 200


def test_list_and_revoke_sessions(make_client, db):
    firm = make_firm(db)
    user = make_user(db, firm)
    other_user = make_user(db, firm)
    laptop, phone, stranger = make_client(), make_client(), make_client()
    login(laptop, user)
    login(phone, user)
    login(stranger, other_user)

    listed = laptop.get("/api/auth/sessions")
    assert listed.status_code == 200
    items = listed.json()
    assert len(items) == 2
    assert sum(1 for s in items if s["current"]) == 1
    assert set(items[0]) == {"id", "created_at", "last_seen_at", "ip", "user_agent", "current"}
    phone_session = next(s for s in items if not s["current"])

    # cannot revoke someone else's session (404, no oracle)
    stranger_session_id = stranger.get("/api/auth/sessions").json()[0]["id"]
    assert laptop.delete(f"/api/auth/sessions/{stranger_session_id}").status_code == 404
    assert stranger.get("/api/auth/me").status_code == 200

    assert laptop.delete(f"/api/auth/sessions/{phone_session['id']}").status_code == 204
    assert phone.get("/api/auth/me").status_code == 401
    assert laptop.get("/api/auth/me").status_code == 200
    assert laptop.delete(f"/api/auth/sessions/{phone_session['id']}").status_code == 404

    # revoking the current session logs out and clears cookies
    current_id = next(s for s in laptop.get("/api/auth/sessions").json() if s["current"])["id"]
    response = laptop.delete(f"/api/auth/sessions/{current_id}")
    assert response.status_code == 204
    assert any(c.startswith("vd_session=") for c in response.headers.get_list("set-cookie"))
    assert laptop.get("/api/auth/me").status_code == 401
