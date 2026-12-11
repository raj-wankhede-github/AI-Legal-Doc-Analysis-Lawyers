"""PDF export through LibreOffice: finding the program, the command line and environment of a conversion, the
per-process template profile, timeouts, failures, busy slots and temporary directories (with a fake
LibreOffice), and one real conversion where LibreOffice is installed."""

from __future__ import annotations

import io
import logging
import shutil
import subprocess
import tempfile
import threading
import uuid
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from urllib.parse import unquote, urlparse

import pytest

from verdictum.errors import AppError
from verdictum.models import Case, Draft, DraftVersion, Firm
from verdictum.services import pdf_export
from verdictum.services.docx_filing import build_filing_docx
from verdictum.services.drafting import build_content

REAL_TIMEOUT = 300  # a loaded machine needs far longer than the 60 s default for the first conversion


@pytest.fixture(autouse=True)
def _own_temp_dir(monkeypatch, tmp_path_factory):
    """Conversions write under a fresh directory of their own (to check what is left), and every test builds
    its own template profile. The directory is in the system's temporary directory, not under ``tmp_path``,
    whose path is too deep for LibreOffice on Windows (``pdf_export.WINDOWS_PROFILE_PATH_LIMIT``)."""
    tmp_path_factory.getbasetemp()  # pytest's own directory first, before the system one is redirected
    temp = Path(tempfile.mkdtemp(prefix="vpt-"))
    monkeypatch.setattr(tempfile, "tempdir", str(temp))
    pdf_export.clear_profile_templates()
    yield temp
    pdf_export.clear_profile_templates()
    shutil.rmtree(temp, ignore_errors=True)


class FakeLibreOffice:
    """Stands in for ``subprocess.Popen``: records each run, writes the PDF (or not), creates the profile."""

    def __init__(self, *, pdf: bytes = b"%PDF-1.7 fake", returncode: int = 0, hang: bool = False) -> None:
        self.pdf, self.returncode, self.hang = pdf, returncode, hang
        self.runs: list[dict[str, Any]] = []
        self.pid = 4242

    def __call__(self, args: list[str], **kwargs: Any) -> FakeLibreOffice:
        profile = Path(unquote(urlparse(args[1].removeprefix("-env:UserInstallation=")).path.lstrip("/")))
        if not profile.is_absolute():  # POSIX: file:///tmp/... → /tmp/...
            profile = Path("/") / profile
        self.runs.append(
            {
                "args": args,
                "kwargs": kwargs,
                "profile": profile,
                "profile_existed": (profile / "user" / "registrymodifications.xcu").is_file(),
                "source": Path(args[-1]).read_bytes(),
            }
        )
        if not self.hang:
            (profile / "user").mkdir(parents=True, exist_ok=True)
            (profile / "user" / "registrymodifications.xcu").write_text("<items/>", encoding="utf-8")
            if self.pdf:
                (Path(args[args.index("--outdir") + 1]) / "draft.pdf").write_bytes(self.pdf)
        return self

    def wait(self, timeout: float | None = None) -> int:
        if self.hang:
            raise subprocess.TimeoutExpired("soffice", timeout or 0)
        return self.returncode


@pytest.fixture
def fake_soffice(tmp_path) -> Path:
    program = tmp_path / "program" / "soffice"
    program.parent.mkdir()
    program.write_bytes(b"")
    return program


def install(monkeypatch, fake: FakeLibreOffice) -> list[Any]:
    killed: list[Any] = []
    monkeypatch.setattr(pdf_export.subprocess, "Popen", fake)
    monkeypatch.setattr(pdf_export, "_kill_tree", killed.append)  # never kill a real process id
    return killed


# --------------------------------------------------------------------------- finding the program
def test_configured_program_and_auto_detection(make_settings, fake_soffice, tmp_path, monkeypatch):
    assert pdf_export.find_libreoffice(make_settings(libreoffice_path=str(fake_soffice))) == str(fake_soffice)
    missing = make_settings()  # the test default: a path that does not exist, and nothing else is tried
    assert pdf_export.find_libreoffice(missing) is None and not pdf_export.pdf_export_available(missing)
    monkeypatch.setattr(pdf_export.shutil, "which", lambda name: f"/opt/lo/{name}" if name == "lo" else None)
    assert pdf_export.find_libreoffice(make_settings(libreoffice_path="lo")) == "/opt/lo/lo"  # a name on PATH

    auto = make_settings(libreoffice_path="")
    monkeypatch.setattr(pdf_export, "WINDOWS_DEFAULT_PATH", tmp_path / "none" / "soffice.com")
    monkeypatch.setattr(pdf_export, "LINUX_DEFAULT_PATH", tmp_path / "none" / "soffice")
    assert pdf_export.find_libreoffice(auto) is None
    monkeypatch.setattr(pdf_export, "WINDOWS_DEFAULT_PATH", fake_soffice)
    monkeypatch.setattr(pdf_export, "LINUX_DEFAULT_PATH", fake_soffice)
    assert pdf_export.find_libreoffice(auto) == str(fake_soffice)  # the platform's default install path
    monkeypatch.setattr(pdf_export.shutil, "which", lambda name: f"/usr/local/bin/{name}")
    assert pdf_export.find_libreoffice(auto) in ("/usr/local/bin/soffice", "/usr/local/bin/soffice.com")


