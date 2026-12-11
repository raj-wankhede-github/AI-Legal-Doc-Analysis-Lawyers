"""PDF export: a Word file (DOCX bytes) converted to PDF by LibreOffice, headless.

The PDF is the same document as the Word export, laid out by LibreOffice: A4 as set in the DOCX, fonts
embedded. In the Docker image LibreOffice Writer runs without a GUI, with metric-compatible fonts (Liberation
Serif for Times New Roman, Noto Sans Devanagari for Nirmala UI; ``backend/fontconfig/``), so line breaks stay
close to Word's.

Each conversion gets a fresh temporary directory that holds the input, the output and a throwaway LibreOffice
user profile (``-env:UserInstallation``), so conversions never share state and never touch a profile of a
LibreOffice the user runs on the same machine. The directory is always removed. LibreOffice creates a new
profile slowly (about 9 s on Windows, against 4 s for the conversion itself), so each process first builds one
template profile by converting a blank Word file it makes itself (never a draft), and every conversion starts
from a copy of it (without the template, from an empty profile). LibreOffice runs as a subprocess without a
shell, with fixed arguments, an environment without Verdictum's secrets and its output discarded (document
text is never logged). Settings (:class:`~verdictum.config.Settings`):

* ``libreoffice_path``: the program; empty = :func:`find_libreoffice` looks for it;
* ``pdf_timeout_seconds``: a conversion that takes longer is stopped (the process tree is killed);
* ``pdf_max_concurrent``: conversions running at once in one process; a request that waits longer than the
  timeout for its turn fails.

Errors: no LibreOffice → 503 ``pdf_unavailable``; a failed or timed-out conversion, or no free slot in time →
503 ``pdf_failed``.
"""

from __future__ import annotations

import atexit
import io
import logging
import os
import shutil
import signal
import subprocess  # nosec B404 - LibreOffice is run without a shell, with fixed arguments
import sys
import tempfile
import threading
import time
from contextlib import suppress
from functools import lru_cache
from pathlib import Path
from typing import Final

from docx import Document as new_document

from verdictum.config import Settings
from verdictum.errors import AppError

logger = logging.getLogger("verdictum.pdf_export")

PDF_MEDIA_TYPE = "application/pdf"
WINDOWS_DEFAULT_PATH: Final = Path(r"C:\Program Files\LibreOffice\program\soffice.com")
LINUX_DEFAULT_PATH: Final = Path("/usr/bin/soffice")
# Environment variables LibreOffice never needs: Verdictum's settings (master key, database URL), API keys.
_SECRET_ENV_PREFIXES: Final = ("VERDICTUM_", "ANTHROPIC_", "AWS_", "POSTGRES_", "PG")
_INPUT_NAME = "draft.docx"
_OUTPUT_NAME = "draft.pdf"
_KILL_WAIT_SECONDS = 10.0
_REMOVE_ATTEMPTS = 5
# LibreOffice on Windows crashes (exit code 0xC0000409) when its profile directory lies deep: measured on
# 2026-12-11 with LibreOffice 26.8, a profile path of up to 146 characters converted and one of 150 did not
# (its own files lie up to about 135 characters below it). The usual one, under %TEMP%, has about 65.
WINDOWS_PROFILE_PATH_LIMIT: Final = 130


def pdf_unavailable() -> AppError:
    return AppError("pdf_unavailable", 503, "PDF export is not available on this server (no LibreOffice).")


def pdf_failed(message: str = "The PDF could not be created. Try again or export the Word file.") -> AppError:
    return AppError("pdf_failed", 503, message)


class _ConversionTimeout(AppError):
    """``pdf_failed``: LibreOffice took longer than the timeout."""

    def __init__(self) -> None:
        super().__init__(
            "pdf_failed", 503, "Creating the PDF took too long. Try again or export the Word file."
        )


# --------------------------------------------------------------------------- the program
def find_libreoffice(settings: Settings) -> str | None:
    """The LibreOffice program to run, or None when it is not installed.

    ``VERDICTUM_LIBREOFFICE_PATH`` when set (a path, or a name looked up on PATH; nothing else is tried when
    it is missing); otherwise ``soffice`` on PATH (``soffice.com``, the console program, on Windows), then the
    default install path of the platform."""
    configured = settings.libreoffice_path
    if configured:
        path = Path(configured)
        if path.is_file():
            return str(path)
        return shutil.which(configured)
    names = ("soffice.com", "soffice") if sys.platform == "win32" else ("soffice",)
    for name in names:
        found = shutil.which(name)
        if found:
            console = Path(found).with_suffix(".com")
            if sys.platform == "win32" and Path(found).suffix.lower() == ".exe" and console.is_file():
                return str(console)  # soffice.exe returns before the conversion ends; soffice.com waits
            return found
    default = WINDOWS_DEFAULT_PATH if sys.platform == "win32" else LINUX_DEFAULT_PATH
    return str(default) if default.is_file() else None


