"""The private calendar subscription link (``services/hearing_feed.py``, ``api/hearings.py``; FU-48).

Making a link (shown once, only its SHA-256 stored, audited), fetching the feed without a session (the
user's upcoming hearings of the cases in their own calendar, FU-50; ``private, no-store``, the refresh hint),
replacing and
revoking it, the answers to unknown, malformed and stale tokens (404 alike), a deactivated user and a firm
without a hearing diary, the revocation by a password change, an administrator's *Sign out everywhere* and
deactivation, the rate limits, Hungarian firms (404, nothing audited) and the token kept out of the logs.
"""

from __future__ import annotations

import hashlib
import logging
import re
from datetime import UTC, date, datetime
from urllib.parse import urlsplit

import pytest
from sqlalchemy import select

from tests.factories import DEFAULT_PASSWORD, login, make_case, put_in_calendar
from tests.fixtures.ingestion.builders import World, make_world
from verdictum.models import AuditEvent, Case, Hearing, User

# 2026-11-16 09:00 UTC = 14:30 in Kolkata: "today" is 2026-11-16 in India.
NOW = datetime(2026, 11, 16, 9, 0, tzinfo=UTC)
FEED_URL_RE = re.compile(r"^http://localhost:5173/api/calendar/([A-Za-z0-9_-]{43})\.ics$")
NEW_PASSWORD = "Uj-Biztonsagos-Jelmondat-2026"


@pytest.fixture
def india(db, frozen_time) -> World:
    frozen_time.set(NOW)
    return make_world(db, legal_profile="in")


def _client(make_client, user: User):
    client = make_client()
    login(client, user)
    return client


def _hearing(db, case: Case, day: str, **fields) -> Hearing:
    hearing = Hearing(
        firm_id=case.firm_id,
        case_id=case.id,
        hearing_date=date.fromisoformat(day),
        created_by_id=case.created_by_id,
        **fields,
    )
    db.add(hearing)
    db.commit()
    return hearing


def _audit(db, action: str) -> list[AuditEvent]:
    db.expire_all()
    return list(db.scalars(select(AuditEvent).where(AuditEvent.action == action)))


def _make_link(client) -> tuple[str, str]:
    """``POST /api/hearings/feed``; returns the link's path and its token."""
    response = client.post("/api/hearings/feed")
    assert response.status_code == 201, response.text
    match = FEED_URL_RE.fullmatch(response.json()["url"])
    assert match, response.json()
    return urlsplit(response.json()["url"]).path, match.group(1)


# --------------------------------------------------------------------------- the link and the feed
def test_a_link_is_shown_once_stored_hashed_and_fetched_without_a_session(db, india, make_client):
    _hearing(db, india.case, "2026-11-20", purpose="Evidence of PW-1")
    _hearing(db, india.case, "2026-11-10", purpose="Admission")  # past: not in the feed
    other_case = make_case(db, india.firm, india.stranger, title="Stranger's own case")
    _hearing(db, other_case, "2026-11-21", purpose="Not my case")  # the owner is no member
    put_in_calendar(db, india.case, india.owner)
    put_in_calendar(db, other_case, india.stranger)
    owner = _client(make_client, india.owner)
    assert owner.get("/api/hearings/feed").json() == {
        "active": False,
        "created_at": None,
        "last_used_at": None,
    }

    path, token = _make_link(owner)
    db.expire_all()
    stored = db.get(User, india.owner.id)
    assert stored.calendar_feed_token_hash == hashlib.sha256(token.encode()).hexdigest()  # only the hash
    status = owner.get("/api/hearings/feed").json()
    assert status["active"] is True and status["created_at"] and status["last_used_at"] is None
    assert token not in owner.get("/api/hearings/feed").text  # the link is never shown again
    [event] = _audit(db, "hearing.feed_created")
    assert event.details == {"replaced": False} and event.target_id == str(india.owner.id)
    assert token not in str(event.details) and stored.calendar_feed_token_hash not in str(event.details)

    calendar = make_client()  # a calendar app: no session cookie, no CSRF token
    response = calendar.get(path)
    assert response.status_code == 200, response.text
    assert response.headers["content-type"] == "text/calendar; charset=utf-8"
    assert response.headers["cache-control"] == "private, no-store"
    assert response.headers["content-disposition"] == 'inline; filename="verdictum-hearings.ics"'
    body = response.text
    assert body.startswith("BEGIN:VCALENDAR\r\n") and "REFRESH-INTERVAL;VALUE=DURATION:PT6H\r\n" in body
    assert "X-PUBLISHED-TTL:PT6H\r\n" in body
    assert body.count("BEGIN:VEVENT") == 1
    assert "Evidence of PW-1" in body and "Admission" not in body and "Not my case" not in body
    db.expire_all()
    assert db.get(User, india.owner.id).calendar_feed_used_at is not None
    assert owner.get("/api/hearings/feed").json()["last_used_at"] is not None
    assert _audit(db, "hearing.calendar_downloaded") == []  # fetches are not audited


