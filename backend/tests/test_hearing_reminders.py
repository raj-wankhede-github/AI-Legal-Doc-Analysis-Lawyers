"""E-mail reminders of hearings, the evening before and the morning of the day
(``services/hearing_reminders.py``; India profile).

When the worker queues them (from the reminder hour in Kolkata, for the next day, open cases only, India firms
only, never twice, again after a hearing moves), whom it mails (each active member who has the case in their
own calendar, FU-50, one e-mail per member and day), what the e-mail holds (time, court and court hall, links;
no case title, party or purpose), and how e-mail off, moved or deleted hearings and mail errors are handled.
The morning reminder (FU-51): from the firm's morning hour, today's hearings that have not started yet, its
own claim, switch and texts, the firm's own hours and switch, late and retried jobs and the CLI's
``--morning``. The mail server is the fake ``smtplib`` of ``tests/test_budget_alerts.py`` (never a real
server).
"""

from __future__ import annotations

import io
import logging
import smtplib
from collections.abc import Callable
from datetime import UTC, date, datetime, time

import pytest
from sqlalchemy import select

from tests.factories import make_case, make_user, put_in_calendar, run_jobs
from tests.fixtures.ingestion.builders import World, make_world
from tests.test_budget_alerts import SMTP, FakeMailServer, install_fake_smtp
from verdictum import cli, jobs
from verdictum.config import Settings, override_settings
from verdictum.models import AuditEvent, Case, Hearing, Job
from verdictum.services import hearing_reminders
from verdictum.services.hearing_reminders import (
    HEARING_REMINDER_JOB,
    MAX_HEARINGS_PER_JOB,
    MORNING_TEXTS,
    TEXTS,
    morning_reminder_day,
    queue_due_reminders,
    reminder_day,
)
from verdictum.worker import run_hearing_reminders

# 12:30 UTC = 18:00 in Kolkata on 2026-11-16: the reminders of 2026-11-17 are due.
DUE = datetime(2026, 11, 16, 12, 30, tzinfo=UTC)
TOMORROW = date(2026, 11, 17)


@pytest.fixture
def mail_server(monkeypatch: pytest.MonkeyPatch) -> FakeMailServer:
    return install_fake_smtp(monkeypatch)


@pytest.fixture
def mail_on(make_settings: Callable[..., Settings]) -> Settings:
    settings = make_settings(**SMTP)
    override_settings(settings)
    return settings


@pytest.fixture
def india(db, frozen_time) -> World:
    frozen_time.set(DUE)
    world = make_world(db, legal_profile="in")
    world.case.court_name = "Civil Judge Senior Division, Pune"
    world.case.court_hall = "4"
    world.case.title = "Shinde v. Kulkarni Builders (confidential)"
    db.commit()
    # Every member put the case into their own calendar (FU-50): the reminders follow the calendar.
    put_in_calendar(db, world.case, world.owner, world.editor, world.viewer)
    return world


def _hearing(db, case: Case, day: date = TOMORROW, at: time | None = None, **fields) -> Hearing:
    hearing = Hearing(
        firm_id=case.firm_id,
        case_id=case.id,
        hearing_date=day,
        hearing_time=at,
        created_by_id=case.created_by_id,
        **fields,
    )
    db.add(hearing)
    db.commit()
    return hearing


def _jobs(db) -> list[Job]:
    db.expire_all()
    return list(db.scalars(select(Job).where(Job.kind == HEARING_REMINDER_JOB).order_by(Job.created_at)))


def _queue(app, settings: Settings, now: datetime = DUE) -> int:
    return queue_due_reminders(app.state.session_factory, settings, now=now)


# --------------------------------------------------------------------------- when
@pytest.mark.parametrize(
    ("now", "expected"),
    [
        (datetime(2026, 11, 16, 12, 29, tzinfo=UTC), None),  # 17:59 in Kolkata
        (datetime(2026, 11, 16, 12, 30, tzinfo=UTC), TOMORROW),  # 18:00
        (datetime(2026, 11, 16, 18, 29, tzinfo=UTC), TOMORROW),  # 23:59
        (datetime(2026, 11, 16, 18, 30, tzinfo=UTC), None),  # 00:00 of the 17th: too early for the 18th
    ],
)
def test_the_reminder_day_is_tomorrow_in_kolkata_from_the_reminder_hour_on(now, expected):
    assert reminder_day("in", now, 18) == expected


