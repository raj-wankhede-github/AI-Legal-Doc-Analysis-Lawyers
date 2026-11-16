"""Access control for every ``/api/admin`` endpoint: admin only, own firm only, CSRF and MFA gating apply."""

from __future__ import annotations

import uuid
from string import Formatter
from typing import Any

import pytest

from tests.factories import enable_mfa, login, make_invitation
from tests.test_admin_support import World, error_code, make_job, make_world
from verdictum.models import Firm, Invitation, Job, TaxonomyItem, Template, User

UNSAFE = {"POST", "PUT", "PATCH", "DELETE"}


@pytest.fixture
def world(db, make_client) -> World:
    return make_world(db, make_client)


@pytest.fixture
def targets(world: World) -> dict[str, str]:
    """Ids of objects in OUR firm that the endpoints operate on."""
    db = world.db
    invitation, _ = make_invitation(db, world.firm, invited_by=world.admin)
    job = make_job(db, world.firm, kind="custom.kind")
    item = next(i for i in db.query(TaxonomyItem).filter_by(firm_id=world.firm.id, key="polgari"))
    return {
        "user": str(world.lawyer.id),
        "invitation": str(invitation.id),
        "job": str(job.id),
        "taxonomy": str(item.id),
    }


ENDPOINTS: list[tuple[str, str, dict[str, Any] | None]] = [
    ("GET", "/api/admin/users", None),
    ("PATCH", "/api/admin/users/{user}", {"role": "assistant"}),
    ("POST", "/api/admin/users/{user}/reset-mfa", None),
    ("POST", "/api/admin/users/{user}/revoke-sessions", None),
    ("POST", "/api/admin/users/{user}/unlock", None),
    ("POST", "/api/admin/invitations", {"email": "uj.kollega@example.hu", "role": "lawyer"}),
    ("GET", "/api/admin/invitations", None),
    ("DELETE", "/api/admin/invitations/{invitation}", None),
    ("GET", "/api/admin/settings", None),
    ("PATCH", "/api/admin/settings", {"name": "Átvett Iroda"}),
    ("POST", "/api/admin/settings/install-defaults", None),
    ("GET", "/api/admin/ai-settings", None),
    ("PATCH", "/api/admin/ai-settings", {"features": {"qa": {"model": "claude-haiku-5-5", "effort": "low"}}}),
    ("GET", "/api/admin/hearing-reminders", None),
    ("PATCH", "/api/admin/hearing-reminders", {"evening_hour": 19}),
    ("GET", "/api/admin/usage", None),
    ("GET", "/api/admin/usage/export.csv", None),
    ("GET", "/api/admin/audit", None),
    ("GET", "/api/admin/audit/export.csv", None),
    ("GET", "/api/admin/jobs", None),
    ("POST", "/api/admin/jobs/{job}/retry", None),
    ("GET", "/api/admin/taxonomy", None),
    (
        "POST",
        "/api/admin/taxonomy",
        {"kind": "case_type", "key": "uj_tipus", "label_hu": "Új", "label_en": "New"},
    ),
    ("PATCH", "/api/admin/taxonomy/{taxonomy}", {"label_en": "Hijacked"}),
]
OBJECT_ENDPOINTS = [e for e in ENDPOINTS if "{" in e[1]]


def _snapshot(world: World) -> dict[str, Any]:
    """Everything the endpoints could change, to prove refused requests changed nothing."""
    db = world.db
    db.expire_all()
    lawyer = db.get(User, world.lawyer.id)
    firm = db.get(Firm, world.firm.id)
    assert lawyer is not None and firm is not None
    return {
        "lawyer": (lawyer.role, lawyer.is_active, lawyer.mfa_enabled, lawyer.failed_login_count),
        "firm": (
            firm.name,
            firm.mfa_required,
            firm.monthly_ai_budget_usd,
            firm.legal_profile,
            firm.ai_model_settings,
            firm.hearing_reminder_hour,
            firm.hearing_morning_reminder_hour,
            firm.hearing_morning_reminders,
        ),
        "invitations": sorted((str(i.id), i.revoked_at) for i in db.query(Invitation).all()),
        "jobs": sorted((str(j.id), j.status, j.attempts) for j in db.query(Job).all()),
        "taxonomy": sorted((t.key, t.label_en, t.is_active) for t in db.query(TaxonomyItem).all()),
        "templates": db.query(Template).count(),
    }


@pytest.mark.parametrize("role", ["lawyer", "assistant"])
@pytest.mark.parametrize(("method", "path", "body"), ENDPOINTS)
def test_non_admin_roles_are_forbidden(world, targets, role, method, path, body):
    client = world.client(world.lawyer if role == "lawyer" else world.assistant)
    before = _snapshot(world)
    response = client.request(method, path.format(**targets), json=body)
    assert response.status_code == 403, response.text
    assert error_code(response) == "forbidden"
    assert _snapshot(world) == before


