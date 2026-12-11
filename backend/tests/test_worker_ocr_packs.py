"""Worker start-up: allowed Tesseract language packs that are not installed are logged once.

With the Docker allow-list ``hun+eng+hin+mar`` a missing ``tesseract-ocr-hin``/``-mar`` package makes
Tesseract read every Hindi or Marathi page with ``eng`` alone (unusable low-confidence text, no error); the
worker says so once when it starts. Tesseract itself being absent (this Windows dev machine) is not a pack
problem and logs nothing.
"""

from __future__ import annotations

import logging
import threading

import pytesseract
import pytest

from verdictum.services.ingestion import ocr as ocr_module
from verdictum.worker import worker_loop

PACK_MISSING = "ocr.language_pack_missing"


@pytest.fixture
def run_worker(app, settings):
    def run(iterations: int = 3) -> None:
        settings.worker_poll_seconds = 0.01
        worker_loop(
            app.state.session_factory,
            settings,
            threading.Event(),
            worker_id="pytest-worker",
            max_iterations=iterations,
        )

    return run


def _pack_warnings(caplog) -> list[logging.LogRecord]:
    return [record for record in caplog.records if record.getMessage() == PACK_MISSING]


def test_missing_language_packs_are_logged_once_at_start(settings, monkeypatch, caplog, run_worker):
    settings.ocr_engine = "tesseract"
    settings.ocr_languages = "hun+eng+hin+mar"
    calls: list[str] = []

    def installed(config: str = "") -> list[str]:
        calls.append(config)
        return ["eng", "hun", "osd"]

    monkeypatch.setattr(ocr_module.pytesseract, "get_languages", installed)
    with caplog.at_level(logging.INFO, logger="verdictum.worker"):
        run_worker(iterations=3)
    records = _pack_warnings(caplog)
    assert len(records) == 1  # once per start, not per loop iteration
    assert records[0].levelno == logging.WARNING
    # mar_best: the Marathi cross-check model (VERDICTUM_OCR_CROSS_CHECK, on by default).
    assert records[0].missing == ["hin", "mar", "mar_best"]  # type: ignore[attr-defined]
    assert records[0].allowed == "hun+eng+hin+mar"  # type: ignore[attr-defined]
    assert calls == [""]


def test_nothing_is_logged_when_every_pack_is_installed(settings, monkeypatch, caplog, run_worker):
    settings.ocr_engine = "tesseract"
    settings.ocr_languages = "hun+eng+hin+mar"
    monkeypatch.setattr(
        ocr_module.pytesseract,
        "get_languages",
        lambda config="": ["eng", "hin", "hun", "mar", "mar_best", "osd"],
    )
    with caplog.at_level(logging.INFO, logger="verdictum.worker"):
        run_worker()
    assert _pack_warnings(caplog) == []


def test_nothing_is_logged_when_tesseract_is_absent(settings, monkeypatch, caplog, run_worker):
    settings.ocr_engine = "tesseract"
    settings.ocr_languages = "hun+eng+hin+mar"

    def absent(config: str = "") -> list[str]:
        raise pytesseract.TesseractNotFoundError()

    monkeypatch.setattr(ocr_module.pytesseract, "get_languages", absent)
    with caplog.at_level(logging.INFO, logger="verdictum.worker"):
        run_worker()
    assert _pack_warnings(caplog) == []
    assert any(record.getMessage() == "worker started" for record in caplog.records)


def test_ocr_switched_off_does_not_look_for_packs(settings, monkeypatch, caplog, run_worker):
    assert settings.ocr_engine == "none"

    def unexpected(config: str = "") -> list[str]:
        raise AssertionError("get_languages must not run when OCR is off")

    monkeypatch.setattr(ocr_module.pytesseract, "get_languages", unexpected)
    with caplog.at_level(logging.INFO, logger="verdictum.worker"):
        run_worker(iterations=1)
    assert _pack_warnings(caplog) == []
