"""Regenerate the Indian sample set, the Devanagari OCR proof fixtures and the fragmentation fixture.

Usage (from the repository root, same venv as ``build_samples.py``; see samples/in/README.md)::

    python samples/source/in/build_in.py --chrome "C:\\Program Files\\Google\\Chrome\\Application\\chrome.exe" \\
        --devanagari-font-dir <folder with NotoSerifDevanagari-Regular.ttf and -Bold.ttf>
    python samples/source/verify_samples.py --set in
    python samples/source/verify_samples.py --set ocr-smoke

Outputs
-------
* ``samples/in/``: 01 EN text PDF, 02 HI DOCX, 03 scanned MR/EN memo, 04 MR DOCX, 05 EN DOCX, ``manifest.json``
* ``samples/source/in/ocr_ground_truth/03_cheque_return_memo_scanned.txt`` (the memo's source lines)
* ``samples/ocr-smoke/``: ``hi_clean.pdf``, ``mr_clean.pdf``, ``mr_degraded.pdf``, ``mr_inkspread.pdf``, their
  ``.gt.txt`` and ``manifest.json`` (phase 1 for a new or changed page; an unchanged page keeps its thresholds)
* ``backend/tests/fixtures/ingestion/deva/deva_text_layer_mr.pdf`` and ``.source.txt``

Pipeline (the HU tool chain of ``build_samples.py``, 5.4): template + ``case_facts_in`` placeholders -> HTML ->
headless Chrome (HarfBuzz shaping of Devanagari) -> PDF -> fixed metadata; scans are rasterised with PDFium and
degraded with ``simulate_scan`` (seeded, reproducible). Ground truth is always written from the NFC source
strings, never from a PDF text layer. Before a page is rasterised, its text layer is checked: the
whitespace-free PDFium text must equal the whitespace-free source and every source line must be one rendered
line. Generation is a manual Windows step; CI only verifies the committed bytes.

Devanagari is set in Noto Serif Devanagari (SIL OFL 1.1) only. The two font files are read from
``--devanagari-font-dir``, checked against the SHA-256 values below and embedded in the HTML as ``data:`` URLs
(``font-src data:``), so no font is installed system-wide and no proprietary Devanagari font is embedded.
"""

from __future__ import annotations

import argparse
import base64
import difflib
import hashlib
import json
import shutil
import sys
import tempfile
import unicodedata
from datetime import UTC, datetime, time
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
SOURCE_DIR = HERE.parent
for _path in (HERE, SOURCE_DIR):
    if str(_path) not in sys.path:
        sys.path.insert(0, str(_path))

import build_samples as bs  # noqa: E402
import case_facts_in as f  # noqa: E402
import docx_documents_in as ddi  # noqa: E402
import manifest_spec_in as ms  # noqa: E402
import ocr_smoke_sources as oss  # noqa: E402
import verify_in as vi  # noqa: E402
import verify_samples as vs  # noqa: E402

TEMPLATES = HERE / "templates"
BASE_CSS = "base_in.css"
MEMO_SCAN = oss.ScanParams(dpi=300, rotation_deg=0.3, blur=0.3, noise_seed=20260814, noise_level=0.5, jpeg_quality=80)
SCAN_SUBJECT = "Simulated scan (image-only PDF, no text layer)."
MIME = bs.MIME

# The Devanagari font (design Q14): the static TTFs of the official release, pinned by SHA-256. The source
# and the hashes are also recorded in samples/in/README.md.
DEVANAGARI_FONT_FAMILY = "Noto Serif Devanagari"
DEVANAGARI_FONT_SOURCE = (
    "https://github.com/notofonts/devanagari/releases/download/NotoSerifDevanagari-v2.006/"
    "NotoSerifDevanagari-v2.006.zip"
)
DEVANAGARI_FONT_FILES: dict[str, tuple[int, str]] = {  # file in the zip's full/ttf/ -> (font-weight, SHA-256)
    "NotoSerifDevanagari-Regular.ttf": (400, "e3aafe3baf7d8601b2c895fd10ee74ad6b108dad0f7617c3211f6fc7d7d2aada"),
    "NotoSerifDevanagari-Bold.ttf": (700, "4e0bcf1dced06476ca166344e6e6b56288ff47e89b7d03326578d559e7437387"),
}
FONT_FACE_PLACEHOLDER = "/* @@DEVANAGARI_FONT_FACE@@ */"
PROPRIETARY_FONT_MARKERS = ("Nirmala", "Mangal", "Aparajita", "Kokila", "Utsaah")


