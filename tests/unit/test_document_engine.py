"""Document engine: package content, notices and reproducible rendering (Sprint 7).

# SYNTHETIC TEST FIXTURE — not design data. Every value below is an invented placeholder used
# only to exercise layout and notices; none of it is engineering guidance.
"""

from __future__ import annotations

import io
from datetime import UTC, date, datetime
from xml.sax.saxutils import escape

import ezdxf
from reportlab.lib.pagesizes import A4, landscape, letter

from document_engine.dxf import render_dxf
from document_engine.model import DocumentType
from document_engine.package import (
    CableItem,
    EquipmentItem,
    PackageInput,
    ResultRow,
    RunItem,
    StringItem,
    boq_rows,
    build_package,
    length_text,
    package_notices,
)
from document_engine.render import csv_cell, page_size, pdf_text, render_csv, render_pdf
from document_engine.sld import build_sld, to_svg

UNVERIFIED = "Engineering worksheet — jurisdiction compliance not verified"
VERIFIED = "Jurisdiction profile verified — engineer review still required before issue"


# SYNTHETIC TEST FIXTURE — not design data
def run(module_key: str = "pv_strings", **overrides: object) -> RunItem:
    data: dict[str, object] = {
        "run_id": "run-1",
        "module_key": module_key,
        "module_title": "PV string calculation",
        "calculation_version": "1.1.0",
        "engine_version": "0.1.0",
        "git_commit": "0" * 40,
        "created_at": datetime(2026, 12, 5, tzinfo=UTC),
        "created_by": "Asha",
        "input_sha256": "a" * 64,
        "inputs_current": True,
        "rule_pack": "None selected",
        "jurisdiction_status": "unverified",
        "worksheet_label": UNVERIFIED,
        "results": [
            ResultRow(
                kind="check",
                key="syn.check",
                scope="MPPT 1",
                value="1",
                limit="2",
                unit="V",
                status="PASS",
                explanation="SYNTHETIC Σ ≤ limit",
            ),
            ResultRow(
                kind="check",
                key="syn.other",
                scope="MPPT 1",
                value=None,
                limit=None,
                unit="A",
                status="NOT CHECKED",
                explanation="SYNTHETIC no rule pack",
            ),
        ],
        "inputs": [("strings[0].mppt_number", "1")],
    }
    data.update(overrides)
    return RunItem.model_validate(data)


# SYNTHETIC TEST FIXTURE — not design data
def package(**overrides: object) -> PackageInput:
    data: dict[str, object] = {
        "organization_name": "SYNTHETIC Org",
        "project_number": "PRJ-0001",
        "project_name": "SYNTHETIC rooftop",
        "site_address": "SYNTHETIC address",
        "country_code": "IN",
        "unit_system": "metric",
        "revision_code": "R0",
        "revision_status": "draft",
        "package_number": 3,
        "generated_by": "Asha",
        "issue_date": date(2026, 12, 5),
        "jurisdiction_label": UNVERIFIED,
        "jurisdiction_verified": False,
        "rule_pack": None,
        "equipment": [
            EquipmentItem(
                tag="INV-1",
                equipment_type="inverter",
                manufacturer="SYN",
                model="SYN-I",
                verified_status="unverified",
                source_type="manual",
                ratings=[("max dc input voltage", "0 V")],
            )
        ],
        "strings": [
            StringItem(
                inverter="INV-1 SYN SYN-I",
                mppt_number=1,
                modules_per_string=10,
                parallel_string_count=2,
                module="SYN-M",
            )
        ],
        "cables": [
            CableItem(
                tag="C1",
                circuit_kind="dc_string",
                phase="dc",
                from_label="A",
                to_label="B",
                one_way_length_m="30",
            )
        ],
        "runs": [run()],
        "expected_modules": [("pv_strings", "PV string calculation"), ("cables", "Cable calc")],
    }
    data.update(overrides)
    return PackageInput.model_validate(data)


