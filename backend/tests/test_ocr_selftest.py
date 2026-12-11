"""``python -m verdictum.ocr_selftest``: the Devanagari OCR proof that CI runs in the built api image.

The self-test reads the committed OCR proof pages (``samples/ocr-smoke``: Hindi and Marathi scans with their
ground truth) through the real ingestion path (PDFium rendering, ``PageOcr``, ``extract_pdf``). Here the
tesseract binary is faked: its "reading" is the real Hindi, Marathi or English text of the samples, changed
the way OCR changes it (a danda read as ``|``, Devanagari digits read as Latin digits, a lost line, Latin
gibberish). Tests with the real Tesseract models run only where ``hin`` and ``mar`` are installed (CI).

Also pinned here: the self-test needs no database, no ``.env`` and no secrets and writes no file outside the
temp directory, and the image, compose, ``.env.example``, CI and ``make ocr-smoke`` agree on the allow-list,
the four Tesseract models and the self-test command (the image itself is built and run only in Docker).
"""

from __future__ import annotations

import hashlib
import io
import json
import logging
import os
import re
import shutil
import subprocess
import sys
from collections.abc import Callable, Iterable, Sequence
from pathlib import Path
from typing import Any

import pytesseract
import pytest
import yaml

from tests.fixtures.ingestion.builders import (
    IN_NOTICE_EN_PDF,
    OCR_SMOKE_DIR,
    image_pdf,
    unicode_text_pdf,
)
from verdictum import ocr_selftest
from verdictum.config import Settings
from verdictum.services.ingestion.extract_pdf import extract_pdf
from verdictum.services.ingestion.ocr import PageOcr

BACKEND_DIR = Path(__file__).resolve().parents[1]
REPO_ROOT = BACKEND_DIR.parent
COMMITTED_MANIFEST: dict[str, Any] = json.loads((OCR_SMOKE_DIR / "manifest.json").read_text(encoding="utf-8"))
HINDI_LINES = tuple((OCR_SMOKE_DIR / "hi_clean.gt.txt").read_text(encoding="utf-8").splitlines())
MARATHI_LINES = tuple((OCR_SMOKE_DIR / "mr_clean.gt.txt").read_text(encoding="utf-8").splitlines())
INKSPREAD = "mr_inkspread.pdf"
INKSPREAD_LINES = tuple((OCR_SMOKE_DIR / "mr_inkspread.gt.txt").read_text(encoding="utf-8").splitlines())
# What the Debian mar model reads on mr_inkspread (api image, 2026-12-11): three व read as ब, which the
# cross-check with mar_best corrects (OB-33). The real ब of जबाब, थकबाकी and बोजा is read as ब.
INKSPREAD_MAIN_READING = tuple(
    line.replace("पावती", "पाबती").replace("वाहनाची", "बाहनाची").replace("सुनावणीचे", "सुनाबणीचे")
    for line in INKSPREAD_LINES
)
DEVANAGARI_DIGITS = str.maketrans("०१२३४५६७८९", "0123456789")
# mar_best: the tessdata_best mar model of the Marathi cross-check (VERDICTUM_OCR_CROSS_CHECK, on by default).
ALL_MODELS = ("eng", "hin", "hun", "mar", "mar_best", "osd")
# The Hindi model of the image and CI (OB-1): the tessdata_best script/Devanagari model under the name hin,
# pinned by commit and SHA-256 (the hin models read the Latin 1 of the cheque number on hi_clean wrongly).
HINDI_MODEL_URL = (
    "https://raw.githubusercontent.com/tesseract-ocr/tessdata_best/"
    "e12c65a915945e4c28e237a9b52bc4a8f39a0cec/script/Devanagari.traineddata"
)
HINDI_MODEL_SHA256 = "7ffe34c3cf6d512d2713a83c1f7ca580ae19e2e17d2b71c3f70e225652f907ce"
# The model of the Marathi cross-check (OB-33): tessdata_best mar of the same commit, installed as mar_best.
MAR_BEST_MODEL_URL = (
    "https://raw.githubusercontent.com/tesseract-ocr/tessdata_best/"
    "e12c65a915945e4c28e237a9b52bc4a8f39a0cec/mar.traineddata"
)
MAR_BEST_MODEL_SHA256 = "799405456528ffd688bc8173ea9179c0646120436ac35099dccb175c4c70f652"

Readings = dict[str | tuple[str, str], Sequence[str]] | Callable[[str, str | None], Sequence[str]]
# The Tesseract runs of one self-test pass over the four proof pages: each Marathi page (it holds ब) is read a
# second time for the cross-check (mar_best+eng; OB-33).
PROOF_PAGE_READINGS = ["hin+eng"] + ["mar+eng", "mar_best+eng"] * 3
FAITHFUL_READINGS: dict[str | tuple[str, str], Sequence[str]] = {
    "hin+eng": HINDI_LINES,
    "mar+eng": MARATHI_LINES,
    (INKSPREAD, "mar+eng"): INKSPREAD_LINES,
}


# --------------------------------------------------------------------------- fake tesseract binary
def _tesseract_data(lines: Iterable[str], confidence: float) -> dict[str, list[Any]]:
    """``image_to_data`` output: every line its own Tesseract line, one page-level record first."""
    data: dict[str, list[Any]] = {
        "block_num": [0],
        "par_num": [0],
        "line_num": [0],
        "text": [""],
        "conf": [-1],
    }
    for line_no, line in enumerate(lines, start=1):
        for word in line.split():
            data["block_num"].append(1)
            data["par_num"].append(1)
            data["line_num"].append(line_no)
            data["text"].append(word)
            data["conf"].append(confidence)
    return data