def test_tomorrows_hearings_of_open_cases_are_queued_once_per_member(db, app, india, mail_on):
    # The evening pass alone: today's hearing below would get the morning reminder (FU-51, tested further
    # down).
    india.firm.hearing_morning_reminders = False
    db.commit()
    first = _hearing(db, india.case, at=time(10, 30))
    second = _hearing(db, india.case)
    _hearing(db, india.case, date(2026, 11, 18))  # the day after: not yet
    _hearing(db, india.case, date(2026, 11, 16))  # today: no evening reminder
    closed = make_case(db, india.firm, india.owner, status="closed")
    _hearing(db, closed, TOMORROW)
    india.viewer.is_active = False  # a deactivated member is not mailed
    db.commit()
    assert _queue(app, mail_on, DUE.replace(minute=29, hour=12)) == 0  # 17:59: too early
    assert _queue(app, mail_on) == 2
    queued = _jobs(db)
    assert sorted(job.payload["user_id"] for job in queued) == sorted(
        [str(india.owner.id), str(india.editor.id)]
    )
    for job in queued:
        assert job.payload["date"] == "2026-11-17"
        assert job.payload["queued_at"] == DUE.isoformat()
        assert sorted(job.payload["hearing_ids"]) == sorted([str(first.id), str(second.id)])
        assert job.firm_id == india.firm.id
    assert _queue(app, mail_on, DUE.replace(hour=15)) == 0  # later passes: nothing new
    assert len(_jobs(db)) == 2
    # a hearing added later that evening is queued by the next pass
    late = _hearing(db, india.case, at=time(11, 0))
    assert _queue(app, mail_on, DUE.replace(hour=16)) == 1
    assert [job.payload["hearing_ids"] for job in _jobs(db)[2:]] == [[str(late.id)]] * 2


def test_a_member_who_switched_the_reminders_off_gets_no_job(db, app, india, mail_on, mail_server):
    """FU-46: the hearing is claimed as usual; the member who switched the e-mails off gets no job."""
    india.editor.hearing_reminders = False
    db.commit()
    hearing = _hearing(db, india.case, at=time(10, 30))
    assert _queue(app, mail_on) == 1
    assert sorted(job.payload["user_id"] for job in _jobs(db)) == sorted(
        [str(india.owner.id), str(india.viewer.id)]
    )
    db.expire_all()
    assert db.get(Hearing, hearing.id).reminder_queued_at is not None
    run_jobs(app)
    assert sorted(mail_server.recipients()) == sorted([india.owner.email, india.viewer.email])
    # switched on again: from the next claim on (a moved or new hearing), not for the one claimed already
    india.editor.hearing_reminders = True
    db.commit()
    assert _queue(app, mail_on, DUE.replace(hour=15)) == 0
    _hearing(db, india.case, at=time(15, 0))
    assert _queue(app, mail_on, DUE.replace(hour=16)) == 1
    assert str(india.editor.id) in [job.payload["user_id"] for job in _jobs(db)[2:]]


def test_only_members_who_have_the_case_in_their_calendar_are_reminded(db, app, india, mail_on, mail_server):
    """FU-50: a member who has not added the case (or took it out) gets no job; one who takes it out after
    the jobs were queued gets no e-mail."""
    put_in_calendar(db, india.case, india.viewer, value=False)
    _hearing(db, india.case, at=time(10, 30))
    assert _queue(app, mail_on) == 1
    assert sorted(job.payload["user_id"] for job in _jobs(db)) == sorted(
        [str(india.owner.id), str(india.editor.id)]
    )
    put_in_calendar(db, india.case, india.editor, value=False)  # after queueing
    assert run_jobs(app) == 2
    assert mail_server.recipients() == [india.owner.email]


def test_a_member_who_switches_them_off_after_queueing_gets_no_email(
    db, app, india, mail_on, mail_server, caplog
):
    _hearing(db, india.case, at=time(10, 30))
    assert _queue(app, mail_on) == 1
    india.owner.hearing_reminders = False
    db.commit()
    with caplog.at_level(logging.INFO):
        assert run_jobs(app) == 3
    assert sorted(mail_server.recipients()) == sorted([india.editor.email, india.viewer.email])
    [skipped] = [r for r in caplog.records if r.getMessage() == "hearing_reminder.switched_off"]
    assert skipped.user_id == str(india.owner.id)
    assert india.owner.email not in caplog.text


def test_hungarian_firms_get_no_reminders(db, app, mail_on, frozen_time):
    world = make_world(db)
    _hearing(db, world.case, date(2026, 11, 17))
    # 18:00 in Budapest is 17:00 UTC; Hungarian firms have no hearing diary at any hour
    assert _queue(app, mail_on, datetime(2026, 11, 16, 20, 0, tzinfo=UTC)) == 0
    assert _jobs(db) == []