def test_settings_defaults_and_bounds(make_settings):
    from verdictum.config import Settings

    defaults = Settings(_env_file=None)  # type: ignore[call-arg]
    assert (defaults.libreoffice_path, defaults.pdf_timeout_seconds, defaults.pdf_max_concurrent) == (
        "",
        60,
        2,
    )
    assert make_settings(libreoffice_path="  /usr/bin/soffice  ").libreoffice_path == "/usr/bin/soffice"
    for field, value in (("pdf_timeout_seconds", 4), ("pdf_timeout_seconds", 601), ("pdf_max_concurrent", 0)):
        with pytest.raises(ValueError):
            make_settings(**{field: value})


def test_no_libreoffice_is_pdf_unavailable(make_settings):
    with pytest.raises(AppError) as error:
        pdf_export.docx_to_pdf(b"PK", make_settings())
    assert (error.value.code, error.value.status_code) == ("pdf_unavailable", 503)


# --------------------------------------------------------------------------- a conversion (fake LibreOffice)
def test_conversion_command_environment_template_and_cleanup(
    make_settings, fake_soffice, monkeypatch, _own_temp_dir
):
    fake = FakeLibreOffice()
    install(monkeypatch, fake)
    monkeypatch.setenv("VERDICTUM_MASTER_KEY", "secret-master-key")
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-secret")
    monkeypatch.setenv("AWS_SECRET_ACCESS_KEY", "aws-secret")
    settings = make_settings(libreoffice_path=str(fake_soffice))

    first = pdf_export.docx_to_pdf(b"draft one", settings)
    second = pdf_export.docx_to_pdf(b"draft two", settings)
    assert first == second == b"%PDF-1.7 fake"

    template_run, *conversions = fake.runs
    assert len(conversions) == 2  # the template profile is built once per process
    assert template_run["source"].startswith(b"PK") and b"draft" not in template_run["source"]  # a blank file
    assert not template_run["profile_existed"]
    assert [run["source"] for run in conversions] == [b"draft one", b"draft two"]
    for run in conversions:
        args, kwargs = run["args"], run["kwargs"]
        assert run["profile_existed"]  # started from a copy of the template …
        assert run["profile"] != template_run["profile"]  # … in the conversion's own directory
        assert args[0] == str(fake_soffice)
        assert args[1].startswith("-env:UserInstallation=file:///") and " " not in args[1]
        assert args[2:10] == [
            "--headless",
            "--norestore",
            "--nolockcheck",
            "--nodefault",
            "--nologo",
            "--convert-to",
            "pdf",
            "--outdir",
        ]
        workdir = Path(args[-1]).parent
        assert Path(args[10]) == workdir / "out" and Path(args[-1]).name == "draft.docx"
        assert run["profile"] == workdir / "profile"
        assert kwargs.get("shell") is not True and Path(kwargs["cwd"]) == workdir
        assert kwargs["stdout"] == kwargs["stderr"] == subprocess.DEVNULL
        env = kwargs["env"]
        assert not any(key.startswith(("VERDICTUM_", "ANTHROPIC_", "AWS_")) for key in env)
        assert env["TMPDIR"] == env["TEMP"] == env["TMP"] == str(workdir)
        assert not workdir.exists()  # removed after the conversion
    # only the template profile is left, and clearing it removes it
    assert [p.name.startswith("verdictum-pdf-profile-") for p in _own_temp_dir.iterdir()] == [True]
    pdf_export.clear_profile_templates()
    assert list(_own_temp_dir.iterdir()) == []


def test_timeout_kills_the_process_and_removes_the_directory(
    make_settings, fake_soffice, monkeypatch, _own_temp_dir
):
    fake = FakeLibreOffice(hang=True)
    killed = install(monkeypatch, fake)
    with pytest.raises(AppError) as error:
        pdf_export.docx_to_pdf(
            b"draft", make_settings(libreoffice_path=str(fake_soffice), pdf_timeout_seconds=5)
        )
    assert (error.value.code, error.value.status_code) == ("pdf_failed", 503)
    assert "took too long" in error.value.message
    assert len(fake.runs) == 2 and killed == [fake, fake]  # the template run and the conversion
    assert list(_own_temp_dir.iterdir()) == []  # no template, no conversion directory


