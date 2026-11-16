"""HTTP hardening: security headers, request ids, body limits, error envelopes and the 500 handler."""

from __future__ import annotations

import logging

from verdictum.security.middleware import CONTENT_SECURITY_POLICY, redact_path


def test_security_headers_on_api_responses(client):
    response = client.get("/api/health")
    assert response.status_code == 200
    h = response.headers
    assert h["content-security-policy"] == CONTENT_SECURITY_POLICY
    assert "frame-ancestors 'none'" in h["content-security-policy"]
    assert "default-src 'self'" in h["content-security-policy"]
    assert "object-src 'none'" in h["content-security-policy"]
    assert h["x-content-type-options"] == "nosniff"
    assert h["x-frame-options"] == "DENY"
    assert h["referrer-policy"] == "no-referrer"
    assert h["permissions-policy"] == "camera=(), microphone=(), geolocation=()"
    assert h["cross-origin-opener-policy"] == "same-origin"
    assert h["cache-control"] == "no-store"
    assert "strict-transport-security" not in h  # cookie_secure is false in tests
    assert len(h["x-request-id"]) >= 8


def test_headers_present_on_errors_too(client):
    response = client.get("/api/does-not-exist")
    assert response.status_code == 404
    body = response.json()
    assert body["error"]["code"] == "not_found"
    assert body["request_id"] == response.headers["x-request-id"]
    assert response.headers["x-content-type-options"] == "nosniff"
    assert response.headers["cache-control"] == "no-store"


def test_method_not_allowed_envelope(client):
    response = client.get("/api/auth/login")
    assert response.status_code == 405
    assert response.json()["error"]["code"] == "method_not_allowed"


def test_valid_incoming_request_id_is_echoed_invalid_is_replaced(client):
    echoed = client.get("/api/health", headers={"X-Request-ID": "trace-abc-12345"})
    assert echoed.headers["x-request-id"] == "trace-abc-12345"
    replaced = client.get("/api/health", headers={"X-Request-ID": "bad id with spaces\nInjected: header"})
    assert replaced.headers["x-request-id"] != "bad id with spaces\nInjected: header"
    assert " " not in replaced.headers["x-request-id"]


def test_validation_errors_use_envelope_with_fields(client):
    response = client.post("/api/auth/login", json={"email": "a@b.hu"})
    assert response.status_code == 422
    error = response.json()["error"]
    assert error["code"] == "validation_error"
    assert "password" in error["details"]["fields"]
    assert error["details"]["errors"][0]["field"] == "password"


def test_malformed_json_is_a_validation_error(client):
    response = client.post(
        "/api/auth/login", content=b"{not json", headers={"Content-Type": "application/json"}
    )
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "validation_error"


def test_json_body_limit_by_content_length(client):
    big = b'{"email": "a@b.hu", "password": "' + b"x" * (1024 * 1024) + b'"}'
    response = client.post("/api/auth/login", content=big, headers={"Content-Type": "application/json"})
    assert response.status_code == 413
    assert response.json()["error"]["code"] == "payload_too_large"
    assert response.headers["x-content-type-options"] == "nosniff"


def test_json_body_limit_for_chunked_streams(client):
    def stream():
        yield b'{"email": "a@b.hu", "password": "'
        for _ in range(40):
            yield b"y" * 32 * 1024
        yield b'"}'

    response = client.post("/api/auth/login", content=stream(), headers={"Content-Type": "application/json"})
    assert response.status_code == 413
    assert response.json()["error"]["code"] == "payload_too_large"


def test_multipart_limit_uses_upload_cap(make_settings):
    from tests.conftest import ApiClient
    from verdictum.main import create_app

    app = create_app(make_settings(max_upload_mb=1))
    c = ApiClient(app)
    try:
        files = {"file": ("big.pdf", b"%PDF-" + b"0" * (2 * 1024 * 1024 + 10), "application/pdf")}
        response = c.post("/api/auth/login", files=files)
        assert response.status_code == 413
        assert response.json()["error"]["code"] == "file_too_large"
        small = c.post("/api/auth/login", files={"file": ("a.pdf", b"%PDF-small", "application/pdf")})
        assert small.status_code == 422  # passes the size cap; login expects JSON
    finally:
        c.close()
        app.state.engine.dispose()


