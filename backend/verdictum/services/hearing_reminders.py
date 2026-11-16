"""E-mail reminders of hearings: the evening before and the morning of the day (India profile; the owner's
decisions of 2026-11-16).

Two reminders per hearing, each with its own claim and its own switch, both sent as ``hearing.reminder`` jobs
(the payload's ``reminder``: ``evening``, the default of payloads that have none, or ``morning``):

* **The evening before** (FU-46): from the firm's evening hour (:func:`evening_hour`), the hearings of the
  next day.
* **The morning of the day** (FU-51; the owner: "yes also need morning of the hearing reminder and also
  reminder per firm for the admin."): from the firm's morning hour (:func:`morning_hour`), the hearings of the
  day that have not started yet: a hearing without a time is always included, a timed one only while its time
  lies ahead (one whose time has passed is left out and never claimed). A firm administrator can switch it off
  for the firm (``firms.hearing_morning_reminders``).

The hours are whole local hours in the profile's timezone (Asia/Kolkata): the firm's own
(``firms.hearing_reminder_hour``, ``hearing_morning_reminder_hour``; set in *Admin > Settings* within
:data:`EVENING_HOURS` and :data:`MORNING_HOURS`), else the deployment defaults
``VERDICTUM_HEARING_REMINDER_HOUR`` (18) and ``VERDICTUM_HEARING_MORNING_REMINDER_HOUR`` (8).

Two steps, both in the worker:

1. **Queue** (:func:`queue_due_reminders`, every maintenance pass of ``verdictum.worker``, about every ten
   minutes): for each firm whose legal profile keeps a hearing diary, once the local hour has reached the
   firm's hour of a reminder, the hearings of its day in open cases that have no claim of that reminder yet
   are claimed (``reminder_queued_at`` or ``morning_reminder_queued_at``, one ``UPDATE … RETURNING``, so two
   workers never claim the same hearing) and one ``hearing.reminder`` job is queued per active case member who
   has the case in their own calendar (``case_members.in_calendar``, FU-50) and has not switched that reminder
   off (``users.hearing_reminders`` for the evening one, FU-46; ``users.hearing_reminders_morning`` for the
   morning one) with the ids of their hearings (at most :data:`MAX_HEARINGS_PER_JOB` per job). A hearing added
   later is picked up by the next pass; a hearing moved to another day or time is reminded again
   (``services/hearings.update_hearing`` clears both claims).
2. **Send** (:func:`send_hearing_reminder`, the job): one plain-text e-mail to that member in their interface
   language (``users.locale``: en, hu, hi, mr) listing each hearing's time, court and court hall and a link to
   the case's hearings. Hearings that were moved, deleted or whose case was closed meanwhile, and cases the
   user has left or taken out of their calendar, are left out, and so is, in a morning reminder, a hearing
   that has started by the time the job runs (a retry hours later, or on another day, sends no stale e-mail);
   nothing left means nothing is sent, and neither is anything to a member who switched that reminder off
   after the job was queued, or, for the morning one, when the firm switched it off. A job sends only the
   hearings whose claim it made (``queued_at`` of its payload equals the claim), so a hearing moved and
   claimed again by a later pass is never sent by both jobs.

* **Off:** ``VERDICTUM_HEARING_REMINDERS_ENABLED=false``, or e-mail off (``VERDICTUM_SMTP_HOST`` empty):
  nothing is claimed or queued, so turning e-mail on later still reminds the hearings that are still due.
* **Off for one user** (*Account security*, ``PATCH /api/auth/me`` with ``hearing_reminders`` or
  ``hearing_reminders_morning``): the hearings are claimed as usual, the user gets no job. Switching a
  reminder on again takes effect from the next claim: a hearing claimed earlier is not reminded to them.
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
from datetime import date, datetime, time, timedelta
from typing import Any, Literal
from zoneinfo import ZoneInfo

from sqlalchemy import or_, select, update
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

Reminder = Literal["evening", "morning"]
REMINDERS: tuple[Reminder, ...] = ("evening", "morning")
# The hours a firm administrator may choose (whole local hours, both included): evening 14:00 to 22:00,
# morning 05:00 to 11:00. The deployment defaults may lie outside them (0 to 23).
EVENING_HOURS = (14, 22)
MORNING_HOURS = (5, 11)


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


@dataclass(frozen=True)
class MorningTexts:
    """The texts of the morning reminder that differ from the evening one's (:data:`TEXTS` gives the rest)."""

    subject: str
    intro: str
    footer: str


