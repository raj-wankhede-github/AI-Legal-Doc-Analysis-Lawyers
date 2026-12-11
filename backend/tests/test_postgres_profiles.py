"""Legal-profile installation on PostgreSQL with row-level security, as the application role.

* ``create-admin --legal-profile in --install-defaults`` (critic A-M1): the CLI writes the firm and its first
  admin, scopes the session to the new firm, and installs the India taxonomy and the 25 starter templates
  into FORCE-RLS tables, connected as the unprivileged application role.
* A profile switch and a concurrent ``install-defaults`` (critic A-S8): the firm row lock serialises them, so
  after both commits there are no duplicates and no error.

Setup per module, in a temporary database (helpers from ``tests.test_migrations``): a schema-owner role runs
``alembic upgrade head`` and an application role (NOSUPERUSER, NOBYPASSRLS) receives the migration's grants.
Requires ``VERDICTUM_TEST_DATABASE_URL`` with a role allowed to CREATE DATABASE / CREATE ROLE.
"""

from __future__ import annotations

import threading
import time
import uuid
from collections.abc import Iterator
from dataclasses import dataclass
from typing import Any

import pytest
from alembic import command
from sqlalchemy import create_engine, func, select, text
from sqlalchemy.engine import URL, Engine
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import NullPool

from tests.test_migrations import alembic_config, temporary_database, temporary_roles
from verdictum import cli
from verdictum.api.deps import AuthContext
from verdictum.db import make_session_factory, set_tenant
from verdictum.legal_content.in_taxonomy import IN_TAXONOMY
from verdictum.models import AuditEvent, AuthSession, Firm, TaxonomyItem, Template, User
from verdictum.schemas.admin import FirmSettingsUpdate
from verdictum.services import admin as admin_service
from verdictum.services.legal_profiles import (
    IN_PROFILE_TEMPLATES,
    InstalledDefaults,
    TenantNotSetError,
    install_profile_defaults,
)
from verdictum.timeutils import utcnow

pytestmark = pytest.mark.postgres

ADMIN_PASSWORD = "Profile-Admin-Passphrase-2026!"


@dataclass(frozen=True)
class ProfileEnv:
    database: str
    admin_engine: Engine
    app_engine: Engine
    factory: sessionmaker[Session]
    app_role: str


@pytest.fixture(scope="module")
def profile_env() -> Iterator[ProfileEnv]:
    with (
        temporary_roles("vd_prof_owner", "vd_prof_app") as (owner, app),
        temporary_database(owner=owner, connect_roles=(app,)) as admin_db_url,
    ):
        command.upgrade(alembic_config(owner.url_for(admin_db_url), app_role=app.name), "head")
        app_url: URL = app.url_for(admin_db_url)
        admin_engine = create_engine(admin_db_url, poolclass=NullPool, hide_parameters=True)
        app_engine = create_engine(app_url, poolclass=NullPool, hide_parameters=True)
        try:
            yield ProfileEnv(
                database=str(admin_db_url.database),
                admin_engine=admin_engine,
                app_engine=app_engine,
                factory=make_session_factory(app_engine),
                app_role=app.name,
            )
        finally:
            admin_engine.dispose()
            app_engine.dispose()


def _create_admin(env: ProfileEnv, label: str, **kwargs: Any) -> tuple[Firm, User]:
    suffix = uuid.uuid4().hex[:6]
    return cli.create_admin(
        env.factory,
        firm_name=f"{label} & Associates",
        firm_slug=f"{label.lower()}-{suffix}",
        email=f"admin-{suffix}@{label.lower()}.example.in",
        full_name=f"Adv. {label}",
        password=ADMIN_PASSWORD,
        **kwargs,
    )


def _counts(env: ProfileEnv, firm_id: uuid.UUID) -> dict[str, int]:
    with env.factory() as db:
        set_tenant(db, firm_id)
        return {
            "taxonomy": int(db.scalar(select(func.count()).select_from(TaxonomyItem)) or 0),
            "templates": int(db.scalar(select(func.count()).select_from(Template)) or 0),
            "distinct_templates": int(db.scalar(select(func.count(func.distinct(Template.name)))) or 0),
            "switches": int(
                db.scalar(
                    select(func.count())
                    .select_from(AuditEvent)
                    .where(AuditEvent.action == "firm.legal_profile_changed")
                )
                or 0
            ),
            "installs": int(
                db.scalar(
                    select(func.count())
                    .select_from(AuditEvent)
                    .where(AuditEvent.action == "firm.defaults_installed")
                )
                or 0
            ),
        }