def test_unhandled_exception_returns_generic_500_without_internals(app, make_client):
    def explode() -> None:
        raise RuntimeError("database password is hunter2 and document text follows")

    app.add_api_route("/api/_test/explode", explode, methods=["GET"])
    c = make_client(raise_server_exceptions=False)
    response = c.get("/api/_test/explode")
    assert response.status_code == 500
    body = response.json()
    assert body["error"] == {
        "code": "internal_error",
        "message": "An internal error occurred",
        "details": None,
    }
    assert body["request_id"] == response.headers["x-request-id"]
    assert "hunter2" not in response.text
    assert "Traceback" not in response.text
    assert response.headers["content-security-policy"] == CONTENT_SECURITY_POLICY


def test_docs_available_outside_production_with_relaxed_csp(client):
    docs = client.get("/api/docs")
    assert docs.status_code == 200
    assert "cdn.jsdelivr.net" in docs.headers["content-security-policy"]
    assert client.get("/api/openapi.json").status_code == 200
    # the relaxed policy applies to the docs page only
    assert "jsdelivr" not in client.get("/api/health").headers["content-security-policy"]


def test_access_log_redacts_invitation_tokens(client, caplog):
    caplog.set_level(logging.INFO, logger="verdictum.access")
    client.get("/api/invitations/super-secret-invitation-token-value-123")
    paths = [getattr(r, "path", "") for r in caplog.records if r.name == "verdictum.access"]
    assert paths and all("super-secret" not in p for p in paths)
    assert "/api/invitations/[redacted]" in paths


def test_access_log_includes_user_id_for_authenticated_requests(client, db, caplog):
    from tests.factories import login, make_firm, make_user

    user = make_user(db, make_firm(db))
    login(client, user)
    caplog.set_level(logging.INFO, logger="verdictum.access")
    client.get("/api/auth/me")
    records = [r for r in caplog.records if r.name == "verdictum.access"]
    assert records[-1].user_id == str(user.id)
    assert records[-1].status == 200


def test_redact_path():
    assert redact_path("/api/invitations/abc/accept") == "/api/invitations/[redacted]/accept"
    assert redact_path("/api/cases/123") == "/api/cases/123"
    # the calendar subscription feed (FU-48)
    assert redact_path("/api/calendar/abcDEF-_123.ics") == "/api/calendar/[redacted]"
    assert redact_path("/api/hearings/upcoming.ics") == "/api/hearings/upcoming.ics"


def test_the_calendar_feed_may_be_kept_by_no_cache_at_all(client):
    response = client.get("/api/calendar/" + "A" * 43 + ".ics")
    assert response.status_code == 404
    assert response.headers["cache-control"] == "private, no-store"
    assert client.get("/api/hearings/upcoming.ics").headers["cache-control"] == "no-store"


def test_ready_and_health(client):
    assert client.get("/api/health").json() == {"status": "ok"}
    assert client.get("/api/ready").json() == {"status": "ok", "db": "ok"}


def test_ready_reports_database_outage(app, make_client, tmp_path):
    from sqlalchemy import create_engine
    from sqlalchemy.orm import sessionmaker

    # A directory is not a valid SQLite database file: every connection attempt fails immediately.
    broken = create_engine(f"sqlite:///{tmp_path.as_posix()}", hide_parameters=True)
    app.state.session_factory = sessionmaker(bind=broken)
    try:
        response = make_client().get("/api/ready")
        assert response.status_code == 503
        assert response.json()["error"]["code"] == "service_unavailable"
        assert tmp_path.name not in response.text
    finally:
        broken.dispose()
