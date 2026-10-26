"""Bootstrap CLI (incl. legal profile and default installation) and background worker."""

from __future__ import annotations

import io
import threading
import time
import uuid
from datetime import timedelta

import pytest
from sqlalchemy import func, select

from tests.factories import login, make_firm, make_user
from verdictum import cli, jobs, worker
from verdictum.errors import AppError
from verdictum.legal_content.in_taxonomy import IN_TAXONOMY
from verdictum.legal_content.in_templates import IN_TEMPLATES
from verdictum.models import AuditEvent, AuthSession, Firm, Job, RateLimitBucket, TaxonomyItem, Template, User
from verdictum.services.template_library import DEFAULT_TEMPLATES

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
    assert (firm.legal_profile, firm.default_content_language, firm.ocr_vision_fallback) == ("hu", "hu", True)
    assert "legal profile hu" in out
    # without --install-defaults nothing is installed (as before)
    assert db.scalar(select(func.count()).select_from(Template)) == 0
    assert db.scalar(select(func.count()).select_from(TaxonomyItem)) == 0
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


INDIA_ARGS = (
    "create-admin",
    "--firm-name",
    "Deshmukh & Associates",
    "--firm-slug",
    "deshmukh-associates",
    "--email",
    "admin@deshmukh-associates.example.in",
    "--full-name",
    "Adv. Priya Deshmukh",
    "--password-stdin",
)


def _count(db, model, firm: Firm) -> int:
    return int(db.scalar(select(func.count()).select_from(model).where(model.firm_id == firm.id)) or 0)


def test_create_admin_with_the_india_profile_installs_its_defaults(settings, app, db, client):
    code, out, err = _run_cli(settings, *INDIA_ARGS, "--legal-profile", "in", "--install-defaults")
    assert code == 0, err
    assert "legal profile in" in out and "starter templates" in out

    firm = db.scalars(select(Firm).where(Firm.slug == "deshmukh-associates")).one()
    assert (firm.legal_profile, firm.default_content_language, firm.ocr_vision_fallback) == (
        "in",
        "en",
        False,
    )
    assert _count(db, TaxonomyItem, firm) == len(IN_TAXONOMY) == 24
    templates = db.scalars(select(Template).where(Template.firm_id == firm.id)).all()
    assert sorted(t.name for t in templates) == sorted(t["name"] for t in IN_TEMPLATES)
    assert all(t.is_starter and t.created_by_id is None for t in templates)
    marathi = next(t for t in templates if t.language == "mr" and t.objective == "legal_notice")
    assert marathi.name == "कायदेशीर नोटीस – धनादेश अनादर (एनआय कायदा कलम 138) – मराठी"

    (event,) = db.scalars(select(AuditEvent).where(AuditEvent.action == "firm.defaults_installed")).all()
    assert (event.actor_user_id, event.firm_id, event.target_id) == (None, firm.id, str(firm.id))
    assert event.details is not None
    assert (event.details["via"], event.details["legal_profile"]) == ("cli", "in")
    assert len(event.details["taxonomy_keys"]) == 24 and len(event.details["template_names"]) == 9

    me = login(client, "admin@deshmukh-associates.example.in", ADMIN_PASSWORD)["user"]
    assert (me["firm"]["legal_profile"], me["firm"]["document_languages"]) == ("in", ["en", "hi", "mr"])
    taxonomy = client.get("/api/taxonomy").json()
    assert any(t["label_hi"] == "जमानत" for t in taxonomy["procedural_stages"])


def test_create_admin_installs_the_hungarian_defaults_on_request(settings, app, db):
    code, _, err = _run_cli(settings, *BASE_ARGS, "--install-defaults")
    assert code == 0, err
    firm = db.scalars(select(Firm).where(Firm.slug == "kovacs-tarsai")).one()
    assert (firm.legal_profile, firm.ocr_vision_fallback) == ("hu", True)
    assert _count(db, TaxonomyItem, firm) == 14
    names = db.scalars(select(Template.name).where(Template.firm_id == firm.id)).all()
    assert sorted(names) == sorted(t["name"] for t in DEFAULT_TEMPLATES)


