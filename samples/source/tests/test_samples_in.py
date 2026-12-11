"""Tests for the Indian sample set, the Devanagari OCR proof fixtures and the fragmentation fixture (WP4).

Run from the repository root::

    python -m pytest samples/source/tests -q

They test real Hindi, English and Marathi documents: the committed ``samples/in`` files, ``samples/ocr-smoke`` and
``backend/tests/fixtures/ingestion/deva``. Like the HU tests they skip (rather than fail) when the generator
tooling is not installed (``VERDICTUM_SAMPLES_STRICT=1`` makes that an error, see ``conftest.py``), and they never
import ``verdictum`` (the samples tooling is independent of the app;
WP1b tests ``deva_fragmentation`` on the fixture).
"""

from __future__ import annotations

import json
import re
import sys
import unicodedata
import zipfile
from pathlib import Path

import pytest

pytest.importorskip("docx")
pytest.importorskip("pypdf")
pytest.importorskip("pypdfium2")
pytest.importorskip("numpy")
pytest.importorskip("PIL")

IN_SOURCE = Path(__file__).resolve().parents[1] / "in"
if str(IN_SOURCE) not in sys.path:
    sys.path.insert(0, str(IN_SOURCE))

import build_in as bi  # noqa: E402
import build_samples as bs  # noqa: E402
import case_facts_in as f  # noqa: E402
import docx_documents_in as ddi  # noqa: E402
import manifest_spec_in as ms  # noqa: E402
import ocr_smoke_sources as oss  # noqa: E402
import verify_in as vi  # noqa: E402
import verify_samples as vs  # noqa: E402

SAMPLES = Path(__file__).resolve().parents[2]
IN_DIR = SAMPLES / "in"
SMOKE_DIR = SAMPLES / "ocr-smoke"
FIXTURES = SAMPLES.parent / "backend" / "verdictum" / "ai" / "demo" / "fixtures"
DEVA = re.compile(r"[ऀ-ॿ]")


def _manifest() -> dict:
    return json.loads((IN_DIR / "manifest.json").read_text(encoding="utf-8"))


def _fixture(name: str) -> dict:
    return json.loads((FIXTURES / name).read_text(encoding="utf-8"))


# --------------------------------------------------------------------------------------
# Case facts (single source of truth)
# --------------------------------------------------------------------------------------
def test_money_and_calendar_facts_are_consistent() -> None:
    assert [inv.amount for inv in f.INVOICES] == [1_62_000, 1_48_500, 1_39_500]
    assert f.INVOICE_TOTAL == f.CHEQUE_AMOUNT == 4_50_000
    assert f.rupees(f.CHEQUE_AMOUNT) == "₹ 4,50,000/-"
    assert f.rupees_in_words(f.CHEQUE_AMOUNT) == "Rupees Four Lakh Fifty Thousand only"
    assert f.PAYMENT_DEADLINE.isoformat() == "2026-09-29" and f.CAUSE_OF_ACTION.isoformat() == "2026-09-30"
    assert (f.NOTICE_DATE - f.MEMO_RECEIVED).days <= 30  # s.138(b)
    assert f.COMPLAINT_LAST_DATE_CONSERVATIVE.isoformat() == "2026-10-29"
    assert f.COMPLAINT_LAST_DATE_LATER.isoformat() == "2026-10-30"


@pytest.mark.parametrize(
    ("number", "grouped"),
    [(0, "0"), (999, "999"), (1000, "1,000"), (50_000, "50,000"), (1_62_000, "1,62,000"), (1_23_45_678, "1,23,45,678")],
)
def test_indian_digit_grouping(number: int, grouped: str) -> None:
    assert f.in_number(number) == grouped


@pytest.mark.parametrize(
    ("number", "words"),
    [
        (1, "One"),
        (21, "Twenty-One"),
        (1_000, "One Thousand"),
        (50_000, "Fifty Thousand"),
        (4_50_000, "Four Lakh Fifty Thousand"),
        (1_02_00_101, "One Crore Two Lakh One Hundred One"),
    ],
)
def test_english_number_words_use_the_indian_system(number: int, words: str) -> None:
    assert f.en_indian_words(number) == words


