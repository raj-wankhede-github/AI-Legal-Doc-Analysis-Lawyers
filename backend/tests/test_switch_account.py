"""Switch account: several accounts signed in in one browser (the owner's decisions of 2026-11-04).

Whole browser (one active account, switching moves every tab), kept alive by use, at most three accounts,
"Sign out" ends the current account and promotes the next one, "Sign out of all accounts" ends them all.
The background accounts travel in the ``vd_accounts`` cookie (``verdictum.security.accounts``); a tab still
showing another account is stopped by ``X-Verdictum-User`` (``409 account_changed``).
"""

from __future__ import annotations

import uuid
from datetime import timedelta
from typing import Any

import pytest
from sqlalchemy import func, select

from tests.conftest import ApiClient
from tests.factories import (
    DEFAULT_PASSWORD,
    enable_mfa,
    login,
    login_with_mfa,
    make_case,
    make_firm,
    make_invitation,
    make_user,
    totp_code,
)
from verdictum.models import AuditEvent, AuthSession, RateLimitBucket, User
from verdictum.security import accounts, sessions
from verdictum.timeutils import utcnow

ACCOUNT_FIELDS = {"session_id", "user_id", "full_name", "email", "role", "firm", "active", "mfa_pending"}


# --------------------------------------------------------------------------- helpers
def _add(client: ApiClient, user: User, password: str = DEFAULT_PASSWORD, *, expect_status: int = 200) -> Any:
    response = client.post(
        "/api/auth/login", json={"email": user.email, "password": password, "add_account": True}
    )
    assert response.status_code == expect_status, response.text
    return response


def _accounts(client: ApiClient) -> dict[str, Any]:
    response = client.get("/api/auth/accounts")
    assert response.status_code == 200, response.text
    body: dict[str, Any] = response.json()
    return body


def _emails(client: ApiClient) -> list[tuple[str, bool]]:
    return [(a["email"], a["active"]) for a in _accounts(client)["accounts"]]


def _session_id_of(client: ApiClient, user: User) -> str:
    return next(a["session_id"] for a in _accounts(client)["accounts"] if a["user_id"] == str(user.id))


def _switch(client: ApiClient, session_id: str | uuid.UUID, **kwargs: Any) -> Any:
    return client.post("/api/auth/accounts/switch", json={"session_id": str(session_id)}, **kwargs)


def _set_accounts_cookie(client: ApiClient, value: str) -> None:
    client.cookies.set(accounts.ACCOUNTS_COOKIE, value, domain=client.COOKIE_DOMAIN, path="/api")


def _accounts_cookie(client: ApiClient) -> str | None:
    return client.get_cookie(accounts.ACCOUNTS_COOKIE)


def _session_by_token(db, token: str | None) -> AuthSession:
    assert token is not None
    db.expire_all()
    return db.scalars(select(AuthSession).where(AuthSession.token_hash == sessions.hash_token(token))).one()


def _events(db, action: str) -> list[AuditEvent]:
    db.expire_all()
    return list(
        db.scalars(select(AuditEvent).where(AuditEvent.action == action).order_by(AuditEvent.created_at))
    )


def _set_cookie_headers(response: Any, name: str) -> list[str]:
    return [c for c in response.headers.get_list("set-cookie") if c.startswith(f"{name}=")]


def _three_users(db, firm=None) -> tuple[User, User, User]:
    firm = firm or make_firm(db)
    return (
        make_user(db, firm, full_name="Dr. Első Anna"),
        make_user(db, firm, full_name="Dr. Második Béla"),
        make_user(db, firm, full_name="Dr. Harmadik Csaba"),
    )


# --------------------------------------------------------------------------- unit level
def test_parse_accounts_cookie_never_trusts_the_value() -> None:
    t1, t2, t3 = (sessions.generate_token() for _ in range(3))
    assert accounts.parse_accounts_cookie(None) == []
    assert accounts.parse_accounts_cookie("") == []
    assert accounts.parse_accounts_cookie(f"{t1}.{t2}") == [t1, t2]
    assert accounts.parse_accounts_cookie(f"{t1}.{t1}.{t2}") == [t1, t2]  # duplicates dropped
    assert accounts.parse_accounts_cookie(f"{t1}.{t2}", active_token=t1) == [t2]  # never the active one
    assert accounts.parse_accounts_cookie(f"{t1}.{t2}.{t3}") == [t1, t2]  # at most two background
    assert accounts.parse_accounts_cookie(f"short.<script>.{t1};{t2}.{t3}") == [t3]  # malformed parts
    assert accounts.parse_accounts_cookie("x" * 21 + "." + "y" * 1100) == []  # oversized: ignored whole
    assert accounts.parse_accounts_cookie("a" * 257) == []


def test_names_another_user() -> None:
    me = uuid.uuid4()
    assert accounts.names_another_user(None, me) is False
    assert accounts.names_another_user(str(me), me) is False
    assert accounts.names_another_user(str(me).upper(), me) is False
    assert accounts.names_another_user(str(uuid.uuid4()), me) is True
    assert accounts.names_another_user("", me) is True
    assert accounts.names_another_user("not-a-uuid", me) is True


