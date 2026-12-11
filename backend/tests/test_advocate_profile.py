"""The advocate's own details for court papers (``/api/auth/me/advocate-profile``, migration 0012)."""

from __future__ import annotations

from sqlalchemy import select

from tests.factories import login, make_firm, make_user
from verdictum.models import AuditEvent, User
from verdictum.services import advocate_profile

FULL = {
    "name": "Adv. A. B. Example",
    "designation": "Advocate, High Court",
    "enrolment_no": "MAH/0000/2020",
    "phone": "+91 90000 00000",
    "email": "office@advocate.example",
    "office_address": "Office 1, Example Road,\nPune 411000",
}
EMPTY = dict.fromkeys(advocate_profile.FIELDS)


def test_a_new_user_has_no_advocate_details(client, db):
    login(client, make_user(db, make_firm(db, legal_profile="in")))
    response = client.get("/api/auth/me/advocate-profile")
    assert response.status_code == 200, response.text
    assert response.json() == EMPTY


def test_the_details_are_saved_trimmed_and_audited_without_values(client, db):
    user = make_user(db, make_firm(db, legal_profile="in"))
    login(client, user)
    body = {
        **FULL,
        "name": f"  {FULL['name']}\x07 ",
        "office_address": "Office 1, Example Road,\r\nPune 411000  ",
    }
    response = client.put("/api/auth/me/advocate-profile", json=body)
    assert response.status_code == 200, response.text
    assert response.json() == FULL
    assert client.get("/api/auth/me/advocate-profile").json() == FULL
    db.expire_all()
    assert db.get(User, user.id).advocate_profile == FULL
    event = db.scalars(select(AuditEvent).where(AuditEvent.action == "user.updated")).one()
    assert event.details == {
        "fields": [f"advocate_profile.{name}" for name in advocate_profile.FIELDS],
        "self_service": True,
    }
    assert "Example" not in str(event.details)  # names of the fields only, never the values


def test_put_replaces_every_field_and_an_empty_profile_is_stored_as_null(client, db):
    user = make_user(db, make_firm(db, legal_profile="in"))
    login(client, user)
    assert client.put("/api/auth/me/advocate-profile", json=FULL).status_code == 200
    response = client.put("/api/auth/me/advocate-profile", json={"name": FULL["name"], "phone": "  "})
    assert response.status_code == 200, response.text
    assert response.json() == {**EMPTY, "name": FULL["name"]}  # left out or blank = cleared
    db.expire_all()
    assert db.get(User, user.id).advocate_profile == {"name": FULL["name"]}
    assert client.put("/api/auth/me/advocate-profile", json={}).json() == EMPTY
    db.expire_all()
    assert db.get(User, user.id).advocate_profile is None


def test_an_unchanged_profile_writes_no_audit_event(client, db):
    login(client, make_user(db, make_firm(db, legal_profile="in")))
    client.put("/api/auth/me/advocate-profile", json=FULL)
    client.put("/api/auth/me/advocate-profile", json=FULL)
    events = db.scalars(select(AuditEvent).where(AuditEvent.action == "user.updated")).all()
    assert len(events) == 1


def test_invalid_bodies_are_rejected(client, db):
    login(client, make_user(db, make_firm(db, legal_profile="in")))
    for bad in (
        {"name": "x" * 201},
        {"designation": "x" * 121},
        {"enrolment_no": "x" * 61},
        {"phone": "x" * 121},
        {"email": "x" * 255},
        {"office_address": "x" * 601},
        {"name": 3},
        {"bar_council": "Maharashtra & Goa"},  # unknown field
    ):
        assert client.put("/api/auth/me/advocate-profile", json=bad).status_code == 422, bad


def test_single_line_fields_lose_line_breaks_and_the_address_keeps_them(client, db):
    login(client, make_user(db, make_firm(db, legal_profile="in")))
    response = client.put(
        "/api/auth/me/advocate-profile", json={"name": "Adv. A.\nExample", "office_address": "Line 1\nLine 2"}
    )
    assert response.status_code == 200, response.text
    assert response.json()["name"] == "Adv. A. Example"
    assert response.json()["office_address"] == "Line 1\nLine 2"


def test_the_profile_needs_a_signed_in_user(client, db):
    assert client.get("/api/auth/me/advocate-profile").status_code == 401
    assert client.put("/api/auth/me/advocate-profile", json=FULL).status_code in (401, 403)


def test_each_user_has_their_own_details(make_client, db):
    firm = make_firm(db, legal_profile="in")
    first, second = make_user(db, firm), make_user(db, firm)
    one, two = make_client(), make_client()
    login(one, first)
    login(two, second)
    one.put("/api/auth/me/advocate-profile", json=FULL)
    assert two.get("/api/auth/me/advocate-profile").json() == EMPTY


def test_placeholder_mapping_falls_back_to_the_full_name_only_for_the_name(db):
    user = make_user(db, make_firm(db, legal_profile="in"), full_name="Asha Example")
    assert advocate_profile.placeholder_mapping(user) == {**EMPTY, "name": "Asha Example"}
    user.advocate_profile = {"name": "Adv. Asha Example", "phone": "   ", "email": 7}  # damaged row
    assert advocate_profile.placeholder_mapping(user) == {**EMPTY, "name": "Adv. Asha Example"}
    assert advocate_profile.placeholder_mapping(None) == EMPTY
