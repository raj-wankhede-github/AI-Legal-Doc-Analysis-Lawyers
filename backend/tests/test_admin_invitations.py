"""Admin invitations: creation, listing, revocation, re-invites, rate limiting and the accept lifecycle."""

from __future__ import annotations

from datetime import timedelta

import pytest
from sqlalchemy import select

from tests.factories import make_invitation, make_user
from tests.test_admin_support import World, audit_events, error_code, make_world
from verdictum.models import Invitation, User
from verdictum.security.sessions import hash_token
from verdictum.services import admin as admin_service

ACCEPT_BODY = {"full_name": "Dr. Új Kolléga", "password": "Uj-Kollega-Jelszava-2026"}


@pytest.fixture
def world(db, make_client) -> World:
    return make_world(db, make_client)


def _invite(world: World, email: str = "uj.kollega@example.hu", role: str = "lawyer"):
    return world.admin_client.post("/api/admin/invitations", json={"email": email, "role": role})


def _token(invite_url: str) -> str:
    return invite_url.rsplit("/invite/", 1)[1]


def _invitations(world: World) -> list[Invitation]:
    world.db.expire_all()
    return list(world.db.scalars(select(Invitation).order_by(Invitation.created_at, Invitation.id)))


def test_create_invitation_returns_link_once_and_stores_only_the_hash(world, settings, frozen_time):
    response = _invite(world, email="  Uj.Kollega@Example.HU ", role="assistant")
    assert response.status_code == 201, response.text
    body = response.json()
    assert set(body) == {"id", "email", "role", "expires_at", "invite_url"}
    assert body["email"] == "uj.kollega@example.hu"
    assert body["role"] == "assistant"
    assert body["invite_url"].startswith(f"{settings.public_url}/invite/")
    token = _token(body["invite_url"])
    assert len(token) >= 43  # secrets.token_urlsafe(32)

    (invitation,) = _invitations(world)
    assert str(invitation.id) == body["id"]
    assert invitation.token_hash == hash_token(token)
    assert token not in invitation.token_hash
    assert invitation.firm_id == world.firm.id
    assert invitation.invited_by_id == world.admin.id
    assert invitation.expires_at == frozen_time.now + timedelta(hours=72)

    (event,) = audit_events(world.db, "user.invited")
    assert event.target_type == "invitation" and event.target_id == body["id"]
    assert event.details == {"email": "uj.kollega@example.hu", "role": "assistant", "replaced_invitations": 0}
    assert token not in str(event.details)

    # the token is never shown again
    listed = world.admin_client.get("/api/admin/invitations")
    assert token not in listed.text
    assert set(listed.json()[0]) == {"id", "email", "role", "expires_at", "created_at", "invited_by"}
    assert listed.json()[0]["invited_by"] == {
        "id": str(world.admin.id),
        "full_name": world.admin.full_name,
        "email": world.admin.email,
    }


@pytest.mark.parametrize(
    "body",
    [
        {"email": "not-an-email", "role": "lawyer"},
        {"email": "a@b", "role": "lawyer"},
        {"email": "x" * 300 + "@example.hu", "role": "lawyer"},
        {"email": "uj@example.hu", "role": "owner"},
        {"email": "uj@example.hu"},
        {"email": "uj@example.hu", "role": "lawyer", "firm_id": "00000000-0000-0000-0000-000000000000"},
    ],
)
def test_create_invitation_validation(world, body):
    response = world.admin_client.post("/api/admin/invitations", json=body)
    assert response.status_code == 422, response.text
    assert error_code(response) == "validation_error"
    assert _invitations(world) == []


@pytest.mark.parametrize("which", ["own_firm", "other_firm", "inactive"])
def test_existing_account_email_is_refused_without_revealing_the_firm(world, which):
    if which == "own_firm":
        email = world.lawyer.email
    elif which == "other_firm":
        email = world.other_admin.email
    else:
        email = make_user(world.db, world.firm, is_active=False).email
    response = _invite(world, email=email.upper())
    assert response.status_code == 409
    assert error_code(response) == "email_in_use"
    message = response.json()["error"]["message"]
    assert world.other_firm.name not in message and world.firm.name not in message
    assert response.json()["error"]["details"] is None
    assert _invitations(world) == []


