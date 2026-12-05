"""Build a document package from a project's structured data (blueprint 19, Sprints 7-8).

A package is a draft for engineering review unless its snapshot carries an ``issue`` block:
then it is the re-rendering of an approved draft, issued by an approving engineer, with the
prepared/checked/approved names copied from the recorded sign-offs (ADR 0014).

Every value shown comes from the input snapshot: equipment snapshots, strings, cable runs and
stored calculation runs. Nothing here calculates an engineering value. Missing or stale data
becomes a visible notice in the package index and in the affected document.
"""

from __future__ import annotations

from collections import Counter
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from .model import (
    DOCUMENT_CODES,
    DOCUMENT_TITLES,
    ISSUE_PURPOSES,
    NOT_AUTHORITY_APPROVAL,
    Document,
    DocumentType,
    Section,
    Table,
    TitleBlock,
)

TEMPLATE_VERSION = "1.1.0"
FEET_PER_METRE_DIVISOR = Decimal("0.3048")  # 1 ft = 0.3048 m exactly (international foot)
STATUSES = ("PASS", "FAIL", "WARNING", "NOT CHECKED", "NOT APPLICABLE")


class EquipmentItem(BaseModel):
    model_config = ConfigDict(frozen=True)

    tag: str
    equipment_type: str
    manufacturer: str
    model: str
    datasheet_revision: str = ""
    quantity: int | None = None
    verified_status: str
    source_type: str
    ratings: list[tuple[str, str]] = Field(default_factory=list)


class StringItem(BaseModel):
    model_config = ConfigDict(frozen=True)

    inverter: str
    mppt_number: int
    modules_per_string: int
    parallel_string_count: int
    module: str
    orientation_group: str = ""
    tilt_degrees: str | None = None


class CableItem(BaseModel):
    model_config = ConfigDict(frozen=True)

    tag: str
    circuit_kind: str
    phase: str
    from_label: str
    to_label: str
    one_way_length_m: str | None = None
    cable: str = ""
    design_current_a: str | None = None
    voltage_drop_limit_pct: str | None = None
    voltage_drop_limit_source: str = ""


class ResultRow(BaseModel):
    model_config = ConfigDict(frozen=True)

    kind: str  # "value" or "check"
    key: str
    scope: str
    value: str | None
    limit: str | None
    unit: str
    status: str | None
    explanation: str
    source: str = ""


class RunItem(BaseModel):
    model_config = ConfigDict(frozen=True)

    run_id: str
    module_key: str
    module_title: str
    calculation_version: str
    engine_version: str
    git_commit: str
    created_at: datetime
    created_by: str
    input_sha256: str
    inputs_current: bool | None
    rule_pack: str
    jurisdiction_status: str
    worksheet_label: str
    results: list[ResultRow]
    warnings: list[str] = Field(default_factory=list)
    errors: list[str] = Field(default_factory=list)
    inputs: list[tuple[str, str]] = Field(default_factory=list)


class IssueInfo(BaseModel):
    """Who issued an approved package and why. Every name is copied from a recorded sign-off or
    the package history; the software never types, guesses or adds a seal or signature."""

    model_config = ConfigDict(frozen=True)

    purpose_code: Literal["A", "B", "C", "D"]
    prepared_by: str  # who generated the approved draft package
    checked_by: str  # the independent check sign-off
    approved_by: str  # the approving engineer's sign-off
    approved_on: date
    issued_by: str
    source_package_number: int
    note: str = ""

    @property
    def purpose(self) -> str:
        return ISSUE_PURPOSES[self.purpose_code]


class PackageInput(BaseModel):
    """Everything a package is built from. Stored as the package's input snapshot."""

    model_config = ConfigDict(frozen=True)

    organization_name: str
    project_number: str
    project_name: str
    site_address: str
    country_code: str
    unit_system: str  # "metric" or "imperial"
    revision_code: str
    revision_status: str
    package_number: int
    generated_by: str
    issue_date: date
    jurisdiction_label: str
    jurisdiction_verified: bool
    rule_pack: str | None
    equipment: list[EquipmentItem]
    strings: list[StringItem]
    cables: list[CableItem]
    runs: list[RunItem]
    # Modules a complete package reports on: (module_key, title).
    expected_modules: list[tuple[str, str]]
    currency: str = ""
    # Title block (Sprint 8): client, coordinates and the organisation logo used. The logo is
    # referenced by file id and SHA-256 so the renderer draws exactly the image snapshotted.
    client_name: str = ""
    location: str = ""
    logo_file_id: str = ""
    logo_sha256: str = ""
    # Set only on an issued package (Sprint 8 part 3).
    issue: IssueInfo | None = None


