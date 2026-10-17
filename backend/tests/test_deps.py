"""Authorization helpers: firm roles, case membership, tenant scoping, rate-limit dependency, client IP."""

from __future__ import annotations

import uuid

import pytest
from fastapi import Depends
from starlette.requests import Request

from tests.factories import login, make_case, make_document, make_firm, make_user
from verdictum.api.deps import (
    CASE_ROLE_RANK,
    AuthContext,
    get_auth,
    get_case_for_user,
    load_case_scoped,
    rate_limit,
    require_firm_role,
)
from verdictum.errors import AppError
from verdictum.models import AuthSession, Document, DocumentPage, Firm
from verdictum.security.request_info import client_ip, user_agent


def _ctx(db, user) -> AuthContext:
    session = AuthSession(id=uuid.uuid4(), user_id=user.id, firm_id=user.firm_id, mfa_verified=True)
    return AuthContext(user=user, session=session, firm=db.get(Firm, user.firm_id))


@pytest.fixture
def world(db):
    firm = make_firm(db)
    other_firm = make_firm(db)
    owner = make_user(db, firm, role="lawyer")
    viewer = make_user(db, firm, role="assistant")
    editor = make_user(db, firm, role="lawyer")
    outsider = make_user(db, firm, role="lawyer")
    admin = make_user(db, firm, role="admin")
    foreign_admin = make_user(db, other_firm, role="admin")
    case = make_case(db, firm, owner, members={viewer: "viewer", editor: "editor"})
    doc = make_document(db, case, owner, pages=["Első bekezdés.\n\nMásodik bekezdés."])
    foreign_owner = make_user(db, other_firm)
    foreign_case = make_case(db, other_firm, foreign_owner)
    foreign_doc = make_document(db, foreign_case, foreign_owner)
    return locals()


def _status(fn) -> int:
    with pytest.raises(AppError) as excinfo:
        fn()
    return excinfo.value.status_code


def test_case_role_rank():
    assert CASE_ROLE_RANK["viewer"] < CASE_ROLE_RANK["editor"] < CASE_ROLE_RANK["owner"]


def test_get_case_for_user_membership_rules(db, world):
    case = world["case"]
    found, member = get_case_for_user(db, _ctx(db, world["viewer"]), case.id)
    assert found.id == case.id and member.role == "viewer"
    assert get_case_for_user(db, _ctx(db, world["owner"]), case.id, min_role="owner")[1].role == "owner"
    assert get_case_for_user(db, _ctx(db, world["editor"]), case.id, min_role="editor")[1].role == "editor"

    # too low a role on an accessible case -> 403
    assert (
        _status(lambda: get_case_for_user(db, _ctx(db, world["viewer"]), case.id, min_role="editor")) == 403
    )
    assert _status(lambda: get_case_for_user(db, _ctx(db, world["editor"]), case.id, min_role="owner")) == 403
    # non-member, missing case, other firm -> 404
    assert _status(lambda: get_case_for_user(db, _ctx(db, world["outsider"]), case.id)) == 404
    assert _status(lambda: get_case_for_user(db, _ctx(db, world["owner"]), uuid.uuid4())) == 404
    assert _status(lambda: get_case_for_user(db, _ctx(db, world["owner"]), world["foreign_case"].id)) == 404


def test_admin_metadata_access_is_opt_in_and_firm_bound(db, world):
    case = world["case"]
    admin = _ctx(db, world["admin"])
    assert _status(lambda: get_case_for_user(db, admin, case.id)) == 404  # no content access by default
    found, member = get_case_for_user(db, admin, case.id, min_role="owner", allow_admin_metadata=True)
    assert found.id == case.id and member is None
    # an admin of another firm never sees the case
    foreign_admin = _ctx(db, world["foreign_admin"])
    assert _status(lambda: get_case_for_user(db, foreign_admin, case.id, allow_admin_metadata=True)) == 404
    # a non-admin cannot use the metadata path
    outsider = _ctx(db, world["outsider"])
    assert _status(lambda: get_case_for_user(db, outsider, case.id, allow_admin_metadata=True)) == 404


def test_load_case_scoped(db, world):
    doc = world["doc"]
    assert load_case_scoped(db, _ctx(db, world["viewer"]), Document, doc.id).id == doc.id
    assert load_case_scoped(db, _ctx(db, world["editor"]), Document, doc.id, min_role="editor").id == doc.id
    assert (
        _status(lambda: load_case_scoped(db, _ctx(db, world["viewer"]), Document, doc.id, min_role="owner"))
        == 403
    )
    assert _status(lambda: load_case_scoped(db, _ctx(db, world["outsider"]), Document, doc.id)) == 404
    assert _status(lambda: load_case_scoped(db, _ctx(db, world["admin"]), Document, doc.id)) == 404
    assert (
        _status(lambda: load_case_scoped(db, _ctx(db, world["owner"]), Document, world["foreign_doc"].id))
        == 404
    )
    assert _status(lambda: load_case_scoped(db, _ctx(db, world["owner"]), Document, uuid.uuid4())) == 404
    with pytest.raises(TypeError):
        load_case_scoped(db, _ctx(db, world["owner"]), DocumentPage, uuid.uuid4())