def test_cli_installs_india_defaults_as_the_app_role(profile_env: ProfileEnv) -> None:
    firm, user = _create_admin(profile_env, "Deshmukh", legal_profile="in", install_defaults=True)
    assert (firm.legal_profile, firm.default_content_language, firm.ocr_vision_fallback) == (
        "in",
        "en",
        False,
    )
    assert _counts(profile_env, firm.id) == {
        "taxonomy": len(IN_TAXONOMY),
        "templates": len(IN_PROFILE_TEMPLATES),
        "distinct_templates": len(IN_PROFILE_TEMPLATES),
        "switches": 0,
        "installs": 1,
    }
    with profile_env.factory() as db:
        set_tenant(db, firm.id)
        event = db.scalars(select(AuditEvent).where(AuditEvent.action == "firm.defaults_installed")).one()
        assert event.actor_user_id is None and event.details is not None
        assert (event.details["via"], event.details["legal_profile"]) == ("cli", "in")
        marathi = db.scalars(select(Template).where(Template.language == "mr")).all()
        assert {t.objective for t in marathi} == {"legal_notice", "cheque_complaint"}
        bail = db.scalars(select(TaxonomyItem).where(TaxonomyItem.key == "bail")).one()
        assert (bail.label_hu, bail.label_hi, bail.label_mr) == ("Bail", "जमानत", "जामीन")
        assert db.get(User, user.id) is not None
    # RLS: without a tenant the rows are invisible, so they really are scoped to the firm
    with profile_env.factory() as db:
        assert db.scalar(select(func.count()).select_from(Template)) == 0


def test_install_refuses_to_run_without_the_firms_tenant(profile_env: ProfileEnv) -> None:
    firm, _ = _create_admin(profile_env, "Kulkarni", legal_profile="in")
    other, _ = _create_admin(profile_env, "Joshi", legal_profile="in")
    with profile_env.factory() as db:
        loaded = db.get(Firm, firm.id)
        assert loaded is not None
        with pytest.raises(TenantNotSetError):
            install_profile_defaults(db, loaded, actor=None)
        set_tenant(db, other.id)
        with pytest.raises(TenantNotSetError):
            install_profile_defaults(db, loaded, actor=None)
        db.rollback()
    assert _counts(profile_env, firm.id)["templates"] == 0


def _principal(user: User, firm: Firm) -> AuthContext:
    now = utcnow()
    placeholder = AuthSession(
        id=uuid.uuid4(),
        user_id=user.id,
        firm_id=firm.id,
        token_hash="",
        created_at=now,
        last_seen_at=now,
        expires_at=now,
        mfa_verified=True,
    )
    return AuthContext(user=user, session=placeholder, firm=firm)


def _lock_waiters(env: ProfileEnv) -> int:
    with env.admin_engine.connect() as conn:
        return int(
            conn.execute(
                text(
                    "SELECT count(*) FROM pg_stat_activity "
                    "WHERE datname = :db AND usename = :role AND wait_event_type = 'Lock'"
                ),
                {"db": env.database, "role": env.app_role},
            ).scalar_one()
        )


def test_profile_switch_and_concurrent_install_serialise(profile_env: ProfileEnv) -> None:
    firm, user = _create_admin(profile_env, "Patil")  # a Hungarian-profile firm without defaults
    outcome: dict[str, object] = {}

    def install_in_other_session() -> None:
        try:
            with profile_env.factory() as db:
                set_tenant(db, firm.id)
                loaded = db.get(Firm, firm.id)
                assert loaded is not None
                outcome["installed"] = install_profile_defaults(db, loaded, actor=None)
                db.commit()
        except Exception as exc:  # reported to the main thread
            outcome["error"] = exc

    with profile_env.factory() as switch_db:
        set_tenant(switch_db, firm.id)
        admin_service.lock_firm(switch_db, firm.id)  # session A holds the firm row lock first
        worker = threading.Thread(target=install_in_other_session)
        worker.start()
        deadline = time.monotonic() + 30
        while _lock_waiters(profile_env) == 0 and worker.is_alive() and time.monotonic() < deadline:
            time.sleep(0.05)
        assert worker.is_alive() and _lock_waiters(profile_env) == 1, outcome  # B waits for A's lock

        user_a = switch_db.get(User, user.id)
        firm_a = switch_db.get(Firm, firm.id)
        assert user_a is not None and firm_a is not None
        admin_service.update_settings(
            switch_db, _principal(user_a, firm_a), FirmSettingsUpdate(legal_profile="in")
        )  # switches, installs the India defaults and commits (releasing the lock)
        worker.join(timeout=60)
    assert not worker.is_alive()
    assert "error" not in outcome, outcome
    # B re-read the firm under the lock: profile "in", everything present -> nothing installed, no event
    assert outcome["installed"] == InstalledDefaults(taxonomy_keys=[], template_names=[])
    assert _counts(profile_env, firm.id) == {
        "taxonomy": len(IN_TAXONOMY),
        "templates": len(IN_PROFILE_TEMPLATES),
        "distinct_templates": len(IN_PROFILE_TEMPLATES),
        "switches": 1,
        "installs": 0,
    }
