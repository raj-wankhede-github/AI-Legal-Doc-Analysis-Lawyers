"""Background worker: ``python -m verdictum.worker`` (or the ``verdictum-worker`` script).

Polls the job table, runs due jobs (see :mod:`verdictum.jobs`), recovers stale locks and periodically performs
housekeeping (expired rate-limit buckets, long-expired sessions) and queues the e-mail reminders of the next
day's hearings (:mod:`verdictum.services.hearing_reminders`). Stops gracefully on SIGINT/SIGTERM.
:class:`EmbeddedWorker` runs the same loop in a daemon thread inside the API process (dev convenience,
``VERDICTUM_WORKER_EMBEDDED=true``).

At start-up the worker logs ``ocr.language_pack_missing`` once when a Tesseract model of the OCR allow-list
(``VERDICTUM_OCR_LANGUAGES``) is not installed. Tesseract does not fail for such a language: it warns, reads
the page with the remaining model (``eng``) and returns unusable low-confidence Latin text, stored with
``ocr_low_confidence`` (or re-read by vision where that is enabled). This log line and the OCR self-test
(:mod:`verdictum.ocr_selftest`) are what catch it.
"""

from __future__ import annotations

import argparse
import logging
import os
import signal
import socket
import threading
import time
from datetime import timedelta
from types import FrameType

from sqlalchemy import delete, or_
from sqlalchemy.orm import Session, sessionmaker

from verdictum.config import Settings, get_settings
from verdictum.db import create_dev_schema, make_engine, make_session_factory
from verdictum.jobs import load_handlers, run_pending_jobs
from verdictum.logging import configure_logging
from verdictum.models import AuthSession
from verdictum.security.rate_limit import purge_expired
from verdictum.services.hearing_reminders import queue_due_reminders
from verdictum.services.ingestion.ocr import missing_language_packs, ocr_languages
from verdictum.timeutils import utcnow

logger = logging.getLogger("verdictum.worker")

MAINTENANCE_INTERVAL_S = 600
SESSION_RETENTION = timedelta(days=30)
JOBS_PER_ITERATION = 10


def worker_identity() -> str:
    return f"{socket.gethostname()}-{os.getpid()}"[:100]


def run_maintenance(session_factory: sessionmaker[Session]) -> dict[str, int]:
    """Delete expired rate-limit buckets and sessions that ended more than 30 days ago."""
    cutoff = utcnow() - SESSION_RETENTION
    with session_factory() as db:
        buckets = purge_expired(db)
        result = db.execute(
            delete(AuthSession).where(or_(AuthSession.expires_at < cutoff, AuthSession.revoked_at < cutoff))
        )
        db.commit()
    sessions = int(getattr(result, "rowcount", 0) or 0)
    return {"rate_limit_buckets": buckets, "sessions": sessions}


def run_hearing_reminders(session_factory: sessionmaker[Session], settings: Settings) -> int:
    """Queue the due hearing reminders; a failure is logged and never stops the worker loop."""
    try:
        return queue_due_reminders(session_factory, settings)
    except Exception:
        logger.exception("hearing reminders failed")
        return 0


def check_ocr_language_packs(settings: Settings) -> list[str]:
    """Log the allowed Tesseract models that are not installed (nothing when Tesseract is absent or off)."""
    missing = missing_language_packs(settings)
    if missing:
        logger.warning(
            "ocr.language_pack_missing", extra={"missing": missing, "allowed": ocr_languages(settings)}
        )
    return missing


def worker_loop(
    session_factory: sessionmaker[Session],
    settings: Settings,
    stop_event: threading.Event,
    *,
    worker_id: str | None = None,
    max_iterations: int | None = None,
) -> None:
    """Run jobs until ``stop_event`` is set (or ``max_iterations`` loop passes, for tests)."""
    wid = worker_id or worker_identity()
    load_handlers()
    last_maintenance = 0.0
    iterations = 0
    logger.info("worker started", extra={"worker_id": wid})
    check_ocr_language_packs(settings)
    while not stop_event.is_set():
        processed = 0
        try:
            processed = run_pending_jobs(session_factory, max_jobs=JOBS_PER_ITERATION, worker_id=wid)
            if time.monotonic() - last_maintenance >= MAINTENANCE_INTERVAL_S:
                stats = run_maintenance(session_factory)
                last_maintenance = time.monotonic()
                logger.info("maintenance finished", extra=stats)
                run_hearing_reminders(session_factory, settings)
        except Exception:
            logger.exception("worker iteration failed")
        iterations += 1
        if max_iterations is not None and iterations >= max_iterations:
            break
        if processed == 0:
            stop_event.wait(settings.worker_poll_seconds)
    logger.info("worker stopped", extra={"worker_id": wid})


class EmbeddedWorker:
    """Daemon thread running :func:`worker_loop` inside the API process."""

    def __init__(self, session_factory: sessionmaker[Session], settings: Settings) -> None:
        self._factory = session_factory
        self._settings = settings
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._run, name="verdictum-embedded-worker", daemon=True)

    def _run(self) -> None:
        worker_loop(self._factory, self._settings, self._stop, worker_id=f"embedded-{worker_identity()}")

    def start(self) -> None:
        self._thread.start()

    def stop(self, timeout: float = 10.0) -> None:
        self._stop.set()
        if self._thread.is_alive():
            self._thread.join(timeout)

    @property
    def is_alive(self) -> bool:
        return self._thread.is_alive()


def run_worker(settings: Settings | None = None, *, once: bool = False) -> None:
    s = settings or get_settings()
    configure_logging(s.log_level)
    engine = make_engine(s)
    create_dev_schema(engine, s)
    factory = make_session_factory(engine)
    stop = threading.Event()

    def _handle_signal(signum: int, _frame: FrameType | None) -> None:
        logger.info("shutdown requested", extra={"signal": signum})
        stop.set()

    if threading.current_thread() is threading.main_thread():
        signal.signal(signal.SIGINT, _handle_signal)
        signal.signal(signal.SIGTERM, _handle_signal)
    try:
        worker_loop(factory, s, stop, max_iterations=1 if once else None)
    finally:
        engine.dispose()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="python -m verdictum.worker", description="Verdictum background worker"
    )
    parser.add_argument("--once", action="store_true", help="process due jobs once and exit")
    args = parser.parse_args(argv)
    run_worker(once=args.once)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