def test_nothing_is_queued_when_email_or_the_reminders_are_off(db, app, india, make_settings):
    _hearing(db, india.case)
    assert _queue(app, make_settings()) == 0  # e-mail off
    assert _queue(app, make_settings(**SMTP, hearing_reminders_enabled=False)) == 0
    db.expire_all()
    assert db.scalars(select(Hearing.reminder_queued_at)).all() == [None]  # still due once e-mail is on
    assert _queue(app, make_settings(**SMTP, hearing_reminder_hour=20)) == 0  # 18:00 < 20
    assert _queue(app, make_settings(**SMTP, hearing_reminder_hour=20), DUE.replace(hour=14, minute=31)) == 1


def test_a_moved_hearing_is_reminded_again_and_the_old_job_leaves_it_out(
    db, app, india, mail_on, mail_server, make_client
):
    from tests.factories import login

    hearing = _hearing(db, india.case, at=time(10, 30))
    assert _queue(app, mail_on) == 1
    client = make_client()
    login(client, india.owner)
    response = client.patch(
        f"/api/cases/{india.case.id}/hearings/{hearing.id}", json={"hearing_time": "14:00"}
    )
    assert response.status_code == 200
    assert run_jobs(app) == 3  # the queued jobs send nothing: the claim was cleared by the move
    assert mail_server.sent == []
    assert _queue(app, mail_on, DUE.replace(minute=45)) == 1
    run_jobs(app)
    assert len(mail_server.sent) == 3 and all("14:00" in m.get_content() for m in mail_server.sent)


def test_a_job_of_an_earlier_claim_never_sends_a_hearing_claimed_again(db, app, india, mail_on, mail_server):
    """The old jobs still wait when the hearing is moved and claimed again: only the new jobs send it."""
    hearing = _hearing(db, india.case, at=time(10, 30))
    assert _queue(app, mail_on) == 1  # jobs of the first claim, not run yet
    hearing.hearing_time = time(14, 0)
    hearing.reminder_queued_at = None  # what moving it through the API does
    db.commit()
    assert _queue(app, mail_on, DUE.replace(minute=45)) == 1  # the second claim
    assert len(_jobs(db)) == 6
    run_jobs(app)
    assert len(mail_server.sent) == 3  # one e-mail per member, from the second claim's jobs
    assert all("14:00" in m.get_content() and "10:30" not in m.get_content() for m in mail_server.sent)


def test_many_hearings_are_split_into_jobs_that_fit_the_payload_limit(db, app, india, mail_on):
    for _ in range(MAX_HEARINGS_PER_JOB + 1):
        db.add(
            Hearing(
                firm_id=india.firm.id,
                case_id=india.case.id,
                hearing_date=TOMORROW,
                created_by_id=india.owner.id,
            )
        )
    db.commit()
    assert _queue(app, mail_on) == MAX_HEARINGS_PER_JOB + 1
    owner_jobs = [job for job in _jobs(db) if job.payload["user_id"] == str(india.owner.id)]
    assert sorted(len(job.payload["hearing_ids"]) for job in owner_jobs) == [1, MAX_HEARINGS_PER_JOB]


def test_the_worker_pass_logs_a_failure_and_carries_on(app, mail_on, monkeypatch, caplog):
    def broken(*_args, **_kwargs):
        raise RuntimeError("database gone")

    monkeypatch.setattr("verdictum.worker.queue_due_reminders", broken)
    with caplog.at_level(logging.ERROR):
        assert run_hearing_reminders(app.state.session_factory, mail_on) == 0
    assert "hearing reminders failed" in caplog.text


# --------------------------------------------------------------------------- what
def test_each_member_gets_one_email_without_the_case_title(db, app, india, mail_on, mail_server, caplog):
    india.editor.locale = "en"
    db.commit()
    _hearing(db, india.case, at=time(10, 30), purpose="Cross-examination of PW-2 Suresh Shinde")
    _hearing(db, india.case)
    _queue(app, mail_on)
    with caplog.at_level(logging.INFO):
        run_jobs(app)
    assert sorted(mail_server.recipients()) == sorted(
        [india.owner.email, india.editor.email, india.viewer.email]
    )
    [message] = [m for m in mail_server.sent if str(m["To"]) == india.editor.email]
    assert str(message["Subject"]) == f"Verdictum: Hearings tomorrow, 2026-11-17 – {india.firm.name}"
    body = message.get_content()
    assert body.startswith(f"Hello {india.editor.full_name},")
    assert "These hearings of your cases in Verdictum are tomorrow, 2026-11-17:" in body
    lines = body.splitlines()
    first = lines.index("- time not set, Civil Judge Senior Division, Pune, court hall 4")
    assert lines[first + 2] == "- 10:30, Civil Judge Senior Division, Pune, court hall 4"
    assert f"{mail_on.public_url}/cases/{india.case.id}/hearings" in body
    assert f"{mail_on.public_url}/calendar" in body
    # how to stop them (FU-46): the sentence and the page, as the last lines
    assert lines[-2:] == [TEXTS["en"].opt_out, f"{mail_on.public_url}/account/security"]
    for private in ("Shinde", "Kulkarni", "Suresh", "Cross-examination", india.case.title):
        assert private not in body and private not in str(message["Subject"])
    sent = [r for r in caplog.records if r.getMessage() == "hearing_reminder.sent"]
    assert sorted(r.user_id for r in sent) == sorted(
        str(u.id) for u in (india.owner, india.editor, india.viewer)
    )
    assert all(r.hearings == 2 for r in sent)
    assert india.editor.email not in caplog.text and india.editor.full_name not in caplog.text
    assert run_jobs(app) == 0 and len(mail_server.sent) == 3


