"""Admin user management: listing, role/active changes, last-admin protection, MFA reset, sessions, unlock."""

from __future__ import annotations

from datetime import timedelta

import pytest
from sqlalchemy import select

from tests.factories import DEFAULT_PASSWORD, enable_mfa, login, login_with_mfa, make_firm, make_user
from tests.test_admin_support import World, audit_events, error_code, make_world
from verdictum.models import AuthSession, User
from verdictum.timeutils import utcnow

ADMIN_USER_FIELDS = {
    "id",
    "email",
    "full_name",
    "role",
    "locale",
    "is_active",
    "mfa_enabled",
    "locked_until",
    "failed_login_count",
    "active_sessions",
    "last_login_at",
    "created_at",
}


@pytest.fixture
def world(db, make_client) -> World:
    return make_world(db, make_client)


def _user(world: World, user: User) -> User:
    world.db.expire_all()
    fresh = world.db.get(User, user.id)
    assert fresh is not None
    return fresh


def _active_sessions(world: World, user: User) -> list[AuthSession]:
    world.db.expire_all()
    return list(
        world.db.scalars(
            select(AuthSession).where(AuthSession.user_id == user.id, AuthSession.revoked_at.is_(None))
        )
    )


# --------------------------------------------------------------------------- list
def test_list_users_shows_firm_users_without_secrets(world, settings):
    enable_mfa(world.db, world.lawyer, settings)
    inactive = make_user(world.db, world.firm, role="assistant", full_name="Ábel Inaktív", is_active=False)
    locked = _user(world, world.assistant)
    locked.locked_until = utcnow() + timedelta(minutes=10)
    locked.failed_login_count = 5
    world.db.commit()

    response = world.admin_client.get("/api/admin/users")
    assert response.status_code == 200
    users = {u["email"]: u for u in response.json()}
    assert set(users) == {world.admin.email, world.lawyer.email, world.assistant.email, inactive.email}
    for item in users.values():
        assert set(item) == ADMIN_USER_FIELDS
    # sorted by name; inactive users are included so they can be reactivated
    assert [u["full_name"] for u in response.json()] == sorted(u["full_name"] for u in response.json())
    assert users[inactive.email]["is_active"] is False
    assert users[world.lawyer.email]["mfa_enabled"] is True
    assert users[world.assistant.email]["locked_until"] is not None
    assert users[world.assistant.email]["failed_login_count"] == 5
    assert users[world.admin.email]["active_sessions"] == 1
    assert users[world.admin.email]["last_login_at"] is not None
    # nothing secret leaks, whatever its field name
    text = response.text
    for secret_marker in ("argon2", "password", "mfa_secret", "recovery", "token"):
        assert secret_marker not in text
    assert world.other_admin.email not in text


def test_expired_lockout_is_not_reported(world, frozen_time):
    user = _user(world, world.lawyer)
    user.locked_until = frozen_time.now - timedelta(seconds=1)
    world.db.commit()
    users = {u["id"]: u for u in world.admin_client.get("/api/admin/users").json()}
    assert users[str(world.lawyer.id)]["locked_until"] is None


# --------------------------------------------------------------------------- role / active
def test_change_role_is_audited(world):
    response = world.admin_client.patch(f"/api/admin/users/{world.lawyer.id}", json={"role": "assistant"})
    assert response.status_code == 200, response.text
    assert response.json()["role"] == "assistant"
    assert set(response.json()) == ADMIN_USER_FIELDS
    assert _user(world, world.lawyer).role == "assistant"
    (event,) = audit_events(world.db, "user.updated")
    assert event.actor_user_id == world.admin.id
    assert event.target_type == "user" and event.target_id == str(world.lawyer.id)
    assert event.details == {"field": "role", "from": "lawyer", "to": "assistant"}
    assert event.firm_id == world.firm.id

    # promotion to admin works and the new admin gets admin access immediately
    world.admin_client.patch(f"/api/admin/users/{world.lawyer.id}", json={"role": "admin"})
    assert world.client(world.lawyer).get("/api/admin/users").status_code == 200


def test_noop_update_writes_no_audit_event(world):
    response = world.admin_client.patch(
        f"/api/admin/users/{world.lawyer.id}", json={"role": "lawyer", "is_active": True}
    )
    assert response.status_code == 200
    assert audit_events(world.db, "user.updated") == []
    assert audit_events(world.db, "user.reactivated") == []


@pytest.mark.parametrize(
    "body",
    [
        {},
        {"role": "superadmin"},
        {"role": None, "is_active": None},
        {"is_active": "maybe"},
        # ``email`` is a field since FU-41 (test_admin_user_email.py); alone and empty it is still nothing
        {"email": None},
        {"full_name": "Új Név"},
    ],
)
def test_update_validation(world, body):
    response = world.admin_client.patch(f"/api/admin/users/{world.lawyer.id}", json=body)
    assert response.status_code == 422, response.text
    assert error_code(response) == "validation_error"
    assert _user(world, world.lawyer).role == "lawyer"


