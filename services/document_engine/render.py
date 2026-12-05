"""Render a ``Document`` to PDF (ReportLab) or CSV. Layout only; no engineering logic.

Output is byte-for-byte reproducible for the same document: ReportLab runs in invariant mode
(fixed creation date and document id), and the title block date comes from the document.
"""

from __future__ import annotations

import csv
import io
import re
from typing import Any
from xml.sax.saxutils import escape

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4, landscape, letter
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.pdfgen.canvas import Canvas
from reportlab.platypus import (
    BaseDocTemplate,
    Frame,
    PageTemplate,
    Paragraph,
    Spacer,
    Table,
    TableStyle,
)

from .model import BOX_H, BOX_W, NOT_AUTHORITY_APPROVAL, Document, SldDrawing, TitleBlock
from .model import Table as DocTable

# The built-in PDF fonts cover Windows-1252 only. Characters the engine uses outside that set
# are written out instead of being dropped as empty boxes.
_TRANSLITERATE = {
    "≤": "<=",
    "≥": ">=",
    "Σ": "sum ",
    "Δ": "delta ",
    "√": "sqrt",
    "·": ".",
    "η": "eta",
    "\u03b1": "alpha",
    "β": "beta",
    "\u03b3": "gamma",
    "Ω": "ohm",
    "²": "2",
    "³": "3",
    "≠": "!=",
    "→": "->",
}


def pdf_text(text: str) -> str:
    out = []
    for ch in text:
        if ch in _TRANSLITERATE:
            out.append(_TRANSLITERATE[ch])
            continue
        try:
            ch.encode("cp1252")
        except UnicodeEncodeError:
            out.append("?")
        else:
            out.append(ch)
    return "".join(out)


def page_size(country_code: str) -> tuple[float, float]:
    """Landscape A4 for India, landscape Letter for the US."""
    return landscape(letter if country_code == "US" else A4)


_STYLES = getSampleStyleSheet()
_BODY = ParagraphStyle("body", parent=_STYLES["BodyText"], fontSize=8.5, leading=11)
_CELL = ParagraphStyle("cell", parent=_BODY, fontSize=7.5, leading=9)
_HEAD = ParagraphStyle("head", parent=_CELL, fontName="Helvetica-Bold")
_H1 = ParagraphStyle("h1", parent=_STYLES["Heading1"], fontSize=14, spaceAfter=4)
_H2 = ParagraphStyle("h2", parent=_STYLES["Heading2"], fontSize=11, spaceBefore=8, spaceAfter=3)
_NOTICE = ParagraphStyle(
    "notice",
    parent=_BODY,
    backColor=colors.HexColor("#FEF3C7"),
    borderColor=colors.HexColor("#F59E0B"),
    borderWidth=0.5,
    borderPadding=3,
    spaceBefore=3,
    spaceAfter=3,
)
FOOTER_NOTE = (
    "Generated draft. Not approved for construction or submission; see the note on page 1."
)
ISSUED_FOOTER_NOTE = f"Issued document. {NOT_AUTHORITY_APPROVAL}; see the note on page 1."


def _p(text: str, style: ParagraphStyle) -> Paragraph:
    return Paragraph(escape(pdf_text(text)), style)


def _table(table: DocTable, width: float) -> list[Any]:
    if not table.rows:
        return [_p(table.empty_text, _BODY)]
    weights = table.widths or [1.0] * len(table.columns)
    total = sum(weights)
    col_widths = [width * w / total for w in weights]
    data = [[_p(c, _HEAD) for c in table.columns]] + [
        [_p(cell, _CELL) for cell in row] for row in table.rows
    ]
    t = Table(data, colWidths=col_widths, repeatRows=1)
    t.setStyle(
        TableStyle(
            [
                ("GRID", (0, 0), (-1, -1), 0.25, colors.HexColor("#94A3B8")),
                ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#E2E8F0")),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("TOPPADDING", (0, 0), (-1, -1), 2),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 2),
            ]
        )
    )
    return [t]