def test_invalid_role_arguments():
    with pytest.raises(ValueError):
        require_firm_role("superuser")
    with pytest.raises(ValueError):
        require_firm_role()
    with pytest.raises(ValueError):
        rate_limit("x", 0, 60)
    with pytest.raises(ValueError):
        rate_limit("x", 1, 60, per="planet")  # type: ignore[arg-type]


def test_require_firm_role_and_tenant_scope_via_routes(app, make_client, db):
    seen: dict[str, object] = {}

    def admin_only(auth: AuthContext = Depends(require_firm_role("admin"))) -> dict[str, str]:
        return {"user": str(auth.user_id)}

    def whoami(request: Request, auth: AuthContext = Depends(get_auth)) -> dict[str, str]:
        seen["role"] = auth.role
        return {"firm": str(auth.firm_id)}

    app.add_api_route("/api/_test/admin-only", admin_only, methods=["GET"])
    app.add_api_route("/api/_test/whoami", whoami, methods=["GET"])

    firm = make_firm(db)
    admin, lawyer = make_user(db, firm, role="admin"), make_user(db, firm, role="lawyer")
    a, b = make_client(), make_client()
    login(a, admin)
    login(b, lawyer)
    assert a.get("/api/_test/admin-only").status_code == 200
    denied = b.get("/api/_test/admin-only")
    assert denied.status_code == 403 and denied.json()["error"]["code"] == "forbidden"
    assert b.get("/api/_test/whoami").json() == {"firm": str(firm.id)}
    assert make_client().get("/api/_test/admin-only").status_code == 401


def test_rate_limit_dependency_per_ip_and_per_user(app, make_client, db, frozen_time):
    def limited_ip() -> dict[str, bool]:
        return {"ok": True}

    def limited_user() -> dict[str, bool]:
        return {"ok": True}

    app.add_api_route(
        "/api/_test/ip",
        limited_ip,
        methods=["GET"],
        dependencies=[Depends(rate_limit("t-ip", 2, 60, per="ip"))],
    )
    app.add_api_route(
        "/api/_test/user", limited_user, methods=["GET"], dependencies=[Depends(rate_limit("t-user", 2, 60))]
    )
    c = make_client()
    assert c.get("/api/_test/ip").status_code == 200
    assert c.get("/api/_test/ip").status_code == 200
    blocked = c.get("/api/_test/ip")
    assert blocked.status_code == 429
    assert blocked.json()["error"]["code"] == "rate_limited"
    assert blocked.headers["Retry-After"] == "60"
    frozen_time.advance(seconds=61)
    assert c.get("/api/_test/ip").status_code == 200  # new window

    firm = make_firm(db)
    u1, u2 = make_user(db, firm), make_user(db, firm)
    c1, c2 = make_client(), make_client()
    login(c1, u1)
    login(c2, u2)
    for _ in range(2):
        assert c1.get("/api/_test/user").status_code == 200
    assert c1.get("/api/_test/user").status_code == 429
    assert c2.get("/api/_test/user").status_code == 200  # independent budget per user
    assert make_client().get("/api/_test/user").status_code == 401  # per-user limit implies authentication


def _req(headers=None, client=("10.0.0.5", 1234)):
    raw = [(k.lower().encode(), v.encode()) for k, v in (headers or {}).items()]
    return Request({"type": "http", "headers": raw, "client": client})


def test_client_ip_ignores_forwarded_for_unless_trusted(make_settings):
    untrusted = make_settings()
    trusted = make_settings(trust_proxy_headers=True)
    two_proxies = make_settings(trust_proxy_headers=True, trusted_proxy_count=2)
    req = _req({"X-Forwarded-For": "6.6.6.6, 198.51.100.4"})
    assert client_ip(req, untrusted) == "10.0.0.5"
    assert client_ip(req, trusted) == "198.51.100.4"  # right-most entry added by our proxy
    assert client_ip(req, two_proxies) == "6.6.6.6"
    assert client_ip(_req({"X-Forwarded-For": "not-an-ip"}), trusted) == "10.0.0.5"
    assert client_ip(_req({"X-Forwarded-For": "2001:db8::1"}), trusted) == "2001:db8::1"
    assert client_ip(_req(client=None), untrusted) == "unknown"


def test_user_agent_is_sanitised():
    assert user_agent(_req({"User-Agent": "A\x01B" + "c" * 400})) == "AB" + "c" * 298
    assert user_agent(_req()) is None