# --------------------------------------------------------------------------- adding accounts
def test_add_second_and_third_account_keeps_the_first_signed_in(client, db):
    first, second, third = _three_users(db)
    login(client, first)
    first_token = client.session_token

    added = _add(client, second)
    assert added.json()["user"]["id"] == str(second.id)
    [cookie] = _set_cookie_headers(added, accounts.ACCOUNTS_COOKIE)
    attributes = {part.strip().lower() for part in cookie.split(";")[1:]}
    assert {"httponly", "path=/api", "samesite=strict"} <= attributes
    assert not any(a.startswith("max-age") or a.startswith("expires") for a in attributes)  # browser session
    assert _accounts_cookie(client) == first_token

    second_token = client.session_token
    _add(client, third)
    assert _accounts_cookie(client) == f"{second_token}.{first_token}"  # most recently active first
    assert client.get("/api/auth/me").json()["id"] == str(third.id)

    listed = _accounts(client)
    assert listed["max_accounts"] == 3
    assert [(a["user_id"], a["active"]) for a in listed["accounts"]] == [
        (str(third.id), True),
        (str(second.id), False),
        (str(first.id), False),
    ]
    entry = listed["accounts"][1]
    assert set(entry) == ACCOUNT_FIELDS
    assert entry["full_name"] == "Dr. Második Béla"
    assert entry["email"] == second.email
    assert entry["role"] == "lawyer"
    assert entry["mfa_pending"] is False
    assert entry["firm"] == {"id": str(first.firm_id), "name": first.firm.name, "legal_profile": "hu"}
    assert entry["session_id"] == str(_session_by_token(db, second_token).id)
    for token in (first_token, second_token, client.session_token):
        assert _session_by_token(db, token).revoked_at is None

    details = [e.details for e in _events(db, "auth.login.success")]
    assert details == [
        {"mfa_pending": False},
        {"mfa_pending": False, "add_account": True},
        {"mfa_pending": False, "add_account": True},
    ]


def test_list_accounts_when_signed_out(client):
    response = client.get("/api/auth/accounts")
    assert response.status_code == 200
    assert response.json() == {"accounts": [], "max_accounts": 3}
    assert "set-cookie" not in response.headers


def test_listing_is_not_use(client, db, frozen_time):
    first, second, _ = _three_users(db)
    login(client, first)
    _add(client, second)
    seen = {s.id: s.last_seen_at for s in db.scalars(select(AuthSession))}
    frozen_time.advance(minutes=5)
    _accounts(client)
    db.expire_all()
    assert {s.id: s.last_seen_at for s in db.scalars(select(AuthSession))} == seen


def test_plain_login_keeps_the_background_accounts(client, db):
    first, second, third = _three_users(db)
    login(client, first)
    _add(client, second)
    second_token = client.session_token

    login(client, third)  # without add_account: the active account is replaced, as before
    assert _session_by_token(db, second_token).revoked_at is not None
    assert _emails(client) == [(third.email, True), (first.email, False)]
    assert _events(db, "auth.login.success")[-1].details == {"mfa_pending": False}


def test_same_user_signing_in_again_replaces_the_duplicate(client, db):
    first, second, _ = _three_users(db)
    login(client, first)
    first_token = client.session_token
    _add(client, second)

    _add(client, first)  # first is already in the background: its old session goes
    assert _session_by_token(db, first_token).revoked_at is not None
    assert _emails(client) == [(first.email, True), (second.email, False)]
    assert len(_accounts_cookie(client).split(".")) == 1

    # The same user again as the active account: replaced as before, the background stays.
    active_token = client.session_token
    _add(client, first)
    assert _session_by_token(db, active_token).revoked_at is not None
    assert _emails(client) == [(first.email, True), (second.email, False)]


def test_fourth_account_is_refused_before_the_password(client, db):
    firm = make_firm(db)
    users = [make_user(db, firm) for _ in range(4)]
    login(client, users[0])
    _add(client, users[1])
    _add(client, users[2])
    buckets_before = db.scalar(select(func.count()).select_from(RateLimitBucket))
    audit_before = db.scalar(select(func.count()).select_from(AuditEvent))

    for password in ("Wrong-Password-123", DEFAULT_PASSWORD):
        refused = _add(client, users[3], password, expect_status=409)
        assert refused.json()["error"]["code"] == "account_limit_reached"
        assert refused.json()["error"]["details"] == {"max_accounts": 3}
        assert "set-cookie" not in refused.headers

    db.expire_all()
    assert db.get(User, users[3].id).failed_login_count == 0  # no lockout counted
    assert db.scalar(select(func.count()).select_from(RateLimitBucket)) == buckets_before
    assert db.scalar(select(func.count()).select_from(AuditEvent)) == audit_before
    assert len(_accounts(client)["accounts"]) == 3

    # One account gone (here: revoked elsewhere) frees a place.
    db.get(AuthSession, uuid.UUID(_session_id_of(client, users[0]))).revoked_at = utcnow()
    db.commit()
    _add(client, users[3])
    assert _emails(client) == [(users[3].email, True), (users[2].email, False), (users[1].email, False)]


