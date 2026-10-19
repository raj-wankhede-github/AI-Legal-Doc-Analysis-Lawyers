"""Bootstrap CLI and background worker."""

from __future__ import annotations

import io
import threading
import time
import uuid
from datetime import timedelta

from sqlalchemy import select

from tests.factories import login, make_firm, make_user
from verdictum import cli, jobs, worker
from verdictum.models import AuditEvent, AuthSession, Firm, Job, RateLimitBucket, User

ADMIN_PASSWORD = "Iroda-Alapito-Jelszo-2026"


def _run_cli(settings, *args, stdin_text=ADMIN_PASSWORD + "\n"):
    out, err = io.StringIO(), io.StringIO()
    code = cli.main(list(args), settings=settings, stdin=io.StringIO(stdin_text), stdout=out, stderr=err)
    return code, out.getvalue(), err.getvalue()


BASE_ARGS = (
    "create-admin",
    "--firm-name",
    "Kovács & Társai Ügyvédi Iroda",
    "--firm-slug",
    "kovacs-tarsai",
    "--email",
    "Admin@Kovacs-Tarsai.hu",
    "--full-name",
    "Dr. Kovács Anna",
    "--password-stdin",
)


def test_create_admin_bootstraps_firm_and_admin(settings, app, db, client):
    code, out, err = _run_cli(settings, *BASE_ARGS, "--mfa-required")
    assert code == 0, err
    assert "admin@kovacs-tarsai.hu" in out
    assert ADMIN_PASSWORD not in out + err

    firm = db.scalars(select(Firm).where(Firm.slug == "kovacs-tarsai")).one()
    assert firm.mfa_required is True
    admin = db.scalars(select(User).where(User.email == "admin@kovacs-tarsai.hu")).one()
    assert admin.role == "admin" and admin.firm_id == firm.id
    assert admin.locale == "en"  # new accounts start in English
    assert admin.password_hash.startswith("$argon2id$")
    assert (
        db.scalars(select(AuditEvent).where(AuditEvent.action == "user.created")).one().details["via"]
        == "cli"
    )

    body = login(client, "admin@kovacs-tarsai.hu", ADMIN_PASSWORD)
    assert body["user"]["mfa_enrollment_required"] is True


def test_create_admin_refuses_duplicates_and_weak_passwords(settings, app, db):
    assert _run_cli(settings, *BASE_ARGS)[0] == 0

    code, _, err = _run_cli(settings, *BASE_ARGS)
    assert code == 2 and "already exists" in err

    second = list(BASE_ARGS)
    second[second.index("--email") + 1] = "second@kovacs-tarsai.hu"
    code, _, err = _run_cli(settings, *second)
    assert code == 2 and "--use-existing-firm" in err
    assert _run_cli(settings, *second, "--use-existing-firm")[0] == 0
    assert len(db.scalars(select(User).where(User.role == "admin")).all()) == 2

    weak = list(BASE_ARGS)
    weak[weak.index("--email") + 1] = "third@kovacs-tarsai.hu"
    weak[weak.index("--firm-slug") + 1] = "masik-iroda"
    code, _, err = _run_cli(settings, *weak, stdin_text="jelszo123\n")
    assert code == 2 and "password_too_common" in err

    bad_slug = list(weak)
    bad_slug[bad_slug.index("--firm-slug") + 1] = "Bad Slug!"
    assert _run_cli(settings, *bad_slug)[0] == 2

    assert _run_cli(settings, *weak, stdin_text="\n")[0] == 2  # empty password on stdin


def test_create_admin_interactive_password_mismatch(settings, app, monkeypatch):
    answers = iter(["First-Password-123456", "Other-Password-123456"])
    monkeypatch.setattr(cli.getpass, "getpass", lambda prompt="": next(answers))
    args = [a for a in BASE_ARGS if a != "--password-stdin"]
    code, _, err = _run_cli(settings, *args)
    assert code == 2 and "do not match" in err


def test_run_maintenance_purges_expired_state(app, db, frozen_time):
    firm = make_firm(db)
    user = make_user(db, firm)
    db.add(RateLimitBucket(key="login:ip:old", window_start=frozen_time.now - timedelta(days=2), count=3))
    db.add(RateLimitBucket(key="login:ip:new", window_start=frozen_time.now, count=1))
    db.add(
        AuthSession(
            id=uuid.uuid4(),
            user_id=user.id,
            firm_id=firm.id,
            token_hash="a" * 64,
            expires_at=frozen_time.now - timedelta(days=31),
            last_seen_at=frozen_time.now - timedelta(days=31),
        )
    )
    db.add(
        AuthSession(
            id=uuid.uuid4(),
            user_id=user.id,
            firm_id=firm.id,
            token_hash="b" * 64,
            expires_at=frozen_time.now + timedelta(hours=1),
        )
    )
    db.commit()
    stats = worker.run_maintenance(app.state.session_factory)
    assert stats == {"rate_limit_buckets": 1, "sessions": 1}
    db.expire_all()
    assert [b.key for b in db.scalars(select(RateLimitBucket))] == ["login:ip:new"]
    assert [s.token_hash for s in db.scalars(select(AuthSession))] == ["b" * 64]


def test_worker_loop_processes_jobs(app, db, settings):
    processed: list[str] = []
    jobs.register_handler("test.worker")(lambda session, job: processed.append(str(job.id)))
    try:
        firm = make_firm(db)
        job = jobs.enqueue(db, firm_id=firm.id, kind="test.worker", payload={})
        db.commit()
        worker.worker_loop(app.state.session_factory, settings, threading.Event(), max_iterations=1)
        assert processed == [str(job.id)]
        db.expire_all()
        assert db.get(Job, job.id).status == "succeeded"
    finally:
        jobs.unregister_handler("test.worker")


def test_embedded_worker_runs_inside_app_lifespan(make_settings):
    from tests.conftest import ApiClient
    from verdictum.main import create_app

    processed = threading.Event()
    jobs.register_handler("test.embedded")(lambda session, job: processed.set())
    app = create_app(make_settings(worker_embedded=True, worker_poll_seconds=0.05))
    try:
        with ApiClient(app) as c:  # entering the client runs the lifespan (starts the worker)
            session = app.state.session_factory()
            firm = make_firm(session)
            jobs.enqueue(session, firm_id=firm.id, kind="test.embedded", payload={})
            session.commit()
            session.close()
            assert processed.wait(timeout=10)
            assert c.get("/api/health").status_code == 200
        deadline = time.monotonic() + 5
        while time.monotonic() < deadline and any(
            t.name == "verdictum-embedded-worker" for t in threading.enumerate()
        ):
            time.sleep(0.05)
        assert not any(t.name == "verdictum-embedded-worker" for t in threading.enumerate())
    finally:
        jobs.unregister_handler("test.embedded")
        app.state.engine.dispose()


def test_worker_identity_is_bounded():
    assert 0 < len(worker.worker_identity()) <= 100


def test_worker_main_once_processes_due_jobs(app, db, monkeypatch):
    processed: list[str] = []
    jobs.register_handler("test.main")(lambda session, job: processed.append(job.kind))
    installed: list[int] = []
    monkeypatch.setattr(worker.signal, "signal", lambda signum, handler: installed.append(signum))
    try:
        firm = make_firm(db)
        jobs.enqueue(db, firm_id=firm.id, kind="test.main", payload={})
        db.commit()
        assert worker.main(["--once"]) == 0  # uses the test settings installed by the ``settings`` fixture
        assert processed == ["test.main"]
        assert len(installed) == 2  # SIGINT + SIGTERM handlers for graceful shutdown
    finally:
        jobs.unregister_handler("test.main")
