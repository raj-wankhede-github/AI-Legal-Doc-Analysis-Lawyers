"""Court details of a case and the hearing diary API (India profile; the owner's decision of 2026-11-16).

Court details on create and update (India only, the CNR number's form, a filing date in the future), the
``next_hearing`` of the case list and detail, the hearing endpoints' permission matrix (members read, editors
and owners write, a firm admin without membership and every Hungarian firm get 404), the order, ``today`` and
the next hearing of a case's list, partial updates, each user's own calendar (FU-50: the cases a member added,
adding a hearing adds its case for its author, ``PUT``/``DELETE /cases/{id}/calendar``), the calendar of the
caller's cases, the ``.ics`` downloads and the audit trail (days and field names, never the purpose or outcome
text).
"""

from __future__ import annotations

import uuid
from datetime import UTC, date, datetime

import pytest
from sqlalchemy import select

from tests.factories import login, make_case, put_in_calendar
from tests.fixtures.ingestion.builders import World, make_world
from verdictum.models import AuditEvent, Case, Hearing

# 2026-11-16 09:00 UTC = 14:30 in Kolkata: "today" is 2026-11-16 in India.
NOW = datetime(2026, 11, 16, 9, 0, tzinfo=UTC)
TODAY = "2026-11-16"

COURT = {
    "court_name": "Civil Judge Senior Division, Pune",
    "court_case_number": "RCS 412/2026",
    "cnr_number": "mhpu-0100-1234-2026",
    "judge_name": "Smt. A. R. Kulkarni",
    "court_hall": "4",
    "filing_date": "2026-03-14",
    "opposing_advocate": "Adv. Rohan Joshi",
}


@pytest.fixture
def india(db, frozen_time) -> World:
    frozen_time.set(NOW)
    return make_world(db, legal_profile="in")


def _client(make_client, user):
    client = make_client()
    login(client, user)
    return client


def _audit(db, action: str) -> list[AuditEvent]:
    db.expire_all()
    return list(db.scalars(select(AuditEvent).where(AuditEvent.action == action)))


def _add(client, case_id, **body):
    response = client.post(f"/api/cases/{case_id}/hearings", json=body)
    assert response.status_code == 201, response.text
    return response.json()


def _hearing(db, case: Case, day: str, *, time: str | None = None, **fields) -> Hearing:
    hearing = Hearing(
        firm_id=case.firm_id,
        case_id=case.id,
        hearing_date=date.fromisoformat(day),
        hearing_time=datetime.strptime(time, "%H:%M").time() if time else None,
        created_by_id=case.created_by_id,
        **fields,
    )
    db.add(hearing)
    db.commit()
    return hearing


# --------------------------------------------------------------------------- court details
def test_an_indian_case_keeps_its_court_details_and_the_cnr_number_is_normalised(db, india, make_client):
    owner = _client(make_client, india.owner)
    response = owner.post(
        "/api/cases",
        json={
            "title": "Patil v. Kulkarni",
            "case_type": "civil_recovery",
            "procedural_stage": "filing",
            **COURT,
        },
    )
    assert response.status_code == 201, response.text
    body = response.json()
    assert {name: body[name] for name in COURT} == {**COURT, "cnr_number": "MHPU010012342026"}
    assert body["next_hearing"] is None
    # an update changes one field, clears another; the audit names the fields only
    response = owner.patch(
        f"/api/cases/{body['id']}", json={"court_hall": "Court Room 12", "opposing_advocate": None}
    )
    assert response.status_code == 200, response.text
    assert (response.json()["court_hall"], response.json()["opposing_advocate"]) == ("Court Room 12", None)
    [event] = _audit(db, "case.updated")
    assert event.details == {"fields": ["court_hall", "opposing_advocate"]}


