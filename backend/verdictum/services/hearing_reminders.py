"""E-mail reminders the day before a hearing (India profile; the owner's decision of 2026-11-16).

Two steps, both in the worker:

1. **Queue** (:func:`queue_due_reminders`, every maintenance pass of ``verdictum.worker``, about every ten
   minutes): for each firm whose legal profile keeps a hearing diary, once the local hour (the profile's
   timezone, Asia/Kolkata) has reached ``VERDICTUM_HEARING_REMINDER_HOUR`` (default 18), the hearings of the
   next day in open cases that have no reminder yet are claimed (``reminder_queued_at``, one ``UPDATE …
   RETURNING``, so two workers never claim the same hearing) and one ``hearing.reminder`` job is queued per
   active case member who has the case in their own calendar (``case_members.in_calendar``, FU-50) and has not
   switched the reminders off (``users.hearing_reminders``, FU-46) with the ids of their hearings (at most
   :data:`MAX_HEARINGS_PER_JOB` per job). A hearing added later that evening is picked up by the next pass; a
   hearing moved to another day or time is reminded again (``services/hearings.update_hearing`` clears the
   claim).
2. **Send** (:func:`send_hearing_reminder`, the job): one plain-text e-mail to that member in their interface
   language (``users.locale``: en, hu, hi, mr) listing each hearing's time, court and court hall and a link to
   the case's hearings. Hearings that were moved, deleted or whose case was closed meanwhile, and cases the
   user has left or taken out of their calendar, are left out; nothing left means nothing is sent, and neither
   is anything to a member who switched the reminders off after the job was queued. A job sends only the
   hearings whose claim it made
   (``queued_at`` of its payload equals ``reminder_queued_at``), so a hearing moved and claimed again by a
   later pass is never sent by both jobs.

* **Off:** ``VERDICTUM_HEARING_REMINDERS_ENABLED=false``, or e-mail off (``VERDICTUM_SMTP_HOST`` empty):
  nothing is claimed or queued, so turning e-mail on later still reminds the hearings of the next day.
* **Off for one user** (*Account security*, ``PATCH /api/auth/me`` with ``hearing_reminders``): the hearings
  are claimed as usual, the user gets no job. Switching them on again takes effect from the next claim: a
  hearing claimed earlier that evening is not reminded to them.
* **No case title, party or purpose** in the e-mail: a mail provider is a sub-processor, and those can name
  clients (as for the draft and budget e-mails). Court and court hall name no party. The recipient signs in to
  see the case.
* **Errors:** a mail server that cannot be reached or answers ``4xx``: the job retries with the queue's
  back-off; a refused sign-in, TLS or address: the job fails (shown under *Admin > Jobs*). Each job sends one
  e-mail, so a retry never e-mails another member twice.

Logs carry ids, counts and error codes only: never addresses, names, subjects or bodies. The Hindi and Marathi
texts are machine-written (``docs/translations.md``); Hindi sentences end with the danda, Marathi ones with
the full stop.
"""

from __future__ import annotations

import logging
import uuid
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from sqlalchemy import select, update
from sqlalchemy.orm import Session, sessionmaker

from verdictum import jobs
from verdictum.config import Settings, get_settings
from verdictum.db import set_tenant
from verdictum.languages import profile_spec
from verdictum.models import Case, CaseMember, Firm, Hearing, Job, User
from verdictum.services import hearings as hearing_service
from verdictum.services import mail
from verdictum.services.hearing_calendar import hearings_url
from verdictum.timeutils import ensure_utc, utcnow

logger = logging.getLogger("verdictum.services.hearing_reminders")

HEARING_REMINDER_JOB = "hearing.reminder"
# 50 ids of 36 characters stay well inside the job payload limit (jobs.MAX_PAYLOAD_BYTES, 4 KiB).
MAX_HEARINGS_PER_JOB = 50


@dataclass(frozen=True)
class ReminderTexts:
    """The e-mail texts of one interface language. ``{placeholders}`` are filled by :func:`compose_email`."""

    subject: str
    greeting: str
    intro: str
    no_time: str
    court_hall: str
    link_label: str
    firm_label: str
    calendar_label: str
    privacy_note: str
    footer: str
    opt_out: str


