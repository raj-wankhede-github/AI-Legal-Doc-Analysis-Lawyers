"""A minimal iCalendar (RFC 5545) writer for the hearing diary's *Add to my calendar* files.

Only what the hearing files need: a ``VCALENDAR`` with ``VEVENT``s, each either timed (start and end in UTC,
``…Z``) or all-day (``VALUE=DATE``, the end day exclusive), with an optional ``VALARM`` reminder. Text values
are escaped (backslash, semicolon, comma, newline), lines end with CRLF and are folded at 75 octets of UTF-8
without splitting a character, so Devanagari case titles stay intact. Google Calendar, Outlook and the phone
calendars import such a file; the stable ``UID`` lets a calendar update an event it imported before instead of
adding a second one (where the calendar supports it).
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date, datetime, timedelta

from verdictum.timeutils import ensure_utc

PRODID = "-//Verdictum//Hearing diary//EN"
MAX_LINE_OCTETS = 75
CRLF = "\r\n"


@dataclass(frozen=True)
class CalendarEvent:
    """One event. ``start`` is a UTC datetime (timed) or a ``date`` (all-day); ``end`` likewise."""

    uid: str
    start: datetime | date
    end: datetime | date
    summary: str
    location: str | None = None
    description: str | None = None
    url: str | None = None
    # A display reminder this long before the start (``None``: no reminder).
    alarm_before: timedelta | None = None


def escape_text(value: str) -> str:
    """RFC 5545 §3.3.11 TEXT: escape ``\\``, ``;``, ``,`` and newlines; drop other control characters."""
    value = value.replace("\r\n", "\n").replace("\r", "\n")
    value = "".join(ch for ch in value if ch in "\n\t" or (ord(ch) >= 0x20 and ch != "\x7f"))
    return value.replace("\\", "\\\\").replace(";", "\\;").replace(",", "\\,").replace("\n", "\\n")


def fold_line(line: str) -> str:
    """Fold a content line at 75 octets (RFC 5545 §3.1), never inside a UTF-8 character."""
    pieces: list[str] = []
    current: list[str] = []
    size = 0
    limit = MAX_LINE_OCTETS
    for ch in line:
        width = len(ch.encode("utf-8"))
        if size + width > limit:
            pieces.append("".join(current))
            current, size = [], 0
            limit = MAX_LINE_OCTETS - 1  # continuation lines start with one space
        current.append(ch)
        size += width
    pieces.append("".join(current))
    return (CRLF + " ").join(pieces)


def _utc_stamp(value: datetime) -> str:
    return ensure_utc(value).strftime("%Y%m%dT%H%M%SZ")


def _when(name: str, value: datetime | date) -> str:
    if isinstance(value, datetime):
        return f"{name}:{_utc_stamp(value)}"
    return f"{name};VALUE=DATE:{value.strftime('%Y%m%d')}"


def _period(value: timedelta) -> str:
    """An RFC 5545 duration (``P1D``, ``PT6H``, ``PT30M``); ``PT0S`` for nothing or less."""
    seconds = int(value.total_seconds())
    if seconds <= 0:
        return "PT0S"
    days, rest = divmod(seconds, 86_400)
    hours, rest = divmod(rest, 3_600)
    minutes = rest // 60
    day_part = f"{days}D" if days else ""
    time_part = (f"{hours}H" if hours else "") + (f"{minutes}M" if minutes else "")
    return f"P{day_part}" + (f"T{time_part}" if time_part else "")


def _duration(value: timedelta) -> str:
    """A negative RFC 5545 duration (``-P1D``, ``-PT18H``, ``-PT30M``) for a reminder before the start."""
    period = _period(value)
    return period if period == "PT0S" else f"-{period}"


def _event_lines(event: CalendarEvent, stamp: datetime) -> list[str]:
    lines = [
        "BEGIN:VEVENT",
        f"UID:{escape_text(event.uid)}",
        f"DTSTAMP:{_utc_stamp(stamp)}",
        _when("DTSTART", event.start),
        _when("DTEND", event.end),
        f"SUMMARY:{escape_text(event.summary)}",
    ]
    if event.location:
        lines.append(f"LOCATION:{escape_text(event.location)}")
    if event.description:
        lines.append(f"DESCRIPTION:{escape_text(event.description)}")
    if event.url:
        lines.append(f"URL:{event.url}")
    if event.alarm_before is not None:
        lines += [
            "BEGIN:VALARM",
            "ACTION:DISPLAY",
            f"DESCRIPTION:{escape_text(event.summary)}",
            f"TRIGGER:{_duration(event.alarm_before)}",
            "END:VALARM",
        ]
    lines.append("END:VEVENT")
    return lines


def build_calendar(
    events: Iterable[CalendarEvent],
    *,
    name: str,
    stamp: datetime,
    refresh_interval: timedelta | None = None,
) -> str:
    """The text of an ``.ics`` file with ``events`` (``stamp``: the ``DTSTAMP`` of every event, UTC).

    ``refresh_interval`` (a subscribed feed): how often a calendar should fetch it again, written as
    ``REFRESH-INTERVAL`` (RFC 7986) and ``X-PUBLISHED-TTL`` (Outlook); calendars may keep their own pace.
    """
    lines = [
        "BEGIN:VCALENDAR",
        "VERSION:2.0",
        f"PRODID:{PRODID}",
        "CALSCALE:GREGORIAN",
        "METHOD:PUBLISH",
        f"X-WR-CALNAME:{escape_text(name)}",
    ]
    if refresh_interval is not None:
        period = _period(refresh_interval)
        lines += [f"REFRESH-INTERVAL;VALUE=DURATION:{period}", f"X-PUBLISHED-TTL:{period}"]
    for event in events:
        lines += _event_lines(event, stamp)
    lines.append("END:VCALENDAR")
    return "".join(fold_line(line) + CRLF for line in lines)


__all__ = ["CRLF", "MAX_LINE_OCTETS", "PRODID", "CalendarEvent", "build_calendar", "escape_text", "fold_line"]
