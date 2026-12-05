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

from .model import BOX_H, BOX_W, DRAFT_STAMP, Document, SldDrawing, TitleBlock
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
TITLE_BLOCK_HEIGHT = 30 * mm
FOOTER_NOTE = (
    "Generated draft. Not approved for construction or submission; see the note on page 1."
)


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
        (x0, y0), (x1, y1) = w.points[-2], w.points[-1]
        group.add(
            String(
                (x0 + x1) / 2,
                h - ((y0 + y1) / 2 - 1.0),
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
                    pdf_text(line[:40]),
                    fontSize=3,
                    fontName="Helvetica-Bold" if n == 0 else "Helvetica",
                )
            )
    group.scale(scale, scale)
    out = Drawing(drawing.width * scale, drawing.height * scale)
    out.add(group)
    return out


def _draw_title_block(canvas: Canvas, tb: TitleBlock, width: float, margin: float) -> None:
    """Fixed title block along the bottom of every page (blueprint 19.2)."""
    x0, y0, w, h = margin, margin, width - 2 * margin, TITLE_BLOCK_HEIGHT
    canvas.setStrokeColor(colors.black)
    canvas.setLineWidth(0.6)
    canvas.rect(x0, y0, w, h)
    cols = [0.26, 0.30, 0.22, 0.22]
    xs = [x0]
    for c in cols:
        xs.append(xs[-1] + w * c)
    for x in xs[1:-1]:
        canvas.line(x, y0, x, y0 + h)
    cells: list[list[tuple[str, str]]] = [
        [
            ("Organisation", tb.organization_name),
            ("Project", f"{tb.project_number} - {tb.project_name}"),
            ("Site", tb.site_address),
        ],
        [
            ("Document", tb.document_title),
            ("Number / revision", f"{tb.document_number} / Rev {tb.revision_code}"),
            ("Status", f"{tb.document_status} - {tb.package_label}"),
            ("Purpose", tb.issue_purpose),
        ],
        [
            ("Drawn by", tb.drawn_by),
            ("Checked by", tb.checked_by or "(blank until reviewed)"),
            ("Approved by", tb.approved_by or "(blank until approved)"),
            ("Date / scale / units", f"{tb.issue_date.isoformat()} / {tb.scale} / {tb.units}"),
        ],
        [
            ("Jurisdiction", tb.jurisdiction_reference),
            ("Rule pack", tb.rule_pack_reference),
        ],
    ]
    for col, entries in enumerate(cells):
        cx = xs[col] + 2 * mm
        cw = xs[col + 1] - xs[col] - 4 * mm
        cy = y0 + h - 3 * mm
        for label, value in entries:
            canvas.setFont("Helvetica-Bold", 5.5)
            canvas.drawString(cx, cy, pdf_text(label).upper())
            cy -= 2.6 * mm
            canvas.setFont("Helvetica", 6.5)
            for line in _wrap(pdf_text(value), cw, "Helvetica", 6.5)[:2]:
                canvas.drawString(cx, cy, line)
                cy -= 2.6 * mm
            cy -= 0.6 * mm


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


def render_pdf(document: Document, country_code: str) -> bytes:
    size = page_size(country_code)
    margin = 10 * mm
    buf = io.BytesIO()
    tb = document.title_block
    doc = BaseDocTemplate(
        buf,
        pagesize=size,
        leftMargin=margin,
        rightMargin=margin,
        topMargin=margin + 6 * mm,
        bottomMargin=margin + TITLE_BLOCK_HEIGHT + 4 * mm,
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
        canvas.drawCentredString(w / 2, h - margin - 2 * mm, DRAFT_STAMP)
        canvas.setFillColor(colors.black)
        canvas.setFont("Helvetica", 6.5)
        canvas.drawRightString(
            w - margin,
            margin + TITLE_BLOCK_HEIGHT + 1.5 * mm,
            pdf_text(f"{tb.document_number} Rev {tb.revision_code} - page {d.page}"),
        )
        canvas.drawString(margin, margin + TITLE_BLOCK_HEIGHT + 1.5 * mm, FOOTER_NOTE)
        _draw_title_block(canvas, tb, w, margin)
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