def _sld_flowable(drawing: SldDrawing, max_w: float, max_h: float) -> Any:
    """The diagram as vector graphics, scaled to fit the frame (y axis flipped for PDF)."""
    from reportlab.graphics.shapes import Drawing, Group, PolyLine, Rect, String

    scale = min(max_w / (drawing.width * mm), max_h / (drawing.height * mm), 1.0) * mm
    h = drawing.height
    group = Group()
    colours = {"dc": colors.HexColor("#B45309"), "ac": colors.HexColor("#1D4ED8")}
    fills = {
        "array": colors.HexColor("#FEF3C7"),
        "inverter": colors.HexColor("#E0E7FF"),
        "node": colors.HexColor("#F1F5F9"),
    }
    for w in drawing.wires:
        pts: list[float] = []
        for x, y in w.points:
            pts.extend([x, h - y])
        group.add(PolyLine(pts, strokeColor=colours[w.kind], strokeWidth=0.5))
    for w in drawing.wires:  # labels last, so no wire crosses a label
        group.add(
            String(
                w.label_x,
                h - w.label_y,
                pdf_text(w.label),
                fontSize=2.6,
                fillColor=colours[w.kind],
                textAnchor="middle",
            )
        )
    for b in drawing.boxes:
        rect = Rect(b.x, h - b.y - BOX_H, BOX_W, BOX_H, rx=1.5, ry=1.5)
        rect.fillColor = fills[b.kind]
        rect.strokeColor = colors.black
        rect.strokeWidth = 0.35
        group.add(rect)
        for n, line in enumerate(b.lines[:4]):
            group.add(
                String(
                    b.x + 2,
                    h - (b.y + 5 + n * 4.5),
                    pdf_text(line),
                    fontSize=3,
                    fontName="Helvetica-Bold" if n == 0 else "Helvetica",
                )
            )
    group.scale(scale, scale)
    out = Drawing(drawing.width * scale, drawing.height * scale)
    out.add(group)
    return out


TITLE_BLOCK_WIDTH = 64 * mm
_LABEL_BLUE = colors.HexColor("#1D4ED8")
CONFIDENTIAL_NOTE = (
    "This information is confidential and is not to be disclosed to others without written "
    "permission from the issuing organisation."
)
ISSUE_PURPOSES = (
    "A - Issued for information",
    "B - Issued for approval",
    "C - Issued for construction",
    "D - As built",
)
# (key, label, height in mm). Heights are scaled to fill the page height.
_ROWS: tuple[tuple[str, str, float], ...] = (
    ("consultancy", "Consultancy", 24),
    ("client", "Client", 10),
    ("project", "Project", 12),
    ("location", "Location", 12),
    ("sheet", "Sheet title", 10),
    ("number", "Drawing no.", 8),
    ("revision", "Revision / package", 8),
    ("jurisdiction", "Jurisdiction", 12),
    ("rule_pack", "Rule pack", 8),
    ("note", "", 12),
    ("date", "Date", 5.5),
    ("prepared", "Prepared by", 5.5),
    ("checked", "Checked by", 5.5),
    ("approved", "Approved by", 5.5),
    ("revtable", "", 13),
    ("issue", "", 20),
    ("scale", "", 9),
)


def _logo_image(logo: bytes) -> Any:
    from reportlab.lib.utils import ImageReader

    return ImageReader(io.BytesIO(logo))


def _label(canvas: Canvas, x: float, y: float, text: str) -> None:
    canvas.setFillColor(_LABEL_BLUE)
    canvas.setFont("Helvetica-Bold", 5.5)
    canvas.drawString(x, y, text.upper() + ":")
    canvas.setFillColor(colors.black)


def _lines(
    canvas: Canvas, x: float, y: float, w: float, text: str, size: float, max_lines: int
) -> None:
    canvas.setFont("Helvetica", size)
    for line in _wrap(pdf_text(text), w, "Helvetica", size)[:max_lines]:
        canvas.drawString(x, y, line)
        y -= size * 1.15


