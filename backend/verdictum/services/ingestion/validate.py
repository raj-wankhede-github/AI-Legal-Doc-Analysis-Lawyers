"""Upload validation. Every byte and every name is attacker-controlled.

* :func:`spool_upload` copies the upload stream into an anonymous temp file in 1 MiB pieces. It enforces the
  hard byte cap on the bytes actually received (``Content-Length`` is never trusted) and computes SHA-256 on
  the way.
* :func:`sanitize_filename` builds the display name. It strips path components, control and invisible/bidi
  characters, and characters that are unsafe in file names or headers, and limits the length to 200.
* :func:`validate_upload` checks the extension AND the magic bytes:

  - PDF (``%PDF-``): opened with PDFium. It must open without a password (``pdf_encrypted``) and have
    1..``max_pages`` pages (``too_many_pages``). JavaScript or embedded files only add the
    ``pdf_active_content`` warning.
  - DOCX (ZIP with ``[Content_Types].xml`` + ``word/document.xml``): at most 2000 entries, at most 200 MB
    uncompressed, compression ratio at most 100, no absolute/traversal/duplicate/encrypted entries
    (``archive_suspicious``). ``vbaProject.bin``, macro-enabled content types, ``.docm`` and remote
    template/frame/OLE relationships give ``macro_not_allowed``.
  - Anything else: 415 ``unsupported_file_type``.

Rejections are :class:`~verdictum.errors.AppError` instances, so they render as API errors directly and the
ingestion job can reuse their ``code``. ``details`` never echo user input.
"""

from __future__ import annotations

import contextlib
import hashlib
import io
import re
import tempfile
import unicodedata
import zipfile
from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import IO, Any, BinaryIO, Literal, cast

import pypdfium2 as pdfium
import pypdfium2.raw as pdfium_c
from lxml import etree

from verdictum.errors import AppError
from verdictum.services.ingestion import (
    DOCX_MIME,
    PDF_MIME,
    PDFIUM_LOCK,
    WARNING_PDF_ACTIVE_CONTENT,
)

READ_CHUNK_BYTES = 1024 * 1024
MAX_FILENAME_LENGTH = 200

# ZIP / DOCX limits (spec §4 "Uploads").
MAX_ZIP_ENTRIES = 2000
MAX_ZIP_UNCOMPRESSED_BYTES = 200 * 1024 * 1024
MAX_COMPRESSION_RATIO = 100
RATIO_CHECK_MIN_BYTES = 1024 * 1024  # tiny parts may compress extremely well without being dangerous
MAX_MAIN_PART_BYTES = 64 * 1024 * 1024  # word/document.xml (parsed fully by the ingestion job)
MAX_METADATA_PART_BYTES = 2 * 1024 * 1024  # [Content_Types].xml and *.rels files we parse here
MAX_ENTRY_NAME_LENGTH = 512

FPDF_ERR_PASSWORD = 4

FileKind = Literal["pdf", "docx"]

_PATH_HOSTILE_RE = re.compile(r'[<>:"/\\|?*]')
_WHITESPACE_RE = re.compile(r"\s+")
_REMOVED_CATEGORIES = frozenset({"Cc", "Cf", "Cs", "Co", "Cn", "Zl", "Zp"})
_MACRO_PART_SUFFIXES = ("vbaproject.bin", "vbadata.xml", "vbaprojectsignature.bin")
_ACTIVE_REL_TYPES = ("/attachedtemplate", "/subdocument", "/frame", "/oleobject")
_REMOTE_TARGET_RE = re.compile(r"^(?:https?:|ftp:|//|\\\\|file://(?!/)|mhtml:|ms-[a-z-]+:)", re.IGNORECASE)
_REL_NS = "{http://schemas.openxmlformats.org/package/2006/relationships}"


def _safe_xml_parser() -> Any:
    return etree.XMLParser(
        resolve_entities=False, no_network=True, load_dtd=False, huge_tree=False, remove_comments=True
    )