@pytest.mark.parametrize(
    "value",
    ["MHPU01001234202", "MHPU0100123420261", "MHPU01001234202Ä", "MH PU 01 00 12 34 20 2#"],
)
def test_a_cnr_number_must_be_sixteen_letters_and_digits(india, make_client, value):
    owner = _client(make_client, india.owner)
    response = owner.patch(f"/api/cases/{india.case.id}", json={"cnr_number": value})
    assert response.status_code == 422
    [message] = response.json()["error"]["details"]["fields"]["cnr_number"]
    assert "invalid_cnr" in message


def test_a_filing_date_after_today_in_kolkata_is_refused(india, make_client, frozen_time):
    # 2026-11-16 19:00 UTC is already 2026-11-17 in Kolkata
    frozen_time.set(datetime(2026, 11, 16, 19, 0, tzinfo=UTC))
    owner = _client(make_client, india.owner)
    assert owner.patch(f"/api/cases/{india.case.id}", json={"filing_date": "2026-11-17"}).status_code == 200
    response = owner.patch(f"/api/cases/{india.case.id}", json={"filing_date": "2026-11-18"})
    assert response.status_code == 422
    assert response.json()["error"]["details"]["fields"] == {"filing_date": ["in_future"]}
    response = owner.patch(f"/api/cases/{india.case.id}", json={"filing_date": "1949-12-31"})
    assert response.status_code == 422


def test_only_the_owner_edits_court_details(india, make_client):
    editor = _client(make_client, india.editor)
    assert editor.patch(f"/api/cases/{india.case.id}", json={"court_hall": "7"}).status_code == 403


def test_a_hungarian_firm_has_no_court_details_and_no_next_hearing(db, make_client):
    world = make_world(db)
    owner = _client(make_client, world.owner)
    for field, value in COURT.items():
        response = owner.patch(f"/api/cases/{world.case.id}", json={field: value})
        assert response.status_code == 422, field
        assert response.json()["error"]["details"]["fields"] == {field: ["not_available"]}
    # clearing is accepted (nothing to clear), so the case stays editable
    assert owner.patch(f"/api/cases/{world.case.id}", json={"court_name": None}).status_code == 200
    response = owner.post(
        "/api/cases",
        json={"title": "Új ügy", "case_type": "polgari", "procedural_stage": "elsofoku", "court_hall": "3"},
    )
    assert response.status_code == 422
    detail = owner.get(f"/api/cases/{world.case.id}").json()
    assert all(detail[name] is None for name in COURT) and detail["next_hearing"] is None
    assert all(item["next_hearing"] is None for item in owner.get("/api/cases").json()["items"])


# --------------------------------------------------------------------------- next hearing
def test_the_case_list_and_detail_show_the_next_hearing(db, india, make_client):
    other = make_case(db, india.firm, india.owner, title="Shinde v. State")
    _hearing(db, india.case, "2026-11-10", purpose="Evidence")  # past
    _hearing(db, india.case, "2026-11-20", time="11:00")
    soonest = _hearing(db, india.case, TODAY, time="15:30")  # today is still upcoming
    _hearing(db, other, "2026-12-01")
    owner = _client(make_client, india.owner)
    items = {item["id"]: item for item in owner.get("/api/cases").json()["items"]}
    assert items[str(india.case.id)]["next_hearing"] == {
        "id": str(soonest.id),
        "hearing_date": TODAY,
        "hearing_time": "15:30",
    }
    assert items[str(other.id)]["next_hearing"]["hearing_date"] == "2026-12-01"
    assert items[str(other.id)]["next_hearing"]["hearing_time"] is None
    detail = owner.get(f"/api/cases/{india.case.id}").json()
    assert detail["next_hearing"]["id"] == str(soonest.id)
    # a firm admin who is no member sees the day and time in the case metadata, not the hearings
    admin = _client(make_client, india.admin)
    assert admin.get(f"/api/cases/{india.case.id}").json()["next_hearing"]["hearing_date"] == TODAY
    assert admin.get(f"/api/cases/{india.case.id}/hearings").status_code == 404


