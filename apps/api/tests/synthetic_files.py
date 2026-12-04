"""Tiny synthetic files for upload tests.

# SYNTHETIC TEST FIXTURE — not design data. None of these are real project documents.
"""

from __future__ import annotations

import io
import zipfile

# SYNTHETIC TEST FIXTURE — not design data
PDF_BYTES = b"%PDF-1.7\n% synthetic test fixture\n1 0 obj << >> endobj\ntrailer << >>\n%%EOF\n"
PNG_BYTES = b"\x89PNG\r\n\x1a\n" + b"\x00" * 64
JPEG_BYTES = b"\xff\xd8\xff\xe0" + b"\x00" * 64
CSV_BYTES = b"time,load\n00:00,0\n"
DXF_BYTES = b"  0\nSECTION\n  2\nHEADER\n  0\nENDSEC\n  0\nEOF\n"


def ooxml(folder: str, *, with_macros: bool = False) -> bytes:
    """A minimal Office Open XML container (structure only, not a valid workbook)."""
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr("[Content_Types].xml", "<Types/>")
        archive.writestr(f"{folder}workbook.xml", "<x/>")
        if with_macros:
            archive.writestr(f"{folder}vbaProject.bin", b"\x00")
    return buffer.getvalue()