def test_last_admin_cannot_be_demoted_or_deactivated(world):
    client = world.admin_client
    for body in ({"role": "lawyer"}, {"role": "assistant"}):
        response = client.patch(f"/api/admin/users/{world.admin.id}", json=body)
        assert response.status_code == 409
        assert error_code(response) == "last_admin"
    assert _user(world, world.admin).role == "admin"

    second = make_user(world.db, world.firm, role="admin", full_name="Dr. Második Admin")
    # with two active admins one may be deactivated ...
    assert client.patch(f"/api/admin/users/{second.id}", json={"is_active": False}).status_code == 200
    # ... and an inactive admin does not count, so I am the last active admin again
    response = client.patch(f"/api/admin/users/{world.admin.id}", json={"role": "lawyer"})
    assert error_code(response) == "last_admin"
    # demoting an INACTIVE admin never removes active admin capacity
    assert client.patch(f"/api/admin/users/{second.id}", json={"role": "lawyer"}).status_code == 200
    # admins of another firm do not count either
    assert world.other_admin.role == "admin"
    assert (
        error_code(client.patch(f"/api/admin/users/{world.admin.id}", json={"role": "lawyer"}))
        == "last_admin"
    )


def test_last_admin_cannot_be_deactivated_by_another_admin_race_free(world):
    second = make_user(world.db, world.firm, role="admin")
    second_client = world.client(second)
    # second admin demotes the first; then the first (now a lawyer) can no longer act
    assert (
        second_client.patch(f"/api/admin/users/{world.admin.id}", json={"role": "lawyer"}).status_code == 200
    )
    assert world.admin_client.get("/api/admin/users").status_code == 403
    response = second_client.patch(f"/api/admin/users/{second.id}", json={"is_active": False})
    assert error_code(response) == "cannot_modify_self"
    response = second_client.patch(f"/api/admin/users/{second.id}", json={"role": "assistant"})
    assert error_code(response) == "last_admin"


def test_admin_cannot_deactivate_themselves(world):
    make_user(world.db, world.firm, role="admin")  # not the last admin, still refused
    response = world.admin_client.patch(f"/api/admin/users/{world.admin.id}", json={"is_active": False})
    assert response.status_code == 409
    assert error_code(response) == "cannot_modify_self"
    assert _user(world, world.admin).is_active is True
    assert world.admin_client.get("/api/admin/users").status_code == 200


def test_self_demotion_is_allowed_when_another_admin_exists(world):
    make_user(world.db, world.firm, role="admin")
    response = world.admin_client.patch(f"/api/admin/users/{world.admin.id}", json={"role": "lawyer"})
    assert response.status_code == 200
    assert response.json()["role"] == "lawyer"
    assert world.admin_client.get("/api/admin/users").status_code == 403


def test_deactivation_revokes_sessions_and_blocks_login(world, make_client):
    lawyer_client = world.client(world.lawyer)
    second_device = make_client()
    login(second_device, world.lawyer)
    assert len(_active_sessions(world, world.lawyer)) == 2

    response = world.admin_client.patch(f"/api/admin/users/{world.lawyer.id}", json={"is_active": False})
    assert response.status_code == 200
    assert response.json()["is_active"] is False
    assert response.json()["active_sessions"] == 0
    assert _active_sessions(world, world.lawyer) == []

    for device in (lawyer_client, second_device):
        me = device.get("/api/auth/me")
        assert me.status_code == 401
        assert error_code(me) == "not_authenticated"

    (event,) = audit_events(world.db, "user.deactivated")
    assert event.details == {"revoked_sessions": 2}
    assert event.target_id == str(world.lawyer.id)

    # reactivation restores the ability to log in (sessions stay revoked)
    response = world.admin_client.patch(f"/api/admin/users/{world.lawyer.id}", json={"is_active": True})
    assert response.json()["is_active"] is True
    assert len(audit_events(world.db, "user.reactivated")) == 1
    assert lawyer_client.get("/api/auth/me").status_code == 401
    login(make_client(), world.lawyer)


def test_deactivated_user_login_is_refused(world, make_client):
    world.admin_client.patch(f"/api/admin/users/{world.lawyer.id}", json={"is_active": False})
    body = login(make_client(), world.lawyer, expect_status=401)
    assert body["error"]["code"] == "invalid_credentials"