def test_re_inviting_revokes_earlier_pending_invitations(world, client):
    first = _invite(world, role="assistant").json()
    second = _invite(world, role="lawyer").json()
    first_token, second_token = _token(first["invite_url"]), _token(second["invite_url"])

    rows = {str(r.id): r for r in _invitations(world)}
    assert rows[first["id"]].revoked_at is not None
    assert rows[second["id"]].revoked_at is None
    assert [i["id"] for i in world.admin_client.get("/api/admin/invitations").json()] == [second["id"]]
    replaced = sorted(e.details["replaced_invitations"] for e in audit_events(world.db, "user.invited"))
    assert replaced == [0, 1]

    assert client.get(f"/api/invitations/{first_token}").status_code == 404
    info = client.get(f"/api/invitations/{second_token}")
    assert info.status_code == 200 and info.json()["role"] == "lawyer"


def test_the_same_email_may_be_pending_in_two_firms(world):
    other_client = world.client(world.other_admin)
    assert _invite(world).status_code == 201
    assert (
        other_client.post(
            "/api/admin/invitations", json={"email": "uj.kollega@example.hu", "role": "lawyer"}
        ).status_code
        == 201
    )
    assert all(r.revoked_at is None for r in _invitations(world))


def test_list_shows_only_pending_invitations_of_my_firm(world, frozen_time):
    db = world.db
    make_invitation(db, world.firm, email="pending@example.hu", invited_by=world.admin)
    make_invitation(db, world.firm, email="expired@example.hu", expires_in=timedelta(minutes=5))
    revoked, _ = make_invitation(db, world.firm, email="revoked@example.hu")
    accepted, _ = make_invitation(db, world.firm, email="accepted@example.hu")
    make_invitation(db, world.other_firm, email="foreign@example.hu")
    revoked.revoked_at = frozen_time.now
    accepted.accepted_at = frozen_time.now
    db.commit()
    frozen_time.advance(minutes=6)

    listed = world.admin_client.get("/api/admin/invitations").json()
    assert [i["email"] for i in listed] == ["pending@example.hu"]
    assert listed[0]["invited_by"]["id"] == str(world.admin.id)


def test_revoke_invitation(world, client):
    created = _invite(world).json()
    token = _token(created["invite_url"])
    response = world.admin_client.delete(f"/api/admin/invitations/{created['id']}")
    assert response.status_code == 204
    assert response.content == b""
    assert world.admin_client.get("/api/admin/invitations").json() == []
    assert client.get(f"/api/invitations/{token}").status_code == 404
    assert client.post(f"/api/invitations/{token}/accept", json=ACCEPT_BODY).status_code == 404
    (event,) = audit_events(world.db, "invitation.revoked")
    assert event.target_id == created["id"]
    # idempotent: a second revoke succeeds without another audit event
    assert world.admin_client.delete(f"/api/admin/invitations/{created['id']}").status_code == 204
    assert len(audit_events(world.db, "invitation.revoked")) == 1


def test_accepted_invitation_cannot_be_revoked(world, make_client):
    created = _invite(world).json()
    assert (
        make_client()
        .post(f"/api/invitations/{_token(created['invite_url'])}/accept", json=ACCEPT_BODY)
        .status_code
        == 200
    )
    response = world.admin_client.delete(f"/api/admin/invitations/{created['id']}")
    assert response.status_code == 409
    assert error_code(response) == "invitation_invalid"


