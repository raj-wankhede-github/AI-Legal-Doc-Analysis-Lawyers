"""AI budget alerts (follow-up FU-2): one alert, audit entry and e-mail job per firm, UTC month and threshold.

``services.usage.record_usage`` records the moment a firm first reaches 90% and 100% of its monthly AI budget
(``firm_budget_alerts``, ``firm.ai_budget_threshold_reached``) and queues ``budget_alert.email``;
``services.budget_alerts`` sends it to the firm's active administrators in their own interface language. The
mail server is a fake ``smtplib.SMTP`` (never a real server); costs come from the price table, not from API
calls. The concurrent case on PostgreSQL is in ``test_postgres_budget_alerts.py``.
"""

from __future__ import annotations

import logging
import re
import smtplib
import uuid
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, date, datetime
from decimal import Decimal
from email.message import EmailMessage
from typing import Any

import pytest
from fastapi import FastAPI
from sqlalchemy import select
from sqlalchemy.orm import Session

from tests.conftest import ApiClient, FrozenClock
from tests.factories import login, make_firm, make_user, run_jobs
from verdictum import jobs
from verdictum.ai.provider import LLMUsage
from verdictum.config import Settings, override_settings
from verdictum.models import AIUsage, AuditEvent, Firm, FirmBudgetAlert, Job, User
from verdictum.services import budget_alerts, mail, usage
from verdictum.services.usage import (
    BUDGET_ALERT_ACTION,
    BUDGET_ALERT_JOB,
    claim_budget_alert,
    record_usage,
    thresholds_reached,
)

NBSP = " "
SMTP = {
    "smtp_host": "smtp.example.test",
    "smtp_port": 587,
    "smtp_username": "verdictum",
    "smtp_password": "smtp-Pw-never-logged-7c1",
    "smtp_from": "Verdictum <noreply@verdictum.example.test>",
}


# --------------------------------------------------------------------------- helpers
def spend(db: Session, firm: Firm, dollars: str, *, user: User | None = None, commit: bool = True) -> AIUsage:
    """Record one Claude Opus 5.5 call that costs exactly ``dollars`` (US$4 per million input tokens)."""
    tokens = int(Decimal(dollars) * 250_000)
    row = record_usage(
        db,
        firm_id=firm.id,
        user_id=user.id if user else None,
        case_id=None,
        purpose="qa",
        usage=LLMUsage(
            provider="anthropic",
            model="claude-opus-5-5",
            input_tokens=tokens,
            output_tokens=0,
            cache_creation_input_tokens=0,
            cache_read_input_tokens=0,
            latency_ms=1,
            request_id=None,
            stop_reason="end_turn",
        ),
        status="ok",
    )
    assert row.cost_usd == Decimal(dollars)
    if commit:
        db.commit()
    return row


def alerts(db: Session, firm: Firm) -> list[FirmBudgetAlert]:
    db.expire_all()
    return list(
        db.scalars(
            select(FirmBudgetAlert)
            .where(FirmBudgetAlert.firm_id == firm.id)
            .order_by(FirmBudgetAlert.month, FirmBudgetAlert.threshold)
        )
    )


def alert_events(db: Session, firm: Firm) -> list[AuditEvent]:
    return list(
        db.scalars(
            select(AuditEvent)
            .where(AuditEvent.firm_id == firm.id, AuditEvent.action == BUDGET_ALERT_ACTION)
            .order_by(AuditEvent.created_at, AuditEvent.id)
        )
    )


def alert_jobs(db: Session, firm: Firm) -> list[Job]:
    return list(
        db.scalars(
            select(Job).where(Job.firm_id == firm.id, Job.kind == BUDGET_ALERT_JOB).order_by(Job.created_at)
        )
    )


@dataclass
class FakeMailServer:
    """What the fake ``smtplib`` clients saw. ``refuse``: addresses answered with 550."""

    sent: list[EmailMessage] = field(default_factory=list)
    connections: list[dict[str, Any]] = field(default_factory=list)
    logins: list[tuple[str, str]] = field(default_factory=list)
    starttls: int = 0
    quits: int = 0
    connect_error: BaseException | None = None
    refuse: set[str] = field(default_factory=set)
    disconnect_after: int | None = None

    def recipients(self) -> list[str]:
        return [str(message["To"]) for message in self.sent]


