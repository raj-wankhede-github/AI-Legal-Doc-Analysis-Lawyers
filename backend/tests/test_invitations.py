"""Public invitation endpoints: lookup and single-use acceptance."""

from __future__ import annotations

from datetime import timedelta

import pytest
from sqlalchemy import select

from tests.factories import DEFAULT_PASSWORD, login, make_firm, make_invitation, make_user
from verdictum.models import AuditEvent, Invitation, User

ACCEPT_BODY = {"full_name": "Dr. Nagy Eszter", "password": "Uj-Kollega-Jelszava-2026"}


def test_lookup_and_accept_invitation(client, db):
    firm = make_firm(db, name="Kovács & Társai")
    admin = make_user(db, firm, role="admin")
    invitation, token = make_invitation(
        db, firm, email="Eszter@Kovacs.hu", role="assistant", invited_by=admin
    )

    info = client.get(f"/api/invitations/{token}")
    assert info.status_code == 200
    assert info.json()["email"] == "eszter@kovacs.hu"
    assert info.json()["firm_name"] == "Kovács & Társai"
    assert info.json()["role"] == "assistant"

    accepted = client.post(f"/api/invitations/{token}/accept", json=ACCEPT_BODY)
    assert accepted.status_code == 200, accepted.text
    me = accepted.json()["user"]
    assert me["email"] == "eszter@kovacs.hu"
    assert me["role"] == "assistant"
    assert me["full_name"] == "Dr. Nagy Eszter"
    assert me["locale"] == "en"  # new accounts start in English
    assert me["firm"]["id"] == str(firm.id)
    assert client.session_token and client.csrf_token
    assert client.get("/api/auth/me").status_code == 200

    db.expire_all()
    user = db.scalars(select(User).where(User.email == "eszter@kovacs.hu")).one()
    assert user.firm_id == firm.id and user.role == "assistant" and user.locale == "en"
    assert db.get(Invitation, invitation.id).accepted_at is not None
    event = db.scalars(select(AuditEvent).where(AuditEvent.action == "invitation.accepted")).one()
    assert event.actor_user_id == user.id and event.target_id == str(invitation.id)

    # reuse is impossible
    assert client.get(f"/api/invitations/{token}").status_code == 404
    reused = client.post(f"/api/invitations/{token}/accept", json=ACCEPT_BODY)
    assert reused.status_code == 404
    assert reused.json()["error"]["code"] == "not_found"

    # the new password works for a normal login
    other = client.__class__(client.app)
    login(other, "eszter@kovacs.hu", ACCEPT_BODY["password"])
    other.close()


@pytest.mark.parametrize(
    ("chosen", "expected"), [("hu", "hu"), ("en", "en"), ("hi", "hi"), ("mr", "mr"), (None, "en")]
)
def test_accept_keeps_the_language_chosen_on_the_invitation_page(client, db, chosen, expected):
    firm = make_firm(db)
    _, token = make_invitation(db, firm, email="nyelv@example.hu")
    body = ACCEPT_BODY if chosen is None else {**ACCEPT_BODY, "locale": chosen}
    accepted = client.post(f"/api/invitations/{token}/accept", json=body)
    assert accepted.status_code == 200, accepted.text
    assert accepted.json()["user"]["locale"] == expected
    assert client.get("/api/auth/me").json()["locale"] == expected
    db.expire_all()
    assert db.scalars(select(User.locale).where(User.email == "nyelv@example.hu")).one() == expected


@pytest.mark.parametrize("locale", ["de", "HU", "MR", "hi-IN", "", 1])
def test_accept_rejects_unknown_languages(client, db, locale):
    firm = make_firm(db)
    _, token = make_invitation(db, firm, email="ismeretlen@example.hu")
    rejected = client.post(f"/api/invitations/{token}/accept", json={**ACCEPT_BODY, "locale": locale})
    assert rejected.status_code == 422
    assert rejected.json()["error"]["code"] == "validation_error"
    # nothing was created and the invitation is still usable
    assert db.scalars(select(User).where(User.email == "ismeretlen@example.hu")).first() is None
    assert client.get(f"/api/invitations/{token}").status_code == 200


