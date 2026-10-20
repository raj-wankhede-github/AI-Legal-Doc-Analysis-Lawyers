"""Upload validation: spooling cap, filename sanitising, magic bytes + extension, PDF and DOCX/ZIP checks."""

from __future__ import annotations

import io
import zipfile

import pytest

from tests.fixtures.ingestion.builders import (
    DEVA_TEXT_LAYER_PDF,
    IN_SAMPLES_DIR,
    OCR_SMOKE_DIR,
    REPO_SAMPLES_DIR,
    SAMPLE_DOCX,
    SAMPLE_PDF,
    docx_bytes,
    minimal_docx_entries,
    text_pdf,
    zip_bytes,
)
from verdictum.errors import AppError
from verdictum.services.ingestion import DOCX_MIME, PDF_MIME
from verdictum.services.ingestion.validate import (
    MAX_FILENAME_LENGTH,
    detect_kind,
    inspect_docx,
    sanitize_filename,
    spool_upload,
    validate_upload,
)


def _validate(data: bytes, filename: str, *, max_pages: int = 500):
    spooled = spool_upload(io.BytesIO(data), max_bytes=10 * 1024 * 1024)
    try:
        return validate_upload(spooled.file, filename, max_pages=max_pages)
    finally:
        spooled.close()


def _rejected(data: bytes, filename: str, **kwargs) -> AppError:
    with pytest.raises(AppError) as info:
        _validate(data, filename, **kwargs)
    return info.value


# --------------------------------------------------------------------------- spooling
def test_spool_hashes_and_rewinds():
    data = b"%PDF-1.4 " + b"x" * 3_000_000
    spooled = spool_upload(io.BytesIO(data), max_bytes=len(data))
    try:
        assert spooled.size == len(data)
        import hashlib

        assert spooled.sha256 == hashlib.sha256(data).hexdigest()
        assert spooled.file.read(5) == b"%PDF-"
    finally:
        spooled.close()


def test_spool_enforces_the_cap_on_actual_bytes():
    class EndlessStream:
        def read(self, size: int = -1) -> bytes:
            return b"\0" * size

    with pytest.raises(AppError) as info:
        spool_upload(EndlessStream(), max_bytes=5 * 1024 * 1024)  # type: ignore[arg-type]
    assert info.value.code == "file_too_large"
    assert info.value.status_code == 413


def test_spool_rejects_empty_upload():
    with pytest.raises(AppError) as info:
        spool_upload(io.BytesIO(b""), max_bytes=1024)
    assert info.value.code == "unsupported_file_type"


# --------------------------------------------------------------------------- filenames
@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("szerződés.pdf", "szerződés.pdf"),
        ("C:\\Users\\x\\Documents\\szerzodes.pdf", "szerzodes.pdf"),
        ("../../etc/passwd.pdf", "passwd.pdf"),
        ('a"b<c>d|e?f*g:h.pdf', "a_b_c_d_e_f_g_h.pdf"),
        ("line\r\nbreak\x00.pdf", "line break.pdf"),
        ("  ...hidden.docx  ", "hidden.docx"),
        ("spoof" + chr(0x202E) + "fdp.exe", "spooffdp.exe"),
        ("a   b\tc.pdf", "a b c.pdf"),
        ("", ""),
        (None, ""),
        ("...", ""),
    ],
)
def test_sanitize_filename(raw, expected):
    assert sanitize_filename(raw) == expected


def test_sanitize_filename_limits_length_and_keeps_extension():
    name = sanitize_filename("á" * 500 + ".docx")
    assert len(name) == MAX_FILENAME_LENGTH
    assert name.endswith(".docx")


# --------------------------------------------------------------------------- accepted files
def test_valid_pdf_and_docx_are_accepted():
    pdf = _validate(text_pdf([["Hello"], ["World"]]), "szerzodes.PDF")
    assert (pdf.kind, pdf.mime_type, pdf.page_count, pdf.warnings) == ("pdf", PDF_MIME, 2, [])
    word = _validate(docx_bytes(["Teszt bekezdés."]), "jegyzokonyv.docx")
    assert (word.kind, word.mime_type, word.page_count) == ("docx", DOCX_MIME, None)


def test_hungarian_samples_are_accepted():
    assert _validate(SAMPLE_PDF.read_bytes(), SAMPLE_PDF.name).page_count == 4
    assert _validate(SAMPLE_DOCX.read_bytes(), SAMPLE_DOCX.name).kind == "docx"


