"""DOCX text extraction: body paragraphs and table rows in document order, grouped into "blocks".

DOCX files have no stable pages, so the units are grouped into blocks of at most :data:`BLOCK_PARAGRAPHS`
units or about :data:`BLOCK_CHARS` characters. Each block becomes one ``DocumentPage`` with
``page_no`` = block
number and label ``"¶ a–b"``. Units are numbered from 1 in body order. A unit is a non-empty body paragraph or
a table row, whose cells are joined with ``" | "``. Empty paragraphs are skipped and not numbered. Within a
block, units are separated by a blank line, so the chunker sees paragraph boundaries.

Text comes from the WordprocessingML itself:

* ``w:t`` runs, including tracked insertions; deleted text (``w:delText``, ``w:del``) is excluded;
* tabs and line breaks are kept; field instructions and ``mc:Fallback`` duplicates are skipped;
* vertically merged table cells are not repeated.

python-docx opens the package. Its lxml parser does not resolve entities. If python-docx rejects a package
that passed upload validation, ``word/document.xml`` is parsed directly with a hardened parser.
"""

from __future__ import annotations

import io
import logging
import zipfile
from collections.abc import Iterator
from typing import Any

import docx
from lxml import etree

from verdictum.services.ingestion import IngestionError
from verdictum.services.ingestion.extract_pdf import ExtractedPage, ExtractionResult
from verdictum.services.ingestion.normalize import normalize_text

logger = logging.getLogger("verdictum.ingestion.docx")

BLOCK_PARAGRAPHS = 12
BLOCK_CHARS = 3000

_W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
_MC = "{http://schemas.openxmlformats.org/markup-compatibility/2006}"
_SKIPPED_IN_PARAGRAPH = frozenset(
    {
        f"{_W}pPr",
        f"{_W}rPr",
        f"{_W}instrText",
        f"{_W}delText",
        f"{_W}del",
        f"{_W}moveFrom",
        f"{_W}fldChar",
        f"{_MC}Fallback",
    }
)


def block_label(first: int, last: int) -> str:
    return f"¶ {first}" if first == last else f"¶ {first}–{last}"


# --------------------------------------------------------------------------- XML walking
def _paragraph_text(paragraph: Any) -> str:
    parts: list[str] = []

    def walk(element: Any) -> None:
        for child in element.iterchildren():
            tag = child.tag
            if not isinstance(tag, str) or tag in _SKIPPED_IN_PARAGRAPH:
                continue
            if tag == f"{_W}t":
                parts.append(child.text or "")
            elif tag == f"{_W}tab":
                parts.append("\t")
            elif tag in (f"{_W}br", f"{_W}cr"):
                parts.append("\n")
            elif tag == f"{_W}noBreakHyphen":
                parts.append("-")
            elif tag == f"{_W}p":  # paragraph nested in a text box
                parts.append("\n")
                walk(child)
            else:
                walk(child)

    walk(paragraph)
    return "".join(parts)


def _iter_block_elements(container: Any) -> Iterator[Any]:
    """Body-level ``w:p`` / ``w:tbl`` elements in order (descending into content controls)."""
    for child in container.iterchildren():
        tag = child.tag
        if tag in (f"{_W}p", f"{_W}tbl"):
            yield child
        elif tag == f"{_W}sdt":
            content = child.find(f"{_W}sdtContent")
            if content is not None:
                yield from _iter_block_elements(content)
        elif tag == f"{_W}customXml":
            yield from _iter_block_elements(child)
        elif tag == f"{_MC}AlternateContent":
            choice = child.find(f"{_MC}Choice")
            if choice is not None:
                yield from _iter_block_elements(choice)


def _cell_text(cell: Any) -> str:
    pieces: list[str] = []
    for element in _iter_block_elements(cell):
        if element.tag == f"{_W}p":
            text = _paragraph_text(element).strip()
            if text:
                pieces.append(" ".join(text.split()))
        else:
            pieces.extend(_table_rows(element))
    return " ".join(pieces)


def _row_cells(row: Any) -> Iterator[Any]:
    for child in row.iterchildren():
        if child.tag == f"{_W}tc":
            yield child
        elif child.tag == f"{_W}sdt":
            content = child.find(f"{_W}sdtContent")
            if content is not None:
                yield from (c for c in content.iterchildren() if c.tag == f"{_W}tc")