TEXTS: dict[str, ReminderTexts] = {
    "en": ReminderTexts(
        subject="Hearings tomorrow, {date}",
        greeting="Hello {name},",
        intro="These hearings of your cases in Verdictum are tomorrow, {date}:",
        no_time="time not set",
        court_hall="court hall {hall}",
        link_label="Open the case's hearings",
        firm_label="Firm",
        calendar_label="Your calendar",
        privacy_note=(
            "For confidentiality this e-mail names no case and no party. Sign in to Verdictum to see the "
            "hearings."
        ),
        footer=(
            "You receive this e-mail because you are a member of these cases in Verdictum. It is sent the "
            "evening before a hearing."
        ),
        opt_out="You can switch these reminders off on Account security in Verdictum.",
    ),
    "hu": ReminderTexts(
        subject="Holnapi tárgyalások, {date}",
        greeting="Tisztelt {name}!",
        intro="Az Ön Verdictumban vezetett ügyeiben holnap, {date} napon a következő tárgyalások lesznek:",
        no_time="időpont nincs megadva",
        court_hall="tárgyalóterem: {hall}",
        link_label="Az ügy tárgyalásai",
        firm_label="Iroda",
        calendar_label="Naptár",
        privacy_note=(
            "Titoktartási okból ez az e-mail nem nevez meg ügyet és felet. A tárgyalásokat a Verdictumba "
            "bejelentkezve látja."
        ),
        footer=(
            "Ezt az e-mailt azért kapja, mert tagja ezeknek az ügyeknek a Verdictumban. A tárgyalás előtti "
            "estén küldjük."
        ),
        opt_out="Az emlékeztetőket a Verdictum Fiók biztonsága oldalán kapcsolhatja ki.",
    ),
    "hi": ReminderTexts(
        subject="कल की सुनवाइयाँ, {date}",
        greeting="नमस्ते {name},",
        intro="Verdictum में आपके मामलों की ये सुनवाइयाँ कल, {date} को हैं:",
        no_time="समय तय नहीं",
        court_hall="न्यायालय कक्ष {hall}",
        link_label="मामले की सुनवाइयाँ खोलें",
        firm_label="फ़र्म",
        calendar_label="आपका कैलेंडर",
        privacy_note=(
            "गोपनीयता के लिए इस ई-मेल में किसी मामले या पक्षकार का नाम नहीं है। सुनवाइयाँ देखने के लिए Verdictum में "
            "साइन इन करें।"
        ),
        footer=(
            "आपको यह ई-मेल इसलिए मिला है क्योंकि आप Verdictum में इन मामलों के सदस्य हैं। यह सुनवाई से पहले की शाम "
            "को भेजा जाता है।"
        ),
        opt_out="आप Verdictum में खाता सुरक्षा पृष्ठ पर ये अनुस्मारक ई-मेल बंद कर सकते हैं।",
    ),
    "mr": ReminderTexts(
        subject="उद्याच्या सुनावण्या, {date}",
        greeting="नमस्कार {name},",
        intro="Verdictum मधील आपल्या प्रकरणांच्या या सुनावण्या उद्या, {date} रोजी आहेत:",
        no_time="वेळ ठरलेली नाही",
        court_hall="न्यायालय कक्ष {hall}",
        link_label="प्रकरणाच्या सुनावण्या उघडा",
        firm_label="फर्म",
        calendar_label="आपले कॅलेंडर",
        privacy_note=(
            "गोपनीयतेसाठी या ई-मेलमध्ये कोणत्याही प्रकरणाचे किंवा पक्षकाराचे नाव नाही. सुनावण्या पाहण्यासाठी Verdictum "
            "मध्ये साइन इन करा."
        ),
        footer=(
            "आपण Verdictum मध्ये या प्रकरणांचे सदस्य असल्यामुळे आपल्याला हा ई-मेल मिळाला आहे. तो सुनावणीच्या आदल्या "
            "संध्याकाळी पाठवला जातो."
        ),
        opt_out="आपण Verdictum मधील खात्याची सुरक्षा या पृष्ठावर हे स्मरण ई-मेल बंद करू शकता.",
    ),
}
DEFAULT_LANGUAGE = "en"


# --------------------------------------------------------------------------- queue
def _chunks(values: Sequence[uuid.UUID], size: int) -> list[Sequence[uuid.UUID]]:
    return [values[i : i + size] for i in range(0, len(values), size)]


def reminder_day(profile: str, now: datetime, hour: int) -> date | None:
    """The day whose hearings are reminded at ``now`` (tomorrow, local), or ``None`` before ``hour``."""
    local = now.astimezone(ZoneInfo(profile_spec(profile).timezone))
    if local.hour < hour:
        return None
    return local.date() + timedelta(days=1)


