"""Gather a package snapshot from the database, and read packages back (ADR 0009)."""

from __future__ import annotations

import hashlib
import json
import uuid
from datetime import UTC, datetime
from typing import Any

from fastapi import HTTPException, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from azra_api.cables.models import CableRun, CableTable, CableTableRow
from azra_api.calculations import service as calculations
from azra_api.calculations.models import CalculationResult, CalculationRun, ResultKind, RunStatus
from azra_api.clients.models import Client
from azra_api.core.decimals import plain_decimal
from azra_api.design.models import DesignRevision, ProjectEquipmentSnapshot, PvString
from azra_api.documents.models import (
    BackgroundJob,
    DocumentPackage,
    GeneratedDocument,
    JobStatus,
    PackageStatus,
)
from azra_api.documents.schemas import (
    DocumentOut,
    JobOut,
    PackageOut,
    PackageSummary,
    PersonRef,
)
from azra_api.files.models import StoredFile
from azra_api.identity.models import Organization, User
from azra_api.projects.models import Project, VerifiedStatus
from azra_api.projects.service import (
    UNVERIFIED_LABEL,
    VERIFIED_LABEL,
    effective_status,
    get_authority,
)
from azra_api.rules import service as rules
from document_engine.model import ISSUE_PURPOSES
from document_engine.package import (
    CableItem,
    EquipmentItem,
    PackageInput,
    ResultRow,
    RunItem,
    StringItem,
)

JOB_TYPE = "document_package"
MAX_INPUT_ROWS = 400

# Display units for the typed specification fields (equipment/specs.py), by key suffix.
_SUFFIX_UNITS = (
    ("_pct_per_c", "%/°C"),
    ("_va", "VA"),
    ("_wh", "Wh"),
    ("_hz", "Hz"),
    ("_w", "W"),
    ("_v", "V"),
    ("_a", "A"),
    ("_c", "°C"),
)


def _rating(key: str, value: Any) -> tuple[str, str]:
    for suffix, unit in _SUFFIX_UNITS:
        if key.endswith(suffix):
            return key[: -len(suffix)].replace("_", " "), f"{value} {unit}"
    return key.replace("_", " "), str(value)


def ratings(specs: dict[str, Any]) -> list[tuple[str, str]]:
    if "parameters" in specs:
        return [
            (str(p.get("name", "")), f"{p.get('value', '')} {p.get('unit', '')}".strip())
            for p in specs["parameters"]
        ]
    return [_rating(k, v) for k, v in sorted(specs.items())]


def _flatten(prefix: str, data: Any, out: list[tuple[str, str]]) -> None:
    if isinstance(data, dict):
        for key in sorted(data):
            _flatten(f"{prefix}.{key}" if prefix else str(key), data[key], out)
    elif isinstance(data, list):
        if not data:
            out.append((prefix, "[]"))
        for n, item in enumerate(data):
            _flatten(f"{prefix}[{n}]", item, out)
    else:
        out.append((prefix, "-" if data is None else str(data)))


def run_inputs(snapshot: dict[str, Any], provenance: dict[str, Any]) -> list[tuple[str, str]]:
    """The run's stored inputs as path/value rows. The frozen rule-pack content is summarised by
    its name, version and fingerprint (its values are listed in the pack itself)."""
    data = dict(snapshot)
    pack = provenance.get("rule_pack")
    if data.get("rule_pack") is not None and isinstance(pack, dict):
        data["rule_pack"] = (
            f"{pack.get('name')} v{pack.get('version')} (sha256 {pack.get('content_sha256')})"
        )
    rows: list[tuple[str, str]] = []
    _flatten("", data, rows)
    if len(rows) > MAX_INPUT_ROWS:
        more = f"{len(rows) - MAX_INPUT_ROWS} more inputs are kept in the stored run."
        rows = [*rows[:MAX_INPUT_ROWS], ("...", more)]
    return rows


def _people(db: Session, ids: set[uuid.UUID | None]) -> dict[uuid.UUID, PersonRef]:
    real = {i for i in ids if i}
    if not real:
        return {}
    return {
        u.id: PersonRef(id=u.id, full_name=u.full_name)
        for u in db.scalars(select(User).where(User.id.in_(real)))
    }


def _latest_runs(db: Session, rev: DesignRevision) -> list[CalculationRun]:
    """The newest completed run of each module on the revision."""
    latest: dict[str, CalculationRun] = {}
    for run in calculations.runs_of(db, rev):
        if run.status == RunStatus.COMPLETED and run.module_key not in latest:
            latest[run.module_key] = run
    return list(latest.values())