def test_package_order_numbers_and_blank_signatures() -> None:
    docs = build_package(package())
    assert [d.document_type for d in docs] == [
        DocumentType.PACKAGE_INDEX,
        DocumentType.SINGLE_LINE_DIAGRAM,
        DocumentType.EQUIPMENT_SCHEDULE,
        DocumentType.STRING_SCHEDULE,
        DocumentType.CABLE_SCHEDULE,
        DocumentType.BOQ,
        DocumentType.CALCULATION_REPORT,
    ]
    assert docs[-1].title_block.document_number == "PRJ-0001-CALC-PV-STRINGS"
    for d in docs:
        assert d.title_block.checked_by == ""
        assert d.title_block.approved_by == ""
        assert d.title_block.package_label == "Draft package 3"
        assert d.title_block.jurisdiction_reference == UNVERIFIED
    index_rows = docs[0].tables[0].rows
    assert [r[0] for r in index_rows] == [d.title_block.document_number for d in docs]


def test_notices_name_every_gap() -> None:
    notices = package_notices(package())
    assert UNVERIFIED in notices
    assert any("No rule pack is selected" in n for n in notices)
    assert any("not verified against a datasheet: INV-1" in n for n in notices)
    assert any("Cable calc: no calculation run" in n for n in notices)
    assert any("1 NOT CHECKED" in n for n in notices)

    stale = package_notices(package(runs=[run(inputs_current=False)], equipment=[]))
    assert any("design changed after the run" in n for n in stale)
    assert any("No equipment is recorded" in n for n in stale)


def test_verified_jurisdiction_has_no_unverified_notice() -> None:
    clean = package(
        jurisdiction_label=VERIFIED,
        jurisdiction_verified=True,
        rule_pack="SYNTHETIC pack v1",
        runs=[],
        expected_modules=[],
        equipment=[],
    )
    notices = package_notices(clean)
    assert UNVERIFIED not in notices
    assert not any("rule pack" in n for n in notices)


def test_schedules_show_values_as_entered() -> None:
    docs = {d.document_type: d for d in build_package(package(unit_system="imperial"))}
    strings = docs[DocumentType.STRING_SCHEDULE]
    assert strings.tables[0].rows == [["INV-1 SYN SYN-I", "1", "SYN-M", "10", "2", "20", "-", "-"]]
    cables = docs[DocumentType.CABLE_SCHEDULE].tables[0].rows[0]
    assert cables[5] == "30 m (98.4 ft)"
    assert cables[6] == "Engineer selection required"
    report = docs[DocumentType.CALCULATION_REPORT]
    assert UNVERIFIED in report.sections[0].notices
    assert "Check results: 1 PASS, 1 NOT CHECKED" in report.sections[0].paragraphs


def test_length_text() -> None:
    assert length_text(None, "metric") == "-"
    assert length_text("12.5", "metric") == "12.5 m"
    assert length_text("0.3048", "imperial") == "0.3048 m (1.0 ft)"


def test_pdf_is_reproducible_and_sized_by_country() -> None:
    docs = build_package(package())
    first = render_pdf(docs[-1], "IN")
    assert first.startswith(b"%PDF")
    assert first == render_pdf(docs[-1], "IN")
    assert render_pdf(docs[-1], "US") != first
    assert page_size("IN") == landscape(A4)
    assert page_size("US") == landscape(letter)


def test_pdf_text_keeps_symbols_readable() -> None:
    assert pdf_text("Σ I ≤ 10 Ω — 25 °C") == "sum  I <= 10 ohm — 25 °C"
    assert pdf_text("日本") == "??"


def test_csv_has_bom_and_header() -> None:
    docs = build_package(package())
    data = render_csv(docs[3].tables[0])
    assert data.startswith(b"\xef\xbb\xbf")
    lines = data.decode("utf-8-sig").splitlines()
    assert lines[0].startswith("Inverter,MPPT,Module")
    assert len(lines) == 2