def install_fake_smtp(monkeypatch: pytest.MonkeyPatch) -> FakeMailServer:
    """Replace ``smtplib.SMTP`` and ``smtplib.SMTP_SSL`` by fakes that record into the returned server."""
    server = FakeMailServer()

    class FakeSMTP:
        def __init__(self, host: str = "", port: int = 0, *args: Any, **kwargs: Any) -> None:
            server.connections.append(
                {
                    "host": host,
                    "port": port,
                    "timeout": kwargs.get("timeout"),
                    "implicit_tls": isinstance(self, FakeSMTPSSL),
                }
            )
            if server.connect_error is not None:
                raise server.connect_error

        def starttls(self, *, context: Any = None) -> None:
            server.starttls += 1

        def login(self, user: str, password: str) -> None:
            server.logins.append((user, password))

        def send_message(self, message: EmailMessage) -> dict[str, Any]:
            to = str(message["To"])
            if to in server.refuse:
                raise smtplib.SMTPRecipientsRefused({to: (550, b"5.1.1 <" + to.encode() + b"> unknown")})
            if server.disconnect_after is not None and len(server.sent) >= server.disconnect_after:
                raise smtplib.SMTPServerDisconnected("Connection unexpectedly closed")
            server.sent.append(message)
            return {}

        def quit(self) -> None:
            server.quits += 1

        def close(self) -> None:
            pass

    class FakeSMTPSSL(FakeSMTP):
        pass

    monkeypatch.setattr(smtplib, "SMTP", FakeSMTP)
    monkeypatch.setattr(smtplib, "SMTP_SSL", FakeSMTPSSL)
    return server


@pytest.fixture
def mail_server(monkeypatch: pytest.MonkeyPatch) -> FakeMailServer:
    return install_fake_smtp(monkeypatch)


@pytest.fixture
def mail_on(make_settings: Callable[..., Settings]) -> Settings:
    """The test settings with e-mail switched on (the handler reads them through ``get_settings``)."""
    settings = make_settings(**SMTP)
    override_settings(settings)
    return settings


# --------------------------------------------------------------------------- the rule
@pytest.mark.parametrize(
    ("spent", "budget", "expected"),
    [
        ("89.99", "100", []),
        ("90", "100", [90]),
        ("99.999999", "100", [90]),
        ("100", "100", [90, 100]),
        ("250", "100", [90, 100]),
        ("0.45", "0.50", [90]),
    ],
)
def test_thresholds_reached(spent: str, budget: str, expected: list[int]) -> None:
    assert thresholds_reached(Decimal(spent), Decimal(budget)) == expected


# --------------------------------------------------------------------------- recording
def test_crossing_90_then_100_records_two_alerts_audit_entries_and_jobs(
    db: Session, frozen_time: FrozenClock
) -> None:
    firm = make_firm(db, monthly_ai_budget_usd=Decimal("100.00"))
    lawyer = make_user(db, firm, role="lawyer")
    spend(db, firm, "50", user=lawyer)
    spend(db, firm, "39.99", user=lawyer)
    assert alerts(db, firm) == []

    row = spend(db, firm, "0.51", user=lawyer)  # 90.50 of 100
    [nearly] = alerts(db, firm)
    assert (nearly.month, nearly.threshold, nearly.email_status) == (date(2026, 3, 1), 90, "pending")
    assert (nearly.budget_usd, nearly.spent_usd) == (Decimal("100.00"), Decimal("90.500000"))
    assert (nearly.emailed_at, nearly.emailed_user_ids) == (None, None)
    [event] = alert_events(db, firm)
    assert event.actor_user_id is None  # a system event, not the lawyer's action
    assert (event.target_type, event.target_id, event.case_id) == ("firm", str(firm.id), None)
    assert event.details == {
        "threshold": 90,
        "month": "2026-03",
        "budget_usd": "100.00",
        "spent_usd": "90.500000",
        "alert_id": str(nearly.id),
        "usage_id": str(row.id),
    }
    [job] = alert_jobs(db, firm)
    assert (job.status, job.payload, job.max_attempts, job.case_id) == (
        "queued",
        {"alert_id": str(nearly.id)},
        5,
        None,
    )

    spend(db, firm, "5", user=lawyer)  # 95.50: nothing new
    assert len(alerts(db, firm)) == 1

    spend(db, firm, "4.50", user=lawyer)  # exactly 100.00
    assert [(a.threshold, a.spent_usd) for a in alerts(db, firm)] == [
        (90, Decimal("90.500000")),
        (100, Decimal("100.000000")),
    ]
    assert sorted(e.details["threshold"] for e in alert_events(db, firm)) == [90, 100]  # type: ignore[index]
    assert len(alert_jobs(db, firm)) == 2

    # More usage in the same month (requests admitted before the budget ran out) records nothing more.
    spend(db, firm, "3")
    spend(db, firm, "0.01")
    assert (len(alerts(db, firm)), len(alert_events(db, firm)), len(alert_jobs(db, firm))) == (2, 2, 2)


