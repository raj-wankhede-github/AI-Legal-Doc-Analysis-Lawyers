"""Tests for the Verdictum sample-document generator and verifier.

Run from the repository root::

    python -m pytest samples/source/tests -q

The tests skip (rather than fail) when the generator tooling is not installed, so a
repository-wide ``pytest`` run in another environment is not broken by them.
"""

from __future__ import annotations

import json
import zipfile
from pathlib import Path

import pytest

pytest.importorskip("docx")
pytest.importorskip("pypdf")
pytest.importorskip("pypdfium2")
pytest.importorskip("numpy")
pytest.importorskip("PIL")

import build_samples as bs  # noqa: E402
import case_facts as f  # noqa: E402
import docx_documents as dd  # noqa: E402
import manifest_spec as ms  # noqa: E402
import verify_samples as vs  # noqa: E402

SAMPLES = Path(__file__).resolve().parents[2]


# --------------------------------------------------------------------------------------
# Case facts
# --------------------------------------------------------------------------------------
def test_money_and_calendar_facts_are_consistent() -> None:
    assert (f.PRICE_NET, f.PRICE_VAT, f.PRICE_GROSS) == (48_500_000, 13_095_000, 61_595_000)
    assert (f.FINAL_NET, f.FINAL_VAT, f.FINAL_GROSS) == (33_950_000, 9_166_500, 43_116_500)
    assert f.PENALTY_CLAIMED == 3_395_000
    assert f.DEADLINE_EXTENDED.isoformat() == "2026-07-17"
    assert f.hu_date(f.CONTRACT_DATE) == "2026. február 10."
    assert f.hu_weekday(f.EMAIL_A_DATE) == "csütörtök"
    assert f.hu_ft(f.FINAL_GROSS) == "43 116 500 Ft"


@pytest.mark.parametrize(
    ("number", "words"),
    [
        (1, "egy"),
        (2, "kettő"),
        (12, "tizenkettő"),
        (20, "húsz"),
        (22, "huszonkettő"),
        (100, "száz"),
        (200, "kétszáz"),
        (1000, "ezer"),
        (1999, "ezerkilencszázkilencvenkilenc"),
        (2000, "kétezer"),
        (2001, "kétezer-egy"),
        (3_395_000, "hárommillió-háromszázkilencvenötezer"),
        (48_500_000, "negyvennyolcmillió-ötszázezer"),
        (43_116_500, "negyvenhárommillió-száztizenhatezer-ötszáz"),
    ],
)
def test_hungarian_number_words(number: int, words: str) -> None:
    assert f.hu_number_words(number) == words


@pytest.mark.parametrize("number", [0, -5, 10**12])
def test_hungarian_number_words_rejects_out_of_range(number: int) -> None:
    with pytest.raises(ValueError):
        f.hu_number_words(number)


# --------------------------------------------------------------------------------------
# Fictional identifiers
# --------------------------------------------------------------------------------------
def _check_digit(prefix: str, weights: tuple[int, ...]) -> str:
    total = sum(int(c) * w for c, w in zip(prefix, weights, strict=False))
    return str((10 - total % 10) % 10)


def test_fictional_identifiers_fail_official_check_digits() -> None:
    for company in (f.VALLALKOZO, f.MEGRENDELO):
        assert not vs.hu_tax_number_checksum_ok(company.tax_no)
        assert not vs.hu_giro_checksum_ok(company.bank_account)
        assert int(company.reg_no.split("-")[2]) >= 900000


def test_check_digit_validators_accept_valid_numbers() -> None:
    """Positive control: the validators are not trivially returning False."""
    tax_base = "1234567"
    assert vs.hu_tax_number_checksum_ok(f"{tax_base}{_check_digit(tax_base, (9, 7, 3, 1, 9, 7, 3))}-2-41")
    first = "1170000"
    first += _check_digit(first, (9, 7, 3, 1, 9, 7, 3))
    second = "123456789012345"
    second += _check_digit(second, (9, 7, 3, 1) * 4)
    assert vs.hu_giro_checksum_ok(f"{first}-{second[:8]}-{second[8:]}")


def test_all_contact_addresses_use_reserved_example_tld() -> None:
    for person in f.PEOPLE.values():
        if "email" in person:
            assert person["email"].endswith(".example")
    assert f.LAW_FIRM["email"].endswith(".example") and f.LAW_FIRM["web"].endswith(".example")


# --------------------------------------------------------------------------------------
# Template rendering (security of the generator itself)
# --------------------------------------------------------------------------------------
def _template_dir(tmp_path: Path, body: str, style: str = "") -> Path:
    (tmp_path / "base.css").write_text("", encoding="utf-8")
    (tmp_path / "t.html").write_text(
        f"<html><head><title>{{{{x}}}}</title><style>/* @@BASE_CSS@@ */{style}</style></head>"
        f"<body>{body}</body></html>",
        encoding="utf-8",
    )
    return tmp_path