def test_csv_neutralises_formulas() -> None:
    assert csv_cell("=HYPERLINK(1)") == "'=HYPERLINK(1)"
    assert csv_cell("+1+1") == "'+1+1"
    assert csv_cell("@SUM(A1)") == "'@SUM(A1)"
    assert csv_cell("-2+3") == "'-2+3"
    assert csv_cell("-5.5") == "-5.5"
    assert csv_cell("-") == "-"
    assert csv_cell("INV-1") == "INV-1"
    evil = package(
        cables=[CableItem(tag="=cmd", circuit_kind="dc", phase="dc", from_label="+x", to_label="B")]
    )
    data = render_csv(build_package(evil)[4].tables[0]).decode("utf-8-sig")
    assert "'=cmd" in data
    assert "'+x" in data


# SYNTHETIC TEST FIXTURE — not design data
AC_RUNS = [
    CableItem(
        tag="C2",
        circuit_kind="ac_inverter_output",
        phase="three_phase",
        from_label="inv-1",
        to_label="ACDB",
        one_way_length_m="20",
        cable="SYN 16 (16 mm²), SYNTHETIC table",
    ),
    CableItem(
        tag="C3",
        circuit_kind="ac_feeder",
        phase="three_phase",
        from_label="ACDB",
        to_label="Main panel",
        one_way_length_m="45",
    ),
]


def test_sld_follows_the_structured_data() -> None:
    strings = [
        StringItem(
            inverter="INV-1 SYN SYN-I",
            mppt_number=m,
            modules_per_string=10,
            parallel_string_count=2,
            module="SYN-M",
        )
        for m in (2, 1)
    ]
    drawing = build_sld(package(strings=strings, cables=[*AC_RUNS]))
    kinds = [b.kind for b in drawing.boxes]
    assert kinds.count("array") == 2
    assert kinds.count("inverter") == 1
    nodes = {b.lines[0]: b for b in drawing.boxes if b.kind == "node"}
    assert set(nodes) == {"ACDB", "Main panel"}
    inverter = next(b for b in drawing.boxes if b.kind == "inverter")
    # Placed by distance from the inverter (tag matched without regard to case).
    assert inverter.x < nodes["ACDB"].x < nodes["Main panel"].x
    labels = [w.label for w in drawing.wires if w.kind == "ac"]
    assert labels == ["C2 / SYN 16 (16 mm²) / 20 m", "C3 / 45 m"]
    arrays = [b.lines[0] for b in drawing.boxes if b.kind == "array"]
    assert arrays == ["PV strings - MPPT 1", "PV strings - MPPT 2"]
    assert any("Not shown: protection devices" in n for n in drawing.notes)


def test_sld_says_what_is_missing() -> None:
    drawing = build_sld(package(strings=[], equipment=[], cables=[AC_RUNS[1]]))
    assert "No inverter is recorded on this revision." in drawing.notes
    assert "No strings are recorded on this revision." in drawing.notes
    assert any("No AC cable run starts at an inverter" in n for n in drawing.notes)


def test_svg_preview_shows_missing_data_notes() -> None:
    drawing = build_sld(package(strings=[], equipment=[], cables=[AC_RUNS[1]]))
    svg = to_svg(drawing)
    for note in drawing.notes:
        assert escape(note) in svg
    assert "No strings are recorded on this revision." in svg


def test_svg_escapes_text() -> None:
    evil = [
        CableItem(
            tag="<script>",
            circuit_kind="ac_feeder",
            phase="single_phase",
            from_label="INV-1",
            to_label="<b>x</b>",
            one_way_length_m="1",
        )
    ]
    svg = to_svg(build_sld(package(cables=evil)))
    assert "<script>" not in svg
    assert "&lt;script&gt;" in svg


def test_dxf_is_reproducible_with_layers_and_no_dwg_claim() -> None:
    doc = build_package(package(cables=[*AC_RUNS]))[1]
    data = render_dxf(doc)
    assert data == render_dxf(doc)
    parsed = ezdxf.read(io.StringIO(data.decode()))
    layers = {layer.dxf.name for layer in parsed.layers}
    assert {"PV_ARRAY", "INVERTER", "AC_NODE", "AC_CABLE", "TITLE"} <= layers
    texts = [e.dxf.text for e in parsed.modelspace().query("TEXT")]
    assert "DXF export. This is not a DWG file." in texts
    assert any("Approved by: (blank until approved)" in t for t in texts)