def _dash(value: object | None) -> str:
    return "-" if value is None or value == "" else str(value)


def length_text(metres: str | None, unit_system: str) -> str:
    """Metres, plus feet for imperial projects (conversion only at the output boundary)."""
    if metres is None:
        return "-"
    try:
        m = Decimal(metres)
    except InvalidOperation:
        return metres
    if unit_system != "imperial":
        return f"{m} m"
    ft = (m / FEET_PER_METRE_DIVISOR).quantize(Decimal("0.1"))
    return f"{m} m ({ft} ft)"


def document_number(project_number: str, doc_type: DocumentType, suffix: str = "") -> str:
    code = DOCUMENT_CODES[doc_type]
    return f"{project_number}-{code}{'-' + suffix if suffix else ''}"


def _title_block(inp: PackageInput, title: str, number: str) -> TitleBlock:
    issue = inp.issue
    issued: dict[str, str] = {}
    if issue is not None:
        issued = {
            "package_label": (
                f"Issued package {inp.package_number} (from draft package "
                f"{issue.source_package_number})"
            ),
            "issue_purpose": issue.purpose,
            "issue_code": issue.purpose_code,
            "document_status": f"Issued - {issue.purpose}",
            "drawn_by": issue.prepared_by,
            "checked_by": issue.checked_by,
            "approved_by": issue.approved_by,
        }
    return TitleBlock(
        organization_name=inp.organization_name,
        project_number=inp.project_number,
        project_name=inp.project_name,
        site_address=inp.site_address or "Site address not recorded",
        client_name=inp.client_name or "Client not recorded",
        location=inp.location,
        document_title=title,
        document_number=number,
        revision_code=inp.revision_code,
        package_label=f"Draft package {inp.package_number}",
        drawn_by=f"{inp.generated_by} (generated)",
        issue_date=inp.issue_date,
        units="SI (metric)" if inp.unit_system != "imperial" else "SI, with feet shown",
        jurisdiction_reference=inp.jurisdiction_label,
        rule_pack_reference=inp.rule_pack or "No rule pack selected",
    ).model_copy(update=issued)


def _stamp_paragraphs(inp: PackageInput) -> list[str]:
    issue = inp.issue
    if issue is None:
        return [
            f"Design revision {inp.revision_code} ({inp.revision_status}), draft package"
            f" {inp.package_number}, generated {inp.issue_date.isoformat()} by"
            f" {inp.generated_by}.",
            "Checked by and approved by are left blank. They are completed only by the"
            " responsible engineers during review and issue.",
        ]
    out = [
        f"Design revision {inp.revision_code}, issued package {inp.package_number}:"
        f" {issue.purpose}. Issued {inp.issue_date.isoformat()} by {issue.issued_by}.",
        f"Same content as draft package {issue.source_package_number}, prepared by"
        f" {issue.prepared_by}, checked by {issue.checked_by} and approved by"
        f" {issue.approved_by} on {issue.approved_on.isoformat()} (recorded review sign-offs;"
        " no seal or signature is generated by the software).",
        f"{NOT_AUTHORITY_APPROVAL}. Any required professional seal, permit, utility, DISCOM or"
        " authority approval is obtained separately.",
    ]
    if issue.note:
        out.append(f"Issue note: {issue.note}")
    return out


def package_notices(inp: PackageInput) -> list[str]:
    """Everything a reviewer must know before relying on the package."""
    notices: list[str] = []
    if not inp.jurisdiction_verified:
        notices.append(inp.jurisdiction_label)
    if inp.rule_pack is None:
        notices.append(
            "No rule pack is selected: checks that need jurisdiction values are NOT CHECKED."
        )
    unverified = [e.tag or e.model for e in inp.equipment if e.verified_status != "verified"]
    if unverified:
        notices.append(
            f"{len(unverified)} equipment item(s) are not verified against a datasheet:"
            f" {', '.join(unverified)}. Engineer review required."
        )
    if not inp.equipment:
        notices.append("No equipment is recorded on this design revision.")
    by_module = {r.module_key: r for r in inp.runs}
    for key, title in inp.expected_modules:
        run = by_module.get(key)
        if run is None:
            notices.append(f"{title}: no calculation run on this revision; report not included.")
        elif run.inputs_current is False:
            notices.append(
                f"{title}: the design changed after the run used here. Re-run before relying on"
                " the report."
            )
        elif run.errors:
            notices.append(f"{title}: the run reported errors.")
    for run in inp.runs:
        counts = Counter(r.status for r in run.results if r.kind == "check")
        open_items = [f"{counts[s]} {s}" for s in ("FAIL", "WARNING", "NOT CHECKED") if counts[s]]
        if open_items:
            notices.append(f"{run.module_title}: {', '.join(open_items)}.")
    return notices


