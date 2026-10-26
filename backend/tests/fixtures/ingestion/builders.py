"""Builders for ingestion / document tests: generated PDFs, DOCX files, ZIP archives and a case "world".

Everything is generated in memory at test time (reportlab, Pillow, python-docx, zipfile). The two copied
samples (``01_vallalkozasi_szerzodes.pdf``, ``02_atadas_atveteli_jegyzokonyv.docx``) add Hungarian realism.
Hindi, Marathi and English realism comes from the committed Indian samples (``samples/in``), the OCR proof
fixtures (``samples/ocr-smoke``) and the Chrome-printed Marathi text-layer fixture (``deva/``). Pillow cannot
shape Devanagari, so generated image PDFs only carry Latin text; tests that need Devanagari OCR output fake
Tesseract or use the committed scans. A generated text layer can carry Devanagari (``unicode_text_pdf``, a
hand-written PDF with a ``/ToUnicode`` map). Legacy-font layers are generated too: Kruti Dev lines
(``LEGACY_FONT_LINES``) and Shree-Lipi lines encoded from the real sample sentences of
``samples/source/in/case_facts_in.py`` (``shree_lipi.py``), drawn as a plain text layer (``text_pdf``) or as
an invisible layer over a committed Devanagari scan (``image_with_text_layer_pdf``).
"""

from __future__ import annotations

import importlib.util
import io
import sys
import textwrap
import zipfile
from dataclasses import dataclass
from functools import cache
from pathlib import Path
from types import ModuleType
from typing import Any

import docx
import pypdfium2 as pdfium
from PIL import Image, ImageDraw, ImageFont
from reportlab.lib import pdfencrypt
from reportlab.lib.pagesizes import A4
from reportlab.lib.utils import ImageReader
from reportlab.pdfgen import canvas
from sqlalchemy.orm import Session

from tests.factories import make_case, make_firm, make_user
from tests.fixtures.ingestion import shree_lipi
from verdictum.models import Case, Firm, User
from verdictum.services.ingestion import PDFIUM_LOCK

FIXTURES_DIR = Path(__file__).resolve().parent
SAMPLE_PDF = FIXTURES_DIR / "01_vallalkozasi_szerzodes.pdf"
SAMPLE_DOCX = FIXTURES_DIR / "02_atadas_atveteli_jegyzokonyv.docx"
REPO_SAMPLES_DIR = Path(__file__).resolve().parents[4] / "samples"
IN_SAMPLES_DIR = REPO_SAMPLES_DIR / "in"
OCR_SMOKE_DIR = REPO_SAMPLES_DIR / "ocr-smoke"
# One Chrome-printed Marathi page whose PDFium text has spaces inside words, and the NFC source it was printed
# from (one line per paragraph).
DEVA_TEXT_LAYER_PDF = FIXTURES_DIR / "deva" / "deva_text_layer_mr.pdf"
DEVA_TEXT_LAYER_SOURCE = FIXTURES_DIR / "deva" / "deva_text_layer_mr.source.txt"
# The Indian samples by content language (samples/in/manifest.json).
IN_NOTICE_EN_PDF = IN_SAMPLES_DIR / "01_legal_notice_s138_en.pdf"
IN_RECEIPT_HI_DOCX = IN_SAMPLES_DIR / "02_delivery_receipt_hi.docx"
IN_MEMO_SCAN_PDF = IN_SAMPLES_DIR / "03_cheque_return_memo_scanned.pdf"
IN_REPLY_MR_DOCX = IN_SAMPLES_DIR / "04_reply_notice_mr.docx"
IN_STATEMENT_EN_DOCX = IN_SAMPLES_DIR / "05_statement_of_account_en.docx"
CASE_FACTS_IN = REPO_SAMPLES_DIR / "source" / "in" / "case_facts_in.py"

# Hindi text as a Kruti Dev style legacy font stores it: Devanagari glyphs on Latin code points. A text layer
# like this has no Devanagari letters and no English or Hungarian function words.
LEGACY_FONT_LINES: tuple[str, ...] = (
    "eSa] jkts'k ;kno] dYfir jsftMsalh lkbV ij dqyd.khZ daLV~D'kUl dk lkbV lqijokbtj gw¡A",
    'eSa iqf"V djrk gw¡ fd uhps nh xbZ rkfydk esa fy[kk lkjk eky lkbV ij izkIr gqvk gSA',
    "lkjk eky vPNh gkyr esa izkIr gqvk gS vkSj fdlh Hkh lkeku esa dksbZ deh ;k [kjkch ugha ikbZ xbZA",
    "LVhy vkSj lhesaV dh xq.koÙkk dh tk¡p eky mrkjrs le; lkbV ij gh dh xbZA",
)