def test_boq_uses_structured_quantities_only() -> None:
    module = EquipmentItem(
        tag="",
        equipment_type="module",
        manufacturer="SYN",
        model="SYN-M",
        quantity=25,
        verified_status="verified",
        source_type="catalogue",
    )
    inp = package(
        equipment=[module],
        strings=[
            StringItem(
                inverter="INV",
                mppt_number=1,
                modules_per_string=10,
                parallel_string_count=2,
                module="SYN SYN-M",
            )
        ],
        cables=[
            *AC_RUNS,
            CableItem(
                tag="C4",
                circuit_kind="dc_string",
                phase="dc",
                from_label="A",
                to_label="B",
                cable="SYN 16 (16 mm²), SYNTHETIC table",
                one_way_length_m="5",
            ),
            CableItem(tag="C5", circuit_kind="dc_string", phase="dc", from_label="A", to_label="B"),
        ],
        currency="INR",
    )
    rows, notices = boq_rows(inp)
    assert ["module", "SYN SYN-M", "20", "nos", "String layout (modules in strings)"] in rows
    assert ["strings", "PV strings", "2", "nos", "String layout"] in rows
    assert [
        "cable",
        "SYN 16 (16 mm²), SYNTHETIC table",
        "25",
        "m route (one-way)",
        "Cable runs: sum of route lengths",
    ] in rows
    assert any("quantity entered (25) differs from the string layout (20)" in n for n in notices)
    assert any("C5: route length not entered" in n for n in notices)
    assert any("Conductor count" in n for n in notices)
    assert not any(r[0] in {"mounting", "rail", "tray"} for r in rows)


def test_title_block_with_logo_and_client_is_reproducible() -> None:
    from PIL import Image

    buf = io.BytesIO()
    Image.new("RGBA", (120, 90), (30, 58, 138, 255)).save(buf, format="PNG")
    inp = package(client_name="SYNTHETIC Client", location="1.000000, 2.000000")
    doc = build_package(inp)[0]
    assert doc.title_block.client_name == "SYNTHETIC Client"
    assert doc.title_block.checked_by == ""
    assert doc.title_block.approved_by == ""
    with_logo = render_pdf(doc, "IN", buf.getvalue())
    assert with_logo == render_pdf(doc, "IN", buf.getvalue())
    assert with_logo != render_pdf(doc, "IN")
    # A project without a client says so rather than leaving the box empty.
    assert build_package(package())[0].title_block.client_name == "Client not recorded"


def test_sld_labels_and_box_text_never_overlap() -> None:
    from document_engine.model import BOX_TEXT_CHAR_W, BOX_W, LABEL_CHAR_W, LABEL_H

    # SYNTHETIC TEST FIXTURE — not design data
    strings = [
        StringItem(
            inverter="INV-1 SYNTHETIC Very Long Manufacturer Name SYN-INVERTER-MODEL-XL",
            mppt_number=m,
            modules_per_string=10,
            parallel_string_count=2,
            module="SYNTHETIC module with an unusually long model designation 550W",
        )
        for m in (1, 2, 3, 4)
    ]
    cables = [
        CableItem(
            tag=f"C{n}",
            circuit_kind="ac_feeder",
            phase="three_phase",
            from_label="INV-1",
            to_label=f"Distribution board {n}",
            one_way_length_m="125.5",
            cable="SYN 240 (240 mm²) four-core armoured, SYNTHETIC table",
        )
        for n in range(1, 4)
    ]
    drawing = build_sld(package(strings=strings, cables=cables))
    rects = [(b.x, b.y, b.x + BOX_W, b.y + 22.0) for b in drawing.boxes]
    for w in drawing.wires:
        half = len(w.label) * LABEL_CHAR_W / 2
        rect = (w.label_x - half, w.label_y - LABEL_H + 0.6, w.label_x + half, w.label_y + 0.6)
        for other in rects:
            assert not (
                rect[0] < other[2]
                and other[0] < rect[2]
                and rect[1] < other[3]
                and other[1] < rect[3]
            ), w.label
        rects.append(rect)
    for b in drawing.boxes:
        for line in b.lines:
            assert len(line) * BOX_TEXT_CHAR_W <= BOX_W - 4
    assert any(line.endswith("...") for b in drawing.boxes for line in b.lines)
    # Labels in the SVG are at the layout's positions.
    svg = to_svg(drawing)
    first = drawing.wires[0]
    assert f'x="{first.label_x:.1f}" y="{first.label_y:.1f}"' in svg