def equipment_schedule(inp: PackageInput) -> Document:
    rows = [
        [
            _dash(e.tag),
            e.equipment_type,
            e.manufacturer,
            e.model,
            _dash(e.datasheet_revision),
            _dash(e.quantity),
            "; ".join(f"{label}: {value}" for label, value in e.ratings) or "-",
            "Verified" if e.verified_status == "verified" else "Not verified",
        ]
        for e in sorted(inp.equipment, key=lambda e: (e.equipment_type, e.tag, e.model))
    ]
    number = document_number(inp.project_number, DocumentType.EQUIPMENT_SCHEDULE)
    return Document(
        document_type=DocumentType.EQUIPMENT_SCHEDULE,
        template_version=TEMPLATE_VERSION,
        title_block=_title_block(inp, DOCUMENT_TITLES[DocumentType.EQUIPMENT_SCHEDULE], number),
        sections=[
            Section(
                heading="Equipment",
                paragraphs=[
                    "Ratings are the values stored in the project's equipment snapshots for this"
                    " design revision, with the datasheet revision they were taken from."
                ],
                notices=[n for n in package_notices(inp) if "equipment" in n.lower()],
                table=Table(
                    columns=[
                        "Tag",
                        "Type",
                        "Manufacturer",
                        "Model",
                        "Datasheet rev.",
                        "Qty",
                        "Key ratings",
                        "Datasheet check",
                    ],
                    rows=rows,
                    widths=[1, 1.2, 1.4, 1.6, 1, 0.6, 3.2, 1.2],
                ),
            )
        ],
    )


def string_schedule(inp: PackageInput) -> Document:
    ordered = sorted(inp.strings, key=lambda s: (s.inverter, s.mppt_number, s.orientation_group))
    rows = [
        [
            s.inverter,
            str(s.mppt_number),
            s.module,
            str(s.modules_per_string),
            str(s.parallel_string_count),
            str(s.modules_per_string * s.parallel_string_count),
            _dash(s.orientation_group),
            _dash(s.tilt_degrees),
        ]
        for s in ordered
    ]
    total = sum(s.modules_per_string * s.parallel_string_count for s in inp.strings)
    number = document_number(inp.project_number, DocumentType.STRING_SCHEDULE)
    return Document(
        document_type=DocumentType.STRING_SCHEDULE,
        template_version=TEMPLATE_VERSION,
        title_block=_title_block(inp, DOCUMENT_TITLES[DocumentType.STRING_SCHEDULE], number),
        sections=[
            Section(
                heading="Strings by inverter and MPPT",
                paragraphs=[f"Modules in strings (count of entered strings): {total}."],
                table=Table(
                    columns=[
                        "Inverter",
                        "MPPT",
                        "Module",
                        "Modules / string",
                        "Parallel strings",
                        "Modules",
                        "Orientation group",
                        "Tilt (deg)",
                    ],
                    rows=rows,
                    widths=[2, 0.7, 2.2, 1.1, 1.1, 0.9, 1.4, 0.9],
                ),
            )
        ],
    )


def cable_schedule(inp: PackageInput) -> Document:
    rows = [
        [
            c.tag,
            c.circuit_kind.replace("_", " "),
            c.phase.replace("_", " "),
            _dash(c.from_label),
            _dash(c.to_label),
            length_text(c.one_way_length_m, inp.unit_system),
            c.cable or "Engineer selection required",
            f"{c.design_current_a} A" if c.design_current_a else "-",
            (
                f"{c.voltage_drop_limit_pct} % ({c.voltage_drop_limit_source})"
                if c.voltage_drop_limit_pct
                else "From rule pack, if selected"
            ),
        ]
        for c in sorted(inp.cables, key=lambda c: c.tag)
    ]
    number = document_number(inp.project_number, DocumentType.CABLE_SCHEDULE)
    return Document(
        document_type=DocumentType.CABLE_SCHEDULE,
        template_version=TEMPLATE_VERSION,
        title_block=_title_block(inp, DOCUMENT_TITLES[DocumentType.CABLE_SCHEDULE], number),
        sections=[
            Section(
                heading="Cable runs",
                paragraphs=[
                    "Lengths are one-way route lengths as entered. Cable sizes come from the"
                    " selected cable table row; ampacity and voltage-drop results are in the"
                    " cable calculation report."
                ],
                table=Table(
                    columns=[
                        "Tag",
                        "Circuit",
                        "Phase",
                        "From",
                        "To",
                        "One-way length",
                        "Cable",
                        "Design current",
                        "Voltage-drop limit",
                    ],
                    rows=rows,
                    widths=[0.8, 1.1, 0.9, 1.3, 1.3, 1.2, 2, 1, 1.8],
                ),
            )
        ],
    )