def _run_item(db: Session, rev: DesignRevision, run: CalculationRun, author: str) -> RunItem:
    results = db.scalars(
        select(CalculationResult)
        .where(CalculationResult.calculation_run_id == run.id)
        .order_by(CalculationResult.kind, CalculationResult.result_key, CalculationResult.scope)
    )
    current = calculations.current_input_sha256(db, rev, run.module_key)
    pack = run.provenance.get("rule_pack")
    module = calculations.MODULES[run.module_key]
    verified = run.jurisdiction_status == VerifiedStatus.VERIFIED.value
    return RunItem(
        run_id=str(run.id),
        module_key=run.module_key,
        module_title=module.title,
        calculation_version=run.calculation_version,
        engine_version=run.engine_version,
        git_commit=run.git_commit,
        created_at=run.created_at,
        created_by=author,
        input_sha256=run.input_sha256,
        inputs_current=None if current is None else current == run.input_sha256,
        rule_pack=(
            f"{pack['name']} v{pack['version']} (sha256 {pack['content_sha256']})"
            if isinstance(pack, dict)
            else "None selected"
        ),
        jurisdiction_status=run.jurisdiction_status,
        worksheet_label=VERIFIED_LABEL if verified else UNVERIFIED_LABEL,
        results=[
            ResultRow(
                kind=r.kind.value,
                key=r.result_key,
                scope=r.scope,
                value=r.quantity_value,
                limit=r.limit_value,
                unit=r.unit,
                status=r.status.value if r.status else None,
                explanation=r.explanation,
                source=", ".join(r.source_reference.get("rule_ids", []))
                if r.kind == ResultKind.CHECK
                else "",
            )
            for r in results
        ],
        warnings=list(run.warnings),
        errors=list(run.errors),
        inputs=run_inputs(run.input_snapshot, run.provenance),
    )


