"""The ``.ics`` files of the hearing diary: one hearing, or every upcoming hearing of the cases in a user's
own calendar (FU-50).

Each hearing becomes one event of an ``.ics`` file (:mod:`verdictum.services.ics`) in the interface language
of the user who downloads it (``users.locale``):

* **When:** a hearing with a time starts then (the court's local time in the profile's timezone, Asia/Kolkata,
  written in UTC) and lasts one hour; a hearing without a time is an all-day event of its day.
* **What:** *Hearing: <case title>*, the court and court hall as the location, and in the description the
  purpose, the case number, the CNR number, the judge and a link to the case's hearings in Verdictum.
* **Reminder:** a display reminder one day before (calendars that import files may keep their own setting).
* **UID:** ``<hearing id>@verdictum``, the same in every download, so a calendar that supports it updates an
  event it imported before.

Unlike the reminder e-mails, the file names the case: the user downloads it for their own calendar and decides
where to import it (``docs/security.md``). Labels in Hindi and Marathi are machine-written
(``docs/translations.md``).
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

from verdictum.config import Settings
from verdictum.languages import profile_spec
from verdictum.models import Case, Firm, Hearing, User
from verdictum.services.ics import CalendarEvent, build_calendar

EVENT_LENGTH = timedelta(hours=1)
ALARM_BEFORE = timedelta(days=1)
DEFAULT_LANGUAGE = "en"


@dataclass(frozen=True)
class CalendarTexts:
    calendar_name: str
    summary: str
    court_hall: str
    purpose: str
    case_number: str
    cnr_number: str
    judge: str
    link: str


TEXTS: dict[str, CalendarTexts] = {
    "en": CalendarTexts(
        calendar_name="Verdictum hearings",
        summary="Hearing: {title}",
        court_hall="Court hall {hall}",
        purpose="Purpose",
        case_number="Case number",
        cnr_number="CNR number",
        judge="Judge",
        link="Open in Verdictum",
    ),
    "hu": CalendarTexts(
        calendar_name="Verdictum tárgyalások",
        summary="Tárgyalás: {title}",
        court_hall="Tárgyalóterem: {hall}",
        purpose="Tárgy",
        case_number="Ügyszám",
        cnr_number="CNR-szám",
        judge="Bíró",
        link="Megnyitás a Verdictumban",
    ),
    "hi": CalendarTexts(
        calendar_name="Verdictum सुनवाइयाँ",
        summary="सुनवाई: {title}",
        court_hall="न्यायालय कक्ष {hall}",
        purpose="प्रयोजन",
        case_number="मामला संख्या",
        cnr_number="CNR संख्या",
        judge="न्यायाधीश",
        link="Verdictum में खोलें",
    ),
    "mr": CalendarTexts(
        calendar_name="Verdictum सुनावण्या",
        summary="सुनावणी: {title}",
        court_hall="न्यायालय कक्ष {hall}",
        purpose="उद्देश",
        case_number="प्रकरण क्रमांक",
        cnr_number="CNR क्रमांक",
        judge="न्यायाधीश",
        link="Verdictum मध्ये उघडा",
    ),
}


def texts_for(user: User) -> CalendarTexts:
    return TEXTS.get(user.locale, TEXTS[DEFAULT_LANGUAGE])


def hearings_url(settings: Settings, case_id: object) -> str:
    """The case's *Hearings* tab in the web interface (ids only)."""
    return f"{settings.public_url.rstrip('/')}/cases/{case_id}/hearings"


def hearing_event(
    hearing: Hearing, case: Case, *, firm: Firm, texts: CalendarTexts, settings: Settings
) -> CalendarEvent:
    """The calendar event of one hearing (module docstring)."""
    start: datetime | date
    end: datetime | date
    if hearing.hearing_time is not None:
        zone = ZoneInfo(profile_spec(firm.legal_profile).timezone)
        timed = datetime.combine(hearing.hearing_date, hearing.hearing_time, tzinfo=zone)
        start, end = timed, timed + EVENT_LENGTH
    else:
        start, end = hearing.hearing_date, hearing.hearing_date + timedelta(days=1)
    location = ", ".join(
        part
        for part in (
            case.court_name,
            texts.court_hall.format(hall=case.court_hall) if case.court_hall else None,
        )
        if part
    )
    url = hearings_url(settings, case.id)
    details = [
        (texts.purpose, hearing.purpose),
        (texts.case_number, case.court_case_number or case.reference_no),
        (texts.cnr_number, case.cnr_number),
        (texts.judge, case.judge_name),
    ]
    description = "\n".join(
        [f"{label}: {value}" for label, value in details if value] + [f"{texts.link}: {url}"]
    )
    return CalendarEvent(
        uid=f"{hearing.id}@verdictum",
        start=start,
        end=end,
        summary=texts.summary.format(title=case.title),
        location=location or None,
        description=description,
        url=url,
        alarm_before=ALARM_BEFORE,
    )


def hearings_ics(
    pairs: Iterable[tuple[Hearing, Case]],
    *,
    firm: Firm,
    user: User,
    settings: Settings,
    stamp: datetime,
    refresh_interval: timedelta | None = None,
) -> str:
    """The ``.ics`` text with one event per ``(hearing, case)`` in ``pairs`` (``refresh_interval``: the
    subscription feed's refresh hint, :func:`verdictum.services.ics.build_calendar`)."""
    texts = texts_for(user)
    events = [hearing_event(h, c, firm=firm, texts=texts, settings=settings) for h, c in pairs]
    return build_calendar(events, name=texts.calendar_name, stamp=stamp, refresh_interval=refresh_interval)


__all__ = ["TEXTS", "CalendarTexts", "hearing_event", "hearings_ics", "hearings_url", "texts_for"]