def test_next_month_starts_again(db: Session, frozen_time: FrozenClock) -> None:
    firm = make_firm(db, monthly_ai_budget_usd=Decimal("10.00"))
    spend(db, firm, "10")
    frozen_time.set(datetime(2026, 4, 1, 0, 0, 1, tzinfo=UTC))
    spend(db, firm, "8.99")
    assert [(a.month, a.threshold) for a in alerts(db, firm)] == [
        (date(2026, 3, 1), 90),
        (date(2026, 3, 1), 100),
    ]
    spend(db, firm, "0.01")  # 9.00 of 10 in April
    assert [(a.month, a.threshold) for a in alerts(db, firm)] == [
        (date(2026, 3, 1), 90),
        (date(2026, 3, 1), 100),
        (date(2026, 4, 1), 90),
    ]
    months = sorted(e.details["month"] for e in alert_events(db, firm))  # type: ignore[index]
    assert months == ["2026-03", "2026-03", "2026-04"]


def test_a_jump_past_both_thresholds_records_both_at_once(db: Session, frozen_time: FrozenClock) -> None:
    firm = make_firm(db, monthly_ai_budget_usd=Decimal("1.00"))
    spend(db, firm, "0.80")
    spend(db, firm, "0.40")
    assert [(a.threshold, a.spent_usd) for a in alerts(db, firm)] == [
        (90, Decimal("1.200000")),
        (100, Decimal("1.200000")),
    ]
    assert len(alert_events(db, firm)) == len(alert_jobs(db, firm)) == 2


@pytest.mark.parametrize("budget", [None, Decimal("0")])
def test_no_alert_without_budget_or_with_ai_switched_off(
    db: Session, frozen_time: FrozenClock, budget: Decimal | None
) -> None:
    firm = make_firm(db, monthly_ai_budget_usd=budget)
    spend(db, firm, "500")
    assert (alerts(db, firm), alert_events(db, firm), alert_jobs(db, firm)) == ([], [], [])


def test_calls_that_cost_nothing_do_not_check(db: Session, frozen_time: FrozenClock) -> None:
    firm = make_firm(db, monthly_ai_budget_usd=Decimal("0.01"))
    record_usage(
        db,
        firm_id=firm.id,
        user_id=None,
        case_id=None,
        purpose="qa",
        usage=LLMUsage.empty("demo", "demo-offline"),
        status="ok",
    )
    record_usage(db, firm_id=firm.id, user_id=None, case_id=None, purpose="qa", usage=None, status="error")
    db.commit()
    assert alerts(db, firm) == []


def test_other_firms_are_not_affected(db: Session, frozen_time: FrozenClock) -> None:
    firm = make_firm(db, monthly_ai_budget_usd=Decimal("10.00"))
    other = make_firm(db, monthly_ai_budget_usd=Decimal("10.00"))
    spend(db, other, "8")
    spend(db, firm, "9")
    assert [a.threshold for a in alerts(db, firm)] == [90]
    assert alerts(db, other) == []


def test_a_budget_raised_in_the_month_does_not_alert_twice(db: Session, frozen_time: FrozenClock) -> None:
    firm = make_firm(db, monthly_ai_budget_usd=Decimal("10.00"))
    spend(db, firm, "10")
    firm.monthly_ai_budget_usd = Decimal("20.00")
    db.commit()
    spend(db, firm, "10")  # 20 of 20: the 100% alert of this month exists already
    assert [(a.threshold, a.budget_usd) for a in alerts(db, firm)] == [
        (90, Decimal("10.00")),
        (100, Decimal("10.00")),
    ]


def test_the_alert_is_part_of_the_callers_transaction(db: Session, frozen_time: FrozenClock) -> None:
    firm = make_firm(db, monthly_ai_budget_usd=Decimal("1.00"))
    spend(db, firm, "1", commit=False)
    db.rollback()  # e.g. the request failed after recording its usage
    assert (alerts(db, firm), alert_events(db, firm), alert_jobs(db, firm)) == ([], [], [])
    assert list(db.scalars(select(AIUsage).where(AIUsage.firm_id == firm.id))) == []