MORNING_TEXTS: dict[str, MorningTexts] = {
    "en": MorningTexts(
        subject="Hearings today, {date}",
        intro="These hearings of your cases in Verdictum are today, {date}:",
        footer=(
            "You receive this e-mail because you are a member of these cases in Verdictum. It is sent on the "
            "morning of a hearing."
        ),
    ),
    "hu": MorningTexts(
        subject="Mai tárgyalások, {date}",
        intro="Az Ön Verdictumban vezetett ügyeiben ma, {date} napon a következő tárgyalások lesznek:",
        footer=(
            "Ezt az e-mailt azért kapja, mert tagja ezeknek az ügyeknek a Verdictumban. A tárgyalás napjának "
            "reggelén küldjük."
        ),
    ),
    "hi": MorningTexts(
        subject="आज की सुनवाइयाँ, {date}",
        intro="Verdictum में आपके मामलों की ये सुनवाइयाँ आज, {date} को हैं:",
        footer=(
            "आपको यह ई-मेल इसलिए मिला है क्योंकि आप Verdictum में इन मामलों के सदस्य हैं। यह सुनवाई के दिन सुबह भेजा जाता है।"
        ),
    ),
    "mr": MorningTexts(
        subject="आजच्या सुनावण्या, {date}",
        intro="Verdictum मधील आपल्या प्रकरणांच्या या सुनावण्या आज, {date} रोजी आहेत:",
        footer=(
            "आपण Verdictum मध्ये या प्रकरणांचे सदस्य असल्यामुळे आपल्याला हा ई-मेल मिळाला आहे. तो सुनावणीच्या "
            "दिवशी सकाळी पाठवला जातो."
        ),
    ),
}


# --------------------------------------------------------------------------- hours
def evening_hour(firm: Firm, settings: Settings) -> int:
    """The local hour of the firm's evening reminder: its own, else the deployment default."""
    own = firm.hearing_reminder_hour
    return own if own is not None else settings.hearing_reminder_hour


def morning_hour(firm: Firm, settings: Settings) -> int:
    """The local hour of the firm's morning reminder: its own, else the deployment default."""
    own = firm.hearing_morning_reminder_hour
    return own if own is not None else settings.hearing_morning_reminder_hour


def _local(profile: str, now: datetime) -> datetime:
    return now.astimezone(ZoneInfo(profile_spec(profile).timezone))


# --------------------------------------------------------------------------- queue
def _chunks(values: Sequence[uuid.UUID], size: int) -> list[Sequence[uuid.UUID]]:
    return [values[i : i + size] for i in range(0, len(values), size)]


def reminder_day(profile: str, now: datetime, hour: int) -> date | None:
    """The day whose hearings get the evening reminder at ``now`` (tomorrow, local), or ``None`` before
    ``hour``."""
    local = _local(profile, now)
    if local.hour < hour:
        return None
    return local.date() + timedelta(days=1)


def morning_reminder_day(profile: str, now: datetime, hour: int) -> date | None:
    """The day whose hearings get the morning reminder at ``now`` (today, local), or ``None`` before
    ``hour``."""
    local = _local(profile, now)
    if local.hour < hour:
        return None
    return local.date()


def _claim_column(reminder: Reminder) -> Any:
    return Hearing.morning_reminder_queued_at if reminder == "morning" else Hearing.reminder_queued_at


def _switch_column(reminder: Reminder) -> Any:
    return User.hearing_reminders_morning if reminder == "morning" else User.hearing_reminders


def _not_started(after: time) -> Any:
    """A hearing without a time, or one whose time lies after ``after`` (the court's local clock)."""
    return or_(Hearing.hearing_time.is_(None), Hearing.hearing_time > after)


def _queue_for_firm(
    db: Session,
    firm_id: uuid.UUID,
    day: date,
    now: datetime,
    *,
    reminder: Reminder = "evening",
    not_started_after: time | None = None,
) -> int:
    """Claim the firm's hearings of ``day`` in open cases that have no claim of ``reminder`` yet (for the
    morning one only those not started after ``not_started_after``) and queue one job per recipient."""
    claim = _claim_column(reminder)
    open_cases = select(Case.id).where(Case.firm_id == firm_id, Case.status == "open")
    conditions: list[Any] = [
        Hearing.firm_id == firm_id,
        Hearing.hearing_date == day,
        claim.is_(None),
        Hearing.case_id.in_(open_cases),
    ]
    if not_started_after is not None:
        conditions.append(_not_started(not_started_after))
    claimed = db.execute(
        update(Hearing)
        .where(*conditions)
        .values({claim: now})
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
            _switch_column(reminder).is_(True),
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
                    "reminder": reminder,
                    "date": day.isoformat(),
                    "user_id": str(user_id),
                    "queued_at": now.isoformat(),
                    "hearing_ids": [str(hearing_id) for hearing_id in chunk],
                },
            )
    return len(claimed)