@pytest.mark.parametrize(
    ("locale", "greeting", "fragment"),
    [
        ("hu", "Tisztelt", "holnap, 2026-11-17 napon"),
        ("hi", "नमस्ते", "कल, 2026-11-17 को"),
        ("mr", "नमस्कार", "उद्या, 2026-11-17 रोजी"),
    ],
)
def test_the_email_is_written_in_the_members_language(
    db, app, india, mail_on, mail_server, locale, greeting, fragment
):
    for user in (india.owner, india.editor, india.viewer):
        user.locale = locale
    db.commit()
    _hearing(db, india.case, at=time(10, 30))
    _queue(app, mail_on)
    run_jobs(app)
    body = mail_server.sent[0].get_content()
    assert body.startswith(greeting) and fragment in body
    assert TEXTS[locale].privacy_note in body


def test_every_language_has_the_same_fields_and_its_own_full_stop() -> None:
    assert set(TEXTS) == {"en", "hu", "hi", "mr"}
    assert TEXTS["hi"].privacy_note.endswith("।") and TEXTS["hi"].footer.endswith("।")
    assert TEXTS["hi"].opt_out.endswith("।")
    assert TEXTS["mr"].privacy_note.endswith(".") and "।" not in "".join(vars(TEXTS["mr"]).values())
    assert TEXTS["mr"].opt_out.endswith(".")


def test_a_member_who_left_the_case_or_a_closed_case_gets_nothing(db, app, india, mail_on, mail_server):
    _hearing(db, india.case)
    _queue(app, mail_on)
    india.case.status = "closed"
    db.commit()
    run_jobs(app)
    assert mail_server.sent == []


def test_nothing_is_sent_when_email_is_turned_off_after_queueing(
    db, app, india, mail_on, mail_server, make_settings, caplog
):
    _hearing(db, india.case)
    _queue(app, mail_on)
    override_settings(make_settings())
    with caplog.at_level(logging.INFO):
        run_jobs(app)
    assert mail_server.sent == []
    assert "hearing_reminder.email_off" in caplog.text
    assert {job.status for job in _jobs(db)} == {"succeeded"}


def test_a_mail_server_that_is_down_retries_and_a_refused_address_fails_the_job(
    db, app, india, mail_on, mail_server
):
    _hearing(db, india.case)
    _queue(app, mail_on)
    mail_server.connect_error = smtplib.SMTPConnectError(421, b"busy")
    run_jobs(app)
    assert {(job.status, job.attempts) for job in _jobs(db)} == {("queued", 1)}
    mail_server.connect_error = None
    mail_server.refuse = {india.viewer.email}
    for job in _jobs(db):
        job.run_after = DUE
    db.commit()
    run_jobs(app)
    statuses = {job.payload["user_id"]: job.status for job in _jobs(db)}
    assert statuses[str(india.viewer.id)] == "failed"
    assert statuses[str(india.owner.id)] == statuses[str(india.editor.id)] == "succeeded"
    assert sorted(mail_server.recipients()) == sorted([india.owner.email, india.editor.email])


def test_a_malformed_payload_fails_the_job(db, app, india, mail_on, mail_server):
    valid = {"date": "2026-11-17", "user_id": str(india.owner.id), "queued_at": DUE.isoformat()}
    for payload in (
        {**valid},
        {**valid, "date": "x", "hearing_ids": [str(india.case.id)]},
        {**valid, "user_id": "x", "hearing_ids": [str(india.case.id)]},
        {**valid, "hearing_ids": ["x"]},
        {**valid, "queued_at": "yesterday", "hearing_ids": [str(india.case.id)]},
        {**valid, "reminder": "noon", "hearing_ids": [str(india.case.id)]},
    ):
        jobs.enqueue(db, firm_id=india.firm.id, kind=HEARING_REMINDER_JOB, payload=payload, max_attempts=1)
    db.commit()
    run_jobs(app)
    assert {(job.status, job.last_error.split(":")[0]) for job in _jobs(db)} == {
        ("failed", "invalid_payload")
    }
    assert mail_server.sent == []