@pytest.mark.parametrize(("pdf", "returncode"), [(b"%PDF-1.7", 1), (b"", 0), (b"<html>not a pdf", 0)])
def test_a_failed_conversion_is_pdf_failed_and_drops_the_template(
    make_settings, fake_soffice, monkeypatch, _own_temp_dir, pdf, returncode
):
    fake = FakeLibreOffice()
    install(monkeypatch, fake)
    settings = make_settings(libreoffice_path=str(fake_soffice))
    pdf_export.docx_to_pdf(b"warm-up", settings)  # builds the template
    fake.pdf, fake.returncode = pdf, returncode
    with pytest.raises(AppError) as error:
        pdf_export.docx_to_pdf(b"draft", settings)
    assert (error.value.code, error.value.status_code) == ("pdf_failed", 503)
    assert list(_own_temp_dir.iterdir()) == []  # the template is dropped too
    fake.pdf, fake.returncode = b"%PDF-1.7 again", 0
    assert pdf_export.docx_to_pdf(b"draft", settings) == b"%PDF-1.7 again"
    assert not fake.runs[-1]["profile_existed"]  # later conversions start from an empty profile


def test_a_template_that_cannot_be_built_is_not_retried(make_settings, fake_soffice, monkeypatch):
    fake = FakeLibreOffice(pdf=b"")
    install(monkeypatch, fake)
    settings = make_settings(libreoffice_path=str(fake_soffice))
    with pytest.raises(AppError):
        pdf_export.docx_to_pdf(b"draft", settings)
    fake.pdf = b"%PDF-1.7"
    assert pdf_export.docx_to_pdf(b"draft", settings) == b"%PDF-1.7"
    assert len(fake.runs) == 3 and not fake.runs[-1]["profile_existed"]


@pytest.mark.parametrize("platform", ["win32", "linux"])
def test_a_deep_temporary_directory_is_refused_on_windows_before_the_draft_is_written(
    make_settings, fake_soffice, monkeypatch, _own_temp_dir, caplog, platform
):
    """LibreOffice on Windows crashes with a deep profile path: refused with a clear log line instead."""
    deep = _own_temp_dir / ("d" * (pdf_export.WINDOWS_PROFILE_PATH_LIMIT - len(str(_own_temp_dir))))
    deep.mkdir()
    monkeypatch.setattr(tempfile, "tempdir", str(deep))
    monkeypatch.setattr(pdf_export.sys, "platform", platform)
    fake = FakeLibreOffice()
    install(monkeypatch, fake)
    settings = make_settings(libreoffice_path=str(fake_soffice))
    if platform == "linux":  # no such limit elsewhere
        assert pdf_export.docx_to_pdf(b"draft", settings) == b"%PDF-1.7 fake"
        return
    with caplog.at_level(logging.WARNING, logger="verdictum.pdf_export"), pytest.raises(AppError) as error:
        pdf_export.docx_to_pdf(b"draft", settings)
    assert (error.value.code, error.value.status_code) == ("pdf_failed", 503)
    assert fake.runs == []  # LibreOffice never started
    assert list(deep.iterdir()) == []  # nothing written, nothing left
    messages = [record.getMessage() for record in caplog.records]
    assert any("too long for LibreOffice on Windows" in message for message in messages)
    assert not any(str(deep) in message for message in messages)  # the length is logged, not the path


def test_temporary_directory_errors(make_settings, fake_soffice, monkeypatch, _own_temp_dir):
    fake = FakeLibreOffice()
    install(monkeypatch, fake)
    settings = make_settings(libreoffice_path=str(fake_soffice))
    pdf_export.docx_to_pdf(b"warm-up", settings)  # builds the template

    def no_copy(*args: Any, **kwargs: Any) -> None:
        raise OSError("disk full")

    monkeypatch.setattr(pdf_export.shutil, "copytree", no_copy)
    assert pdf_export.docx_to_pdf(b"draft", settings) == b"%PDF-1.7 fake"  # from an empty profile instead
    assert not fake.runs[-1]["profile_existed"]

    def no_directory(*args: Any, **kwargs: Any) -> str:
        raise OSError("read-only file system")

    monkeypatch.setattr(pdf_export.tempfile, "mkdtemp", no_directory)
    with pytest.raises(AppError) as error:
        pdf_export.docx_to_pdf(b"draft", settings)
    assert (error.value.code, error.value.status_code) == ("pdf_failed", 503)