def _draw_title_block(
    canvas: Canvas,
    tb: TitleBlock,
    page: tuple[float, float],
    margin: float,
    page_no: int,
    logo: bytes | None,
) -> None:
    """Title block down the right-hand edge of every page (blueprint 19.2), laid out after the
    organisation's drawing template. In a draft, checked and approved by stay blank and no
    issue purpose is ticked. An issued package shows the names from the recorded sign-offs and
    ticks the purpose the approving engineer chose."""
    width, height = page
    x0 = width - margin - TITLE_BLOCK_WIDTH
    top = height - margin
    usable = height - 2 * margin
    scale = usable / sum(r[2] * mm for r in _ROWS)
    w = TITLE_BLOCK_WIDTH
    pad = 1.6 * mm
    canvas.setStrokeColor(colors.black)
    canvas.setLineWidth(0.6)
    canvas.rect(x0, margin, w, usable)
    values = {
        "consultancy": tb.organization_name,
        "client": tb.client_name,
        "project": f"{tb.project_number} - {tb.project_name}",
        "location": tb.site_address + (f" ({tb.location})" if tb.location else ""),
        "sheet": tb.document_title,
        "number": tb.document_number,
        "revision": f"Rev {tb.revision_code} - {tb.package_label}",
        "jurisdiction": tb.jurisdiction_reference,
        "rule_pack": tb.rule_pack_reference,
        "date": tb.issue_date.strftime("%d-%m-%Y"),
        "prepared": tb.drawn_by,
        "checked": tb.checked_by,
        "approved": tb.approved_by,
    }
    y = top
    for key, label, h_mm in _ROWS:
        h = h_mm * mm * scale
        canvas.setLineWidth(0.4)
        canvas.line(x0, y - h, x0 + w, y - h)
        tx, ty, tw = x0 + pad, y - pad - 2.0 * mm, w - 2 * pad
        if key == "consultancy":
            text_x = tx
            if logo:
                box = h - 2 * pad
                canvas.drawImage(
                    _logo_image(logo),
                    tx,
                    y - h + pad,
                    width=box,
                    height=box,
                    preserveAspectRatio=True,
                    anchor="sw",
                    mask="auto",
                )
                text_x = tx + box + pad
            _label(canvas, text_x, ty, label)
            canvas.setFont("Helvetica-Bold", 8)
            _lines(canvas, text_x, ty - 4 * mm, x0 + w - pad - text_x, values[key], 8, 3)
        elif key in ("date", "prepared", "checked", "approved"):
            _label(canvas, tx, y - h + 1.6 * mm, label)
            canvas.setFont("Helvetica", 6.5)
            canvas.drawString(tx + 22 * mm, y - h + 1.6 * mm, pdf_text(values[key]))
        elif key == "note":
            _lines(canvas, tx, ty, tw, CONFIDENTIAL_NOTE, 5.2, 3)
            _lines(canvas, tx, ty - 3 * 5.2 * 1.15 - 1.2 * mm, tw, f"Units: {tb.units}", 6, 1)
        elif key == "revtable":
            cols = (x0, x0 + 9 * mm, x0 + w - 18 * mm, x0 + w)
            row_h = h / 2
            canvas.line(x0, y - row_h, x0 + w, y - row_h)
            for cx in cols[1:-1]:
                canvas.line(cx, y, cx, y - h)
            canvas.setFillColor(_LABEL_BLUE)
            canvas.setFont("Helvetica-Bold", 5.5)
            for cx, head in zip(cols, ("NO.", "REVISION", "DATE"), strict=False):
                canvas.drawString(cx + pad, y - row_h + 1.6 * mm, head)
            canvas.setFillColor(colors.black)
            canvas.setFont("Helvetica", 6)
            canvas.drawString(cols[0] + pad, y - h + 1.6 * mm, pdf_text(tb.revision_code))
            canvas.drawString(
                cols[1] + pad, y - h + 1.6 * mm, pdf_text(f"{tb.document_status}")[:34]
            )
            canvas.drawString(cols[2] + pad, y - h + 1.6 * mm, tb.issue_date.strftime("%d-%m-%Y"))
        elif key == "issue":
            step = h / (len(ISSUE_PURPOSES) + 1)
            canvas.setFont("Helvetica", 5.8)
            for n, purpose in enumerate(ISSUE_PURPOSES, start=1):
                ly = y - n * step + 0.8 * mm
                canvas.setFillColor(_LABEL_BLUE)
                canvas.drawString(tx, ly, purpose.upper())
                canvas.setFillColor(colors.black)
                bx, by = x0 + w - pad - 3 * mm, ly - 0.5 * mm
                canvas.rect(bx, by, 3 * mm, 3 * mm)
                if tb.issued and purpose.startswith(f"{tb.issue_code} "):  # the chosen purpose
                    canvas.line(bx + 0.5 * mm, by + 1.5 * mm, bx + 1.2 * mm, by + 0.5 * mm)
                    canvas.line(bx + 1.2 * mm, by + 0.5 * mm, bx + 2.6 * mm, by + 2.6 * mm)
            canvas.setFont("Helvetica-Bold", 5.8)
            canvas.setFillColor(colors.HexColor("#B91C1C"))
            bottom = (
                f"ISSUED {tb.issue_date.strftime('%d-%m-%Y')} - NOT AN AUTHORITY APPROVAL"
                if tb.issued
                else "NOT ISSUED - DRAFT FOR INTERNAL REVIEW"
            )
            canvas.drawString(tx, y - h + 1.2 * mm, bottom)
            canvas.setFillColor(colors.black)
        elif key == "scale":
            mid = x0 + w / 2
            canvas.line(mid, y, mid, y - h)
            _label(canvas, tx, ty, "Scale")
            _lines(canvas, tx, ty - 3.2 * mm, w / 2 - 2 * pad, tb.scale, 6, 1)
            _label(canvas, mid + pad, ty, "Sheet no")
            _lines(canvas, mid + pad, ty - 3.2 * mm, w / 2 - 2 * pad, str(page_no), 6, 1)
        else:
            _label(canvas, tx, ty, label)
            max_lines = max(1, int((h - 5 * mm) / (7 * 1.15 * 0.3528 * mm)))
            _lines(canvas, tx, ty - 3.4 * mm, tw, values[key], 7, max_lines)
        y -= h