def _queue_for_firm(db: Session, firm_id: uuid.UUID, day: date, now: datetime) -> int:
    """Claim the firm's unreminded hearings of ``day`` in open cases and queue one job per member."""
    open_cases = select(Case.id).where(Case.firm_id == firm_id, Case.status == "open")
    claimed = db.execute(
        update(Hearing)
        .where(
            Hearing.firm_id == firm_id,
            Hearing.hearing_date == day,
            Hearing.reminder_queued_at.is_(None),
            Hearing.case_id.in_(open_cases),
        )
        .values(reminder_queued_at=now)
        .returning(Hearing.id, Hearing.case_id)
        .execution_options(synchronize_session=False)
    ).all()
    if not claimed:
        return 0
    case_ids = {case_id for _, case_id in claimed}
    members = db.execute(
        select(CaseMember.case_id, CaseMember.user_id)
        .join(User, User.id == CaseMember.user_id)
        .where(
            CaseMember.firm_id == firm_id,
            CaseMember.case_id.in_(case_ids),
            CaseMember.in_calendar.is_(True),
            User.firm_id == firm_id,
            User.is_active.is_(True),
            User.hearing_reminders.is_(True),
        )
    ).all()
    by_user: dict[uuid.UUID, list[uuid.UUID]] = {}
    for hearing_id, case_id in sorted(claimed, key=lambda row: str(row[0])):
        for member_case, user_id in members:
            if member_case == case_id:
                by_user.setdefault(user_id, []).append(hearing_id)
    for user_id, hearing_ids in sorted(by_user.items(), key=lambda item: str(item[0])):
        for chunk in _chunks(hearing_ids, MAX_HEARINGS_PER_JOB):
            jobs.enqueue(
                db,
                firm_id=firm_id,
                kind=HEARING_REMINDER_JOB,
                payload={
                    "date": day.isoformat(),
                    "user_id": str(user_id),
                    "queued_at": now.isoformat(),
                    "hearing_ids": [str(hearing_id) for hearing_id in chunk],
                },
            )
    return len(claimed)


def queue_due_reminders(
    session_factory: sessionmaker[Session], settings: Settings, *, now: datetime | None = None
) -> int:
    """Queue the reminders that are due in every firm (module docstring). Returns the hearings claimed."""
    if not settings.hearing_reminders_enabled or not settings.mail_enabled:
        return 0
    current = now or utcnow()
    with session_factory() as db:  # ``firms`` has no RLS: the worker lists the firms without a tenant
        firms = db.execute(select(Firm.id, Firm.legal_profile)).all()
    total = 0
    for firm_id, profile in firms:
        if not profile_spec(profile).hearing_diary:
            continue
        day = reminder_day(profile, current, settings.hearing_reminder_hour)
        if day is None:
            continue
        with session_factory() as db:
            set_tenant(db, firm_id)
            claimed = _queue_for_firm(db, firm_id, day, current)
            db.commit()
        if claimed:
            logger.info(
                "hearing_reminder.queued",
                extra={"firm_id": str(firm_id), "day": day.isoformat(), "hearings": claimed},
            )
        total += claimed
    return total


def queue_firm_reminders_now(db: Session, firm: Firm, *, now: datetime | None = None) -> tuple[date, int]:
    """Claim and queue the reminders of ``firm``'s next day (local) now, whatever the reminder hour: the
    testing aid ``python -m verdictum.cli queue-hearing-reminders`` (FU-45). ``db`` must be scoped to the
    firm (``set_tenant``); the caller commits. Returns the day and the hearings claimed."""
    current = now or utcnow()
    day = current.astimezone(ZoneInfo(profile_spec(firm.legal_profile).timezone)).date() + timedelta(days=1)
    claimed = _queue_for_firm(db, firm.id, day, current)
    if claimed:
        logger.info(
            "hearing_reminder.queued",
            extra={"firm_id": str(firm.id), "day": day.isoformat(), "hearings": claimed, "via": "cli"},
        )
    return day, claimed


# --------------------------------------------------------------------------- send
def _texts(user: User) -> ReminderTexts:
    return TEXTS.get(user.locale, TEXTS[DEFAULT_LANGUAGE])


def compose_email(
    rows: Sequence[tuple[Hearing, Case]], day: date, firm: Firm, user: User, settings: Settings
) -> tuple[str, str]:
    """``(subject, body)`` of the reminder of ``rows`` (hearings of ``day``) to ``user``, in their
    language."""
    texts = _texts(user)
    when = day.isoformat()
    lines = [texts.greeting.format(name=user.full_name), "", texts.intro.format(date=when), ""]
    for hearing, case in rows:
        clock = hearing.hearing_time.strftime("%H:%M") if hearing.hearing_time else texts.no_time
        place = ", ".join(
            part
            for part in (
                case.court_name,
                texts.court_hall.format(hall=case.court_hall) if case.court_hall else "",
            )
            if part
        )
        lines.append(f"- {clock}" + (f", {place}" if place else ""))
        lines.append(f"  {texts.link_label}: {hearings_url(settings, case.id)}")
    lines += [
        "",
        f"{texts.firm_label}: {firm.name}",
        f"{texts.calendar_label}: {settings.public_url.rstrip('/')}/calendar",
        "",
        texts.privacy_note,
        "",
        texts.footer,
        texts.opt_out,
        f"{settings.public_url.rstrip('/')}/account/security",
        "",
    ]
    return f"Verdictum: {texts.subject.format(date=when)} – {firm.name}", "\n".join(lines)