# --------------------------------------------------------------------------- reset MFA
def test_reset_mfa_clears_enrolment_and_signs_out(world, settings, make_client):
    enrollment = enable_mfa(world.db, world.lawyer, settings)
    user = _user(world, world.lawyer)
    user.mfa_pending_secret_enc = b"pending"
    user.mfa_last_step = 123
    world.db.commit()
    lawyer_client = make_client()
    login_with_mfa(lawyer_client, world.lawyer, enrollment.secret)

    response = world.admin_client.post(f"/api/admin/users/{world.lawyer.id}/reset-mfa")
    assert response.status_code == 200, response.text
    assert response.json()["mfa_enabled"] is False
    assert response.json()["active_sessions"] == 0
    user = _user(world, world.lawyer)
    assert user.mfa_enabled is False
    assert user.mfa_secret_enc is None
    assert user.mfa_pending_secret_enc is None
    assert user.mfa_recovery_hashes is None
    assert user.mfa_last_step is None
    assert lawyer_client.get("/api/auth/me").status_code == 401

    (event,) = audit_events(world.db, "user.mfa_reset")
    assert event.details == {"mfa_was_enabled": True, "revoked_sessions": 1}
    # the next login no longer asks for a second factor
    assert login(make_client(), world.lawyer)["mfa_required"] is False


def test_reset_mfa_in_mfa_enforcing_firm_forces_re_enrolment(db, make_client, settings):
    firm = make_firm(db, mfa_required=True)
    admin = make_user(db, firm, role="admin")
    lawyer = make_user(db, firm, role="lawyer")
    admin_secret = enable_mfa(db, admin, settings).secret
    enable_mfa(db, lawyer, settings)
    admin_client = make_client()
    login_with_mfa(admin_client, admin, admin_secret)

    assert admin_client.post(f"/api/admin/users/{lawyer.id}/reset-mfa").status_code == 200
    lawyer_client = make_client()
    body = login(lawyer_client, lawyer)
    assert body["mfa_required"] is False
    assert body["user"]["mfa_enrollment_required"] is True
    assert error_code(lawyer_client.get("/api/users/directory")) == "mfa_enrollment_required"


def test_admin_cannot_reset_own_mfa(world, settings, make_client):
    secret = enable_mfa(world.db, world.admin, settings).secret
    client = make_client()
    login_with_mfa(client, world.admin, secret)
    response = client.post(f"/api/admin/users/{world.admin.id}/reset-mfa")
    assert response.status_code == 409
    assert error_code(response) == "cannot_modify_self"
    assert _user(world, world.admin).mfa_enabled is True


# --------------------------------------------------------------------------- sessions / unlock
def test_revoke_sessions_signs_user_out_everywhere(world, make_client):
    devices = [world.client(world.lawyer), make_client()]
    login(devices[1], world.lawyer)
    response = world.admin_client.post(f"/api/admin/users/{world.lawyer.id}/revoke-sessions")
    assert response.status_code == 200
    assert response.json()["active_sessions"] == 0
    for device in devices:
        assert device.get("/api/auth/me").status_code == 401
    (event,) = audit_events(world.db, "auth.session.revoked")
    assert event.details == {"scope": "all", "revoked": 2, "kept_current": False, "by_admin": True}
    assert event.target_id == str(world.lawyer.id)
    # the user can sign in again
    login(make_client(), world.lawyer)


def test_revoking_own_sessions_keeps_the_current_one(world, make_client):
    other_device = make_client()
    login(other_device, world.admin)
    response = world.admin_client.post(f"/api/admin/users/{world.admin.id}/revoke-sessions")
    assert response.status_code == 200
    assert response.json()["active_sessions"] == 1
    assert world.admin_client.get("/api/admin/users").status_code == 200
    assert other_device.get("/api/auth/me").status_code == 401


def test_unlock_clears_lockout(world, make_client):
    for _ in range(5):
        login(make_client(), world.lawyer, password="Wrong-Password-123", expect_status=401)
    locked = login(make_client(), world.lawyer, expect_status=429)
    assert locked["error"]["code"] == "too_many_attempts"
    listed = {u["id"]: u for u in world.admin_client.get("/api/admin/users").json()}
    assert listed[str(world.lawyer.id)]["locked_until"] is not None

    response = world.admin_client.post(f"/api/admin/users/{world.lawyer.id}/unlock")
    assert response.status_code == 200
    assert response.json()["locked_until"] is None
    assert response.json()["failed_login_count"] == 0
    user = _user(world, world.lawyer)
    assert user.locked_until is None and user.failed_login_count == 0
    (event,) = audit_events(world.db, "user.unlocked")
    assert event.details == {"was_locked": True}
    login(make_client(), world.lawyer, DEFAULT_PASSWORD)


def test_unlock_of_unlocked_user_is_harmless(world):
    response = world.admin_client.post(f"/api/admin/users/{world.lawyer.id}/unlock")
    assert response.status_code == 200
    (event,) = audit_events(world.db, "user.unlocked")
    assert event.details == {"was_locked": False}
