"""Checks for the Indian sample set, the OCR proof fixtures and the fragmentation fixture.

Run through the verifier of the whole folder (from the repository root)::

    python samples/source/verify_samples.py --set in          # samples/in + the fragmentation fixture
    python samples/source/verify_samples.py --set ocr-smoke   # samples/ocr-smoke

Every check uses the extractor of its document (5.4): python-docx paragraph or cell text for DOCX, PDFium for the
Latin text PDF, the source strings (ground truth) for the scans. A Devanagari PDF text layer is never an oracle:
for the fragmentation fixture only the whitespace-free text is compared. This module does not import
``verdictum`` (the samples tooling is independent of the application); ``fold_search`` below mirrors
``verdictum.text.scripts.fold_search`` for the must-contain tokens.
"""

from __future__ import annotations

import hashlib
import json
import re
import sys
import unicodedata
from collections.abc import Iterable
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent  # samples/source/in
SOURCE_DIR = HERE.parent  # samples/source
SAMPLES_DIR = SOURCE_DIR.parent  # samples
REPO_ROOT = SAMPLES_DIR.parent
IN_DIR = SAMPLES_DIR / "in"
OCR_SMOKE_DIR = SAMPLES_DIR / "ocr-smoke"
GROUND_TRUTH_DIR = HERE / "ocr_ground_truth"
DEVA_FIXTURE_DIR = REPO_ROOT / "backend" / "tests" / "fixtures" / "ingestion" / "deva"
DEVA_FIXTURE_PDF = DEVA_FIXTURE_DIR / "deva_text_layer_mr.pdf"
DEVA_FIXTURE_SOURCE = DEVA_FIXTURE_DIR / "deva_text_layer_mr.source.txt"
for _path in (HERE, SOURCE_DIR):
    if str(_path) not in sys.path:
        sys.path.insert(0, str(_path))

import case_facts_in as f  # noqa: E402
import manifest_spec_in as ms  # noqa: E402
import ocr_smoke_sources as oss  # noqa: E402
import verify_samples as vs  # noqa: E402

MAX_BYTES = 2 * 1024 * 1024
MEMO_DPI_RANGE = (280, 320)
SMOKE_TARGET_CER = 0.05
MIN_FRAGMENT_EXTRA_SPACES = 10
MIN_FRAGMENT_DEVA_WORDS = 40
MIN_DOC_DEVA_LETTERS = 100  # hi/mr documents (the bilingual memo has about 170 Devanagari letters)

# A.2 mirror: Devanagari digits -> ASCII, danda/double danda -> space, chandrabindu -> anusvara, the three
# NFC-composed nukta letters -> base letters, nukta deleted.
_FOLD = str.maketrans(
    {
        **{chr(0x0966 + i): str(i) for i in range(10)},
        "।": " ",
        "॥": " ",
        "ँ": "ं",
        "ऩ": "न",
        "ऱ": "र",
        "ऴ": "ळ",
        "़": None,
    }
)
_DEVA_LETTER_RE = re.compile(r"[ऄ-हऽॐक़-ॡॲ-ॿ]")
_DEVA_WORD_RE = re.compile(r"[ऀ-ॣ०-ॿ]+")
_PAN_RE = re.compile(r"(?<![A-Z0-9])([A-Z]{5}\d{4}[A-Z])(?![A-Z0-9])")
_GSTIN_RE = re.compile(r"(?<![A-Z0-9])(\d{2}[A-Z]{5}\d{4}[A-Z][1-9A-Z]Z[0-9A-Z])(?![A-Z0-9])")
_IFSC_RE = re.compile(r"(?<![A-Z0-9])([A-Z]{4}0[A-Z0-9]{6})(?![A-Z0-9])")
_ACCOUNT_RE = re.compile(r"(?:A/c No\.|account No\.|Account No\.)\s*:?\s*(\d{6,})(\s*\(fictional\))?")
_TWELVE_DIGITS_RE = re.compile(r"(?<!\d)(?:\d{12,}|\d{4}[ -]\d{4}[ -]\d{4})(?!\d)")
_MOBILE_RE = re.compile(r"(?<![\d/.])(?:\+91[ -]?)?[6-9]\d{9}(?![\d/])")
_LANDLINE_RE = re.compile(r"(?<!\d)0\d{2,4}[ -]\d{6,8}(?!\d)")
_PIN_RE = re.compile(r"(?:Pune|पुणे)\s*[–-]\s*(\d{6})")
_GSTIN_CHARS = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ"
_PAN_HOLDER_TYPES = frozenset("ABCEFGHJLPT")