def test_the_feed_follows_the_users_own_calendar_not_membership_or_the_firm_role(db, india, make_client):
    """FU-50: the viewer who added the case sees it; the owner, a member who did not, and a firm admin who is
    no member see nothing; once the owner adds the case, the same link holds it too."""
    _hearing(db, india.case, "2026-11-20", purpose="Evidence of PW-1")
    viewer = _client(make_client, india.viewer)
    assert viewer.put(f"/api/cases/{india.case.id}/calendar").status_code == 204
    viewer_path, _ = _make_link(viewer)
    owner = _client(make_client, india.owner)
    owner_path, _ = _make_link(owner)
    admin_path, _ = _make_link(_client(make_client, india.admin))  # a firm admin who is no member
    calendar = make_client()
    assert "Evidence of PW-1" in calendar.get(viewer_path).text
    assert "BEGIN:VEVENT" not in calendar.get(owner_path).text
    assert "BEGIN:VEVENT" not in calendar.get(admin_path).text
    assert owner.put(f"/api/cases/{india.case.id}/calendar").status_code == 204
    assert "Evidence of PW-1" in calendar.get(owner_path).text


def test_a_new_link_replaces_the_old_one_and_revoking_ends_it(db, india, make_client):
    owner = _client(make_client, india.owner)
    calendar = make_client()
    first, _ = _make_link(owner)
    second, _ = _make_link(owner)
    assert calendar.get(first).status_code == 404
    assert calendar.get(second).status_code == 200
    assert [e.details for e in _audit(db, "hearing.feed_created")] == [
        {"replaced": False},
        {"replaced": True},
    ]
    assert owner.delete("/api/hearings/feed").status_code == 204
    assert calendar.get(second).status_code == 404
    assert owner.get("/api/hearings/feed").json()["active"] is False
    assert owner.delete("/api/hearings/feed").status_code == 204  # idempotent, audited once
    assert [e.details for e in _audit(db, "hearing.feed_revoked")] == [{"reason": "user"}]
    db.expire_all()
    stored = db.get(User, india.owner.id)
    assert stored.calendar_feed_token_hash is None and stored.calendar_feed_created_at is None


def test_making_or_revoking_a_link_needs_the_csrf_token(db, india, make_client):
    owner = _client(make_client, india.owner)
    owner.auto_csrf = False
    assert owner.post("/api/hearings/feed").json()["error"]["code"] == "csrf_failed"
    assert owner.delete("/api/hearings/feed").json()["error"]["code"] == "csrf_failed"
    assert _audit(db, "hearing.feed_created") == []


def test_unknown_malformed_and_stale_tokens_all_answer_404_alike(db, india, make_client):
    owner = _client(make_client, india.owner)
    path, token = _make_link(owner)
    outsider_path, _ = _make_link(_client(make_client, make_world(db, legal_profile="in").owner))
    calendar = make_client()
    assert calendar.get(outsider_path).status_code == 200  # another firm's link serves only its own firm
    answers = [
        calendar.get(f"/api/calendar/{candidate}.ics")
        for candidate in (
            "A" * 43,  # well-formed, unknown
            token[:-2],  # too short to be one of ours, still well-formed: unknown
            "short",  # malformed
            "not%20a%20token",  # malformed
        )
    ]
    owner.delete("/api/hearings/feed")
    answers.append(calendar.get(path))  # revoked
    for response in answers:
        assert response.status_code == 404
        assert response.json()["error"]["code"] == "not_found"
        assert "text/calendar" not in response.headers["content-type"]


def test_the_feed_stops_for_a_deactivated_user_and_a_firm_without_a_hearing_diary(db, india, make_client):
    path, _ = _make_link(_client(make_client, india.owner))
    calendar = make_client()
    user = db.get(User, india.owner.id)
    user.is_active = False
    db.commit()
    assert calendar.get(path).status_code == 404
    user.is_active = True
    db.commit()
    assert calendar.get(path).status_code == 200
    india.firm.legal_profile = "hu"  # (only the API's profile check matters here)
    db.commit()
    assert calendar.get(path).status_code == 404