PDF_MIME = "application/pdf"
DOCX_MIME = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"

CONTENT_TYPES_XML = (
    '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
    '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
    '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
    '<Default Extension="xml" ContentType="application/xml"/>'
    '<Override PartName="/word/document.xml" '
    'ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/>'
    "</Types>"
)
ROOT_RELS_XML = (
    '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
    '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
    '<Relationship Id="rId1" '
    'Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" '
    'Target="word/document.xml"/>'
    "</Relationships>"
)
W_NS = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"


# --------------------------------------------------------------------------- PDF
def text_pdf(pages: list[list[str]], *, encrypt: tuple[str, str] | None = None) -> bytes:
    """A text PDF (Helvetica, ASCII): one list of lines per page, drawn top-down."""
    buffer = io.BytesIO()
    encryption = None
    if encrypt is not None:
        encryption = pdfencrypt.StandardEncryption(encrypt[0], encrypt[1], canPrint=1)
    pdf = canvas.Canvas(buffer, pagesize=A4, encrypt=encryption)
    for lines in pages:
        y = 800
        for line in lines:
            pdf.drawString(56, y, line)
            y -= 14
        pdf.showPage()
    pdf.save()
    return buffer.getvalue()


def unicode_text_pdf(lines: list[str]) -> bytes:
    """A one-page PDF whose text layer is ``lines`` in any script, for example real Devanagari.

    reportlab's Helvetica cannot carry Devanagari, so this writes the PDF by hand: a simple font in which
    every distinct character of ``lines`` gets its own one-byte code, mapped back to that character by a
    ``/ToUnicode`` CMap. PDFium extracts the text exactly as given (no glyphs are drawn: there is no font
    file).
    """
    chars = sorted({ch for line in lines for ch in line} - {" "})
    if len(chars) > 0xFF - 0x20:
        raise ValueError("too many distinct characters for a one-byte code")
    code = {" ": 0x20} | {ch: 0x21 + index for index, ch in enumerate(chars)}
    entries = [f"<{code[ch]:02X}> <{ord(ch):04X}>" for ch in [" ", *chars]]
    bfchar = "".join(
        f"{len(part)} beginbfchar\n" + "\n".join(part) + "\nendbfchar\n"
        for part in (entries[start : start + 100] for start in range(0, len(entries), 100))
    )
    cmap = (
        "/CIDInit /ProcSet findresource begin\n12 dict begin\nbegincmap\n"
        "/CIDSystemInfo << /Registry (Adobe) /Ordering (UCS) /Supplement 0 >> def\n"
        "/CMapName /Adobe-Identity-UCS def\n/CMapType 2 def\n"
        "1 begincodespacerange\n<00> <FF>\nendcodespacerange\n"
        f"{bfchar}endcmap\nCMapName currentdict /CMap defineresource pop\nend\nend\n"
    ).encode("ascii")
    shows = "\n0 -16 Td\n".join("<" + "".join(f"{code[ch]:02X}" for ch in line) + "> Tj" for line in lines)
    content = f"BT\n/F1 11 Tf\n56 800 Td\n{shows}\nET".encode("ascii")
    widths = " ".join(["278"] + ["500"] * len(chars))
    # 5.5 pt per character at 11 pt: the page is made wide enough, PDFium drops text outside the page.
    page_width = max(595, 112 + 6 * max((len(line) for line in lines), default=0))
    font = (
        f"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /FirstChar 32 /LastChar {0x20 + len(chars)} "
        f"/Widths [{widths}] /ToUnicode 6 0 R >>"
    )
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 %d 842] /Resources << /Font << /F1 4 0 R >> >> "
        b"/Contents 5 0 R >>" % page_width,
        font.encode("ascii"),
        b"<< /Length %d >>\nstream\n%b\nendstream" % (len(content), content),
        b"<< /Length %d >>\nstream\n%b\nendstream" % (len(cmap), cmap),
    ]
    out = bytearray(b"%PDF-1.4\n")
    offsets: list[int] = []
    for number, body in enumerate(objects, start=1):
        offsets.append(len(out))
        out += b"%d 0 obj\n%b\nendobj\n" % (number, body)
    xref = len(out)
    out += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objects) + 1)
    out += b"".join(b"%010d 00000 n \n" % offset for offset in offsets)
    out += b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (len(objects) + 1, xref)
    return bytes(out)