def test_full_lifecycle_with_accept_endpoint(world, make_client, frozen_time):
    created = _invite(world, email="Eszter.Uj@Example.hu", role="assistant").json()
    token = _token(created["invite_url"])
    invitee = make_client()
    frozen_time.advance(seconds=1)  # distinct audit timestamps keep the event order deterministic

    info = invitee.get(f"/api/invitations/{token}")
    assert info.status_code == 200
    assert info.json()["email"] == "eszter.uj@example.hu"
    assert info.json()["firm_name"] == world.firm.name
    assert info.json()["role"] == "assistant"

    accepted = invitee.post(f"/api/invitations/{token}/accept", json=ACCEPT_BODY)
    assert accepted.status_code == 200, accepted.text
    me = accepted.json()["user"]
    assert me["role"] == "assistant" and me["firm"]["id"] == str(world.firm.id)

    # the new user appears in the admin list and the invitation is no longer pending
    users = {u["email"]: u for u in world.admin_client.get("/api/admin/users").json()}
    assert users["eszter.uj@example.hu"]["role"] == "assistant"
    assert users["eszter.uj@example.hu"]["locale"] == "en"
    assert world.admin_client.get("/api/admin/invitations").json() == []

    # reuse is impossible
    assert make_client().post(f"/api/invitations/{token}/accept", json=ACCEPT_BODY).status_code == 404
    # inviting the now-registered address is refused
    assert error_code(_invite(world, email="eszter.uj@example.hu")) == "email_in_use"
    actions = [e.action for e in audit_events(world.db, firm=world.firm)]
    assert actions.index("user.invited") < actions.index("invitation.accepted")


def test_expired_invitation_cannot_be_accepted(world, make_client, frozen_time):
    created = _invite(world).json()
    token = _token(created["invite_url"])
    frozen_time.advance(hours=72, seconds=1)
    invitee = make_client()
    assert invitee.get(f"/api/invitations/{token}").status_code == 404
    assert invitee.post(f"/api/invitations/{token}/accept", json=ACCEPT_BODY).status_code == 404
    world.db.expire_all()
    assert world.db.scalar(select(User).where(User.email == "uj.kollega@example.hu")) is None


def test_email_registered_after_invitation_is_refused_at_accept(world, make_client):
    created = _invite(world, email="duplikalt@example.hu").json()
    other_created = world.client(world.other_admin).post(
        "/api/admin/invitations", json={"email": "duplikalt@example.hu", "role": "lawyer"}
    )
    assert other_created.status_code == 201
    # the address registers through the OTHER firm's invitation first
    first = make_client().post(
        f"/api/invitations/{_token(other_created.json()['invite_url'])}/accept", json=ACCEPT_BODY
    )
    assert first.status_code == 200
    second = make_client().post(f"/api/invitations/{_token(created['invite_url'])}/accept", json=ACCEPT_BODY)
    assert second.status_code == 409
    assert error_code(second) == "email_taken"


def test_invitation_creation_is_rate_limited_per_admin(world, monkeypatch):
    monkeypatch.setattr(admin_service, "INVITE_CREATE_LIMIT", 3)
    for n in range(3):
        assert _invite(world, email=f"kollega{n}@example.hu").status_code == 201
    limited = _invite(world, email="tobbedik@example.hu")
    assert limited.status_code == 429
    assert error_code(limited) == "rate_limited"
    assert int(limited.headers["Retry-After"]) > 0
    assert len(_invitations(world)) == 3
    # another admin has an independent budget
    second_admin = make_user(world.db, world.firm, role="admin")
    response = world.client(second_admin).post(
        "/api/admin/invitations", json={"email": "masik@example.hu", "role": "lawyer"}
    )
    assert response.status_code == 201


def test_default_rate_limit_is_thirty_per_hour():
    assert admin_service.INVITE_CREATE_LIMIT == 30
    assert admin_service.INVITE_CREATE_WINDOW_S == 3600
    assert timedelta(hours=72) == admin_service.INVITATION_TTL


def test_invite_url_never_reaches_the_logs(world, caplog):
    with caplog.at_level("DEBUG"):
        created = _invite(world).json()
    token = _token(created["invite_url"])
    assert any(r.getMessage() == "invitation created" for r in caplog.records)
    for record in caplog.records:
        assert token not in record.getMessage()
        assert token not in str(vars(record))
