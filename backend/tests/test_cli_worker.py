"""Bootstrap CLI (incl. legal profile and default installation), the testing aids ``expire-invitation`` and
``expire-lock`` and the background worker."""

from __future__ import annotations

import io
import threading
import time
import uuid
from datetime import timedelta

import pytest
from sqlalchemy import func, select

from tests.factories import DEFAULT_PASSWORD, login, make_firm, make_invitation, make_user
from verdictum import cli, jobs, timeutils, worker
from verdictum.errors import AppError
from verdictum.legal_content.in_taxonomy import IN_TAXONOMY
from verdictum.models import (
    AuditEvent,
    AuthSession,
    Firm,
    Invitation,
    Job,
    RateLimitBucket,
    TaxonomyItem,
    Template,
    User,
)
from verdictum.services.legal_profiles import IN_PROFILE_TEMPLATES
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
    assert _count(db, TaxonomyItem, firm) == len(IN_TAXONOMY) == 37
    templates = db.scalars(select(Template).where(Template.firm_id == firm.id)).all()
    assert sorted(t.name for t in templates) == sorted(t["name"] for t in IN_PROFILE_TEMPLATES)
    assert all(t.is_starter and t.created_by_id is None for t in templates)
    marathi = next(t for t in templates if t.language == "mr" and t.objective == "legal_notice")
    assert marathi.name == "कायदेशीर नोटीस – धनादेश अनादर (एनआय कायदा कलम 138) – मराठी"

    (event,) = db.scalars(select(AuditEvent).where(AuditEvent.action == "firm.defaults_installed")).all()
    assert (event.actor_user_id, event.firm_id, event.target_id) == (None, firm.id, str(firm.id))
    assert event.details is not None
    assert (event.details["via"], event.details["legal_profile"]) == ("cli", "in")
    assert len(event.details["taxonomy_keys"]) == 37 and len(event.details["template_names"]) == 25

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
    assert _count(db, Template, firm) == 25  # 9 general and 16 DRT starters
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


# --------------------------------------------------------------------------- expire-invitation (testing aid)
def _invitation_page(client, token: str) -> int:
    return int(client.get(f"/api/invitations/{token}").status_code)


def test_expire_invitation_by_firm_and_email_makes_the_link_invalid(settings, app, db, client, caplog):
    caplog.set_level("DEBUG")
    firm = make_firm(db, slug="horvath-legal")
    admin = make_user(db, firm, role="admin")
    invitation, token = make_invitation(db, firm, email="uj.ugyved@horvath-legal.example", invited_by=admin)
    assert _invitation_page(client, token) == 200

    caplog.clear()  # what the command logs (the test client's own request log names the token)
    code, out, err = _run_cli(
        settings,
        "expire-invitation",
        "--firm-slug",
        "horvath-legal",
        "--email",
        " UJ.Ugyved@Horvath-Legal.example ",
    )
    assert code == 0, err
    assert out.startswith(
        f"Expired invitation {invitation.id} for uj.ugyved@horvath-legal.example in firm horvath-legal"
    )
    assert "testing aid" in out and err == ""
    assert token not in out + err + caplog.text
    assert invitation.token_hash not in out + err + caplog.text

    db.expire_all()
    stored = db.get(Invitation, invitation.id)
    assert stored.expires_at is not None and stored.accepted_at is None and stored.revoked_at is None
    assert timeutils.ensure_utc(stored.expires_at) <= timeutils.utcnow()
    # The link now behaves like any expired one: the invalid-invitation page, no account.
    assert _invitation_page(client, token) == 404
    accept = client.post(
        f"/api/invitations/{token}/accept",
        json={"full_name": "Dr. Új Ügyvéd", "password": "Hosszu-Jelmondat-2026"},
    )
    assert accept.status_code == 404
    assert db.scalar(select(User.id).where(User.email == "uj.ugyved@horvath-legal.example")) is None
    login(client, admin)
    assert client.get("/api/admin/invitations").json() == []

    (event,) = db.scalars(select(AuditEvent).where(AuditEvent.action == "invitation.expired")).all()
    assert (event.actor_user_id, event.firm_id, event.target_type, event.target_id) == (
        None,
        firm.id,
        "invitation",
        str(invitation.id),
    )
    assert event.details == {"email": "uj.ugyved@horvath-legal.example", "role": "lawyer", "via": "cli"}

    # Expired is no longer pending: a second run finds nothing and changes nothing.
    code, out, err = _run_cli(
        settings,
        "expire-invitation",
        "--firm-slug",
        "horvath-legal",
        "--email",
        "uj.ugyved@horvath-legal.example",
    )
    assert (code, out) == (2, "")
    assert err.strip() == (
        "error: no pending invitation matches (accepted, revoked and expired invitations are not pending)"
    )
    assert len(db.scalars(select(AuditEvent).where(AuditEvent.action == "invitation.expired")).all()) == 1


