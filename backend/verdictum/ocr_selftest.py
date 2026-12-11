"""OCR self-test of the Tesseract models: ``python -m verdictum.ocr_selftest --fixtures DIR``.

::

    python -m verdictum.ocr_selftest --fixtures DIR [--report-only] [--tessdata-dir DIR]

It reads the OCR proof pages listed in ``DIR/manifest.json`` (``samples/ocr-smoke``: image-only Hindi and
Marathi PDFs with their ground truth) exactly as ingestion reads a scanned document: a :class:`PageOcr` with
the Tesseract models of the page's content language (``hi`` → ``hin+eng``, ``mr`` → ``mar+eng``) and
:func:`extract_pdf`. CI runs it in the built api image, ``make ocr-smoke`` does the same locally.

It is not a ``verdictum.cli`` subcommand on purpose: it parses its arguments first, builds its own settings
(no ``.env``, no secrets, OCR allow-list from ``VERDICTUM_OCR_LANGUAGES``, default ``hun+eng+hin+mar``),
never creates a database engine, never calls an AI provider and writes nothing but Tesseract's scratch files
in the temp directory. So it runs in a read-only container without a database or network.

Gates (exit code 1 when one fails, 0 otherwise; 2 for an unusable ``--fixtures`` or ``--tessdata-dir``):

* **sanity, always:** the tesseract binary is installed and has every model of the allow-list; each fixture
  matches the sha256 and size of its manifest entry; every page was read by Tesseract (method ``ocr``) with a
  numeric mean confidence; a Hindi or Marathi page has at least :data:`MIN_LETTERS` letters, at least
  :data:`MIN_DEVANAGARI_SHARE` of them Devanagari (a page read as Latin gibberish fails here);
* **thresholds, only when the manifest sets them and ``--report-only`` is not given:** the gate CER is at
  most ``max_cer``, and every ``must_contain`` token is found (after ``fold_search``) when
  ``enforce_must_contain`` is true. In phase 1 the manifest set neither (only the sanity gates applied);
  since the measurement in the api image (phase 2) it sets them for the clean pages.

CER is the Levenshtein distance divided by the length of the ground truth. The **gate CER** compares both
texts after ``normalize_text`` and ``fold_match`` with whitespace runs collapsed, so a Devanagari digit read
as the same Latin digit is not an error (search and the quote guard treat them as equal too). The **raw
CER** is the same without ``fold_match`` and is printed for information only.

Output: one JSON line per fixture on stdout (``run``, ``file``, ``language``, ``tesseract``, ``confidence``,
``cer_gate``, ``cer_raw``, ``missing_tokens``, ``seconds`` and the gate details); messages go to stderr.

``--tessdata-dir DIR`` is a manual benchmark (user decision Q1, never in CI): the fixtures run a second time
with ``TESSDATA_PREFIX=DIR`` (for example the ``tessdata_best`` ``hin``/``mar`` models plus ``eng`` in a
scratch folder), set only while that run's Tesseract subprocesses start, and a ``comparison`` line per
fixture prints the CER and time of both runs side by side. The same gates apply to both runs.
"""

from __future__ import annotations

import argparse
import contextlib
import hashlib
import json
import logging
import math
import os
import sys
import time
import unicodedata
from collections.abc import Iterator, Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, TextIO

import pytesseract
from pydantic import ValidationError
from rapidfuzz.distance import Levenshtein

from verdictum.config import Settings
from verdictum.languages import (
    LOW_CONFIDENCE_THRESHOLDS,
    SCRIPT_OF,
    ContentLanguage,
    is_content_language,
)
from verdictum.services.ingestion import IngestionError
from verdictum.services.ingestion.extract_pdf import extract_pdf
from verdictum.services.ingestion.normalize import normalize_text
from verdictum.services.ingestion.ocr import (
    PageOcr,
    missing_language_packs,
    ocr_languages,
    resolve_ocr_cross_check,
    resolve_ocr_languages,
)
from verdictum.text.scripts import devanagari_share, fold_match, fold_search

logger = logging.getLogger("verdictum.ocr_selftest")

