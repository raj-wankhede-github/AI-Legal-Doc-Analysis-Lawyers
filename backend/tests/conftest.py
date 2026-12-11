"""Shared pytest fixtures for the whole backend test-suite.

Fixtures (all function-scoped, every test gets a fresh SQLite database in ``tmp_path``):

* ``settings``      — isolated :class:`Settings` (env ``test``, tmp storage, rate limiting ON with empty
                      buckets, demo LLM provider, OCR off). Installed as the process-wide settings.
* ``make_settings`` — factory ``make_settings(**overrides) -> Settings`` for tests needing custom settings.
* ``app``           — ``create_app(settings)``.
* ``db``            — a SQLAlchemy session on the app's engine (call ``db.expire_all()`` or
                      ``db.refresh(obj)`` after API calls to see changes made by request sessions).
* ``make_client``   — factory returning a NEW :class:`ApiClient` per call (independent cookie jars, so a test
                      can hold several logged-in users at once). Use
                      ``make_client(raise_server_exceptions=False)`` to observe 500 responses.
* ``client``        — one ``ApiClient``.
* ``frozen_time``   — freezes :func:`verdictum.timeutils.utcnow`; ``frozen_time.advance(minutes=31)``.

Set ``VERDICTUM_TEST_DATABASE_URL=postgresql+psycopg://...`` to run the suite against PostgreSQL (each test
drops and recreates the schema); tests marked ``@pytest.mark.postgres`` only run then.
"""

from __future__ import annotations

import base64
import os
from collections.abc import Callable, Iterator
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
from fastapi import FastAPI
from sqlalchemy.orm import Session
from starlette.testclient import TestClient

from verdictum import timeutils
from verdictum.config import Settings, override_settings
from verdictum.main import create_app

TEST_ORIGIN = "http://localhost:5173"
TEST_MASTER_KEY = base64.b64encode(bytes(range(32, 64))).decode("ascii")
PG_URL_ENV = "VERDICTUM_TEST_DATABASE_URL"
_UNSAFE = {"POST", "PUT", "PATCH", "DELETE"}


def pytest_collection_modifyitems(config: pytest.Config, items: list[pytest.Item]) -> None:
    if os.environ.get(PG_URL_ENV, "").startswith("postgresql"):
        return
    skip_pg = pytest.mark.skip(reason=f"requires PostgreSQL ({PG_URL_ENV})")
    for item in items:
        if "postgres" in item.keywords:
            item.add_marker(skip_pg)