# --------------------------------------------------------------------------- switching
def test_switch_both_ways_without_rotating_tokens(client, db):
    first, second, _ = _three_users(db)
    login(client, first)
    first_token = client.session_token
    _add(client, second)
    second_token = client.session_token

    switched = _switch(client, _session_id_of(client, first))
    assert switched.status_code == 200, switched.text
    assert switched.json()["user"]["id"] == str(first.id)
    assert client.session_token == first_token  # no rotation
    assert _accounts_cookie(client) == second_token
    assert client.get("/api/auth/me").json()["id"] == str(first.id)
    assert _emails(client) == [(first.email, True), (second.email, False)]
    assert client.patch("/api/auth/me", json={"locale": "en"}).status_code == 200  # the new CSRF token works

    back = _switch(client, _session_id_of(client, second))
    assert back.status_code == 200
    assert client.session_token == second_token
    assert _accounts_cookie(client) == first_token

    events = _events(db, "auth.account.switched")
    assert [(e.actor_user_id, e.firm_id, e.target_type, e.details) for e in events] == [
        (first.id, first.firm_id, "session", {"accounts": 2}),
        (second.id, second.firm_id, "session", {"accounts": 2}),
    ]
    assert events[0].target_id == str(_session_by_token(db, first_token).id)


def test_switch_sets_the_targets_last_seen(client, db, frozen_time):
    first, second, _ = _three_users(db)
    login(client, first)
    first_token = client.session_token
    _add(client, second)
    frozen_time.advance(seconds=30)  # no touch of the active one yet: the background keeps its time
    _switch(client, _session_id_of(client, first))
    assert _session_by_token(db, first_token).last_seen_at == frozen_time.now


def test_switching_to_the_active_account_changes_nothing(client, db):
    first, second, _ = _three_users(db)
    login(client, first)
    _add(client, second)
    token, background = client.session_token, _accounts_cookie(client)
    response = _switch(client, _session_id_of(client, second))
    assert response.status_code == 200
    assert response.json()["user"]["id"] == str(second.id)
    assert "set-cookie" not in response.headers
    assert (client.session_token, _accounts_cookie(client)) == (token, background)
    assert _events(db, "auth.account.switched") == []


def test_switch_across_firms_moves_the_tenant(client, db):
    hu_firm = make_firm(db, name="Kovács & Társai")
    in_firm = make_firm(db, name="Deshmukh & Associates", legal_profile="in")
    anna = make_user(db, hu_firm, full_name="Dr. Kovács Anna")
    rohan = make_user(db, in_firm, full_name="Adv. Rohan Kulkarni")
    hu_case = make_case(db, hu_firm, anna, title="Vállalkozási díj")
    in_case = make_case(db, in_firm, rohan, title="Cheque dishonour")

    login(client, anna)
    assert client.get(f"/api/cases/{hu_case.id}").status_code == 200
    assert client.get(f"/api/cases/{in_case.id}").status_code == 404
    added = _add(client, rohan)
    assert added.json()["user"]["firm"]["legal_profile"] == "in"
    assert client.get(f"/api/cases/{in_case.id}").status_code == 200
    assert client.get(f"/api/cases/{hu_case.id}").status_code == 404
    listed = _accounts(client)["accounts"]
    assert [a["firm"]["legal_profile"] for a in listed] == ["in", "hu"]
    assert listed[1]["firm"]["name"] == "Kovács & Társai"

    switched = _switch(client, _session_id_of(client, anna))
    assert switched.json()["user"]["firm"]["id"] == str(hu_firm.id)
    assert client.get(f"/api/cases/{hu_case.id}").status_code == 200
    assert client.get(f"/api/cases/{in_case.id}").status_code == 404
    assert [c["id"] for c in client.get("/api/cases").json()["items"]] == [str(hu_case.id)]

    [event] = _events(db, "auth.account.switched")
    assert event.firm_id == hu_firm.id and event.actor_user_id == anna.id
    # The audit row names no other account: they may belong to another firm.
    assert event.details == {"accounts": 2}
    text = f"{event.details} {event.target_id}"
    assert str(rohan.id) not in text and rohan.email not in text and str(in_firm.id) not in text


def test_switch_to_a_session_that_is_not_in_the_browser_is_404(make_client, db):
    first, second, stranger = _three_users(db)
    browser, other = make_client(), make_client()
    login(browser, first)
    _add(browser, second)
    login(other, stranger)
    stranger_session = _session_by_token(db, other.session_token)
    token = browser.session_token

    for session_id in (stranger_session.id, uuid.uuid4()):
        response = _switch(browser, session_id)
        assert response.status_code == 404
        assert response.json()["error"]["code"] == "not_found"
    assert browser.session_token == token
    assert other.get("/api/auth/me").status_code == 200
    assert _events(db, "auth.account.switched") == []