# --------------------------------------------------------------------------------------
# Text helpers
# --------------------------------------------------------------------------------------
def nfc(text: str) -> str:
    return unicodedata.normalize("NFC", text)


def strip_ws(text: str) -> str:
    return re.sub(r"\s+", "", text)


def fold_digits(text: str) -> str:
    """Every Unicode decimal digit -> ASCII (``००४५१२`` -> ``004512``)."""
    return "".join(str(unicodedata.decimal(ch)) if unicodedata.category(ch) == "Nd" else ch for ch in text)


def fold_search(text: str) -> str:
    """Search folding as in ``verdictum.text.scripts.fold_search`` (A.2), applied after NFC."""
    return nfc(text).translate(_FOLD)


def devanagari_letters(text: str) -> int:
    return len(_DEVA_LETTER_RE.findall(text))


def letters(text: str) -> int:
    return sum(1 for ch in text if unicodedata.category(ch).startswith("L"))


def devanagari_share(text: str) -> float:
    total = letters(text)
    return devanagari_letters(text) / total if total else 0.0


def devanagari_words(text: str) -> list[str]:
    return [w for w in _DEVA_WORD_RE.findall(text) if _DEVA_LETTER_RE.search(w)]


def single_cluster_share(text: str) -> float | None:
    """Rough fragmentation indicator for reports: share of Devanagari tokens that are one base letter plus marks.

    Informational only; the real metric is ``verdictum.text.scripts.deva_fragmentation`` (WP1b tests it).
    """
    tokens = devanagari_words(text)
    if len(tokens) < 20:
        return None
    single = sum(1 for t in tokens if len(_DEVA_LETTER_RE.findall(t)) == 1 and "्" not in t)
    return single / len(tokens)


def sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def read_text_lf(path: Path) -> str:
    """Text with LF line ends (git may check text files out with CRLF on some machines)."""
    return path.read_text(encoding="utf-8").replace("\r\n", "\n")


# --------------------------------------------------------------------------------------
# Identifiers
# --------------------------------------------------------------------------------------
def gstin_check_char(first14: str) -> str:
    """The real GSTIN check character (mod-36 Luhn variant) of the first 14 characters."""
    total = 0
    for index, ch in enumerate(first14):
        product = _GSTIN_CHARS.index(ch) * (2 if index % 2 else 1)
        total += product // 36 + product % 36
    return _GSTIN_CHARS[(36 - total % 36) % 36]


def gstin_check_ok(gstin: str) -> bool:
    return len(gstin) == 15 and gstin_check_char(gstin[:14]) == gstin[14]


def pan_holder_type_ok(pan: str) -> bool:
    """A real PAN's 4th character is a holder type (P person, C company, F firm, ...)."""
    return pan[3] in _PAN_HOLDER_TYPES


def check_identifiers(all_text: str, report: vs.Report) -> None:
    """IN identifier rules (5.4); the fictional identifiers must fail every real-world check."""
    text = fold_digits(nfc(all_text))
    for gstin in set(_GSTIN_RE.findall(text)):
        report.check(not gstin_check_ok(gstin), f"GSTIN-like value {gstin} passes the real check character")
        report.check(not pan_holder_type_ok(gstin[2:12]), f"GSTIN-like value {gstin} embeds a valid PAN type")
    for pan in set(_PAN_RE.findall(text)):
        report.check(pan[3] == "X", f"PAN-like value {pan} does not have the invalid 4th character X")
    for ifsc in set(_IFSC_RE.findall(text)):
        report.check(ifsc.startswith("FICT"), f"IFSC-like code {ifsc} does not start with FICT")
    for number, suffix in _ACCOUNT_RE.findall(text):
        report.check(bool(suffix), f"account number {number} is not suffixed '(fictional)'")
    for run in set(_TWELVE_DIGITS_RE.findall(text)):
        report.errors.append(f"12-digit number (Aadhaar-like) in documents: {run}")
    for phone in set(_MOBILE_RE.findall(text)) | set(_LANDLINE_RE.findall(text)):
        report.errors.append(f"phone-number-like value in documents: {phone}")
    for pin in set(_PIN_RE.findall(text)):
        report.check(pin == f.PIN_CODE, f"PIN code {pin} is not the fictional {f.PIN_CODE}")
    for email in set(re.findall(r"[\w.+-]+@[\w.-]+\w", text)):
        report.check(email.endswith(".example"), f"non-.example e-mail address in documents: {email}")
    for host in set(re.findall(r"www\.[\w.-]+\w", text)):
        report.check(host.endswith(".example"), f"non-.example web address in documents: {host}")