def pdf_export_available(settings: Settings) -> bool:
    """True when this server can convert to PDF (``GET /api/meta`` → ``pdf_export``)."""
    return find_libreoffice(settings) is not None


@lru_cache(maxsize=8)
def _slots(limit: int) -> threading.BoundedSemaphore:
    """The process-wide conversion slots for ``limit`` (one semaphore per configured value)."""
    return threading.BoundedSemaphore(limit)


# --------------------------------------------------------------------------- conversion
def docx_to_pdf(data: bytes, settings: Settings) -> bytes:
    """``data`` (a DOCX) as PDF bytes. Blocking: call it from a worker thread (sync routes run in one)."""
    binary = find_libreoffice(settings)
    if binary is None:
        raise pdf_unavailable()
    timeout = float(settings.pdf_timeout_seconds)
    slots = _slots(settings.pdf_max_concurrent)
    if not slots.acquire(timeout=timeout):
        logger.warning("pdf export: no free conversion slot within %.0f s", timeout)
        raise pdf_failed("The PDF converter is busy. Try again in a moment.")
    try:
        return _convert(binary, data, timeout)
    except OSError:  # the temporary directory (disk full, permissions)
        logger.warning("pdf export: the temporary conversion directory could not be used")
        raise pdf_failed() from None
    finally:
        slots.release()


def _convert(binary: str, data: bytes, timeout: float) -> bytes:
    template = _profile_template(binary, timeout)
    workdir = Path(tempfile.mkdtemp(prefix="verdictum-pdf-"))  # mode 0700
    try:
        if template is not None:
            try:
                shutil.copytree(template, workdir / "profile")
            except OSError:
                logger.warning("pdf export: the template profile could not be copied")
                _remove_tree(workdir / "profile")
                template = None
        started = time.monotonic()
        try:
            pdf = _convert_in(workdir, binary, data, timeout)
        except _ConversionTimeout:
            raise
        except AppError:
            if template is not None:
                _drop_template(binary)  # in case the copy is the cause: the next one starts empty
            raise
        logger.info("pdf export: converted in %.1f s (%d bytes)", time.monotonic() - started, len(pdf))
        return pdf
    finally:
        _remove_tree(workdir)


# --------------------------------------------------------------------------- profile template
_template_lock = threading.Lock()
_templates: dict[str, Path | None] = {}  # program -> template profile (None: it could not be built)


def _profile_template(binary: str, timeout: float) -> Path | None:
    """The template profile of ``binary`` in this process, built on first use (None if that failed)."""
    with _template_lock:
        if binary in _templates:
            template = _templates[binary]
            if template is None or template.is_dir():
                return template
        template = _templates[binary] = _build_template(binary, timeout)
        return template


def _build_template(binary: str, timeout: float) -> Path | None:
    root = Path(tempfile.mkdtemp(prefix="verdictum-pdf-profile-"))
    atexit.register(shutil.rmtree, root, True)
    blank = io.BytesIO()
    new_document().save(blank)  # a blank Word file: the template never sees a draft
    work = root / "work"
    work.mkdir()
    try:
        _convert_in(work, binary, blank.getvalue(), timeout)
    except AppError:
        logger.warning("pdf export: no template profile; each conversion starts from an empty profile")
        _remove_tree(root)
        return None
    profile = root / "profile"
    try:
        (work / "profile").rename(profile)
    except OSError:
        logger.warning("pdf export: the template profile could not be kept")
        _remove_tree(root)
        return None
    _remove_tree(work)
    return profile


def _drop_template(binary: str) -> None:
    """Stop using the template of ``binary`` (a conversion from a copy of it failed)."""
    with _template_lock:
        template = _templates.get(binary)
        _templates[binary] = None
    if template is not None:
        logger.warning("pdf export: a conversion failed; later ones start from an empty profile")
        _remove_tree(template.parent)


def clear_profile_templates() -> None:
    """Forget (and remove) the template profiles of this process. Tests only."""
    with _template_lock:
        for template in _templates.values():
            if template is not None:
                _remove_tree(template.parent)
        _templates.clear()


