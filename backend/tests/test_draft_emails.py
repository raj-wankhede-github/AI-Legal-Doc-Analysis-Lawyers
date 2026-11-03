"""The e-mail to the lawyer whose batch draft is ready or could not be finished (follow-up FU-8,
``services/draft_emails.py``): recipient, language, content, and that mail problems never touch the draft.

The mail server is the fake ``smtplib`` of ``tests/test_budget_alerts.py`` (never a real server).
"""

from __future__ import annotations

import logging
import re
import smtplib
from collections.abc import Callable

import pytest
from sqlalchemy import select

from tests.factories import make_document, run_jobs
from tests.test_budget_alerts import SMTP, FakeMailServer, install_fake_smtp
from tests.test_drafts_helpers import DraftingWorld, setup_drafting
from tests.test_drafts_jobs import PAGES, reload
from verdictum import jobs
from verdictum.config import Settings, override_settings
from verdictum.models import Draft, Job
from verdictum.services import draft_emails, drafting

BODY_TERMINATORS = {"hi": "।", "mr": ".", "en": ".", "hu": "."}


@pytest.fixture
def world(db) -> DraftingWorld:
    w = setup_drafting(db, sample_case=False)
    make_document(db, w.case, w.owner, pages=PAGES, filename="level.pdf")
    w.firm.ai_batch_drafting = True
    db.commit()
    return w


@pytest.fixture
def mail_server(monkeypatch: pytest.MonkeyPatch) -> FakeMailServer:
    return install_fake_smtp(monkeypatch)


@pytest.fixture
def mail_on(make_settings: Callable[..., Settings]) -> Settings:
    settings = make_settings(**SMTP)
    override_settings(settings)
    return settings


def new_draft(world: DraftingWorld, db, *, batch: bool = True) -> Draft:
    draft = drafting.create_draft(
        db,
        firm_id=world.firm.id,
        case=world.case,
        template=world.template("fizetesi_felszolitas"),
        user_id=world.editor.id,
        title="Fizetési felszólítás – Lakóház Beruházó Zrt. (bizalmas)",
        instructions=None,
        batch=batch,
    )
    db.commit()
    return draft


def queue_email(db, draft: Draft, outcome: str = "ready", user_id: str | None = None) -> Job:
    job = jobs.enqueue(
        db,
        firm_id=draft.firm_id,
        kind=drafting.DRAFT_EMAIL_JOB,
        payload={
            "draft_id": str(draft.id),
            "user_id": user_id or str(draft.created_by_id),
            "outcome": outcome,
        },
        case_id=draft.case_id,
        max_attempts=drafting.DRAFT_EMAIL_JOB_ATTEMPTS,
    )
    db.commit()
    return job


def reload_job(db, job: Job) -> Job:
    db.expire_all()
    stored = db.get(Job, job.id)
    assert stored is not None
    return stored


# --------------------------------------------------------------------------- end to end
def test_a_ready_batch_draft_is_mailed_once_to_the_lawyer_who_started_it(
    world, db, app, frozen_time, mail_on, mail_server, caplog
):
    world.editor.locale = "hu"
    db.commit()
    draft = new_draft(world, db)
    with caplog.at_level(logging.INFO):
        for _ in range(20):
            run_jobs(app)
            if reload(db, draft).generation_state != "running":
                break
            frozen_time.advance(seconds=61)
    assert reload(db, draft).current_version_no == 1
    [message] = mail_server.sent
    assert str(message["To"]) == world.editor.email
    assert str(message["Subject"]) == f"Verdictum: Elkészült a tervezete – {world.firm.name}"
    body = message.get_content()
    assert body.startswith(f"Tisztelt {world.editor.full_name}!")
    assert f"{mail_on.public_url}/cases/{world.case.id}/drafts/{draft.id}" in body
    assert "kötegelt módban, fél áron elkészült" in body
    # nothing of the case: no draft or case title, no client, no document text
    for private in (draft.title, world.case.title, "Lakóház", "Építő-Mester", "végszámla", "level.pdf"):
        assert private not in body and private not in str(message["Subject"])
    assert message["Auto-Submitted"] == "auto-generated"
    sent = [r for r in caplog.records if r.getMessage() == "draft_email.sent"]
    assert [(r.draft_id, r.user_id, r.outcome) for r in sent] == [
        (str(draft.id), str(world.editor.id), "ready")
    ]
    assert world.editor.email not in caplog.text and world.editor.full_name not in caplog.text
    assert run_jobs(app) == 0 and len(mail_server.sent) == 1  # once


def test_a_normal_draft_sends_no_email(world, db, app, mail_on, mail_server):
    new_draft(world, db, batch=False)
    run_jobs(app)
    assert mail_server.sent == []
    assert db.scalar(select(Job).where(Job.kind == drafting.DRAFT_EMAIL_JOB)) is None