def test_a_failing_check_keeps_the_usage_row_and_logs_without_amounts(
    db: Session, frozen_time: FrozenClock, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    firm = make_firm(db, monthly_ai_budget_usd=Decimal("1.00"))

    def broken(*args: Any, **kwargs: Any) -> uuid.UUID | None:
        raise RuntimeError("simulated failure 1.000000")

    original = usage.claim_budget_alert
    monkeypatch.setattr(usage, "claim_budget_alert", broken)
    with caplog.at_level(logging.ERROR, logger="verdictum.services.usage"):
        row = spend(db, firm, "1")
    stored = db.get(AIUsage, row.id)
    assert stored is not None and stored.cost_usd == Decimal("1.000000")
    assert alerts(db, firm) == []
    [record] = [r for r in caplog.records if r.getMessage() == "ai_budget.threshold_check_failed"]
    assert record.levelno == logging.ERROR
    assert (record.firm_id, record.usage_id, record.error_type) == (str(firm.id), str(row.id), "RuntimeError")  # type: ignore[attr-defined]

    monkeypatch.setattr(usage, "claim_budget_alert", original)
    spend(db, firm, "0.01")  # the next charged call catches up
    assert [a.threshold for a in alerts(db, firm)] == [90, 100]


def test_claiming_an_existing_alert_returns_none(app: FastAPI, db: Session, frozen_time: FrozenClock) -> None:
    firm = make_firm(db, monthly_ai_budget_usd=Decimal("1.00"))
    values = {
        "firm_id": firm.id,
        "month": date(2026, 3, 1),
        "threshold": 100,
        "budget": Decimal("1.00"),
        "spent": Decimal("1.2"),
    }
    first: Session = app.state.session_factory()
    second: Session = app.state.session_factory()
    try:
        created = claim_budget_alert(first, **values)  # type: ignore[arg-type]
        assert created is not None
        first.commit()
        assert claim_budget_alert(second, **values) is None  # type: ignore[arg-type]
        second.commit()
    finally:
        first.close()
        second.close()
    assert [a.id for a in alerts(db, firm)] == [created]


def test_the_audit_log_shows_the_alert_to_the_firms_admin_only(
    db: Session, frozen_time: FrozenClock, make_client: Callable[..., ApiClient]
) -> None:
    firm = make_firm(db, monthly_ai_budget_usd=Decimal("1.00"))
    admin = make_user(db, firm, role="admin")
    other = make_firm(db)
    other_admin = make_user(db, other, role="admin")
    spend(db, firm, "1")
    client = make_client()
    login(client, admin)
    body = client.get("/api/admin/audit", params={"action": BUDGET_ALERT_ACTION}).json()
    assert sorted((item["action"], item["details"]["threshold"]) for item in body["items"]) == [
        (BUDGET_ALERT_ACTION, 90),
        (BUDGET_ALERT_ACTION, 100),
    ]
    assert all(item["actor"] is None for item in body["items"])
    other_client = make_client()
    login(other_client, other_admin)
    assert other_client.get("/api/admin/audit", params={"action": BUDGET_ALERT_ACTION}).json()["total"] == 0


# --------------------------------------------------------------------------- money as the interface shows it
@pytest.mark.parametrize(
    ("usd", "expected"),
    [
        ("0", f"0,00{NBSP}USD"),
        ("22.294", f"22,29{NBSP}USD"),
        ("1234.5", f"1234,50{NBSP}USD"),  # Intl leaves four digits ungrouped in Hungarian
        ("12345.678", f"12{NBSP}345,68{NBSP}USD"),
        ("1234567.5", f"1{NBSP}234{NBSP}567,50{NBSP}USD"),
    ],
)
def test_hungarian_usd_format_matches_the_interface(usd: str, expected: str) -> None:
    # Expected values: Intl.NumberFormat('hu-HU', {style: 'currency', currency: 'USD'}) in Node 24.
    assert budget_alerts.format_money(Decimal(usd), "hu", Decimal("95.95")) == expected


@pytest.mark.parametrize(
    ("usd", "expected"),
    [
        ("0", "₹0.00"),
        ("0.5", "₹47.98"),  # 47.975 rounds half up, as Intl does
        ("22.294", "₹2,139.11"),
        ("1234.5", "₹1,18,450.28"),
        ("12345.678", "₹11,84,567.80"),
        ("1234567.5", "₹11,84,56,751.63"),
    ],
)
@pytest.mark.parametrize("language", ["en", "hi", "mr"])
def test_rupee_format_matches_the_interface(usd: str, expected: str, language: str) -> None:
    # Expected values: Intl.NumberFormat('en-IN', {style: 'currency', currency: 'INR'}) of usd x 95.95.
    assert budget_alerts.format_money(Decimal(usd), language, Decimal("95.95")) == expected


@pytest.mark.parametrize(
    ("rate", "expected"),
    [("95.95", "₹95.95"), ("88.1234", "₹88.1234"), ("88.1", "₹88.10"), ("1000", "₹1,000.00")],
)
def test_rate_format_matches_the_interface(rate: str, expected: str) -> None:
    assert budget_alerts.format_rate(Decimal(rate)) == expected


# --------------------------------------------------------------------------- the e-mail job
@dataclass
class AlertFirm:
    firm: Firm
    admins: dict[str, User]  # by locale
    lawyer: User
    inactive_admin: User
    other_admin: User


@pytest.fixture
def alert_firm(db: Session) -> AlertFirm:
    firm = make_firm(db, name="Kovács & Társai Ügyvédi Iroda", monthly_ai_budget_usd=Decimal("100.00"))
    admins = {
        locale: make_user(db, firm, role="admin", locale=locale, full_name=name)
        for locale, name in (
            ("hu", "Dr. Kovács Anna"),
            ("en", "Anna Kovacs"),
            ("hi", "अनीता शर्मा"),
            ("mr", "मीरा देशपांडे"),
        )
    }
    other = make_firm(db, monthly_ai_budget_usd=Decimal("100.00"))
    return AlertFirm(
        firm=firm,
        admins=admins,
        lawyer=make_user(db, firm, role="lawyer"),
        inactive_admin=make_user(db, firm, role="admin", is_active=False),
        other_admin=make_user(db, other, role="admin"),
    )


def _bodies_by_recipient(server: FakeMailServer) -> dict[str, tuple[str, str]]:
    return {str(m["To"]): (str(m["Subject"]), str(m.get_content())) for m in server.sent}


def test_the_job_mails_each_active_admin_once_in_their_language(
    app: FastAPI,
    db: Session,
    frozen_time: FrozenClock,
    alert_firm: AlertFirm,
    mail_server: FakeMailServer,
    mail_on: Settings,
    caplog: pytest.LogCaptureFixture,
) -> None:
    firm = alert_firm.firm
    spend(db, firm, "90.50", user=alert_firm.lawyer)
    with caplog.at_level(logging.DEBUG):
        assert run_jobs(app) == 1
    [alert] = alerts(db, firm)
    assert alert.email_status == "sent"
    assert alert.emailed_at == frozen_time.now
    assert sorted(alert.emailed_user_ids or []) == sorted(str(a.id) for a in alert_firm.admins.values())
    [job] = alert_jobs(db, firm)
    assert job.status == "succeeded"

    # One connection with STARTTLS, sign-in and the time-out; one message per active administrator.
    assert mail_server.connections == [
        {"host": "smtp.example.test", "port": 587, "timeout": 10.0, "implicit_tls": False}
    ]
    assert (mail_server.starttls, mail_server.logins, mail_server.quits) == (
        1,
        [("verdictum", "smtp-Pw-never-logged-7c1")],
        1,
    )
    assert sorted(mail_server.recipients()) == sorted(a.email for a in alert_firm.admins.values())
    by_to = _bodies_by_recipient(mail_server)
    for message in mail_server.sent:
        assert message["From"] == "Verdictum <noreply@verdictum.example.test>"
        assert message["Auto-Submitted"] == "auto-generated"
        assert message.get_content_type() == "text/plain"
        assert message.get_content_charset() == "utf-8"

    firm_line = "Kovács & Társai Ügyvédi Iroda"
    subject, body = by_to[alert_firm.admins["en"].email]
    assert subject == f"Verdictum: The monthly AI budget is nearly used up – {firm_line}"
    assert body.startswith(
        "Hello Anna Kovacs,\n\n90% of this month's AI budget is used (₹8,683.48 of ₹9,595.00)."
    )
    assert f"Firm: {firm_line}\nMonth: 2026-03 (UTC)\n" in body
    assert "Usage and costs: http://localhost:5173/admin/usage\n" in body
    assert "Change budget: http://localhost:5173/admin/settings\n" in body
    assert "Amounts in rupees at a fixed rate of US$1 = ₹95.95. AI costs are billed in US$." in body

    subject, body = by_to[alert_firm.admins["hu"].email]
    assert subject == f"Verdictum: A havi MI-költségkeret hamarosan elfogy – {firm_line}"
    assert body.startswith(
        f"Tisztelt Dr. Kovács Anna!\n\nAz e havi MI-költségkeret 90%-a már fel van használva "
        f"(90,50{NBSP}USD / 100,00{NBSP}USD)."
    )
    assert "Használat és költségek: http://localhost:5173/admin/usage\n" in body
    assert "rúpia" not in body and "₹" not in body  # the Hungarian interface shows US$
    assert re.search(r"\bAI\b", subject + body) is None  # Hungarian says "MI", never "AI"

    subject, body = by_to[alert_firm.admins["hi"].email]
    assert subject == f"Verdictum: मासिक AI बजट लगभग समाप्त हो गया है – {firm_line}"
    assert "इस महीने के AI बजट का 90% उपयोग हो चुका है (₹9,595.00 में से ₹8,683.48)।" in body
    assert "उपयोग और लागत: http://localhost:5173/admin/usage\n" in body

    subject, body = by_to[alert_firm.admins["mr"].email]
    assert subject == f"Verdictum: मासिक AI अंदाजपत्रक जवळजवळ संपले आहे – {firm_line}"
    assert "या महिन्याच्या AI अंदाजपत्रकाचा 90% वापर झाला आहे (₹9,595.00 पैकी ₹8,683.48)." in body
    assert "।" not in body  # Marathi ends sentences with the full stop

    # Logs carry ids and counts only: no address, name, amount, subject or password.
    logged = "\n".join(f"{r.getMessage()} {r.__dict__}" for r in caplog.records)
    for secret in [*mail_server.recipients(), "Anna Kovacs", "8,683.48", "90,50", SMTP["smtp_password"]]:
        assert secret not in logged


def test_the_used_up_mail_and_a_superseded_nearly_used_one(
    app: FastAPI,
    db: Session,
    frozen_time: FrozenClock,
    alert_firm: AlertFirm,
    mail_server: FakeMailServer,
    mail_on: Settings,
) -> None:
    firm = alert_firm.firm
    spend(db, firm, "80")
    spend(db, firm, "25.25")  # 105.25 of 100: both thresholds at once, two jobs
    assert run_jobs(app) == 2
    assert [(a.threshold, a.email_status) for a in alerts(db, firm)] == [(90, "superseded"), (100, "sent")]
    assert len(mail_server.sent) == len(alert_firm.admins)  # the used-up e-mail only
    by_to = _bodies_by_recipient(mail_server)
    subject, body = by_to[alert_firm.admins["en"].email]
    assert subject.startswith("Verdictum: The monthly AI budget is used up – ")
    assert "₹10,098.74 of ₹9,595.00 has been spent this month. New AI work" in body
    subject, body = by_to[alert_firm.admins["hu"].email]
    assert f"Ebben a hónapban felhasználva: 105,25{NBSP}USD / 100,00{NBSP}USD." in body
    subject, body = by_to[alert_firm.admins["hi"].email]
    assert body.rstrip().endswith("।")
    assert "इस महीने ₹9,595.00 में से ₹10,098.74 खर्च हो चुका है।" in body
    subject, body = by_to[alert_firm.admins["mr"].email]
    assert "या महिन्यात ₹9,595.00 पैकी ₹10,098.74 खर्च झाले आहेत." in body


def test_a_nearly_used_mail_already_sent_stays_when_the_budget_runs_out(
    app: FastAPI,
    db: Session,
    frozen_time: FrozenClock,
    alert_firm: AlertFirm,
    mail_server: FakeMailServer,
    mail_on: Settings,
) -> None:
    firm = alert_firm.firm
    spend(db, firm, "95")
    assert run_jobs(app) == 1
    spend(db, firm, "5")
    assert run_jobs(app) == 1
    assert [(a.threshold, a.email_status) for a in alerts(db, firm)] == [(90, "sent"), (100, "sent")]
    assert len(mail_server.sent) == 2 * len(alert_firm.admins)
    assert run_jobs(app) == 0  # nothing left to do, nothing sent twice


def test_without_smtp_the_job_completes_and_records_that_nothing_was_sent(
    app: FastAPI, db: Session, frozen_time: FrozenClock, alert_firm: AlertFirm, mail_server: FakeMailServer
) -> None:
    spend(db, alert_firm.firm, "100")
    assert run_jobs(app) == 2
    assert [(a.threshold, a.email_status, a.emailed_at) for a in alerts(db, alert_firm.firm)] == [
        (90, "superseded", None),
        (100, "skipped_no_smtp", None),
    ]
    assert [j.status for j in alert_jobs(db, alert_firm.firm)] == ["succeeded", "succeeded"]
    assert (mail_server.connections, mail_server.sent) == ([], [])


def test_a_firm_without_active_admins_is_skipped(
    app: FastAPI, db: Session, frozen_time: FrozenClock, mail_server: FakeMailServer, mail_on: Settings
) -> None:
    firm = make_firm(db, monthly_ai_budget_usd=Decimal("1.00"))
    make_user(db, firm, role="lawyer")
    make_user(db, firm, role="admin", is_active=False)
    spend(db, firm, "0.95")
    assert run_jobs(app) == 1
    assert [a.email_status for a in alerts(db, firm)] == ["skipped_no_recipients"]
    assert mail_server.connections == []


def test_an_unreachable_mail_server_is_retried_without_duplicates(
    app: FastAPI,
    db: Session,
    frozen_time: FrozenClock,
    alert_firm: AlertFirm,
    mail_server: FakeMailServer,
    mail_on: Settings,
) -> None:
    firm = alert_firm.firm
    spend(db, firm, "90")
    mail_server.connect_error = ConnectionRefusedError(111, "Connection refused")
    assert run_jobs(app) == 1
    [job] = alert_jobs(db, firm)
    db.refresh(job)
    assert (job.status, job.attempts, job.last_error) == (
        "queued",
        1,
        "smtp_unavailable: The mail server is not available; the e-mail is sent later",
    )
    assert alerts(db, firm)[0].email_status == "pending"

    # The connection breaks after two messages: those two are kept, the job is retried later.
    mail_server.connect_error = None
    mail_server.disconnect_after = 2
    frozen_time.advance(seconds=jobs.backoff_seconds(1) + 1)
    assert run_jobs(app) == 1
    [alert] = alerts(db, firm)
    first_two = list(mail_server.recipients())
    assert len(first_two) == 2
    assert alert.email_status == "pending"
    assert len(alert.emailed_user_ids or []) == 2

    mail_server.disconnect_after = None
    frozen_time.advance(seconds=jobs.backoff_seconds(2) + 1)
    assert run_jobs(app) == 1
    [alert] = alerts(db, firm)
    assert alert.email_status == "sent"
    assert sorted(mail_server.recipients()) == sorted(a.email for a in alert_firm.admins.values())
    assert len(mail_server.recipients()) == len(alert_firm.admins)  # nobody twice
    db.refresh(job)
    assert (job.status, job.attempts) == ("succeeded", 3)


def test_a_refused_address_fails_the_job_after_mailing_the_others(
    app: FastAPI,
    db: Session,
    frozen_time: FrozenClock,
    alert_firm: AlertFirm,
    mail_server: FakeMailServer,
    mail_on: Settings,
    caplog: pytest.LogCaptureFixture,
) -> None:
    firm = alert_firm.firm
    refused = alert_firm.admins["en"]
    mail_server.refuse = {refused.email}
    spend(db, firm, "90")
    with caplog.at_level(logging.DEBUG):
        assert run_jobs(app) == 1
    [alert] = alerts(db, firm)
    assert alert.email_status == "failed"
    assert alert.emailed_at is None
    assert str(refused.id) not in (alert.emailed_user_ids or [])
    assert len(alert.emailed_user_ids or []) == len(alert_firm.admins) - 1
    [job] = alert_jobs(db, firm)
    db.refresh(job)
    assert (job.status, job.last_error) == (
        "failed",
        "smtp_recipient_refused: The mail server refused 1 of 4 administrators",
    )
    assert refused.email not in "\n".join(f"{r.getMessage()} {r.__dict__}" for r in caplog.records)


@pytest.mark.parametrize(
    ("error", "code"),
    [
        (smtplib.SMTPAuthenticationError(535, b"5.7.8 bad credentials"), "smtp_auth_failed"),
        (smtplib.SMTPNotSupportedError("STARTTLS extension not supported by server."), "smtp_unsupported"),
    ],
)
def test_a_wrong_mail_configuration_fails_the_job_for_good(
    app: FastAPI,
    db: Session,
    frozen_time: FrozenClock,
    alert_firm: AlertFirm,
    mail_server: FakeMailServer,
    mail_on: Settings,
    error: BaseException,
    code: str,
) -> None:
    mail_server.connect_error = error
    spend(db, alert_firm.firm, "95")
    assert run_jobs(app) == 1
    [job] = alert_jobs(db, alert_firm.firm)
    db.refresh(job)
    assert (job.status, job.attempts, job.last_error) == (
        "failed",
        1,
        f"{code}: The mail server refused the e-mail",
    )
    assert alerts(db, alert_firm.firm)[0].email_status == "failed"


def test_a_retried_failed_job_mails_only_the_remaining_admins(
    app: FastAPI,
    db: Session,
    frozen_time: FrozenClock,
    alert_firm: AlertFirm,
    mail_server: FakeMailServer,
    mail_on: Settings,
    make_client: Callable[..., ApiClient],
) -> None:
    firm = alert_firm.firm
    refused = alert_firm.admins["hi"]
    mail_server.refuse = {refused.email}
    spend(db, firm, "92")
    assert run_jobs(app) == 1
    assert len(mail_server.sent) == len(alert_firm.admins) - 1

    mail_server.refuse = set()  # the address was fixed at the mail server; an administrator retries the job
    [job] = alert_jobs(db, firm)
    client = make_client()
    login(client, alert_firm.admins["en"])
    response = client.post(f"/api/admin/jobs/{job.id}/retry")
    assert response.status_code == 202, response.text
    assert run_jobs(app) == 1
    assert mail_server.recipients()[-1] == refused.email
    assert len(mail_server.sent) == len(alert_firm.admins)
    assert alerts(db, firm)[0].email_status == "sent"


def test_implicit_tls_without_sign_in(
    app: FastAPI,
    db: Session,
    frozen_time: FrozenClock,
    alert_firm: AlertFirm,
    mail_server: FakeMailServer,
    make_settings: Callable[..., Settings],
) -> None:
    override_settings(
        make_settings(
            smtp_host="mail.example.test",
            smtp_port=465,
            smtp_security="tls",
            smtp_from="budget@example.test",
            smtp_timeout_seconds=4,
        )
    )
    spend(db, alert_firm.firm, "100")
    assert run_jobs(app) == 2
    assert mail_server.connections == [
        {"host": "mail.example.test", "port": 465, "timeout": 4.0, "implicit_tls": True}
    ]
    assert (mail_server.starttls, mail_server.logins) == (0, [])
    assert {str(m["From"]) for m in mail_server.sent} == {"budget@example.test"}


# --------------------------------------------------------------------------- the mail module
@pytest.mark.parametrize(
    ("error", "kind", "code"),
    [
        (ConnectionRefusedError(111, "refused"), mail.MailTemporaryError, "smtp_unavailable"),
        (TimeoutError("timed out"), mail.MailTemporaryError, "smtp_unavailable"),
        (smtplib.SMTPServerDisconnected("closed"), mail.MailTemporaryError, "smtp_unavailable"),
        (smtplib.SMTPResponseException(421, b"try later"), mail.MailTemporaryError, "smtp_unavailable"),
        (smtplib.SMTPSenderRefused(553, b"no", "a@b.c"), mail.MailPermanentError, "smtp_sender_refused"),
        (smtplib.SMTPDataError(554, b"spam"), mail.MailPermanentError, "smtp_refused"),
        (
            smtplib.SMTPRecipientsRefused({"a@b.c": (450, b"mailbox busy")}),
            mail.MailTemporaryError,
            "smtp_unavailable",
        ),
        (
            smtplib.SMTPRecipientsRefused({"a@b.c": (550, b"unknown")}),
            mail.MailRecipientRefused,
            "smtp_recipient_refused",
        ),
    ],
)
def test_mail_errors_are_classified_without_server_text(
    error: BaseException, kind: type[mail.MailError], code: str
) -> None:
    translated = mail._translate(error)
    assert type(translated) is kind
    assert translated.code == code
    assert "a@b.c" not in str(translated) and "spam" not in str(translated)


def test_messages_keep_header_values_on_one_line(make_settings: Callable[..., Settings]) -> None:
    settings = make_settings(**SMTP)
    message = mail.build_message(
        settings, to="anna@example.test", subject="Budget –\r\nBcc: x@example.test", body="Szöveg\n"
    )
    assert message["Subject"] == "Budget – Bcc: x@example.test"
    assert message["Bcc"] is None
    assert str(message["Message-ID"]).endswith("@verdictum.example.test>")
    assert message.get_content() == "Szöveg\n"


def test_connect_refuses_when_mail_is_off(settings: Settings) -> None:
    with pytest.raises(mail.MailPermanentError) as info, mail.connect(settings):
        pass
    assert info.value.code == "mail_disabled"