# --------------------------------------------------------------------------------------
# Extraction (per-spec extractor)
# --------------------------------------------------------------------------------------
def memo_ground_truth_path() -> Path:
    return GROUND_TRUTH_DIR / "03_cheque_return_memo_scanned.txt"


def memo_ground_truth_text() -> str:
    return "\n".join(f.MEMO_LINES) + "\n"


def docx_header_footer_texts(path: Path) -> list[str]:
    import docx

    document = docx.Document(str(path))
    out: list[str] = []
    for section in document.sections:
        for part in (section.header, section.footer):
            out.extend(p.text for p in part.paragraphs)
    return out


def extract_units(spec: ms.DocSpecIn, in_dir: Path = IN_DIR) -> list[str]:
    """Text units of a document with its extractor: PDF pages, DOCX blocks or ground-truth lines."""
    path = in_dir / spec.filename
    if spec.extractor == "pdfium":
        return vs.pdf_pages_pdfium(path)
    if spec.extractor == "docx":
        return [block.text for block in vs.docx_blocks(path)]
    return read_text_lf(memo_ground_truth_path()).splitlines()


def document_text(spec: ms.DocSpecIn, in_dir: Path = IN_DIR) -> str:
    return "\n".join(extract_units(spec, in_dir))


def locate_sentences(spec: ms.DocSpecIn, in_dir: Path = IN_DIR) -> list[vs.Location]:
    """Find every verbatim sentence of ``spec`` with its extractor."""
    path = in_dir / spec.filename
    results: list[vs.Location] = []
    if spec.extractor == "pdfium":
        pages = vs.pdf_pages_pdfium(path)
        for idx, sentence in enumerate(spec.verbatim_sentences):
            loc = vs.Location(idx, False, "pypdfium2 page text (whitespace-collapsed)")
            target = vs.collapse_ws(sentence)
            for page_no, raw in enumerate(pages, start=1):
                normalized = raw.replace("\r\n", "\n")
                if sentence in normalized or target in vs.collapse_ws(normalized):
                    loc.found, loc.page, loc.exact_raw = True, page_no, sentence in normalized
                    if not loc.exact_raw:
                        loc.note = "raw extraction has a line break where the sentence wraps"
                    break
            results.append(loc)
        return results
    if spec.extractor == "ground_truth":
        lines = read_text_lf(memo_ground_truth_path()).splitlines()
        for idx, sentence in enumerate(spec.verbatim_sentences):
            loc = vs.Location(idx, False, "ocr ground truth (the NFC source lines that were rendered)")
            for line_no, line in enumerate(lines, start=1):
                if sentence in line:
                    loc.found, loc.exact_raw, loc.page = True, True, 1
                    loc.note = f"line {line_no}"
                    break
            results.append(loc)
        return results
    blocks = vs.docx_blocks(path)
    for idx, sentence in enumerate(spec.verbatim_sentences):
        loc = vs.Location(idx, False, "python-docx paragraph/cell text (exact)")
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


def embedded_fonts(path: Path) -> list[str]:
    """Base names of the fonts embedded in a PDF (subset prefix removed)."""
    from pypdf import PdfReader

    names: set[str] = set()
    for page in PdfReader(str(path)).pages:
        resources = page.get("/Resources")
        resources = resources.get_object() if resources is not None else {}
        fonts = resources.get("/Font")
        fonts = fonts.get_object() if fonts is not None else {}
        for key in fonts:
            base = str(fonts[key].get_object().get("/BaseFont", ""))
            names.add(base.lstrip("/").split("+", 1)[-1])
    return sorted(names)