def test_expire_invitation_by_id_and_every_filter_must_match(settings, app, db, client):
    firm = make_firm(db, slug="kovacs-tarsai")
    other_firm = make_firm(db, slug="horvath-legal")
    invitation, token = make_invitation(db, firm, email="meghivott@kovacs-tarsai.example")
    # The same address invited by another firm keeps its own, valid invitation.
    _, other_token = make_invitation(db, other_firm, email="meghivott@kovacs-tarsai.example")

    mismatched = _run_cli(
        settings, "expire-invitation", "--invitation-id", str(invitation.id), "--firm-slug", "horvath-legal"
    )
    assert mismatched[0] == 2 and "no pending invitation matches" in mismatched[2]
    wrong_email = _run_cli(
        settings,
        "expire-invitation",
        "--invitation-id",
        str(invitation.id),
        "--email",
        "masik@kovacs-tarsai.example",
    )
    assert wrong_email[0] == 2
    unknown_firm = _run_cli(
        settings, "expire-invitation", "--firm-slug", "nincs-ilyen", "--email", "a@b.example"
    )
    assert unknown_firm[0] == 2 and "no firm with the slug 'nincs-ilyen'" in unknown_firm[2]
    unknown_id = _run_cli(settings, "expire-invitation", "--invitation-id", str(uuid.uuid4()))
    assert unknown_id[0] == 2 and "no pending invitation matches" in unknown_id[2]
    for incomplete in (("--email", "meghivott@kovacs-tarsai.example"), ("--firm-slug", "kovacs-tarsai"), ()):
        code, _, err = _run_cli(settings, "expire-invitation", *incomplete)
        assert code == 2 and "give --invitation-id, or --firm-slug together with --email" in err
    bad_email = _run_cli(
        settings, "expire-invitation", "--firm-slug", "kovacs-tarsai", "--email", "no-at-sign"
    )
    assert bad_email[0] == 2 and "invalid e-mail address" in bad_email[2]
    assert _invitation_page(client, token) == 200  # nothing was changed so far

    code, out, err = _run_cli(
        settings,
        "expire-invitation",
        "--invitation-id",
        str(invitation.id),
        "--firm-slug",
        "kovacs-tarsai",
        "--email",
        "meghivott@kovacs-tarsai.example",
    )
    assert code == 0, err
    assert f"Expired invitation {invitation.id} " in out and out.count("Expired invitation") == 1
    assert _invitation_page(client, token) == 404
    assert _invitation_page(client, other_token) == 200

    # A malformed id is refused by the argument parser (exit status 2 as well).
    with pytest.raises(SystemExit) as excinfo:
        cli.main(["expire-invitation", "--invitation-id", "not-a-uuid"], settings=settings)
    assert excinfo.value.code == 2


def test_expire_invitation_leaves_accepted_and_revoked_invitations_alone(settings, app, db):
    firm = make_firm(db, slug="kovacs-tarsai")
    accepted, _ = make_invitation(db, firm, email="elfogadta@kovacs-tarsai.example")
    revoked, _ = make_invitation(db, firm, email="visszavont@kovacs-tarsai.example")
    accepted.accepted_at = timeutils.utcnow()
    revoked.revoked_at = timeutils.utcnow()
    db.commit()
    before = {i.id: i.expires_at for i in (accepted, revoked)}
    for invitation in (accepted, revoked):
        by_id = _run_cli(settings, "expire-invitation", "--invitation-id", str(invitation.id))
        by_address = _run_cli(
            settings, "expire-invitation", "--firm-slug", "kovacs-tarsai", "--email", invitation.email
        )
        assert by_id[0] == by_address[0] == 2
        assert "no pending invitation matches" in by_id[2]
    db.expire_all()
    assert {i.id: db.get(Invitation, i.id).expires_at for i in (accepted, revoked)} == before
    assert db.scalars(select(AuditEvent).where(AuditEvent.action == "invitation.expired")).all() == []


# --------------------------------------------------------------------------- expire-lock (testing aid, FU-29)
WRONG_PASSWORD = "Rossz-Jelszo-2026-Teszt"


def _sign_in(client, email: str, password: str):
    return client.post("/api/auth/login", json={"email": email, "password": password})


def _lock_expired_events(db) -> list[AuditEvent]:
    return list(db.scalars(select(AuditEvent).where(AuditEvent.action == "user.lock_expired")))