# --------------------------------------------------------------------------- permissions
def test_members_read_editors_write_and_everyone_else_gets_404(db, india, make_client):
    hearing = _hearing(db, india.case, "2026-11-20")
    base = f"/api/cases/{india.case.id}/hearings"
    one = f"{base}/{hearing.id}"
    for name, can_read, can_write in (
        ("owner", True, True),
        ("editor", True, True),
        ("viewer", True, False),
        ("admin", False, False),
        ("stranger", False, False),
        ("outsider", False, False),
    ):
        client = _client(make_client, getattr(india, name))
        read = client.get(base)
        assert read.status_code == (200 if can_read else 404), name
        assert client.get(f"{one}/calendar.ics").status_code == (200 if can_read else 404), name
        write_status = 201 if can_write else 403 if can_read else 404
        assert client.post(base, json={"hearing_date": "2026-12-01"}).status_code == write_status, name
        patch_status = 200 if can_write else 403 if can_read else 404
        assert client.patch(one, json={"purpose": name}).status_code == patch_status, name
    viewer = _client(make_client, india.viewer)
    assert viewer.delete(one).status_code == 403
    editor = _client(make_client, india.editor)
    assert editor.delete(one).status_code == 204
    assert editor.delete(one).status_code == 404


def test_a_hearing_of_another_case_is_not_found_through_this_case(db, india, make_client):
    other = make_case(db, india.firm, india.owner, title="Shinde v. State")
    hearing = _hearing(db, other, "2026-11-20")
    owner = _client(make_client, india.owner)
    wrong = f"/api/cases/{india.case.id}/hearings/{hearing.id}"
    assert owner.patch(wrong, json={"purpose": "x"}).status_code == 404
    assert owner.delete(wrong).status_code == 404
    assert owner.get(f"{wrong}/calendar.ics").status_code == 404


def test_every_hearing_endpoint_answers_404_in_a_hungarian_firm(db, make_client):
    world = make_world(db)
    hearing = _hearing(db, world.case, "2026-11-20")  # a row cannot come from the API, but stays hidden
    owner = _client(make_client, world.owner)
    base = f"/api/cases/{world.case.id}/hearings"
    for method, path, body in (
        ("get", base, None),
        ("post", base, {"hearing_date": "2026-12-01"}),
        ("patch", f"{base}/{hearing.id}", {"purpose": "x"}),
        ("delete", f"{base}/{hearing.id}", None),
        ("get", f"{base}/{hearing.id}/calendar.ics", None),
        ("put", f"/api/cases/{world.case.id}/calendar", None),
        ("delete", f"/api/cases/{world.case.id}/calendar", None),
        ("get", "/api/hearings?date_from=2026-11-01&date_to=2026-11-30", None),
        ("get", "/api/hearings/upcoming.ics", None),
    ):
        response = getattr(owner, method)(path, **({"json": body} if body is not None else {}))
        assert response.status_code == 404, (method, path)
        assert response.json()["error"]["code"] == "not_found"


# --------------------------------------------------------------------------- the diary of a case
def test_the_diary_is_ordered_latest_first_with_today_and_the_next_hearing(db, india, make_client):
    editor = _client(make_client, india.editor)
    base = f"/api/cases/{india.case.id}/hearings"
    past = _add(
        editor, india.case.id, hearing_date="2026-10-05", purpose="Framing of issues", outcome="Done."
    )
    later = _add(
        editor, india.case.id, hearing_date="2026-11-20", hearing_time="10:30:45", purpose="Evidence"
    )
    untimed = _add(editor, india.case.id, hearing_date="2026-11-20")
    assert later["hearing_time"] == "10:30"  # seconds dropped
    assert later["created_by"]["id"] == str(india.editor.id)
    body = editor.get(base).json()
    assert body["today"] == TODAY
    # latest first; on one day the timed hearing comes after the untimed one in time order, so before it here
    assert [item["id"] for item in body["items"]] == [later["id"], untimed["id"], past["id"]]
    assert body["next_hearing_id"] == untimed["id"]
    assert body["items"][2]["outcome"] == "Done."