# --------------------------------------------------------------------------------------
# Checks
# --------------------------------------------------------------------------------------
def check_image_only_pdf(path: Path, report: vs.Report, dpi_range: tuple[int, int]) -> None:
    """Exactly one page, no text layer (pypdf and PDFium), no fonts, one raster image within ``dpi_range``."""
    from pypdf import PdfReader

    name = path.name
    report.check(path.read_bytes()[:5] == b"%PDF-", f"{name}: bad PDF magic")
    reader = PdfReader(str(path))
    report.check(len(reader.pages) == 1, f"{name}: expected exactly 1 page")
    page = reader.pages[0]
    report.check((page.extract_text() or "").strip() == "", f"{name}: pypdf found a text layer")
    report.check(all(not t.strip() for t in vs.pdf_pages_pdfium(path)), f"{name}: pdfium found a text layer")
    resources = page.get("/Resources") or {}
    resources = resources.get_object() if hasattr(resources, "get_object") else resources
    report.check("/Font" not in resources, f"{name}: page has font resources")
    xobjects = resources.get("/XObject")
    xobjects = xobjects.get_object() if xobjects is not None else {}
    images = [xobjects[k].get_object() for k in xobjects if xobjects[k].get_object().get("/Subtype") == "/Image"]
    if report.check(len(images) == 1, f"{name}: expected exactly one image, found {len(images)}"):
        width_px = int(images[0]["/Width"])
        dpi = width_px / (float(page.mediabox.width) / 72)
        lo, hi = dpi_range
        report.check(lo <= dpi <= hi, f"{name}: image resolution {dpi:.0f} DPI outside {lo}-{hi}")
        report.info.append(f"{name}: raster {width_px}px wide = {dpi:.0f} DPI, no text layer")
    vs._check_pdf_security(path, report)


def _check_text_quality(name: str, text: str, report: vs.Report, *, nfc_required: bool) -> None:
    report.check(len(vs.collapse_ws(text)) > 300, f"{name}: too little extractable text")
    report.check("{{" not in text and "}}" not in text, f"{name}: unrendered placeholder")
    report.check("�" not in text, f"{name}: U+FFFD replacement character in text")
    report.check("\x00" not in text, f"{name}: NUL character in text")
    report.check("(cid:" not in text, f"{name}: unmapped glyphs (cid:…) in text")
    report.check("ﬁ" not in text and "ﬂ" not in text, f"{name}: ligature glyphs in text")
    if nfc_required:
        report.check(unicodedata.is_normalized("NFC", text), f"{name}: text is not NFC")


def _check_sentence_ends(name: str, text: str, language: str, report: vs.Report) -> None:
    """Marathi text ends sentences with the full stop and has no danda; Hindi text uses the danda."""
    if language == "mr":
        report.check(not any(ch in text for ch in f.DANDAS), f"{name}: Marathi text contains a danda (use '.')")
    elif language == "hi":
        report.check("।" in text, f"{name}: Hindi text without a danda sentence end")


def check_fragmentation_fixture(report: vs.Report) -> None:
    """The Chrome-printed Marathi text-layer PDF: only spacing differs from the source, and the defect is there."""
    pdf, source = DEVA_FIXTURE_PDF, DEVA_FIXTURE_SOURCE
    if not report.check(pdf.exists() and source.exists(), "fragmentation fixture missing (deva_text_layer_mr.*)"):
        return
    expected = "\n".join(f.FRAGMENTATION_PARAGRAPHS_MR) + "\n"
    source_text = read_text_lf(source)
    report.check(unicodedata.is_normalized("NFC", source_text), f"{source.name}: not NFC")
    report.check(source_text == expected, f"{source.name}: differs from case_facts_in.FRAGMENTATION_PARAGRAPHS_MR")
    report.check(f.FICTION_NOTICE["mr"] in source_text, f"{source.name}: fictional notice missing")
    _check_sentence_ends(source.name, source_text, "mr", report)
    words = devanagari_words(source_text)
    report.check(
        len(words) >= MIN_FRAGMENT_DEVA_WORDS,
        f"{source.name}: {len(words)} Devanagari words (need >= {MIN_FRAGMENT_DEVA_WORDS})",
    )
    pages = vs.pdf_pages_pdfium(pdf)
    report.check(len(pages) == 1, f"{pdf.name}: expected exactly 1 page, got {len(pages)}")
    layer = nfc("".join(pages))
    report.check(
        strip_ws(layer) == strip_ws(nfc(source_text)),
        f"{pdf.name}: whitespace-free PDFium text differs from the source (more than a spacing defect)",
    )
    extra = layer.count(" ") - source_text.count(" ")
    report.check(
        extra >= MIN_FRAGMENT_EXTRA_SPACES,
        f"{pdf.name}: only {extra} extra spaces in the PDFium text; the fragmentation defect is not present",
    )
    vs._check_pdf_security(pdf, report)
    shares = [single_cluster_share(t) for t in (layer, source_text)]
    pdf_share, source_share = (None if s is None else round(s, 3) for s in shares)
    report.info.append(
        f"{pdf.name}: {extra} extra spaces; single-cluster token share {pdf_share} (source {source_share}); "
        f"fonts {embedded_fonts(pdf)}"
    )
    fragmentation = _verdictum_deva_fragmentation()
    if fragmentation is not None:
        report.info.append(
            f"{pdf.name}: deva_fragmentation(PDFium text) = {fragmentation(layer)}, "
            f"deva_fragmentation(source) = {fragmentation(source_text)}"
        )


