"""Switch account across two firms on PostgreSQL with row-level security, as the application role.

Switching, signing out with promotion of the next account and signing out of all accounts write audit rows
for several firms in one request. ``audit_events`` is under RLS: an INSERT passes only when its ``firm_id``
equals ``app.firm_id`` (or no tenant is set), so each firm's row must be written with the tenant set to that
firm. These tests run the real application connected as the unprivileged application role (NOSUPERUSER,
NOBYPASSRLS) against a temporary database migrated to ``head``, with a Hungarian-profile and an
India-profile firm.

Setup per module (helpers from ``tests.test_migrations``, as in ``test_postgres_rls.py``). Requires
``VERDICTUM_TEST_DATABASE_URL`` with a role allowed to CREATE DATABASE / CREATE ROLE.
"""

from __future__ import annotations

import uuid
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import timedelta
from pathlib import Path
from typing import Any

import pytest
from alembic import command
from fastapi import FastAPI
from sqlalchemy import create_engine, select, update
from sqlalchemy.engine import URL, Engine
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import NullPool

from tests.conftest import ApiClient, build_test_settings
from tests.factories import DEFAULT_PASSWORD, make_case, make_firm, make_user
from tests.test_migrations import alembic_config, temporary_database, temporary_roles
from verdictum.config import override_settings
from verdictum.db import make_session_factory, set_tenant
from verdictum.main import create_app
from verdictum.models import AuditEvent, AuthSession, Case, Firm, User
from verdictum.security.sessions import hash_token
from verdictum.timeutils import utcnow

pytestmark = pytest.mark.postgres


@dataclass(frozen=True)
class SwitchEnv:
    app_url: URL
    app_engine: Engine
    factory: sessionmaker[Session]


@dataclass(frozen=True)
class FirmWithCase:
    firm: Firm
    user: User
    case: Case


@pytest.fixture(scope="module")
def switch_env() -> Iterator[SwitchEnv]:
    with (
        temporary_roles("vd_switch_owner", "vd_switch_app") as (owner, app),
        temporary_database(owner=owner, connect_roles=(app,)) as admin_db_url,
    ):
        command.upgrade(alembic_config(owner.url_for(admin_db_url), app_role=app.name), "head")
        app_url: URL = app.url_for(admin_db_url)
        app_engine = create_engine(app_url, poolclass=NullPool, hide_parameters=True)
        try:
            yield SwitchEnv(app_url=app_url, app_engine=app_engine, factory=make_session_factory(app_engine))
        finally:
            app_engine.dispose()


@pytest.fixture
def rls_app(switch_env: SwitchEnv, tmp_path: Path) -> Iterator[FastAPI]:
    settings = build_test_settings(
        tmp_path, database_url=switch_env.app_url.render_as_string(hide_password=False)
    )
    override_settings(settings)
    application = create_app(settings)
    try:
        yield application
    finally:
        application.state.engine.dispose()
        override_settings(None)


def _firm_with_case(env: SwitchEnv, legal_profile: str, name: str) -> FirmWithCase:
    """A firm, a lawyer and a case of theirs, written as the application role (tenant set for the case)."""
    with env.factory() as db:
        firm = make_firm(db, name=name, legal_profile=legal_profile, with_taxonomy=False)
        user = make_user(db, firm, full_name=f"Lawyer of {name}")
        set_tenant(db, firm.id)
        case = make_case(db, firm, user, title=f"Case of {name}")
        return FirmWithCase(firm=firm, user=user, case=case)


def _two_firms(env: SwitchEnv) -> tuple[FirmWithCase, FirmWithCase]:
    suffix = uuid.uuid4().hex[:6]
    return (
        _firm_with_case(env, "hu", f"Kovács Iroda {suffix}"),
        _firm_with_case(env, "in", f"Deshmukh Associates {suffix}"),
    )


def _login(client: ApiClient, user: User, *, add_account: bool = False) -> dict[str, Any]:
    response = client.post(
        "/api/auth/login",
        json={"email": user.email, "password": DEFAULT_PASSWORD, "add_account": add_account},
    )
    assert response.status_code == 200, response.text
    body: dict[str, Any] = response.json()
    return body


def _session_id_of(client: ApiClient, user: User) -> str:
    listed = client.get("/api/auth/accounts").json()["accounts"]
    return str(next(a["session_id"] for a in listed if a["user_id"] == str(user.id)))


def _audit(env: SwitchEnv, firm: Firm, action: str) -> list[AuditEvent]:
    """The firm's audit rows of ``action``, read under the firm's tenant (other firms' rows are invisible)."""
    with env.factory() as db:
        set_tenant(db, firm.id)
        return list(db.scalars(select(AuditEvent).where(AuditEvent.action == action)))


