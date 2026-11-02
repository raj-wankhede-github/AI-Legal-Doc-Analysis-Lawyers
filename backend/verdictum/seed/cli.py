"""The command line of ``python -m verdictum.seed``: the arguments, the run and its exit codes."""

from __future__ import annotations

import argparse
import io
import logging
import os
import sys
import time
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Final, TextIO

from pydantic import ValidationError
from sqlalchemy.exc import ArgumentError, SQLAlchemyError

from verdictum.config import Settings, get_settings
from verdictum.db import create_dev_schema, make_engine, make_session_factory
from verdictum.errors import AppError
from verdictum.logging import configure_logging
from verdictum.seed.data import MARKER_FIRM, SEED_SETS, demo_users
from verdictum.seed.preflight import (
    DEFAULT_PASSWORD,
    IN_SAMPLES_SUBDIR,
    PASSWORD_ENV,
    SAMPLES_ENV,
    SeedRefused,
    _error_fields,
    check_contract,
    check_password,
    check_production_settings,
    default_samples_dir,
    existing_conflicts,
    load_sample_sets,
    production_like,
    read_password,
    resolve_password,
    seed_state,
)
from verdictum.seed.seeder import DEFAULT_TIMEOUT_S, Seeder, SeedError
from verdictum.services.storage import StorageError

logger = logging.getLogger("verdictum.seed")
MAX_TIMEOUT_S: Final = 86_400.0

EXIT_OK: Final = 0
EXIT_FAILED: Final = 1
EXIT_REFUSED: Final = 2


# =========================================================================== command line
def _timeout(value: str) -> float:
    try:
        seconds = float(value)
    except ValueError:
        raise argparse.ArgumentTypeError("must be a number of seconds") from None
    if not 0 < seconds <= MAX_TIMEOUT_S:
        raise argparse.ArgumentTypeError(f"must be between 0 and {MAX_TIMEOUT_S:.0f} seconds")
    return seconds


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m verdictum.seed",
        description=(
            "Load the fictional Verdictum demo data: two Hungarian firms and an Indian firm with users, "
            "categories and templates, cases, the sample cases from samples/ and samples/in/ with their "
            "documents and, with the offline demo AI provider, analyses, questions and drafts. Leaves a "
            "demo set that is already loaded alone (and adds the Indian firm to an older Hungarian demo)."
        ),
    )
    parser.add_argument(
        "--only",
        choices=("all", "hu", "in"),
        default="all",
        help="seed only the Hungarian (hu) or the Indian (in) demo set (default: all available sets)",
    )
    parser.add_argument(
        "--samples-dir",
        type=Path,
        default=None,
        help=(
            f"folder with manifest.json and the sample files, and in/ with the Indian set (default: "
            f"${SAMPLES_ENV}, else <repo>/samples)"
        ),
    )
    parser.add_argument(
        "--skip-ai",
        action="store_true",
        help="only firms, users, categories, templates, cases and documents (no analyses, questions, drafts)",
    )
    parser.add_argument(
        "--no-history",
        action="store_true",
        help="keep the real timestamps and add no illustrative AI usage (always the case in production)",
    )
    parser.add_argument(
        "--password-stdin",
        action="store_true",
        help=f"read the demo password from the first line of stdin (takes precedence over {PASSWORD_ENV})",
    )
    parser.add_argument(
        "--allow-production",
        action="store_true",
        help="seed a production environment (requires a password of your own; never on real client data)",
    )
    parser.add_argument(
        "--timeout",
        type=_timeout,
        default=DEFAULT_TIMEOUT_S,
        help=f"seconds to wait for each background job (default {DEFAULT_TIMEOUT_S:.0f})",
    )
    return parser


def _log_level(configured: str) -> str:
    """Progress goes to stdout; the JSON log (stderr) shows only warnings and errors unless DEBUG is set."""
    if configured == "DEBUG" or logging.getLevelName(configured) >= logging.WARNING:
        return configured
    return "WARNING"