def test_sld_labels_stay_apart_when_many_runs_share_one_route() -> None:
    """Codex review on PR 15: with more parallel runs than nearby slots, labels must still not
    stack on top of each other, and must stay inside the drawing."""
    from document_engine.model import LABEL_CHAR_W, LABEL_H

    # SYNTHETIC TEST FIXTURE — not design data
    strings = [
        StringItem(
            inverter="INV-1",
            mppt_number=1,
            modules_per_string=10,
            parallel_string_count=1,
            module="SYN-MOD",
        )
    ]
    cables = [
        CableItem(
            tag=f"C{n:02d}",
            circuit_kind="ac_feeder",
            phase="three_phase",
            from_label="INV-1",
            to_label="Main board",
            one_way_length_m="10",
            cable="SYN 16 (16 mm²)",
        )
        for n in range(1, 31)
    ]
    drawing = build_sld(package(strings=strings, cables=cables))
    rects = []
    for w in drawing.wires:
        half = len(w.label) * LABEL_CHAR_W / 2
        rect = (w.label_x - half, w.label_y - LABEL_H + 0.6, w.label_x + half, w.label_y + 0.6)
        assert rect[1] >= 0
        assert rect[3] <= drawing.height
        for other in rects:
            assert not (
                rect[0] < other[2]
                and other[0] < rect[2]
                and rect[1] < other[3]
                and other[1] < rect[3]
            ), w.label
        rects.append(rect)


def test_issued_package_names_recorded_signoffs_and_ticks_the_purpose() -> None:
    from datetime import date

    from document_engine.package import IssueInfo

    # SYNTHETIC TEST FIXTURE — not design data. Names are synthetic test users.
    issue = IssueInfo(
        purpose_code="B",
        prepared_by="Synthetic Designer",
        checked_by="Synthetic Checker",
        approved_by="Synthetic Approver",
        approved_on=date(2026, 12, 4),
        issued_by="Synthetic Approver",
        source_package_number=3,
        note="For the client's approval.",
    )
    draft = package(cables=[*AC_RUNS])
    issued = draft.model_copy(update={"package_number": 4, "issue": issue})
    docs = build_package(issued)
    for d in docs:
        tb = d.title_block
        assert tb.issued
        assert (tb.drawn_by, tb.checked_by, tb.approved_by) == (
            "Synthetic Designer",
            "Synthetic Checker",
            "Synthetic Approver",
        )
        assert tb.issue_purpose == "Issued for approval"
        assert tb.package_label == "Issued package 4 (from draft package 3)"
        assert "NOT A PERMIT" in tb.stamp
        assert tb.jurisdiction_reference == UNVERIFIED  # still shown when issued
    index = docs[0]
    assert {r[3] for r in index.tables[0].rows} == {"Issued (B)"}
    stamp = " ".join(index.sections[0].paragraphs)
    assert "no seal or signature" in stamp
    assert "Not a permit, interconnection or authority approval" in stamp
    # The issued PDF renders reproducibly and differs from the draft.
    assert render_pdf(docs[1], "IN") == render_pdf(docs[1], "IN")
    assert render_pdf(docs[1], "IN") != render_pdf(build_package(draft)[1], "IN")
    texts = [
        e.dxf.text
        for e in ezdxf.read(io.StringIO(render_dxf(docs[1]).decode())).modelspace().query("TEXT")
    ]
    assert any("Checked by: Synthetic Checker" in t for t in texts)
    assert "DXF export. This is not a DWG file." in texts
    # A draft never carries names or a ticked purpose.
    for d in build_package(draft):
        assert not d.title_block.issued
        assert d.title_block.approved_by == ""