# --------------------------------------------------------------------------- revocation
def test_a_password_change_sign_out_everywhere_and_deactivation_revoke_the_link(db, india, make_client):
    owner = _client(make_client, india.owner)
    admin = _client(make_client, india.admin)
    calendar = make_client()

    path, _ = _make_link(owner)
    response = owner.post(
        "/api/auth/password", json={"current_password": DEFAULT_PASSWORD, "new_password": NEW_PASSWORD}
    )
    assert response.status_code == 204, response.text
    assert calendar.get(path).status_code == 404

    path, _ = _make_link(owner)
    assert admin.post(f"/api/admin/users/{india.owner.id}/revoke-sessions").status_code == 200
    assert calendar.get(path).status_code == 404

    owner = make_client()
    login(owner, india.owner, NEW_PASSWORD)
    path, _ = _make_link(owner)
    assert admin.patch(f"/api/admin/users/{india.owner.id}", json={"is_active": False}).status_code == 200
    assert admin.patch(f"/api/admin/users/{india.owner.id}", json={"is_active": True}).status_code == 200
    assert calendar.get(path).status_code == 404  # reactivation does not bring the old link back

    revoked = _audit(db, "hearing.feed_revoked")
    assert [e.details["reason"] for e in revoked] == [
        "password_changed",
        "signed_out_everywhere",
        "deactivated",
    ]
    assert [e.actor_user_id for e in revoked] == [india.owner.id, india.admin.id, india.admin.id]
    assert all(e.target_id == str(india.owner.id) for e in revoked)


def test_revoking_without_a_link_audits_nothing(db, india, make_client):
    owner = _client(make_client, india.owner)
    response = owner.post(
        "/api/auth/password", json={"current_password": DEFAULT_PASSWORD, "new_password": NEW_PASSWORD}
    )
    assert response.status_code == 204
    assert _audit(db, "hearing.feed_revoked") == []


# --------------------------------------------------------------------------- limits, Hungary, logs
def test_feed_fetches_are_rate_limited_per_ip(db, india, make_client, monkeypatch):
    monkeypatch.setattr("verdictum.api.hearings.FEED_IP_LIMIT", 3)
    path, _ = _make_link(_client(make_client, india.owner))
    calendar = make_client()
    assert calendar.get(path).status_code == 200
    assert calendar.get("/api/calendar/" + "B" * 43 + ".ics").status_code == 404  # unknown tokens count too
    assert calendar.get(path).status_code == 200
    limited = calendar.get(path)
    assert limited.status_code == 429 and limited.json()["error"]["code"] == "rate_limited"
    assert "retry-after" in limited.headers


def test_making_links_is_rate_limited_per_user(db, india, make_client):
    owner = _client(make_client, india.owner)
    for _ in range(10):
        _make_link(owner)
    response = owner.post("/api/hearings/feed")
    assert response.status_code == 429 and response.json()["error"]["code"] == "rate_limited"
    assert len(_audit(db, "hearing.feed_created")) == 10


def test_a_hungarian_firm_has_no_subscription_link(db, make_client, frozen_time):
    frozen_time.set(NOW)
    world = make_world(db)
    lawyer = _client(make_client, world.owner)
    assert lawyer.get("/api/hearings/feed").status_code == 404
    assert lawyer.post("/api/hearings/feed").status_code == 404
    assert lawyer.delete("/api/hearings/feed").status_code == 404
    db.expire_all()
    assert db.get(User, world.owner.id).calendar_feed_token_hash is None
    assert _audit(db, "hearing.feed_created") == [] and _audit(db, "hearing.feed_revoked") == []


def test_the_token_never_reaches_the_logs(db, india, make_client, caplog):
    owner = _client(make_client, india.owner)
    with caplog.at_level(logging.INFO):
        path, token = _make_link(owner)
        assert make_client().get(path).status_code == 200
        make_client().get("/api/calendar/" + "C" * 43 + ".ics")
    # The server's records (the test client's own ``httpx`` lines name the URL it requested, as clients do).
    server = [record for record in caplog.records if record.name.startswith("verdictum")]
    dumped = " ".join(f"{record.getMessage()} {vars(record)}" for record in server)
    assert token not in dumped and "C" * 43 not in dumped
    paths = [getattr(record, "path", None) for record in server if record.name == "verdictum.access"]
    assert paths.count("/api/calendar/[redacted]") == 2