def test_a_user_of_another_firm_in_the_payload_is_never_mailed(db, app, india, mail_on, mail_server):
    stranger = make_user(db, india.other_firm)
    hearing = _hearing(db, india.case)
    hearing.reminder_queued_at = DUE
    db.commit()
    jobs.enqueue(
        db,
        firm_id=india.firm.id,
        kind=HEARING_REMINDER_JOB,
        payload={
            "date": "2026-11-17",
            "user_id": str(stranger.id),
            "queued_at": DUE.isoformat(),
            "hearing_ids": [str(hearing.id)],
        },
    )
    db.commit()
    run_jobs(app)
    assert mail_server.sent == []


def test_the_handler_is_registered_with_the_worker() -> None:
    assert "verdictum.services.hearing_reminders" in jobs.HANDLER_MODULES
    jobs.load_handlers()
    assert jobs.get_registration(HEARING_REMINDER_JOB) is not None
    assert hearing_reminders.send_hearing_reminder is not None


# --------------------------------------------------------------------------- the CLI testing aid (FU-45)
def _run_cli(settings: Settings, *args: str) -> tuple[int, str, str]:
    out, err = io.StringIO(), io.StringIO()
    code = cli.main(list(args), settings=settings, stdout=out, stderr=err)
    return code, out.getvalue(), err.getvalue()


def test_the_cli_testing_aid_queues_tomorrows_reminders_before_the_reminder_hour(
    db, app, india, mail_on, mail_server, frozen_time
):
    """``queue-hearing-reminders`` claims and queues what the worker's pass would at 18:00, at any hour."""
    morning = datetime(2026, 11, 16, 5, 0, tzinfo=UTC)  # 10:30 in Kolkata: the worker's pass still waits
    frozen_time.set(morning)
    _hearing(db, india.case, at=time(10, 30))
    _hearing(db, india.case, date(2026, 11, 18))  # the day after tomorrow: not yet
    assert _queue(app, mail_on, morning) == 0
    slug = f" {india.firm.slug.upper()} "  # trimmed and lower-cased
    code, out, err = _run_cli(mail_on, "queue-hearing-reminders", "--firm-slug", slug)
    assert (code, err) == (0, "")
    assert out == (
        f"Queued the reminders of 1 hearing(s) on 2026-11-17 in firm {india.firm.slug} "
        "(the worker sends them; testing aid)\n"
    )
    queued = _jobs(db)
    assert len(queued) == 3 and {job.payload["date"] for job in queued} == {"2026-11-17"}
    assert run_jobs(app) == 3 and len(mail_server.sent) == 3
    # claimed once: a second run, and the worker's own pass at 18:00, queue nothing more
    assert _run_cli(mail_on, "queue-hearing-reminders", "--firm-slug", india.firm.slug)[1].startswith(
        "Queued the reminders of 0 hearing(s) on 2026-11-17"
    )
    assert _queue(app, mail_on) == 0 and len(_jobs(db)) == 3
    db.expire_all()
    assert db.scalars(select(AuditEvent).where(AuditEvent.action.like("hearing%"))).all() == []


def test_the_cli_testing_aid_refuses_what_would_send_nothing(db, app, india, mail_on, make_settings):
    _hearing(db, india.case)
    hungarian = make_world(db)
    no_diary = f"error: the legal profile of firm {hungarian.firm.slug} keeps no hearing diary"
    mail_off = "error: e-mail is off (VERDICTUM_SMTP_HOST is empty): no reminder would be sent"
    reminders_off = "error: hearing reminders are switched off (VERDICTUM_HEARING_REMINDERS_ENABLED=false)"
    for settings, slug, message in (
        (mail_on, "no-such-firm", "error: no firm with the slug 'no-such-firm'"),
        (mail_on, hungarian.firm.slug, no_diary),
        (make_settings(), india.firm.slug, mail_off),
        (make_settings(**SMTP, hearing_reminders_enabled=False), india.firm.slug, reminders_off),
    ):
        assert _run_cli(settings, "queue-hearing-reminders", "--firm-slug", slug) == (2, "", message + "\n")
    assert _jobs(db) == []
    db.expire_all()
    assert db.scalars(select(Hearing.reminder_queued_at)).all() == [None]
    with pytest.raises(SystemExit) as excinfo:  # the slug is required (argparse, exit status 2 as well)
        cli.main(["queue-hearing-reminders"], settings=mail_on)
    assert excinfo.value.code == 2


# --------------------------------------------------------------------------- the morning of the day (FU-51)
# 02:30 UTC = 08:00 in Kolkata on 2026-11-17: the morning reminders of that day are due.
MORNING = datetime(2026, 11, 17, 2, 30, tzinfo=UTC)


def _morning_jobs(db) -> list[Job]:
    return [job for job in _jobs(db) if job.payload.get("reminder") == "morning"]