# --------------------------------------------------------------------------- errors
def file_too_large(max_bytes: int) -> AppError:
    return AppError(
        "file_too_large", 413, "The file exceeds the maximum upload size", {"max_bytes": max_bytes}
    )


def unsupported_file_type(reason: str) -> AppError:
    return AppError(
        "unsupported_file_type", 415, "Only PDF and DOCX documents are supported", {"reason": reason}
    )


def archive_suspicious(reason: str) -> AppError:
    return AppError("archive_suspicious", 422, "The document archive looks unsafe", {"reason": reason})


def macro_not_allowed(reason: str) -> AppError:
    return AppError(
        "macro_not_allowed",
        422,
        "Documents with macros or active content are not allowed",
        {"reason": reason},
    )


def pdf_encrypted() -> AppError:
    return AppError("pdf_encrypted", 422, "Password-protected PDF files cannot be processed")


def too_many_pages(page_count: int, max_pages: int) -> AppError:
    return AppError(
        "too_many_pages",
        422,
        "The document has too many pages",
        {"page_count": page_count, "max_pages": max_pages},
    )


# --------------------------------------------------------------------------- spooling
@dataclass
class SpooledUpload:
    """An upload copied to an anonymous temp file (deleted on :meth:`close`)."""

    file: BinaryIO
    size: int
    sha256: str

    def close(self) -> None:
        with contextlib.suppress(OSError):
            self.file.close()


def spool_upload(source: BinaryIO | IO[bytes], *, max_bytes: int) -> SpooledUpload:
    """Copy ``source`` to a temp file in chunks, enforcing ``max_bytes`` on the bytes actually read."""
    digest = hashlib.sha256()
    target = cast(BinaryIO, tempfile.TemporaryFile(prefix="vd-upload-"))  # noqa: SIM115 - returned
    total = 0
    try:
        while True:
            piece = source.read(READ_CHUNK_BYTES)
            if not piece:
                break
            total += len(piece)
            if total > max_bytes:
                raise file_too_large(max_bytes)
            digest.update(piece)
            target.write(piece)
        if total == 0:
            raise unsupported_file_type("empty_file")
        target.flush()
        target.seek(0)
    except BaseException:
        target.close()
        raise
    return SpooledUpload(file=target, size=total, sha256=digest.hexdigest())


# --------------------------------------------------------------------------- filenames
def sanitize_filename(raw: str | None) -> str:
    """Display name: last path component, no control/invisible characters, at most 200 characters.

    Returns ``""`` when nothing usable remains (the caller rejects the upload).
    """
    if not raw:
        return ""
    name = unicodedata.normalize("NFC", str(raw)[:4096])
    name = name.replace("\\", "/").rsplit("/", 1)[-1]
    name = _WHITESPACE_RE.sub(" ", name)  # tabs / line breaks become spaces before control chars go
    name = "".join(ch for ch in name if unicodedata.category(ch) not in _REMOVED_CATEGORIES)
    name = _PATH_HOSTILE_RE.sub("_", name)
    name = _WHITESPACE_RE.sub(" ", name).strip().strip(".").strip()
    if len(name) > MAX_FILENAME_LENGTH:
        stem, dot, extension = name.rpartition(".")
        if dot and stem and 0 < len(extension) <= 10:
            name = stem[: MAX_FILENAME_LENGTH - len(extension) - 1].rstrip() + "." + extension
        else:
            name = name[:MAX_FILENAME_LENGTH].rstrip()
    return name


def file_extension(filename: str) -> str:
    """Lowercase extension without the dot (``""`` if none)."""
    _, dot, extension = filename.rpartition(".")
    return extension.casefold() if dot else ""


# --------------------------------------------------------------------------- validation result
@dataclass(frozen=True)
class ValidatedFile:
    kind: FileKind
    mime_type: str
    page_count: int | None  # PDF only (DOCX pages are known after extraction)
    warnings: list[str] = field(default_factory=list)