def test_devanagari_digit_conversion_and_dates() -> None:
    assert f.deva_digits(f.dmy(f.RECEIPT_DATE)) == "२४.०७.२०२६"
    assert f.deva_digits(f.CHEQUE_NO) == "००४५१२"
    assert vi.fold_digits("धनादेश क्रमांक ००४५१२") == "धनादेश क्रमांक 004512"


def test_every_source_string_is_nfc_and_the_notices_are_in_three_languages() -> None:
    assert all(unicodedata.is_normalized("NFC", s) for s in f.all_source_strings())
    assert f.FICTION_NOTICE == {
        "en": "Fictional sample document – Verdictum demo",
        "hi": "काल्पनिक नमूना दस्तावेज़ – Verdictum डेमो",
        "mr": "काल्पनिक नमुना दस्तऐवज – Verdictum डेमो",
    }


def test_marathi_ends_sentences_with_the_full_stop_and_hindi_with_the_danda() -> None:
    """Product owner, 2026-10-21: modern Marathi uses "." (as English), Hindi the danda "।"."""
    marathi = f.marathi_source_strings()
    assert len(marathi) > 40
    # Derived from the module: every *_MR constant and every Name, also the ones without a sentence end.
    assert {f.REPLY_SALUTATION_MR, f.REPLY_REF_MR, f.DRAWER.mr, *f.REPLY_SIGNATURE_MR} <= set(marathi)
    assert set(f.reply_sentences_mr()) | set(f.FRAGMENTATION_PARAGRAPHS_MR) <= set(marathi)
    assert not [s for s in (*marathi, *oss.MR_LINES) if any(ch in s for ch in f.DANDAS)]
    assert all(s.endswith(".") for s in f.reply_sentences_mr())
    assert all(s.endswith("।") for s in f.RECEIPT_SENTENCES_HI)
    hindi_sentences = [line for line in oss.HI_LINES[1:-1] if not line.isascii()]
    assert hindi_sentences and all(line.endswith("।") for line in hindi_sentences)
    marathi_sentences = [line for line in oss.MR_LINES[1:-1] if not line.isascii()]
    assert marathi_sentences and all(line.endswith(".") for line in marathi_sentences)
    report = vs.Report()
    vi._check_sentence_ends("mr.txt", "हे खरे आहे। पुढे.", "mr", report)
    vi._check_sentence_ends("hi.txt", "यह सही है.", "hi", report)
    assert len(report.errors) == 2  # both rules fire


def test_demo_firm_follows_the_collision_checked_names() -> None:
    assert f.DEMO_FIRM["name"] == f.LAW_FIRM.en
    assert f.DEMO_FIRM["slug"] == "deshpande-advocates"
    users = f.DEMO_FIRM["users"]
    assert isinstance(users, tuple)
    assert {u["locale"] for u in users} == {"en", "hi", "mr"}
    assert all(str(u["email"]).endswith("@deshpande-advocates.example") for u in users)
    assert "(fictional)" in f.DRAWEE_BANK.en and "(fictional)" in f.COLLECTING_BANK.en
    assert "(fictional)" in f.SITE.en and "(fictional)" in f.CONSUMER_CASE_DEFENDANT
    assert f.CASE_TITLE == "Mulshi Valley Building Supplies Pvt. Ltd. v. Vikram Kulkarni (Cheque No. 004512)"


# --------------------------------------------------------------------------------------
# Fictional identifiers: negative tests prove each rule fires, positive controls prove the validators work
# --------------------------------------------------------------------------------------
def test_fictional_identifiers_fail_the_real_checks() -> None:
    for gstin, pan in ((f.CLIENT_GSTIN, f.CLIENT_PAN), (f.DRAWER_GSTIN, f.DRAWER_PAN)):
        assert gstin[2:12] == pan and pan[3] == "X"
        assert not vi.gstin_check_ok(gstin)
        assert not vi.pan_holder_type_ok(pan)
    assert f.DRAWEE_IFSC.startswith("FICT") and f.COLLECTING_IFSC.startswith("FICT")
    assert f.CLIENT_ACCOUNT.endswith("(fictional)") and f.DRAWER_ACCOUNT.endswith("(fictional)")
    assert f.PIN_CODE == "411000"