def test_a_hearing_is_validated(india, make_client):
    editor = _client(make_client, india.editor)
    base = f"/api/cases/{india.case.id}/hearings"
    for body in (
        {},
        {"hearing_date": None},
        {"hearing_date": "1949-12-31"},
        {"hearing_date": "3000-01-01"},
        {"hearing_date": "2026-11-20", "hearing_time": "25:00"},
        {"hearing_date": "2026-11-20", "hearing_time": "10:00+05:30"},
        {"hearing_date": "2026-11-20", "purpose": "x" * 301},
        {"hearing_date": "2026-11-20", "outcome": "x" * 5001},
        {"hearing_date": "2026-11-20", "case_id": "x"},
    ):
        assert editor.post(base, json=body).status_code == 422, body
    created = _add(
        editor,
        india.case.id,
        hearing_date="2026-11-20",
        purpose="  Evidence\x07  ",
        outcome="Adjourned.\r\nNext: arguments.",
    )
    assert (created["purpose"], created["outcome"]) == ("Evidence", "Adjourned.\nNext: arguments.")
    response = editor.patch(f"{base}/{created['id']}", json={"hearing_date": None})
    assert response.status_code == 422


def test_an_update_changes_only_the_given_fields_and_a_moved_hearing_is_reminded_again(
    db, india, make_client
):
    editor = _client(make_client, india.editor)
    created = _add(editor, india.case.id, hearing_date="2026-11-20", hearing_time="10:30", purpose="Evidence")
    hearing = db.get(Hearing, uuid.UUID(created["id"]))
    assert hearing is not None
    hearing.reminder_queued_at = NOW
    hearing.morning_reminder_queued_at = NOW  # the morning reminder's claim (FU-51)
    db.commit()
    url = f"/api/cases/{india.case.id}/hearings/{created['id']}"
    response = editor.patch(url, json={"outcome": "Adjourned at the request of the defendant."})
    assert response.status_code == 200
    assert (response.json()["hearing_time"], response.json()["purpose"]) == ("10:30", "Evidence")
    db.expire_all()
    kept = db.get(Hearing, hearing.id)
    assert kept.reminder_queued_at is not None  # same day and time: still reminded
    assert kept.morning_reminder_queued_at is not None
    response = editor.patch(url, json={"hearing_time": None, "purpose": None})
    assert (response.json()["hearing_time"], response.json()["purpose"]) == (None, None)
    db.expire_all()
    moved = db.get(Hearing, hearing.id)
    assert moved.reminder_queued_at is None  # moved: a new reminder is due
    assert moved.morning_reminder_queued_at is None  # and a new morning one
    assert editor.patch(url, json={}).status_code == 200  # nothing changes, nothing is audited
    events = _audit(db, "case.hearing.updated")
    assert [event.details["fields"] for event in events] == [["outcome"], ["hearing_time", "purpose"]]


def test_the_audit_trail_records_days_and_field_names_but_no_text(db, india, make_client):
    editor = _client(make_client, india.editor)
    created = _add(
        editor, india.case.id, hearing_date="2026-11-20", purpose="Cross of PW-2 Suresh", outcome="Secret"
    )
    url = f"/api/cases/{india.case.id}/hearings/{created['id']}"
    editor.patch(url, json={"hearing_date": "2026-11-27"})
    editor.delete(url)
    [added] = _audit(db, "case.hearing.added")
    [updated] = _audit(db, "case.hearing.updated")
    [deleted] = _audit(db, "case.hearing.deleted")
    assert added.details == {"hearing_date": "2026-11-20"}
    assert updated.details == {
        "fields": ["hearing_date"],
        "hearing_date": "2026-11-27",
        "old_hearing_date": "2026-11-20",
    }
    assert deleted.details == {"hearing_date": "2026-11-27"}
    for event in (added, updated, deleted):
        assert (event.target_type, event.target_id, event.case_id) == (
            "hearing",
            created["id"],
            india.case.id,
        )
        assert event.actor_user_id == india.editor.id
        assert "Suresh" not in str(event.details) and "Secret" not in str(event.details)