def _wrap(text: str, width: float, font: str, size: float) -> list[str]:
    from reportlab.pdfbase.pdfmetrics import stringWidth

    words, lines, line = text.split(), [], ""
    for word in words:
        trial = f"{line} {word}".strip()
        if stringWidth(trial, font, size) <= width or not line:
            line = trial
        else:
            lines.append(line)
            line = word
    if line:
        lines.append(line)
    return lines or [""]


def render_pdf(document: Document, country_code: str, logo: bytes | None = None) -> bytes:
    size = page_size(country_code)
    margin = 10 * mm
    buf = io.BytesIO()
    tb = document.title_block
    doc = BaseDocTemplate(
        buf,
        pagesize=size,
        leftMargin=margin,
        rightMargin=margin + TITLE_BLOCK_WIDTH + 4 * mm,
        topMargin=margin + 6 * mm,
        bottomMargin=margin + 6 * mm,
        title=pdf_text(f"{tb.document_number} {tb.document_title}"),
        author=pdf_text(tb.organization_name),
        creator="Azra SolarOps document engine",
        invariant=1,
    )
    frame = Frame(
        doc.leftMargin, doc.bottomMargin, doc.width, doc.height, id="body", showBoundary=0
    )

    def decorate(canvas: Canvas, d: BaseDocTemplate) -> None:
        canvas.saveState()
        w, h = size
        canvas.setFillColor(colors.HexColor("#B91C1C"))
        canvas.setFont("Helvetica-Bold", 8)
        body_right = w - margin - TITLE_BLOCK_WIDTH - 4 * mm
        canvas.drawCentredString((margin + body_right) / 2, h - margin - 2 * mm, tb.stamp)
        canvas.setFillColor(colors.black)
        canvas.setFont("Helvetica", 6.5)
        canvas.drawRightString(
            body_right,
            margin + 1.5 * mm,
            pdf_text(f"{tb.document_number} Rev {tb.revision_code} - page {d.page}"),
        )
        canvas.drawString(
            margin, margin + 1.5 * mm, ISSUED_FOOTER_NOTE if tb.issued else FOOTER_NOTE
        )
        _draw_title_block(canvas, tb, size, margin, d.page, logo)
        canvas.restoreState()

    doc.addPageTemplates([PageTemplate(id="page", frames=[frame], onPage=decorate)])
    story: list[Any] = [_p(tb.document_title, _H1), _p(tb.disclaimer, _BODY), Spacer(1, 3 * mm)]
    for section in document.sections:
        story.append(_p(section.heading, _H2))
        story.extend(_p(n, _NOTICE) for n in section.notices)
        story.extend(_p(p, _BODY) for p in section.paragraphs)
        if section.drawing is not None:
            story.append(_sld_flowable(section.drawing, doc.width, doc.height - 30 * mm))
        if section.table is not None:
            story.extend(_table(section.table, doc.width))
    doc.build(story)
    return buf.getvalue()


_NUMBER = re.compile(r"^-?\d+(\.\d+)?$")


def csv_cell(value: str) -> str:
    """Neutralise text a spreadsheet would run as a formula (CSV injection): prefix it with an
    apostrophe. Plain negative numbers and the "-" placeholder are left as they are."""
    if not value:
        return value
    if value[0] in "=+@\t\r" or (value[0] == "-" and value != "-" and not _NUMBER.match(value)):
        return "'" + value
    return value


def render_csv(table: DocTable) -> bytes:
    """UTF-8 with a byte-order mark so spreadsheet programs read units and symbols correctly."""
    buf = io.StringIO()
    writer = csv.writer(buf, lineterminator="\r\n")
    writer.writerow([csv_cell(c) for c in table.columns])
    writer.writerows([csv_cell(c) for c in row] for row in table.rows)
    return buf.getvalue().encode("utf-8-sig")