@pytest.mark.parametrize("how", ["revoked", "idle", "absolute"])
def test_switch_to_a_dead_background_account_is_404_and_pruned(client, db, how):
    first, second, _ = _three_users(db)
    login(client, first)
    session_id = _session_id_of(client, first)
    _add(client, second)
    stored = db.get(AuthSession, uuid.UUID(session_id))
    now = utcnow()
    if how == "revoked":
        stored.revoked_at = now
    elif how == "idle":
        stored.last_seen_at = now - timedelta(minutes=31)
    else:
        stored.expires_at = now - timedelta(seconds=1)
    db.commit()

    response = _switch(client, session_id)
    assert response.status_code == 404
    [cookie] = _set_cookie_headers(response, accounts.ACCOUNTS_COOKIE)
    assert "path=/api" in cookie.lower()
    assert _accounts_cookie(client) is None
    db.expire_all()
    assert db.get(AuthSession, uuid.UUID(session_id)).revoked_at is not None
    assert _emails(client) == [(second.email, True)]


def test_switch_needs_the_csrf_token_of_a_valid_active_session(client, db):
    first, second, _ = _three_users(db)
    login(client, first)
    _add(client, second)
    target = _session_id_of(client, first)

    client.auto_csrf = False
    for headers in ({}, {"X-CSRF-Token": "forged"}):
        response = _switch(client, target, headers=headers)
        assert response.status_code == 403
        assert response.json()["error"]["code"] == "csrf_failed"
    assert client.get("/api/auth/me").json()["id"] == str(second.id)


def test_switch_without_an_active_session_needs_no_csrf_but_the_origin(client, db):
    first, second, _ = _three_users(db)
    login(client, first)
    _add(client, second)
    target = _session_id_of(client, first)
    current = next(s for s in client.get("/api/auth/sessions").json() if s["current"])["id"]
    revoked = client.delete(f"/api/auth/sessions/{current}")
    assert revoked.status_code == 204
    assert _set_cookie_headers(revoked, accounts.ACCOUNTS_COOKIE) == []  # the background stays
    assert client.session_token is None and _accounts_cookie(client) is not None
    assert _emails(client) == [(first.email, False)]  # the sign-in page offers it

    client.auto_csrf = False
    evil = _switch(client, target, headers={"Origin": "https://evil.example.com"})
    assert evil.status_code == 403
    assert evil.json()["error"]["code"] == "origin_rejected"
    switched = _switch(client, target)
    assert switched.status_code == 200, switched.text
    assert switched.json()["user"]["id"] == str(first.id)
    assert _accounts_cookie(client) is None
    assert _emails(client) == [(first.email, True)]
    [event] = _events(db, "auth.account.switched")
    assert event.details == {"accounts": 1}


def test_switch_revokes_an_mfa_pending_active_session(client, db, settings):
    first, second, _ = _three_users(db)
    enable_mfa(db, second, settings)
    login(client, first)
    assert _add(client, second).json()["mfa_required"] is True
    pending_token = client.session_token

    switched = _switch(client, _session_id_of(client, first))
    assert switched.status_code == 200
    assert _session_by_token(db, pending_token).revoked_at is not None
    assert _accounts_cookie(client) is None
    assert _emails(client) == [(first.email, True)]


# --------------------------------------------------------------------------- MFA
def test_mfa_user_added_is_pending_and_cancelling_promotes_the_previous(client, db, settings):
    first, second, _ = _three_users(db)
    enable_mfa(db, second, settings)
    login(client, first)
    first_token = client.session_token

    body = _add(client, second).json()
    assert body == {"mfa_required": True, "user": None}
    assert _accounts_cookie(client) == first_token
    listed = _accounts(client)["accounts"]
    assert [(a["user_id"], a["active"], a["mfa_pending"]) for a in listed] == [
        (str(second.id), True, True),
        (str(first.id), False, False),
    ]
    assert client.get("/api/users/directory").json()["error"]["code"] == "mfa_required"
    [pending] = _events(db, "auth.login.mfa_pending")
    assert pending.details == {"mfa_pending": True, "add_account": True}

    # Cancel on the MFA page = sign out of the pending account: the previous one takes over.
    assert client.post("/api/auth/logout").status_code == 204
    assert client.session_token == first_token
    assert client.get("/api/auth/me").json()["id"] == str(first.id)
    assert _emails(client) == [(first.email, True)]
    [switched] = _events(db, "auth.account.switched")
    assert switched.details == {"accounts": 1, "reason": "sign_out"}


