"""Regenerate every Verdictum sample document and ``samples/manifest.json``.

Usage (from the repository root, see samples/README.md for venv setup)::

    python samples/source/build_samples.py [--chrome PATH] [--keep-build DIR]

Pipeline
--------
1. ``templates/*.html`` + ``case_facts.placeholders()`` -> self-contained HTML (strict
   placeholder substitution, HTML/CSS escaping, no network: every template carries a
   ``default-src 'none'`` CSP).
2. Headless Chrome (isolated throw-away profile) prints the HTML to PDF; pypdf then sets
   fixed, honest metadata.
3. The invoice is printed the same way, rasterised with pdfium at 250 DPI and turned into
   an image-only "scan" with Pillow + NumPy (seeded noise -> reproducible); the text layer
   of the unrasterised page is saved as OCR ground truth.
4. python-docx builds the two DOCX files (byte-reproducible ZIPs).
5. Every verbatim sentence is located in the extracted text; the manifest is written only
   if all of them are found; finally the full ``verify_samples`` suite runs.
"""

from __future__ import annotations

import argparse
import html
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from datetime import UTC, date, datetime, time
from importlib import metadata
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
SAMPLES_DIR = HERE.parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

import case_facts as f  # noqa: E402
import docx_documents  # noqa: E402
import manifest_spec as ms  # noqa: E402
import verify_samples as vs  # noqa: E402

TEMPLATES = HERE / "templates"
SCAN_DPI = 250
SCAN_ROTATION_DEG = 0.6
SCAN_SEED = 20260715
PAPER_RGB = (246, 242, 231)
INK_RGB = (30, 29, 34)
JPEG_QUALITY = 80

MIME = {
    "pdf": "application/pdf",
    "scanned_pdf": "application/pdf",
    "docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
}

_PLACEHOLDER_RE = re.compile(r"\{\{\s*([a-z0-9_.]+)\s*\}\}")
_STYLE_RE = re.compile(r"(<style>.*?</style>)", re.S)
# Text runs that must not be broken across lines: digit-grouped amounts ("48 500 000 Ft") and
# tokens with an intra-word hyphen ("Építő-Mester", "0,5%-a", "Zrt.-nél", "e-mail").  A line
# break after such a hyphen would make extracted text ambiguous ("Építő-\nMester").
_NOWRAP_RE = re.compile(r"(?P<amt>(?<!\d)\d{1,3}(?: \d{3})+(?!\d)(?: Ft\S*)?)|(?P<tok>\S*[\w§%.)]-\w\S*)")
# The same protection for the Indian sample set (samples/source/in): rupee amounts with lakh grouping
# ("₹ 4,50,000/-", "Rs. 50,000"), dd.mm.yyyy dates, cheque numbers ("No. 004512") and tokens with an
# intra-word hyphen or slash ("MV/2026-27/0411").  ``\d`` also matches Devanagari digits.  HU templates
# never use this pattern, so their output is unchanged.
NOWRAP_IN_RE = re.compile(
    r"(?P<amt>(?:₹|Rs\.)\s?(?:\d{1,2}(?:,\d{2})*,\d{3}|\d{1,3})(?![\d,])(?:/-)?)"
    r"|(?P<date>(?<!\d)\d{2}\.\d{2}\.\d{4}(?!\d))"
    r"|(?P<chq>\b(?:No|क्र|क्रमांक)\.?\s\d{6}(?!\d))"
    r"|(?P<tok>\S*[\w§%.)/]-\w\S*|\S*\w/\w\S*)"
)


# --------------------------------------------------------------------------------------
# HTML rendering
# --------------------------------------------------------------------------------------
def _css_string_escape(value: str) -> str:
    """Escape a value for use inside a double-quoted CSS string in a <style> element.

    ``<``/``>`` are hex-escaped so a value can never close the ``<style>`` element
    (``</style>``) and inject markup; quotes cannot terminate the CSS string.
    """
    if any(ch in value for ch in "\n\r\f\\"):
        raise ValueError(f"value not allowed inside CSS: {value!r}")
    return value.replace('"', "\\22 ").replace("<", "\\3C ").replace(">", "\\3E ")


