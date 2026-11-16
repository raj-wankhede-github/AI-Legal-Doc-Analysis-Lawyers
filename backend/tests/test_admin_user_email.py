"""An administrator changes a user's sign-in address (FU-41): ``PATCH /api/admin/users/{id}`` with ``email``.

Normalised like an invitation, unique across firms (409 ``email_in_use``), the user's sessions ended (the
caller's current one kept when administrators change their own address), audited as ``user.email_changed``
with both addresses, and announced to both addresses by e-mail when e-mail is configured
(``services/email_change_notices.py``; the fake ``smtplib`` of ``tests/test_budget_alerts.py``).
"""

from __future__ import annotations

import json
import logging
import re
from collections.abc import Callable

import pytest
from sqlalchemy import select

from tests.factories import login, make_invitation, make_user, run_jobs
from tests.test_admin_support import World, audit_events, error_code, make_world
from tests.test_budget_alerts import SMTP, FakeMailServer, install_fake_smtp
from verdictum import jobs
from verdictum.config import Settings, override_settings
from verdictum.models import AuthSession, Job, User
from verdictum.services import email_change_notices as notices

NEW = "szabo.peter@uj-iroda.example.hu"


@pytest.fixture
def world(db, make_client) -> World:
    return make_world(db, make_client)


@pytest.fixture
def mail_server(monkeypatch: pytest.MonkeyPatch) -> FakeMailServer:
    return install_fake_smtp(monkeypatch)


@pytest.fixture
def mail_on(app, make_settings: Callable[..., Settings]) -> Settings:
    """E-mail on for the API (the app's settings) and for the worker (the process settings)."""
    settings = make_settings(**SMTP)
    app.state.settings = settings
    override_settings(settings)
    return settings


def _user(world: World, user: User) -> User:
    world.db.expire_all()
    fresh = world.db.get(User, user.id)
    assert fresh is not None
    return fresh


def _open_sessions(world: World, user: User) -> int:
    world.db.expire_all()
    rows = world.db.scalars(
        select(AuthSession).where(AuthSession.user_id == user.id, AuthSession.revoked_at.is_(None))
    )
    return len(list(rows))


def _notice_jobs(world: World) -> list[Job]:
    world.db.expire_all()
    return list(
        world.db.scalars(
            select(Job).where(Job.kind == notices.EMAIL_CHANGE_NOTICE_JOB).order_by(Job.created_at, Job.id)
        )
    )


def _patch(world: World, user: User, body: dict[str, object], client=None):
    return (client or world.admin_client).patch(f"/api/admin/users/{user.id}", json=body)


# --------------------------------------------------------------------------- the change
def test_an_admin_changes_a_users_address_and_ends_their_sessions(world, make_client):
    old = world.lawyer.email
    devices = [world.client(world.lawyer), make_client()]
    login(devices[1], world.lawyer)
    response = _patch(world, world.lawyer, {"email": "  Szabo.Peter@UJ-Iroda.Example.HU "})
    assert response.status_code == 200, response.text
    assert response.json()["email"] == NEW  # normalised like an invitation
    assert response.json()["active_sessions"] == 0
    assert _user(world, world.lawyer).email == NEW
    for device in devices:
        assert device.get("/api/auth/me").status_code == 401
    (event,) = audit_events(world.db, "user.email_changed")
    assert event.actor_user_id == world.admin.id
    assert (event.target_type, event.target_id) == ("user", str(world.lawyer.id))
    assert event.details == {"old_email": old, "new_email": NEW, "revoked_sessions": 2, "kept_current": False}
    # the new address signs in, the old one no longer does
    fresh = make_client()
    login(fresh, NEW)
    assert fresh.get("/api/auth/me").json()["email"] == NEW
    login(make_client(), old, expect_status=401)


def test_an_admin_may_change_their_own_address_and_keeps_this_session(world, make_client):
    other_device = make_client()
    login(other_device, world.admin)
    response = _patch(world, world.admin, {"email": "kovacs.anna@uj-iroda.example.hu"})
    assert response.status_code == 200, response.text
    assert response.json()["active_sessions"] == 1
    me = world.admin_client.get("/api/auth/me")
    assert me.status_code == 200 and me.json()["email"] == "kovacs.anna@uj-iroda.example.hu"
    assert world.admin_client.get("/api/admin/users").status_code == 200
    assert other_device.get("/api/auth/me").status_code == 401
    (event,) = audit_events(world.db, "user.email_changed")
    assert (event.details["revoked_sessions"], event.details["kept_current"]) == (1, True)