def _queue_morning(db: Session, firm: Firm, day: date, now: datetime) -> int:
    """The morning reminders of ``day`` (today, local): only hearings that have not started at ``now``."""
    clock = _local(firm.legal_profile, now).time().replace(tzinfo=None)
    return _queue_for_firm(db, firm.id, day, now, reminder="morning", not_started_after=clock)


def _log_queued(firm_id: uuid.UUID, reminder: Reminder, day: date, claimed: int, **extra: object) -> None:
    logger.info(
        "hearing_reminder.queued",
        extra={
            "firm_id": str(firm_id),
            "reminder": reminder,
            "day": day.isoformat(),
            "hearings": claimed,
            **extra,
        },
    )


def queue_due_reminders(
    session_factory: sessionmaker[Session], settings: Settings, *, now: datetime | None = None
) -> int:
    """Queue the reminders that are due in every firm (module docstring). Returns the hearings claimed (of
    both reminders)."""
    if not settings.hearing_reminders_enabled or not settings.mail_enabled:
        return 0
    current = now or utcnow()
    with session_factory() as db:  # ``firms`` has no RLS: the worker lists the firms without a tenant
        firm_ids = [
            firm_id
            for firm_id, profile in db.execute(select(Firm.id, Firm.legal_profile)).all()
            if profile_spec(profile).hearing_diary
        ]
    total = 0
    for firm_id in firm_ids:
        with session_factory() as db:
            set_tenant(db, firm_id)
            firm = db.get(Firm, firm_id)
            if firm is None:  # deleted meanwhile
                continue
            due: list[tuple[Reminder, date, int]] = []
            evening_day = reminder_day(firm.legal_profile, current, evening_hour(firm, settings))
            if evening_day is not None:
                due.append(("evening", evening_day, _queue_for_firm(db, firm.id, evening_day, current)))
            morning_day = morning_reminder_day(firm.legal_profile, current, morning_hour(firm, settings))
            if firm.hearing_morning_reminders and morning_day is not None:
                due.append(("morning", morning_day, _queue_morning(db, firm, morning_day, current)))
            db.commit()
        for reminder, day, claimed in due:
            if claimed:
                _log_queued(firm_id, reminder, day, claimed)
            total += claimed
    return total


def queue_firm_reminders_now(
    db: Session, firm: Firm, *, now: datetime | None = None, reminder: Reminder = "evening"
) -> tuple[date, int]:
    """Claim and queue the reminders of ``firm`` now, whatever the firm's hour: the evening ones of the next
    day (local), or with ``reminder="morning"`` the morning ones of today's hearings that have not started
    yet. The testing aid ``python -m verdictum.cli queue-hearing-reminders [--morning]`` (FU-45, FU-51).
    ``db`` must be scoped to the firm (``set_tenant``); the caller commits. Returns the day and the hearings
    claimed."""
    current = now or utcnow()
    today = _local(firm.legal_profile, current).date()
    if reminder == "morning":
        day, claimed = today, _queue_morning(db, firm, today, current)
    else:
        day = today + timedelta(days=1)
        claimed = _queue_for_firm(db, firm.id, day, current)
    if claimed:
        _log_queued(firm.id, reminder, day, claimed, via="cli")
    return day, claimed


# --------------------------------------------------------------------------- send
def _texts(user: User) -> ReminderTexts:
    return TEXTS.get(user.locale, TEXTS[DEFAULT_LANGUAGE])


def compose_email(
    rows: Sequence[tuple[Hearing, Case]],
    day: date,
    firm: Firm,
    user: User,
    settings: Settings,
    reminder: Reminder = "evening",
) -> tuple[str, str]:
    """``(subject, body)`` of the ``reminder`` of ``rows`` (hearings of ``day``) to ``user``, in their
    language."""
    texts = _texts(user)
    subject, intro, footer = texts.subject, texts.intro, texts.footer
    if reminder == "morning":
        morning = MORNING_TEXTS.get(user.locale, MORNING_TEXTS[DEFAULT_LANGUAGE])
        subject, intro, footer = morning.subject, morning.intro, morning.footer
    when = day.isoformat()
    lines = [texts.greeting.format(name=user.full_name), "", intro.format(date=when), ""]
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
        footer,
        texts.opt_out,
        f"{settings.public_url.rstrip('/')}/account/security",
        "",
    ]
    return f"Verdictum: {subject.format(date=when)} – {firm.name}", "\n".join(lines)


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


