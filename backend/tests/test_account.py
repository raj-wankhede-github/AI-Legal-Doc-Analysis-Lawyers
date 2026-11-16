"""Profile updates and password change."""

from __future__ import annotations

import pytest
from sqlalchemy import select

from tests.factories import DEFAULT_PASSWORD, login, make_firm, make_user
from verdictum.models import AuditEvent, User

NEW_PASSWORD = "Uj-Biztonsagos-Jelmondat-2026"


def test_update_profile(client, db):
    firm = make_firm(db)
    user = make_user(db, firm, full_name="Régi Név")
    login(client, user)

    response = client.patch("/api/auth/me", json={"full_name": "  Dr. Új Név\x07 ", "locale": "hu"})
    assert response.status_code == 200
    assert response.json()["full_name"] == "Dr. Új Név"
    assert response.json()["locale"] == "hu"  # new accounts start in English; switching to Magyar sticks

    for bad in (
        {"locale": "de"},
        {"full_name": ""},
        {"full_name": "x" * 201},
        {"role": "admin"},
        {"email": "a@b.hu"},
    ):
        assert client.patch("/api/auth/me", json=bad).status_code == 422, bad

    db.expire_all()
    stored = db.get(User, user.id)
    assert stored.role == "lawyer"
    event = db.scalars(select(AuditEvent).where(AuditEvent.action == "user.updated")).one()
    assert event.details["fields"] == ["full_name", "locale"]


@pytest.mark.parametrize("locale", ["hi", "mr", "en", "hu"])
def test_every_ui_language_can_be_selected(client, db, locale):
    """Hindi and Marathi are full UI languages (the interface only; AI output does not depend on them)."""
    user = make_user(db, make_firm(db))
    login(client, user)
    response = client.patch("/api/auth/me", json={"locale": locale})
    assert response.status_code == 200, response.text
    assert response.json()["locale"] == locale
    assert client.get("/api/auth/me").json()["locale"] == locale
    db.expire_all()
    assert db.get(User, user.id).locale == locale


@pytest.mark.parametrize("locale", ["de", "HI", "mr-IN", "", None, 3])
def test_unknown_ui_languages_are_rejected(client, db, locale):
    user = make_user(db, make_firm(db), locale="mr")
    login(client, user)
    response = client.patch("/api/auth/me", json={"locale": locale})
    if locale is None:  # "no change" (the field is optional)
        assert response.status_code == 200 and response.json()["locale"] == "mr"
        return
    assert response.status_code == 422
    db.expire_all()
    assert db.get(User, user.id).locale == "mr"


def test_hearing_reminders_can_be_switched_off_and_on_in_an_india_firm(client, db):
    """FU-46: on for every account until the user switches them off; audited like the other profile fields."""
    user = make_user(db, make_firm(db, legal_profile="in"))
    login(client, user)
    assert client.get("/api/auth/me").json()["hearing_reminders"] is True
    response = client.patch("/api/auth/me", json={"hearing_reminders": False})
    assert response.status_code == 200, response.text
    assert response.json()["hearing_reminders"] is False
    assert client.get("/api/auth/me").json()["hearing_reminders"] is False
    db.expire_all()
    assert db.get(User, user.id).hearing_reminders is False
    assert client.patch("/api/auth/me", json={"hearing_reminders": False}).status_code == 200  # no change
    assert client.patch("/api/auth/me", json={"hearing_reminders": True}).json()["hearing_reminders"] is True
    events = db.scalars(select(AuditEvent).where(AuditEvent.action == "user.updated")).all()
    assert [e.details for e in events] == [{"fields": ["hearing_reminders"], "self_service": True}] * 2
    for bad in ("maybe", 2, [], {"on": True}):
        assert client.patch("/api/auth/me", json={"hearing_reminders": bad}).status_code == 422, bad


def test_the_morning_reminder_has_its_own_switch(client, db):
    """FU-51: on for every account; switching it leaves the evening one alone, and the other way round."""
    user = make_user(db, make_firm(db, legal_profile="in"))
    login(client, user)
    me = client.get("/api/auth/me").json()
    assert (me["hearing_reminders"], me["hearing_reminders_morning"]) == (True, True)
    response = client.patch("/api/auth/me", json={"hearing_reminders_morning": False})
    assert response.status_code == 200, response.text
    assert (response.json()["hearing_reminders"], response.json()["hearing_reminders_morning"]) == (
        True,
        False,
    )
    response = client.patch(
        "/api/auth/me", json={"hearing_reminders": False, "hearing_reminders_morning": True}
    )
    assert (response.json()["hearing_reminders"], response.json()["hearing_reminders_morning"]) == (
        False,
        True,
    )
    db.expire_all()
    stored = db.get(User, user.id)
    assert (stored.hearing_reminders, stored.hearing_reminders_morning) == (False, True)
    events = db.scalars(select(AuditEvent).where(AuditEvent.action == "user.updated")).all()
    assert [e.details for e in events] == [
        {"fields": ["hearing_reminders_morning"], "self_service": True},
        {"fields": ["hearing_reminders", "hearing_reminders_morning"], "self_service": True},
    ]
    for bad in ("maybe", 2, [], {"on": True}):
        assert client.patch("/api/auth/me", json={"hearing_reminders_morning": bad}).status_code == 422, bad