def _substitute(segment: str, values: dict[str, str], *, css: bool, template: str) -> str:
    def repl(match: re.Match[str]) -> str:
        key = match.group(1)
        if key not in values:
            raise KeyError(f"unknown placeholder {{{{{key}}}}} in {template}")
        return _css_string_escape(values[key]) if css else html.escape(values[key], quote=True)

    return _PLACEHOLDER_RE.sub(repl, segment)


def _protect_line_breaks(body: str, pattern: re.Pattern[str] = _NOWRAP_RE) -> str:
    parts = re.split(r"(<[^>]+>)", body)
    for i, part in enumerate(parts):
        if part.startswith("<") or not part.strip():
            continue
        parts[i] = pattern.sub(lambda m: f'<span class="nw">{m.group(0)}</span>', part)
    return "".join(parts)


def render_template(
    name: str,
    *,
    templates_dir: Path | None = None,
    values: dict[str, str] | None = None,
    base_css: str = "base.css",
    nowrap: re.Pattern[str] = _NOWRAP_RE,
) -> str:
    """Return the final HTML for ``templates/<name>``.

    The keyword arguments let the Indian sample set (``samples/source/in``) reuse the pipeline with its own
    templates, values, stylesheet and no-wrap rule; the defaults are the Hungarian set's.
    """
    directory = TEMPLATES if templates_dir is None else templates_dir
    source = (directory / name).read_text(encoding="utf-8")
    source = source.replace("/* @@BASE_CSS@@ */", (directory / base_css).read_text(encoding="utf-8"))
    values = f.placeholders() if values is None else values
    rendered = "".join(
        _substitute(seg, values, css=seg.startswith("<style>"), template=name) for seg in _STYLE_RE.split(source)
    )
    if "{{" in rendered or "}}" in rendered:
        raise ValueError(f"malformed placeholder left in {name}")
    head, sep, rest = rendered.partition("<body>")
    body, sep2, tail = rest.partition("</body>")
    if not sep or not sep2:
        raise ValueError(f"{name}: template needs <body>...</body>")
    return head + sep + _protect_line_breaks(body, nowrap) + sep2 + tail


# --------------------------------------------------------------------------------------
# Chrome
# --------------------------------------------------------------------------------------
def find_chrome(explicit: str | None) -> str:
    candidates = [
        explicit,
        os.environ.get("CHROME_PATH"),
        r"C:\Program Files\Google\Chrome\Application\chrome.exe",
        r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
        os.path.expandvars(r"%LOCALAPPDATA%\Google\Chrome\Application\chrome.exe"),
        "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
        shutil.which("google-chrome"),
        shutil.which("google-chrome-stable"),
        shutil.which("chromium"),
        shutil.which("chromium-browser"),
    ]
    for candidate in candidates:
        if candidate and Path(candidate).is_file():
            return candidate
    raise SystemExit("Chrome/Chromium not found - pass --chrome PATH or set CHROME_PATH")


def chrome_print_pdf(chrome: str, html_path: Path, pdf_path: Path, profile_dir: Path) -> None:
    """Print a local HTML file to PDF with an isolated headless Chrome profile."""
    cmd = [
        chrome,
        "--headless=new",
        "--disable-gpu",
        "--no-pdf-header-footer",
        "--no-first-run",
        "--no-default-browser-check",
        "--disable-extensions",
        "--disable-background-networking",
        "--disable-component-update",
        "--disable-sync",
        "--disable-default-apps",
        "--mute-audio",
        f"--user-data-dir={profile_dir}",
        f"--print-to-pdf={pdf_path}",
        html_path.as_uri(),
    ]
    proc = subprocess.run(cmd, capture_output=True, text=True, timeout=180, check=False)
    if proc.returncode != 0 or not pdf_path.is_file() or pdf_path.stat().st_size == 0:
        raise RuntimeError(f"Chrome failed for {html_path.name}: rc={proc.returncode} {proc.stderr[-500:]}")


def _pdf_date(dt: datetime) -> str:
    return dt.astimezone(UTC).strftime("D:%Y%m%d%H%M%S+00'00'")