def test_existing_firm_keeps_its_profile(settings, app, db):
    assert _run_cli(settings, *INDIA_ARGS, "--legal-profile", "in", "--install-defaults")[0] == 0
    second = list(INDIA_ARGS)
    second[second.index("--email") + 1] = "second@deshmukh-associates.example.in"
    code, _, err = _run_cli(settings, *second, "--use-existing-firm", "--legal-profile", "hu")
    assert code == 2
    assert "change an existing firm's profile in the admin settings" in err
    assert db.scalar(select(User.id).where(User.email == "second@deshmukh-associates.example.in")) is None

    # without --legal-profile (or with the same one) the admin is added; a repeated install adds nothing
    code, _, err = _run_cli(settings, *second, "--use-existing-firm", "--install-defaults")
    assert code == 0, err
    third = list(INDIA_ARGS)
    third[third.index("--email") + 1] = "third@deshmukh-associates.example.in"
    assert _run_cli(settings, *third, "--use-existing-firm", "--legal-profile", "in")[0] == 0
    firm = db.scalars(select(Firm).where(Firm.slug == "deshmukh-associates")).one()
    assert firm.legal_profile == "in"
    assert _count(db, Template, firm) == 9
    assert (
        len(db.scalars(select(AuditEvent).where(AuditEvent.action == "firm.defaults_installed")).all()) == 1
    )


def test_install_defaults_into_a_firm_with_a_deactivated_category(settings, app, db):
    """A firm that deactivated a category (no employment law) still gets every missing default: the template
    that refers to the category is installed, and the category stays inactive."""
    firm = make_firm(db, slug="kovacs-tarsai")
    munkajog = db.scalars(
        select(TaxonomyItem).where(TaxonomyItem.firm_id == firm.id, TaxonomyItem.key == "munkajog")
    ).one()
    munkajog.is_active = False
    db.commit()
    code, _, err = _run_cli(settings, *BASE_ARGS, "--use-existing-firm", "--install-defaults")
    assert code == 0, err
    db.expire_all()
    templates = db.scalars(select(Template).where(Template.firm_id == firm.id)).all()
    assert sorted(t.name for t in templates) == sorted(t["name"] for t in DEFAULT_TEMPLATES)
    assert any(t.case_type == "munkajog" for t in templates)
    assert db.scalars(select(TaxonomyItem.is_active).where(TaxonomyItem.id == munkajog.id)).one() is False


def test_a_service_error_ends_the_cli_with_a_message_and_nothing_written(settings, app, db, monkeypatch):
    def refuse(*args, **kwargs):
        raise AppError("invalid_template", 422, "The template refers to a category that does not exist")

    monkeypatch.setattr(cli, "install_profile_defaults", refuse)
    code, out, err = _run_cli(settings, *BASE_ARGS, "--install-defaults")
    assert code == 2
    assert err.strip() == "error: The template refers to a category that does not exist (invalid_template)"
    assert "Traceback" not in err and out == ""
    assert db.scalar(select(func.count()).select_from(Firm)) == 0  # nothing is committed


def test_unknown_legal_profile_is_rejected(settings, app, capsys):
    with pytest.raises(SystemExit) as excinfo:
        cli.main([*INDIA_ARGS, "--legal-profile", "us"], settings=settings)
    assert excinfo.value.code == 2
    assert "invalid choice" in capsys.readouterr().err
    with pytest.raises(cli.CLIError, match="legal profile"):
        cli.create_admin(
            app.state.session_factory,
            firm_name="X",
            firm_slug="x-firm",
            email="x@example.in",
            full_name="X",
            password=ADMIN_PASSWORD,
            legal_profile="us",
        )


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