# --------------------------------------------------------------------------------------
# Rendering helpers
# --------------------------------------------------------------------------------------
def devanagari_font_face(font_dir: Path) -> str:
    """``@font-face`` rules for Noto Serif Devanagari with the pinned font files inlined as ``data:`` URLs."""
    rules: list[str] = []
    for name, (weight, expected) in DEVANAGARI_FONT_FILES.items():
        path = font_dir / name
        if not path.is_file():
            raise SystemExit(f"{name} not found in {font_dir} (download: {DEVANAGARI_FONT_SOURCE})")
        data = path.read_bytes()
        if hashlib.sha256(data).hexdigest() != expected:
            raise SystemExit(f"{name}: SHA-256 differs from the pinned release file ({DEVANAGARI_FONT_SOURCE})")
        rules.append(
            f'@font-face {{ font-family: "{DEVANAGARI_FONT_FAMILY}"; font-style: normal; font-weight: {weight}; '
            f'src: url(data:font/ttf;base64,{base64.b64encode(data).decode("ascii")}) format("truetype"); }}'
        )
    return "\n".join(rules)


def render(template: str, font_face: str, values: dict[str, str] | None = None) -> str:
    html = bs.render_template(
        template,
        templates_dir=TEMPLATES,
        values=f.placeholders() if values is None else values,
        base_css=BASE_CSS,
        nowrap=bs.NOWRAP_IN_RE,
    )
    return html.replace(FONT_FACE_PLACEHOLDER, font_face)


def print_pdf(
    chrome: str, template: str, out: Path, tmp: Path, font_face: str, values: dict[str, str] | None = None
) -> None:
    html_path = tmp / (out.stem + ".html")
    html_path.write_text(render(template, font_face, values), encoding="utf-8")
    bs.chrome_print_pdf(chrome, html_path, out, tmp / "chrome-profile")


def check_fonts(name: str, fonts: list[str], *, devanagari: bool) -> None:
    """No proprietary Devanagari font is embedded; Devanagari pages embed Noto Serif Devanagari."""
    bad = [font for font in fonts if any(marker in font for marker in PROPRIETARY_FONT_MARKERS)]
    if bad:
        raise SystemExit(f"{name}: proprietary font embedded: {bad}")
    if devanagari and not any(font.startswith("NotoSerifDevanagari") for font in fonts):
        raise SystemExit(f"{name}: Noto Serif Devanagari is not embedded (fonts: {fonts})")


def repeated_syllables(layer: str, source: str) -> int | None:
    """How many PDFium syllable repeats separate ``layer`` from ``source`` (both whitespace-free).

    PDFium sometimes returns a Chrome-printed Devanagari syllable twice ("अपुरा" as "अपुरापुरा"; with Noto
    Serif Devanagari only in bold text). Such a repeat is an extraction artefact, not a rendering error: the
    page shows the source. An insertion counts as a repeat when it occurs in the source within 12 code points
    of its position. ``None`` when anything else differs (a missing, changed or new character).
    """
    repeats = 0
    for op, i1, _i2, j1, j2 in difflib.SequenceMatcher(None, source, layer, autojunk=False).get_opcodes():
        if op == "equal":
            continue
        if op != "insert" or layer[j1:j2] not in source[max(0, i1 - 12) : i1 + 12]:
            return None
        repeats += 1
    return repeats


def check_text_layer(pdf: Path, lines: tuple[str, ...]) -> None:
    """The rendered page shows exactly ``lines``: same characters (ignoring whitespace and PDFium's syllable
    repeats, :func:`repeated_syllables`), one line each."""
    pages = vs.pdf_pages_pdfium(pdf)
    if len(pages) != 1:
        raise SystemExit(f"{pdf.name}: must render to exactly one page, got {len(pages)}")
    layer = unicodedata.normalize("NFC", pages[0])
    repeats = repeated_syllables(vi.strip_ws(layer), vi.strip_ws("".join(lines)))
    if repeats is None:
        raise SystemExit(f"{pdf.name}: rendered text differs from the source strings (beyond whitespace)")
    if repeats:
        print(f"{pdf.name}: text layer matches the source; {repeats} PDFium syllable repeat(s) ignored")
    rendered_lines = [line for line in layer.replace("\r\n", "\n").split("\n") if line.strip()]
    if len(rendered_lines) != len(lines):
        raise SystemExit(f"{pdf.name}: {len(rendered_lines)} rendered lines for {len(lines)} source lines (wrapping?)")