def test_gstin_validator_accepts_a_correct_check_character() -> None:
    first14 = "27AAPCM4821Q1Z"
    assert vi.gstin_check_ok(first14 + vi.gstin_check_char(first14))
    assert vi.pan_holder_type_ok("AAPCM4821Q")


@pytest.mark.parametrize(
    ("text", "needle"),
    [
        ("Aadhaar 1234 5678 9012", "12-digit"),
        ("ref १२३४५६७८९०१२", "12-digit"),
        ("call +91 98765 43210 or 9876543210", "phone"),
        ("mail x@real-firm.com", "non-.example e-mail"),
        ("IFSC SBIN0001234", "FICT"),
        ("account No. 1234567890 with the bank", "(fictional)"),
        ("Baner Road, Pune – 411045", "PIN code"),
        ("GSTIN 27AAPCM4821Q1Z" + vi.gstin_check_char("27AAPCM4821Q1Z"), "passes the real check"),
        ("PAN AAPCM4821Q", "invalid 4th character"),
    ],
)
def test_identifier_rules_fire(text: str, needle: str) -> None:
    report = vs.Report()
    vi.check_identifiers(text, report)
    assert any(needle in e for e in report.errors), report.errors


def test_identifier_rules_accept_the_sample_values() -> None:
    report = vs.Report()
    vi.check_identifiers("\n".join(f.all_source_strings()), report)
    assert report.errors == []


# --------------------------------------------------------------------------------------
# Generator pieces (HU behaviour unchanged)
# --------------------------------------------------------------------------------------
def test_in_nowrap_rule_protects_amounts_dates_cheque_numbers_and_slashed_tokens() -> None:
    html_in = "<p>for ₹ 4,50,000/- dated 10.08.2026, Cheque No. 004512, invoice MV/2026-27/0411</p>"
    out = bs._protect_line_breaks(html_in, bs.NOWRAP_IN_RE)
    for token in ("₹ 4,50,000/-", "10.08.2026", "No. 004512", "MV/2026-27/0411"):
        assert f'<span class="nw">{token}</span>' in out
    for amount in ("₹ 50,000", "₹4,50,000", "₹ 1,23,45,678/-", "Rs. 999"):
        assert (
            bs._protect_line_breaks(f"<p>a {amount} b</p>", bs.NOWRAP_IN_RE)
            == f'<p>a <span class="nw">{amount}</span> b</p>'
        )
    deva = bs._protect_line_breaks("<p>रु. ४,५०,०००/- दि. १४.०९.२०२६</p>", bs.NOWRAP_IN_RE)
    assert '<span class="nw">रु. ४,५०,०००/-</span>' not in deva  # "रु." is not "Rs."; the date still is
    assert '<span class="nw">१४.०९.२०२६</span>' in deva
    # The HU default pattern is untouched and does not know the IN rule.
    assert bs._protect_line_breaks(html_in) == bs._protect_line_breaks(html_in, bs._NOWRAP_RE)
    assert "₹ 4,50,000/-</span>" not in bs._protect_line_breaks(html_in)


@pytest.mark.parametrize(
    "template", ["01_legal_notice_s138_en.html", "03_cheque_return_memo.html", "deva_text_layer_mr.html"]
)
def test_in_templates_render_offline_with_every_placeholder(template: str) -> None:
    html = bi.render(template, "/* fonts */")
    assert "default-src 'none'" in html and "{{" not in html and "}}" not in html
    assert "font-variant-ligatures: none" not in (IN_SOURCE / "templates" / "base_in.css").read_text(encoding="utf-8")
    assert bi.FONT_FACE_PLACEHOLDER not in html and "Nirmala" not in html
    if template != "01_legal_notice_s138_en.html":  # Devanagari pages get the inlined Noto font, nothing else
        assert "/* fonts */" in html and "font-src data:" in html


def test_devanagari_font_files_must_match_the_pinned_release(tmp_path: Path) -> None:
    with pytest.raises(SystemExit, match="not found"):
        bi.devanagari_font_face(tmp_path)
    for name in bi.DEVANAGARI_FONT_FILES:
        (tmp_path / name).write_bytes(b"not the release file")
    with pytest.raises(SystemExit, match="SHA-256"):
        bi.devanagari_font_face(tmp_path)