def test_expired_and_revoked_invitations_are_not_found(client, db, frozen_time):
    firm = make_firm(db)
    _, expired_token = make_invitation(db, firm, expires_in=timedelta(hours=72))
    revoked, revoked_token = make_invitation(db, firm)
    revoked.revoked_at = frozen_time.now
    db.commit()

    frozen_time.advance(hours=72, seconds=1)
    for token in (expired_token, revoked_token):
        assert client.get(f"/api/invitations/{token}").status_code == 404
        assert client.post(f"/api/invitations/{token}/accept", json=ACCEPT_BODY).status_code == 404
    assert db.scalars(select(User)).all() == []


@pytest.mark.parametrize("token", ["short", "a" * 200, "bad$chars-in-the-token-value", "x" * 43])
def test_malformed_or_unknown_tokens_are_not_found(client, token):
    assert client.get(f"/api/invitations/{token}").status_code == 404
    assert client.post(f"/api/invitations/{token}/accept", json=ACCEPT_BODY).status_code == 404


def test_accept_rejects_existing_email_and_weak_password(client, db):
    firm = make_firm(db)
    existing = make_user(db, firm, email="taken@example.hu")
    _, taken_token = make_invitation(db, firm, email=existing.email)
    taken = client.post(f"/api/invitations/{taken_token}/accept", json=ACCEPT_BODY)
    assert taken.status_code == 409
    assert taken.json()["error"]["code"] == "email_taken"

    _, token = make_invitation(db, firm, email="fresh@example.hu")
    weak = client.post(
        f"/api/invitations/{token}/accept", json={"full_name": "X", "password": "jelszo123456"}
    )
    assert weak.status_code == 422
    assert weak.json()["error"]["code"] == "weak_password"
    # the invitation is still usable after a validation failure
    assert client.get(f"/api/invitations/{token}").status_code == 200
    bad_body = client.post(f"/api/invitations/{token}/accept", json={"full_name": "", "password": "x"})
    assert bad_body.status_code == 422


def test_accept_into_mfa_enforcing_firm_requires_enrolment(client, db):
    firm = make_firm(db, mfa_required=True)
    _, token = make_invitation(db, firm)
    me = client.post(f"/api/invitations/{token}/accept", json=ACCEPT_BODY).json()["user"]
    assert me["mfa_enrollment_required"] is True
    assert client.get("/api/users/directory").json()["error"]["code"] == "mfa_enrollment_required"


def test_accept_replaces_existing_browser_session(client, db):
    firm = make_firm(db)
    admin = make_user(db, firm, role="admin")
    login(client, admin)
    _, token = make_invitation(db, firm)
    client.post(f"/api/invitations/{token}/accept", json=ACCEPT_BODY)
    assert client.get("/api/auth/me").json()["full_name"] == ACCEPT_BODY["full_name"]
    db.expire_all()
    from verdictum.models import AuthSession

    admin_sessions = db.scalars(select(AuthSession).where(AuthSession.user_id == admin.id)).all()
    assert all(s.revoked_at is not None for s in admin_sessions)


def test_accept_is_rate_limited_per_ip(client):
    for _ in range(10):
        assert client.post("/api/invitations/" + "u" * 43 + "/accept", json=ACCEPT_BODY).status_code == 404
    limited = client.post("/api/invitations/" + "u" * 43 + "/accept", json=ACCEPT_BODY)
    assert limited.status_code == 429
    assert limited.json()["error"]["code"] == "too_many_attempts"


def test_lookup_is_rate_limited_per_ip(client):
    for _ in range(30):
        client.get("/api/invitations/" + "v" * 43)
    limited = client.get("/api/invitations/" + "v" * 43)
    assert limited.status_code == 429
    assert limited.json()["error"]["code"] == "rate_limited"


def test_accept_requires_allowed_origin(client, db):
    firm = make_firm(db)
    _, token = make_invitation(db, firm)
    response = client.post(
        f"/api/invitations/{token}/accept", json=ACCEPT_BODY, headers={"Origin": "https://evil.example.com"}
    )
    assert response.status_code == 403
    assert response.json()["error"]["code"] == "origin_rejected"
    assert DEFAULT_PASSWORD  # factories import kept for parity with other auth tests