def scan(
    text_pdf: Path, out: Path, params: oss.ScanParams, *, title: str, author: str, created: datetime, lang: str
) -> None:
    bs.simulate_scan(
        text_pdf,
        out,
        title=title,
        author=author,
        created=created,
        dpi=params.dpi,
        rotation_deg=params.rotation_deg,
        blur=params.blur,
        noise_seed=params.noise_seed,
        noise_level=params.noise_level,
        jpeg_quality=params.jpeg_quality,
        subject=f"{f.FICTION_NOTICE[lang]}. {SCAN_SUBJECT}",
        ink_spread=params.ink_spread,
    )


def write_text(path: Path, text: str) -> None:
    if not unicodedata.is_normalized("NFC", text):
        raise SystemExit(f"{path.name}: text is not NFC")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8", newline="\n")


def write_json(path: Path, data: Any) -> None:
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n")


def _at(day: Any, hh: int, mm: int) -> datetime:
    return datetime.combine(day, time(hh, mm), tzinfo=UTC)


# --------------------------------------------------------------------------------------
# Builders
# --------------------------------------------------------------------------------------
def build_notice(chrome: str, in_dir: Path, tmp: Path, font_face: str) -> None:
    out = in_dir / "01_legal_notice_s138_en.pdf"
    print_pdf(chrome, "01_legal_notice_s138_en.html", out, tmp, font_face)
    bs.finalize_pdf_metadata(
        out,
        title=f"Legal notice under Section 138(b) NI Act – Cheque No. {f.CHEQUE_NO}",
        author=f.LAW_FIRM.en,
        subject=f"{f.CLIENT.en} v. {f.DRAWER.en}. {f.FICTION_NOTICE['en']}",
        keywords="legal notice; section 138; cheque dishonour; Negotiable Instruments Act",
        created=_at(f.NOTICE_DATE, 11, 0),
    )
    print(f"built {out.name}")


def build_memo(chrome: str, in_dir: Path, tmp: Path, font_face: str) -> None:
    text_pdf = tmp / "03_cheque_return_memo_textlayer.pdf"
    print_pdf(chrome, "03_cheque_return_memo.html", text_pdf, tmp, font_face)
    check_text_layer(text_pdf, f.MEMO_LINES)
    write_text(vi.memo_ground_truth_path(), vi.memo_ground_truth_text())
    out = in_dir / "03_cheque_return_memo_scanned.pdf"
    scan(
        text_pdf,
        out,
        MEMO_SCAN,
        title=f"Cheque return memo – Cheque No. {f.CHEQUE_NO} (scanned)",
        author=f.COLLECTING_BANK.en,
        created=_at(f.CHEQUE_RETURNED, 15, 5),
        lang="mr",
    )
    print(f"built {out.name}")


def build_docx(in_dir: Path) -> None:
    for builder, name in (
        (ddi.build_delivery_receipt, "02_delivery_receipt_hi.docx"),
        (ddi.build_reply_notice, "04_reply_notice_mr.docx"),
        (ddi.build_statement_of_account, "05_statement_of_account_en.docx"),
    ):
        builder(in_dir / name)
        print(f"built {name}")


def smoke_values(fixture: oss.SmokeFixture) -> dict[str, str]:
    if len(fixture.lines) != 15:
        raise SystemExit(f"{fixture.stem}: the template has 15 lines, the fixture {len(fixture.lines)}")
    values = {
        "smoke.lang": fixture.content_language,
        "smoke.title": f"OCR proof page {fixture.stem}",
        "smoke.font_pt": f"{fixture.body_pt:g}",
    }
    values.update({f"smoke.l{index}": line for index, line in enumerate(fixture.lines, start=1)})
    return values


def _committed_smoke_thresholds(smoke_dir: Path) -> dict[tuple[str, str], tuple[Any, Any]]:
    """The phase-2 thresholds of the committed manifest, by (file, sha256): kept for a page whose bytes stay."""
    path = smoke_dir / "manifest.json"
    if not path.is_file():
        return {}
    entries = json.loads(path.read_text(encoding="utf-8")).get("fixtures", [])
    return {(e["file"], e["sha256"]): (e["max_cer"], e["enforce_must_contain"]) for e in entries}