def test_ocr_smoke_template_has_one_paragraph_per_source_line() -> None:
    for fixture in oss.FIXTURES:
        html = bi.render("ocr_smoke.html", "", bi.smoke_values(fixture))
        assert html.count('<p class="line') == len(fixture.lines) == 15
        assert f'lang="{fixture.content_language}"' in html


def test_simulate_scan_defaults_are_the_hungarian_values(tmp_path: Path) -> None:
    source = tmp_path / "page.pdf"
    from pypdf import PdfWriter

    writer = PdfWriter()
    writer.add_blank_page(595, 842)
    with source.open("wb") as fh:
        writer.write(fh)
    created = bs.datetime(2026, 7, 15, tzinfo=bs.UTC)
    implicit, explicit, indian = tmp_path / "a.pdf", tmp_path / "b.pdf", tmp_path / "c.pdf"
    bs.simulate_scan(source, implicit, title="t", author="a", created=created)
    bs.simulate_scan(
        source,
        explicit,
        title="t",
        author="a",
        created=created,
        dpi=250,
        rotation_deg=0.6,
        blur=0.55,
        noise_seed=20260715,
        noise_level=1.0,
        jpeg_quality=80,
        ink_spread=0,
    )
    assert implicit.read_bytes() == explicit.read_bytes()
    params = bi.MEMO_SCAN
    bs.simulate_scan(
        source,
        indian,
        title="t",
        author="a",
        created=created,
        dpi=params.dpi,
        rotation_deg=params.rotation_deg,
        blur=params.blur,
        noise_seed=params.noise_seed,
        noise_level=params.noise_level,
        jpeg_quality=params.jpeg_quality,
        subject=f.FICTION_NOTICE["mr"],
    )
    report = vs.Report()
    vi.check_image_only_pdf(indian, report, vi.MEMO_DPI_RANGE)
    assert report.errors == []


def test_simulate_scan_ink_spread_thickens_the_strokes(tmp_path: Path) -> None:
    """mr_inkspread (OB-33): ink_spread=n darkens n more pixels around every stroke; 0 changes nothing."""
    import numpy as np
    import pypdfium2 as pdfium
    from PIL import Image, ImageDraw

    page = Image.new("L", (595, 842), 255)
    ImageDraw.Draw(page).rectangle((100, 100, 495, 104), fill=0)
    source = tmp_path / "line.pdf"
    page.save(source, "PDF", resolution=72.0)
    created = bs.datetime(2026, 12, 11, tzinfo=bs.UTC)

    def dark_pixels(spread: int) -> int:
        out = tmp_path / f"spread{spread}.pdf"
        bs.simulate_scan(source, out, title="t", author="a", created=created, dpi=200, ink_spread=spread)
        image = pdfium.PdfDocument(str(out))[0].render(scale=200 / 72, grayscale=True).to_pil()
        return int((np.asarray(image) < 128).sum())

    thin, thick, thicker = dark_pixels(0), dark_pixels(1), dark_pixels(2)
    assert 0 < thin < thick < thicker


def test_docx_builds_are_byte_reproducible_and_tagged_for_devanagari(tmp_path: Path) -> None:
    for builder, bidi in (
        (ddi.build_delivery_receipt, "hi-IN"),
        (ddi.build_reply_notice, "mr-IN"),
        (ddi.build_statement_of_account, "hi-IN"),
    ):
        first, second = tmp_path / "a.docx", tmp_path / "b.docx"
        builder(first)
        builder(second)
        assert first.read_bytes() == second.read_bytes()
        with zipfile.ZipFile(first) as zf:
            styles = zf.read("word/styles.xml").decode("utf-8")
            assert f'w:cs="{ddi.DEVANAGARI_FONT}"' in styles and ddi.DEVANAGARI_FONT == "Noto Serif Devanagari"
            assert f'w:bidi="{bidi}"' in styles and 'w:val="en-IN"' in styles
            assert "Nirmala" not in styles
            assert not any(n.startswith("docProps/thumbnail") for n in zf.namelist())
        report = vs.Report()
        vs._check_docx_security(first, report)
        assert report.errors == []