def _verdictum_deva_fragmentation() -> Any:
    """``verdictum.text.scripts.deva_fragmentation`` when the backend is importable (report only)."""
    backend = REPO_ROOT / "backend"
    if str(backend) not in sys.path:
        sys.path.append(str(backend))
    try:
        from verdictum.text.scripts import deva_fragmentation
    except Exception:  # optional and informational: any import problem just skips the number
        return None
    return deva_fragmentation


def _check_notice(spec: ms.DocSpecIn, path: Path, units: list[str], report: vs.Report) -> None:
    if spec.kind == "pdf":
        for page_no, page in enumerate(units, start=1):
            for lang in spec.notice_languages:
                report.check(
                    f.FICTION_NOTICE[lang] in vs.collapse_ws(page),
                    f"{spec.filename}: page {page_no} lacks the fictional notice ({lang})",
                )
        return
    if spec.kind == "docx":
        header_footer = "\n".join(docx_header_footer_texts(path))
        body = "\n".join(units)
        for lang in spec.notice_languages:
            report.check(f.FICTION_NOTICE[lang] in header_footer, f"{spec.filename}: footer lacks the notice ({lang})")
            report.check(f.FICTION_NOTICE[lang] in body, f"{spec.filename}: body lacks the notice ({lang})")
        return
    for lang in spec.notice_languages:
        report.check(f.FICTION_NOTICE[lang] in "\n".join(units), f"{spec.filename}: ground truth lacks notice ({lang})")


def _check_manifest_in(in_dir: Path, report: vs.Report) -> None:
    path = in_dir / "manifest.json"
    if not report.check(path.exists(), "samples/in/manifest.json missing"):
        return
    manifest = json.loads(path.read_text(encoding="utf-8"))
    report.check(manifest.get("schema_version") == 1, "samples/in/manifest.json: schema_version must be 1")
    case = manifest.get("case", {})
    report.check(case.get("legal_profile") == "in", "manifest case.legal_profile must be 'in'")
    report.check(case.get("content_language") == "en", "manifest case.content_language must be 'en'")
    report.check(case.get("title") == f.CASE_TITLE, "manifest case.title differs from case_facts_in")
    report.check(case.get("description") == f.CASE_DESCRIPTION, "manifest case.description differs")
    report.check(set(manifest.get("notice", {})) == {"en", "hi", "mr"}, "manifest notice needs en, hi and mr")
    report.check(manifest.get("upload_order") == list(ms.UPLOAD_ORDER), "manifest upload_order differs from spec")
    docs = {d["filename"]: d for d in manifest.get("documents", [])}
    report.check(set(docs) == set(ms.UPLOAD_ORDER), "manifest documents differ from spec")
    for spec in ms.DOCUMENTS:
        entry = docs.get(spec.filename)
        if entry is None:
            continue
        file_path = in_dir / spec.filename
        report.check(entry.get("kind") == spec.kind, f"manifest kind mismatch for {spec.filename}")
        report.check(
            entry.get("content_language") == spec.content_language, f"manifest content_language for {spec.filename}"
        )
        report.check(
            entry.get("verbatim_sentences") == list(spec.verbatim_sentences),
            f"manifest verbatim_sentences differ from spec for {spec.filename}",
        )
        report.check(entry.get("sha256") == sha256_file(file_path), f"manifest sha256 stale for {spec.filename}")
        report.check(entry.get("size_bytes") == file_path.stat().st_size, f"manifest size stale for {spec.filename}")
        if spec.kind != "docx":
            report.check(
                entry.get("page_count") == vs.pdf_page_count(file_path),
                f"manifest page_count stale for {spec.filename}",
            )
        n = len(entry.get("verbatim_sentences", []))
        report.check(6 <= n <= 12, f"{spec.filename}: {n} verbatim sentences (expected 6-12)")