def calculation_report(inp: PackageInput, run: RunItem) -> Document:
    counts = Counter(r.status for r in run.results if r.kind == "check")
    summary = ", ".join(f"{counts[s]} {s}" for s in STATUSES if counts[s]) or "No checks."
    notices = [run.worksheet_label]
    if run.inputs_current is False:
        notices.append(
            "The design changed after this run. Re-run the calculation before relying on it."
        )
    notices.extend(run.errors)
    values = [r for r in run.results if r.kind == "value"]
    checks = [r for r in run.results if r.kind == "check"]
    number = document_number(
        inp.project_number,
        DocumentType.CALCULATION_REPORT,
        run.module_key.upper().replace("_", "-"),
    )
    return Document(
        document_type=DocumentType.CALCULATION_REPORT,
        template_version=TEMPLATE_VERSION,
        title_block=_title_block(
            inp, f"{DOCUMENT_TITLES[DocumentType.CALCULATION_REPORT]} - {run.module_title}", number
        ),
        sections=[
            Section(
                heading="Summary",
                paragraphs=[
                    f"Check results: {summary}",
                    "PASS means the calculation check passed. It is not an approval.",
                ],
                notices=notices,
            ),
            Section(
                heading="Calculation basis",
                table=Table(
                    columns=["Item", "Recorded"],
                    rows=[
                        ["Calculation", f"{run.module_key} version {run.calculation_version}"],
                        ["Engine", f"{run.engine_version} (code {run.git_commit[:12]})"],
                        ["Run", f"{run.run_id} by {run.created_by}"],
                        ["Run at (UTC)", run.created_at.strftime("%Y-%m-%d %H:%M")],
                        ["Input fingerprint (SHA-256)", run.input_sha256],
                        ["Jurisdiction status", run.jurisdiction_status],
                        ["Rule pack", run.rule_pack],
                    ],
                    widths=[1, 3],
                ),
            ),
            Section(
                heading="Checks",
                table=Table(
                    columns=["Check", "Scope", "Value", "Limit", "Unit", "Status", "Explanation"],
                    rows=[
                        [
                            c.key,
                            c.scope,
                            _dash(c.value),
                            _dash(c.limit),
                            c.unit,
                            _dash(c.status),
                            c.explanation + (f" Source: {c.source}" if c.source else ""),
                        ]
                        for c in checks
                    ],
                    widths=[1.6, 1.2, 0.9, 0.9, 0.6, 1, 4],
                ),
            ),
            Section(
                heading="Calculated values",
                table=Table(
                    columns=["Value", "Scope", "Result", "Unit", "Method"],
                    rows=[[v.key, v.scope, _dash(v.value), v.unit, v.explanation] for v in values],
                    widths=[1.6, 1.4, 1, 0.6, 4],
                ),
            ),
            Section(heading="Warnings", paragraphs=run.warnings or ["None."]),
            Section(
                heading="Inputs used",
                paragraphs=["Exactly as stored in the run's input snapshot."],
                table=Table(columns=["Input", "Value"], rows=[[k, v] for k, v in run.inputs]),
            ),
        ],
    )