@cache
def in_case_facts() -> ModuleType:
    """``samples/source/in/case_facts_in.py``: the real Hindi and Marathi sentences of the Indian samples."""
    name = "_verdictum_ingestion_test_case_facts_in"
    spec = importlib.util.spec_from_file_location(name, CASE_FACTS_IN)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module  # dataclasses resolve their module while the file executes
    spec.loader.exec_module(module)
    return module


def shree_lipi_sentences(language: str) -> tuple[str, ...]:
    """Real sentences of the Indian samples for Shree-Lipi fixtures: the first eight sentences of the Marathi
    reply (04) without an eyelash ra, or the Hindi receipt (02) without the rupee sign (the encoder knows
    neither)."""
    facts = in_case_facts()
    if language == "mr":
        return tuple(s for s in facts.reply_sentences_mr() if "ऱ" not in s)[:8]
    return tuple(s for s in facts.RECEIPT_SENTENCES_HI if "₹" not in s)


def shree_lipi_lines(sentences: tuple[str, ...] | list[str], *, width: int = 80) -> list[str]:
    """``sentences`` as a Shree-Lipi text layer (``shree_lipi.encode``), wrapped at ``width`` characters so
    every line stays on an A4 page in :func:`text_pdf`."""
    lines: list[str] = []
    for sentence in sentences:
        lines.extend(textwrap.wrap(shree_lipi.encode(sentence), width=width))
    return lines


def image_with_text_layer_pdf(image: Image.Image, lines: list[str], *, dpi: int) -> bytes:
    """A one-page PDF that shows ``image`` (``dpi`` sets the page size) and carries ``lines`` as an invisible
    text layer (text render mode 3, as in an OCR'd scan): PDFium extracts the lines, a render shows only the
    image. Used for a page whose visible glyphs are Devanagari while its text layer holds legacy-font codes
    (Windows-1252 characters: reportlab's Helvetica)."""
    buffer = io.BytesIO()
    width, height = image.width * 72 / dpi, image.height * 72 / dpi
    pdf = canvas.Canvas(buffer, pagesize=(width, height))
    pdf.drawImage(ImageReader(image), 0, 0, width=width, height=height)
    text = pdf.beginText(56, height - 72)
    text.setTextRenderMode(3)
    text.setFont("Helvetica", 11)
    for line in lines:
        text.textLine(line)
    pdf.drawText(text)
    pdf.showPage()
    pdf.save()
    return buffer.getvalue()


def render_pdf_page(data: bytes, *, dpi: int = 300) -> Image.Image:
    """Page 1 of the PDF ``data``, rendered in grayscale at ``dpi``."""
    with PDFIUM_LOCK:
        pdf = pdfium.PdfDocument(data)
        try:
            page = pdf[0]
            try:
                bitmap = page.render(scale=dpi / 72, grayscale=True)
                try:
                    image: Image.Image = bitmap.to_pil().convert("L")  # a copy: the bitmap is freed below
                finally:
                    bitmap.close()
            finally:
                page.close()
        finally:
            pdf.close()
    return image


def image_pdf(page_texts: list[str]) -> bytes:
    """An image-only PDF (no text layer): each page is a rendered bitmap of ``page_texts[i]``."""
    images: list[Image.Image] = []
    font = ImageFont.load_default()
    for text in page_texts:
        image = Image.new("L", (1240, 1754), color=255)
        draw = ImageDraw.Draw(image)
        y = 120
        for line in text.splitlines():
            draw.text((100, y), line, fill=0, font=font)
            y += 30
        images.append(image)
    buffer = io.BytesIO()
    images[0].save(buffer, format="PDF", resolution=150, save_all=True, append_images=images[1:])
    return buffer.getvalue()


# --------------------------------------------------------------------------- DOCX / ZIP
def docx_bytes(blocks: list[str | list[list[str]]]) -> bytes:
    """A DOCX: ``str`` entries become paragraphs, ``list[list[str]]`` entries become tables."""
    document = docx.Document()
    for block in blocks:
        if isinstance(block, str):
            document.add_paragraph(block)
        else:
            table = document.add_table(rows=len(block), cols=len(block[0]))
            for r, row in enumerate(block):
                for c, value in enumerate(row):
                    table.cell(r, c).text = value
    buffer = io.BytesIO()
    document.save(buffer)
    return buffer.getvalue()