# --------------------------------------------------------------------------- one LibreOffice run
def _convert_in(workdir: Path, binary: str, data: bytes, timeout: float) -> bytes:
    """Convert ``data`` with the profile ``workdir/profile`` (created by LibreOffice when missing)."""
    profile = workdir / "profile"
    if sys.platform == "win32" and len(str(profile)) > WINDOWS_PROFILE_PATH_LIMIT:
        logger.warning(
            "pdf export: the temporary directory path is too long for LibreOffice on Windows "
            "(%d characters, at most %d): set TEMP to a shorter directory",
            len(str(profile)),
            WINDOWS_PROFILE_PATH_LIMIT,
        )
        raise pdf_failed()
    source = workdir / _INPUT_NAME
    source.write_bytes(data)
    outdir = workdir / "out"
    outdir.mkdir()
    args = [
        binary,
        f"-env:UserInstallation={profile.as_uri()}",
        "--headless",
        "--norestore",
        "--nolockcheck",
        "--nodefault",
        "--nologo",
        "--convert-to",
        "pdf",
        "--outdir",
        str(outdir),
        str(source),
    ]
    returncode = _run(args, cwd=workdir, env=_child_env(workdir), timeout=timeout)
    result = outdir / _OUTPUT_NAME
    if returncode != 0 or not result.is_file():
        logger.warning("pdf export: LibreOffice failed (exit code %s)", returncode)
        raise pdf_failed()
    pdf = result.read_bytes()
    if not pdf.startswith(b"%PDF"):
        logger.warning("pdf export: LibreOffice wrote no PDF")
        raise pdf_failed()
    return pdf


def _child_env(workdir: Path) -> dict[str, str]:
    """The environment of LibreOffice: the API's without secrets; temporary files inside ``workdir``."""
    env = {
        name: value for name, value in os.environ.items() if not name.upper().startswith(_SECRET_ENV_PREFIXES)
    }
    for name in ("TMPDIR", "TMP", "TEMP"):
        env[name] = str(workdir)
    if sys.platform != "win32":
        env["HOME"] = str(workdir)
    return env


def _run(args: list[str], *, cwd: Path, env: dict[str, str], timeout: float) -> int:
    """Run LibreOffice and wait at most ``timeout`` seconds (then kill its process tree → ``pdf_failed``)."""
    if sys.platform == "win32":
        flags = subprocess.CREATE_NO_WINDOW | subprocess.CREATE_NEW_PROCESS_GROUP
        process = subprocess.Popen(  # noqa: S603 # nosec B603 - fixed arguments, no shell
            args,
            cwd=cwd,
            env=env,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            creationflags=flags,
        )
    else:
        process = subprocess.Popen(  # noqa: S603 # nosec B603 - fixed arguments, no shell
            args,
            cwd=cwd,
            env=env,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            start_new_session=True,  # its own process group: a timeout kills soffice.bin too
        )
    try:
        return process.wait(timeout=timeout)
    except subprocess.TimeoutExpired:
        logger.warning("pdf export: LibreOffice took longer than %.0f s and was stopped", timeout)
        _kill_tree(process)
        raise _ConversionTimeout() from None


def _kill_tree(process: subprocess.Popen[bytes]) -> None:
    if sys.platform == "win32":
        taskkill = Path(os.environ.get("SYSTEMROOT", r"C:\Windows")) / "System32" / "taskkill.exe"
        with suppress(OSError, subprocess.SubprocessError):
            subprocess.run(  # noqa: S603 # nosec B603 - fixed arguments, no shell
                [str(taskkill), "/F", "/T", "/PID", str(process.pid)],
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                timeout=_KILL_WAIT_SECONDS,
                check=False,
                creationflags=subprocess.CREATE_NO_WINDOW,
            )
    else:
        with suppress(ProcessLookupError, PermissionError):
            os.killpg(process.pid, signal.SIGKILL)
    with suppress(OSError):
        process.kill()
    try:
        process.wait(timeout=_KILL_WAIT_SECONDS)
    except subprocess.TimeoutExpired:
        logger.warning("pdf export: LibreOffice did not stop after it was killed")


def _remove_tree(path: Path) -> None:
    """Remove the conversion directory; retried briefly while a killed LibreOffice still holds a file."""
    for attempt in range(_REMOVE_ATTEMPTS):
        try:
            shutil.rmtree(path)
            return
        except FileNotFoundError:
            return
        except OSError:
            time.sleep(0.2 * (attempt + 1))
    shutil.rmtree(path, ignore_errors=True)
    if path.exists():
        logger.warning("pdf export: a temporary conversion directory could not be removed")


__all__ = [
    "PDF_MEDIA_TYPE",
    "clear_profile_templates",
    "docx_to_pdf",
    "find_libreoffice",
    "pdf_export_available",
    "pdf_failed",
    "pdf_unavailable",
]