def test_mfa_verify_keeps_the_background_accounts(client, db, settings):
    first, second, _ = _three_users(db)
    enrollment = enable_mfa(db, second, settings)
    login(client, first)
    first_token = client.session_token
    _add(client, second)
    verified = client.post("/api/auth/mfa/verify", json={"code": totp_code(enrollment.secret)})
    assert verified.status_code == 200
    assert _accounts_cookie(client) == first_token
    assert _emails(client) == [(second.email, True), (first.email, False)]
    assert _switch(client, _session_id_of(client, first)).status_code == 200
    # The MFA account in the background is complete and can come back.
    assert _emails(client) == [(first.email, True), (second.email, False)]
    assert _switch(client, _session_id_of(client, second)).json()["user"]["mfa_verified"] is True


def test_an_mfa_account_first_then_an_added_one(client, db, settings, frozen_time):
    first, second, _ = _three_users(db)
    enrollment = enable_mfa(db, first, settings)
    login_with_mfa(client, first, enrollment.secret)
    _add(client, second)
    assert _emails(client) == [(second.email, True), (first.email, False)]
    assert _switch(client, _session_id_of(client, first)).json()["user"]["mfa_verified"] is True


# --------------------------------------------------------------------------- sign out
def test_logout_promotes_the_next_account(client, db):
    hu_firm = make_firm(db)
    in_firm = make_firm(db, legal_profile="in")
    first = make_user(db, hu_firm)
    second = make_user(db, in_firm)
    third = make_user(db, hu_firm)
    login(client, first)
    _add(client, second)
    _add(client, third)

    response = client.post("/api/auth/logout")
    assert response.status_code == 204
    assert {c.split("=", 1)[0] for c in response.headers.get_list("set-cookie")} == {
        "vd_session",
        "vd_csrf",
        "vd_accounts",
    }
    assert client.get("/api/auth/me").json()["id"] == str(second.id)
    assert _emails(client) == [(second.email, True), (first.email, False)]
    [logout] = _events(db, "auth.logout")
    assert (logout.actor_user_id, logout.firm_id) == (third.id, hu_firm.id)
    [switched] = _events(db, "auth.account.switched")
    assert (switched.actor_user_id, switched.firm_id) == (second.id, in_firm.id)
    assert switched.details == {"accounts": 2, "reason": "sign_out"}

    assert client.post("/api/auth/logout").status_code == 204
    assert client.get("/api/auth/me").json()["id"] == str(first.id)
    assert _accounts_cookie(client) is None

    last = client.post("/api/auth/logout")
    assert last.status_code == 204
    cleared = last.headers.get_list("set-cookie")
    assert {c.split("=", 1)[0] for c in cleared} == {"vd_session", "vd_csrf", "vd_accounts"}
    assert client.get("/api/auth/me").status_code == 401
    assert _accounts(client)["accounts"] == []
    db.expire_all()
    live = select(func.count()).select_from(AuthSession).where(AuthSession.revoked_at.is_(None))
    assert db.scalar(live) == 0


def test_logout_skips_dead_background_accounts(client, db):
    first, second, third = _three_users(db)
    login(client, first)
    first_id = _session_id_of(client, first)
    _add(client, second)
    _add(client, third)
    expired = db.get(AuthSession, uuid.UUID(_session_id_of(client, second)))
    expired.expires_at = utcnow() - timedelta(seconds=1)
    db.commit()
    assert client.post("/api/auth/logout").status_code == 204
    assert client.get("/api/auth/me").json()["id"] == str(first.id)
    assert _accounts_cookie(client) is None
    assert str(_session_by_token(db, client.session_token).id) == first_id


def test_logout_all_signs_out_every_account_and_audits_per_firm(client, db, make_client):
    hu_firm = make_firm(db)
    in_firm = make_firm(db, legal_profile="in")
    first = make_user(db, hu_firm)
    second = make_user(db, in_firm)
    third = make_user(db, hu_firm)
    login(client, first)
    _add(client, second)
    _add(client, third)
    elsewhere = make_client()
    login(elsewhere, first)  # the same user in another browser stays signed in

    response = client.post("/api/auth/logout-all")
    assert response.status_code == 204
    cleared = response.headers.get_list("set-cookie")
    assert {c.split("=", 1)[0] for c in cleared} == {"vd_session", "vd_csrf", "vd_accounts"}
    assert all("max-age=0" in c.lower() or "expires" in c.lower() for c in cleared)
    assert client.get("/api/auth/me").status_code == 401
    assert _accounts(client)["accounts"] == []
    assert elsewhere.get("/api/auth/me").status_code == 200

    events = _events(db, "auth.logout")
    assert sorted((e.actor_user_id, e.firm_id) for e in events) == sorted(
        [(first.id, hu_firm.id), (second.id, in_firm.id), (third.id, hu_firm.id)]
    )
    assert all(e.details == {"all_accounts": True} and e.target_type == "session" for e in events)
    db.expire_all()
    live = list(db.scalars(select(AuthSession).where(AuthSession.revoked_at.is_(None))))
    assert [s.id for s in live] == [_session_by_token(db, elsewhere.session_token).id]

    # Idempotent: again, and from a browser without any cookie.
    assert client.post("/api/auth/logout-all").status_code == 204
    assert make_client().post("/api/auth/logout-all").status_code == 204
    assert len(_events(db, "auth.logout")) == 3