def test_no_free_slot_within_the_timeout_is_pdf_failed(make_settings, fake_soffice, monkeypatch):
    waited: list[float] = []

    class Busy:
        def acquire(self, timeout: float) -> bool:
            waited.append(timeout)
            return False

    fake = FakeLibreOffice()
    install(monkeypatch, fake)
    monkeypatch.setattr(pdf_export, "_slots", lambda limit: Busy())
    settings = make_settings(libreoffice_path=str(fake_soffice), pdf_timeout_seconds=7)
    with pytest.raises(AppError) as error:
        pdf_export.docx_to_pdf(b"draft", settings)
    assert (error.value.code, "busy" in error.value.message, waited) == ("pdf_failed", True, [7.0])
    assert fake.runs == []


def test_conversions_are_limited_per_process(make_settings, fake_soffice, monkeypatch):
    running, peak, lock = 0, 0, threading.Lock()
    release = threading.Event()
    fake = FakeLibreOffice()

    def wait(timeout: float | None = None) -> int:
        nonlocal running, peak
        with lock:
            running += 1
            peak = max(peak, running)
        release.wait(5)
        with lock:
            running -= 1
        return 0

    fake.wait = wait  # type: ignore[method-assign]
    install(monkeypatch, fake)
    settings = make_settings(libreoffice_path=str(fake_soffice), pdf_max_concurrent=2)
    release.set()
    pdf_export.docx_to_pdf(b"warm-up", settings)  # the template, outside the measurement
    release.clear()
    threads = [threading.Thread(target=pdf_export.docx_to_pdf, args=(b"x", settings)) for _ in range(4)]
    for thread in threads:
        thread.start()
    threading.Timer(0.5, release.set).start()
    for thread in threads:
        thread.join(10)
    assert peak == 2


# --------------------------------------------------------------------------- a real conversion
def _real_libreoffice() -> str | None:
    from verdictum.config import Settings

    return pdf_export.find_libreoffice(Settings.model_construct(libreoffice_path=""))  # auto-detection


def _filing_docx() -> bytes:
    sections = [
        {
            "key": "cause_title",
            "title": "Cause title",
            "kind": "fixed",
            "paragraphs": [
                {"id": "p-c1", "text": "IN THE DEBTS RECOVERY TRIBUNAL AT PUNE"},
                {"id": "p-c2", "text": "Example Applicant\n…Applicant"},
                {"id": "p-c3", "text": "V/s"},
                {"id": "p-c4", "text": "APPLICATION UNDER SECTION 17"},
            ],
        },
        {
            "key": "facts",
            "title": "FACTS",
            "kind": "fixed",
            "paragraphs": [
                {"id": "p-f1", "text": "1. The secured asset is a flat in Pune."},
                {"id": "p-f2", "text": "2. आवेदक ने सूचना का उत्तर दिया।"},
            ],
        },
    ]
    for item in sections:
        for p in item["paragraphs"]:
            p.update(sources=[], support="no_source", needs_review=False, review_note=None, edited=False)
    content = build_content(sections, context=None, generation={"output_language": "en"})
    firm = Firm(id=uuid.uuid4(), name="Example Legal LLP", slug="ex", legal_profile="in")
    case = Case(id=uuid.uuid4(), firm_id=firm.id, title="Example", created_by_id=uuid.uuid4())
    draft = Draft(id=uuid.uuid4(), firm_id=firm.id, case_id=case.id, title="Securitisation application")
    version = DraftVersion(
        id=uuid.uuid4(), draft_id=draft.id, version_no=1, source="manual_edit", content=content
    )
    return build_filing_docx(
        draft=draft, version=version, case=case, firm=firm, exported_at=datetime(2026, 12, 11, tzinfo=UTC)
    )


@pytest.mark.skipif(
    _real_libreoffice() is None,
    reason="LibreOffice is not installed (soffice on PATH, C:\\Program Files\\LibreOffice, /usr/bin/soffice)",
)
def test_real_conversion_is_an_a4_pdf_with_text(make_settings, _own_temp_dir):
    import pypdfium2 as pdfium

    settings = make_settings(libreoffice_path=_real_libreoffice(), pdf_timeout_seconds=REAL_TIMEOUT)
    pdf = pdf_export.docx_to_pdf(_filing_docx(), settings)
    assert pdf.startswith(b"%PDF")
    document = pdfium.PdfDocument(io.BytesIO(pdf))
    try:
        width, height = document[0].get_size()
        assert (round(width), round(height)) == (595, 842)  # A4 in points
        text = "\n".join(document[n].get_textpage().get_text_range() for n in range(len(document)))
    finally:
        document.close()
    assert "APPLICATION UNDER SECTION 17" in text and "The secured asset is a flat in Pune." in text
    assert "1." in text  # the list number is real numbering, laid out by LibreOffice
    # left behind: only the template profile, which never saw the draft
    (template,) = _own_temp_dir.iterdir()
    assert template.name.startswith("verdictum-pdf-profile-")
    for file in template.rglob("*"):
        if file.is_file():
            data = file.read_bytes()
            assert b"Securitisation" not in data and b"secured asset" not in data