@pytest.mark.parametrize(
    ("now", "expected"),
    [
        (datetime(2026, 11, 17, 2, 29, tzinfo=UTC), None),  # 07:59 in Kolkata
        (datetime(2026, 11, 17, 2, 30, tzinfo=UTC), TOMORROW),  # 08:00
        (datetime(2026, 11, 17, 18, 29, tzinfo=UTC), TOMORROW),  # 23:59: still that day
        (datetime(2026, 11, 17, 18, 30, tzinfo=UTC), None),  # 00:00 of the 18th: too early for the 18th
    ],
)
def test_the_morning_reminder_day_is_today_in_kolkata_from_the_morning_hour_on(now, expected):
    assert morning_reminder_day("in", now, 8) == expected


def test_todays_hearings_that_have_not_started_get_the_morning_reminder(db, app, india, mail_on, frozen_time):
    frozen_time.set(MORNING)
    untimed = _hearing(db, india.case)
    later = _hearing(db, india.case, at=time(10, 30), reminder_queued_at=DUE)  # reminded the evening before
    started = _hearing(db, india.case, at=time(7, 45))  # began before the morning pass
    _hearing(db, india.case, at=time(8, 0))  # begins right now: started as well
    _hearing(db, india.case, date(2026, 11, 18))  # tomorrow: the evening pass's
    closed = make_case(db, india.firm, india.owner, status="closed")
    put_in_calendar(db, closed, india.owner)
    _hearing(db, closed, TOMORROW)
    assert _queue(app, mail_on, MORNING.replace(minute=29)) == 0  # 07:59: too early
    assert _queue(app, mail_on, MORNING) == 2
    queued = _morning_jobs(db)
    assert sorted(job.payload["user_id"] for job in queued) == sorted(
        str(user.id) for user in (india.owner, india.editor, india.viewer)
    )
    for job in queued:
        assert (job.payload["date"], job.payload["queued_at"]) == ("2026-11-17", MORNING.isoformat())
        assert sorted(job.payload["hearing_ids"]) == sorted([str(untimed.id), str(later.id)])
    db.expire_all()
    assert db.get(Hearing, started.id).morning_reminder_queued_at is None  # never claimed
    assert db.get(Hearing, later.id).reminder_queued_at is not None  # the evening claim is its own
    assert _queue(app, mail_on, MORNING.replace(hour=4)) == 0  # later passes: nothing new
    # a hearing added later in the morning that has not started yet is picked up by the next pass
    noon = _hearing(db, india.case, at=time(12, 0))
    assert _queue(app, mail_on, MORNING.replace(hour=5)) == 1  # 10:30 in Kolkata
    assert [job.payload["hearing_ids"] for job in _morning_jobs(db)[3:]] == [[str(noon.id)]] * 3


def test_the_morning_email_lists_the_days_hearings_without_the_case_title(
    db, app, india, mail_on, mail_server, frozen_time
):
    frozen_time.set(MORNING)
    _hearing(db, india.case, at=time(10, 30), purpose="Cross-examination of PW-2 Suresh Shinde")
    _queue(app, mail_on, MORNING)
    assert run_jobs(app) == 3
    [message] = [m for m in mail_server.sent if str(m["To"]) == india.owner.email]
    assert str(message["Subject"]) == f"Verdictum: Hearings today, 2026-11-17 – {india.firm.name}"
    body = message.get_content()
    assert "These hearings of your cases in Verdictum are today, 2026-11-17:" in body
    assert "- 10:30, Civil Judge Senior Division, Pune, court hall 4" in body
    assert MORNING_TEXTS["en"].footer in body and TEXTS["en"].footer not in body
    assert body.splitlines()[-2:] == [TEXTS["en"].opt_out, f"{mail_on.public_url}/account/security"]
    for private in ("Shinde", "Kulkarni", "Cross-examination", india.case.title):
        assert private not in body and private not in str(message["Subject"])


@pytest.mark.parametrize(
    ("locale", "subject", "fragment"),
    [
        ("hu", "Mai tárgyalások, 2026-11-17", "ma, 2026-11-17 napon"),
        ("hi", "आज की सुनवाइयाँ, 2026-11-17", "आज, 2026-11-17 को"),
        ("mr", "आजच्या सुनावण्या, 2026-11-17", "आज, 2026-11-17 रोजी"),
    ],
)
def test_the_morning_email_is_written_in_the_members_language(
    db, app, india, mail_on, mail_server, frozen_time, locale, subject, fragment
):
    for user in (india.owner, india.editor, india.viewer):
        user.locale = locale
    db.commit()
    frozen_time.set(MORNING)
    _hearing(db, india.case, at=time(10, 30))
    _queue(app, mail_on, MORNING)
    run_jobs(app)
    message = mail_server.sent[0]
    assert str(message["Subject"]).startswith(f"Verdictum: {subject}")
    body = message.get_content()
    assert fragment in body and MORNING_TEXTS[locale].footer in body
    assert TEXTS[locale].footer not in body  # the evening footer ("the evening before") is not true here