def run_checks_in(in_dir: Path = IN_DIR, *, check_manifest: bool = True, word: bool = False) -> vs.Report:
    """All checks of ``samples/in`` plus the fragmentation fixture."""
    report = vs.Report()
    combined: list[str] = []
    for spec in ms.DOCUMENTS:
        path = in_dir / spec.filename
        if not report.check(path.exists(), f"missing output {spec.filename}"):
            continue
        size = path.stat().st_size
        report.check(size < MAX_BYTES, f"{spec.filename}: {size} bytes exceeds 2 MB")
        if spec.kind == "pdf":
            report.check(path.read_bytes()[:5] == b"%PDF-", f"{spec.filename}: bad PDF magic")
            lo, hi = spec.expected_pages
            pages = vs.pdf_page_count(path)
            report.check(lo <= pages <= hi, f"{spec.filename}: {pages} pages, expected {lo}-{hi}")
            vs._check_pdf_security(path, report)
            report.info.append(f"{spec.filename}: {pages} pages, fonts {embedded_fonts(path)}")
        elif spec.kind == "scanned_pdf":
            check_image_only_pdf(path, report, MEMO_DPI_RANGE)
            gt = memo_ground_truth_path()
            if not report.check(gt.exists(), f"{spec.filename}: OCR ground truth missing ({gt.name})"):
                continue
            report.check(read_text_lf(gt) == memo_ground_truth_text(), f"{gt.name}: differs from MEMO_LINES")
        else:
            vs._check_docx_security(path, report)
            if word:
                pages_word = vs._word_page_count(path)
                if pages_word is None:
                    report.info.append(f"{spec.filename}: Word page count unavailable")
                else:
                    report.check(
                        spec.docx_rendered_pages in (None, pages_word),
                        f"{spec.filename}: spec docx_rendered_pages={spec.docx_rendered_pages}, Word={pages_word}",
                    )
                    report.info.append(f"{spec.filename}: Word renders {pages_word} pages")
        try:
            units = extract_units(spec, in_dir)
        except Exception as exc:  # any parse failure is a verification failure
            report.errors.append(f"{spec.filename}: extraction failed: {exc!r}")
            continue
        text = "\n".join(units)
        _check_text_quality(spec.filename, text, report, nfc_required=spec.extractor != "pdfium")
        if spec.content_language in ("hi", "mr"):
            report.check(devanagari_letters(text) >= MIN_DOC_DEVA_LETTERS, f"{spec.filename}: Devanagari text missing")
        _check_sentence_ends(spec.filename, text, spec.content_language, report)
        _check_notice(spec, path, units, report)
        normalized = vs.collapse_ws(text)
        for needle in spec.must_contain:
            report.check(needle in normalized, f"{spec.filename}: missing canonical fact {needle!r}")
        for loc in locate_sentences(spec, in_dir):
            report.check(
                loc.found,
                f"{spec.filename}: verbatim sentence #{loc.sentence_index} not found "
                f"({loc.note or 'no match'}): {spec.verbatim_sentences[loc.sentence_index][:70]}…",
            )
        combined.append(text)
        if spec.kind == "docx":
            combined.extend(docx_header_footer_texts(path))
    check_identifiers("\n".join(combined), report)
    check_fragmentation_fixture(report)
    if check_manifest:
        _check_manifest_in(in_dir, report)
    return report