class FakeTesseract:
    """The tesseract binary as pytesseract sees it: a version, the installed models and a page reading.

    ``readings`` maps the ``-l`` value, or a (proof page, ``-l`` value) pair, to the lines Tesseract
    "reads", or is called with the ``-l`` value and the ``TESSDATA_PREFIX`` of the subprocess environment.
    ``installed`` likewise (a tuple or a callable). A mapping without the Marathi cross-check reading
    (``mar_best+eng``) reads it like ``mar+eng``. ``page`` is the proof page the self-test is reading (set by
    the ``tesseract`` fixture).
    """

    def __init__(
        self,
        readings: Readings,
        *,
        installed: Sequence[str] | Callable[[str | None], Sequence[str]] = ALL_MODELS,
        confidence: float = 91.0,
        found: bool = True,
    ) -> None:
        self.readings = readings
        self.installed = installed
        self.confidence = confidence
        self.found = found
        self.page: str | None = None
        self.calls: list[dict[str, Any]] = []

    def get_tesseract_version(self) -> str:
        if not self.found:
            raise pytesseract.TesseractNotFoundError()
        return "5.3.0"

    def get_languages(self, config: str = "") -> list[str]:
        if not self.found:
            raise pytesseract.TesseractNotFoundError()
        installed = self.installed
        return list(installed(os.environ.get("TESSDATA_PREFIX")) if callable(installed) else installed)

    def image_to_data(self, image, **kwargs) -> dict[str, list[Any]]:
        lang = kwargs["lang"]
        tessdata = os.environ.get("TESSDATA_PREFIX")
        self.calls.append({"lang": lang, "tessdata": tessdata, "size": image.size, "page": self.page})
        lines = (
            self.readings(lang, tessdata) if callable(self.readings) else self._lookup(self.readings, lang)
        )
        return _tesseract_data(lines, self.confidence)

    def _lookup(self, readings: dict[str | tuple[str, str], Sequence[str]], lang: str) -> Sequence[str]:
        main = lang.replace("mar_best", "mar")
        for key in ((self.page or "", lang), lang, (self.page or "", main), main):
            if key in readings:
                return readings[key]
        raise KeyError(lang)


@pytest.fixture
def tesseract(monkeypatch) -> Callable[..., FakeTesseract]:
    """Install a :class:`FakeTesseract` (default: a faithful reading of every proof page)."""
    monkeypatch.delenv("VERDICTUM_OCR_LANGUAGES", raising=False)
    monkeypatch.delenv("TESSDATA_PREFIX", raising=False)

    def install(readings: Readings | None = None, **kwargs: Any) -> FakeTesseract:
        fake = FakeTesseract(readings or FAITHFUL_READINGS, **kwargs)
        monkeypatch.setattr(pytesseract, "get_tesseract_version", fake.get_tesseract_version)
        monkeypatch.setattr(pytesseract, "get_languages", fake.get_languages)
        monkeypatch.setattr(pytesseract, "image_to_data", fake.image_to_data)
        run_fixture = ocr_selftest.run_fixture

        def reading_page(directory: Path, fixture: Any, *args: Any, **kw: Any) -> Any:
            fake.page = fixture.file
            try:
                return run_fixture(directory, fixture, *args, **kw)
            finally:
                fake.page = None

        monkeypatch.setattr(ocr_selftest, "run_fixture", reading_page)
        return fake

    return install


def _run(capsys, *argv: str) -> tuple[int, list[dict[str, Any]], str]:
    """Run the self-test; returns the exit code, the JSON lines of stdout and stderr."""
    code = ocr_selftest.main(list(argv))
    out, err = capsys.readouterr()
    return code, [json.loads(line) for line in out.splitlines() if line.strip()], err


def _by_file(records: Iterable[dict[str, Any]], run: str = "default") -> dict[str, dict[str, Any]]:
    return {record["file"]: record for record in records if record["run"] == run}


# --------------------------------------------------------------------------- fixture directories
def _write_manifest(directory: Path, entries: list[dict[str, Any]], schema_version: object = 1) -> None:
    manifest = {"schema_version": schema_version, "fixtures": entries}
    (directory / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False), encoding="utf-8")


def _copy_fixtures(tmp_path: Path, names: Iterable[str] | None = None, **overrides: Any) -> Path:
    """A fixtures directory with copies of committed proof pages (``overrides``: changed manifest fields)."""
    directory = tmp_path / "fixtures"
    directory.mkdir()
    wanted = set(names) if names is not None else None
    entries = []
    for entry in COMMITTED_MANIFEST["fixtures"]:
        if wanted is not None and entry["file"] not in wanted:
            continue
        for key in ("file", "ground_truth"):
            shutil.copyfile(OCR_SMOKE_DIR / entry[key], directory / entry[key])
        entries.append({**entry, **overrides})
    _write_manifest(directory, entries)
    return directory


def _add_fixture(
    directory: Path, name: str, data: bytes, language: str, lines: Sequence[str]
) -> dict[str, Any]:
    """Write a new fixture (PDF + ground truth) and return its manifest entry."""
    (directory / name).write_bytes(data)
    truth = name.removesuffix(".pdf") + ".gt.txt"
    (directory / truth).write_text("\n".join(lines) + "\n", encoding="utf-8")
    return {
        "file": name,
        "content_language": language,
        "ground_truth": truth,
        "target_cer": None,
        "max_cer": None,
        "must_contain": [],
        "enforce_must_contain": False,
        "sha256": hashlib.sha256(data).hexdigest(),
        "size_bytes": len(data),
    }


def _english_notice_lines(count: int = 14) -> list[str]:
    """Real English lines of the Indian demo notice (``samples/in/01``, a Latin text-layer PDF)."""
    settings = Settings(_env_file=None, env="test", ocr_engine="none")
    result = extract_pdf(IN_NOTICE_EN_PDF.read_bytes(), max_pages=5, ocr=PageOcr(settings), language="en")
    lines = [
        line for page in result.pages for line in page.text.splitlines() if len(line) > 30 and line.isascii()
    ]
    assert len(lines) >= count
    return lines[:count]