def test_placeholder_values_are_html_escaped(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(bs, "TEMPLATES", _template_dir(tmp_path, "<p>{{x}}</p>"))
    monkeypatch.setattr(bs.f, "placeholders", lambda: {"x": '<img src=x onerror=alert(1)> & "q"'})
    out = bs.render_template("t.html")
    assert "<img" not in out
    assert "&lt;img src=x onerror=alert(1)&gt; &amp; &quot;q&quot;" in out


def test_css_context_values_cannot_close_the_style_element(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(bs, "TEMPLATES", _template_dir(tmp_path, "<p>x</p>", 'p::after{content:"{{x}}"}'))
    monkeypatch.setattr(bs.f, "placeholders", lambda: {"x": '"}</style><script>alert(1)</script>'})
    out = bs.render_template("t.html")
    assert "<script>" not in out and out.count("</style>") == 1
    assert 'content:"\\22 }\\3C /style\\3E \\3C script\\3E alert(1)\\3C /script\\3E "' in out


def test_css_context_rejects_line_breaks_and_backslashes() -> None:
    for bad in ("a\nb", "a\\b", "a\rb"):
        with pytest.raises(ValueError):
            bs._css_string_escape(bad)


def test_unknown_placeholder_is_an_error(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(bs, "TEMPLATES", _template_dir(tmp_path, "<p>{{nope}}</p>"))
    monkeypatch.setattr(bs.f, "placeholders", lambda: {"x": "ok"})
    with pytest.raises(KeyError):
        bs.render_template("t.html")


def test_line_break_protection_wraps_text_but_never_touches_markup() -> None:
    html_in = '<p class="a-b" data-x="1-2">Az Építő-Mester Kft. 48 500 000 Ft-ot fizet, 0,5%-a</p>'
    out = bs._protect_line_breaks(html_in)
    assert out.startswith('<p class="a-b" data-x="1-2">')
    assert '<span class="nw">Építő-Mester</span>' in out
    assert '<span class="nw">48 500 000 Ft-ot</span>' in out
    assert '<span class="nw">0,5%-a</span>' in out


# --------------------------------------------------------------------------------------
# Verifier: negative tests prove each security check actually fires
# --------------------------------------------------------------------------------------
def _blank_pdf(path: Path, *, javascript: str | None = None) -> Path:
    from pypdf import PdfWriter
    from pypdf.generic import DictionaryObject, NameObject, TextStringObject

    writer = PdfWriter()
    writer.add_blank_page(595, 842)
    if javascript:
        # Classic malicious-PDF shape: a JavaScript action that runs when the file is opened.
        action = DictionaryObject(
            {NameObject("/S"): NameObject("/JavaScript"), NameObject("/JS"): TextStringObject(javascript)}
        )
        writer.root_object[NameObject("/OpenAction")] = action
    with path.open("wb") as fh:
        writer.write(fh)
    return path


def test_verifier_accepts_a_clean_pdf(tmp_path: Path) -> None:
    report = vs.Report()
    vs._check_pdf_security(_blank_pdf(tmp_path / "clean.pdf"), report)
    assert report.errors == []


def test_verifier_flags_pdf_javascript(tmp_path: Path) -> None:
    report = vs.Report()
    vs._check_pdf_security(_blank_pdf(tmp_path / "js.pdf", javascript="app.alert('x');"), report)
    assert any("/OpenAction" in e for e in report.errors)
    assert any("/JavaScript" in e for e in report.errors)


def test_verifier_flags_a_text_layer_in_the_scanned_pdf() -> None:
    report = vs.Report()
    vs._check_scanned_pdf(SAMPLES / "05_fizetesi_felszolitas.pdf", report)
    assert any("text layer" in e for e in report.errors)


def _rewrite_docx(
    src: Path, dst: Path, *, extra: dict[str, bytes] | None = None, patch: dict[str, tuple[bytes, bytes]] | None = None
) -> Path:
    with zipfile.ZipFile(src) as zin, zipfile.ZipFile(dst, "w", zipfile.ZIP_DEFLATED) as zout:
        for info in zin.infolist():
            data = zin.read(info.filename)
            if patch and info.filename in patch:
                old, new = patch[info.filename]
                assert old in data
                data = data.replace(old, new, 1)
            zout.writestr(info.filename, data)
        for name, data in (extra or {}).items():
            zout.writestr(name, data)
    return dst


def test_verifier_accepts_the_committed_docx_files() -> None:
    for name in ("02_atadas_atveteli_jegyzokonyv.docx", "04_levelezes.docx"):
        report = vs.Report()
        vs._check_docx_security(SAMPLES / name, report)
        assert report.errors == [], name


def test_verifier_flags_docx_external_relationship(tmp_path: Path) -> None:
    rel = (
        b'<Relationship Id="rIdX" Type="http://schemas.openxmlformats.org/officeDocument/2006/'
        b'relationships/attachedTemplate" Target="https://attacker.example/t.dotm" TargetMode="External"/>'
    )
    dst = _rewrite_docx(
        SAMPLES / "02_atadas_atveteli_jegyzokonyv.docx",
        tmp_path / "ext.docx",
        patch={"word/_rels/document.xml.rels": (b"</Relationships>", rel + b"</Relationships>")},
    )
    report = vs.Report()
    vs._check_docx_security(dst, report)
    assert any("external relationship" in e for e in report.errors)


def test_verifier_flags_docx_macro_part_and_zip_bomb_ratio(tmp_path: Path) -> None:
    dst = _rewrite_docx(
        SAMPLES / "04_levelezes.docx",
        tmp_path / "bad.docx",
        extra={"word/vbaProject.bin": b"\x00" * 64, "word/media/bomb.xml": b"0" * (5 * 1024 * 1024)},
    )
    report = vs.Report()
    vs._check_docx_security(dst, report)
    assert any("macro" in e for e in report.errors)
    assert any("compression ratio" in e for e in report.errors)


# --------------------------------------------------------------------------------------
# The committed samples
# --------------------------------------------------------------------------------------
def test_committed_samples_pass_every_check() -> None:
    report = vs.run_checks(SAMPLES)
    assert report.errors == []


def test_scanned_invoice_is_image_only() -> None:
    from pypdf import PdfReader

    reader = PdfReader(str(SAMPLES / "03_vegszamla_szkennelt.pdf"))
    assert len(reader.pages) == 1
    assert (reader.pages[0].extract_text() or "").strip() == ""


def test_manifest_sentences_are_where_the_manifest_says() -> None:
    """The integrator relies on page / paragraph locations to author grounded demo output."""
    import docx

    manifest = json.loads((SAMPLES / "manifest.json").read_text(encoding="utf-8"))
    assert [d["filename"] for d in manifest["documents"]] == manifest["upload_order"]
    for entry in manifest["documents"]:
        path = SAMPLES / entry["filename"]
        assert 6 <= len(entry["verbatim_sentences"]) <= 12
        if entry["kind"] == "pdf":
            pages = vs.pdf_pages_pypdf(path)
        elif entry["kind"] == "scanned_pdf":
            pages = [(SAMPLES / entry["ocr_ground_truth"]).read_text(encoding="utf-8")]
        else:
            document = docx.Document(str(path))
        for sentence, loc in zip(entry["verbatim_sentences"], entry["verbatim_locations"], strict=True):
            if entry["kind"] == "docx":
                if "paragraph_index" in loc:
                    assert sentence in document.paragraphs[loc["paragraph_index"]].text
                else:
                    assert sentence in document.tables[loc["table"]].rows[loc["row"]].cells[loc["col"]].text
            else:
                page_text = pages[loc["page"] - 1]
                assert vs.collapse_ws(sentence) in vs.collapse_ws(page_text)
                assert (sentence in page_text) == loc["exact_raw"]


def test_manifest_key_facts_match_the_single_source_of_truth() -> None:
    manifest = json.loads((SAMPLES / "manifest.json").read_text(encoding="utf-8"))
    by_name = {d["filename"]: d for d in manifest["documents"]}
    invoice = by_name["03_vegszamla_szkennelt.pdf"]["key_facts"]
    assert invoice["invoice_no"] == f.INVOICE_NO
    assert {a["amount"] for a in invoice["amounts"]} >= {f.FINAL_NET, f.FINAL_VAT, f.FINAL_GROSS}
    assert invoice["receipt_date"] is None
    assert manifest["case"]["client_name"] == f.VALLALKOZO.name
    assert {feat["id"] for feat in manifest["evidentiary_features"]} == {
        "plans_delivery_date_unproven",
        "no_written_extra_work_order",
        "defect_remediation_unproven",
        "invoice_receipt_date_unknown",
        "deadline_contradiction",
    }
    assert len(manifest["documents"]) == len(ms.DOCUMENTS) == 5


# --------------------------------------------------------------------------------------
# Reproducibility
# --------------------------------------------------------------------------------------
def test_docx_builds_are_byte_reproducible(tmp_path: Path) -> None:
    for builder in (dd.build_handover_protocol, dd.build_email_export):
        first, second = tmp_path / "a.docx", tmp_path / "b.docx"
        builder(first)
        builder(second)
        assert first.read_bytes() == second.read_bytes()
        with zipfile.ZipFile(first) as zf:
            assert not any(n.startswith("docProps/thumbnail") for n in zf.namelist())
            assert b"python-docx" in zf.read("docProps/app.xml")


def test_simulated_scan_is_deterministic_and_image_only(tmp_path: Path) -> None:
    from pypdf import PdfReader

    source = _blank_pdf(tmp_path / "page.pdf")
    outputs = []
    for name in ("s1.pdf", "s2.pdf"):
        out = tmp_path / name
        bs.simulate_scan(source, out, title="t", author="a", created=bs.datetime(2026, 7, 15, tzinfo=bs.UTC))
        outputs.append(out)
    assert outputs[0].read_bytes() == outputs[1].read_bytes()
    report = vs.Report()
    vs._check_scanned_pdf(outputs[0], report)
    assert report.errors == []
    assert (PdfReader(str(outputs[0])).pages[0].extract_text() or "") == ""


def test_samples_directory_contains_only_expected_top_level_files() -> None:
    names = {p.name for p in SAMPLES.iterdir() if p.is_file()}
    assert names == {s.filename for s in ms.DOCUMENTS} | {"manifest.json", "README.md"}