# --------------------------------------------------------------------------- environment isolation
@pytest.fixture(autouse=True)
def _isolated_environment(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    """No developer/CI ``VERDICTUM_*`` variables leak into tests; clock and settings are always restored."""
    for key in list(os.environ):
        if (key.startswith("VERDICTUM_") and key != PG_URL_ENV) or key == "ANTHROPIC_API_KEY":
            monkeypatch.delenv(key, raising=False)
    yield
    timeutils.set_clock(None)
    override_settings(None)


def build_test_settings(tmp_path: Path, **overrides: Any) -> Settings:
    pg_url = os.environ.get(PG_URL_ENV, "")
    values: dict[str, Any] = {
        "env": "test",
        "database_url": pg_url
        if pg_url.startswith("postgresql")
        else f"sqlite:///{(tmp_path / 'test.db').as_posix()}",
        "master_key": TEST_MASTER_KEY,
        "storage_dir": tmp_path / "storage",
        "allowed_origins": [TEST_ORIGIN],
        "public_url": TEST_ORIGIN,
        "cookie_secure": False,
        "rate_limit_enabled": True,
        "llm_provider": "demo",
        "ocr_engine": "none",
        # No PDF export unless a test opts in: a LibreOffice on the machine is never run by accident.
        "libreoffice_path": str(tmp_path / "libreoffice-not-installed" / "soffice"),
        "worker_embedded": False,
        "log_level": "WARNING",
    }
    values.update(overrides)
    return Settings(_env_file=None, **values)  # type: ignore[call-arg]


def _reset_postgres_schema(settings: Settings) -> None:
    import verdictum.models  # noqa: F401
    from verdictum.db import Base, make_engine

    engine = make_engine(settings)
    try:
        Base.metadata.drop_all(engine)
    finally:
        engine.dispose()


@pytest.fixture
def make_settings(tmp_path: Path) -> Callable[..., Settings]:
    def factory(**overrides: Any) -> Settings:
        return build_test_settings(tmp_path, **overrides)

    return factory


@pytest.fixture
def settings(make_settings: Callable[..., Settings]) -> Iterator[Settings]:
    s = make_settings()
    if not s.is_sqlite:
        _reset_postgres_schema(s)
    override_settings(s)
    yield s
    override_settings(None)


@pytest.fixture
def app(settings: Settings) -> Iterator[FastAPI]:
    application = create_app(settings)
    yield application
    application.state.engine.dispose()


@pytest.fixture
def db(app: FastAPI) -> Iterator[Session]:
    session: Session = app.state.session_factory()
    try:
        yield session
    finally:
        session.close()


# --------------------------------------------------------------------------- HTTP client
class ApiClient(TestClient):
    """TestClient that behaves like the Verdictum SPA.

    * base URL and ``Origin`` header are ``http://localhost:5173`` (passes the origin check);
    * on unsafe methods the ``vd_csrf`` cookie is copied into ``X-CSRF-Token`` automatically (set
      ``auto_csrf = False`` or pass an explicit ``X-CSRF-Token`` header to test CSRF failures).
    """

    def __init__(self, app: FastAPI, *, raise_server_exceptions: bool = True) -> None:
        super().__init__(
            app,
            base_url=TEST_ORIGIN,
            raise_server_exceptions=raise_server_exceptions,
            headers={"Origin": TEST_ORIGIN, "User-Agent": "pytest-verdictum"},
        )
        self.auto_csrf = True

    # httpx stores host-only cookies for "localhost" under the domain "localhost.local".
    COOKIE_DOMAIN = "localhost.local"

    def get_cookie(self, name: str) -> str | None:
        for cookie in self.cookies.jar:
            if cookie.name == name and cookie.domain == self.COOKIE_DOMAIN:
                return cookie.value
        return None

    def set_cookie(self, name: str, value: str) -> None:
        """Replace a cookie exactly as the server would have set it (same domain/path)."""
        self.cookies.set(name, value, domain=self.COOKIE_DOMAIN, path="/")

    @property
    def csrf_token(self) -> str | None:
        return self.get_cookie("vd_csrf")

    @property
    def session_token(self) -> str | None:
        return self.get_cookie("vd_session")

    def request(self, method: str, url: Any, **kwargs: Any) -> Any:  # type: ignore[override]
        if self.auto_csrf and method.upper() in _UNSAFE:
            headers = dict(kwargs.get("headers") or {})
            if not any(name.lower() == "x-csrf-token" for name in headers):
                token = self.csrf_token
                if token:
                    headers["X-CSRF-Token"] = token
            kwargs["headers"] = headers
        return super().request(method, url, **kwargs)


@pytest.fixture
def make_client(app: FastAPI) -> Iterator[Callable[..., ApiClient]]:
    clients: list[ApiClient] = []

    def factory(*, raise_server_exceptions: bool = True) -> ApiClient:
        c = ApiClient(app, raise_server_exceptions=raise_server_exceptions)
        clients.append(c)
        return c

    yield factory
    for c in clients:
        c.close()


@pytest.fixture
def client(make_client: Callable[..., ApiClient]) -> ApiClient:
    return make_client()


# --------------------------------------------------------------------------- time
class FrozenClock:
    """Callable clock installed into :mod:`verdictum.timeutils`."""

    def __init__(self, start: datetime) -> None:
        self.now = timeutils.ensure_utc(start)

    def __call__(self) -> datetime:
        return self.now

    def advance(self, delta: timedelta | None = None, **kwargs: float) -> datetime:
        self.now = self.now + (delta if delta is not None else timedelta(**kwargs))
        return self.now

    def set(self, value: datetime) -> None:
        self.now = timeutils.ensure_utc(value)


@pytest.fixture
def frozen_time() -> Iterator[FrozenClock]:
    clock = FrozenClock(datetime(2026, 3, 2, 9, 0, 0, tzinfo=UTC))
    timeutils.set_clock(clock)
    yield clock
    timeutils.set_clock(None)