def test_logout_all_needs_the_csrf_token_while_signed_in(client, db):
    first, second, _ = _three_users(db)
    login(client, first)
    _add(client, second)
    client.auto_csrf = False
    response = client.post("/api/auth/logout-all")
    assert response.status_code == 403
    assert response.json()["error"]["code"] == "csrf_failed"
    assert len(_accounts(client)["accounts"]) == 2
    assert _events(db, "auth.logout") == []
    rejected = client.post("/api/auth/logout-all", headers={"Origin": "https://evil.example.com"})
    assert rejected.json()["error"]["code"] == "origin_rejected"


@pytest.mark.parametrize("how", ["expired", "revoked"])
def test_logout_all_without_a_valid_active_session_needs_no_csrf_but_the_origin(client, db, how):
    """The active account's session has ended (expired, or revoked from the session list) while background
    accounts are still signed in: there is no session to check a CSRF token against, so none is needed, but
    the Origin check still applies. Every background account is signed out and audited in its own firm; the
    ended one is not."""
    hu_firm = make_firm(db)
    in_firm = make_firm(db, legal_profile="in")
    first, second, third = make_user(db, hu_firm), make_user(db, in_firm), make_user(db, hu_firm)
    login(client, first)
    _add(client, second)
    _add(client, third)
    background = [uuid.UUID(_session_id_of(client, user)) for user in (first, second)]
    active_id = _session_by_token(db, client.session_token).id
    if how == "expired":
        db.get(AuthSession, active_id).expires_at = utcnow() - timedelta(seconds=1)
        db.commit()
    else:
        assert client.delete(f"/api/auth/sessions/{active_id}").status_code == 204
        assert client.session_token is None and client.csrf_token is None
    assert _accounts_cookie(client) is not None
    client.auto_csrf = False

    evil = client.post("/api/auth/logout-all", headers={"Origin": "https://evil.example.com"})
    assert evil.status_code == 403
    assert evil.json()["error"]["code"] == "origin_rejected"
    db.expire_all()
    assert [db.get(AuthSession, session_id).revoked_at for session_id in background] == [None, None]

    response = client.post("/api/auth/logout-all")
    assert response.status_code == 204, response.text
    cleared = response.headers.get_list("set-cookie")
    assert {c.split("=", 1)[0] for c in cleared} == {"vd_session", "vd_csrf", "vd_accounts"}
    db.expire_all()
    live = select(func.count()).select_from(AuthSession).where(AuthSession.revoked_at.is_(None))
    assert db.scalar(live) == 0
    assert db.get(AuthSession, active_id).revoked_at is not None
    events = _events(db, "auth.logout")
    assert sorted((e.actor_user_id, e.firm_id, e.target_id) for e in events) == sorted(
        [(first.id, hu_firm.id, str(background[0])), (second.id, in_firm.id, str(background[1]))]
    )
    assert all(e.details == {"all_accounts": True} for e in events)
    assert _accounts(client)["accounts"] == []


# --------------------------------------------------------------------------- stale tabs
def test_matching_or_missing_expected_user_header_passes(client, db):
    first, _, _ = _three_users(db)
    login(client, first)
    header = {accounts.EXPECTED_USER_HEADER: str(first.id)}
    assert client.get("/api/auth/me", headers=header).status_code == 200
    assert client.get("/api/auth/me").status_code == 200
    assert client.patch("/api/auth/me", json={"locale": "en"}, headers=header).status_code == 200


@pytest.mark.parametrize("value", ["other-user", "not-a-uuid", ""])
def test_a_stale_tab_gets_account_changed(client, db, value):
    first, second, _ = _three_users(db)
    login(client, first)
    _add(client, second)
    named = str(first.id) if value == "other-user" else value
    header = {accounts.EXPECTED_USER_HEADER: named}

    response = client.get("/api/auth/me", headers=header)
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "account_changed"
    assert client.get("/api/cases", headers=header).json()["error"]["code"] == "account_changed"
    # Before the CSRF check: a stale tab learns why, not csrf_failed.
    client.auto_csrf = False
    patched = client.patch("/api/auth/me", json={"locale": "en"}, headers=header)
    assert patched.json()["error"]["code"] == "account_changed"
    client.auto_csrf = True
    # Signing out from a stale tab ends nothing.
    assert client.post("/api/auth/logout", headers=header).json()["error"]["code"] == "account_changed"
    assert _emails(client) == [(second.email, True), (first.email, False)]
    assert _events(db, "auth.logout") == []