# --------------------------------------------------------------------------- texts
@pytest.mark.parametrize("locale", ["en", "hu", "hi", "mr"])
@pytest.mark.parametrize("outcome", ["ready", "failed"])
def test_the_email_is_written_in_the_recipients_language(world, db, locale, outcome, mail_on):
    world.editor.locale = locale
    db.commit()
    draft = new_draft(world, db)
    subject, body = draft_emails.compose_email(draft, world.firm, world.editor, outcome, mail_on)
    texts = draft_emails.TEXTS[locale]
    title = texts.ready_title if outcome == "ready" else texts.failed_title
    assert subject == f"Verdictum: {title} – {world.firm.name}"
    main = texts.ready_text if outcome == "ready" else texts.failed_text
    date = draft.created_at.date().isoformat()
    assert main.format(date=date) in body
    # Hindi sentences end with the danda, Marathi (like English and Hungarian) with the full stop
    for text in (texts.ready_text, texts.failed_text, texts.privacy_note, texts.footer):
        assert text.endswith(BODY_TERMINATORS[locale]), (locale, text)
        if locale == "hi":
            assert not re.search(r"\.\s", text) and "।" in text
        if locale == "mr":
            assert "।" not in text
    assert draft_emails.draft_url(mail_on, draft) in body


def test_every_language_has_the_same_fields() -> None:
    assert set(draft_emails.TEXTS) == {"en", "hu", "hi", "mr"}
    for texts in draft_emails.TEXTS.values():
        assert "{name}" in texts.greeting
        assert "{date}" in texts.ready_text and "{date}" in texts.failed_text


# --------------------------------------------------------------------------- recipient
def test_the_creator_gets_it_when_the_requester_is_gone_and_nobody_when_both_are_inactive(
    world, db, app, mail_on, mail_server
):
    draft = new_draft(world, db)
    world.editor.is_active = False
    db.commit()
    queue_email(db, draft, user_id=str(world.editor.id))
    draft.created_by_id = world.owner.id  # e.g. created on the requester's behalf
    db.commit()
    run_jobs(app)
    assert mail_server.recipients() == [world.owner.email]

    world.owner.is_active = False
    db.commit()
    job = queue_email(db, draft, user_id=str(world.editor.id))
    run_jobs(app)
    assert reload_job(db, job).status == "succeeded" and len(mail_server.sent) == 1


def test_a_user_of_another_firm_is_never_mailed(world, db, app, mail_on, mail_server):
    other = setup_drafting(db, sample_case=False, firm_name="Horváth Legal Kft.")
    draft = new_draft(world, db)
    job = queue_email(db, draft, user_id=str(other.editor.id))  # a forged id: falls back to the creator
    draft.created_by_id = other.owner.id
    db.commit()
    run_jobs(app)
    assert reload_job(db, job).status == "succeeded"
    assert mail_server.sent == []


# --------------------------------------------------------------------------- e-mail off and mail problems
def test_nothing_is_sent_when_email_is_off(world, db, app, mail_server, caplog):
    draft = new_draft(world, db)
    job = queue_email(db, draft)
    with caplog.at_level(logging.INFO, logger="verdictum.services.draft_emails"):
        run_jobs(app)
    assert reload_job(db, job).status == "succeeded"
    assert mail_server.connections == [] and mail_server.sent == []
    assert "draft_email.email_off" in [r.getMessage() for r in caplog.records]


def test_a_mail_server_that_is_down_retries_the_email_and_leaves_the_draft_alone(
    world, db, app, frozen_time, mail_on, mail_server
):
    draft = new_draft(world, db)
    state_before = (reload(db, draft).generation_state, reload(db, draft).current_version_no)
    mail_server.connect_error = ConnectionRefusedError("refused")
    job = queue_email(db, draft)
    run_jobs(app)
    stored = reload_job(db, job)
    assert (stored.status, stored.attempts) == ("queued", 1)
    assert stored.last_error.startswith("smtp_unavailable")
    assert (reload(db, draft).generation_state, reload(db, draft).current_version_no) == state_before
    mail_server.connect_error = None
    frozen_time.advance(seconds=61)
    run_jobs(app)
    assert reload_job(db, job).status == "succeeded" and len(mail_server.sent) == 1


@pytest.mark.parametrize(
    ("setup", "code"),
    [("refuse", "smtp_recipient_refused"), ("auth", "smtp_auth_failed")],
)
def test_a_refused_email_fails_only_the_email_job(
    world, db, app, mail_on, mail_server, monkeypatch, setup, code
):
    draft = new_draft(world, db)
    if setup == "refuse":
        mail_server.refuse.add(world.editor.email)
    else:
        monkeypatch.setattr(
            smtplib.SMTP,
            "login",
            lambda self, user, password: (_ for _ in ()).throw(smtplib.SMTPAuthenticationError(535, b"no")),
        )
    job = queue_email(db, draft)
    run_jobs(app)
    stored = reload_job(db, job)
    assert stored.status == "failed" and stored.last_error.startswith(code)
    assert world.editor.email not in stored.last_error
    assert reload(db, draft).generation_state == "running"  # untouched (its own job is still queued)


def test_a_malformed_payload_fails_the_job(world, db, app, mail_on, mail_server):
    draft = new_draft(world, db)
    job = jobs.enqueue(db, firm_id=draft.firm_id, kind=drafting.DRAFT_EMAIL_JOB, payload={"draft_id": "x"})
    db.commit()
    run_jobs(app)
    stored = reload_job(db, job)
    assert stored.status == "failed" and stored.last_error.startswith("invalid_payload")
    assert mail_server.sent == []