@pytest.mark.skipif(not REPO_SAMPLES_DIR.is_dir(), reason="samples/ directory not available")
def test_all_repository_samples_are_positive_controls():
    files = sorted(p for p in REPO_SAMPLES_DIR.iterdir() if p.suffix in {".pdf", ".docx"})
    assert len(files) == 5
    for path in files:
        _validate(path.read_bytes(), path.name)


@pytest.mark.skipif(not IN_SAMPLES_DIR.is_dir(), reason="samples/in directory not available")
def test_indian_samples_and_devanagari_fixtures_are_positive_controls():
    """Hindi, Marathi and English documents pass the same upload checks (names are ASCII by design)."""
    files = sorted(p for p in IN_SAMPLES_DIR.iterdir() if p.suffix in {".pdf", ".docx"})
    assert [p.name[:2] for p in files] == ["01", "02", "03", "04", "05"]
    files += [*sorted(OCR_SMOKE_DIR.glob("*.pdf")), DEVA_TEXT_LAYER_PDF]
    for path in files:
        result = _validate(path.read_bytes(), path.name)
        assert result.kind == path.suffix.removeprefix(".")
        assert result.warnings == [], path.name


def test_devanagari_filenames_are_kept():
    assert sanitize_filename("धनादेश परत ज्ञापन.pdf") == "धनादेश परत ज्ञापन.pdf"
    assert sanitize_filename("उत्तर_नोटीस_मराठी.docx") == "उत्तर_नोटीस_मराठी.docx"


def test_pdf_owner_password_only_is_accepted():
    # encrypted with an empty user password: readable without a password (permissions only)
    result = _validate(text_pdf([["Restricted printing"]], encrypt=("", "owner-secret")), "korlatozott.pdf")
    assert result.page_count == 1


# --------------------------------------------------------------------------- rejections
def test_fake_pdf_with_wrong_magic_is_rejected():
    error = _rejected(b"This is not a PDF at all", "szerzodes.pdf")
    assert (error.code, error.status_code, error.details) == (
        "unsupported_file_type",
        415,
        {"reason": "content_mismatch"},
    )


def test_renamed_executable_is_rejected():
    exe = b"MZ\x90\x00\x03\x00\x00\x00\x04\x00\x00\x00\xff\xff" + b"\x00" * 200
    assert _rejected(exe, "invoice.pdf").code == "unsupported_file_type"
    assert _rejected(exe, "invoice.docx").code == "unsupported_file_type"
    assert _rejected(text_pdf([["x"]]), "program.exe").details == {"reason": "extension"}


def test_pdf_disguised_as_docx_and_docx_disguised_as_pdf():
    assert _rejected(text_pdf([["x"]]), "x.docx").code == "unsupported_file_type"
    assert _rejected(docx_bytes(["x"]), "x.pdf").code == "unsupported_file_type"


def test_corrupt_pdf_is_rejected():
    error = _rejected(b"%PDF-1.7\n%garbage that is not a pdf structure", "broken.pdf")
    assert error.code == "unsupported_file_type"
    assert error.details == {"reason": "pdf_unreadable"}


def test_encrypted_pdf_is_rejected():
    error = _rejected(text_pdf([["Secret"]], encrypt=("user-secret", "owner-secret")), "titkos.pdf")
    assert (error.code, error.status_code) == ("pdf_encrypted", 422)


def test_too_many_pages():
    error = _rejected(text_pdf([["oldal"]] * 4), "hosszu.pdf", max_pages=3)
    assert error.code == "too_many_pages"
    assert error.details == {"page_count": 4, "max_pages": 3}


def test_docm_extension_is_rejected_as_macro():
    error = _rejected(docx_bytes(["x"]), "makro.docm")
    assert (error.code, error.status_code) == ("macro_not_allowed", 422)


def test_vba_project_inside_docx_is_rejected():
    entries = minimal_docx_entries()
    entries["word/vbaProject.bin"] = b"\xd0\xcf\x11\xe0 fake vba"
    assert _rejected(zip_bytes(entries), "makro.docx").code == "macro_not_allowed"


def test_macro_enabled_content_type_is_rejected():
    entries = minimal_docx_entries()
    entries["[Content_Types].xml"] = entries["[Content_Types].xml"].replace(
        b"wordprocessingml.document.main+xml", b"ms-word.document.macroEnabled.main+xml"
    )
    assert _rejected(zip_bytes(entries), "makro.docx").details == {"reason": "macro_content_type"}


def test_remote_template_relationship_is_rejected():
    entries = minimal_docx_entries()
    entries["word/_rels/settings.xml.rels"] = (
        b'<?xml version="1.0" encoding="UTF-8"?>'
        b'<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        b'<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/'
        b'attachedTemplate" Target="https://evil.example/template.dotm" TargetMode="External"/>'
        b"</Relationships>"
    )
    assert _rejected(zip_bytes(entries), "sablon.docx").details == {"reason": "remote_template"}