def test_the_evening_email_keeps_its_own_texts():
    """The evening footer says the evening before; the morning one says the morning of the hearing."""
    assert "evening before" in TEXTS["en"].footer and "morning of a hearing" in MORNING_TEXTS["en"].footer
    assert "Hearings tomorrow" in TEXTS["en"].subject and "Hearings today" in MORNING_TEXTS["en"].subject


def test_every_morning_text_has_its_language_and_full_stop() -> None:
    assert set(MORNING_TEXTS) == set(TEXTS) == {"en", "hu", "hi", "mr"}
    assert MORNING_TEXTS["hi"].footer.endswith("।")
    marathi = "".join(vars(MORNING_TEXTS["mr"]).values())
    assert MORNING_TEXTS["mr"].footer.endswith(".") and "।" not in marathi
    # the formal address (आपण, आपल्या, आपल्याला), never तुम्ही or तू
    assert "आपल्या" in marathi and not any(word in marathi for word in ("तुम्ही", "तुमच", "तुम्हाला", "तू "))


def test_the_firms_own_hours_decide_and_the_morning_reminder_can_be_switched_off(db, app, india, mail_on):
    india.firm.hearing_reminder_hour = 20
    india.firm.hearing_morning_reminder_hour = 6
    db.commit()
    _hearing(db, india.case)  # tomorrow (the 17th)
    assert _queue(app, mail_on, DUE) == 0  # 18:00 < the firm's 20:00
    assert _queue(app, mail_on, DUE.replace(hour=14, minute=30)) == 1  # 20:00
    # the morning of the 17th: from the firm's 06:00, not the deployment's 08:00
    assert _queue(app, mail_on, datetime(2026, 11, 17, 0, 29, tzinfo=UTC)) == 0  # 05:59
    assert _queue(app, mail_on, datetime(2026, 11, 17, 0, 30, tzinfo=UTC)) == 1  # 06:00
    assert len(_morning_jobs(db)) == 3
    # switched off for the firm: the next day's hearing gets the evening reminder only
    india.firm.hearing_morning_reminders = False
    db.commit()
    _hearing(db, india.case, date(2026, 11, 18))
    assert _queue(app, mail_on, datetime(2026, 11, 17, 14, 30, tzinfo=UTC)) == 1  # 20:00 on the 17th
    assert _queue(app, mail_on, datetime(2026, 11, 18, 2, 30, tzinfo=UTC)) == 0  # 08:00 on the 18th
    assert len(_morning_jobs(db)) == 3


def test_each_reminder_follows_its_own_switch(db, app, india, mail_on, mail_server, frozen_time, caplog):
    """The morning switch (``users.hearing_reminders_morning``) and the evening one are independent; one
    switched off after the job was queued sends nothing."""
    india.owner.hearing_reminders = False  # evening off: the morning one still comes
    india.editor.hearing_reminders_morning = False
    db.commit()
    frozen_time.set(MORNING)
    _hearing(db, india.case, at=time(10, 30))
    assert _queue(app, mail_on, MORNING) == 1
    assert sorted(job.payload["user_id"] for job in _morning_jobs(db)) == sorted(
        [str(india.owner.id), str(india.viewer.id)]
    )
    india.viewer.hearing_reminders_morning = False  # after queueing
    db.commit()
    with caplog.at_level(logging.INFO):
        assert run_jobs(app) == 2
    assert mail_server.recipients() == [india.owner.email]
    [skipped] = [r for r in caplog.records if r.getMessage() == "hearing_reminder.switched_off"]
    assert (skipped.user_id, skipped.reminder) == (str(india.viewer.id), "morning")


