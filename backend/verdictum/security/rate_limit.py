"""Database-backed fixed-window rate limiting (no Redis needed; works on SQLite and PostgreSQL).

The increment is a single atomic ``INSERT … ON CONFLICT DO UPDATE … RETURNING`` statement, so concurrent
requests cannot lose updates. :class:`RateLimiter` runs each check in its *own* short transaction and commits
immediately, so counters persist even when the surrounding request is rolled back (e.g. a failed login).
"""

from __future__ import annotations

import hashlib
import math
from dataclasses import dataclass
from datetime import datetime, timedelta

from sqlalchemy import case, delete, literal, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.orm import Session, sessionmaker

from verdictum.config import Settings
from verdictum.db import UTCDateTime
from verdictum.models import RateLimitBucket
from verdictum.timeutils import utcnow

_MAX_KEY = 200


@dataclass(frozen=True)
class RateLimitResult:
    allowed: bool
    count: int
    limit: int
    retry_after: int  # seconds until the window resets (>= 1)


def bucket_key(key: str) -> str:
    """Keys longer than the column are shortened with a hash suffix (stable and collision resistant)."""
    if len(key) <= _MAX_KEY:
        return key
    return f"{key[:120]}:{hashlib.sha256(key.encode('utf-8')).hexdigest()}"


def _retry_after(window_start: datetime, window_s: int, now: datetime) -> int:
    remaining = (window_start + timedelta(seconds=window_s) - now).total_seconds()
    return max(1, math.ceil(remaining))


def check_and_increment(
    db: Session, key: str, limit: int, window_s: int, *, now: datetime | None = None
) -> RateLimitResult:
    """Count one hit for ``key``; ``allowed`` is False once the count exceeds ``limit`` in the window."""
    current = now or utcnow()
    cutoff = current - timedelta(seconds=window_s)
    k = bucket_key(key)
    insert_fn = pg_insert if db.get_bind().dialect.name == "postgresql" else sqlite_insert
    now_lit = literal(current, UTCDateTime())
    expired = RateLimitBucket.window_start <= literal(cutoff, UTCDateTime())
    upsert = (
        insert_fn(RateLimitBucket)
        .values(key=k, window_start=current, count=1)
        .on_conflict_do_update(
            index_elements=[RateLimitBucket.key],
            set_={
                "count": case((expired, 1), else_=RateLimitBucket.count + 1),
                "window_start": case((expired, now_lit), else_=RateLimitBucket.window_start),
            },
        )
        .returning(RateLimitBucket.count, RateLimitBucket.window_start)
    )
    count, window_start = db.execute(upsert).one()
    return RateLimitResult(
        allowed=count <= limit,
        count=count,
        limit=limit,
        retry_after=_retry_after(window_start, window_s, current),
    )


def peek(db: Session, key: str, limit: int, window_s: int, *, now: datetime | None = None) -> RateLimitResult:
    """Read without counting. ``allowed`` means one more hit would still be within ``limit``."""
    current = now or utcnow()
    bucket = db.scalar(select(RateLimitBucket).where(RateLimitBucket.key == bucket_key(key)))
    if bucket is None or bucket.window_start <= current - timedelta(seconds=window_s):
        return RateLimitResult(allowed=True, count=0, limit=limit, retry_after=window_s)
    return RateLimitResult(
        allowed=bucket.count < limit,
        count=bucket.count,
        limit=limit,
        retry_after=_retry_after(bucket.window_start, window_s, current),
    )


def reset(db: Session, key: str) -> None:
    db.execute(delete(RateLimitBucket).where(RateLimitBucket.key == bucket_key(key)))


def purge_expired(db: Session, *, older_than: timedelta = timedelta(days=1)) -> int:
    result = db.execute(delete(RateLimitBucket).where(RateLimitBucket.window_start < utcnow() - older_than))
    return int(getattr(result, "rowcount", 0) or 0)


class RateLimiter:
    """Rate limiter bound to a session factory; every operation commits in its own transaction."""

    def __init__(self, session_factory: sessionmaker[Session], settings: Settings) -> None:
        self._factory = session_factory
        self._settings = settings

    @property
    def enabled(self) -> bool:
        return self._settings.rate_limit_enabled

    def hit(self, key: str, limit: int, window_s: int) -> RateLimitResult:
        if not self.enabled:
            return RateLimitResult(allowed=True, count=0, limit=limit, retry_after=window_s)
        with self._factory() as db:
            result = check_and_increment(db, key, limit, window_s)
            db.commit()
            return result

    def peek(self, key: str, limit: int, window_s: int) -> RateLimitResult:
        if not self.enabled:
            return RateLimitResult(allowed=True, count=0, limit=limit, retry_after=window_s)
        with self._factory() as db:
            return peek(db, key, limit, window_s)

    def reset(self, key: str) -> None:
        with self._factory() as db:
            reset(db, key)
            db.commit()