def _payload_reminder(payload: dict[str, Any]) -> Reminder | None:
    """``evening`` or ``morning``; a payload queued before the morning reminder existed has none: evening."""
    value = payload.get("reminder", "evening")
    if value == "morning":
        return "morning"
    if value == "evening":
        return "evening"
    return None


def reminder_rows(
    db: Session,
    job: Job,
    day: date,
    user: User,
    ids: Sequence[uuid.UUID],
    queued_at: datetime,
    *,
    reminder: Reminder = "evening",
    local_now: datetime | None = None,
) -> list[tuple[Hearing, Case]]:
    """The hearings of the job that still fall on ``day``, still carry the job's claim (``queued_at``) and are
    in an open case of ``user``'s own calendar (a member who put it there, FU-50). For the morning reminder
    also only while ``day`` is still today and the hearing has not started at ``local_now`` (the firm's local
    time, required for it)."""
    claim = _claim_column(reminder)
    member_cases = hearing_service.calendar_case_ids(job.firm_id, user.id)
    conditions: list[Any] = [
        Hearing.firm_id == job.firm_id,
        Case.firm_id == job.firm_id,
        Hearing.id.in_(ids),
        Hearing.hearing_date == day,
        claim.is_not(None),
        Case.status == "open",
        Case.id.in_(member_cases),
    ]
    if reminder == "morning":
        if local_now is None:
            raise ValueError("the morning reminder needs the firm's local time")
        if local_now.date() != day:
            return []
        conditions.append(_not_started(local_now.time().replace(tzinfo=None)))
    rows = db.execute(select(Hearing, Case).join(Case, Case.id == Hearing.case_id).where(*conditions)).all()
    pairs = []
    for hearing, case in rows:
        stamp = hearing.morning_reminder_queued_at if reminder == "morning" else hearing.reminder_queued_at
        if stamp is not None and ensure_utc(stamp) == queued_at:
            pairs.append((hearing, case))
    pairs.sort(key=lambda pair: hearing_service.sort_key(pair[0]))
    return pairs


@jobs.register_handler(HEARING_REMINDER_JOB)
def send_hearing_reminder(db: Session, job: Job) -> None:
    """Send one member the reminder (evening or morning) of their hearings of one day (module docstring)."""
    payload = job.payload if isinstance(job.payload, dict) else {}
    ids, day, user_id = _payload_ids(payload), _payload_day(payload), _payload_uuid(payload, "user_id")
    queued_at, reminder = _payload_moment(payload), _payload_reminder(payload)
    if ids is None or day is None or user_id is None or queued_at is None or reminder is None:
        raise jobs.JobFailure(
            "invalid_payload", "The reminder job has no valid day, user, reminder or hearings"
        )
    log_extra: dict[str, object] = {
        "job_id": str(job.id),
        "user_id": str(user_id),
        "day": day.isoformat(),
        "reminder": reminder,
    }
    settings = get_settings()
    if not settings.mail_enabled:
        logger.info("hearing_reminder.email_off", extra=log_extra)
        return
    user = db.scalar(select(User).where(User.id == user_id, User.firm_id == job.firm_id))
    firm = db.get(Firm, job.firm_id)
    if user is None or not user.is_active or firm is None:
        logger.info("hearing_reminder.no_recipient", extra=log_extra)
        return
    switched_on = user.hearing_reminders_morning if reminder == "morning" else user.hearing_reminders
    if not switched_on:  # switched off after the job was queued
        logger.info("hearing_reminder.switched_off", extra=log_extra)
        return
    if reminder == "morning" and not firm.hearing_morning_reminders:  # the firm switched it off meanwhile
        logger.info("hearing_reminder.switched_off_by_firm", extra=log_extra)
        return
    local_now = _local(firm.legal_profile, utcnow())
    rows = reminder_rows(db, job, day, user, ids, queued_at, reminder=reminder, local_now=local_now)
    if not rows:
        logger.info("hearing_reminder.nothing_left", extra=log_extra)
        return
    subject, body = compose_email(rows, day, firm, user, settings, reminder)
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
    "EVENING_HOURS",
    "HEARING_REMINDER_JOB",
    "MAX_HEARINGS_PER_JOB",
    "MORNING_HOURS",
    "MORNING_TEXTS",
    "REMINDERS",
    "TEXTS",
    "MorningTexts",
    "Reminder",
    "compose_email",
    "evening_hour",
    "morning_hour",
    "morning_reminder_day",
    "queue_due_reminders",
    "queue_firm_reminders_now",
    "reminder_day",
    "reminder_rows",
    "send_hearing_reminder",
]