def test_switch_between_firms_as_the_application_role(switch_env: SwitchEnv, rls_app: FastAPI) -> None:
    hu, india = _two_firms(switch_env)
    client = ApiClient(rls_app)
    try:
        _login(client, hu.user)
        added = _login(client, india.user, add_account=True)
        assert added["user"]["firm"]["legal_profile"] == "in"
        assert client.get(f"/api/cases/{india.case.id}").status_code == 200
        assert client.get(f"/api/cases/{hu.case.id}").status_code == 404

        switched = client.post(
            "/api/auth/accounts/switch", json={"session_id": _session_id_of(client, hu.user)}
        )
        assert switched.status_code == 200, switched.text
        assert switched.json()["user"]["firm"]["id"] == str(hu.firm.id)
        assert client.get(f"/api/cases/{hu.case.id}").status_code == 200
        assert client.get(f"/api/cases/{india.case.id}").status_code == 404
        assert [c["id"] for c in client.get("/api/cases").json()["items"]] == [str(hu.case.id)]

        # Each firm sees its own rows only: the switch in the Hungarian firm, the sign-ins in their firms.
        [event] = _audit(switch_env, hu.firm, "auth.account.switched")
        assert (event.actor_user_id, event.details) == (hu.user.id, {"accounts": 2})
        assert _audit(switch_env, india.firm, "auth.account.switched") == []
        [added_event] = _audit(switch_env, india.firm, "auth.login.success")
        assert added_event.details == {"mfa_pending": False, "add_account": True}

        # And back: the row goes to the India firm.
        back = client.post(
            "/api/auth/accounts/switch", json={"session_id": _session_id_of(client, india.user)}
        )
        assert back.status_code == 200, back.text
        assert len(_audit(switch_env, india.firm, "auth.account.switched")) == 1
        assert client.get(f"/api/cases/{india.case.id}").status_code == 200
    finally:
        client.close()


def test_keep_alive_across_firms_as_the_application_role(switch_env: SwitchEnv, rls_app: FastAPI) -> None:
    hu, india = _two_firms(switch_env)
    client = ApiClient(rls_app)
    try:
        _login(client, hu.user)
        hu_token = client.session_token
        _login(client, india.user, add_account=True)
        assert hu_token is not None
        earlier = utcnow() - timedelta(minutes=10)
        with switch_env.factory() as db:  # auth_sessions is RLS-exempt: no tenant needed
            db.execute(
                update(AuthSession)
                .where(AuthSession.user_id.in_([hu.user.id, india.user.id]))
                .values(last_seen_at=earlier)
            )
            db.commit()
        assert client.get(f"/api/cases/{india.case.id}").status_code == 200
        with switch_env.factory() as db:
            background = db.scalars(
                select(AuthSession).where(AuthSession.token_hash == hash_token(hu_token))
            ).one()
            assert background.last_seen_at > earlier
    finally:
        client.close()


def test_logout_promotes_the_next_account_across_firms(switch_env: SwitchEnv, rls_app: FastAPI) -> None:
    hu, india = _two_firms(switch_env)
    client = ApiClient(rls_app)
    try:
        _login(client, hu.user)
        _login(client, india.user, add_account=True)

        assert client.post("/api/auth/logout").status_code == 204
        me = client.get("/api/auth/me")
        assert me.status_code == 200
        assert me.json()["id"] == str(hu.user.id)
        assert client.get(f"/api/cases/{hu.case.id}").status_code == 200

        [logout] = _audit(switch_env, india.firm, "auth.logout")
        assert logout.actor_user_id == india.user.id
        [promoted] = _audit(switch_env, hu.firm, "auth.account.switched")
        assert promoted.details == {"accounts": 1, "reason": "sign_out"}
        assert _audit(switch_env, hu.firm, "auth.logout") == []

        assert client.post("/api/auth/logout").status_code == 204
        assert client.get("/api/auth/me").status_code == 401
        assert len(_audit(switch_env, hu.firm, "auth.logout")) == 1
    finally:
        client.close()


def test_logout_all_across_firms_as_the_application_role(switch_env: SwitchEnv, rls_app: FastAPI) -> None:
    hu, india = _two_firms(switch_env)
    client = ApiClient(rls_app)
    try:
        _login(client, hu.user)
        _login(client, india.user, add_account=True)

        response = client.post("/api/auth/logout-all")
        assert response.status_code == 204, response.text
        assert client.get("/api/auth/me").status_code == 401
        assert client.get("/api/auth/accounts").json()["accounts"] == []

        for side in (hu, india):
            [event] = _audit(switch_env, side.firm, "auth.logout")
            assert (event.actor_user_id, event.details) == (side.user.id, {"all_accounts": True})
        with switch_env.factory() as db:
            live = db.scalars(
                select(AuthSession).where(
                    AuthSession.user_id.in_([hu.user.id, india.user.id]), AuthSession.revoked_at.is_(None)
                )
            ).all()
            assert live == []
    finally:
        client.close()