def _table_row_elements(table: Any) -> Iterator[Any]:
    for child in table.iterchildren():
        if child.tag == f"{_W}tr":
            yield child
        elif child.tag == f"{_W}sdt":
            content = child.find(f"{_W}sdtContent")
            if content is not None:
                yield from (r for r in content.iterchildren() if r.tag == f"{_W}tr")


def _table_rows(table: Any) -> list[str]:
    """One string per row (cells joined with " | "). Nested tables are flattened into their cell."""
    rows: list[str] = []
    for row in _table_row_elements(table):
        cells: list[str] = []
        for cell in _row_cells(row):
            merge = cell.find(f"{_W}tcPr/{_W}vMerge")
            if merge is not None and (merge.get(f"{_W}val") or "continue") == "continue":
                cells.append("")
                continue
            cells.append(_cell_text(cell))
        if any(cell.strip() for cell in cells):
            rows.append(" | ".join(cell.strip() for cell in cells))
    return rows


def iter_units(body: Any) -> Iterator[str]:
    """Normalised, non-empty units (paragraphs and table rows) of a ``w:body`` element in order."""
    for element in _iter_block_elements(body):
        is_paragraph = element.tag == f"{_W}p"
        raw_units = [_paragraph_text(element)] if is_paragraph else _table_rows(element)
        for raw in raw_units:
            text = normalize_text(raw)
            while "\n\n" in text:  # a unit is one paragraph: no blank lines inside
                text = text.replace("\n\n", "\n")
            if text:
                yield text


# --------------------------------------------------------------------------- package opening
def _body_with_python_docx(data: bytes) -> Any:
    document = docx.Document(io.BytesIO(data))
    return document.element.body


def _body_with_lxml(data: bytes) -> Any:
    parser = etree.XMLParser(
        resolve_entities=False, no_network=True, load_dtd=False, huge_tree=False, remove_comments=True
    )
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        name = next(n for n in archive.namelist() if n.casefold() == "word/document.xml")
        root = etree.fromstring(archive.read(name), parser=parser)
    body = root.find(f"{_W}body")
    if body is None:
        raise ValueError("document.xml has no body")
    return body


def _open_body(data: bytes) -> Any:
    try:
        return _body_with_python_docx(data)
    except Exception as exc:  # any python-docx failure falls back to the hardened direct parse
        logger.info(
            "python-docx rejected the package; parsing document.xml directly",
            extra={"error": type(exc).__name__},
        )
    try:
        return _body_with_lxml(data)
    except (zipfile.BadZipFile, StopIteration, KeyError, ValueError, OSError, etree.XMLSyntaxError):
        raise IngestionError("docx_unreadable", "the DOCX package could not be parsed") from None


def extract_docx(data: bytes, *, max_blocks: int) -> ExtractionResult:
    """Extract the DOCX ``data`` into blocks (see module docstring)."""
    body = _open_body(data)
    try:
        units = list(iter_units(body))
    except RecursionError:
        raise IngestionError("docx_unreadable", "the document structure is too deeply nested") from None
    pages: list[ExtractedPage] = []
    block: list[str] = []
    block_chars = 0
    first_unit = 1
    for number, unit in enumerate(units, start=1):
        if block and (len(block) >= BLOCK_PARAGRAPHS or block_chars + 2 + len(unit) > BLOCK_CHARS):
            pages.append(_block_page(len(pages) + 1, block, first_unit))
            block, block_chars, first_unit = [], 0, number
        block_chars += len(unit) + (2 if block else 0)
        block.append(unit)
    if block:
        pages.append(_block_page(len(pages) + 1, block, first_unit))
    if len(pages) > max_blocks:
        raise IngestionError("too_many_pages", f"more than {max_blocks} blocks")
    return ExtractionResult(pages=pages)


def _block_page(page_no: int, units: list[str], first_unit: int) -> ExtractedPage:
    return ExtractedPage(
        page_no=page_no,
        label=block_label(first_unit, first_unit + len(units) - 1),
        text="\n\n".join(units),
        method="docx",
    )


__all__ = ["BLOCK_CHARS", "BLOCK_PARAGRAPHS", "block_label", "extract_docx", "iter_units"]