def test_deleting_a_case_deletes_its_hearings(db, india, make_client):
    _hearing(db, india.case, "2026-11-20")
    owner = _client(make_client, india.owner)
    assert owner.delete(f"/api/cases/{india.case.id}").status_code == 204
    db.expire_all()
    assert db.scalars(select(Hearing)).all() == []


# --------------------------------------------------------------------------- calendar
def test_the_calendar_shows_the_hearings_of_the_callers_cases_in_the_range(db, india, make_client):
    india.case.court_name = "Civil Judge Senior Division, Pune"
    india.case.court_hall = "4"
    india.case.court_case_number = "RCS 412/2026"
    db.commit()
    mine = _hearing(db, india.case, "2026-11-20", time="10:30", purpose="Evidence")
    untimed = _hearing(db, india.case, "2026-11-20")
    _hearing(db, india.case, "2026-12-01")  # outside the range
    not_mine = make_case(db, india.firm, india.stranger, title="Shinde v. State")
    _hearing(db, not_mine, "2026-11-21")
    put_in_calendar(db, not_mine, india.stranger)  # another user's calendar
    put_in_calendar(db, india.case, india.owner)
    owner = _client(make_client, india.owner)
    response = owner.get("/api/hearings", params={"date_from": "2026-11-01", "date_to": "2026-11-30"})
    assert response.status_code == 200, response.text
    body = response.json()
    assert (body["today"], body["date_from"], body["date_to"]) == (TODAY, "2026-11-01", "2026-11-30")
    assert body["calendar_cases"] == 1
    assert [item["id"] for item in body["items"]] == [str(untimed.id), str(mine.id)]
    assert body["items"][1]["case"] == {
        "id": str(india.case.id),
        "title": india.case.title,
        "reference_no": None,
        "status": "open",
        "court_name": "Civil Judge Senior Division, Pune",
        "court_case_number": "RCS 412/2026",
        "court_hall": "4",
    }
    # a member who has not added the case, and a firm admin who is no member, see none of it (FU-50)
    for name in ("editor", "admin"):
        other = _client(make_client, getattr(india, name)).get(
            "/api/hearings", params={"date_from": "2026-11-01", "date_to": "2026-11-30"}
        )
        assert (other.json()["items"], other.json()["calendar_cases"]) == ([], 0), name


@pytest.mark.parametrize(
    ("params", "field"),
    [
        ({"date_from": "2026-11-30", "date_to": "2026-11-01"}, "date_to"),
        ({"date_from": "2026-01-01", "date_to": "2027-01-02"}, "date_to"),
        ({"date_from": "2026-11-01"}, "date_to"),
        ({"date_from": "x", "date_to": "2026-11-01"}, "date_from"),
    ],
)
def test_the_calendar_range_is_checked(india, make_client, params, field):
    owner = _client(make_client, india.owner)
    response = owner.get("/api/hearings", params=params)
    assert response.status_code == 422
    fields = response.json()["error"]["details"]["fields"]
    assert field in fields or f"query.{field}" in fields, fields