# --------------------------------------------------------------------------------------
# The committed Indian samples (real Hindi, English and Marathi documents)
# --------------------------------------------------------------------------------------
def test_committed_in_samples_pass_every_check() -> None:
    report = vi.run_checks_in(IN_DIR)
    assert report.errors == []


def test_committed_ocr_smoke_fixtures_pass_every_check() -> None:
    report = vi.run_checks_ocr_smoke(SMOKE_DIR)
    assert report.errors == []


def test_verify_samples_set_option_runs_the_in_checks() -> None:
    assert vs.main(["--set", "in"]) == 0
    assert vs.main(["--set", "ocr-smoke"]) == 0


def test_in_directory_contains_only_expected_files() -> None:
    names = {p.name for p in IN_DIR.iterdir() if p.is_file()}
    assert names == set(ms.UPLOAD_ORDER) | {"manifest.json", "README.md"}


def test_manifest_describes_the_indian_case() -> None:
    manifest = _manifest()
    case = manifest["case"]
    assert case["legal_profile"] == "in" and case["content_language"] == "en"
    assert case["suggested_case_type"] == "cheque_dishonour" and case["suggested_procedural_stage"] == "pre_litigation"
    assert case["suggested_reference_no"] == "DA/2026/0138"
    assert case["amount_in_dispute"] == {"amount": 450000, "currency": "INR", "text": "₹ 4,50,000/-"}
    assert set(manifest["notice"]) == {"en", "hi", "mr"}
    assert [d["content_language"] for d in manifest["documents"]] == ["en", "hi", "mr", "mr", "en"]
    assert [d["kind"] for d in manifest["documents"]] == ["pdf", "docx", "scanned_pdf", "docx", "docx"]
    assert manifest["upload_order"] == [d["filename"] for d in manifest["documents"]]
    assert len(manifest["evidentiary_features"]) == 8
    for doc in manifest["documents"]:
        for amount in doc["key_facts"].get("amounts", []):
            assert amount["currency"] == "INR"
    # Devanagari is embedded only in Noto Serif Devanagari (SIL OFL 1.1), pinned by SHA-256; no proprietary font.
    fonts = manifest["generator"]["tool_versions"]["embedded_fonts"]
    for label, names in fonts.items():
        assert not any(marker in name for name in names for marker in bi.PROPRIETARY_FONT_MARKERS), label
        if not label.startswith("01_"):
            assert any(name.startswith("NotoSerifDevanagari") for name in names), label
    font = manifest["generator"]["devanagari_font"]
    assert (font["family"], font["source"]) == (bi.DEVANAGARI_FONT_FAMILY, bi.DEVANAGARI_FONT_SOURCE)
    assert font["sha256"] == {name: sha for name, (_, sha) in bi.DEVANAGARI_FONT_FILES.items()}


def test_manifest_sentences_are_where_the_manifest_says() -> None:
    """The integrator relies on page / paragraph / cell locations to author grounded demo output."""
    import docx

    for entry in _manifest()["documents"]:
        path = IN_DIR / entry["filename"]
        assert 6 <= len(entry["verbatim_sentences"]) <= 12
        if entry["kind"] == "pdf":
            pages = vs.pdf_pages_pdfium(path)
        elif entry["kind"] == "scanned_pdf":
            lines = (SAMPLES / entry["ocr_ground_truth"]).read_text(encoding="utf-8").splitlines()
        else:
            document = docx.Document(str(path))
        for sentence, loc in zip(entry["verbatim_sentences"], entry["verbatim_locations"], strict=True):
            if entry["kind"] == "docx":
                if "paragraph_index" in loc:
                    assert sentence in document.paragraphs[loc["paragraph_index"]].text
                else:
                    assert sentence in document.tables[loc["table"]].rows[loc["row"]].cells[loc["col"]].text
            elif entry["kind"] == "pdf":
                assert vs.collapse_ws(sentence) in vs.collapse_ws(pages[loc["page"] - 1])
            else:
                assert any(sentence in line for line in lines)


