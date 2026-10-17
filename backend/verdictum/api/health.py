"""Liveness (``/api/health``) and readiness (``/api/ready``) probes. Unauthenticated, reveal nothing
internal."""

from __future__ import annotations

import logging

from fastapi import APIRouter, Depends
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from verdictum.api.deps import get_db
from verdictum.errors import AppError
from verdictum.schemas.common import HealthResponse, ReadyResponse

router = APIRouter(tags=["health"])
logger = logging.getLogger("verdictum.health")


@router.get("/health", response_model=HealthResponse)
def health() -> HealthResponse:
    return HealthResponse()


@router.get("/ready", response_model=ReadyResponse)
def ready(db: Session = Depends(get_db)) -> ReadyResponse:
    try:
        db.execute(text("SELECT 1"))
    except SQLAlchemyError as exc:
        logger.warning("readiness check failed", extra={"error_type": type(exc).__name__})
        raise AppError("service_unavailable", 503, "Database unavailable") from exc
    return ReadyResponse()
