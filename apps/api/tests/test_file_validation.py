from __future__ import annotations

import io

import pytest

from azra_api.files.validation import UnsupportedFileError, clean_filename, detect_type

from .synthetic_files import CSV_BYTES, DXF_BYTES, JPEG_BYTES, PDF_BYTES, PNG_BYTES, ooxml


@pytest.mark.parametrize(
    ("name", "content", "mime"),
    [
        ("plan.pdf", PDF_BYTES, "application/pdf"),
        ("ROOF.PNG", PNG_BYTES, "image/png"),
        ("photo.jpeg", JPEG_BYTES, "image/jpeg"),
        ("load.csv", CSV_BYTES, "text/csv"),
        ("base.dxf", DXF_BYTES, "image/vnd.dxf"),
        ("existing.dwg", b"AC1032" + b"\x00" * 32, "image/vnd.dwg"),
        (
            "bill.xlsx",
            ooxml("xl/"),
            "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        ),
        (
            "notes.docx",
            ooxml("word/"),
            "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        ),
        ("img.heic", b"\x00\x00\x00\x18ftypheic" + b"\x00" * 16, "image/heic"),
    ],
)
def test_accepts_allowed_types_with_matching_content(name: str, content: bytes, mime: str) -> None:
    assert detect_type(name, io.BytesIO(content)).mime == mime


@pytest.mark.parametrize(
    ("name", "content"),
    [
        ("tool.exe", b"MZ\x90\x00"),
        ("script.js", b"alert(1)"),
        ("archive.zip", ooxml("xl/")),
        ("macro.xlsm", ooxml("xl/", with_macros=True)),
        ("no_extension", PDF_BYTES),
        ("renamed.pdf", b"MZ\x90\x00 not a pdf"),
        ("fake.png", PDF_BYTES),
        ("macro.xlsx", ooxml("xl/", with_macros=True)),
        ("word_as_excel.xlsx", ooxml("word/")),
        ("broken.xlsx", b"PK\x03\x04 truncated"),
        ("binary.csv", b"a,b\x00\x01"),
        ("latin1.txt", b"caf\xe9 \xff\xfe"),
        ("empty.pdf", b""),
    ],
)
def test_refuses_disallowed_or_mismatched_files(name: str, content: bytes) -> None:
    with pytest.raises(UnsupportedFileError):
        detect_type(name, io.BytesIO(content))


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("plan.pdf", "plan.pdf"),
        ("../../etc/passwd", "passwd"),
        ("C:\\Users\\me\\roof plan.pdf", "roof plan.pdf"),
        ("evil\x00name\r\n.pdf", "evilname.pdf"),
        ("", "upload"),
        (None, "upload"),
        ("...", "upload"),
    ],
)
def test_clean_filename_strips_paths_and_control_characters(raw: str | None, expected: str) -> None:
    assert clean_filename(raw) == expected


def test_clean_filename_limits_length_and_keeps_extension() -> None:
    name = clean_filename("a" * 400 + ".pdf")
    assert len(name) == 255
    assert name.endswith(".pdf")
