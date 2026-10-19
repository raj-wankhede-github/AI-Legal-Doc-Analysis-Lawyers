"""Shared helpers for the drafting test modules (no tests in this module).

* :func:`sample_pages` extracts the text of the synthetic sample documents in ``samples/`` the way
  ingestion presents it (PDF: one page per page; DOCX: blank-line separated paragraphs and table rows), so
  the demo generator and verification run against realistic Hungarian passages without the ingestion
  pipeline.
* :func:`setup_drafting` builds a firm with the full taxonomy, the default templates, users with every case
  role and a case with documents.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from functools import cache
from pathlib import Path
from typing import Any

import pypdfium2 as pdfium
from docx import Document as load_docx
from sqlalchemy import select
from sqlalchemy.orm import Session

from tests.factories import make_case, make_document, make_firm, make_user
from verdictum.models import Case, Firm, Template, User
from verdictum.services import taxonomy
from verdictum.services.templates import install_default_templates

REPO_ROOT = Path(__file__).resolve().parents[2]
SAMPLES_DIR = REPO_ROOT / "samples"
EXTRA_TAXONOMY: tuple[tuple[str, str, str, str], ...] = (
    ("case_type", "gazdasagi", "Gazdasági jog", "Commercial law"),
    ("objective", "ellenkerelem", "Ellenkérelem", "Statement of defence"),
    ("objective", "jogi_velemeny", "Jogi vélemény", "Legal opinion"),
)
DOCX_MIME = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"


@cache
def manifest() -> dict[str, Any]:
    data: dict[str, Any] = json.loads((SAMPLES_DIR / "manifest.json").read_text(encoding="utf-8"))
    return data


@cache
def sample_pages(filename: str) -> tuple[str, ...]:
    path = SAMPLES_DIR / filename
    if path.suffix == ".pdf":
        pdf = pdfium.PdfDocument(str(path))
        try:
            return tuple(page.get_textpage().get_text_range().replace("\r\n", "\n") for page in pdf)
        finally:
            pdf.close()
    document = load_docx(str(path))
    blocks = [p.text for p in document.paragraphs if p.text.strip()]
    for table in document.tables:
        for row in table.rows:
            blocks.append(" | ".join(cell.text.replace("\n", " ") for cell in row.cells))
    return ("\n\n".join(blocks),)


def add_sample_documents(db: Session, case: Case, user: User) -> list[str]:
    """Add the sample documents (upload order) with their extracted text; returns the filenames added."""
    added: list[str] = []
    for filename in manifest()["upload_order"]:
        pages = [p for p in sample_pages(filename) if p.strip()]
        if not pages:  # the scanned invoice has no text layer (OCR is not available in tests)
            continue
        mime = "application/pdf" if filename.endswith(".pdf") else DOCX_MIME
        make_document(db, case, user, pages=pages, filename=filename, mime_type=mime)
        added.append(filename)
    return added


@dataclass
class DraftingWorld:
    firm: Firm
    admin: User
    owner: User
    editor: User
    viewer: User
    outsider: User
    case: Case
    templates: dict[str, Template]

    def template(self, objective: str) -> Template:
        return self.templates[objective]


def setup_drafting(
    db: Session, *, sample_case: bool = True, firm_name: str = "Kovács & Társai Ügyvédi Iroda"
) -> DraftingWorld:
    firm = make_firm(db, name=firm_name)
    taxonomy.seed_items(db, firm.id, EXTRA_TAXONOMY)
    db.commit()
    admin = make_user(db, firm, role="admin", full_name="Dr. Admin Anna")
    owner = make_user(db, firm, role="lawyer", full_name="Dr. Szabó Péter")
    editor = make_user(db, firm, role="lawyer", full_name="Dr. Szerkesztő Éva")
    viewer = make_user(db, firm, role="assistant", full_name="Nagy Eszter")
    outsider = make_user(db, firm, role="lawyer", full_name="Dr. Kívülálló Kálmán")
    install_default_templates(db, firm.id, created_by_id=admin.id)
    db.commit()
    case_info = manifest()["case"]
    case = make_case(
        db,
        firm,
        owner,
        members={editor: "editor", viewer: "viewer"},
        title=case_info["title"],
        case_type="gazdasagi",
        procedural_stage="peren_kivuli",
        reference_no=case_info["suggested_reference_no"],
        client_name=case_info["client_name"],
        opposing_party=case_info["opposing_party"],
        description=case_info["description_hu"],
    )
    if sample_case:
        add_sample_documents(db, case, owner)
    templates = {
        t.objective or t.name: t for t in db.scalars(select(Template).where(Template.firm_id == firm.id))
    }
    return DraftingWorld(
        firm=firm,
        admin=admin,
        owner=owner,
        editor=editor,
        viewer=viewer,
        outsider=outsider,
        case=case,
        templates=templates,
    )


def all_paragraphs(content: dict[str, Any]) -> list[tuple[dict[str, Any], dict[str, Any]]]:
    """``(section, paragraph)`` pairs of a version's content."""
    return [(section, paragraph) for section in content["sections"] for paragraph in section["paragraphs"]]


def section(content: dict[str, Any], key: str) -> dict[str, Any]:
    return next(s for s in content["sections"] if s["key"] == key)


def section_text(content: dict[str, Any], key: str) -> str:
    """Paragraph text, no-break spaces as plain spaces (the demo writes amounts with no-break spaces)."""
    return "\n".join(p["text"] for p in section(content, key)["paragraphs"]).replace("\u00a0", " ")