def build_ocr_smoke(chrome: str, smoke_dir: Path, tmp: Path, font_face: str) -> None:
    smoke_dir.mkdir(parents=True, exist_ok=True)
    committed = _committed_smoke_thresholds(smoke_dir)
    entries: list[dict[str, Any]] = []
    for fixture in oss.FIXTURES:
        text_pdf = tmp / f"{fixture.stem}_textlayer.pdf"
        print_pdf(chrome, "ocr_smoke.html", text_pdf, tmp, font_face, smoke_values(fixture))
        check_fonts(fixture.pdf, vi.embedded_fonts(text_pdf), devanagari=True)
        check_text_layer(text_pdf, fixture.lines)
        pdf = smoke_dir / fixture.pdf
        scan(
            text_pdf,
            pdf,
            fixture.scan,
            title=f"Verdictum OCR proof page {fixture.stem}",
            author="Verdictum sample generator",
            created=_at(f.STATEMENT_DATE, 9, 0),
            lang=fixture.content_language,
        )
        write_text(smoke_dir / fixture.ground_truth, fixture.ground_truth_text())
        sha256 = vi.sha256_file(pdf)
        # A new or changed page starts at phase 1 (max_cer null, tokens not enforced) until it is measured in
        # the image again; a page whose bytes did not change keeps the thresholds measured for it.
        max_cer, enforce = committed.get((fixture.pdf, sha256), (None, False))
        entries.append(
            {
                "file": fixture.pdf,
                "content_language": fixture.content_language,
                "ground_truth": fixture.ground_truth,
                "target_cer": fixture.target_cer,
                "max_cer": max_cer,
                "must_contain": list(fixture.must_contain),
                "enforce_must_contain": enforce,
                "sha256": sha256,
                "size_bytes": pdf.stat().st_size,
            }
        )
        print(f"built {fixture.pdf} + {fixture.ground_truth}")
    write_json(smoke_dir / "manifest.json", {"schema_version": 1, "fixtures": entries})
    print("wrote ocr-smoke/manifest.json")


def build_fragmentation_fixture(chrome: str, tmp: Path, font_face: str) -> None:
    out = vi.DEVA_FIXTURE_PDF
    out.parent.mkdir(parents=True, exist_ok=True)
    print_pdf(chrome, "deva_text_layer_mr.html", out, tmp, font_face)
    check_fonts(out.name, vi.embedded_fonts(out), devanagari=True)
    bs.finalize_pdf_metadata(
        out,
        title="Devanagari text layer (fragmentation test fixture)",
        author="Verdictum sample generator",
        subject=f"{f.FICTION_NOTICE['mr']}. Chrome-printed Marathi text layer; PDFium splits words.",
        keywords="test fixture; Devanagari; text layer",
        created=_at(f.REPLY_DATE, 12, 0),
    )
    write_text(vi.DEVA_FIXTURE_SOURCE, "\n".join(f.FRAGMENTATION_PARAGRAPHS_MR) + "\n")
    print(f"built {out.name} + {vi.DEVA_FIXTURE_SOURCE.name}")


# --------------------------------------------------------------------------------------
# Manifest
# --------------------------------------------------------------------------------------
def _timeline() -> list[dict[str, Any]]:
    n, r, m, rp, s = ms.UPLOAD_ORDER

    def ev(day: Any, status: str, en: str, docs: list[str]) -> dict[str, Any]:
        return {"date": day.isoformat(), "text": f.dmy(day), "status": status, "event_en": en, "documents": docs}

    inv = f.INVOICES
    return [
        ev(inv[0].issued, "documented", f"First delivery to the site against invoice {inv[0].no}", [n, r, s]),
        ev(inv[1].issued, "documented", f"Second delivery against invoice {inv[1].no}", [n, r, s]),
        ev(
            inv[2].issued,
            "documented",
            f"Third delivery ({inv[2].no}); Hindi goods receipt signed 'in good condition'",
            [n, r, s],
        ),
        ev(
            f.CHEQUE_DATE, "documented", f"Cheque No. {f.CHEQUE_NO} dated (drawer: a blank security cheque)", [n, m, rp]
        ),
        ev(f.CHEQUE_PRESENTED, "documented", "Cheque presented through the collecting bank", [n, m, s]),
        ev(f.CHEQUE_RETURNED, "documented", "Cheque returned unpaid: Funds Insufficient", [n, m, s]),
        ev(f.MEMO_RECEIVED, "documented", "Payee receives the return memo", [n]),
        ev(
            f.CASH_ALLEGED_DATE,
            "claimed_unproven",
            "Alleged cash payment of Rs. 50,000 (no receipt, not in the ledger)",
            [rp, s],
        ),
        ev(f.NOTICE_DATE, "documented", "Statutory notice under s.138(b) sent by Speed Post and e-mail", [n]),
        ev(f.NOTICE_DELIVERED, "documented", "Notice received by the drawer (admitted in the reply)", [rp]),
        ev(f.REPLY_DATE, "documented", "Drawer's Marathi reply through Adv. S. More (fictional)", [rp]),
        ev(f.PAYMENT_DEADLINE, "computed", "Last day of the 15-day payment period", [n, rp]),
        ev(f.CAUSE_OF_ACTION, "computed", "Cause of action arises; statement of account issued", [s]),
        ev(
            f.COMPLAINT_LAST_DATE_CONSERVATIVE,
            "computed_to_be_verified",
            "Last day to file the complaint on the conservative reading (s.142(1)(b); to be verified)",
            [],
        ),
    ]