# --------------------------------------------------------------------------- the committed proof pages
def test_a_faithful_reading_of_the_proof_pages_passes(tesseract, capsys):
    fake = tesseract()
    code, records, err = _run(capsys, "--fixtures", str(OCR_SMOKE_DIR))
    assert code == 0, err
    assert "all gates passed (4 fixtures)" in err
    assert "Tesseract 5.3.0, allow-list hun+eng+hin+mar" in err
    by_file = _by_file(records)
    assert list(by_file) == ["hi_clean.pdf", "mr_clean.pdf", "mr_degraded.pdf", INKSPREAD]
    assert {name: (r["language"], r["tesseract"]) for name, r in by_file.items()} == {
        "hi_clean.pdf": ("hi", "hin+eng"),
        "mr_clean.pdf": ("mr", "mar+eng"),
        "mr_degraded.pdf": ("mr", "mar+eng"),
        INKSPREAD: ("mr", "mar+eng"),
    }
    for record in by_file.values():
        assert record["methods"] == ["ocr"]
        assert record["confidence"] == 91.0
        assert record["cer_gate"] == 0.0
        assert record["cer_raw"] == 0.0
        assert record["missing_tokens"] == []
        assert record["letters"] >= ocr_selftest.MIN_LETTERS
        assert record["devanagari_share"] >= ocr_selftest.MIN_DEVANAGARI_SHARE
        assert record["ok"] is True and record["failures"] == []
        assert isinstance(record["seconds"], float)
    assert by_file["hi_clean.pdf"]["target_cer"] == 0.05
    assert by_file["mr_degraded.pdf"]["target_cer"] is None
    # One or two models per reading, never the whole allow-list; rendered at 300 DPI (A4).
    assert [call["lang"] for call in fake.calls] == PROOF_PAGE_READINGS
    assert all(call["size"][0] > 2400 for call in fake.calls)


def test_ocr_punctuation_and_digits_are_judged_like_search_and_quote_verification(tesseract, capsys):
    # Tesseract reads the Hindi danda as "|" (ingestion restores it for Hindi) and Devanagari digits as Latin
    # digits (the gate CER folds digits, as search and the quote guard do; the raw CER counts them).
    hindi = [line.translate(DEVANAGARI_DIGITS).replace("।", "|") for line in HINDI_LINES]
    marathi = [line.translate(DEVANAGARI_DIGITS) for line in MARATHI_LINES]
    assert hindi != list(HINDI_LINES) and marathi != list(MARATHI_LINES)
    tesseract({"hin+eng": hindi, "mar+eng": marathi, (INKSPREAD, "mar+eng"): INKSPREAD_LINES})
    code, records, err = _run(capsys, "--fixtures", str(OCR_SMOKE_DIR))
    assert code == 0, err
    by_file = _by_file(records)
    for record in by_file.values():
        assert record["cer_gate"] == 0.0
        assert record["missing_tokens"] == []  # must_contain is matched after fold_search ("004512")
    # mr_inkspread has neither digits nor a danda.
    assert [name for name, record in by_file.items() if record["cer_raw"] > 0.0] == [
        "hi_clean.pdf",
        "mr_clean.pdf",
        "mr_degraded.pdf",
    ]


def test_the_committed_phase_2_manifest_gates_on_the_measured_thresholds(tesseract, capsys):
    # Measured in the api image on 2026-10-27 (gate CER hi_clean 0.0058, mr_clean 0.0015):
    # max_cer = min(0.05, ceil((gate CER + 0.02) * 100) / 100). The tokens are enforced only where the real
    # reading found them all; the degraded page has none. hi_clean's tokens since 2026-11-03 (OB-1): with the
    # Debian hin model it read the cheque number 004512 as 004542, the image's Devanagari model reads every
    # token (gate CER 0.0058 again, so max_cer stays 0.03). mr_inkspread (OB-33, 2026-12-11): gate CER 0.0153
    # with the cross-check, so max_cer 0.04, and every token found.
    assert [(f["file"], f["max_cer"], f["enforce_must_contain"]) for f in COMMITTED_MANIFEST["fixtures"]] == [
        ("hi_clean.pdf", 0.03, True),
        ("mr_clean.pdf", 0.03, True),
        ("mr_degraded.pdf", None, False),
        (INKSPREAD, 0.04, True),
    ]
    # A poor reading: the line with "न्यायालय" (Hindi) / "न्यायालयात" (Marathi) / "बोजा" is lost.
    tesseract(
        {
            "hin+eng": [line for line in HINDI_LINES if "न्यायालय" not in line],
            "mar+eng": [line for line in MARATHI_LINES if "न्यायालयात" not in line],
            (INKSPREAD, "mar+eng"): [line for line in INKSPREAD_LINES if "बोजा" not in line],
        }
    )
    code, records, err = _run(capsys, "--fixtures", str(OCR_SMOKE_DIR))
    assert code == 1
    by_file = _by_file(records)
    assert by_file["hi_clean.pdf"]["missing_tokens"] == ["न्यायालय"]
    assert by_file["mr_clean.pdf"]["missing_tokens"] == ["न्यायालयात"]
    assert by_file[INKSPREAD]["missing_tokens"] == ["बोजा"]
    assert all(record["cer_gate"] > 0.03 for record in by_file.values())
    assert by_file[INKSPREAD]["cer_gate"] > 0.04
    assert {name: record["ok"] for name, record in by_file.items()} == {
        "hi_clean.pdf": False,
        "mr_clean.pdf": False,
        "mr_degraded.pdf": True,
        INKSPREAD: False,
    }
    assert "FAILED hi_clean.pdf: gate CER" in err
    assert "FAILED hi_clean.pdf: tokens not found" in err
    assert "FAILED mr_clean.pdf: tokens not found" in err
    assert "FAILED mr_inkspread.pdf: gate CER" in err
    assert "FAILED mr_inkspread.pdf: tokens not found" in err
    # --report-only keeps the phase-1 behaviour: the same reading passes the sanity gates.
    code, records, err = _run(capsys, "--fixtures", str(OCR_SMOKE_DIR), "--report-only")
    assert code == 0, err
    assert all(record["ok"] for record in records)