def test_a_hungarian_firm_has_no_hearing_reminder_setting(client, db):
    user = make_user(db, make_firm(db))
    login(client, user)
    me = client.get("/api/auth/me").json()
    assert (me["hearing_reminders"], me["hearing_reminders_morning"]) == (None, None)
    assert me["firm"]["hearing_reminder_times"] is None
    response = client.patch("/api/auth/me", json={"full_name": "Dr. Új Név", "hearing_reminders": False})
    assert response.status_code == 422
    assert response.json()["error"]["details"]["fields"] == {"hearing_reminders": ["not_available"]}
    response = client.patch("/api/auth/me", json={"hearing_reminders_morning": False})
    assert response.json()["error"]["details"]["fields"] == {"hearing_reminders_morning": ["not_available"]}
    db.expire_all()
    stored = db.get(User, user.id)
    assert stored.hearing_reminders is True and stored.full_name != "Dr. Új Név"  # nothing was saved
    assert stored.hearing_reminders_morning is True
    assert client.patch("/api/auth/me", json={"hearing_reminders": None}).status_code == 200  # no change


def test_password_change_rotates_session_and_revokes_others(make_client, db):
    firm = make_firm(db)
    user = make_user(db, firm)
    a, b = make_client(), make_client()
    login(a, user)
    login(b, user)
    old_token = a.session_token

    response = a.post(
        "/api/auth/password", json={"current_password": DEFAULT_PASSWORD, "new_password": NEW_PASSWORD}
    )
    assert response.status_code == 204, response.text
    assert a.session_token != old_token
    assert a.get("/api/auth/me").status_code == 200
    assert b.get("/api/auth/me").status_code == 401

    a.set_cookie("vd_session", old_token)
    assert a.get("/api/auth/me").status_code == 401

    fresh = make_client()
    login(fresh, user, DEFAULT_PASSWORD, expect_status=401)
    login(fresh, user, NEW_PASSWORD)

    db.expire_all()
    stored = db.get(User, user.id)
    assert stored.password_changed_at is not None
    event = db.scalars(select(AuditEvent).where(AuditEvent.action == "auth.password.changed")).one()
    assert event.details == {"other_sessions_revoked": 1}


def test_password_change_errors(client, db):
    firm = make_firm(db)
    user = make_user(db, firm, email="peter@example.hu")
    login(client, user)

    wrong = client.post(
        "/api/auth/password", json={"current_password": "Wrong-Password-1", "new_password": NEW_PASSWORD}
    )
    assert wrong.status_code == 400
    assert wrong.json()["error"]["code"] == "invalid_current_password"

    weak = client.post(
        "/api/auth/password", json={"current_password": DEFAULT_PASSWORD, "new_password": "jelszo123"}
    )
    assert weak.status_code == 422
    assert weak.json()["error"]["code"] == "weak_password"
    assert weak.json()["error"]["details"]["field"] == "new_password"
    assert "password_too_common" in weak.json()["error"]["details"]["reasons"]

    with_email = client.post(
        "/api/auth/password",
        json={"current_password": DEFAULT_PASSWORD, "new_password": "peter-titkos-jelszava"},
    )
    assert with_email.json()["error"]["details"]["reasons"] == ["password_contains_email"]

    same = client.post(
        "/api/auth/password", json={"current_password": DEFAULT_PASSWORD, "new_password": DEFAULT_PASSWORD}
    )
    assert same.status_code == 422
    assert same.json()["error"]["details"]["reasons"] == ["password_unchanged"]

    # 4 attempts so far; the 5th is allowed, the 6th is rate limited
    client.post(
        "/api/auth/password", json={"current_password": "Wrong-Password-1", "new_password": NEW_PASSWORD}
    )
    limited = client.post(
        "/api/auth/password", json={"current_password": DEFAULT_PASSWORD, "new_password": NEW_PASSWORD}
    )
    assert limited.status_code == 429
    # A request limit, not the login lockout: the neutral code, whose text does not claim a locked account.
    assert limited.json()["error"]["code"] == "rate_limited"
    assert limited.headers["Retry-After"] == str(limited.json()["error"]["details"]["retry_after"])
    assert client.get("/api/auth/me").status_code == 200
    assert login(client, user)["user"] is not None  # signing in is not blocked either
