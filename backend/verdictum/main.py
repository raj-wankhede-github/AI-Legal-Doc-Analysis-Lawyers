"""ASGI application factory.

Run with ``uvicorn verdictum.main:app`` (the module attribute is created lazily on first access) or
``uvicorn --factory verdictum.main:create_app``. Tests call :func:`create_app` with their own ``Settings``.
"""

from __future__ import annotations

import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Any

from fastapi import FastAPI

from verdictum import __version__
from verdictum.api import (
    admin,
    analysis,
    auth,
    cases,
    documents,
    drafts,
    health,
    hearings,
    invitations,
    qa,
    templates,
    users,
)
from verdictum.config import Settings, get_settings
from verdictum.db import create_dev_schema, make_engine, make_session_factory
from verdictum.errors import install_exception_handlers
from verdictum.logging import configure_logging
from verdictum.security.middleware import SecurityMiddleware

logger = logging.getLogger("verdictum.main")


class StartupConfigurationError(RuntimeError):
    """Raised when the configuration is unsafe for the selected environment."""


def check_startup(settings: Settings) -> None:
    """Refuse to start production with unsafe configuration; warn loudly about the dev key elsewhere."""
    if settings.is_production:
        problems = settings.production_problems()
        if problems:
            raise StartupConfigurationError("Refusing to start in production: " + "; ".join(problems))
    elif settings.uses_dev_master_key:
        logger.warning(
            "Using the PUBLIC development master key. "
            "Never store real client documents with this configuration."
        )


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or get_settings()
    configure_logging(settings.log_level)
    check_startup(settings)

    engine = make_engine(settings)
    session_factory = make_session_factory(engine)
    if not settings.is_production:
        # Development/test convenience; production schemas are managed exclusively by Alembic migrations.
        create_dev_schema(engine, settings)

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        worker = None
        if settings.worker_embedded:
            from verdictum.worker import EmbeddedWorker

            worker = EmbeddedWorker(session_factory, settings)
            worker.start()
            logger.info("embedded worker started")
        try:
            yield
        finally:
            if worker is not None:
                worker.stop()
            engine.dispose()

    docs_enabled = not settings.is_production
    app = FastAPI(
        title="Verdictum API",
        version=__version__,
        docs_url="/api/docs" if docs_enabled else None,
        redoc_url=None,
        openapi_url="/api/openapi.json" if docs_enabled else None,
        swagger_ui_oauth2_redirect_url="/api/docs/oauth2-redirect" if docs_enabled else None,
        lifespan=lifespan,
    )
    app.state.settings = settings
    app.state.engine = engine
    app.state.session_factory = session_factory

    install_exception_handlers(app)
    app.add_middleware(SecurityMiddleware, settings=settings)

    app.include_router(auth.router, prefix="/api/auth")
    app.include_router(invitations.router, prefix="/api/invitations")
    for module in (health, users, cases, hearings, documents, analysis, qa, templates, drafts, admin):
        app.include_router(module.router, prefix="/api")
    return app


_app: FastAPI | None = None


def __getattr__(name: str) -> Any:
    """Lazily build ``app`` so importing this module (e.g. in tests) has no side effects."""
    global _app
    if name == "app":
        if _app is None:
            _app = create_app()
        return _app
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