def test_the_cross_check_corrects_va_on_the_ink_spread_page_and_its_gate_needs_it(
    tesseract, monkeypatch, capsys
):
    """OB-33: on mr_inkspread the main reading has ब for three व; the mar_best reading corrects exactly
    those letters (the real ब of the other tokens stays), so the enforced tokens are found only with the
    cross-check."""
    readings = {**FAITHFUL_READINGS, (INKSPREAD, "mar+eng"): INKSPREAD_MAIN_READING}
    readings[(INKSPREAD, "mar_best+eng")] = INKSPREAD_LINES
    fake = tesseract(readings)
    code, records, err = _run(capsys, "--fixtures", str(OCR_SMOKE_DIR))
    assert code == 0, err
    page = _by_file(records)[INKSPREAD]
    assert (page["cer_gate"], page["missing_tokens"], page["ok"]) == (0.0, [], True)
    assert [call["lang"] for call in fake.calls if call["page"] == INKSPREAD] == ["mar+eng", "mar_best+eng"]

    monkeypatch.setenv("VERDICTUM_OCR_CROSS_CHECK", "false")
    fake = tesseract(readings)
    code, records, err = _run(capsys, "--fixtures", str(OCR_SMOKE_DIR))
    assert code == 1
    page = _by_file(records)[INKSPREAD]
    assert page["missing_tokens"] == ["पावती", "वाहनाची", "सुनावणीचे"]
    assert page["cer_gate"] > 0.0
    assert "FAILED mr_inkspread.pdf: tokens not found" in err
    assert "mar_best+eng" not in [call["lang"] for call in fake.calls]


@pytest.mark.parametrize(("confidence", "warnings"), [(82.9, ["ocr_low_confidence"]), (83.0, [])])
def test_the_record_shows_the_calibrated_low_confidence_threshold(tesseract, capsys, confidence, warnings):
    # hi and mr are calibrated at 83 (languages.LOW_CONFIDENCE_THRESHOLDS). The warning is reported, not
    # gated: the self-test gates on the CER and the tokens, ingestion uses the warning (or vision).
    tesseract(confidence=confidence)
    code, records, err = _run(capsys, "--fixtures", str(OCR_SMOKE_DIR))
    assert code == 0, err
    for record in _by_file(records).values():
        assert (record["confidence"], record["warnings"]) == (confidence, warnings)


# --------------------------------------------------------------------------- manifest thresholds (phase 2)
def _poor_hindi_reading() -> dict[str, Sequence[str]]:
    return {"hin+eng": [line for line in HINDI_LINES if "न्यायालय" not in line], "mar+eng": MARATHI_LINES}


def test_manifest_thresholds_fail_the_run(tesseract, tmp_path, capsys):
    directory = _copy_fixtures(tmp_path, {"hi_clean.pdf"}, max_cer=0.02, enforce_must_contain=True)
    tesseract(_poor_hindi_reading())
    code, records, err = _run(capsys, "--fixtures", str(directory))
    assert code == 1
    (record,) = records
    assert record["ok"] is False
    assert record["cer_gate"] > 0.02
    assert record["missing_tokens"] == ["न्यायालय"]
    assert any("above max_cer 0.02" in failure for failure in record["failures"])
    assert any(failure.startswith("tokens not found") for failure in record["failures"])
    assert "FAILED hi_clean.pdf: gate CER" in err


def test_report_only_ignores_the_thresholds_but_still_reports(tesseract, tmp_path, capsys):
    directory = _copy_fixtures(tmp_path, {"hi_clean.pdf"}, max_cer=0.02, enforce_must_contain=True)
    tesseract(_poor_hindi_reading())
    code, records, err = _run(capsys, "--fixtures", str(directory), "--report-only")
    assert code == 0, err
    assert "report only" in err
    (record,) = records
    assert record["ok"] is True
    assert record["cer_gate"] > 0.02
    assert record["missing_tokens"] == ["न्यायालय"]


def test_a_reading_within_the_thresholds_passes(tesseract, tmp_path, capsys):
    directory = _copy_fixtures(tmp_path, {"mr_clean.pdf"}, max_cer=0.05, enforce_must_contain=True)
    # One wrong letter (रक्कम read as रक्कन) stays well within 5 %; the token is still found in line 3.
    reading = [line.replace("रक्कम दिली", "रक्कन दिली") for line in MARATHI_LINES]
    tesseract({"mar+eng": reading})
    code, records, err = _run(capsys, "--fixtures", str(directory))
    assert code == 0, err
    assert 0 < records[0]["cer_gate"] <= 0.05


# --------------------------------------------------------------------------- sanity gates (always on)
def test_a_hindi_page_read_as_latin_text_fails_the_devanagari_gate(tesseract, tmp_path, capsys):
    directory = _copy_fixtures(tmp_path, {"hi_clean.pdf"})
    tesseract({"hin+eng": _english_notice_lines()})  # what an English-only model would make of the page
    code, records, err = _run(capsys, "--fixtures", str(directory), "--report-only")
    assert code == 1
    (record,) = records
    assert record["devanagari_share"] == 0.0
    assert record["letters"] >= ocr_selftest.MIN_LETTERS
    assert record["failures"] == ["Devanagari share 0.000 is below 0.6"]
    assert "FAILED hi_clean.pdf: Devanagari share" in err


def test_an_english_proof_page_has_no_devanagari_gate(tesseract, tmp_path, capsys):
    directory = tmp_path / "fixtures"
    directory.mkdir()
    lines = _english_notice_lines()
    entry = _add_fixture(directory, "en_clean.pdf", image_pdf(["\n".join(lines)]), "en", lines)
    _write_manifest(directory, [entry])
    fake = tesseract({"eng": lines})
    code, records, err = _run(capsys, "--fixtures", str(directory))
    assert code == 0, err
    (record,) = records
    assert (record["language"], record["tesseract"], record["methods"]) == ("en", "eng", ["ocr"])
    assert record["devanagari_share"] == 0.0
    assert record["cer_gate"] == 0.0
    assert [call["lang"] for call in fake.calls] == ["eng"]