MANIFEST_NAME = "manifest.json"
MANIFEST_SCHEMA_VERSION = 1
DEFAULT_ALLOW_LIST = "hun+eng+hin+mar"  # as in the Docker image, compose and .env.example
MAX_PAGES = 5
# Sanity gates of a Hindi or Marathi page (always enforced).
MIN_LETTERS = 200
MIN_DEVANAGARI_SHARE = 0.6

EXIT_OK = 0
EXIT_FAILED = 1
EXIT_USAGE = 2

RUN_DEFAULT = "default"
RUN_TESSDATA_DIR = "tessdata_dir"


class ManifestError(Exception):
    """``manifest.json`` (or a file it names) is missing or malformed."""


@dataclass(frozen=True)
class Fixture:
    """One entry of ``manifest.json``."""

    file: str
    content_language: ContentLanguage
    ground_truth: str
    target_cer: float | None
    max_cer: float | None
    must_contain: tuple[str, ...]
    enforce_must_contain: bool
    sha256: str
    size_bytes: int


@dataclass
class FixtureRun:
    """The JSON record of one fixture in one run, and the gates it failed (empty: passed)."""

    fixture: Fixture
    record: dict[str, Any]
    failures: list[str] = field(default_factory=list)
    cer_gate: float | None = None
    cer_raw: float | None = None
    seconds: float | None = None


# --------------------------------------------------------------------------- manifest
def _file_name(entry: Mapping[str, Any], key: str) -> str:
    """A plain file name inside the fixtures directory (no directories, no ``..``)."""
    value = entry.get(key)
    if (
        not isinstance(value, str)
        or not value
        or value in {".", ".."}
        or "/" in value
        or "\\" in value
        or Path(value).name != value
    ):
        raise ManifestError(f"{key} must be a plain file name in the fixtures directory, got {value!r}")
    return value


def _optional_rate(entry: Mapping[str, Any], key: str) -> float | None:
    value = entry.get(key)
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, int | float) or not 0 <= value <= 1:
        raise ManifestError(f"{key} must be null or a number between 0 and 1, got {value!r}")
    return float(value)


def _fixture(entry: object) -> Fixture:
    if not isinstance(entry, dict):
        raise ManifestError("every fixture must be a JSON object")
    file = _file_name(entry, "file")
    language = entry.get("content_language")
    if not is_content_language(language):
        raise ManifestError(f"{file}: unknown content_language {language!r}")
    tokens = entry.get("must_contain", [])
    if not isinstance(tokens, list) or not all(isinstance(token, str) and token for token in tokens):
        raise ManifestError(f"{file}: must_contain must be a list of non-empty strings")
    enforce = entry.get("enforce_must_contain", False)
    sha256 = entry.get("sha256")
    size = entry.get("size_bytes")
    if not isinstance(enforce, bool):
        raise ManifestError(f"{file}: enforce_must_contain must be true or false")
    if not isinstance(sha256, str) or len(sha256) != 64 or any(ch not in "0123456789abcdef" for ch in sha256):
        raise ManifestError(f"{file}: sha256 must be 64 lowercase hex digits")
    if isinstance(size, bool) or not isinstance(size, int) or size < 1:
        raise ManifestError(f"{file}: size_bytes must be a positive integer")
    return Fixture(
        file=file,
        content_language=language,
        ground_truth=_file_name(entry, "ground_truth"),
        target_cer=_optional_rate(entry, "target_cer"),
        max_cer=_optional_rate(entry, "max_cer"),
        must_contain=tuple(tokens),
        enforce_must_contain=enforce,
        sha256=sha256,
        size_bytes=size,
    )