def test_a_stale_tab_gets_account_changed_while_mfa_enrolment_is_pending(client, db):
    """The guard holds in every auth mode: also on the endpoints that are open while the firm's MFA enrolment
    is pending (``mfa/setup``), and before the enrolment check of the regular ones."""
    firm = make_firm(db, mfa_required=True)
    first, second = make_user(db, firm), make_user(db, firm)
    login(client, first)
    _add(client, second)
    stale = {accounts.EXPECTED_USER_HEADER: str(first.id)}

    response = client.post("/api/auth/mfa/setup", headers=stale)
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "account_changed"
    db.expire_all()
    assert [db.get(User, u.id).mfa_pending_secret_enc for u in (first, second)] == [None, None]
    assert client.get("/api/cases", headers=stale).json()["error"]["code"] == "account_changed"

    shown = {accounts.EXPECTED_USER_HEADER: str(second.id)}
    assert client.get("/api/cases", headers=shown).json()["error"]["code"] == "mfa_enrollment_required"
    assert client.post("/api/auth/mfa/setup", headers=shown).status_code == 200
    db.expire_all()
    assert db.get(User, second.id).mfa_pending_secret_enc is not None
    assert db.get(User, first.id).mfa_pending_secret_enc is None


# --------------------------------------------------------------------------- kept alive by use
def test_using_one_account_keeps_the_others_alive(client, db, frozen_time):
    first, second, _ = _three_users(db)
    login(client, first)
    first_token = client.session_token
    _add(client, second)
    expires = _session_by_token(db, first_token).expires_at

    frozen_time.advance(seconds=30)  # within the touch interval: nothing written
    client.get("/api/auth/me")
    assert _session_by_token(db, first_token).last_seen_at == frozen_time.now - timedelta(seconds=30)

    for _ in range(3):  # 3 x 20 minutes of using only the second account: the first stays alive
        frozen_time.advance(minutes=20)
        assert client.get("/api/cases").status_code == 200
        background = _session_by_token(db, first_token)
        assert background.last_seen_at == frozen_time.now
        assert background.expires_at == expires
    assert _switch(client, _session_id_of(client, first)).status_code == 200


def test_keep_alive_never_revives_or_extends(client, db, frozen_time):
    first, second, third = _three_users(db)
    login(client, first)
    first_token = client.session_token
    _add(client, second)
    second_token = client.session_token
    _add(client, third)
    first_row, second_row = _session_by_token(db, first_token), _session_by_token(db, second_token)
    first_row.last_seen_at = frozen_time.now - timedelta(minutes=31)  # idle-expired
    second_row.expires_at = frozen_time.now + timedelta(minutes=1)  # absolute limit close
    db.commit()

    frozen_time.advance(minutes=2)
    assert client.get("/api/auth/me").status_code == 200
    first_row, second_row = _session_by_token(db, first_token), _session_by_token(db, second_token)
    assert first_row.last_seen_at == frozen_time.now - timedelta(minutes=33)  # not revived
    assert second_row.last_seen_at == frozen_time.now - timedelta(minutes=2)  # past expires_at: untouched
    assert second_row.expires_at == frozen_time.now - timedelta(minutes=1)  # never extended
    assert _emails(client) == [(third.email, True)]


def test_keep_alive_ignores_the_tampered_part_of_the_cookie(client, db, settings, frozen_time):
    first, second, third = _three_users(db)
    login(client, first)
    first_token = client.session_token
    _add(client, second)
    second_token = client.session_token
    # The third user is signed in in another browser: that session is not in this browser's cookie.
    elsewhere = sessions.create_session(db, user=third, settings=settings, mfa_verified=True)
    db.commit()
    signed_in_at = frozen_time.now

    # Oversized: ignored as a whole, so not even the real background token in it is refreshed.
    _set_accounts_cookie(client, f"{first_token}." + "x" * 1100)
    frozen_time.advance(minutes=2)
    assert client.get("/api/auth/me").status_code == 200  # the active account still works
    assert _session_by_token(db, second_token).last_seen_at == frozen_time.now
    assert _session_by_token(db, first_token).last_seen_at == signed_in_at

    # Malformed parts are dropped; the valid token next to them is kept alive, and nothing else is touched.
    _set_accounts_cookie(client, f"garbage!.short.{first_token}")
    frozen_time.advance(minutes=2)
    assert client.get("/api/auth/me").status_code == 200
    assert _session_by_token(db, first_token).last_seen_at == frozen_time.now
    assert _session_by_token(db, second_token).last_seen_at == frozen_time.now
    assert _session_by_token(db, elsewhere.token).last_seen_at == signed_in_at


# --------------------------------------------------------------------------- tampered cookie
@pytest.mark.parametrize("value", ["garbage!", "x" * 1100, "...", "a.b.c"])
def test_garbage_in_the_accounts_cookie_is_ignored_and_pruned(client, db, value):
    first, _, _ = _three_users(db)
    login(client, first)
    _set_accounts_cookie(client, value)
    response = client.get("/api/auth/accounts")
    assert [(a["email"], a["active"]) for a in response.json()["accounts"]] == [(first.email, True)]
    assert _set_cookie_headers(response, accounts.ACCOUNTS_COOKIE)
    assert _accounts_cookie(client) is None
    assert _switch(client, uuid.uuid4()).status_code == 404