def test_nothing_recognised_fails(tesseract, tmp_path, capsys):
    directory = _copy_fixtures(tmp_path, {"mr_degraded.pdf"})
    tesseract({"mar+eng": []})
    code, records, _ = _run(capsys, "--fixtures", str(directory), "--report-only")
    assert code == 1
    (record,) = records
    assert record["confidence"] is None
    assert record["letters"] == 0
    assert "Tesseract gave no numeric mean confidence" in record["failures"]
    assert "only 0 letters were read (at least 200 expected)" in record["failures"]


def test_a_page_with_a_text_layer_is_not_an_ocr_proof(tesseract, tmp_path, capsys):
    directory = tmp_path / "fixtures"
    directory.mkdir()
    entry = _add_fixture(
        directory, "mr_text_layer.pdf", unicode_text_pdf(list(MARATHI_LINES)), "mr", MARATHI_LINES
    )
    _write_manifest(directory, [entry])
    fake = tesseract()
    code, records, _ = _run(capsys, "--fixtures", str(directory), "--report-only")
    assert code == 1
    (record,) = records
    assert record["methods"] == ["text"]
    assert record["cer_gate"] == 0.0  # the text layer is exact, but Tesseract never read the page
    assert any("were not read by Tesseract" in failure for failure in record["failures"])
    assert fake.calls == []


def test_a_fixture_that_differs_from_the_manifest_fails(tesseract, tmp_path, capsys):
    directory = _copy_fixtures(tmp_path, {"hi_clean.pdf"}, sha256="0" * 64)
    tesseract()
    code, records, _ = _run(capsys, "--fixtures", str(directory))
    assert code == 1
    assert records[0]["failures"] == ["the file does not match the sha256 and size_bytes of the manifest"]


def test_missing_language_packs_fail_and_are_logged(tesseract, capsys, caplog):
    tesseract(installed=("eng", "hun", "osd"))
    with caplog.at_level(logging.WARNING, logger="verdictum.ocr_selftest"):
        code, records, err = _run(capsys, "--fixtures", str(OCR_SMOKE_DIR))
    assert code == 1
    assert "FAILED Tesseract language packs missing: hin, mar, mar_best" in err
    (warning,) = [r for r in caplog.records if r.getMessage() == "ocr.language_pack_missing"]
    assert warning.missing == ["hin", "mar", "mar_best"]
    assert warning.allowed == "hun+eng+hin+mar"
    assert len(records) == 4  # the pages are still read and reported


def test_without_the_tesseract_binary_nothing_runs(tesseract, capsys):
    fake = tesseract(found=False)
    code, records, err = _run(capsys, "--fixtures", str(OCR_SMOKE_DIR))
    assert code == 1
    assert "tesseract binary not found" in err
    assert records == []
    assert fake.calls == []


# --------------------------------------------------------------------------- settings, database, files
def test_the_allow_list_comes_from_the_environment(tesseract, monkeypatch, capsys):
    fake = tesseract()
    monkeypatch.setenv("VERDICTUM_OCR_LANGUAGES", "hun+eng")
    code, records, err = _run(capsys, "--fixtures", str(OCR_SMOKE_DIR))
    assert code == 1
    assert "allow-list hun+eng" in err
    for record in records:
        assert record["tesseract"] is None
        assert record["failures"] == [
            f"the OCR allow-list hun+eng has no Tesseract model for {record['language']}"
        ]
    assert fake.calls == []


def test_dot_env_and_other_settings_are_ignored(tesseract, monkeypatch, tmp_path, capsys):
    monkeypatch.chdir(tmp_path)
    (tmp_path / ".env").write_text(
        "VERDICTUM_OCR_LANGUAGES=hun+eng\nVERDICTUM_OCR_ENGINE=none\n", encoding="utf-8"
    )
    monkeypatch.setenv("VERDICTUM_OCR_ENGINE", "none")  # the self-test always runs Tesseract
    monkeypatch.setenv("VERDICTUM_LLM_PROVIDER", "anthropic")  # and never calls an AI provider
    monkeypatch.setenv("VERDICTUM_DATABASE_URL", "postgresql+psycopg://nobody:x@127.0.0.1:1/none")
    fake = tesseract()
    code, _, err = _run(capsys, "--fixtures", str(OCR_SMOKE_DIR))
    assert code == 0, err
    assert [call["lang"] for call in fake.calls] == PROOF_PAGE_READINGS
    assert sorted(path.name for path in tmp_path.iterdir()) == [".env"]  # nothing written to the cwd


def test_no_database_engine_and_no_app_settings_are_used(tesseract, monkeypatch, capsys):
    import verdictum.config
    import verdictum.db

    def forbidden(*args: object, **kwargs: object) -> None:
        raise AssertionError("the OCR self-test must not touch the database or the app settings")

    for name in ("make_engine", "create_dev_schema", "make_session_factory"):
        monkeypatch.setattr(verdictum.db, name, forbidden)
    monkeypatch.setattr(verdictum.config, "get_settings", forbidden)
    tesseract()
    code, _, err = _run(capsys, "--fixtures", str(OCR_SMOKE_DIR))
    assert code == 0, err


def test_importing_the_self_test_loads_no_database_or_ai_code():
    probe = (
        "import json, sys, verdictum.ocr_selftest; "
        "print(json.dumps(sorted(m for m in sys.modules if m.split('.')[0] in {'sqlalchemy', 'anthropic', "
        "'fastapi', 'psycopg'} or m.startswith(('verdictum.db', 'verdictum.models', 'verdictum.ai')))))"
    )
    result = subprocess.run(  # noqa: S603 - fixed arguments, the test's own interpreter
        [sys.executable, "-c", probe], cwd=BACKEND_DIR, capture_output=True, text=True, check=True
    )
    assert json.loads(result.stdout) == []


def _path_without_tesseract() -> str:
    def has_tesseract(entry: str) -> bool:
        try:
            return any((Path(entry) / name).exists() for name in ("tesseract", "tesseract.exe"))
        except OSError:
            return False

    entries = os.environ.get("PATH", "").split(os.pathsep)
    return os.pathsep.join(entry for entry in entries if entry and not has_tesseract(entry))