def document_xml(body_xml: str) -> str:
    return (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        f'<w:document xmlns:w="{W_NS}" '
        'xmlns:mc="http://schemas.openxmlformats.org/markup-compatibility/2006">'
        f"<w:body>{body_xml}</w:body></w:document>"
    )


def minimal_docx_entries(
    body_xml: str = "<w:p><w:r><w:t>Teszt bekezdés.</w:t></w:r></w:p>",
) -> dict[str, bytes]:
    """The parts of a minimal, valid DOCX package (customise to craft malicious variants)."""
    return {
        "[Content_Types].xml": CONTENT_TYPES_XML.encode(),
        "_rels/.rels": ROOT_RELS_XML.encode(),
        "word/document.xml": document_xml(body_xml).encode(),
    }


def zip_bytes(
    entries: dict[str, bytes] | list[tuple[str, bytes]], *, compression: int = zipfile.ZIP_DEFLATED
) -> bytes:
    buffer = io.BytesIO()
    items = entries.items() if isinstance(entries, dict) else entries
    with zipfile.ZipFile(buffer, "w", compression=compression) as archive:
        for name, data in items:
            info = zipfile.ZipInfo(name, date_time=(2026, 1, 1, 0, 0, 0))
            info.compress_type = compression
            archive.writestr(info, data)
    return buffer.getvalue()


# --------------------------------------------------------------------------- world
@dataclass
class World:
    """One firm with a case and users in every relevant position, plus a user of another firm."""

    firm: Firm
    other_firm: Firm
    owner: User  # firm lawyer, case owner
    editor: User  # firm assistant, case editor
    viewer: User  # firm lawyer, case viewer
    admin: User  # firm admin, NOT a member
    stranger: User  # firm lawyer, not a member
    outsider: User  # admin of another firm
    case: Case


_WORLD_PEOPLE: dict[str, tuple[str, ...]] = {
    "hu": (
        "Dr. Tulajdonos Anna",
        "Szerkesztő Béla",
        "Olvasó Csilla",
        "Admin Dénes",
        "Kívülálló Elek",
        "Idegen Ferenc",
    ),
    "in": (
        "Adv. Meera Deshpande",
        "Rohit Patil",
        "Adv. Sneha Joshi",
        "Admin Kavita Rao",
        "Adv. Arjun Nair",
        "Outsider Farhan Shaikh",
    ),
}
_WORLD_CASE_TITLES = {
    "hu": "Építő-Mester Kft. kontra Lakóház Beruházó Zrt.",
    "in": "Mulshi Valley Building Supplies Pvt. Ltd. v. Vikram Kulkarni (Cheque No. 004512)",
}


def make_world(db: Session, *, legal_profile: str = "hu", **case_fields: Any) -> World:
    """The world of a firm of ``legal_profile`` (``hu`` or ``in``); ``case_fields`` go to ``make_case``
    (for example ``content_language``)."""
    firm = make_firm(db, legal_profile=legal_profile)
    other_firm = make_firm(db, legal_profile=legal_profile)
    owner_name, editor_name, viewer_name, admin_name, stranger_name, outsider_name = _WORLD_PEOPLE[
        legal_profile
    ]
    owner = make_user(db, firm, role="lawyer", full_name=owner_name)
    editor = make_user(db, firm, role="assistant", full_name=editor_name)
    viewer = make_user(db, firm, role="lawyer", full_name=viewer_name)
    admin = make_user(db, firm, role="admin", full_name=admin_name)
    stranger = make_user(db, firm, role="lawyer", full_name=stranger_name)
    outsider = make_user(db, other_firm, role="admin", full_name=outsider_name)
    case_fields.setdefault("title", _WORLD_CASE_TITLES[legal_profile])
    case = make_case(db, firm, owner, members={editor: "editor", viewer: "viewer"}, **case_fields)
    return World(firm, other_firm, owner, editor, viewer, admin, stranger, outsider, case)


def upload(
    client: Any,
    case_id: object,
    filename: str,
    data: bytes,
    content_type: str = PDF_MIME,
    *,
    language: str | None = None,
) -> Any:
    """POST a multipart upload; ``language`` is sent as the form field ``language`` when given."""
    form = {"language": language} if language is not None else None
    return client.post(
        f"/api/cases/{case_id}/documents", files={"file": (filename, data, content_type)}, data=form
    )