# --------------------------------------------------------------------------- .ics
def test_one_hearing_downloads_as_an_ics_file_in_the_users_language(db, india, make_client):
    india.case.court_name = "Civil Judge Senior Division, Pune"
    india.case.court_hall = "4"
    india.case.cnr_number = "MHPU010012342026"
    india.owner.locale = "hi"
    db.commit()
    hearing = _hearing(db, india.case, "2026-11-20", time="10:30", purpose="Evidence")
    owner = _client(make_client, india.owner)
    response = owner.get(f"/api/cases/{india.case.id}/hearings/{hearing.id}/calendar.ics")
    assert response.status_code == 200
    assert response.headers["content-type"] == "text/calendar; charset=utf-8"
    assert response.headers["content-disposition"] == 'attachment; filename="hearing-2026-11-20.ics"'
    text = response.content.decode("utf-8")
    unfolded = text.replace("\r\n ", "")
    assert f"UID:{hearing.id}@verdictum" in unfolded
    assert "DTSTART:20261120T050000Z" in unfolded  # 10:30 in Kolkata
    assert "DTEND:20261120T060000Z" in unfolded
    assert f"SUMMARY:सुनवाई: {india.case.title}" in unfolded
    assert "LOCATION:Civil Judge Senior Division\\, Pune\\, न्यायालय कक्ष 4" in unfolded
    assert "प्रयोजन: Evidence\\nCNR संख्या: MHPU010012342026" in unfolded
    assert f"/cases/{india.case.id}/hearings" in unfolded
    [event] = _audit(db, "hearing.calendar_downloaded")
    assert event.details == {"scope": "hearing", "hearings": 1}
    assert (event.target_type, event.target_id) == ("hearing", str(hearing.id))


def test_upcoming_hearings_download_from_today_on(db, india, make_client):
    _hearing(db, india.case, "2026-11-10")  # past: left out
    today = _hearing(db, india.case, TODAY)
    later = _hearing(db, india.case, "2027-02-01", time="11:00")
    not_mine = make_case(db, india.firm, india.stranger)
    _hearing(db, not_mine, "2026-11-21")
    put_in_calendar(db, india.case, india.owner)
    owner = _client(make_client, india.owner)
    response = owner.get("/api/hearings/upcoming.ics")
    assert response.status_code == 200
    assert response.headers["content-disposition"] == 'attachment; filename="verdictum-hearings.ics"'
    text = response.content.decode("utf-8").replace("\r\n ", "")
    assert text.count("BEGIN:VEVENT") == 2
    assert text.index(f"UID:{today.id}") < text.index(f"UID:{later.id}")
    assert "DTSTART;VALUE=DATE:20261116" in text and "DTEND;VALUE=DATE:20261117" in text
    assert "X-WR-CALNAME:Verdictum hearings" in text
    [event] = _audit(db, "hearing.calendar_downloaded")
    assert event.details == {"scope": "upcoming", "hearings": 2}
    assert event.case_id is None


def test_the_upcoming_file_holds_only_the_cases_of_the_callers_own_calendar(db, india, make_client):
    """FU-50: a member's ``upcoming.ics`` follows their calendar, not their memberships."""
    _hearing(db, india.case, "2026-11-20")
    viewer = _client(make_client, india.viewer)
    text = viewer.get("/api/hearings/upcoming.ics").content.decode("utf-8")
    assert "BEGIN:VEVENT" not in text
    assert viewer.put(f"/api/cases/{india.case.id}/calendar").status_code == 204
    text = viewer.get("/api/hearings/upcoming.ics").content.decode("utf-8")
    assert text.count("BEGIN:VEVENT") == 1


# --------------------------------------------------------------------------- each user's own calendar (FU-50)
def test_adding_a_hearing_puts_the_case_into_its_authors_calendar_only(db, india, make_client):
    editor = _client(make_client, india.editor)
    base = f"/api/cases/{india.case.id}/hearings"
    assert editor.get(base).json()["in_my_calendar"] is False
    _add(editor, india.case.id, hearing_date="2026-11-20", purpose="Evidence")
    _add(editor, india.case.id, hearing_date="2026-11-27")  # already there: no second event
    assert editor.get(base).json()["in_my_calendar"] is True
    for name in ("owner", "viewer"):  # the other members add it themselves if they want it
        assert _client(make_client, getattr(india, name)).get(base).json()["in_my_calendar"] is False, name
    month = {"date_from": "2026-11-01", "date_to": "2026-11-30"}
    assert len(editor.get("/api/hearings", params=month).json()["items"]) == 2
    assert _client(make_client, india.owner).get("/api/hearings", params=month).json()["items"] == []
    [event] = _audit(db, "hearing.calendar_added")
    assert event.details == {"via": "hearing_added"}
    assert (event.actor_user_id, event.target_type, event.target_id) == (
        india.editor.id,
        "case",
        str(india.case.id),
    )
    assert event.case_id == india.case.id
    # updating or deleting hearings leaves the calendar alone
    hearing_id = editor.get(base).json()["items"][0]["id"]
    assert editor.delete(f"{base}/{hearing_id}").status_code == 204
    assert editor.get(base).json()["in_my_calendar"] is True