def _payload_ids(payload: dict[str, Any]) -> list[uuid.UUID] | None:
    raw = payload.get("hearing_ids")
    if not isinstance(raw, list) or not raw:
        return None
    try:
        return [uuid.UUID(str(value)) for value in raw]
    except ValueError:
        return None


def _payload_day(payload: dict[str, Any]) -> date | None:
    try:
        return date.fromisoformat(str(payload.get("date")))
    except ValueError:
        return None


def _payload_moment(payload: dict[str, Any]) -> datetime | None:
    try:
        return ensure_utc(datetime.fromisoformat(str(payload.get("queued_at"))))
    except ValueError:
        return None


def _payload_uuid(payload: dict[str, Any], key: str) -> uuid.UUID | None:
    try:
        return uuid.UUID(str(payload.get(key)))
    except ValueError:
        return None


def reminder_rows(
    db: Session, job: Job, day: date, user: User, ids: Sequence[uuid.UUID], queued_at: datetime
) -> list[tuple[Hearing, Case]]:
    """The hearings of the job that still fall on ``day``, still carry the job's claim (``queued_at``) and are
    in an open case of ``user``'s own calendar (a member who put it there, FU-50)."""
    member_cases = hearing_service.calendar_case_ids(job.firm_id, user.id)
    rows = db.execute(
        select(Hearing, Case)
        .join(Case, Case.id == Hearing.case_id)
        .where(
            Hearing.firm_id == job.firm_id,
            Case.firm_id == job.firm_id,
            Hearing.id.in_(ids),
            Hearing.hearing_date == day,
            Hearing.reminder_queued_at.is_not(None),
            Case.status == "open",
            Case.id.in_(member_cases),
        )
    ).all()
    pairs = [
        (hearing, case)
        for hearing, case in rows
        if hearing.reminder_queued_at is not None and ensure_utc(hearing.reminder_queued_at) == queued_at
    ]
    pairs.sort(key=lambda pair: hearing_service.sort_key(pair[0]))
    return pairs


@jobs.register_handler(HEARING_REMINDER_JOB)
def send_hearing_reminder(db: Session, job: Job) -> None:
    """Send one member the reminder of their hearings of one day (module docstring)."""
    payload = job.payload if isinstance(job.payload, dict) else {}
    ids, day, user_id = _payload_ids(payload), _payload_day(payload), _payload_uuid(payload, "user_id")
    queued_at = _payload_moment(payload)
    if ids is None or day is None or user_id is None or queued_at is None:
        raise jobs.JobFailure("invalid_payload", "The reminder job has no valid day, user or hearings")
    log_extra: dict[str, object] = {"job_id": str(job.id), "user_id": str(user_id), "day": day.isoformat()}
    settings = get_settings()
    if not settings.mail_enabled:
        logger.info("hearing_reminder.email_off", extra=log_extra)
        return
    user = db.scalar(select(User).where(User.id == user_id, User.firm_id == job.firm_id))
    firm = db.get(Firm, job.firm_id)
    if user is None or not user.is_active or firm is None:
        logger.info("hearing_reminder.no_recipient", extra=log_extra)
        return
    if not user.hearing_reminders:  # switched off after the job was queued
        logger.info("hearing_reminder.switched_off", extra=log_extra)
        return
    rows = reminder_rows(db, job, day, user, ids, queued_at)
    if not rows:
        logger.info("hearing_reminder.nothing_left", extra=log_extra)
        return
    subject, body = compose_email(rows, day, firm, user, settings)
    try:
        with mail.connect(settings) as mailer:
            mailer.send(to=user.email, subject=subject, body=body)
    except mail.MailTemporaryError as exc:
        logger.warning("hearing_reminder.mail_unavailable", extra={**log_extra, "error_code": exc.code})
        raise jobs.RetryableJobError(
            "The mail server is not available; the e-mail is sent later", code=exc.code
        ) from None
    except mail.MailPermanentError as exc:
        logger.warning("hearing_reminder.mail_refused", extra={**log_extra, "error_code": exc.code})
        raise jobs.JobFailure(exc.code, "The mail server refused the e-mail") from None
    logger.info("hearing_reminder.sent", extra={**log_extra, "hearings": len(rows)})


__all__ = [
    "HEARING_REMINDER_JOB",
    "MAX_HEARINGS_PER_JOB",
    "TEXTS",
    "compose_email",
    "queue_due_reminders",
    "queue_firm_reminders_now",
    "reminder_day",
    "reminder_rows",
    "send_hearing_reminder",
]