def test_a_morning_job_leaves_out_what_has_started_and_sends_nothing_on_another_day(
    db, app, india, mail_on, mail_server, frozen_time, caplog
):
    """A morning job that runs late (the mail server was down, a retry) sends only the hearings still ahead,
    and nothing once the day is over; the firm switching the morning reminder off stops it too."""
    frozen_time.set(MORNING)
    _hearing(db, india.case)
    _hearing(db, india.case, at=time(10, 30))
    assert _queue(app, mail_on, MORNING) == 2
    mail_server.connect_error = smtplib.SMTPConnectError(421, b"busy")
    run_jobs(app)
    mail_server.connect_error = None
    frozen_time.set(MORNING.replace(hour=6))  # 11:30 in Kolkata: the 10:30 hearing has started
    for job in _jobs(db):
        job.run_after = MORNING
    db.commit()
    assert run_jobs(app) == 3
    assert len(mail_server.sent) == 3
    assert all("10:30" not in m.get_content() and "time not set" in m.get_content() for m in mail_server.sent)
    # the next day nothing of the 17th is sent any more
    _hearing(db, india.case, at=time(15, 0))
    assert _queue(app, mail_on, MORNING.replace(hour=6)) == 1
    frozen_time.set(datetime(2026, 11, 17, 18, 45, tzinfo=UTC))  # 00:15 on the 18th
    with caplog.at_level(logging.INFO):
        run_jobs(app)
    assert len(mail_server.sent) == 3
    assert "hearing_reminder.nothing_left" in caplog.text
    # switched off by the firm after queueing: nothing is sent
    frozen_time.set(MORNING.replace(hour=7))
    _hearing(db, india.case, at=time(16, 0))
    assert _queue(app, mail_on, MORNING.replace(hour=7)) == 1
    india.firm.hearing_morning_reminders = False
    db.commit()
    with caplog.at_level(logging.INFO):
        run_jobs(app)
    assert len(mail_server.sent) == 3
    assert "hearing_reminder.switched_off_by_firm" in caplog.text


def test_a_failed_morning_job_is_retried_by_an_administrator(
    db, app, india, mail_on, mail_server, frozen_time, make_client
):
    """``POST /api/admin/jobs/{id}/retry`` re-queues a reminder job unchanged (nothing to reset); a morning
    job then sends what is still ahead."""
    from tests.factories import login

    frozen_time.set(MORNING)
    _hearing(db, india.case, at=time(10, 30))
    _queue(app, mail_on, MORNING)
    mail_server.refuse = {india.owner.email}
    run_jobs(app)
    [failed] = [job for job in _morning_jobs(db) if job.status == "failed"]
    assert failed.payload["user_id"] == str(india.owner.id)
    mail_server.refuse = set()
    admin = make_client()
    login(admin, india.admin)
    response = admin.post(f"/api/admin/jobs/{failed.id}/retry")
    assert response.status_code == 202, response.text
    assert run_jobs(app) == 1
    assert mail_server.recipients()[-1] == india.owner.email
    assert "Hearings today, 2026-11-17" in str(mail_server.sent[-1]["Subject"])


def test_a_payload_without_a_reminder_is_an_evening_one(db, app, india, mail_on, mail_server):
    """Jobs queued before the morning reminder existed carry no ``reminder``: they stay evening reminders."""
    hearing = _hearing(db, india.case, at=time(10, 30))
    hearing.reminder_queued_at = DUE
    db.commit()
    jobs.enqueue(
        db,
        firm_id=india.firm.id,
        kind=HEARING_REMINDER_JOB,
        payload={
            "date": "2026-11-17",
            "user_id": str(india.owner.id),
            "queued_at": DUE.isoformat(),
            "hearing_ids": [str(hearing.id)],
        },
    )
    db.commit()
    run_jobs(app)
    [message] = mail_server.sent
    assert "Hearings tomorrow, 2026-11-17" in str(message["Subject"])


def test_the_cli_testing_aid_queues_the_morning_reminders_now(
    db, app, india, mail_on, mail_server, frozen_time, make_settings
):
    """``queue-hearing-reminders --morning``: today's hearings that have not started, before the morning hour;
    refused while the firm has switched the morning reminder off."""
    early = datetime(
        2026, 11, 17, 1, 0, tzinfo=UTC
    )  # 06:30 in Kolkata: the worker's morning pass still waits
    frozen_time.set(early)
    _hearing(db, india.case, at=time(10, 30))
    _hearing(db, india.case, at=time(6, 0))  # started already
    _hearing(db, india.case, date(2026, 11, 18))  # tomorrow: not with --morning
    assert _queue(app, mail_on, early) == 0
    code, out, err = _run_cli(mail_on, "queue-hearing-reminders", "--firm-slug", india.firm.slug, "--morning")
    assert (code, err) == (0, "")
    assert out == (
        f"Queued the morning reminders of 1 hearing(s) on 2026-11-17 in firm {india.firm.slug} "
        "(the worker sends them; testing aid)\n"
    )
    assert len(_morning_jobs(db)) == 3 and len(_jobs(db)) == 3
    assert run_jobs(app) == 3 and len(mail_server.sent) == 3
    assert _queue(app, mail_on, MORNING) == 0  # claimed once: the worker's own pass at 08:00 adds nothing
    india.firm.hearing_morning_reminders = False
    db.commit()
    code, out, err = _run_cli(mail_on, "queue-hearing-reminders", "--firm-slug", india.firm.slug, "--morning")
    assert (code, out) == (2, "")
    assert err == f"error: firm {india.firm.slug} has switched the morning reminder off (Admin > Settings)\n"