def test_any_member_adds_and_removes_the_case_in_their_own_calendar(db, india, make_client):
    _hearing(db, india.case, "2026-11-20", purpose="Evidence")
    path = f"/api/cases/{india.case.id}/calendar"
    month = {"date_from": "2026-11-01", "date_to": "2026-11-30"}
    viewer = _client(make_client, india.viewer)
    assert viewer.put(path).status_code == 204
    assert viewer.put(path).status_code == 204  # idempotent: audited once
    assert viewer.get(f"/api/cases/{india.case.id}/hearings").json()["in_my_calendar"] is True
    body = viewer.get("/api/hearings", params=month).json()
    assert ([item["purpose"] for item in body["items"]], body["calendar_cases"]) == (["Evidence"], 1)
    # someone else's calendar is untouched
    owner = _client(make_client, india.owner)
    assert owner.get("/api/hearings", params=month).json()["items"] == []
    assert viewer.delete(path).status_code == 204
    assert viewer.delete(path).status_code == 204
    assert viewer.get(f"/api/cases/{india.case.id}/hearings").json()["in_my_calendar"] is False
    assert viewer.get("/api/hearings", params=month).json()["items"] == []
    assert [e.details for e in _audit(db, "hearing.calendar_added")] == [{"via": "user"}]
    assert [e.details for e in _audit(db, "hearing.calendar_removed")] == [{"via": "user"}]
    assert {e.actor_user_id for e in _audit(db, "hearing.calendar_removed")} == {india.viewer.id}
    # the case's own views stay the same for every member
    assert owner.get(f"/api/cases/{india.case.id}").json()["next_hearing"]["hearing_date"] == "2026-11-20"
    assert len(owner.get(f"/api/cases/{india.case.id}/hearings").json()["items"]) == 1


def test_only_members_have_the_case_in_their_calendar_and_leaving_drops_it(db, india, make_client):
    path = f"/api/cases/{india.case.id}/calendar"
    for name in ("admin", "stranger", "outsider"):
        client = _client(make_client, getattr(india, name))
        for method in ("put", "delete"):
            response = getattr(client, method)(path)
            assert (response.status_code, response.json()["error"]["code"]) == (404, "not_found"), name
    assert _audit(db, "hearing.calendar_added") == []
    viewer = _client(make_client, india.viewer)
    assert viewer.put(path).status_code == 204
    owner = _client(make_client, india.owner)
    assert owner.delete(f"/api/cases/{india.case.id}/members/{india.viewer.id}").status_code == 204
    today_only = {"date_from": TODAY, "date_to": TODAY}
    assert viewer.get("/api/hearings", params=today_only).json()["calendar_cases"] == 0
    # added back as a member, the case is not in their calendar again until they add it
    response = owner.post(
        f"/api/cases/{india.case.id}/members", json={"user_id": str(india.viewer.id), "role": "viewer"}
    )
    assert response.status_code == 201, response.text
    assert viewer.get(f"/api/cases/{india.case.id}/hearings").json()["in_my_calendar"] is False


def test_the_calendar_endpoints_need_the_csrf_token(india, make_client):
    viewer = _client(make_client, india.viewer)
    viewer.auto_csrf = False
    for method in ("put", "delete"):
        response = getattr(viewer, method)(f"/api/cases/{india.case.id}/calendar")
        assert response.json()["error"]["code"] == "csrf_failed", method