@pytest.mark.parametrize("taken_in", ["same_firm", "other_firm"])
def test_an_address_of_another_account_in_any_firm_is_refused(world, taken_in):
    firm = world.firm if taken_in == "same_firm" else world.other_firm
    taken = make_user(world.db, firm, email="foglalt@example.hu")
    client = world.client(world.lawyer)  # the lawyer is signed in and stays signed in
    old = world.lawyer.email
    response = _patch(world, world.lawyer, {"email": "FOGLALT@example.hu"})
    assert response.status_code == 409, response.text
    assert error_code(response) == "email_in_use"
    assert world.other_firm.name not in response.text and taken.full_name not in response.text
    assert _user(world, world.lawyer).email == old
    assert client.get("/api/auth/me").status_code == 200
    assert audit_events(world.db, "user.email_changed") == []


def test_the_same_address_changes_nothing(world):
    client = world.client(world.lawyer)
    response = _patch(world, world.lawyer, {"email": world.lawyer.email.upper()})
    assert response.status_code == 200
    assert client.get("/api/auth/me").status_code == 200
    assert audit_events(world.db, "user.email_changed") == []


def test_an_open_invitation_to_the_address_does_not_block_the_change(world):
    make_invitation(world.db, world.other_firm, email=NEW, invited_by=world.other_admin)
    assert _patch(world, world.lawyer, {"email": NEW}).status_code == 200
    assert _user(world, world.lawyer).email == NEW


def test_role_and_address_change_in_one_request(world):
    response = _patch(world, world.lawyer, {"role": "assistant", "email": NEW})
    assert response.status_code == 200, response.text
    assert (response.json()["role"], response.json()["email"]) == ("assistant", NEW)
    assert [e.details["field"] for e in audit_events(world.db, "user.updated")] == ["role"]
    assert len(audit_events(world.db, "user.email_changed")) == 1


def test_a_refused_role_change_leaves_the_address_unchanged(world):
    response = _patch(world, world.admin, {"role": "lawyer", "email": NEW})  # the only admin
    assert response.status_code == 409 and error_code(response) == "last_admin"
    assert _user(world, world.admin).email != NEW
    assert audit_events(world.db, "user.email_changed") == []


@pytest.mark.parametrize("bad", ["not-an-address", "a@b", "", "x" * 320 + "@example.hu", 7])
def test_an_invalid_address_is_a_validation_error(world, bad):
    response = _patch(world, world.lawyer, {"email": bad})
    assert response.status_code == 422, response.text
    assert error_code(response) == "validation_error"


def test_only_an_admin_of_the_same_firm_changes_an_address(world):
    old = world.lawyer.email
    for user in (world.lawyer, world.assistant):
        response = _patch(world, world.assistant, {"email": NEW}, client=world.client(user))
        assert response.status_code == 403 and error_code(response) == "forbidden"
    response = _patch(world, world.lawyer, {"email": NEW}, client=world.client(world.other_admin))
    assert response.status_code == 404 and error_code(response) == "not_found"
    world.admin_client.auto_csrf = False
    response = _patch(world, world.lawyer, {"email": NEW})
    assert response.status_code == 403 and error_code(response) == "csrf_failed"
    assert _user(world, world.lawyer).email == old
    assert audit_events(world.db, "user.email_changed") == []


# --------------------------------------------------------------------------- the notices
def test_both_addresses_get_a_notice_in_the_users_language(world, app, mail_on, mail_server, caplog):
    old = world.lawyer.email
    world.lawyer.locale = "hu"
    world.db.commit()
    assert _patch(world, world.lawyer, {"email": NEW}).status_code == 200
    queued = _notice_jobs(world)
    # Both jobs are queued in one transaction: on PostgreSQL they share `created_at`, so their order is open.
    assert sorted(j.payload["to"] for j in queued) == ["new", "old"]
    for job in queued:  # ids only: no address in the job queue
        assert "@" not in json.dumps(job.payload) and job.case_id is None
    with caplog.at_level(logging.INFO, logger="verdictum.services.email_change_notices"):
        assert run_jobs(app) == 2
    assert sorted(mail_server.recipients()) == sorted([old, NEW])
    by_to = {str(m["To"]): m for m in mail_server.sent}
    texts = notices.TEXTS["hu"]
    for message in by_to.values():
        assert str(message["Subject"]) == f"Verdictum: {texts.title} – {world.firm.name}"
        assert message["Auto-Submitted"] == "auto-generated"
        body = message.get_content()
        assert body.startswith(f"Tisztelt {world.lawyer.full_name}!")
        assert f"{mail_on.public_url}/login" in body
    assert f"módosította: {NEW}." in by_to[old].get_content()
    assert "Jelszava és kétlépcsős azonosítása nem változott." in by_to[NEW].get_content()
    sent = [r for r in caplog.records if r.getMessage() == "email_change_notice.sent"]
    assert sorted(r.to for r in sent) == ["new", "old"]
    assert old not in caplog.text and NEW not in caplog.text and world.lawyer.full_name not in caplog.text
    assert run_jobs(app) == 0 and len(mail_server.sent) == 2  # once each


