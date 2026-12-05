"""Template single-line diagram from structured design data (blueprint 9.3, 19.1; ADR 0010).

One geometry model feeds every output (SVG preview, PDF sheet, DXF), so the drawing always
shows the same data as the schedules. The diagram is a template, not a finished SLD: it shows
string groups, inverters and the cable runs entered on the revision, labelled with their data.
Protection devices, isolators, earthing and metering are not drawn; the notes say so.
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterator
from itertools import count

from .model import (
    BOX_H,
    BOX_TEXT_CHAR_W,
    BOX_W,
    LABEL_CHAR_W,
    LABEL_H,
    Box,
    SldDrawing,
    Wire,
    fit_text,
)
from .package import PackageInput

# 1.1.0: wider column gap; box text and wire labels fitted; labels placed without overlaps.
SLD_VERSION = "1.1.0"

# Layout in millimetres on the drawing.
COL_GAP = 56.0
ROW_GAP = 8.0
MARGIN = 10.0
SIDE_OFFSET = 6.0  # same-column links run this far right of the boxes

NOTES = [
    "Template single-line diagram generated from the design revision's structured data.",
    "Not shown: protection devices, isolators, earthing and bonding, metering and utility"
    " interface equipment. The responsible engineer must complete and check the diagram.",
    "AC connection points are drawn from the cable runs' from/to labels as entered.",
]


def _norm(text: str) -> str:
    return " ".join(text.lower().split())


def _cable_label(tag: str, cable: str, length_m: str | None) -> str:
    parts = [tag]
    if cable:
        parts.append(cable.split(",")[0])
    if length_m:
        parts.append(f"{length_m} m")
    return " / ".join(parts)


def build_sld(inp: PackageInput) -> SldDrawing:
    """Lay out string groups (column 0), inverters (column 1) and AC nodes (columns 2+)."""
    notes = list(NOTES)
    col_x = [MARGIN + n * (BOX_W + COL_GAP) for n in range(8)]

    # Column 1: one box per inverter that has strings, plus any inverter in the equipment list.
    inverters: dict[str, list[str]] = {}
    tags: dict[str, str] = {}
    for e in inp.equipment:
        if e.equipment_type == "inverter":
            label = " ".join(x for x in (e.tag, e.manufacturer, e.model) if x)
            qty = f" x{e.quantity}" if e.quantity and e.quantity > 1 else ""
            inverters[label] = [e.tag or "Inverter", f"{e.manufacturer} {e.model}{qty}".strip()]
            if e.tag:
                tags[_norm(e.tag)] = label
    groups: dict[str, list[tuple[int, int, int, str]]] = defaultdict(list)
    for s in inp.strings:
        groups[s.inverter].append(
            (s.mppt_number, s.modules_per_string, s.parallel_string_count, s.module)
        )
        inverters.setdefault(s.inverter, [s.inverter, ""])
    if not inverters:
        notes.append("No inverter is recorded on this revision.")
    if not inp.strings:
        notes.append("No strings are recorded on this revision.")

    boxes: list[Box] = []
    wires: list[Wire] = []
    row = 0
    inverter_box: dict[str, Box] = {}
    for inv_label in sorted(inverters):
        strings = sorted(groups.get(inv_label, []))
        first_row = row
        arrays: list[Box] = []
        for mppt, per_string, parallel, module in strings:
            y = MARGIN + row * (BOX_H + ROW_GAP)
            array = Box(
                id=f"array-{row}",
                kind="array",
                x=col_x[0],
                y=y,
                lines=[
                    f"PV strings - MPPT {mppt}",
                    f"{parallel} x {per_string} modules",
                    module,
                ],
            )
            boxes.append(array)
            arrays.append(array)
            row += 1
        span = max(row - first_row, 1)
        inv_y = MARGIN + (first_row + (span - 1) / 2) * (BOX_H + ROW_GAP)
        inv = Box(
            id=f"inv-{len(inverter_box)}",
            kind="inverter",
            x=col_x[1],
            y=inv_y,
            lines=[*inverters[inv_label], "Inverter"],
        )
        inverter_box[inv_label] = inv
        boxes.append(inv)
        wires.extend(_link(a, inv, "dc", "DC strings") for a in arrays)
        row = max(row, first_row + 1)

    # AC side: nodes named by cable run labels, placed by distance from an inverter.
    ac_runs = [c for c in inp.cables if c.phase != "dc"]
    node_col: dict[str, int] = {}
    node_name: dict[str, str] = {}
    by_label = {_norm(lbl): box for lbl, box in inverter_box.items()}
    for key, label in tags.items():
        if label in inverter_box:
            by_label[key] = inverter_box[label]

    def endpoint(label: str) -> str:
        return _norm(label) or "(not entered)"

    for c in ac_runs:
        for lbl in (c.from_label, c.to_label):
            node_name.setdefault(endpoint(lbl), lbl or "(not entered)")
    for key in node_name:
        if key in by_label:
            node_col[key] = 1
    changed = True
    while changed:
        changed = False
        for c in sorted(ac_runs, key=lambda c: c.tag):
            a, b = endpoint(c.from_label), endpoint(c.to_label)
            if a in node_col and b not in node_col:
                node_col[b] = min(node_col[a] + 1, len(col_x) - 1)
                changed = True
    for key in node_name:
        node_col.setdefault(key, 2)
    rows_in_col: dict[int, int] = defaultdict(int)
    node_box: dict[str, Box] = dict(by_label)
    for key in sorted(node_name, key=lambda k: (node_col[k], k)):
        if key in node_box:
            continue
        col = node_col[key]
        r = rows_in_col[col]
        rows_in_col[col] += 1
        node_box[key] = Box(
            id=f"node-{col}-{r}",
            kind="node",
            x=col_x[col],
            y=MARGIN + r * (BOX_H + ROW_GAP),
            lines=[node_name[key], "As entered on cable runs"],
        )
        boxes.append(node_box[key])
    for c in sorted(ac_runs, key=lambda c: c.tag):
        src, dst = node_box[endpoint(c.from_label)], node_box[endpoint(c.to_label)]
        wires.append(_link(src, dst, "ac", _cable_label(c.tag, c.cable, c.one_way_length_m)))
    starts_at_inverter = any(
        endpoint(c.from_label) in by_label or endpoint(c.to_label) in by_label for c in ac_runs
    )
    if ac_runs and not starts_at_inverter:
        notes.append("No AC cable run starts at an inverter tag; AC runs are drawn on their own.")

    boxes = [_fit_box(b) for b in boxes]
    wires = _place_labels(wires, boxes)
    width = (
        max(
            [b.x + BOX_W for b in boxes]
            + [w.label_x + len(w.label) * LABEL_CHAR_W / 2 for w in wires],
            default=MARGIN,
        )
        + MARGIN
    )
    height = max(
        [b.y + BOX_H for b in boxes]
        + [max(y for _, y in w.points) for w in wires]
        + [w.label_y + 1.0 for w in wires],
        default=MARGIN,
    )
    return SldDrawing(width=width, height=height + MARGIN, boxes=boxes, wires=wires, notes=notes)


def _fit_box(b: Box) -> Box:
    lines = [fit_text(line, BOX_W - 4, BOX_TEXT_CHAR_W) for line in b.lines[:4]]
    return b.model_copy(update={"lines": lines})


Rect = tuple[float, float, float, float]  # x0, y0, x1, y1


def _overlaps(a: Rect, b: Rect) -> bool:
    return a[0] < b[2] and b[0] < a[2] and a[1] < b[3] and b[1] < a[3]


def _place_labels(wires: list[Wire], boxes: list[Box]) -> list[Wire]:
    """Give every wire label a spot clear of the boxes and of the labels already placed.

    A label sits in the gap between the two columns it joins, just above the wire where it
    leaves its source; if that is taken, above the wire where it reaches its target; then the
    layout steps upwards until it finds a free spot.
    """
    taken: list[Rect] = [(b.x, b.y, b.x + BOX_W, b.y + BOX_H) for b in boxes]
    placed: list[Wire] = []
    for w in wires:
        (x0, y0), (x1, y1) = w.points[0], w.points[-1]
        label = fit_text(w.label, COL_GAP - 4 - SIDE_OFFSET, LABEL_CHAR_W)
        half = len(label) * LABEL_CHAR_W / 2
        if x0 == x1 and w.points[1][0] > x0:  # same column: beside the vertical run
            cx, rows = w.points[1][0] + 1.0 + half, [(y0 + y1) / 2 + LABEL_H / 2]
        elif x0 == w.points[1][0]:  # a loop: leaves downwards, runs below the boxes
            cx, rows = (w.points[1][0] + w.points[2][0]) / 2, [w.points[1][1] + LABEL_H]
        else:
            cx, rows = (x0 + x1) / 2, [y0 - 1.0, y1 - 1.0]
        for y in _label_rows(rows):
            rect = (cx - half, y - LABEL_H + 0.6, cx + half, y + 0.6)
            if not any(_overlaps(rect, t) for t in taken):
                break
        taken.append(rect)
        placed.append(w.model_copy(update={"label": label, "label_x": cx, "label_y": y}))
    return placed


def _label_rows(rows: list[float]) -> Iterator[float]:
    """Preferred rows, then upwards while inside the drawing, then downwards without limit.
    There are only finitely many boxes and labels, so a free row is always found."""
    yield from rows
    n = 1
    while rows[0] - n * LABEL_H >= LABEL_H:
        yield rows[0] - n * LABEL_H
        n += 1
    yield from (rows[0] + n * LABEL_H for n in count(1))


def _link(a: Box, b: Box, kind: str, label: str) -> Wire:
    """Orthogonal connector from the right edge of ``a`` to the left edge of ``b``."""
    if b.x == a.x:  # same column: out of the right edges and along the side of the column
        side = a.x + BOX_W + SIDE_OFFSET
        ya, yb = a.y + BOX_H / 2, b.y + BOX_H / 2
        pts = [(a.x + BOX_W, ya), (side, ya), (side, yb), (b.x + BOX_W, yb)]
        return Wire(kind=kind, points=pts, label=label)
    if b.x < a.x:  # a loop or backwards link: drop below and come back
        y0, y1 = a.y + BOX_H, b.y + BOX_H
        low = max(y0, y1) + ROW_GAP / 2
        pts = [
            (a.x + BOX_W / 2, y0),
            (a.x + BOX_W / 2, low),
            (b.x + BOX_W / 2, low),
            (b.x + BOX_W / 2, y1),
        ]
        return Wire(kind=kind, points=pts, label=label)
    x0, y0 = a.x + BOX_W, a.y + BOX_H / 2
    x1, y1 = b.x, b.y + BOX_H / 2
    mid = (x0 + x1) / 2
    return Wire(kind=kind, points=[(x0, y0), (mid, y0), (mid, y1), (x1, y1)], label=label)


_NOTE_MARGIN = 4.0
_NOTE_LINE = 4.0
_NOTE_CHAR_W = 1.45  # approximate advance of a 2.6 mm Helvetica character


def to_svg(drawing: SldDrawing) -> str:
    """SVG preview (millimetre user units). Text is escaped; no scripts or external links."""
    from xml.sax.saxutils import escape

    stroke = {"dc": "#b45309", "ac": "#1d4ed8"}
    fill = {"array": "#fef3c7", "inverter": "#e0e7ff", "node": "#f1f5f9"}
    # Notes (template limits and missing-data warnings) go in a band under the diagram, so
    # the preview never shows an empty or disconnected diagram without saying why.
    longest = max((len(n) for n in drawing.notes), default=0)
    width = max(drawing.width, longest * _NOTE_CHAR_W + 2 * _NOTE_MARGIN)
    notes_top = drawing.height + _NOTE_MARGIN
    height = notes_top + len(drawing.notes) * _NOTE_LINE + (_NOTE_MARGIN if drawing.notes else 0)
    out = [
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width:.1f} '
        f'{height:.1f}" width="{width:.1f}mm" height="{height:.1f}mm" '
        'font-family="Helvetica, Arial, sans-serif" role="img" '
        'aria-label="Template single-line diagram">'
    ]
    for w in drawing.wires:
        pts = " ".join(f"{x:.1f},{y:.1f}" for x, y in w.points)
        out.append(
            f'<polyline points="{pts}" fill="none" stroke="{stroke[w.kind]}" stroke-width="0.5"/>'
        )
    # Labels after every wire, with a white halo, so no wire is drawn across a label.
    for w in drawing.wires:
        out.append(
            f'<text x="{w.label_x:.1f}" y="{w.label_y:.1f}" font-size="2.6" '
            f'fill="{stroke[w.kind]}" text-anchor="middle" paint-order="stroke" '
            f'stroke="#ffffff" stroke-width="0.8">{escape(w.label)}</text>'
        )
    for b in drawing.boxes:
        out.append(
            f'<rect x="{b.x:.1f}" y="{b.y:.1f}" width="{BOX_W}" height="{BOX_H}" rx="1.5" '
            f'fill="{fill[b.kind]}" stroke="#0f172a" stroke-width="0.35"/>'
        )
        for n, line in enumerate(b.lines[:4]):
            weight = ' font-weight="bold"' if n == 0 else ""
            out.append(
                f'<text x="{b.x + 2:.1f}" y="{b.y + 5 + n * 4.5:.1f}" font-size="3"{weight}>'
                f"{escape(line)}</text>"
            )
    for n, note in enumerate(drawing.notes):
        out.append(
            f'<text x="{_NOTE_MARGIN:.1f}" y="{notes_top + (n + 1) * _NOTE_LINE:.1f}" '
            f'font-size="2.6" fill="#334155">{escape(note)}</text>'
        )
    out.append("</svg>")
    return "\n".join(out)