def test_command_line_without_tesseract_exits_1_and_writes_nothing(tmp_path):
    env = {**os.environ, "PATH": _path_without_tesseract(), "PYTHONIOENCODING": "utf-8"}
    env["PYTHONPATH"] = os.pathsep.join(filter(None, [str(BACKEND_DIR), env.get("PYTHONPATH")]))
    result = subprocess.run(  # noqa: S603 - fixed arguments, the test's own interpreter
        [sys.executable, "-m", "verdictum.ocr_selftest", "--fixtures", str(OCR_SMOKE_DIR)],
        cwd=tmp_path,
        env=env,
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=120,
        check=False,
    )
    assert result.returncode == 1, result.stderr
    assert "tesseract binary not found" in result.stderr
    assert result.stdout == ""
    assert list(tmp_path.iterdir()) == []  # no ./data, no database file, nothing


# --------------------------------------------------------------------------- --tessdata-dir (benchmark)
def test_tessdata_dir_runs_again_with_that_tessdata_and_compares(tesseract, tmp_path, capsys):
    best = tmp_path / "tessdata_best"
    best.mkdir()
    prefix = str(best.resolve())
    # The fast model misreads a word that is no must_contain token (hi_clean's tokens are enforced).
    hindi_fast = [line.replace("सारांश", "सारांस") for line in HINDI_LINES]

    def reading(lang: str, tessdata: str | None) -> Sequence[str]:
        if lang == "hin+eng":
            return HINDI_LINES if tessdata == prefix else hindi_fast
        return INKSPREAD_LINES if fake.page == INKSPREAD else MARATHI_LINES

    fake = tesseract(
        reading,
        installed=lambda tessdata: ("eng", "hin", "mar", "mar_best") if tessdata == prefix else ALL_MODELS,
    )
    code, records, err = _run(capsys, "--fixtures", str(OCR_SMOKE_DIR), "--tessdata-dir", str(best))
    assert code == 0, err
    runs = [record["run"] for record in records]
    assert runs == ["default"] * 4 + ["tessdata_dir"] * 4 + ["comparison"] * 4
    comparison = _by_file(records, "comparison")["hi_clean.pdf"]
    assert comparison["tessdata_dir"] == prefix
    assert comparison["cer_gate"]["default"] > 0.0
    assert comparison["cer_gate"]["tessdata_dir"] == 0.0
    assert set(comparison["seconds"]) == {"default", "tessdata_dir"}
    readings = len(PROOF_PAGE_READINGS)
    assert [call["tessdata"] for call in fake.calls] == [None] * readings + [prefix] * readings
    assert "TESSDATA_PREFIX" not in os.environ  # only the subprocesses of that run saw it


def test_tessdata_dir_restores_an_existing_tessdata_prefix(tesseract, tmp_path, monkeypatch, capsys):
    best = tmp_path / "best"
    best.mkdir()
    monkeypatch.setenv("TESSDATA_PREFIX", "/usr/share/tesseract-ocr/5/tessdata")
    fake = tesseract()
    code, _, err = _run(capsys, "--fixtures", str(OCR_SMOKE_DIR), "--tessdata-dir", str(best))
    assert code == 0, err
    readings = len(PROOF_PAGE_READINGS)
    assert [call["tessdata"] for call in fake.calls] == ["/usr/share/tesseract-ocr/5/tessdata"] * readings + [
        str(best.resolve())
    ] * readings
    assert os.environ["TESSDATA_PREFIX"] == "/usr/share/tesseract-ocr/5/tessdata"


def test_tessdata_dir_must_hold_every_model_the_pages_need(tesseract, tmp_path, capsys):
    best = tmp_path / "best"
    best.mkdir()
    prefix = str(best.resolve())
    tesseract(installed=lambda tessdata: ("hin", "mar") if tessdata == prefix else ALL_MODELS)
    code, _, err = _run(capsys, "--fixtures", str(OCR_SMOKE_DIR), "--tessdata-dir", str(best))
    assert code == 1
    assert f"--tessdata-dir {prefix} lacks the models: eng, mar_best" in err


def test_tessdata_dir_must_exist(tesseract, tmp_path, capsys):
    fake = tesseract()
    code, records, err = _run(
        capsys, "--fixtures", str(OCR_SMOKE_DIR), "--tessdata-dir", str(tmp_path / "nope")
    )
    assert code == 2
    assert "is not a directory" in err
    assert records == [] and fake.calls == []


# --------------------------------------------------------------------------- manifest validation
def test_fixtures_directory_must_exist(tesseract, tmp_path, capsys):
    tesseract()
    code, _, err = _run(capsys, "--fixtures", str(tmp_path / "missing"))
    assert code == 2
    assert "is not a directory" in err


def _first_entry(**changes: Any) -> list[dict[str, Any]]:
    return [{**COMMITTED_MANIFEST["fixtures"][0], **changes}]


@pytest.mark.parametrize(
    ("entries", "schema_version", "message"),
    [
        (_first_entry(), 2, "schema_version 1"),
        ([], 1, "lists no fixtures"),
        (_first_entry(file="../hi_clean.pdf"), 1, "plain file name"),
        (_first_entry(file="sub/hi_clean.pdf"), 1, "plain file name"),
        (_first_entry(ground_truth="..\\hi_clean.gt.txt"), 1, "plain file name"),
        (_first_entry(content_language="de"), 1, "unknown content_language"),
        (_first_entry(must_contain="चेक"), 1, "must_contain"),
        (_first_entry(max_cer=5), 1, "max_cer must be null or a number between 0 and 1"),
        (_first_entry(enforce_must_contain="yes"), 1, "enforce_must_contain"),
        (_first_entry(sha256="abc"), 1, "sha256"),
        (_first_entry() * 2, 1, "lists a fixture twice"),
    ],
)
def test_a_malformed_manifest_is_rejected(tesseract, tmp_path, capsys, entries, schema_version, message):
    _write_manifest(tmp_path, entries, schema_version)
    fake = tesseract()
    code, records, err = _run(capsys, "--fixtures", str(tmp_path))
    assert code == 1
    assert message in err
    assert records == [] and fake.calls == []