def test_five_tokens_in_the_cookie_count_as_two(client, db, settings):
    firm = make_firm(db)
    owner = make_user(db, firm)
    others = [make_user(db, firm) for _ in range(5)]
    issued = [sessions.create_session(db, user=u, settings=settings, mfa_verified=True) for u in others]
    db.commit()
    login(client, owner)
    _set_accounts_cookie(client, ".".join(i.token for i in issued))

    assert _emails(client) == [(owner.email, True), (others[0].email, False), (others[1].email, False)]
    assert _accounts_cookie(client) == f"{issued[0].token}.{issued[1].token}"
    assert _switch(client, issued[2].session.id).status_code == 404
    # Three accounts now: a fourth cannot be added.
    assert _add(client, others[4], expect_status=409).json()["error"]["code"] == "account_limit_reached"


def test_the_active_token_repeated_in_the_cookie_is_dropped(client, db):
    first, second, _ = _three_users(db)
    login(client, first)
    first_token = client.session_token
    _add(client, second)
    second_token = client.session_token
    _set_accounts_cookie(client, f"{second_token}.{first_token}.{second_token}")
    assert _emails(client) == [(second.email, True), (first.email, False)]
    assert _accounts_cookie(client) == first_token


def test_an_mfa_pending_session_in_the_cookie_is_ignored(client, db, settings):
    first, second, _ = _three_users(db)
    enable_mfa(db, second, settings)
    pending = sessions.create_session(db, user=second, settings=settings, mfa_verified=False)
    db.commit()
    login(client, first)
    _set_accounts_cookie(client, pending.token)
    assert _emails(client) == [(first.email, True)]
    assert _accounts_cookie(client) is None
    _set_accounts_cookie(client, pending.token)
    assert _switch(client, pending.session.id).status_code == 404
    assert client.get("/api/auth/me").json()["id"] == str(first.id)


def test_a_deactivated_users_session_in_the_cookie_is_pruned_and_revoked(client, db):
    first, second, _ = _three_users(db)
    login(client, first)
    _add(client, second)
    db.get(User, first.id).is_active = False
    db.commit()
    assert _emails(client) == [(second.email, True)]
    assert _accounts_cookie(client) is None
    db.expire_all()
    first_sessions = db.scalars(select(AuthSession).where(AuthSession.user_id == first.id)).all()
    assert all(s.revoked_at is not None for s in first_sessions)


def test_a_second_session_of_the_active_user_in_the_cookie_is_ignored(client, db, settings):
    first, _, _ = _three_users(db)
    extra = sessions.create_session(db, user=first, settings=settings, mfa_verified=True)
    db.commit()
    login(client, first)
    _set_accounts_cookie(client, extra.token)
    assert _emails(client) == [(first.email, True)]


# --------------------------------------------------------------------------- other account actions
def test_password_change_leaves_the_other_users_background_account_alone(client, db):
    first, second, _ = _three_users(db)
    login(client, first)
    _add(client, second)
    changed = client.post(
        "/api/auth/password",
        json={"current_password": DEFAULT_PASSWORD, "new_password": "Another-Strong-Passphrase-77"},
    )
    assert changed.status_code == 204
    assert _emails(client) == [(second.email, True), (first.email, False)]
    assert _switch(client, _session_id_of(client, first)).status_code == 200

    # And the other way round.
    changed = client.post(
        "/api/auth/password",
        json={"current_password": DEFAULT_PASSWORD, "new_password": "Yet-Another-Passphrase-88"},
    )
    assert changed.status_code == 204
    assert _emails(client) == [(first.email, True), (second.email, False)]
    assert _switch(client, _session_id_of(client, second)).status_code == 200


def test_mfa_enrolment_leaves_the_other_users_background_account_alone(client, db, frozen_time):
    first, second, _ = _three_users(db)
    login(client, first)
    _add(client, second)
    secret = client.post("/api/auth/mfa/setup").json()["secret"]
    enabled = client.post("/api/auth/mfa/enable", json={"code": totp_code(secret)})
    assert enabled.status_code == 200, enabled.text
    assert _emails(client) == [(second.email, True), (first.email, False)]
    assert _switch(client, _session_id_of(client, first)).status_code == 200


def test_accepting_an_invitation_keeps_the_background_accounts(client, db):
    first, second, _ = _three_users(db)
    _, token = make_invitation(db, first.firm, email="uj.kollega@example.hu")
    login(client, first)
    _add(client, second)
    second_token = client.session_token
    accepted = client.post(
        f"/api/invitations/{token}/accept",
        json={"full_name": "Új Kolléga", "password": "Fresh-Colleague-Passphrase-1"},
    )
    assert accepted.status_code == 200, accepted.text
    assert _session_by_token(db, second_token).revoked_at is not None  # the active one, as before
    assert _emails(client) == [("uj.kollega@example.hu", True), (first.email, False)]
