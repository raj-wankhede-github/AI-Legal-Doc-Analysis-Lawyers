"""Builders for ingestion / document tests: generated PDFs, DOCX files, ZIP archives and a case "world".

Everything is generated in memory at test time (reportlab, Pillow, python-docx, zipfile). The two copied
samples (``01_vallalkozasi_szerzodes.pdf``, ``02_atadas_atveteli_jegyzokonyv.docx``) add Hungarian realism.
"""

from __future__ import annotations

import io
import zipfile
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import docx
from PIL import Image, ImageDraw, ImageFont
from reportlab.lib import pdfencrypt
from reportlab.lib.pagesizes import A4
from reportlab.pdfgen import canvas
from sqlalchemy.orm import Session

from tests.factories import make_case, make_firm, make_user
from verdictum.models import Case, Firm, User

FIXTURES_DIR = Path(__file__).resolve().parent
SAMPLE_PDF = FIXTURES_DIR / "01_vallalkozasi_szerzodes.pdf"
SAMPLE_DOCX = FIXTURES_DIR / "02_atadas_atveteli_jegyzokonyv.docx"
REPO_SAMPLES_DIR = Path(__file__).resolve().parents[4] / "samples"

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


def make_world(db: Session, **case_fields: Any) -> World:
    firm = make_firm(db)
    other_firm = make_firm(db)
    owner = make_user(db, firm, role="lawyer", full_name="Dr. Tulajdonos Anna")
    editor = make_user(db, firm, role="assistant", full_name="Szerkesztő Béla")
    viewer = make_user(db, firm, role="lawyer", full_name="Olvasó Csilla")
    admin = make_user(db, firm, role="admin", full_name="Admin Dénes")
    stranger = make_user(db, firm, role="lawyer", full_name="Kívülálló Elek")
    outsider = make_user(db, other_firm, role="admin", full_name="Idegen Ferenc")
    case = make_case(
        db,
        firm,
        owner,
        members={editor: "editor", viewer: "viewer"},
        title="Építő-Mester Kft. kontra Lakóház Beruházó Zrt.",
        **case_fields,
    )
    return World(firm, other_firm, owner, editor, viewer, admin, stranger, outsider, case)


def upload(client: Any, case_id: object, filename: str, data: bytes, content_type: str = PDF_MIME) -> Any:
    return client.post(f"/api/cases/{case_id}/documents", files={"file": (filename, data, content_type)})