def test_documents_carry_the_language_features_the_design_needs() -> None:
    receipt = "\n".join(vi.extract_units(ms.DOCUMENTS[1]))
    reply = "\n".join(vi.extract_units(ms.DOCUMENTS[3]))
    statement = "\n".join(vi.extract_units(ms.DOCUMENTS[4]))
    notice = "\n".join(vi.extract_units(ms.DOCUMENTS[0]))
    # Hindi receipt: Devanagari digits next to Latin invoice numbers and amounts, the quality sentence.
    for needle in ("दिनांक २४.०७.२०२६", "बिल क्रमांक MV/2026-27/0426", "₹4,50,000", "अच्छी हालत में", "पावती"):
        assert needle in receipt
    # Marathi reply: negations, Devanagari digits, abbreviations, full-stop sentence ends (no danda).
    for needle in ("नाही", "नव्हता.", "धनादेश क्रमांक ००४५१२", "दिनांक १४.०९.२०२६", "दि.", "रु.", "क्र.", "ॲड."):
        assert needle in reply
    assert "।" not in reply and "॥" not in reply
    assert "।" in receipt  # the Hindi receipt keeps the danda
    assert "No cash receipt recorded" in statement and DEVA.search(statement) is None
    assert "cheque" in notice and DEVA.search(notice) is None
    assert unicodedata.is_normalized("NFC", receipt) and unicodedata.is_normalized("NFC", reply)


def test_fictional_notice_on_every_pdf_page_and_in_every_docx() -> None:
    for page in vs.pdf_pages_pdfium(IN_DIR / "01_legal_notice_s138_en.pdf"):
        assert f.FICTION_NOTICE["en"] in vs.collapse_ws(page)
    for spec in ms.DOCUMENTS:
        if spec.kind != "docx":
            continue
        footer = "\n".join(vi.docx_header_footer_texts(IN_DIR / spec.filename))
        body = "\n".join(vi.extract_units(spec))
        assert f.FICTION_NOTICE[spec.content_language] in footer
        assert f.FICTION_NOTICE[spec.content_language] in body
    assert f.FICTION_NOTICE["mr"] in vi.memo_ground_truth_text()


def test_scanned_memo_is_image_only_at_300_dpi() -> None:
    report = vs.Report()
    vi.check_image_only_pdf(IN_DIR / "03_cheque_return_memo_scanned.pdf", report, (280, 320))
    assert report.errors == []
    assert any("300 DPI" in line for line in report.info)


# --------------------------------------------------------------------------------------
# OCR proof fixtures
# --------------------------------------------------------------------------------------
def test_ocr_smoke_manifest_has_the_phase_2_thresholds() -> None:
    manifest = json.loads((SMOKE_DIR / "manifest.json").read_text(encoding="utf-8"))
    assert manifest["schema_version"] == 1
    entries = manifest["fixtures"]
    assert [e["file"] for e in entries] == ["hi_clean.pdf", "mr_clean.pdf", "mr_degraded.pdf", "mr_inkspread.pdf"]
    assert [e["content_language"] for e in entries] == ["hi", "mr", "mr", "mr"]
    assert [e["target_cer"] for e in entries] == [0.05, 0.05, None, 0.05]
    # Set from one measurement in the api image (WP11, 2026-10-27; samples/ocr-smoke/README.md); hi_clean's
    # tokens since the image reads Hindi with the Devanagari model (OB-1, 2026-11-03); mr_inkspread's on
    # 2026-12-11 with the Marathi cross-check (OB-33). The generator keeps them for a page whose bytes do not
    # change and writes the phase-1 values (null, false) for a new or changed page: measure and set them then.
    assert [(e["max_cer"], e["enforce_must_contain"]) for e in entries] == [
        (0.03, True),
        (0.03, True),
        (None, False),
        (0.04, True),
    ]
    assert all(f.CHEQUE_NO in e["must_contain"] for e in entries[:3])
    # mr_inkspread's tokens: three व words the main reading gets wrong, then three words with a real ब.
    assert entries[3]["must_contain"] == ["पावती", "वाहनाची", "सुनावणीचे", "जबाब", "थकबाकी", "बोजा"]