def _check_smoke_manifest(smoke_dir: Path, report: vs.Report) -> dict[str, dict[str, Any]]:
    path = smoke_dir / "manifest.json"
    if not report.check(path.exists(), "samples/ocr-smoke/manifest.json missing"):
        return {}
    manifest = json.loads(path.read_text(encoding="utf-8"))
    report.check(manifest.get("schema_version") == 1, "ocr-smoke manifest: schema_version must be 1")
    report.check(set(manifest) == {"schema_version", "fixtures"}, "ocr-smoke manifest: unexpected top-level keys")
    entries = {e.get("file"): e for e in manifest.get("fixtures", [])}
    report.check(list(entries) == [fx.pdf for fx in oss.FIXTURES], "ocr-smoke manifest: fixture list differs")
    keys = {
        "file",
        "content_language",
        "ground_truth",
        "target_cer",
        "max_cer",
        "must_contain",
        "enforce_must_contain",
        "sha256",
        "size_bytes",
    }
    for fx in oss.FIXTURES:
        entry = entries.get(fx.pdf)
        if entry is None:
            continue
        report.check(set(entry) == keys, f"ocr-smoke manifest {fx.pdf}: keys {sorted(entry)}")
        report.check(entry.get("content_language") == fx.content_language, f"{fx.pdf}: content_language")
        report.check(entry.get("ground_truth") == fx.ground_truth, f"{fx.pdf}: ground_truth file name")
        report.check(entry.get("target_cer") == fx.target_cer, f"{fx.pdf}: target_cer")
        report.check(entry.get("must_contain") == list(fx.must_contain), f"{fx.pdf}: must_contain")
        report.check(isinstance(entry.get("enforce_must_contain"), bool), f"{fx.pdf}: enforce_must_contain")
        max_cer = entry.get("max_cer")
        if fx.target_cer is None:
            report.check(max_cer is None, f"{fx.pdf}: the degraded page keeps max_cer null")
        else:
            report.check(
                max_cer is None or (isinstance(max_cer, int | float) and 0 < max_cer <= SMOKE_TARGET_CER),
                f"{fx.pdf}: max_cer must be null (phase 1) or in (0, {SMOKE_TARGET_CER}] (phase 2)",
            )
        pdf = smoke_dir / fx.pdf
        if pdf.exists():
            report.check(entry.get("sha256") == sha256_file(pdf), f"ocr-smoke manifest sha256 stale for {fx.pdf}")
            report.check(entry.get("size_bytes") == pdf.stat().st_size, f"ocr-smoke manifest size stale for {fx.pdf}")
    return entries


def run_checks_ocr_smoke(smoke_dir: Path = OCR_SMOKE_DIR, *, check_manifest: bool = True) -> vs.Report:
    """All checks of ``samples/ocr-smoke``."""
    report = vs.Report()
    expected_files = {name for fx in oss.FIXTURES for name in (fx.pdf, fx.ground_truth)} | {
        "manifest.json",
        "README.md",
    }
    present = {p.name for p in smoke_dir.iterdir() if p.is_file()} if smoke_dir.is_dir() else set()
    report.check(present == expected_files, f"ocr-smoke files differ: {sorted(present ^ expected_files)}")
    for fx in oss.FIXTURES:
        pdf, gt = smoke_dir / fx.pdf, smoke_dir / fx.ground_truth
        if not report.check(pdf.exists() and gt.exists(), f"missing {fx.pdf} or {fx.ground_truth}"):
            continue
        report.check(pdf.stat().st_size < MAX_BYTES, f"{fx.pdf}: exceeds 2 MB")
        check_image_only_pdf(pdf, report, fx.dpi_range)
        text = read_text_lf(gt)
        report.check(unicodedata.is_normalized("NFC", text), f"{fx.ground_truth}: not NFC")
        report.check(text == fx.ground_truth_text(), f"{fx.ground_truth}: differs from the fixture's source strings")
        lines = text.splitlines()
        report.check(bool(lines) and lines[-1] == f.FICTION_NOTICE[fx.content_language], f"{fx.ground_truth}: notice")
        report.check(letters(text) >= 200, f"{fx.ground_truth}: fewer than 200 letters")
        report.check(devanagari_share(text) >= 0.6, f"{fx.ground_truth}: Devanagari share below 0.6")
        _check_sentence_ends(fx.ground_truth, text, fx.content_language, report)
        folded = fold_search(text)
        for token in fx.must_contain:
            report.check(token in folded, f"{fx.ground_truth}: must_contain token {token!r} not in the ground truth")
        report.check("�" not in text and "\x00" not in text, f"{fx.ground_truth}: bad characters")
    check_identifiers(
        "\n".join(
            read_text_lf(smoke_dir / fx.ground_truth) for fx in oss.FIXTURES if (smoke_dir / fx.ground_truth).exists()
        ),
        report,
    )
    if check_manifest:
        _check_smoke_manifest(smoke_dir, report)
    return report


def print_report(report: vs.Report, lines: Iterable[str] = ()) -> None:
    for line in (*lines, *report.info):
        print(f"[info] {line}")
    for line in report.errors:
        print(f"[FAIL] {line}")