def test_expire_lock_ends_the_lock_and_keeps_the_failure_count(settings, app, db, client, frozen_time):
    """The lock ends now and the count stays, so each further wrong password doubles the lock; the correct
    password then signs in and resets the count, and a lock that is not running cannot be ended."""
    firm = make_firm(db, slug="horvath-legal")
    user = make_user(db, firm, email="zarolt.ugyved@horvath-legal.example")
    for _ in range(5):
        assert _sign_in(client, user.email, WRONG_PASSWORD).status_code == 401
    locked = _sign_in(client, user.email, DEFAULT_PASSWORD)
    assert locked.status_code == 429 and locked.headers["Retry-After"] == str(15 * 60)

    code, out, err = _run_cli(settings, "expire-lock", "--email", " Zarolt.Ugyved@Horvath-Legal.example ")
    assert code == 0, err
    assert out.startswith(
        "Ended the sign-in lock of zarolt.ugyved@horvath-legal.example in firm horvath-legal (locked_until "
    )
    assert "failed_login_count 5 kept; testing aid" in out and err == ""
    db.expire_all()
    stored = db.get(User, user.id)
    assert timeutils.ensure_utc(stored.locked_until) == frozen_time.now  # ended now, as if it had run out
    assert stored.failed_login_count == 5
    (event,) = _lock_expired_events(db)
    assert (event.actor_user_id, event.firm_id, event.target_type, event.target_id) == (
        None,
        firm.id,
        "user",
        str(user.id),
    )
    assert event.details == {"failed_count": 5, "via": "cli"}

    # The next wrong password locks for twice as long (30 minutes), then 60 minutes after the next end.
    for failed_count, minutes in ((6, 30), (7, 60)):
        assert _sign_in(client, user.email, WRONG_PASSWORD).status_code == 401
        refused = _sign_in(client, user.email, DEFAULT_PASSWORD)
        assert refused.status_code == 429
        assert refused.json()["error"]["code"] == "too_many_attempts"
        assert refused.headers["Retry-After"] == str(minutes * 60)
        db.expire_all()
        assert db.get(User, user.id).failed_login_count == failed_count
        code, out, err = _run_cli(settings, "expire-lock", "--email", user.email)
        assert code == 0, err
        assert f"failed_login_count {failed_count} kept" in out

    # With the lock ended, the correct password signs in at once and resets the count.
    assert _sign_in(client, user.email, DEFAULT_PASSWORD).status_code == 200
    db.expire_all()
    stored = db.get(User, user.id)
    assert (stored.failed_login_count, stored.locked_until) == (0, None)
    assert [e.details["failed_count"] for e in _lock_expired_events(db)] == [5, 6, 7]
    locks = db.scalars(select(AuditEvent).where(AuditEvent.action == "auth.login.locked")).all()
    assert sorted(e.details["lock_seconds"] for e in locks) == [15 * 60, 30 * 60, 60 * 60]

    # Not locked any more: a further run changes nothing.
    code, out, err = _run_cli(settings, "expire-lock", "--email", user.email)
    assert (code, out) == (2, "")
    assert err.strip() == "error: the account is not locked (no running sign-in lock to end)"
    assert len(_lock_expired_events(db)) == 3


def test_expire_lock_refuses_an_unknown_address_and_an_account_that_is_not_locked(
    settings, app, db, frozen_time
):
    firm = make_firm(db, slug="kovacs-tarsai")
    never_locked = make_user(db, firm, email="soha@kovacs-tarsai.example")
    failing = make_user(db, firm, email="harom.hiba@kovacs-tarsai.example")
    failing.failed_login_count = 3  # failed sign-ins below the threshold: no lock yet
    ran_out = make_user(db, firm, email="lejart@kovacs-tarsai.example")
    ran_out.failed_login_count = 5
    ran_out.locked_until = frozen_time.now - timedelta(seconds=1)
    db.commit()

    unknown = _run_cli(settings, "expire-lock", "--email", "nincs.ilyen@kovacs-tarsai.example")
    assert unknown == (2, "", "error: no user with this e-mail address\n")
    invalid = _run_cli(settings, "expire-lock", "--email", "no-at-sign")
    assert invalid == (2, "", "error: invalid e-mail address\n")
    for user in (never_locked, failing, ran_out):
        code, out, err = _run_cli(settings, "expire-lock", "--email", user.email)
        assert (code, out) == (2, ""), user.email
        assert "the account is not locked" in err
    db.expire_all()
    assert [(u.failed_login_count, u.locked_until) for u in (never_locked, failing)] == [(0, None), (3, None)]
    stored = db.get(User, ran_out.id)
    assert stored.failed_login_count == 5
    assert timeutils.ensure_utc(stored.locked_until) == frozen_time.now - timedelta(seconds=1)
    assert _lock_expired_events(db) == []

    # The address is required (argparse, exit status 2 as well).
    with pytest.raises(SystemExit) as excinfo:
        cli.main(["expire-lock"], settings=settings)
    assert excinfo.value.code == 2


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