def test_build_ocr_smoke_keeps_the_thresholds_of_an_unchanged_page(tmp_path: Path) -> None:
    entry = {"file": "mr_clean.pdf", "sha256": "ab" * 32, "max_cer": 0.03, "enforce_must_contain": True}
    (tmp_path / "manifest.json").write_text(json.dumps({"schema_version": 1, "fixtures": [entry]}), encoding="utf-8")
    assert bi._committed_smoke_thresholds(tmp_path) == {("mr_clean.pdf", "ab" * 32): (0.03, True)}
    assert bi._committed_smoke_thresholds(tmp_path / "missing") == {}


@pytest.mark.parametrize("fixture", oss.FIXTURES, ids=lambda fx: fx.stem)
def test_ocr_ground_truth_is_the_nfc_source_strings(fixture: oss.SmokeFixture) -> None:
    text = vi.read_text_lf(SMOKE_DIR / fixture.ground_truth)
    assert text == fixture.ground_truth_text() and unicodedata.is_normalized("NFC", text)
    assert text.splitlines()[-1] == f.FICTION_NOTICE[fixture.content_language]
    assert vi.devanagari_share(text) >= 0.6 and vi.letters(text) >= 200
    report = vs.Report()
    vi.check_image_only_pdf(SMOKE_DIR / fixture.pdf, report, fixture.dpi_range)
    assert report.errors == []
    if fixture.stem == "mr_inkspread":
        # OB-33: a page about one letter confusion, not the script coverage of the cheque pages: many व, some
        # words with a real ब, Marathi full stops, 12 pt with spread ink.
        assert text.count("व") >= 50 and text.count("ब") >= 8
        assert "।" not in text and "॥" not in text
        assert fixture.body_pt == 12.0 and fixture.scan.ink_spread == 2
        return
    assert fixture.body_pt == oss.BODY_FONT_PT and fixture.scan.ink_spread == 0
    for needle in ("क्ष", "त्र", "द्ध", "र्य", "₹"):
        assert needle in text
    if fixture.content_language == "hi":
        assert "।" in text  # Hindi sentences end with the danda
    else:
        assert "।" not in text and "॥" not in text  # Marathi sentences end with the full stop
    assert "़" in text  # a nukta letter (NFC keeps क़ ख़ ग़ ज़ ड़ ढ़ फ़ य़ decomposed)
    assert any(line.isascii() for line in text.splitlines())  # one English line


def test_fold_search_mirror_matches_the_design_table() -> None:
    assert vi.fold_search("००४५१२ । ॥") == "004512    "
    assert vi.fold_search("बँक") == "बंक"
    assert vi.fold_search("ऩ ऱ ऴ") == "न र ळ"
    assert vi.fold_search("फ़ाइल") == "फाइल"


# --------------------------------------------------------------------------------------
# Fragmented-text-layer fixture (B-M1): only spacing differs, and the defect is present
# --------------------------------------------------------------------------------------
def test_fragmentation_fixture_differs_from_its_source_by_spacing_only() -> None:
    source = vi.read_text_lf(vi.DEVA_FIXTURE_SOURCE)
    assert unicodedata.is_normalized("NFC", source)
    assert source == "\n".join(f.FRAGMENTATION_PARAGRAPHS_MR) + "\n"
    assert len(vi.devanagari_words(source)) >= 40 and f.FICTION_NOTICE["mr"] in source
    pages = vs.pdf_pages_pdfium(vi.DEVA_FIXTURE_PDF)
    assert len(pages) == 1
    layer = unicodedata.normalize("NFC", pages[0])
    assert vi.strip_ws(layer) == vi.strip_ws(source)
    assert layer.count(" ") - source.count(" ") >= 10  # the defect is present, so the fixture is meaningful
    assert vi.embedded_fonts(vi.DEVA_FIXTURE_PDF)  # a real text layer with an embedded font


# --------------------------------------------------------------------------------------
# Demo fixtures (backend/verdictum/ai/demo/fixtures/in_sample_case_*.json)
# --------------------------------------------------------------------------------------
def _sources(value: object) -> list[dict[str, str]]:
    found: list[dict[str, str]] = []
    if isinstance(value, dict):
        if set(value) == {"doc", "quote"}:
            return [value]  # type: ignore[list-item]
        for item in value.values():
            found.extend(_sources(item))
    elif isinstance(value, list):
        for item in value:
            found.extend(_sources(item))
    return found