def gather(db: Session, project: Project, rev: DesignRevision, actor: User) -> PackageInput:
    """Snapshot everything the package shows. Call with the revision locked for edit."""
    org = db.get(Organization, project.organization_id)
    authority = get_authority(db, project)
    jurisdiction_verified = effective_status(db, authority) == VerifiedStatus.VERIFIED
    pack = rules.selected_pack(db, authority)
    equipment = list(
        db.scalars(
            select(ProjectEquipmentSnapshot)
            .where(ProjectEquipmentSnapshot.design_revision_id == rev.id)
            .order_by(ProjectEquipmentSnapshot.created_at, ProjectEquipmentSnapshot.id)
        )
    )
    by_id = {e.id: e for e in equipment}

    def label(snap_id: uuid.UUID) -> str:
        e = by_id.get(snap_id)
        if e is None:
            return "-"
        return " ".join(x for x in (e.tag, e.manufacturer_snapshot, e.model_snapshot) if x)

    strings = db.scalars(
        select(PvString)
        .where(PvString.design_revision_id == rev.id)
        .order_by(PvString.created_at, PvString.id)
    )
    cable_runs = list(
        db.scalars(
            select(CableRun)
            .where(CableRun.design_revision_id == rev.id)
            .order_by(CableRun.tag, CableRun.id)
        )
    )
    table_ids = {c.cable_table_id for c in cable_runs if c.cable_table_id}
    row_ids = {c.cable_table_row_id for c in cable_runs if c.cable_table_row_id}
    tables = (
        {t.id: t for t in db.scalars(select(CableTable).where(CableTable.id.in_(table_ids)))}
        if table_ids
        else {}
    )
    rows = (
        {r.id: r for r in db.scalars(select(CableTableRow).where(CableTableRow.id.in_(row_ids)))}
        if row_ids
        else {}
    )

    def cable_text(c: CableRun) -> str:
        table = tables.get(c.cable_table_id) if c.cable_table_id else None
        row = rows.get(c.cable_table_row_id) if c.cable_table_row_id else None
        if table is None or row is None:
            return ""
        return f"{row.size_label} ({plain_decimal(row.area_mm2)} mm²), {table.name}"

    runs = _latest_runs(db, rev)
    people = _people(db, {r.created_by for r in runs})
    address = ", ".join(
        x
        for x in (
            project.address,
            project.city_county,
            project.district,
            project.state_region,
            project.postal_code,
        )
        if x
    )
    package_number = (
        db.scalar(
            select(func.max(DocumentPackage.package_number)).where(
                DocumentPackage.project_id == project.id
            )
        )
        or 0
    ) + 1
    client = db.get(Client, project.client_id) if project.client_id else None
    if client is not None and client.organization_id != project.organization_id:
        client = None
    logo = db.get(StoredFile, org.logo_file_id) if org is not None and org.logo_file_id else None
    if logo is not None and logo.organization_id != project.organization_id:
        logo = None
    location = (
        f"{plain_decimal(project.latitude)}, {plain_decimal(project.longitude)}"
        if project.latitude is not None and project.longitude is not None
        else ""
    )
    return PackageInput(
        client_name=client.company_name if client else "",
        location=location,
        logo_file_id=str(logo.id) if logo else "",
        logo_sha256=logo.sha256 if logo else "",
        organization_name=org.display_name if org else "",
        project_number=project.project_number,
        project_name=project.name,
        site_address=address,
        country_code=project.country_code.value,
        unit_system=project.unit_system.value,
        revision_code=rev.revision_code,
        revision_status=rev.status.value,
        package_number=package_number,
        generated_by=actor.full_name,
        issue_date=datetime.now(UTC).date(),
        jurisdiction_label=VERIFIED_LABEL if jurisdiction_verified else UNVERIFIED_LABEL,
        jurisdiction_verified=jurisdiction_verified,
        rule_pack=f"{pack.name} v{pack.version}" if pack else None,
        equipment=[
            EquipmentItem(
                tag=e.tag or "",
                equipment_type=e.equipment_type.value.replace("_", " "),
                manufacturer=e.manufacturer_snapshot,
                model=e.model_snapshot,
                datasheet_revision=e.datasheet_revision_snapshot,
                quantity=e.quantity,
                verified_status=e.verified_status.value,
                source_type=e.source_type.value,
                ratings=ratings(e.specifications_snapshot),
            )
            for e in equipment
        ],
        strings=[
            StringItem(
                inverter=label(s.inverter_snapshot_id),
                mppt_number=s.mppt_number,
                modules_per_string=s.modules_per_string,
                parallel_string_count=s.parallel_string_count,
                module=label(s.module_snapshot_id),
                orientation_group=s.orientation_group or "",
                tilt_degrees=plain_decimal(s.tilt_degrees) if s.tilt_degrees is not None else None,
            )
            for s in strings
        ],
        cables=[
            CableItem(
                tag=c.tag,
                circuit_kind=c.circuit_kind.value,
                phase=c.phase.value,
                from_label=c.from_label,
                to_label=c.to_label,
                one_way_length_m=plain_decimal(c.one_way_length_m) if c.one_way_length_m else None,
                cable=cable_text(c),
                design_current_a=plain_decimal(c.design_current_a) if c.design_current_a else None,
                voltage_drop_limit_pct=plain_decimal(c.voltage_drop_limit_pct)
                if c.voltage_drop_limit_pct
                else None,
                voltage_drop_limit_source=c.voltage_drop_limit_source or "",
            )
            for c in cable_runs
        ],
        runs=[
            _run_item(
                db,
                rev,
                r,
                people[r.created_by].full_name if r.created_by in people else "unknown",
            )
            for r in runs
        ],
        expected_modules=[(m.key, m.title) for m in calculations.MODULES.values()],
        currency=project.currency,
    )