def boq_rows(inp: PackageInput) -> tuple[list[list[str]], list[str]]:
    """Quantities supported by structured inputs only (blueprint 18). Nothing is priced and
    nothing is inferred from capacity (no rails, clamps, trays, trenches or steel)."""
    rows: list[list[str]] = []
    notices: list[str] = []
    in_strings: dict[str, int] = {}
    for s in inp.strings:
        in_strings[s.module] = in_strings.get(s.module, 0) + (
            s.modules_per_string * s.parallel_string_count
        )
    for e in sorted(inp.equipment, key=lambda e: (e.equipment_type, e.tag, e.model)):
        label = " ".join(x for x in (e.tag, e.manufacturer, e.model) if x)
        qty = "-" if e.quantity is None else str(e.quantity)
        rows.append([e.equipment_type, label, qty, "nos", "Equipment entry on the revision"])
        if (
            e.equipment_type == "module"
            and label in in_strings
            and e.quantity is not None
            and e.quantity != in_strings[label]
        ):
            notices.append(
                f"{label}: quantity entered ({e.quantity}) differs from the string layout"
                f" ({in_strings[label]}). Engineer review required."
            )
        if e.quantity is None:
            notices.append(f"{label}: quantity not entered.")
    for module, count in sorted(in_strings.items()):
        rows.append(["module", module, str(count), "nos", "String layout (modules in strings)"])
    strings = sum(s.parallel_string_count for s in inp.strings)
    if strings:
        rows.append(["strings", "PV strings", str(strings), "nos", "String layout"])
    by_cable: dict[str, Decimal] = {}
    for c in inp.cables:
        key = c.cable or f"{c.tag}: cable not selected"
        if c.one_way_length_m is None:
            notices.append(f"Cable run {c.tag}: route length not entered; not in the BOQ.")
            continue
        by_cable[key] = by_cable.get(key, Decimal(0)) + Decimal(c.one_way_length_m)
    for key, total in sorted(by_cable.items()):
        rows.append(
            ["cable", key, str(total), "m route (one-way)", "Cable runs: sum of route lengths"]
        )
    if inp.cables:
        notices.append(
            "Cable quantities are one-way route lengths. Conductor count, spare length and"
            " terminations are not applied; the engineer sets them."
        )
    return rows, notices


def boq(inp: PackageInput) -> Document:
    rows, notices = boq_rows(inp)
    number = document_number(inp.project_number, DocumentType.BOQ)
    return Document(
        document_type=DocumentType.BOQ,
        template_version=TEMPLATE_VERSION,
        title_block=_title_block(inp, DOCUMENT_TITLES[DocumentType.BOQ], number),
        sections=[
            Section(
                heading="Quantities from structured data",
                paragraphs=[
                    "Only quantities supported by the revision's structured inputs are listed."
                    " Mounting, rails, clamps, trays, trenches and structural items are not"
                    " inferred; add them by manual take-off.",
                    f"Not priced. Rates, tax and currency ({inp.currency or 'not set'}) are"
                    " added during estimating.",
                ],
                notices=notices,
                table=Table(
                    columns=["Category", "Item", "Qty", "Unit", "Source"],
                    rows=rows,
                    widths=[1, 3.4, 0.8, 1.4, 2.6],
                ),
            )
        ],
    )


def single_line_diagram(inp: PackageInput) -> Document:
    from .sld import build_sld

    drawing = build_sld(inp)
    number = document_number(inp.project_number, DocumentType.SINGLE_LINE_DIAGRAM)
    return Document(
        document_type=DocumentType.SINGLE_LINE_DIAGRAM,
        template_version=TEMPLATE_VERSION,
        title_block=_title_block(inp, DOCUMENT_TITLES[DocumentType.SINGLE_LINE_DIAGRAM], number),
        sections=[Section(heading="Diagram", notices=drawing.notes, drawing=drawing)],
    )


def package_index(inp: PackageInput, documents: list[Document]) -> Document:
    number = document_number(inp.project_number, DocumentType.PACKAGE_INDEX)
    status = f"Issued ({inp.issue.purpose_code})" if inp.issue else "Draft"
    listed = [(number, DOCUMENT_TITLES[DocumentType.PACKAGE_INDEX])] + [
        (d.title_block.document_number, d.title_block.document_title) for d in documents
    ]
    return Document(
        document_type=DocumentType.PACKAGE_INDEX,
        template_version=TEMPLATE_VERSION,
        title_block=_title_block(inp, DOCUMENT_TITLES[DocumentType.PACKAGE_INDEX], number),
        sections=[
            Section(
                heading="Revision stamp",
                paragraphs=_stamp_paragraphs(inp),
            ),
            Section(heading="Before relying on this package", notices=package_notices(inp)),
            Section(
                heading="Documents",
                table=Table(
                    columns=["Document number", "Title", "Revision", "Status"],
                    rows=[[n, t, inp.revision_code, status] for n, t in listed],
                    widths=[2, 4, 1, 1],
                ),
            ),
        ],
    )


def build_package(inp: PackageInput) -> list[Document]:
    """The package's documents, index first. Order and content depend only on ``inp``."""
    documents = [
        single_line_diagram(inp),
        equipment_schedule(inp),
        string_schedule(inp),
        cable_schedule(inp),
        boq(inp),
    ]
    order = {key: n for n, (key, _) in enumerate(inp.expected_modules)}
    for run in sorted(inp.runs, key=lambda r: (order.get(r.module_key, 99), r.module_key)):
        documents.append(calculation_report(inp, run))
    return [package_index(inp, documents), *documents]