def _read_head(file: IO[bytes], size: int = 8) -> bytes:
    file.seek(0)
    head = file.read(size)
    file.seek(0)
    return head


def check_extension(filename: str) -> FileKind:
    """The kind implied by the file extension, or ``macro_not_allowed`` / ``unsupported_file_type``."""
    extension = file_extension(filename)
    if extension in {"docm", "dotm"}:
        raise macro_not_allowed("macro_enabled_extension")
    if extension == "pdf":
        return "pdf"
    if extension == "docx":
        return "docx"
    raise unsupported_file_type("extension")


def validate_upload(file: IO[bytes], filename: str, *, max_pages: int) -> ValidatedFile:
    """Validate a spooled upload by extension and content (see module docstring). The file is rewound."""
    kind = check_extension(filename)
    head = _read_head(file)
    if kind == "pdf":
        if not head.startswith(b"%PDF-"):
            raise unsupported_file_type("content_mismatch")
        page_count, active = inspect_pdf(file)
        if page_count > max_pages:
            raise too_many_pages(page_count, max_pages)
        return ValidatedFile(
            kind="pdf",
            mime_type=PDF_MIME,
            page_count=page_count,
            warnings=[WARNING_PDF_ACTIVE_CONTENT] if active else [],
        )
    if not head.startswith(b"PK\x03\x04"):
        raise unsupported_file_type("content_mismatch")
    inspect_docx(file)
    return ValidatedFile(kind="docx", mime_type=DOCX_MIME, page_count=None)


def detect_kind(data: bytes, mime_type: str) -> FileKind:
    """Kind of a stored blob, cross-checking magic bytes against the recorded MIME type (ingestion)."""
    if mime_type == PDF_MIME and data.startswith(b"%PDF-"):
        return "pdf"
    if mime_type == DOCX_MIME and data.startswith(b"PK\x03\x04"):
        return "docx"
    raise unsupported_file_type("content_mismatch")


# --------------------------------------------------------------------------- PDF
def inspect_pdf(source: IO[bytes] | bytes) -> tuple[int, bool]:
    """Return ``(page_count, has_active_content)`` or raise ``pdf_encrypted`` / ``unsupported_file_type``."""
    if not isinstance(source, bytes):
        source.seek(0)
    with PDFIUM_LOCK:
        try:
            pdf = pdfium.PdfDocument(source)
        except pdfium.PdfiumError as exc:
            if getattr(exc, "err_code", None) == FPDF_ERR_PASSWORD:
                raise pdf_encrypted() from None
            raise unsupported_file_type("pdf_unreadable") from None
        try:
            page_count = len(pdf)
            javascript = pdfium_c.FPDFDoc_GetJavaScriptActionCount(pdf.raw)
            attachments = pdfium_c.FPDFDoc_GetAttachmentCount(pdf.raw)
        finally:
            pdf.close()
    if not isinstance(source, bytes):
        source.seek(0)
    if page_count < 1:
        raise unsupported_file_type("pdf_no_pages")
    return page_count, bool(javascript > 0 or attachments > 0)


# --------------------------------------------------------------------------- DOCX
def _unsafe_entry_name(name: str) -> bool:
    if not name or len(name) > MAX_ENTRY_NAME_LENGTH:
        return True
    if "\x00" in name or "\\" in name or ":" in name or name.startswith("/"):
        return True
    return any(part in {"..", "."} for part in name.split("/"))


def _read_part(archive: zipfile.ZipFile, info: zipfile.ZipInfo) -> bytes:
    if info.file_size > MAX_METADATA_PART_BYTES:
        raise archive_suspicious("metadata_too_large")
    with archive.open(info) as handle:
        data = handle.read(MAX_METADATA_PART_BYTES + 1)
    if len(data) > MAX_METADATA_PART_BYTES:
        raise archive_suspicious("metadata_too_large")
    return data