def finalize_pdf_metadata(
    pdf_path: Path, *, title: str, author: str, subject: str, keywords: str, created: datetime
) -> None:
    """Replace Chrome's metadata (user agent, today's date) with fixed, honest values."""
    from pypdf import PdfReader, PdfWriter

    producer = str((PdfReader(str(pdf_path)).metadata or {}).get("/Producer", "Chromium"))
    writer = PdfWriter(clone_from=str(pdf_path))
    writer.add_metadata(
        {
            "/Title": title,
            "/Author": author,
            "/Subject": subject,
            "/Keywords": keywords,
            "/Creator": "Verdictum sample generator (HTML template, headless Chromium)",
            "/Producer": f"{producer}; pypdf",
            "/CreationDate": _pdf_date(created),
            "/ModDate": _pdf_date(created),
        }
    )
    tmp = pdf_path.with_suffix(".tmp.pdf")
    with tmp.open("wb") as fh:
        writer.write(fh)
    tmp.replace(pdf_path)


# --------------------------------------------------------------------------------------
# Scan simulation
# --------------------------------------------------------------------------------------
def simulate_scan(
    text_pdf: Path,
    out_pdf: Path,
    *,
    title: str,
    author: str,
    created: datetime,
    dpi: int = SCAN_DPI,
    rotation_deg: float = SCAN_ROTATION_DEG,
    blur: float = 0.55,
    noise_seed: int = SCAN_SEED,
    noise_level: float = 1.0,
    jpeg_quality: int = JPEG_QUALITY,
    subject: str | None = None,
    ink_spread: int = 0,
) -> None:
    """Rasterise page 1 of ``text_pdf`` and save it as an image-only, scan-like PDF.

    The keyword defaults are the values of the Hungarian invoice scan (its bytes depend on them). The Indian
    sample set passes its own resolution, skew, blur, noise (``noise_level`` scales both the paper unevenness
    and the sensor grain), seed, JPEG quality and subject line. ``ink_spread`` thickens the strokes by that many
    pixels (a 3x3 minimum filter per pixel, at the scan resolution), as toner spreads on a photocopy of a
    photocopy; 0, the default, leaves the image as it was.
    """
    import numpy as np
    import pypdfium2 as pdfium
    from PIL import Image, ImageFilter

    pdf = pdfium.PdfDocument(str(text_pdf))
    try:
        if len(pdf) != 1:
            raise RuntimeError(f"scan source must render to exactly one page, got {len(pdf)}")
        page = pdf[0]
        gray = page.render(scale=dpi / 72, grayscale=True).to_pil().convert("L")
        page.close()
    finally:
        pdf.close()

    rng = np.random.default_rng(noise_seed)
    for _ in range(ink_spread):
        gray = gray.filter(ImageFilter.MinFilter(3))
    # Slight skew of the sheet on the glass, then scanner optics softness.
    gray = gray.rotate(rotation_deg, resample=Image.Resampling.BICUBIC, expand=False, fillcolor=255)
    gray = gray.filter(ImageFilter.GaussianBlur(radius=blur))
    lum = np.asarray(gray, dtype=np.float32) / 255.0
    h, w = lum.shape

    # Low-frequency paper unevenness (+-3 levels) and fine sensor grain (sigma 3.5), both times noise_level.
    small = rng.normal(0.0, 1.0, (h // 96 + 2, w // 96 + 2)).astype(np.float32)
    small_img = Image.fromarray(np.clip(128 + small * 40, 0, 255).astype(np.uint8), mode="L")
    low = (np.asarray(small_img.resize((w, h), Image.Resampling.BICUBIC), dtype=np.float32) - 128) / 40 * 3
    grain = rng.normal(0.0, 3.5, (h, w)).astype(np.float32)
    if noise_level != 1.0:
        low *= noise_level
        grain *= noise_level

    paper = np.asarray(PAPER_RGB, dtype=np.float32)
    ink = np.asarray(INK_RGB, dtype=np.float32)
    rgb = ink + (paper - ink) * lum[..., None]
    rgb += (low + grain)[..., None]
    # Faint scanner-lid shadow along the top edge.
    shadow = np.ones(h, dtype=np.float32)
    edge = 28
    shadow[:edge] = 0.90 + 0.10 * (np.arange(edge, dtype=np.float32) / edge)
    rgb *= shadow[:, None, None]
    image = Image.fromarray(np.clip(rgb, 0, 255).astype(np.uint8), mode="RGB")

    image.save(
        str(out_pdf),
        "PDF",
        resolution=float(dpi),
        quality=jpeg_quality,
        title=title,
        author=author,
        subject=subject
        if subject is not None
        else f"{f.FICTION_NOTICE_HU} Szimulált szkennelés (képalapú PDF, szövegréteg nélkül).",
        creator="Verdictum sample generator (simulated scan)",
        producer="Pillow",
        # Pillow's PDF writer serialises dates from time.struct_time (UTC).
        creationDate=created.astimezone(UTC).utctimetuple(),
        modDate=created.astimezone(UTC).utctimetuple(),
    )


# --------------------------------------------------------------------------------------
# Manifest
# --------------------------------------------------------------------------------------
def _versions() -> dict[str, str]:
    out: dict[str, str] = {"python": sys.version.split()[0]}
    for pkg in ("python-docx", "pypdf", "pypdfium2", "pillow", "numpy"):
        try:
            out[pkg] = metadata.version(pkg)
        except metadata.PackageNotFoundError:
            out[pkg] = "not installed"
    return out


def tool_versions() -> dict[str, str]:
    """Versions of the generator tooling, recorded in a manifest (also used by ``in/build_in.py``)."""
    return _versions()


def _timeline() -> list[dict[str, Any]]:
    def ev(d: date, status: str, en: str, docs: list[str]) -> dict[str, Any]:
        return {"date": d.isoformat(), "text_hu": f.hu_date(d), "status": status, "event_en": en, "documents": docs}

    c, j, inv, mail, dem = (
        "01_vallalkozasi_szerzodes.pdf",
        "02_atadas_atveteli_jegyzokonyv.docx",
        "03_vegszamla_szkennelt.pdf",
        "04_levelezes.docx",
        "05_fizetesi_felszolitas.pdf",
    )
    return [
        ev(f.CONTRACT_DATE, "documented", "Construction contract LB-VSZ-2026/004 signed in Budapest", [c]),
        ev(f.ADVANCE_INVOICE_DATE, "documented", "Advance invoice EM-2026/0031 issued (shown as settled)", [inv]),
        ev(
            f.PLANS_DELIVERED_PER_MEGRENDELO,
            "claimed_unproven",
            "Customer claims it handed over the approved plans in person",
            [mail],
        ),
        ev(f.PLANS_DEADLINE, "documented", "Contractual deadline for delivering the approved plans", [c]),
        ev(
            f.PLANS_DELIVERED_PER_VALLALKOZO,
            "claimed_unproven",
            "Contractor claims the approved plans arrived",
            [mail, dem],
        ),
        ev(f.DEADLINE_ORIGINAL, "documented", "Original completion deadline", [c]),
        ev(f.COMPLETION_REPORTED, "documented", "Completion reported in the e-construction log", [j]),
        ev(f.HANDOVER_DATE, "documented", "Handover; conditional acceptance with 3 punch-list defects", [j]),
        ev(f.INVOICE_ISSUE_DATE, "documented", "Final invoice EM-2026/0147 issued (gross 43 116 500 Ft)", [inv]),
        ev(f.DEADLINE_EXTENDED, "disputed", "Extended completion deadline according to the contractor", [mail, dem]),
        ev(f.DEFECTS_FIXED_PER_VALLALKOZO, "claimed_unproven", "Contractor claims all defects fixed", [mail, dem]),
        ev(f.DEFECTS_DEADLINE, "documented", "Deadline for fixing the punch-list defects", [j]),
        ev(
            f.INVOICE_DUE_DATE,
            "documented_but_uncertain",
            "Due date printed on the invoice (contract: 30 days from receipt; receipt date unknown)",
            [inv],
        ),
        ev(f.INTEREST_FROM, "claimed", "Late-payment interest claimed from this day", [dem]),
        ev(f.EMAIL_A_DATE, "documented", "Customer e-mail: 14 days' delay, penalty set-off, withholding", [mail]),
        ev(f.EMAIL_B_DATE, "documented", "Contractor reply: deadline extended, defects fixed, extra work", [mail]),
        ev(f.EMAIL_C_DATE, "documented", "Customer reply: disputes plan-delivery date, rejects extra work", [mail]),
        ev(f.DEMAND_DATE, "documented", "Attorney's payment demand (8-day deadline)", [dem]),
    ]


def build_manifest(samples_dir: Path) -> dict[str, Any]:
    documents: list[dict[str, Any]] = []
    for spec in ms.DOCUMENTS:
        path = samples_dir / spec.filename
        locations = vs.locate_sentences(spec, samples_dir)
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
            "title_hu": spec.title_hu,
            "description_en": spec.description_en,
        }
        if spec.kind == "docx":
            import docx

            document = docx.Document(str(path))
            entry["page_count"] = spec.docx_rendered_pages
            entry["page_count_source"] = "as rendered by Microsoft Word 16 at A4 (DOCX is reflowable)"
            entry["paragraph_count"] = len(document.paragraphs)
            entry["table_count"] = len(document.tables)
        else:
            entry["page_count"] = vs.pdf_page_count(path)
            entry["page_count_source"] = "pdf"
        entry["text_layer"] = spec.kind != "scanned_pdf"
        entry["ocr_required"] = spec.kind == "scanned_pdf"
        entry["size_bytes"] = path.stat().st_size
        entry["sha256"] = vs.sha256_file(path)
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
            entry["ocr_ground_truth"] = vs.ground_truth_path(spec).relative_to(samples_dir).as_posix()
        documents.append(entry)

    return {
        "schema_version": 1,
        "notice": {
            "en": "Fictional data — any resemblance to real persons or companies is coincidental.",
            "hu": "Fiktív adatok – a valós személyekkel, cégekkel való bármilyen egyezés a véletlen műve.",
        },
        "case": {
            "title": f.CASE_TITLE,
            "suggested_case_type": "gazdasagi",
            "suggested_procedural_stage": "peren_kivuli",
            "suggested_reference_no": f.LAW_FIRM_FILE_NO,
            "client_name": f.VALLALKOZO.name,
            "client_role_hu": "Vállalkozó",
            "opposing_party": f.MEGRENDELO.name,
            "opposing_role_hu": "Megrendelő",
            "law_firm": f.LAW_FIRM["name"],
            "amount_in_dispute": {"amount": f.FINAL_GROSS, "currency": "HUF", "text_hu": f.hu_ft(f.FINAL_GROSS)},
            "description_hu": (
                "Az Építő-Mester Kft. (Vállalkozó) a Lakóház Beruházó Zrt.-től (Megrendelő) a 12 lakásos "
                "társasház szerkezetkész kivitelezésének bruttó 43 116 500 Ft összegű végszámláját követeli. "
                "A Megrendelő 14 napos késedelemre hivatkozva 3 395 000 Ft késedelmi kötbért számított be, és "
                "a hiánypótlás elmaradására hivatkozva visszatartja a fizetést."
            ),
            "description_en": (
                "The contractor claims the gross 43 116 500 Ft final invoice for shell-and-core works. The "
                "customer sets off a 3 395 000 Ft delay penalty (14 days late) and withholds the balance citing "
                "unfixed defects; the contractor says the deadline was extended because the plans arrived late."
            ),
        },
        "upload_order": [spec.filename for spec in ms.DOCUMENTS],
        "documents": documents,
        "evidentiary_features": list(ms.EVIDENTIARY_FEATURES),
        "secondary_observations": list(ms.SECONDARY_OBSERVATIONS),
        "simplifications": list(ms.SIMPLIFICATIONS),
        "timeline": _timeline(),
        "verbatim_matching": {
            "pdf": "Each sentence is a substring of the pypdf text of the stated page after collapsing whitespace "
            "runs to single spaces (also confirmed with pypdfium2). exact_raw=true means it also matches the "
            "raw pypdf output character-for-character; otherwise the raw text has a line break (\\n) where "
            "the sentence wraps.",
            "docx": "Each sentence is an exact substring of python-docx Paragraph.text (or table cell text) at the "
            "stated location.",
            "scanned_pdf": "The PDF has no text layer. Sentences match ocr_ground_truth exactly (the text layer of the "
            "page before rasterisation); real OCR output will contain recognition errors.",
        },
        "generator": {
            "command": "python samples/source/build_samples.py",
            "verify_command": "python samples/source/verify_samples.py",
            "scan": {
                "dpi": SCAN_DPI,
                "rotation_deg": SCAN_ROTATION_DEG,
                "seed": SCAN_SEED,
                "jpeg_quality": JPEG_QUALITY,
            },
            "tool_versions": _versions(),
        },
    }


# --------------------------------------------------------------------------------------
# Main
# --------------------------------------------------------------------------------------
def build(samples_dir: Path, chrome: str, keep_build: Path | None) -> None:
    vs.GROUND_TRUTH_DIR.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="verdictum-samples-") as tmp_name:
        tmp = Path(tmp_name)
        profile = tmp / "chrome-profile"
        jobs = (
            (
                "01_vallalkozasi_szerzodes.html",
                "01_vallalkozasi_szerzodes.pdf",
                dict(
                    title=f"Vállalkozási szerződés – {f.CONTRACT_NO}",
                    author=f"{f.MEGRENDELO.name}; {f.VALLALKOZO.name}",
                    subject=f"{f.PROJECT['name']} – szerkezetkész kivitelezés. {f.FICTION_NOTICE_HU}",
                    keywords="vállalkozási szerződés; kötbér; pótmunka; átadás-átvétel",
                    created=datetime.combine(f.CONTRACT_DATE, time(9, 0), tzinfo=UTC),
                ),
            ),
            (
                "05_fizetesi_felszolitas.html",
                "05_fizetesi_felszolitas.pdf",
                dict(
                    title=f"Fizetési felszólítás – {f.INVOICE_NO}",
                    author=f.LAW_FIRM["name"],
                    subject=f"{f.VALLALKOZO.name} – {f.MEGRENDELO.name}. {f.FICTION_NOTICE_HU}",
                    keywords="fizetési felszólítás; késedelmi kamat; behajtási költségátalány",
                    created=datetime.combine(f.DEMAND_DATE, time(10, 0), tzinfo=UTC),
                ),
            ),
        )
        for template, output, meta in jobs:
            html_path = tmp / template
            html_path.write_text(render_template(template), encoding="utf-8")
            out = samples_dir / output
            chrome_print_pdf(chrome, html_path, out, profile)
            finalize_pdf_metadata(out, **meta)  # type: ignore[arg-type]
            print(f"built {output}")

        invoice_html = tmp / "03_vegszamla.html"
        invoice_html.write_text(render_template("03_vegszamla.html"), encoding="utf-8")
        invoice_text_pdf = tmp / "03_vegszamla_textlayer.pdf"
        chrome_print_pdf(chrome, invoice_html, invoice_text_pdf, profile)
        ground_truth = vs.pdf_pages_pypdf(invoice_text_pdf)
        if len(ground_truth) != 1:
            raise SystemExit("invoice template must fit on one page")
        gt_spec = next(s for s in ms.DOCUMENTS if s.kind == "scanned_pdf")
        vs.ground_truth_path(gt_spec).write_text(
            ground_truth[0].replace("\r\n", "\n").rstrip() + "\n", encoding="utf-8", newline="\n"
        )
        simulate_scan(
            invoice_text_pdf,
            samples_dir / gt_spec.filename,
            title=f"Végszámla {f.INVOICE_NO} (szkennelt)",
            author=f.VALLALKOZO.name,
            created=datetime.combine(f.INVOICE_ISSUE_DATE, time(15, 40), tzinfo=UTC),
        )
        print(f"built {gt_spec.filename}")

        if keep_build is not None:
            keep_build.mkdir(parents=True, exist_ok=True)
            for item in tmp.iterdir():
                if item.is_file():
                    shutil.copy2(item, keep_build / item.name)

    docx_documents.build_handover_protocol(samples_dir / "02_atadas_atveteli_jegyzokonyv.docx")
    print("built 02_atadas_atveteli_jegyzokonyv.docx")
    docx_documents.build_email_export(samples_dir / "04_levelezes.docx")
    print("built 04_levelezes.docx")

    manifest = build_manifest(samples_dir)
    (samples_dir / "manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n"
    )
    print("wrote manifest.json")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--chrome", help="path to Chrome/Chromium (default: auto-detect or $CHROME_PATH)")
    parser.add_argument("--keep-build", type=Path, help="copy intermediate HTML/PDF files to this directory")
    parser.add_argument("--samples-dir", type=Path, default=SAMPLES_DIR, help=argparse.SUPPRESS)
    args = parser.parse_args(argv)
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    build(args.samples_dir, find_chrome(args.chrome), args.keep_build)
    report = vs.run_checks(args.samples_dir)
    for line in report.info:
        print(f"[info] {line}")
    for line in report.errors:
        print(f"[FAIL] {line}")
    print(f"{'OK' if not report.errors else 'FAILED'}: {len(report.errors)} problem(s)")
    return 0 if not report.errors else 1


if __name__ == "__main__":
    raise SystemExit(main())