def build_manifest(in_dir: Path, fonts: dict[str, list[str]]) -> dict[str, Any]:
    import docx

    documents: list[dict[str, Any]] = []
    for spec in ms.DOCUMENTS:
        path = in_dir / spec.filename
        locations = vi.locate_sentences(spec, in_dir)
        missing = [loc for loc in locations if not loc.found]
        if missing:
            details = "; ".join(
                f"#{m.sentence_index} {spec.verbatim_sentences[m.sentence_index][:60]!r}" for m in missing
            )
            raise SystemExit(f"{spec.filename}: verbatim sentences not found in extracted text: {details}")
        entry: dict[str, Any] = {
            "filename": spec.filename,
            "kind": spec.kind,
            "mime_type": MIME[spec.kind],
            "content_language": spec.content_language,
            "title": spec.title,
            "description_en": spec.description_en,
        }
        if spec.kind == "docx":
            document = docx.Document(str(path))
            entry["page_count"] = spec.docx_rendered_pages
            entry["page_count_source"] = (
                "as rendered by Microsoft Word at A4 (DOCX is reflowable)"
                if spec.docx_rendered_pages is not None
                else "not measured (DOCX is reflowable; verify_samples.py --set in --word)"
            )
            entry["paragraph_count"] = len(document.paragraphs)
            entry["table_count"] = len(document.tables)
        else:
            entry["page_count"] = vs.pdf_page_count(path)
            entry["page_count_source"] = "pdf"
        entry["text_layer"] = spec.kind != "scanned_pdf"
        entry["ocr_required"] = spec.kind == "scanned_pdf"
        if spec.kind == "scanned_pdf":
            entry["ocr_languages"] = "mar+eng"
        entry["size_bytes"] = path.stat().st_size
        entry["sha256"] = vi.sha256_file(path)
        entry["key_facts"] = spec.key_facts
        entry["verbatim_sentences"] = list(spec.verbatim_sentences)
        entry["verbatim_locations"] = [loc.to_manifest() for loc in locations]
        exact = sum(1 for loc in locations if loc.exact_raw)
        entry["verbatim_check"] = {
            "total": len(locations),
            "found": len(locations),
            "exact_in_raw_extraction": exact,
            "whitespace_collapsed_only": len(locations) - exact,
        }
        if spec.kind == "scanned_pdf":
            entry["ocr_ground_truth"] = vi.memo_ground_truth_path().relative_to(vi.SAMPLES_DIR).as_posix()
        documents.append(entry)

    return {
        "schema_version": 1,
        "notice": dict(f.MANIFEST_NOTICE),
        "case": {
            "title": f.CASE_TITLE,
            "legal_profile": "in",
            "content_language": "en",
            "suggested_case_type": f.CASE_TYPE,
            "suggested_procedural_stage": f.PROCEDURAL_STAGE,
            "suggested_reference_no": f.LAW_FIRM_FILE_NO,
            "client_name": f.CLIENT.en,
            "client_role": "complainant / payee",
            "opposing_party": f.DRAWER.en,
            "opposing_role": f"accused / drawer, proprietor of {f.DRAWER_BUSINESS.en}",
            "law_firm": f.LAW_FIRM.en,
            "amount_in_dispute": {"amount": f.CHEQUE_AMOUNT, "currency": "INR", "text": f.rupees(f.CHEQUE_AMOUNT)},
            "description": f.CASE_DESCRIPTION,
        },
        "upload_order": list(ms.UPLOAD_ORDER),
        "documents": documents,
        "evidentiary_features": list(ms.EVIDENTIARY_FEATURES),
        "secondary_observations": list(ms.SECONDARY_OBSERVATIONS),
        "simplifications": list(ms.SIMPLIFICATIONS),
        "timeline": _timeline(),
        "verbatim_matching": {
            "pdf": "Each sentence is a substring of the pypdfium2 page text after collapsing whitespace runs to single "
            "spaces (Latin text only: the IN set has no Devanagari text-layer PDF, because PDFium splits "
            "Chrome-printed Devanagari words).",
            "docx": "Each sentence is an exact substring of the python-docx Paragraph.text (or table cell text) at "
            "the stated location.",
            "scanned_pdf": "The PDF has no text layer. Sentences match ocr_ground_truth (a path relative to samples/), "
            "the NFC source lines that were rendered; real OCR output contains recognition errors.",
        },
        "generator": {
            "command": 'python samples/source/in/build_in.py --chrome "C:\\Program Files\\Google\\Chrome\\'
            'Application\\chrome.exe" --devanagari-font-dir <NotoSerifDevanagari full/ttf>',
            "verify_command": "python samples/source/verify_samples.py --set in",
            "devanagari_font": {
                "family": DEVANAGARI_FONT_FAMILY,
                "license": "SIL Open Font License 1.1",
                "source": DEVANAGARI_FONT_SOURCE,
                "sha256": {name: sha for name, (_, sha) in DEVANAGARI_FONT_FILES.items()},
            },
            "scan": {
                "dpi": MEMO_SCAN.dpi,
                "rotation_deg": MEMO_SCAN.rotation_deg,
                "blur": MEMO_SCAN.blur,
                "seed": MEMO_SCAN.noise_seed,
                "noise_level": MEMO_SCAN.noise_level,
                "jpeg_quality": MEMO_SCAN.jpeg_quality,
            },
            "tool_versions": {**bs.tool_versions(), "embedded_fonts": fonts},
        },
    }