def _check_relationships(archive: zipfile.ZipFile, rels: list[zipfile.ZipInfo]) -> None:
    for info in rels:
        try:
            root = etree.fromstring(_read_part(archive, info), parser=_safe_xml_parser())
        except etree.XMLSyntaxError:
            raise unsupported_file_type("docx_unreadable") from None
        for rel in root.iter(f"{_REL_NS}Relationship"):
            if (rel.get("TargetMode") or "").casefold() != "external":
                continue
            rel_type = (rel.get("Type") or "").casefold()
            target = (rel.get("Target") or "").strip()
            if rel_type.endswith(_ACTIVE_REL_TYPES) and _REMOTE_TARGET_RE.match(target):
                raise macro_not_allowed("remote_template")


def inspect_docx(source: IO[bytes] | bytes) -> None:
    """ZIP-level safety checks for a DOCX (see module docstring). Raises an AppError on rejection."""
    stream: IO[bytes] = io.BytesIO(source) if isinstance(source, bytes) else source
    stream.seek(0)
    try:
        with zipfile.ZipFile(stream) as archive:
            infos = archive.infolist()
            _check_docx_entries(infos)
            by_name: Mapping[str, zipfile.ZipInfo] = {info.filename.casefold(): info for info in infos}
            content_types = _read_part(archive, by_name["[content_types].xml"])
            if b"macroenabled" in content_types.lower():
                raise macro_not_allowed("macro_content_type")
            rels = [info for info in infos if info.filename.casefold().endswith(".rels")]
            if len(rels) > 200:
                raise archive_suspicious("too_many_relationship_parts")
            _check_relationships(archive, rels)
    except AppError:
        raise
    except (zipfile.BadZipFile, zipfile.LargeZipFile, NotImplementedError, OSError, EOFError, ValueError):
        raise unsupported_file_type("docx_unreadable") from None
    finally:
        stream.seek(0)


def _check_docx_entries(infos: list[zipfile.ZipInfo]) -> None:
    if len(infos) > MAX_ZIP_ENTRIES:
        raise archive_suspicious("too_many_entries")
    names: set[str] = set()
    total_size = 0
    total_compressed = 0
    for info in infos:
        name = info.filename
        if _unsafe_entry_name(name):
            raise archive_suspicious("unsafe_entry_name")
        folded = name.casefold()
        if folded in names:
            raise archive_suspicious("duplicate_entry")
        names.add(folded)
        if info.flag_bits & 0x1:
            raise archive_suspicious("encrypted_entry")
        if folded.endswith(_MACRO_PART_SUFFIXES):
            raise macro_not_allowed("vba_project")
        size, compressed = info.file_size, info.compress_size
        total_size += size
        total_compressed += compressed
        if size > RATIO_CHECK_MIN_BYTES and size > MAX_COMPRESSION_RATIO * max(compressed, 1):
            raise archive_suspicious("compression_ratio")
    if total_size > MAX_ZIP_UNCOMPRESSED_BYTES:
        raise archive_suspicious("uncompressed_size")
    if total_size > 10 * RATIO_CHECK_MIN_BYTES and total_size > MAX_COMPRESSION_RATIO * max(
        total_compressed, 1
    ):
        raise archive_suspicious("compression_ratio")
    if "[content_types].xml" not in names or "word/document.xml" not in names:
        raise unsupported_file_type("not_docx")
    main = next(info for info in infos if info.filename.casefold() == "word/document.xml")
    if main.file_size > MAX_MAIN_PART_BYTES:
        raise archive_suspicious("main_part_too_large")


__all__ = [
    "MAX_FILENAME_LENGTH",
    "SpooledUpload",
    "ValidatedFile",
    "archive_suspicious",
    "check_extension",
    "detect_kind",
    "file_extension",
    "file_too_large",
    "inspect_docx",
    "inspect_pdf",
    "macro_not_allowed",
    "pdf_encrypted",
    "sanitize_filename",
    "spool_upload",
    "too_many_pages",
    "unsupported_file_type",
    "validate_upload",
]