def test_a_directory_without_manifest_is_rejected(tesseract, tmp_path, capsys):
    tesseract()
    code, _, err = _run(capsys, "--fixtures", str(tmp_path))
    assert code == 1
    assert "cannot read manifest.json" in err


# --------------------------------------------------------------------------- CER and output
def test_character_error_rate_with_hindi_marathi_and_english_text():
    cer = ocr_selftest.character_error_rate
    assert cer("दिनांक 12.08.2026", "दिनांक १२.०८.२०२६", fold=True) == 0.0
    assert cer("दिनांक 12.08.2026", "दिनांक १२.०८.२०२६", fold=False) == 8 / len("दिनांक १२.०८.२०२६")
    # A lost nukta is no error for the gate (search and verification fold it too); NFD input is normalised.
    assert cer("जमानत के लिए फाइल", "ज़मानत के लिए फ़ाइल", fold=True) == 0.0
    assert cer("जमानत के लिए फाइल", "ज़मानत के लिए फ़ाइल", fold=False) > 0.0
    marathi = "धनादेश क्रमांक 004512 ची रक्कम ₹ 4,50,000 होती."
    assert cer(" ".join(marathi.split()).replace(" ", "\n  "), marathi, fold=True) == 0.0
    english = "The payee relies on the cheque return memo."
    assert cer(english.replace("payee", "payce"), english, fold=False) == 1 / len(english)
    with pytest.raises(ValueError, match="empty"):
        cer("text", " \n ", fold=True)


def test_output_survives_a_console_without_utf8(monkeypatch):
    stream = io.TextIOWrapper(io.BytesIO(), encoding="cp1252")
    monkeypatch.setattr(sys, "stdout", stream)
    record = {"file": "mr_clean.pdf", "missing_tokens": ["धनादेश"]}
    ocr_selftest._emit(record)
    stream.flush()
    assert json.loads(stream.buffer.getvalue().decode("cp1252")) == record


# --------------------------------------------------------------------------- real Tesseract (CI, Docker)
def _installed_models() -> set[str]:
    if shutil.which("tesseract") is None:
        return set()
    try:
        return set(pytesseract.get_languages(config=""))
    except (pytesseract.TesseractNotFoundError, pytesseract.TesseractError, OSError):
        return set()


def test_real_tesseract_passes_the_self_test(monkeypatch, capsys, tmp_path):
    installed = _installed_models()
    if not {"hun", "eng", "hin", "mar"} <= installed:
        pytest.skip(
            "the Tesseract models hun, eng, hin and mar are not all installed (they are in the image)"
        )
    monkeypatch.delenv("VERDICTUM_OCR_LANGUAGES", raising=False)
    monkeypatch.delenv("TESSDATA_PREFIX", raising=False)
    monkeypatch.delenv("VERDICTUM_OCR_CROSS_CHECK", raising=False)
    directory, pages = OCR_SMOKE_DIR, ["hi_clean.pdf", "mr_clean.pdf", "mr_degraded.pdf", INKSPREAD]
    if "mar_best" not in installed:
        # Without the cross-check model (CI's backend job installs Ubuntu's models and the pinned hin):
        # the three pages that read the same with and without it, cross-check off. mr_inkspread needs
        # mar_best; the image has it and CI's container job runs all four pages there (OB-33).
        monkeypatch.setenv("VERDICTUM_OCR_CROSS_CHECK", "false")
        pages = pages[:3]
        directory = _copy_fixtures(tmp_path, pages)
    code, records, err = _run(capsys, "--fixtures", str(directory))
    print(err)
    for record in records:
        print(json.dumps(record, ensure_ascii=False))
    assert code == 0, err
    assert [(r["file"], r["tesseract"], r["ok"]) for r in records] == [
        (page, "hin+eng" if page.startswith("hi_") else "mar+eng", True) for page in pages
    ]


# --------------------------------------------------------------------------- image, compose, env, CI, make
def _read(relative: str) -> str:
    return (REPO_ROOT / relative).read_text(encoding="utf-8")


def test_the_allow_list_default_is_the_same_everywhere():
    allow_list = ocr_selftest.DEFAULT_ALLOW_LIST
    assert allow_list == "hun+eng+hin+mar"
    assert Settings.model_fields["ocr_languages"].default == allow_list
    assert re.findall(r"VERDICTUM_OCR_LANGUAGES=(\S+)", _read("backend/Dockerfile")) == [allow_list]
    compose = yaml.safe_load(_read("docker-compose.yml"))
    assert (
        compose["x-verdictum-env"]["VERDICTUM_OCR_LANGUAGES"] == f"${{VERDICTUM_OCR_LANGUAGES:-{allow_list}}}"
    )
    assert re.findall(r"(?m)^VERDICTUM_OCR_LANGUAGES=(.*)$", _read(".env.example")) == [allow_list]


