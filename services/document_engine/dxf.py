"""DXF export of the template single-line diagram (blueprint 19.3; proof of concept).

Uses the same geometry as the PDF and SVG. Output is DXF R2013 in millimetres with one layer per
element kind. It is DXF, never DWG. Header timestamps and ids are fixed so the same diagram gives
the same bytes.
"""

from __future__ import annotations

import io
import re

import ezdxf
from ezdxf import units
from ezdxf.enums import TextEntityAlignment
from ezdxf.filemanagement import new as new_dxf

from .model import BOX_H, BOX_W, NOT_AUTHORITY_APPROVAL, Document, SldDrawing
from .render import pdf_text

OPTIONS = ezdxf.options  # type: ignore[attr-defined]  # ezdxf's documented options object
_EZDXF_STAMP = re.compile(r"(\d+\.\d+\.\d+) @ \d{4}-\d\d-\d\dT[\d:.]+(?:\+00:00)?")
LAYER_COLOURS = {  # AutoCAD colour index
    "PV_ARRAY": 2,
    "INVERTER": 5,
    "AC_NODE": 8,
    "DC_CABLE": 30,
    "AC_CABLE": 4,
    "TEXT": 7,
    "TITLE": 7,
}


def render_dxf(document: Document) -> bytes:
    drawing: SldDrawing | None = next(
        (s.drawing for s in document.sections if s.drawing is not None), None
    )
    if drawing is None:
        msg = "document has no drawing"
        raise ValueError(msg)
    doc = new_dxf("R2013", setup=False)
    doc.units = units.MM
    for name, colour in LAYER_COLOURS.items():
        doc.layers.add(name, color=colour)
    msp = doc.modelspace()
    h = drawing.height

    def text(
        value: str,
        x: float,
        y: float,
        size: float,
        layer: str = "TEXT",
        align: TextEntityAlignment = TextEntityAlignment.LEFT,
    ) -> None:
        msp.add_text(pdf_text(value), height=size, dxfattribs={"layer": layer}).set_placement(
            (x, y), align=align
        )

    for w in drawing.wires:
        msp.add_lwpolyline([(x, h - y) for x, y in w.points], dxfattribs={"layer": w.layer})
        text(
            w.label,
            w.label_x,
            h - w.label_y,
            2.2,
            w.layer,
            TextEntityAlignment.BOTTOM_CENTER,
        )
    for b in drawing.boxes:
        x, y = b.x, h - b.y - BOX_H
        msp.add_lwpolyline(
            [(x, y), (x + BOX_W, y), (x + BOX_W, y + BOX_H), (x, y + BOX_H)],
            close=True,
            dxfattribs={"layer": b.layer},
        )
        for n, line in enumerate(b.lines[:4]):
            text(line, x + 2, h - (b.y + 5 + n * 4.5), 2.5)
    tb = document.title_block
    title = [
        f"{tb.document_number} Rev {tb.revision_code} - {tb.document_title}",
        f"Client: {tb.client_name}   Consultancy: {tb.organization_name}",
        f"Project: {tb.project_number} {tb.project_name}",
        f"Location: {tb.site_address}" + (f" ({tb.location})" if tb.location else ""),
        f"{tb.document_status} - {tb.package_label} - {tb.issue_date.isoformat()}",
        tb.jurisdiction_reference,
        (
            f"Prepared by: {tb.drawn_by}   Checked by: {tb.checked_by}   "
            f"Approved by: {tb.approved_by}   {NOT_AUTHORITY_APPROVAL}"
            if tb.issued
            else "Checked by: (blank until reviewed)   Approved by: (blank until approved)"
        ),
        "DXF export. This is not a DWG file.",
        *drawing.notes,
    ]
    for n, line in enumerate(title):
        text(line, 0, -8 - n * 4, 2.5, "TITLE")
    buf = io.StringIO()
    # Fixed header dates and ids, so the same diagram always gives the same bytes. The real
    # issue date is in the title-block text above.
    previous = OPTIONS.write_fixed_meta_data_for_testing
    OPTIONS.write_fixed_meta_data_for_testing = True
    try:
        doc.write(buf)
    finally:
        OPTIONS.write_fixed_meta_data_for_testing = previous
    # ezdxf also stamps the write time into its own metadata: keep only its version.
    return _EZDXF_STAMP.sub(r"\1", buf.getvalue()).encode("utf-8")