def _tolerate_unencodable(stream: TextIO) -> None:
    """Hungarian text must not crash the seed on a legacy console code page (e.g. a cp1252 pipe, Windows)."""
    if isinstance(stream, io.TextIOWrapper):
        stream.reconfigure(errors="replace")


def _describe(exc: BaseException) -> str:
    if isinstance(exc, AppError):
        return f"{exc.code}: {exc.message}"
    if isinstance(exc, SQLAlchemyError):
        # The driver's first line only: bound parameters are hidden by the engine and never printed here.
        lines = str(getattr(exc, "orig", None) or exc).strip().splitlines()
        return f"database error ({type(exc).__name__})" + (f": {lines[0][:300]}" if lines else "")
    if isinstance(exc, StorageError):
        return f"storage error ({type(exc).__name__})"
    if isinstance(exc, ValidationError):
        # Locations and error types only: the input may be document-derived draft text.
        return f"invalid data: {_error_fields(exc)}"
    if isinstance(exc, SeedError | OSError):
        return str(exc) or type(exc).__name__
    return f"unexpected {type(exc).__name__} (details in the log)"


SET_LABELS: Final[Mapping[str, str]] = {"hu": "the Hungarian demo firms", "in": "the Indian demo firm"}


def _firms_text(slugs: Sequence[str]) -> str:
    """``firm "a" exists`` / ``firms "a", "b" exist``."""
    quoted = ", ".join(f'"{slug}"' for slug in slugs)
    return f"firm {quoted} exists" if len(slugs) == 1 else f"firms {quoted} exist"


PARTIAL_DATA_HINT: Final = (
    "The database now holds partial demo data and the seed will not complete it. Reset the database "
    "(docker compose down -v, or delete the SQLite file) and run the seed again."
)


