"""The minimal iCalendar writer of the hearing diary (``services/ics.py``) and the hearing events
(``services/hearing_calendar.py``): escaping, folding at 75 octets without splitting a Devanagari character,
timed and all-day events, the reminder and the texts of every interface language."""

from __future__ import annotations

from datetime import UTC, date, datetime, time, timedelta
from types import SimpleNamespace

import pytest

from verdictum.services import hearing_calendar
from verdictum.services.ics import CRLF, CalendarEvent, build_calendar, escape_text, fold_line

STAMP = datetime(2026, 11, 16, 9, 0, tzinfo=UTC)


def _unfold(text: str) -> str:
    return text.replace(CRLF + " ", "")


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ("Patil v. Kulkarni", "Patil v. Kulkarni"),
        ("Pune, Court 4; Hall B", "Pune\\, Court 4\\; Hall B"),
        ("a\\b", "a\\\\b"),
        ("line 1\r\nline 2\rline 3", "line 1\\nline 2\\nline 3"),
        ("bell\x07 and del\x7f", "bell and del"),
    ],
)
def test_text_values_are_escaped(value, expected):
    assert escape_text(value) == expected


def test_long_lines_fold_at_75_octets_without_splitting_a_character():
    line = "SUMMARY:सुनावणी: " + "पाटील विरुद्ध कुलकर्णी " * 6
    folded = fold_line(line)
    parts = folded.split(CRLF)
    assert len(parts) > 1
    for index, part in enumerate(parts):
        assert len(part.encode("utf-8")) <= 75
        if index:
            assert part.startswith(" ")
    assert _unfold(folded) == line  # every character survives, none is cut in half
    assert fold_line("SHORT:line") == "SHORT:line"


def test_a_calendar_with_a_timed_and_an_all_day_event():
    events = [
        CalendarEvent(
            uid="1@verdictum",
            start=datetime(2026, 11, 20, 5, 0, tzinfo=UTC),
            end=datetime(2026, 11, 20, 6, 0, tzinfo=UTC),
            summary="Hearing: Patil v. Kulkarni",
            location="Pune, Court hall 4",
            description="Purpose: Evidence\nLink",
            url="https://verdictum.example/cases/1/hearings",
            alarm_before=timedelta(days=1),
        ),
        CalendarEvent(uid="2@verdictum", start=date(2026, 11, 21), end=date(2026, 11, 22), summary="Hearing"),
    ]
    text = build_calendar(events, name="Verdictum hearings", stamp=STAMP)
    assert text.startswith("BEGIN:VCALENDAR\r\nVERSION:2.0\r\nPRODID:-//Verdictum//Hearing diary//EN\r\n")
    assert text.endswith("END:VCALENDAR\r\n")
    assert "\n" not in text.replace(CRLF, "")  # CRLF only
    lines = _unfold(text).split(CRLF)
    assert lines.count("BEGIN:VEVENT") == 2 and lines.count("DTSTAMP:20261116T090000Z") == 2
    assert "DTSTART:20261120T050000Z" in lines and "DTEND:20261120T060000Z" in lines
    assert "DTSTART;VALUE=DATE:20261121" in lines and "DTEND;VALUE=DATE:20261122" in lines
    assert "LOCATION:Pune\\, Court hall 4" in lines
    assert "DESCRIPTION:Purpose: Evidence\\nLink" in lines
    assert "TRIGGER:-P1D" in lines and lines.count("BEGIN:VALARM") == 1
    # a downloaded file asks for no refresh; only the subscription feed does (FU-48)
    assert not any(line.startswith(("REFRESH-INTERVAL", "X-PUBLISHED-TTL")) for line in lines)


@pytest.mark.parametrize(
    ("interval", "period"), [(timedelta(hours=6), "PT6H"), (timedelta(days=1), "P1D"), (timedelta(0), "PT0S")]
)
def test_a_subscription_feed_carries_its_refresh_interval(interval, period):
    lines = build_calendar([], name="n", stamp=STAMP, refresh_interval=interval).split(CRLF)
    assert f"REFRESH-INTERVAL;VALUE=DURATION:{period}" in lines and f"X-PUBLISHED-TTL:{period}" in lines
    assert lines.index(f"X-PUBLISHED-TTL:{period}") < lines.index("END:VCALENDAR")


@pytest.mark.parametrize(
    ("before", "trigger"),
    [(timedelta(days=1), "-P1D"), (timedelta(hours=18), "-PT18H"), (timedelta(minutes=90), "-PT1H30M")],
)
def test_reminder_durations(before, trigger):
    event = CalendarEvent(
        uid="x", start=date(2026, 1, 1), end=date(2026, 1, 2), summary="s", alarm_before=before
    )
    assert f"TRIGGER:{trigger}" in build_calendar([event], name="n", stamp=STAMP)


def _pair(**case_fields):
    hearing = SimpleNamespace(
        id="h1", case_id="c1", hearing_date=date(2026, 11, 20), hearing_time=time(10, 30), purpose="Evidence"
    )
    case = SimpleNamespace(
        id="c1",
        title="Patil v. Kulkarni",
        reference_no="IN/2026/7",
        court_name=None,
        court_hall=None,
        court_case_number=None,
        cnr_number=None,
        judge_name=None,
        **case_fields,
    )
    return hearing, case


def test_a_hearing_event_uses_the_court_time_and_falls_back_to_the_reference(make_settings):
    settings = make_settings(public_url="https://verdictum.example")
    hearing, case = _pair()
    firm = SimpleNamespace(legal_profile="in")
    event = hearing_calendar.hearing_event(
        hearing, case, firm=firm, texts=hearing_calendar.TEXTS["en"], settings=settings
    )
    assert event.start == datetime(2026, 11, 20, 5, 0, tzinfo=UTC)
    assert event.end - event.start == timedelta(hours=1)
    assert event.location is None
    assert event.description == (
        "Purpose: Evidence\nCase number: IN/2026/7\nOpen in Verdictum: https://verdictum.example/cases/c1/hearings"
    )
    hearing.hearing_time = None
    event = hearing_calendar.hearing_event(
        hearing, case, firm=firm, texts=hearing_calendar.TEXTS["en"], settings=settings
    )
    assert (event.start, event.end) == (date(2026, 11, 20), date(2026, 11, 21))


def test_every_language_has_calendar_texts():
    assert set(hearing_calendar.TEXTS) == {"en", "hu", "hi", "mr"}
    for texts in hearing_calendar.TEXTS.values():
        assert "{title}" in texts.summary and "{hall}" in texts.court_hall
    user = SimpleNamespace(locale="de")
    assert hearing_calendar.texts_for(user) is hearing_calendar.TEXTS["en"]
