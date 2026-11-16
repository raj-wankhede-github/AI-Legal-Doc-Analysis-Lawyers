"""The firm's hearing reminder times (``/api/admin/hearing-reminders``; India profile; follow-up FU-51).

Firm administrators only (other roles 403), India-profile firms only (404 elsewhere, as for every hearing
endpoint), the deployment defaults until the firm sets its own hours, the bounds (evening 14 to 22, morning 5
to 11, whole hours), ``null`` back to the default, the morning switch, the audit
(``firm.hearing_reminders_changed`` with the previous and the new values, nothing when nothing changed), what
``/api/auth/me`` then tells every user. That the reminder pass uses the firm's hours is tested in
``test_hearing_reminders.py``.
"""

from __future__ import annotations

from datetime import UTC, datetime

import pytest
from sqlalchemy import select

from tests.factories import login
from tests.fixtures.ingestion.builders import World, make_world
from verdictum.models import AuditEvent, Firm

PATH = "/api/admin/hearing-reminders"
ACTION = "firm.hearing_reminders_changed"


@pytest.fixture
def india(db, frozen_time) -> World:
    frozen_time.set(datetime(2026, 11, 16, 9, 0, tzinfo=UTC))
    return make_world(db, legal_profile="in")


def _client(make_client, user):
    client = make_client()
    login(client, user)
    return client


def _events(db) -> list[AuditEvent]:
    db.expire_all()
    return list(
        db.scalars(select(AuditEvent).where(AuditEvent.action == ACTION).order_by(AuditEvent.created_at))
    )


def test_the_deployment_defaults_apply_until_the_firm_sets_its_own(india, make_client):
    response = _client(make_client, india.admin).get(PATH)
    assert response.status_code == 200, response.text
    assert response.json() == {
        "timezone": "Asia/Kolkata",
        "deployment_enabled": True,
        "email_enabled": False,  # the test settings send no e-mail
        "evening": {"hour": 18, "default_hour": 18, "override": None, "min_hour": 14, "max_hour": 22},
        "morning_enabled": True,
        "morning": {"hour": 8, "default_hour": 8, "override": None, "min_hour": 5, "max_hour": 11},
    }


def test_an_administrator_sets_the_hours_and_the_morning_switch_and_each_change_is_audited(
    db, india, make_client
):
    admin = _client(make_client, india.admin)
    response = admin.patch(PATH, json={"evening_hour": 20, "morning_hour": 7})
    assert response.status_code == 200, response.text
    body = response.json()
    assert (body["evening"]["hour"], body["evening"]["override"]) == (20, 20)
    assert (body["morning"]["hour"], body["morning"]["override"]) == (7, 7)
    response = admin.patch(PATH, json={"morning_enabled": False, "evening_hour": None})
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["morning_enabled"] is False
    assert (body["evening"]["hour"], body["evening"]["override"]) == (18, None)  # back to the default
    assert (
        admin.patch(PATH, json={"morning_enabled": False, "morning_hour": 7}).status_code == 200
    )  # no change
    db.expire_all()
    firm = db.get(Firm, india.firm.id)
    assert (
        firm.hearing_reminder_hour,
        firm.hearing_morning_reminder_hour,
        firm.hearing_morning_reminders,
    ) == (
        None,
        7,
        False,
    )
    events = _events(db)
    assert [event.details for event in events] == [
        {
            "fields": ["evening_hour", "morning_hour"],
            "evening_hour": {"previous": 18, "new": 20, "previous_is_default": True, "new_is_default": False},
            "morning_hour": {"previous": 8, "new": 7, "previous_is_default": True, "new_is_default": False},
        },
        {
            "fields": ["evening_hour", "morning_enabled"],
            "evening_hour": {"previous": 20, "new": 18, "previous_is_default": False, "new_is_default": True},
            "morning_enabled": {"previous": True, "new": False},
        },
    ]
    assert all(
        (e.actor_user_id, e.target_type, e.target_id) == (india.admin.id, "firm", str(india.firm.id))
        for e in events
    )
    # every user of the firm learns the times through /api/auth/me (the Account security help text)
    me = _client(make_client, india.viewer).get("/api/auth/me").json()
    assert me["firm"]["hearing_reminder_times"] == {
        "timezone": "Asia/Kolkata",
        "evening_hour": 18,
        "morning_enabled": False,
        "morning_hour": 7,
    }


@pytest.mark.parametrize(
    ("body", "field"),
    [
        ({"evening_hour": 13}, "evening_hour"),
        ({"evening_hour": 23}, "evening_hour"),
        ({"morning_hour": 4}, "morning_hour"),
        ({"morning_hour": 12}, "morning_hour"),
        ({"evening_hour": 20, "morning_hour": 12}, "morning_hour"),
    ],
)
def test_hours_outside_their_bounds_are_refused_and_nothing_is_stored(db, india, make_client, body, field):
    response = _client(make_client, india.admin).patch(PATH, json=body)
    assert response.status_code == 422
    assert response.json()["error"]["details"]["fields"] == {field: ["out_of_range"]}
    db.expire_all()
    firm = db.get(Firm, india.firm.id)
    assert (firm.hearing_reminder_hour, firm.hearing_morning_reminder_hour) == (None, None)
    assert _events(db) == []


@pytest.mark.parametrize(
    "body",
    [
        {},
        {"evening_hour": "18"},
        {"evening_hour": 18.5},
        {"evening_hour": True},
        {"morning_enabled": None},
        {"morning_enabled": "yes"},
        {"morning_hour": 8, "timezone": "UTC"},
    ],
)
def test_malformed_requests_are_refused(india, make_client, body):
    assert _client(make_client, india.admin).patch(PATH, json=body).status_code == 422


def test_only_administrators_of_india_firms_have_the_setting(db, india, make_client):
    for name in ("owner", "editor", "viewer"):
        client = _client(make_client, getattr(india, name))
        assert client.get(PATH).status_code == 403, name
        assert client.patch(PATH, json={"evening_hour": 20}).status_code == 403, name
    hungarian = make_world(db)
    admin = _client(make_client, hungarian.admin)
    for method, body in (("get", None), ("patch", {"evening_hour": 20})):
        response = getattr(admin, method)(PATH, **({"json": body} if body else {}))
        assert (response.status_code, response.json()["error"]["code"]) == (404, "not_found"), method
    db.expire_all()
    assert db.get(Firm, hungarian.firm.id).hearing_reminder_hour is None
    assert _events(db) == []


def test_the_setting_needs_the_csrf_token(india, make_client):
    admin = _client(make_client, india.admin)
    admin.auto_csrf = False
    assert admin.patch(PATH, json={"evening_hour": 20}).json()["error"]["code"] == "csrf_failed"