def main(
    argv: Sequence[str] | None = None,
    *,
    settings: Settings | None = None,
    environ: Mapping[str, str] | None = None,
    stdin: TextIO | None = None,
    stdout: TextIO | None = None,
    stderr: TextIO | None = None,
) -> int:
    args = build_parser().parse_args(argv)
    if stdout is None:
        _tolerate_unencodable(sys.stdout)
    if stderr is None:
        _tolerate_unencodable(sys.stderr)
    out = stdout or sys.stdout
    err = stderr or sys.stderr
    env = os.environ if environ is None else environ
    try:
        s = settings or get_settings()
    except ValidationError as exc:  # the settings hide input values; print the field names only
        print(f"error: invalid configuration: {_error_fields(exc)}", file=err)
        return EXIT_REFUSED
    configure_logging(_log_level(s.log_level))

    def say(line: str) -> None:
        print(line, file=out, flush=True)

    production = production_like(s)
    try:
        check_contract()
        supplied = read_password(stdin or sys.stdin) if args.password_stdin else None
        password = resolve_password(s, env, allow_production=args.allow_production, supplied=supplied)
        check_password(password)
        check_production_settings(s)
        samples_dir = args.samples_dir or default_samples_dir(env)
        # Before the database opens.
        samples = load_sample_sets(samples_dir, only=args.only, max_file_bytes=s.max_upload_bytes)
    except SeedRefused as exc:
        print(f"error: {exc}", file=err)
        return EXIT_REFUSED

    dialect = "sqlite" if s.is_sqlite else "postgresql"
    with_ai = not args.skip_ai and s.llm_provider == "demo"
    history = not production and not args.no_history
    if args.skip_ai:
        ai_mode = "skipped (--skip-ai)"
    elif with_ai:
        ai_mode = "offline demo provider"
    else:
        ai_mode = f"skipped (VERDICTUM_LLM_PROVIDER={s.llm_provider})"
    say(f"Verdictum demo seed (environment {s.env}, database {dialect}, AI {ai_mode})")
    if args.only == "all" and "in" not in samples:
        say(
            f"Indian sample set not found ({samples_dir / IN_SAMPLES_SUBDIR}): the Indian demo firm is "
            "skipped."
        )
    if production:
        say("WARNING: seeding a production environment (--allow-production). Never do this on client data.")

    started = time.monotonic()
    try:
        engine = make_engine(s)
    except (ArgumentError, ValueError) as exc:
        print(f"error: invalid configuration: VERDICTUM_DATABASE_URL ({type(exc).__name__})", file=err)
        return EXIT_REFUSED
    seeder: Seeder | None = None
    seeded_sets: list[str] = []
    try:
        create_dev_schema(engine, s)
        factory = make_session_factory(engine)
        with factory() as db:
            states = {name: seed_state(db, MARKER_FIRM[name]) for name in SEED_SETS if name in samples}
            for name, state in states.items():
                if state == "partial":
                    print(
                        f'error: firm "{MARKER_FIRM[name].slug}" exists, but the seed that created it did '
                        "not finish. " + PARTIAL_DATA_HINT,
                        file=err,
                    )
                    return EXIT_FAILED
            todo: list[str] = [name for name, state in states.items() if state == "absent"]
            loaded = [MARKER_FIRM[name].slug for name, state in states.items() if state == "complete"]
            if not todo:
                say(f"The demo data is already loaded ({_firms_text(loaded)}); nothing to do.")
                return EXIT_OK
            conflicts = existing_conflicts(db, todo)
        if conflicts:
            raise SeedRefused(
                "the database already contains " + ", ".join(conflicts) + " although the demo firm does not "
                "exist; refusing to mix demo data with existing data"
            )
        if loaded:
            adding = " and ".join(SET_LABELS[name] for name in todo)
            say(f"The demo data is partly loaded ({_firms_text(loaded)}); adding {adding} only.")
        seeded_sets = todo
        seeder = Seeder(
            factory=factory,
            settings=s,
            password=password,
            samples={name: samples[name] for name in todo},
            say=say,
            timeout_s=args.timeout,
            history=history,
        )
        seeder.run(with_ai=with_ai)
    except SeedRefused as exc:
        print(f"error: {exc}", file=err)
        return EXIT_REFUSED
    except KeyboardInterrupt:
        print("error: the demo seed was interrupted.", file=err)
        if seeder is not None and seeder.wrote:
            print(PARTIAL_DATA_HINT, file=err)
        return EXIT_FAILED
    except Exception as exc:
        expected = (SeedError, AppError, SQLAlchemyError, StorageError, OSError, ValidationError)
        if isinstance(exc, expected):
            logger.error("seed failed", extra={"error_type": type(exc).__name__})
        else:  # a bug: keep the traceback in the (JSON) log
            logger.exception("seed failed unexpectedly", extra={"error_type": type(exc).__name__})
        print(f"error: the demo seed failed: {_describe(exc)}", file=err)
        if seeder is not None and seeder.wrote:
            print(PARTIAL_DATA_HINT, file=err)
        return EXIT_FAILED
    finally:
        engine.dispose()

    if not args.skip_ai and not with_ai:
        say(
            f"AI content skipped: VERDICTUM_LLM_PROVIDER={s.llm_provider}. The seed generates analyses, "
            "questions and drafts only with the offline demo provider, so it never spends API budget."
        )
    say(f"Done in {time.monotonic() - started:.1f} s.")
    say("")
    say("Demo accounts:")
    for user in demo_users(seeded_sets):
        if not user.mfa:
            say(f"  {user.email:<36} {user.role:<10} {user.locale:<3} {user.full_name}")
    if password == DEFAULT_PASSWORD and not production:
        say(f"  password (all accounts): {DEFAULT_PASSWORD}")
    else:
        say("  password (all accounts): the password you supplied (not shown)")
    for user in demo_users(seeded_sets):
        if user.mfa:
            say(
                f"Also seeded: {user.email} ({user.role}, {user.full_name}) with two-factor sign-in on; its "
                "TOTP secret is stored only encrypted and never shown, so the account is for display only."
            )
    say(f"Sign in at {s.public_url}")
    return EXIT_OK