def _normalize(text: str) -> str:
    """Close to ``verification.normalize_for_match`` for these quotes: NFKC, quotes unified, whitespace, case."""
    value = unicodedata.normalize("NFKC", text).translate(str.maketrans({"“": '"', "”": '"', "„": '"', "’": "'"}))
    return re.sub(r"\s+", " ", value).strip().casefold()


def test_every_fixture_quote_is_verbatim_in_docx_or_latin_pdf_extraction() -> None:
    units = {spec.filename: [_normalize(u) for u in vi.extract_units(spec)] for spec in ms.DOCUMENTS}
    sources = [s for name in ("facts", "issues", "evidence") for s in _sources(_fixture(f"in_sample_case_{name}.json"))]
    assert len(sources) >= 90
    for source in sources:
        spec = next(s for s in ms.DOCUMENTS if s.filename == source["doc"])
        assert spec.extractor in ("docx", "pdfium"), source  # never the scan, never a Devanagari text layer
        if spec.extractor == "pdfium":
            assert DEVA.search(source["quote"]) is None
        assert len(source["quote"]) <= 300
        assert any(_normalize(source["quote"]) in unit for unit in units[source["doc"]]), source
    assert {s["doc"] for s in sources} == {spec.filename for spec in ms.DOCUMENTS if spec.kind != "scanned_pdf"}
    assert any(DEVA.search(s["quote"]) for s in sources if s["doc"].endswith("_hi.docx"))
    assert any(DEVA.search(s["quote"]) for s in sources if s["doc"].endswith("_mr.docx"))


def test_documents_fixture_signatures_come_from_the_manifest() -> None:
    documents = _fixture("in_sample_case_documents.json")
    by_name = {d["filename"]: d for d in _manifest()["documents"]}
    assert documents["required"] == [n for n in ms.UPLOAD_ORDER if not n.startswith("03_")]
    for spec in documents["documents"]:
        assert spec["filename"] in by_name
        for signature in spec.get("signatures", []):
            assert any(signature in sentence for sentence in by_name[spec["filename"]]["verbatim_sentences"])
        if spec["filename"].startswith("03_"):
            assert spec["optional"] is True and spec["ocr_markers_all"] == [f.CHEQUE_NO]
            assert spec["ocr_markers_any"] == ["funds insufficient", "अपुरा निधी", "return memo", "परत ज्ञापन"]
            assert "missing_optional_notes" not in spec  # extra="forbid" on the documents fixture


def test_fixture_outputs_cover_the_case_brief() -> None:
    facts = _fixture("in_sample_case_facts.json")
    issues = _fixture("in_sample_case_issues.json")
    evidence = _fixture("in_sample_case_evidence.json")
    assert 3 <= len(facts["parties"]) <= 4 and len(facts["timeline"]) == 9 and len(facts["amounts"]) == 3
    assert set(facts["documents"]) == set(ms.UPLOAD_ORDER)
    assert {a["currency"] for a in facts["amounts"]} == {"INR"}
    assert len(issues["issues"]) == 6
    limitation = issues["issues"][3]
    assert "29.10.2026" in limitation["description"] and "30.10.2026" in limitation["description"]
    assert "to be verified" in limitation["description"]
    legal_basis = [basis for issue in issues["issues"] for basis in issue["legal_basis"]]
    assert all("verif" in basis for basis in legal_basis)
    missing = " ".join(m["description"] for m in evidence["missing_evidence"])
    for needle in ("tracking report", "original", "invoices", "authority"):
        assert needle in missing
    assert len(evidence["contradictions"]) >= 2
    notes = _fixture("in_sample_case_documents.json")["missing_optional_notes"]  # merged in by WP9 (Appendix C)
    assert list(notes) == ["03_cheque_return_memo_scanned.pdf"]
    prose = json.dumps([facts["case_summary"], issues["overall_assessment"]], ensure_ascii=False)
    assert DEVA.search(prose) is None  # output prose is English (the case language is en)