def load_manifest(directory: Path) -> list[Fixture]:
    """The fixtures of ``directory/manifest.json`` (``{"schema_version": 1, "fixtures": [...]}``)."""
    try:
        data = json.loads((directory / MANIFEST_NAME).read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ManifestError(f"cannot read {MANIFEST_NAME}: {exc}") from None
    if not isinstance(data, dict) or data.get("schema_version") != MANIFEST_SCHEMA_VERSION:
        raise ManifestError(
            f"{MANIFEST_NAME} must be an object with schema_version {MANIFEST_SCHEMA_VERSION}"
        )
    entries = data.get("fixtures")
    if not isinstance(entries, list) or not entries:
        raise ManifestError(f"{MANIFEST_NAME} lists no fixtures")
    fixtures = [_fixture(entry) for entry in entries]
    names = [fixture.file for fixture in fixtures]
    if len(set(names)) != len(names):
        raise ManifestError(f"{MANIFEST_NAME} lists a fixture twice")
    return fixtures


# --------------------------------------------------------------------------- measurements
def character_error_rate(ocr_text: str, ground_truth: str, *, fold: bool) -> float:
    """Levenshtein distance / ground-truth length after ``normalize_text`` and whitespace collapsing, and
    with ``fold`` also after ``fold_match`` (the gate CER; without it, the raw CER)."""

    def prepare(text: str) -> str:
        text = normalize_text(text)
        return " ".join((fold_match(text) if fold else text).split())

    truth = prepare(ground_truth)
    if not truth:
        raise ValueError("the ground truth is empty")
    return Levenshtein.distance(prepare(ocr_text), truth) / len(truth)


def _letters(text: str) -> int:
    return sum(1 for ch in text if unicodedata.category(ch).startswith("L"))


def _rounded(value: float | None, digits: int) -> float | None:
    return None if value is None else round(value, digits)


# --------------------------------------------------------------------------- one fixture
def run_fixture(
    directory: Path, fixture: Fixture, settings: Settings, *, thresholds: bool, run: str = RUN_DEFAULT
) -> FixtureRun:
    """OCR ``fixture`` like ingestion does and check the gates (``thresholds``: also the manifest's)."""
    language = fixture.content_language
    languages = resolve_ocr_languages(settings, language)
    record: dict[str, Any] = {"run": run, "file": fixture.file, "language": language, "tesseract": languages}
    result = FixtureRun(fixture=fixture, record=record)
    failures = result.failures
    if languages is None:
        failures.append(f"the OCR allow-list {ocr_languages(settings)} has no Tesseract model for {language}")
        record.update(ok=False, failures=failures)
        return result
    try:
        data = (directory / fixture.file).read_bytes()
        truth = (directory / fixture.ground_truth).read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as exc:
        failures.append(f"cannot read the fixture: {exc}")
        record.update(ok=False, failures=failures)
        return result
    if hashlib.sha256(data).hexdigest() != fixture.sha256 or len(data) != fixture.size_bytes:
        failures.append("the file does not match the sha256 and size_bytes of the manifest")

    ocr = PageOcr(
        settings,
        languages=languages,
        threshold=LOW_CONFIDENCE_THRESHOLDS[language],
        cross_check=resolve_ocr_cross_check(settings, language),
    )
    started = time.perf_counter()
    try:
        extraction = extract_pdf(data, max_pages=MAX_PAGES, ocr=ocr, language=language)
    except IngestionError as exc:
        failures.append(f"extraction failed: {exc.code}")
        record.update(ok=False, failures=failures)
        return result
    result.seconds = time.perf_counter() - started
    pages = extraction.pages
    text = "\n\n".join(page.text for page in pages)
    confidences = [page.ocr_confidence for page in pages]
    numeric = [value for value in confidences if isinstance(value, float) and math.isfinite(value)]
    letters = _letters(text)
    share = devanagari_share(text)
    try:
        result.cer_gate = character_error_rate(text, truth, fold=True)
        result.cer_raw = character_error_rate(text, truth, fold=False)
    except ValueError as exc:
        failures.append(f"{fixture.ground_truth}: {exc}")
    folded = fold_search(text)
    missing = [token for token in fixture.must_contain if token not in folded]

    # Sanity gates (always enforced).
    not_ocr = [page.page_no for page in pages if page.method != "ocr"]
    if not_ocr:
        failures.append(f"pages {not_ocr} were not read by Tesseract (warnings: {extraction.warnings})")
    if len(numeric) != len(confidences):
        failures.append("Tesseract gave no numeric mean confidence")
    if SCRIPT_OF[language] == "deva":
        if letters < MIN_LETTERS:
            failures.append(f"only {letters} letters were read (at least {MIN_LETTERS} expected)")
        if share < MIN_DEVANAGARI_SHARE:
            failures.append(f"Devanagari share {share:.3f} is below {MIN_DEVANAGARI_SHARE}")
    # The manifest's thresholds (phase 2), unless --report-only.
    if thresholds:
        if fixture.max_cer is not None and result.cer_gate is not None and result.cer_gate > fixture.max_cer:
            failures.append(f"gate CER {result.cer_gate:.4f} is above max_cer {fixture.max_cer}")
        if fixture.enforce_must_contain and missing:
            failures.append(f"tokens not found: {missing}")

    record.update(
        methods=[page.method for page in pages],
        confidence=round(sum(numeric) / len(numeric), 1) if numeric else None,
        cer_gate=_rounded(result.cer_gate, 4),
        cer_raw=_rounded(result.cer_raw, 4),
        target_cer=fixture.target_cer,
        max_cer=fixture.max_cer,
        missing_tokens=missing,
        letters=letters,
        devanagari_share=round(share, 3),
        warnings=extraction.warnings,
        seconds=_rounded(result.seconds, 2),
        ok=not failures,
        failures=failures,
    )
    return result


# --------------------------------------------------------------------------- output
def _write(stream: TextIO, line: str) -> None:
    """``line`` to ``stream``; a console without UTF-8 (a Windows code page) gets escaped non-ASCII."""
    try:
        print(line, file=stream, flush=True)
    except UnicodeEncodeError:
        print(line.encode("ascii", "backslashreplace").decode("ascii"), file=stream, flush=True)


def _emit(record: Mapping[str, Any]) -> None:
    try:
        print(json.dumps(record, ensure_ascii=False), flush=True)
    except UnicodeEncodeError:
        print(json.dumps(record), flush=True)


def _say(message: str) -> None:
    _write(sys.stderr, f"ocr_selftest: {message}")


def _comparison(default: FixtureRun, other: FixtureRun, tessdata_dir: Path) -> dict[str, Any]:
    def pair(first: float | None, second: float | None, digits: int) -> dict[str, float | None]:
        return {RUN_DEFAULT: _rounded(first, digits), RUN_TESSDATA_DIR: _rounded(second, digits)}

    return {
        "run": "comparison",
        "file": default.fixture.file,
        "language": default.fixture.content_language,
        "tessdata_dir": str(tessdata_dir),
        "cer_gate": pair(default.cer_gate, other.cer_gate, 4),
        "cer_raw": pair(default.cer_raw, other.cer_raw, 4),
        "seconds": pair(default.seconds, other.seconds, 2),
    }


# --------------------------------------------------------------------------- environment
def tesseract_version() -> str | None:
    """The installed Tesseract version, or ``None`` when the tesseract binary is not found."""
    try:
        return str(pytesseract.get_tesseract_version())
    except (pytesseract.TesseractNotFoundError, OSError):
        return None


@contextlib.contextmanager
def tessdata_prefix(directory: Path) -> Iterator[None]:
    """``TESSDATA_PREFIX=directory`` for the Tesseract subprocesses started inside the block.

    pytesseract hands ``os.environ`` to every subprocess it starts; nothing in this process reads the
    variable. The previous value (or its absence) is restored afterwards.
    """
    previous = os.environ.get("TESSDATA_PREFIX")
    os.environ["TESSDATA_PREFIX"] = str(directory)
    try:
        yield
    finally:
        if previous is None:
            os.environ.pop("TESSDATA_PREFIX", None)
        else:
            os.environ["TESSDATA_PREFIX"] = previous


def selftest_settings() -> Settings:
    """Settings for the self-test only: Tesseract on, the deployment's allow-list, no ``.env`` file."""
    return Settings(
        _env_file=None,
        env="test",
        ocr_engine="tesseract",
        ocr_languages=os.environ.get("VERDICTUM_OCR_LANGUAGES", DEFAULT_ALLOW_LIST),
    )


def _installed_languages() -> set[str]:
    try:
        return set(pytesseract.get_languages(config=""))
    except (pytesseract.TesseractNotFoundError, pytesseract.TesseractError, OSError, RuntimeError):
        return set()


def _run_all(
    directory: Path, fixtures: Sequence[Fixture], settings: Settings, *, thresholds: bool, run: str
) -> list[FixtureRun]:
    runs: list[FixtureRun] = []
    for fixture in fixtures:
        result = run_fixture(directory, fixture, settings, thresholds=thresholds, run=run)
        _emit(result.record)
        runs.append(result)
    return runs


# --------------------------------------------------------------------------- command line
def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m verdictum.ocr_selftest",
        description="Read the OCR proof pages with Tesseract and check them against their ground truth.",
    )
    parser.add_argument(
        "--fixtures", required=True, type=Path, help="directory with manifest.json (samples/ocr-smoke)"
    )
    parser.add_argument(
        "--report-only",
        action="store_true",
        help="apply only the sanity gates, not the manifest's max_cer and must_contain thresholds",
    )
    parser.add_argument(
        "--tessdata-dir",
        type=Path,
        default=None,
        help="also run with TESSDATA_PREFIX=DIR (for example tessdata_best models) and compare (manual)",
    )
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    directory: Path = args.fixtures
    tessdata_dir: Path | None = args.tessdata_dir
    if not directory.is_dir():
        _say(f"error: --fixtures {directory} is not a directory")
        return EXIT_USAGE
    if tessdata_dir is not None:
        if not tessdata_dir.is_dir():
            _say(f"error: --tessdata-dir {tessdata_dir} is not a directory")
            return EXIT_USAGE
        tessdata_dir = tessdata_dir.resolve()
    try:
        fixtures = load_manifest(directory)
    except ManifestError as exc:
        _say(f"error: {directory / MANIFEST_NAME}: {exc}")
        return EXIT_FAILED
    try:
        settings = selftest_settings()
    except ValidationError as exc:
        _say(f"error: invalid VERDICTUM_* setting: {exc.error_count()} problem(s)")
        return EXIT_FAILED

    version = tesseract_version()
    if version is None:
        _say("error: tesseract binary not found (it is installed in the Docker image; run `make ocr-smoke`)")
        return EXIT_FAILED
    allowed = ocr_languages(settings)
    thresholds = not args.report_only
    _say(
        f"Tesseract {version}, allow-list {allowed}, {len(fixtures)} fixtures in {directory}"
        + ("" if thresholds else " (report only: manifest thresholds not applied)")
    )

    problems: list[str] = []
    missing = missing_language_packs(settings)
    if missing:
        logger.warning("ocr.language_pack_missing", extra={"missing": missing, "allowed": allowed})
        problems.append(f"Tesseract language packs missing: {', '.join(missing)}")
    runs = _run_all(directory, fixtures, settings, thresholds=thresholds, run=RUN_DEFAULT)
    problems += [f"{result.fixture.file}: {failure}" for result in runs for failure in result.failures]

    if tessdata_dir is not None:
        with tessdata_prefix(tessdata_dir):
            available = _installed_languages()
            needed = {
                code
                for fixture in fixtures
                for languages in (
                    resolve_ocr_languages(settings, fixture.content_language),
                    getattr(resolve_ocr_cross_check(settings, fixture.content_language), "languages", None),
                )
                for code in (languages or "").split("+")
                if code
            }
            lacking = sorted(needed - available)
            if lacking:
                problems.append(f"--tessdata-dir {tessdata_dir} lacks the models: {', '.join(lacking)}")
            other_runs = _run_all(directory, fixtures, settings, thresholds=thresholds, run=RUN_TESSDATA_DIR)
        problems += [
            f"{result.fixture.file} ({RUN_TESSDATA_DIR}): {failure}"
            for result in other_runs
            for failure in result.failures
        ]
        for default, other in zip(runs, other_runs, strict=True):
            _emit(_comparison(default, other, tessdata_dir))

    if problems:
        for problem in problems:
            _say(f"FAILED {problem}")
        return EXIT_FAILED
    _say(f"all gates passed ({len(fixtures)} fixtures)")
    return EXIT_OK


if __name__ == "__main__":
    raise SystemExit(main())