# --------------------------------------------------------------------------------------
# Main
# --------------------------------------------------------------------------------------
def build(chrome: str, font_dir: Path, keep_build: Path | None) -> None:
    in_dir, smoke_dir = vi.IN_DIR, vi.OCR_SMOKE_DIR
    in_dir.mkdir(parents=True, exist_ok=True)
    font_face = devanagari_font_face(font_dir)
    with tempfile.TemporaryDirectory(prefix="verdictum-samples-in-") as tmp_name:
        tmp = Path(tmp_name)
        build_notice(chrome, in_dir, tmp, font_face)
        build_memo(chrome, in_dir, tmp, font_face)
        build_ocr_smoke(chrome, smoke_dir, tmp, font_face)
        build_fragmentation_fixture(chrome, tmp, font_face)
        fonts = {
            "01_legal_notice_s138_en.pdf": vi.embedded_fonts(in_dir / "01_legal_notice_s138_en.pdf"),
            "03_cheque_return_memo (before rasterising)": vi.embedded_fonts(
                tmp / "03_cheque_return_memo_textlayer.pdf"
            ),
            "ocr-smoke (before rasterising)": vi.embedded_fonts(tmp / "mr_clean_textlayer.pdf"),
        }
        for name, embedded in fonts.items():
            check_fonts(name, embedded, devanagari=not name.startswith("01_"))
        if keep_build is not None:
            keep_build.mkdir(parents=True, exist_ok=True)
            for item in tmp.iterdir():
                if item.is_file():
                    shutil.copy2(item, keep_build / item.name)
    build_docx(in_dir)
    write_json(in_dir / "manifest.json", build_manifest(in_dir, fonts))
    print("wrote in/manifest.json")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--chrome", help="path to Chrome/Chromium (default: auto-detect or $CHROME_PATH)")
    parser.add_argument(
        "--devanagari-font-dir",
        type=Path,
        required=True,
        help=f"folder with {' and '.join(DEVANAGARI_FONT_FILES)} (from {DEVANAGARI_FONT_SOURCE}, full/ttf/)",
    )
    parser.add_argument("--keep-build", type=Path, help="copy intermediate HTML/PDF files to this directory")
    args = parser.parse_args(argv)
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    build(bs.find_chrome(args.chrome), args.devanagari_font_dir, args.keep_build)
    failed = 0
    for name, report in (("in", vi.run_checks_in()), ("ocr-smoke", vi.run_checks_ocr_smoke())):
        vi.print_report(report)
        print(f"{name}: {'OK' if not report.errors else 'FAILED'}: {len(report.errors)} problem(s)")
        failed += len(report.errors)
    return 0 if not failed else 1


if __name__ == "__main__":
    raise SystemExit(main())
