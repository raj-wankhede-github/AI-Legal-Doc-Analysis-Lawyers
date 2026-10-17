"""The single application clock.

Every piece of security-relevant code (sessions, lockouts, rate limits, MFA, invitations, jobs) MUST obtain
the current time through :func:`utcnow`. Tests freeze or advance time with :func:`set_clock` (see the
``frozen_time`` fixture in ``tests/conftest.py``); because the override lives inside this module, it is
honoured no matter whether callers did ``from verdictum.timeutils import utcnow`` or ``from verdictum import
timeutils``.
"""

from __future__ import annotations

from collections.abc import Callable
from datetime import UTC, datetime

_clock_override: Callable[[], datetime] | None = None


def utcnow() -> datetime:
    """Return the current time as a timezone-aware UTC datetime."""
    if _clock_override is not None:
        return ensure_utc(_clock_override())
    return datetime.now(UTC)


def set_clock(clock: Callable[[], datetime] | None) -> None:
    """Override the application clock (``None`` restores the real clock). Intended for tests only."""
    global _clock_override
    _clock_override = clock


def ensure_utc(value: datetime) -> datetime:
    """Return ``value`` as an aware UTC datetime. Naive datetimes are interpreted as UTC."""
    if value.tzinfo is None:
        return value.replace(tzinfo=UTC)
    return value.astimezone(UTC)


def isoformat(value: datetime | None) -> str | None:
    """ISO-8601 UTC string with a ``Z`` suffix (``None`` passes through)."""
    if value is None:
        return None
    return ensure_utc(value).isoformat().replace("+00:00", "Z")