def test_the_image_installs_and_checks_the_five_models_and_imports_the_self_test():
    dockerfile = _read("backend/Dockerfile")
    for code in ("hun", "eng", "mar"):
        assert f"tesseract-ocr-{code}" in dockerfile
    # hin is the pinned Devanagari model of CI (OB-1), not the Debian package: added with its checksum, made
    # readable for uid 10001 (a downloaded file is 0600 otherwise) and checked again. It is added after apt,
    # so that ADD creates no directory (it would get the file's mode 0644, which uid 10001 cannot traverse).
    # mar_best (OB-33), the tessdata_best mar model of the Marathi cross-check, is added the same way.
    assert "tesseract-ocr-hin" not in dockerfile
    tessdata_hin = "/usr/share/tesseract-ocr/5/tessdata/hin.traineddata"
    tessdata_mar_best = "/usr/share/tesseract-ocr/5/tessdata/mar_best.traineddata"
    added = re.findall(r"(?m)^ADD --checksum=(\S+) (--chmod=\S+) \\\n\s+(\S+) \\\n\s+(\S+)$", dockerfile)
    assert added == [
        (f"sha256:{HINDI_MODEL_SHA256}", "--chmod=644", HINDI_MODEL_URL, tessdata_hin),
        (f"sha256:{MAR_BEST_MODEL_SHA256}", "--chmod=644", MAR_BEST_MODEL_URL, tessdata_mar_best),
    ]
    assert dockerfile.index("tesseract-ocr-mar") < dockerfile.index("ADD --checksum")
    check = (
        "RUN printf '%s\\n' \\\n"
        f'            "{HINDI_MODEL_SHA256}  {tessdata_hin}" \\\n'
        f'            "{MAR_BEST_MODEL_SHA256}  {tessdata_mar_best}" \\\n'
        "    | sha256sum -c -"
    )
    assert dockerfile.rindex("ADD --checksum") < dockerfile.index(check)
    # The build fails when a model is missing or unreadable: the list comes from the runtime user.
    listing = "setpriv --reuid=10001 --regid=10001 --clear-groups tesseract --list-langs 2>/dev/null"
    assert f'langs="$({listing})"' in dockerfile
    loop = "for l in hun eng hin mar mar_best; do"
    assert dockerfile.index(check) < dockerfile.index(listing) < dockerfile.index(loop)
    assert 'python -c "import verdictum.ocr_selftest"' in dockerfile
    # The build-time smoke checks files by path: they must exist (a rename would break the image build).
    checked = re.findall(r"test -f /app/(\S+)", dockerfile)
    assert "verdictum/ai/demo/fixtures/in_sample_case_facts.json" in checked
    assert "verdictum/ai/prompts/system_legal_analyst_in.md" in checked
    for path in checked:
        assert (BACKEND_DIR / path).is_file(), path


def _workflow() -> dict[Any, Any]:
    workflow: dict[Any, Any] = yaml.safe_load(_read(".github/workflows/ci.yml"))
    return workflow


def test_ci_installs_the_models_and_runs_the_self_test_in_the_built_image():
    workflow = _workflow()
    triggers = workflow["on"] if "on" in workflow else workflow[True]  # YAML 1.1 reads the key `on` as true
    assert triggers["push"]["branches"] == ["main", "master"]  # pull requests run CI (DESIGN.md 0.6)
    backend = {step.get("name"): step for step in workflow["jobs"]["backend"]["steps"]}
    step = backend["Install OCR engine (Tesseract hun + eng + hin + mar; hin is the pinned Devanagari model)"]
    install = step["run"]
    for code in ("hun", "eng", "hin", "mar"):
        assert f"tesseract-ocr-{code}" in install
    # The Hindi model: downloaded from the pinned commit, checked by SHA-256 and installed over the file of
    # Ubuntu's tesseract-ocr-hin package (found by dpkg, not by a hard-coded tessdata path).
    assert step["env"] == {"HIN_MODEL_URL": HINDI_MODEL_URL, "HIN_MODEL_SHA256": HINDI_MODEL_SHA256}
    assert re.fullmatch(r"[0-9a-f]{64}", HINDI_MODEL_SHA256)
    assert "dpkg -L tesseract-ocr-hin" in install
    assert 'curl -fsSL --retry 5 -o "$RUNNER_TEMP/hin.traineddata" "$HIN_MODEL_URL"' in install
    assert install.count("| sha256sum -c -") == 2  # the download, then the installed file
    lines = install.splitlines()
    assert lines.index(next(line for line in lines if "sha256sum -c" in line)) < lines.index(
        next(line for line in lines if line.startswith("sudo install "))
    )
    names = [step.get("name") for step in workflow["jobs"]["docker"]["steps"]]
    smoke_name = "OCR language packs and Devanagari OCR smoke test (api image)"
    assert names.index(smoke_name) == names.index("Build backend image") + 1
    assert names.index(smoke_name) < names.index("Trivy scan (backend image, fail on fixable CRITICAL)")
    script = workflow["jobs"]["docker"]["steps"][names.index(smoke_name)]["run"]
    assert "for l in hun eng hin mar; do" in script
    assert "--network none --read-only --tmpfs /tmp:size=256m --cap-drop ALL" in script
    assert '-v "$PWD/samples/ocr-smoke:/fixtures:ro"' in script
    assert script.rstrip().endswith("python -m verdictum.ocr_selftest --fixtures /fixtures")  # thresholds on


def _make_recipe(target: str) -> list[str]:
    lines = _read("Makefile").splitlines()
    start = next(i for i, line in enumerate(lines) if line.startswith(f"{target}:"))
    recipe = []
    for line in lines[start + 1 :]:
        if not line.startswith("\t"):
            break
        recipe.append(line[1:])
    return recipe


def test_make_ocr_smoke_uses_a_dedicated_image_and_deletes_nothing():
    makefile = _read("Makefile")
    assert "OCR_SMOKE_IMAGE := verdictum-indic-verify/api:indic" in makefile
    assert re.search(r"(?m)^\.PHONY: ocr-smoke$", makefile)
    recipe = _make_recipe("ocr-smoke")
    script = "\n".join(recipe)
    assert "docker build -t $(OCR_SMOKE_IMAGE) backend" in script
    assert "--entrypoint tesseract $(OCR_SMOKE_IMAGE) --list-langs" in script
    assert "for l in hun eng hin mar; do" in script
    assert "python -m verdictum.ocr_selftest --fixtures /fixtures $(ARGS)" in script
    # Removal commands only ever appear inside quoted text that is printed for the user.
    for line in recipe:
        unquoted = re.sub(r"'[^']*'|\"[^\"]*\"", "", line)
        assert not re.search(
            r"docker\s+(image\s+rm|rmi|rm|builder\s+prune|system\s+prune|volume|compose)", unquoted
        )
    assert "docker image rm -f %s" in script  # the printed clean-up: only image IDs this run added