def snapshot_sha256(snapshot: dict[str, Any]) -> str:
    canonical = json.dumps(snapshot, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(canonical.encode()).hexdigest()


# Snapshot keys that describe the request rather than the design. Two snapshots with the same
# content fingerprint show the same design, project identity, jurisdiction, rule pack and runs.
# ``issue`` is set only on an issued package, which re-renders an approved draft unchanged.
_REQUEST_KEYS = frozenset(
    {"package_number", "generated_by", "issue_date", "revision_status", "issue"}
)


def content_sha256(snapshot: dict[str, Any]) -> str:
    """Fingerprint of what a package shows, ignoring who asked for it and when (ADR 0011)."""
    return snapshot_sha256({k: v for k, v in snapshot.items() if k not in _REQUEST_KEYS})


def get_package_or_404(db: Session, rev: DesignRevision, package_id: uuid.UUID) -> DocumentPackage:
    package = db.scalar(
        select(DocumentPackage).where(
            DocumentPackage.id == package_id,
            DocumentPackage.design_revision_id == rev.id,
            DocumentPackage.organization_id == rev.organization_id,
        )
    )
    if package is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Document package not found.")
    return package


def _job_out(job: BackgroundJob) -> JobOut:
    return JobOut(
        id=job.id,
        status=job.status,
        attempts=job.attempts,
        max_attempts=job.max_attempts,
        error_code=job.error_code,
        error_message=job.error_message,
        created_at=job.created_at,
        started_at=job.started_at,
        finished_at=job.finished_at,
    )


def package_summary(
    db: Session, package: DocumentPackage, people: dict[uuid.UUID, PersonRef]
) -> PackageSummary:
    job = db.get(BackgroundJob, package.job_id)
    count = db.scalar(
        select(func.count())
        .select_from(GeneratedDocument)
        .where(GeneratedDocument.package_id == package.id)
    )
    source_number = (
        db.scalar(
            select(DocumentPackage.package_number).where(
                DocumentPackage.id == package.source_package_id
            )
        )
        if package.source_package_id
        else None
    )
    return PackageSummary(
        id=package.id,
        package_number=package.package_number,
        design_revision_id=package.design_revision_id,
        revision_code=package.revision_code,
        status=package.status,
        package_kind=package.package_kind,
        issue_purpose=package.issue_purpose,
        issue_purpose_label=ISSUE_PURPOSES.get(package.issue_purpose or ""),
        issued_by=people.get(package.issued_by) if package.issued_by else None,
        source_package_number=source_number,
        document_count=count or 0,
        notices=list(package.notices),
        generated_by=people.get(package.created_by) if package.created_by else None,
        created_at=package.created_at,
        generated_at=package.generated_at,
        failure_message=package.failure_message,
        job=_job_out(job) if job else None,
    )


def list_packages(db: Session, rev: DesignRevision) -> list[PackageSummary]:
    packages = list(
        db.scalars(
            select(DocumentPackage)
            .where(
                DocumentPackage.design_revision_id == rev.id,
                DocumentPackage.organization_id == rev.organization_id,
            )
            .order_by(DocumentPackage.package_number.desc())
        )
    )
    people = _people(db, {p.created_by for p in packages} | {p.issued_by for p in packages})
    return [package_summary(db, p, people) for p in packages]


def project_packages(db: Session, project: Project) -> list[PackageSummary]:
    """Every package of the project, newest first, for choosing two to compare."""
    packages = list(
        db.scalars(
            select(DocumentPackage)
            .where(
                DocumentPackage.project_id == project.id,
                DocumentPackage.organization_id == project.organization_id,
            )
            .order_by(DocumentPackage.package_number.desc())
        )
    )
    people = _people(db, {p.created_by for p in packages} | {p.issued_by for p in packages})
    return [package_summary(db, p, people) for p in packages]


def package_detail(db: Session, package: DocumentPackage) -> PackageOut:
    docs = list(
        db.scalars(
            select(GeneratedDocument)
            .where(GeneratedDocument.package_id == package.id)
            .order_by(GeneratedDocument.sort_order)
        )
    )
    people = _people(db, {package.created_by, package.issued_by} | {d.approved_by for d in docs})
    return PackageOut(
        **package_summary(db, package, people).model_dump(),
        input_sha256=package.input_sha256,
        document_engine_version=package.document_engine_version,
        template_version=package.template_version,
        git_commit=package.git_commit,
        documents=[
            DocumentOut(
                id=d.id,
                document_type=d.document_type,
                title=d.title,
                document_number=d.document_number,
                revision_code=d.revision_code,
                issue_status=d.issue_status,
                template_version=d.template_version,
                file_id=d.file_id,
                csv_file_id=d.csv_file_id,
                dxf_file_id=d.dxf_file_id,
                svg_file_id=d.svg_file_id,
                sha256=d.sha256,
                approved_by=people.get(d.approved_by) if d.approved_by else None,
                approved_at=d.approved_at,
            )
            for d in docs
        ],
    )


def new_job(org_id: uuid.UUID, actor_id: uuid.UUID, target_id: uuid.UUID) -> BackgroundJob:
    return BackgroundJob(
        id=uuid.uuid4(),
        organization_id=org_id,
        created_by=actor_id,
        job_type=JOB_TYPE,
        target_type="document_package",
        target_id=target_id,
        status=JobStatus.QUEUED,
        attempts=0,
        max_attempts=3,
    )


__all__ = ["PackageStatus"]