def test_local_template_and_external_hyperlinks_are_fine():
    entries = minimal_docx_entries()
    entries["word/_rels/document.xml.rels"] = (
        b'<?xml version="1.0" encoding="UTF-8"?>'
        b'<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        b'<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/'
        b'hyperlink" Target="https://njt.hu/" TargetMode="External"/>'
        b'<Relationship Id="rId2" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/'
        b'attachedTemplate" Target="file:///C:/Users/x/Normal.dotm" TargetMode="External"/>'
        b"</Relationships>"
    )
    assert _validate(zip_bytes(entries), "ok.docx").kind == "docx"


def test_zip_bomb_by_ratio_is_rejected():
    entries = minimal_docx_entries()
    entries["word/media/bomb.bin"] = b"\0" * (20 * 1024 * 1024)  # ~1000:1 compression
    data = zip_bytes(entries)
    assert len(data) < 200_000
    error = _rejected(data, "bomba.docx")
    assert error.code == "archive_suspicious"
    assert error.details == {"reason": "compression_ratio"}


def test_too_many_zip_entries():
    entries = minimal_docx_entries()
    for i in range(2001):
        entries[f"word/media/{i}.txt"] = b"x"
    assert _rejected(zip_bytes(entries), "sok.docx").details == {"reason": "too_many_entries"}


@pytest.mark.parametrize("name", ["../evil.xml", "word/../../evil.xml", "/abs/path.xml", "C:/x.xml"])
def test_path_traversal_entry_names_are_rejected(name):
    entries = [*minimal_docx_entries().items(), (name, b"<x/>")]
    error = _rejected(zip_bytes(entries), "traversal.docx")
    assert error.details == {"reason": "unsafe_entry_name"}


def test_duplicate_entries_are_rejected():
    entries = [*minimal_docx_entries().items(), ("word/document.xml", b"<other/>")]
    with pytest.warns(UserWarning):  # zipfile warns about the duplicate name while writing
        data = zip_bytes(entries)
    assert _rejected(data, "dup.docx").details == {"reason": "duplicate_entry"}


CENTRAL_DIRECTORY_SIGNATURE = b"PK" + bytes([1, 2])


def _set_encrypted_flag(data: bytes, entry_name: bytes) -> bytes:
    """Set the 'encrypted' general purpose flag of ``entry_name`` in the central directory."""
    patched = bytearray(data)
    position = patched.find(CENTRAL_DIRECTORY_SIGNATURE)
    while position != -1:
        name_length = int.from_bytes(patched[position + 28 : position + 30], "little")
        if bytes(patched[position + 46 : position + 46 + name_length]) == entry_name:
            patched[position + 8] |= 0x1
        position = patched.find(CENTRAL_DIRECTORY_SIGNATURE, position + 4)
    return bytes(patched)


def test_encrypted_zip_entry_is_rejected():
    data = _set_encrypted_flag(zip_bytes(minimal_docx_entries()), b"word/document.xml")
    assert zipfile.ZipFile(io.BytesIO(data)).getinfo("word/document.xml").flag_bits & 0x1
    assert _rejected(data, "enc.docx").details == {"reason": "encrypted_entry"}


def test_zip_without_word_document_is_not_docx():
    entries = minimal_docx_entries()
    del entries["word/document.xml"]
    entries["xl/workbook.xml"] = b"<workbook/>"
    assert _rejected(zip_bytes(entries), "tabla.docx").details == {"reason": "not_docx"}


def test_truncated_zip_is_rejected():
    data = docx_bytes(["x"])[:300]
    assert _rejected(data, "csonka.docx").code == "unsupported_file_type"


def test_uncompressed_size_limit_uses_declared_sizes(monkeypatch):
    from verdictum.services.ingestion import validate as validate_module

    monkeypatch.setattr(validate_module, "MAX_ZIP_UNCOMPRESSED_BYTES", 1000)
    entries = minimal_docx_entries()
    entries["word/media/big.bin"] = bytes(range(256)) * 8  # 2 KB, incompressible-ish
    with pytest.raises(AppError) as info:
        inspect_docx(zip_bytes(entries))
    assert info.value.details == {"reason": "uncompressed_size"}


def test_detect_kind_cross_checks_mime_type():
    assert detect_kind(b"%PDF-1.4", PDF_MIME) == "pdf"
    assert detect_kind(b"PK\x03\x04", DOCX_MIME) == "docx"
    with pytest.raises(AppError):
        detect_kind(b"PK\x03\x04", PDF_MIME)