def test_no_notice_is_queued_while_email_is_off(world, app, mail_server):
    assert _patch(world, world.lawyer, {"email": NEW}).status_code == 200
    assert _notice_jobs(world) == []
    run_jobs(app)
    assert mail_server.connections == []


def test_a_refused_notice_fails_only_its_job_and_keeps_the_change(world, app, mail_on, mail_server):
    old = world.lawyer.email
    mail_server.refuse.add(NEW)
    assert _patch(world, world.lawyer, {"email": NEW}).status_code == 200
    run_jobs(app)
    by_to = {j.payload["to"]: j for j in _notice_jobs(world)}
    assert by_to["old"].status == "succeeded"
    assert by_to["new"].status == "failed" and by_to["new"].last_error.startswith("smtp_recipient_refused")
    assert NEW not in by_to["new"].last_error
    assert mail_server.recipients() == [old]
    assert _user(world, world.lawyer).email == NEW


def test_a_mail_server_that_is_down_retries_the_notice(world, app, frozen_time, mail_on, mail_server):
    mail_server.connect_error = ConnectionRefusedError("refused")
    assert _patch(world, world.lawyer, {"email": NEW}).status_code == 200
    run_jobs(app)
    assert {(j.status, j.attempts) for j in _notice_jobs(world)} == {("queued", 1)}
    mail_server.connect_error = None
    frozen_time.advance(seconds=61)
    run_jobs(app)
    assert {j.status for j in _notice_jobs(world)} == {"succeeded"} and len(mail_server.sent) == 2


def test_a_notice_job_reads_only_its_own_firms_audit_event(world, app, mail_on, mail_server):
    assert _patch(world, world.lawyer, {"email": NEW}).status_code == 200
    (event,) = audit_events(world.db, "user.email_changed")
    forged = jobs.enqueue(
        world.db,
        firm_id=world.other_firm.id,
        kind=notices.EMAIL_CHANGE_NOTICE_JOB,
        payload={"audit_event_id": str(event.id), "to": "new"},
    )
    malformed = jobs.enqueue(
        world.db, firm_id=world.firm.id, kind=notices.EMAIL_CHANGE_NOTICE_JOB, payload={"to": "elsewhere"}
    )
    world.db.commit()
    run_jobs(app)
    world.db.expire_all()
    assert world.db.get(Job, forged.id).status == "succeeded"  # nothing found in its firm: nothing sent
    stored = world.db.get(Job, malformed.id)
    assert stored.status == "failed" and stored.last_error.startswith("invalid_payload")
    assert len(mail_server.sent) == 2  # only the two real notices


@pytest.mark.parametrize("locale", ["en", "hu", "hi", "mr"])
def test_the_notice_texts_of_every_language(world, mail_on, locale):
    assert _patch(world, world.lawyer, {"email": NEW}).status_code == 200
    (event,) = audit_events(world.db, "user.email_changed")
    lawyer = _user(world, world.lawyer)
    lawyer.locale = locale
    texts = notices.TEXTS[locale]
    for recipient in notices.RECIPIENTS:
        to, subject, body = notices.compose_notice(event, world.firm, lawyer, recipient, mail_on)
        assert to == (event.details["old_email"] if recipient == "old" else NEW)
        assert subject == f"Verdictum: {texts.title} – {world.firm.name}"
        assert texts.unexpected_note in body and world.firm.name in body
    assert "{new_email}" in texts.old_text and "{date}" in texts.old_text and "{date}" in texts.new_text
    for text in (texts.old_text, texts.new_text, texts.unexpected_note, texts.footer):
        if locale == "hi":
            assert text.endswith("।") and not re.search(r"\.\s", text.replace("{new_email}.", "")), text
        else:
            assert text.endswith("."), text
        if locale == "mr":
            assert "।" not in text


def test_the_worker_loads_the_notice_handler():
    assert "verdictum.services.email_change_notices" in jobs.HANDLER_MODULES