@pytest.mark.parametrize(("method", "path", "body"), ENDPOINTS)
def test_anonymous_requests_are_rejected(world, targets, client, method, path, body):
    response = client.request(method, path.format(**targets), json=body)
    # unsafe requests without a session fail authentication before anything else
    assert response.status_code == 401, response.text
    assert error_code(response) == "not_authenticated"


@pytest.mark.parametrize(("method", "path", "body"), OBJECT_ENDPOINTS)
def test_other_firms_admin_cannot_touch_our_objects(world, targets, method, path, body):
    client = world.client(world.other_admin)
    before = _snapshot(world)
    response = client.request(method, path.format(**targets), json=body)
    assert response.status_code == 404, response.text
    assert error_code(response) == "not_found"
    assert _snapshot(world) == before


def test_other_firms_admin_sees_only_their_own_firm(world, targets):
    client = world.client(world.other_admin)
    users = client.get("/api/admin/users").json()
    assert [u["id"] for u in users] == [str(world.other_admin.id)]
    assert client.get("/api/admin/invitations").json() == []
    assert client.get("/api/admin/jobs").json() == {"items": [], "total": 0}
    assert client.get("/api/admin/settings").json()["name"] == "Horváth Legal Kft."
    # the other firm has no taxonomy of its own in this setup beyond the factory defaults
    keys = {t["id"] for t in client.get("/api/admin/taxonomy").json()}
    assert targets["taxonomy"] not in keys
    audit_rows = client.get("/api/admin/audit").json()["items"]
    assert all(row["actor"] is None or row["actor"]["id"] == str(world.other_admin.id) for row in audit_rows)


def test_every_admin_route_is_admin_only(app, world):
    """Enumerates the API (OpenAPI schema) so that a future route cannot forget the admin dependency."""
    operations = {
        (method.upper(), path)
        for path, ops in app.openapi()["paths"].items()
        if path.startswith("/api/admin")
        for method in ops
    }
    placeholders = {
        "{user}": "{user_id}",
        "{invitation}": "{invitation_id}",
        "{job}": "{job_id}",
        "{taxonomy}": "{item_id}",
    }

    def route_key(path: str) -> str:
        for short, full in placeholders.items():
            path = path.replace(short, full)
        return path

    # the matrix above covers exactly the routes that exist
    assert operations == {(m, route_key(p)) for m, p, _ in ENDPOINTS}
    lawyer = world.client(world.lawyer)
    for method, template in sorted(operations):
        names = [field for _, field, _, _ in Formatter().parse(template) if field]
        path = template.format(**{name: uuid.uuid4() for name in names})
        response = lawyer.request(method, path, json={} if method in UNSAFE else None)
        assert response.status_code == 403, (method, template, response.text)
        assert error_code(response) == "forbidden"


def test_unsafe_admin_requests_need_csrf(world):
    client = world.admin_client
    client.auto_csrf = False
    response = client.patch(f"/api/admin/users/{world.lawyer.id}", json={"role": "assistant"})
    assert response.status_code == 403
    assert error_code(response) == "csrf_failed"
    response = client.patch(
        "/api/admin/settings", json={"name": "X"}, headers={"X-CSRF-Token": "forged-token-value"}
    )
    assert error_code(response) == "csrf_failed"
    world.db.expire_all()
    assert world.db.get(User, world.lawyer.id).role == "lawyer"


def test_admin_with_pending_mfa_is_blocked(world, settings, make_client):
    enable_mfa(world.db, world.admin, settings)
    client = make_client()
    assert login(client, world.admin)["mfa_required"] is True
    response = client.get("/api/admin/users")
    assert response.status_code == 403
    assert error_code(response) == "mfa_required"


def test_invalid_ids_are_validation_errors_and_unknown_ids_not_found(world):
    client = world.admin_client
    malformed = client.patch("/api/admin/users/not-a-uuid", json={"role": "lawyer"})
    assert malformed.status_code == 422 and error_code(malformed) == "validation_error"
    for method, path in [
        ("PATCH", f"/api/admin/users/{uuid.uuid4()}"),
        ("POST", f"/api/admin/users/{uuid.uuid4()}/reset-mfa"),
        ("POST", f"/api/admin/users/{uuid.uuid4()}/revoke-sessions"),
        ("POST", f"/api/admin/users/{uuid.uuid4()}/unlock"),
        ("DELETE", f"/api/admin/invitations/{uuid.uuid4()}"),
        ("POST", f"/api/admin/jobs/{uuid.uuid4()}/retry"),
        ("PATCH", f"/api/admin/taxonomy/{uuid.uuid4()}"),
    ]:
        body = {"role": "lawyer"} if path.startswith("/api/admin/users/") and method == "PATCH" else None
        if "taxonomy" in path:
            body = {"label_en": "X"}
        response = client.request(method, path, json=body)
        assert response.status_code == 404, (method, path, response.text)
        assert error_code(response) == "not_found"
