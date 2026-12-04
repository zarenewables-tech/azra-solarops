"""Upload type checks (blueprint 22: treat uploads as untrusted, never execute them).

A file is accepted only when its extension is on the allow-list AND its first bytes match that
type. The stored MIME type comes from this table, never from the browser. Macro-enabled Office
files and archives are refused. Content is only sniffed, never parsed or executed.
"""

from __future__ import annotations

import codecs
import unicodedata
import zipfile
from collections.abc import Callable
from dataclasses import dataclass
from typing import BinaryIO

SNIFF_BYTES = 8192


@dataclass(frozen=True)
class FileType:
    mime: str
    label: str
    check: Callable[[bytes, BinaryIO], bool]


def _starts(*prefixes: bytes) -> Callable[[bytes, BinaryIO], bool]:
    return lambda head, _f: any(head.startswith(p) for p in prefixes)


def _is_text(head: bytes, _f: BinaryIO) -> bool:
    if b"\x00" in head:
        return False
    try:
        codecs.getincrementaldecoder("utf-8")().decode(head, final=False)
    except UnicodeDecodeError:
        return False
    return True


def _is_dxf(head: bytes, f: BinaryIO) -> bool:
    if head.startswith(b"AutoCAD Binary DXF"):
        return True
    return _is_text(head, f) and b"SECTION" in head[:4096]


def _is_heif(head: bytes, _f: BinaryIO) -> bool:
    brands = (b"heic", b"heix", b"hevc", b"heim", b"heis", b"mif1", b"msf1")
    return len(head) >= 12 and head[4:8] == b"ftyp" and head[8:12] in brands


def _ooxml(folder: str) -> Callable[[bytes, BinaryIO], bool]:
    def check(head: bytes, f: BinaryIO) -> bool:
        if not head.startswith(b"PK\x03\x04"):
            return False
        try:
            f.seek(0)
            with zipfile.ZipFile(f) as archive:
                names = archive.namelist()  # reads the central directory only
        except (zipfile.BadZipFile, OSError, ValueError):
            return False
        finally:
            f.seek(0)
        if "[Content_Types].xml" not in names:
            return False
        if any(n.lower().endswith("vbaproject.bin") for n in names):
            return False  # macro-enabled content
        return any(n.startswith(folder) for n in names)

    return check


ALLOWED_TYPES: dict[str, FileType] = {
    "pdf": FileType("application/pdf", "PDF", _starts(b"%PDF-")),
    "png": FileType("image/png", "PNG image", _starts(b"\x89PNG\r\n\x1a\n")),
    "jpg": FileType("image/jpeg", "JPEG image", _starts(b"\xff\xd8\xff")),
    "jpeg": FileType("image/jpeg", "JPEG image", _starts(b"\xff\xd8\xff")),
    "heic": FileType("image/heic", "HEIC photo", _is_heif),
    "heif": FileType("image/heif", "HEIF photo", _is_heif),
    "tif": FileType("image/tiff", "TIFF image", _starts(b"II*\x00", b"MM\x00*")),
    "tiff": FileType("image/tiff", "TIFF image", _starts(b"II*\x00", b"MM\x00*")),
    "dwg": FileType("image/vnd.dwg", "AutoCAD drawing", _starts(b"AC10", b"AC1.", b"AC2")),
    "dxf": FileType("image/vnd.dxf", "DXF drawing", _is_dxf),
    "xlsx": FileType(
        "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        "Excel workbook",
        _ooxml("xl/"),
    ),
    "docx": FileType(
        "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        "Word document",
        _ooxml("word/"),
    ),
    "csv": FileType("text/csv", "CSV", _is_text),
    "txt": FileType("text/plain", "Text", _is_text),
}

ALLOWED_EXTENSIONS = tuple(sorted(ALLOWED_TYPES))


class UnsupportedFileError(ValueError):
    pass


def clean_filename(raw: str | None) -> str:
    """Keep a display name only: no path parts, no control characters, at most 255 chars."""
    name = (raw or "").replace("\\", "/").rsplit("/", 1)[-1]
    name = unicodedata.normalize("NFC", name)
    name = "".join(ch for ch in name if unicodedata.category(ch)[0] != "C").strip(" .")
    if not name:
        name = "upload"
    if len(name) > 255:
        stem, dot, ext = name.rpartition(".")
        name = (stem[: 254 - len(ext)] + dot + ext) if dot and len(ext) <= 10 else name[:255]
    return name


def detect_type(filename: str, f: BinaryIO) -> FileType:
    """Return the allowed type for this file or raise UnsupportedFileError."""
    _, dot, ext = filename.rpartition(".")
    ext = ext.lower() if dot else ""
    file_type = ALLOWED_TYPES.get(ext)
    if file_type is None:
        allowed = ", ".join(ALLOWED_EXTENSIONS)
        msg = f"This file type is not accepted. Allowed types: {allowed}."
        raise UnsupportedFileError(msg)
    f.seek(0)
    head = f.read(SNIFF_BYTES)
    f.seek(0)
    if not head or not file_type.check(head, f):
        msg = (
            f"The file content does not look like a valid {file_type.label}. "
            "Check that the file is not damaged, renamed or macro-enabled."
        )
        raise UnsupportedFileError(msg)
    return file_type
