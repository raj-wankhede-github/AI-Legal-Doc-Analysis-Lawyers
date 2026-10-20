"""Verify the Verdictum sample documents.

Run from the repository root (any Python with the packages in ``requirements.txt``)::

    python samples/source/verify_samples.py            # all checks, exit code 1 on failure
    python samples/source/verify_samples.py --word     # also measure DOCX pages with MS Word (Windows)
    python samples/source/verify_samples.py --set in   # the Indian set (samples/in), see in/verify_in.py
    python samples/source/verify_samples.py --set ocr-smoke   # the Devanagari OCR proof fixtures

Checks
------
* every output exists, is < 2 MB and opens with pypdf / python-docx
* text PDFs: expected page count, extractable text with correct Hungarian accents
  (no ``õ``/``û`` look-alikes, no U+FFFD, no ``(cid:…)``), no unrendered ``{{placeholders}}``,
  no words split at a line-final hyphen
* scanned PDF: exactly one page, **no text layer** (pypdf and pdfium both return nothing),
  no fonts, one raster image of 200-300 DPI
* security: PDFs carry no JavaScript, actions, forms, annotations, links or embedded files;
  DOCX files carry no macros, ActiveX/OLE objects, external relationships or suspicious
  ZIP structure (they are also positive controls for the upload validator)
* consistency: canonical facts appear in the documents that must contain them; fictional
  identifiers fail the official check-digit rules; every address uses ``.example``
* every ``verbatim_sentences`` entry is found in the extracted text, on a single page
* ``manifest.json`` matches the spec and the files on disk (hashes, sizes, page counts)
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import subprocess
import sys
import zipfile
from collections.abc import Iterable
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
SAMPLES_DIR = HERE.parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

import case_facts as f  # noqa: E402
from manifest_spec import DOCUMENTS, DocSpec  # noqa: E402

MAX_BYTES = 2 * 1024 * 1024
GROUND_TRUTH_DIR = HERE / "ocr_ground_truth"
MANIFEST_PATH = SAMPLES_DIR / "manifest.json"

_PDF_FORBIDDEN_TOKENS = (
    b"/JavaScript",
    b"/JS",
    b"/Launch",
    b"/EmbeddedFile",
    b"/EmbeddedFiles",
    b"/RichMedia",
    b"/XFA",
    b"/AcroForm",
    b"/OpenAction",
    b"/URI",
    b"/SubmitForm",
    b"/ImportData",
    b"/GoToR",
    b"/GoToE",
)
_PDF_TOKEN_RE = re.compile(rb"(" + b"|".join(re.escape(t) for t in _PDF_FORBIDDEN_TOKENS) + rb")(?=[\s/<>\[\]()])")


# --------------------------------------------------------------------------------------
# Extraction helpers (also used by build_samples.py)
# --------------------------------------------------------------------------------------
def collapse_ws(text: str) -> str:
    """Collapse every whitespace run (incl. newlines, NBSP) to one space."""
    return re.sub(r"\s+", " ", text).strip()


def pdf_pages_pypdf(path: Path) -> list[str]:
    from pypdf import PdfReader

    reader = PdfReader(str(path))
    return [page.extract_text() or "" for page in reader.pages]


def pdf_pages_pdfium(path: Path) -> list[str]:
    import pypdfium2 as pdfium

    pdf = pdfium.PdfDocument(str(path))
    try:
        out: list[str] = []
        for i in range(len(pdf)):
            page = pdf[i]
            textpage = page.get_textpage()
            out.append(textpage.get_text_range())
            textpage.close()
            page.close()
        return out
    finally:
        pdf.close()


@dataclass(frozen=True)
class DocxBlock:
    kind: str  # "paragraph" | "table_cell"
    text: str
    paragraph_index: int | None = None
    table: int | None = None
    row: int | None = None
    col: int | None = None


def docx_blocks(path: Path) -> list[DocxBlock]:
    """Top-level paragraphs (python-docx ``Document.paragraphs`` indices) then table cells."""
    import docx

    document = docx.Document(str(path))
    blocks = [DocxBlock("paragraph", p.text, paragraph_index=i) for i, p in enumerate(document.paragraphs)]
    for t_idx, table in enumerate(document.tables):
        for r_idx, row in enumerate(table.rows):
            for c_idx, cell in enumerate(row.cells):
                blocks.append(DocxBlock("table_cell", cell.text, table=t_idx, row=r_idx, col=c_idx))
    return blocks


def ground_truth_path(spec: DocSpec) -> Path:
    return GROUND_TRUTH_DIR / (Path(spec.filename).stem + ".txt")


def document_text(spec: DocSpec, samples_dir: Path = SAMPLES_DIR) -> str:
    """Whole-document plain text used for fact/consistency checks."""
    path = samples_dir / spec.filename
    if spec.kind == "pdf":
        return "\n".join(pdf_pages_pypdf(path))
    if spec.kind == "scanned_pdf":
        return ground_truth_path(spec).read_text(encoding="utf-8")
    return "\n".join(b.text for b in docx_blocks(path))


@dataclass
class Location:
    """Where a verbatim sentence was found."""

    sentence_index: int
    found: bool
    source: str
    page: int | None = None
    exact_raw: bool = False
    paragraph_index: int | None = None
    table: int | None = None
    row: int | None = None
    col: int | None = None
    note: str | None = None

    def to_manifest(self) -> dict[str, Any]:
        return {k: v for k, v in asdict(self).items() if v is not None and k != "found"}


def locate_sentences(spec: DocSpec, samples_dir: Path = SAMPLES_DIR) -> list[Location]:
    """Find every verbatim sentence of ``spec`` in the extracted text."""
    path = samples_dir / spec.filename
    results: list[Location] = []
    if spec.kind in ("pdf", "scanned_pdf"):
        if spec.kind == "pdf":
            primary = pdf_pages_pypdf(path)
            secondary: list[str] | None = pdf_pages_pdfium(path)
            source = "pypdf (exact_raw) / pypdf+pypdfium2 (whitespace-collapsed)"
        else:
            primary = [ground_truth_path(spec).read_text(encoding="utf-8")]
            secondary = None
            source = "ocr_ground_truth text (text layer of the page before rasterisation)"
        for idx, sentence in enumerate(spec.verbatim_sentences):
            loc = Location(idx, False, source)
            target = collapse_ws(sentence)
            for page_no, raw in enumerate(primary, start=1):
                in_raw = sentence in raw
                if in_raw or target in collapse_ws(raw):
                    if secondary is not None and target not in collapse_ws(secondary[page_no - 1]):
                        loc.note = "found by pypdf but not by pypdfium2"
                        break
                    loc.found, loc.page, loc.exact_raw = True, page_no, in_raw
                    if not in_raw:
                        loc.note = "raw extraction has a line break where the sentence wraps"
                    break
            results.append(loc)
        return results

    blocks = docx_blocks(path)
    for idx, sentence in enumerate(spec.verbatim_sentences):
        loc = Location(idx, False, "python-docx paragraph/cell text (exact)")
        for block in blocks:
            if sentence in block.text:
                loc.found, loc.exact_raw = True, True
                loc.paragraph_index, loc.table, loc.row, loc.col = (
                    block.paragraph_index,
                    block.table,
                    block.row,
                    block.col,
                )
                break
        results.append(loc)
    return results


def pdf_page_count(path: Path) -> int:
    from pypdf import PdfReader

    return len(PdfReader(str(path)).pages)


def sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


# --------------------------------------------------------------------------------------
# Fictional-identifier rules
# --------------------------------------------------------------------------------------
def hu_tax_number_checksum_ok(tax_no: str) -> bool:
    """Hungarian adószám: the 8th digit is a check digit (weights 9,7,3,1,9,7,3)."""
    digits = [int(c) for c in tax_no.split("-")[0]]
    total = sum(d * w for d, w in zip(digits[:7], (9, 7, 3, 1, 9, 7, 3), strict=True))
    return (10 - total % 10) % 10 == digits[7]


def hu_giro_checksum_ok(account: str) -> bool:
    """Hungarian GIRO account: every block passes the 9-7-3-1 weighted mod-10 rule."""
    parts = account.split("-")
    blocks = [parts[0], "".join(parts[1:])]
    for block in blocks:
        weights = (9, 7, 3, 1) * (len(block) // 4)
        if sum(int(c) * w for c, w in zip(block, weights, strict=True)) % 10 != 0:
            return False
    return True


# --------------------------------------------------------------------------------------
# Checks
# --------------------------------------------------------------------------------------
@dataclass
class Report:
    errors: list[str] = field(default_factory=list)
    info: list[str] = field(default_factory=list)

    def check(self, condition: bool, message: str) -> bool:
        if not condition:
            self.errors.append(message)
        return condition


def _check_pdf_security(path: Path, report: Report) -> None:
    from pypdf import PdfReader

    reader = PdfReader(str(path))
    name = path.name
    report.check(not reader.is_encrypted, f"{name}: PDF is encrypted")
    root = reader.trailer["/Root"]
    for key in ("/OpenAction", "/AA", "/AcroForm", "/Names"):
        report.check(key not in root, f"{name}: catalog contains {key}")
    for i, page in enumerate(reader.pages, start=1):
        report.check("/Annots" not in page, f"{name}: page {i} has annotations/links")
        report.check("/AA" not in page, f"{name}: page {i} has additional actions")
    hits = sorted({m.group(1).decode() for m in _PDF_TOKEN_RE.finditer(path.read_bytes())})
    report.check(not hits, f"{name}: forbidden PDF tokens present: {hits}")


def _check_docx_security(path: Path, report: Report) -> None:
    name = path.name
    with zipfile.ZipFile(path) as zf:
        infos = zf.infolist()
        report.check(len(infos) < 100, f"{name}: too many ZIP entries ({len(infos)})")
        total = sum(i.file_size for i in infos)
        report.check(total < 10 * 1024 * 1024, f"{name}: uncompressed size {total} too large")
        names = [i.filename for i in infos]
        report.check(
            "[Content_Types].xml" in names and "word/document.xml" in names, f"{name}: not a WordprocessingML package"
        )
        for n in names:
            low = n.lower()
            report.check(not (n.startswith("/") or ".." in n.split("/")), f"{name}: unsafe ZIP path {n}")
            report.check("vbaproject" not in low and not low.endswith(".bin"), f"{name}: binary/macro part {n}")
            report.check("activex" not in low and "embeddings/" not in low, f"{name}: embedded object {n}")
        content_types = zf.read("[Content_Types].xml").decode("utf-8")
        report.check("macroEnabled" not in content_types, f"{name}: macro-enabled content type")
        for n in names:
            if n.endswith(".rels"):
                rels = zf.read(n).decode("utf-8")
                report.check('TargetMode="External"' not in rels, f"{name}: external relationship in {n}")
        for i in infos:
            if i.compress_size:
                ratio = i.file_size / i.compress_size
                report.check(ratio < 100, f"{name}: suspicious compression ratio {ratio:.0f} for {i.filename}")


def _check_text_quality(name: str, text: str, report: Report) -> None:
    report.check(len(collapse_ws(text)) > 500, f"{name}: too little extractable text")
    report.check("{{" not in text and "}}" not in text, f"{name}: unrendered placeholder")
    report.check("�" not in text, f"{name}: U+FFFD replacement character in text")
    report.check("(cid:" not in text, f"{name}: unmapped glyphs (cid:…) in text")
    report.check(not re.search("[õûÕÛ]", text), f"{name}: õ/û look-alikes instead of ő/ű")
    report.check(not re.search(r"\w-\n\w", text), f"{name}: word split at a line-final hyphen")
    report.check("ﬁ" not in text and "ﬂ" not in text, f"{name}: ligature glyphs in text")


def _check_scanned_pdf(path: Path, report: Report) -> None:
    from pypdf import PdfReader

    name = path.name
    reader = PdfReader(str(path))
    report.check(len(reader.pages) == 1, f"{name}: expected exactly 1 page")
    page = reader.pages[0]
    report.check((page.extract_text() or "").strip() == "", f"{name}: pypdf found a text layer")
    report.check(all(not t.strip() for t in pdf_pages_pdfium(path)), f"{name}: pdfium found a text layer")
    resources = page.get("/Resources") or {}
    resources = resources.get_object() if hasattr(resources, "get_object") else resources
    report.check("/Font" not in resources, f"{name}: page has font resources")
    xobjects = resources.get("/XObject")
    xobjects = xobjects.get_object() if xobjects is not None else {}
    images = [xobjects[k].get_object() for k in xobjects if xobjects[k].get_object().get("/Subtype") == "/Image"]
    if report.check(len(images) == 1, f"{name}: expected exactly one image, found {len(images)}"):
        width_px = int(images[0]["/Width"])
        width_in = float(page.mediabox.width) / 72
        dpi = width_px / width_in
        report.check(200 <= dpi <= 310, f"{name}: image resolution {dpi:.0f} DPI outside 200-300")
        report.info.append(f"{name}: raster {width_px}px wide = {dpi:.0f} DPI, no text layer")


def _check_identifiers(all_text: str, report: Report) -> None:
    for company in (f.VALLALKOZO, f.MEGRENDELO):
        report.check(
            not hu_tax_number_checksum_ok(company.tax_no),
            f"{company.name}: tax number {company.tax_no} passes the real checksum",
        )
        report.check(
            not hu_giro_checksum_ok(company.bank_account),
            f"{company.name}: bank account {company.bank_account} passes the GIRO checksum",
        )
        report.check(
            int(company.reg_no.split("-")[2]) >= 900000,
            f"{company.name}: registration number outside the fictional 9xxxxx range",
        )
    for email in set(re.findall(r"[\w.+-]+@[\w.-]+\w", all_text)):
        report.check(email.endswith(".example"), f"non-.example e-mail address in documents: {email}")
    for host in set(re.findall(r"www\.[\w.-]+\w", all_text)):
        report.check(host.endswith(".example"), f"non-.example web address in documents: {host}")


def _word_page_count(path: Path) -> int | None:
    """Measure rendered pages with Microsoft Word via COM (Windows only, optional)."""
    if sys.platform != "win32":
        return None
    script = (
        "$ErrorActionPreference='Stop'; $w = New-Object -ComObject Word.Application; $w.Visible = $false; "
        "$w.DisplayAlerts = 0; try { $d = $w.Documents.Open($env:VD_DOCX, $false, $true); "
        "$n = $d.ComputeStatistics(2); $d.Close(0); Write-Output $n } finally { $w.Quit() }"
    )
    try:
        proc = subprocess.run(
            ["powershell", "-NoProfile", "-NonInteractive", "-Command", script],
            capture_output=True,
            text=True,
            timeout=180,
            env={**_env(), "VD_DOCX": str(path)},
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired):
        return None
    out = proc.stdout.strip().splitlines()
    return int(out[-1]) if proc.returncode == 0 and out and out[-1].isdigit() else None


def _env() -> dict[str, str]:
    import os

    return dict(os.environ)


def _check_manifest(samples_dir: Path, report: Report) -> None:
    path = samples_dir / "manifest.json"
    if not report.check(path.exists(), "manifest.json missing"):
        return
    manifest = json.loads(path.read_text(encoding="utf-8"))
    docs = {d["filename"]: d for d in manifest.get("documents", [])}
    report.check(set(docs) == {s.filename for s in DOCUMENTS}, "manifest documents differ from spec")
    for spec in DOCUMENTS:
        entry = docs.get(spec.filename)
        if entry is None:
            continue
        file_path = samples_dir / spec.filename
        report.check(entry.get("kind") == spec.kind, f"manifest kind mismatch for {spec.filename}")
        report.check(
            entry.get("verbatim_sentences") == list(spec.verbatim_sentences),
            f"manifest verbatim_sentences differ from spec for {spec.filename}",
        )
        report.check(entry.get("sha256") == sha256_file(file_path), f"manifest sha256 stale for {spec.filename}")
        report.check(entry.get("size_bytes") == file_path.stat().st_size, f"manifest size stale for {spec.filename}")
        if spec.kind != "docx":
            report.check(
                entry.get("page_count") == pdf_page_count(file_path), f"manifest page_count stale for {spec.filename}"
            )
        n = len(entry.get("verbatim_sentences", []))
        report.check(6 <= n <= 12, f"{spec.filename}: {n} verbatim sentences (expected 6-12)")


def run_checks(samples_dir: Path = SAMPLES_DIR, *, check_manifest: bool = True, word: bool = False) -> Report:
    report = Report()
    combined_text: list[str] = []
    for spec in DOCUMENTS:
        path = samples_dir / spec.filename
        if not report.check(path.exists(), f"missing output {spec.filename}"):
            continue
        size = path.stat().st_size
        report.check(size < MAX_BYTES, f"{spec.filename}: {size} bytes exceeds 2 MB")
        if spec.kind == "pdf":
            report.check(path.read_bytes()[:5] == b"%PDF-", f"{spec.filename}: bad PDF magic")
            pages = pdf_page_count(path)
            lo, hi = spec.expected_pages
            report.check(lo <= pages <= hi, f"{spec.filename}: {pages} pages, expected {lo}-{hi}")
            text = document_text(spec, samples_dir)
            _check_text_quality(spec.filename, text, report)
            _check_pdf_security(path, report)
        elif spec.kind == "scanned_pdf":
            report.check(path.read_bytes()[:5] == b"%PDF-", f"{spec.filename}: bad PDF magic")
            _check_scanned_pdf(path, report)
            _check_pdf_security(path, report)
            gt = ground_truth_path(spec)
            if not report.check(gt.exists(), f"{spec.filename}: OCR ground truth missing ({gt.name})"):
                continue
            text = gt.read_text(encoding="utf-8")
            _check_text_quality(gt.name, text, report)
        else:
            _check_docx_security(path, report)
            try:
                text = document_text(spec, samples_dir)
            except Exception as exc:  # noqa: BLE001 - any parse failure is a verification failure
                report.errors.append(f"{spec.filename}: python-docx failed to open: {exc!r}")
                continue
            report.check("{{" not in text, f"{spec.filename}: unrendered placeholder")
            if word:
                pages = _word_page_count(path)
                lo, hi = spec.expected_pages
                if pages is None:
                    report.info.append(f"{spec.filename}: Word page count unavailable")
                else:
                    report.check(lo <= pages <= hi, f"{spec.filename}: Word renders {pages} pages, expected {lo}-{hi}")
                    report.check(
                        spec.docx_rendered_pages == pages,
                        f"{spec.filename}: spec docx_rendered_pages={spec.docx_rendered_pages}, Word={pages}",
                    )
                    report.info.append(f"{spec.filename}: Word renders {pages} pages")
        combined_text.append(text)
        normalized = collapse_ws(text)
        for needle in spec.must_contain:
            report.check(needle in normalized, f"{spec.filename}: missing canonical fact {needle!r}")
        for loc in locate_sentences(spec, samples_dir):
            report.check(
                loc.found,
                f"{spec.filename}: verbatim sentence #{loc.sentence_index} not found "
                f"({loc.note or 'no match'}): {spec.verbatim_sentences[loc.sentence_index][:70]}…",
            )
    all_text = "\n".join(combined_text)
    for ch in "áéíóöőúüű":
        report.check(ch in all_text, f"accented character {ch!r} never appears in extracted text")
    _check_identifiers(all_text, report)
    if check_manifest:
        _check_manifest(samples_dir, report)
    return report


def _print(lines: Iterable[str], prefix: str) -> None:
    for line in lines:
        print(f"{prefix} {line}")


def _run_set(name: str, samples_dir: Path, *, check_manifest: bool, word: bool) -> Report:
    """``--set in`` / ``--set ocr-smoke``: the Indian sample set (``samples/in`` and the fragmentation fixture)
    or the Devanagari OCR proof fixtures (``samples/ocr-smoke``); the checks live in ``in/verify_in.py``."""
    in_source = HERE / "in"
    if str(in_source) not in sys.path:
        sys.path.insert(0, str(in_source))
    import verify_in

    if name == "in":
        return verify_in.run_checks_in(samples_dir / "in", check_manifest=check_manifest, word=word)
    return verify_in.run_checks_ocr_smoke(samples_dir / "ocr-smoke", check_manifest=check_manifest)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--samples-dir", type=Path, default=SAMPLES_DIR)
    parser.add_argument("--no-manifest", action="store_true", help="skip manifest.json checks")
    parser.add_argument("--word", action="store_true", help="measure DOCX page counts with MS Word (Windows)")
    parser.add_argument(
        "--set",
        choices=("hu", "in", "ocr-smoke"),
        default="hu",
        help="sample set: hu (samples/, default), in (samples/in) or ocr-smoke (samples/ocr-smoke)",
    )
    args = parser.parse_args(argv)
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    if args.set != "hu":
        report = _run_set(args.set, args.samples_dir, check_manifest=not args.no_manifest, word=args.word)
    else:
        report = run_checks(args.samples_dir, check_manifest=not args.no_manifest, word=args.word)
    _print(report.info, "[info]")
    _print(report.errors, "[FAIL]")
    print(f"{'OK' if not report.errors else 'FAILED'}: {len(report.errors)} problem(s)")
    return 0 if not report.errors else 1


if __name__ == "__main__":
    raise SystemExit(main())
