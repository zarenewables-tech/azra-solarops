"""Cable table and cable run logic. Callers commit; every query is scoped to one organisation."""

from __future__ import annotations

import uuid
from decimal import ROUND_HALF_EVEN, Decimal
from typing import Any

from fastapi import HTTPException, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from azra_api.cables.models import CableRun, CableTable, CableTableRow
from azra_api.cables.schemas import (
    CableRunIn,
    CableTableOut,
    CableTableSummary,
    PersonRef,
    RowIn,
    RowOut,
)
from azra_api.cables.views import plain
from azra_api.design.models import DesignRevision
from azra_api.design.service import require_draft
from azra_api.equipment.models import VerificationStatus
from azra_api.files.models import StoredFile
from azra_api.identity.models import User
from azra_api.projects.models import Project
from azra_api.projects.service import record_activity
from calculation_engine import units

_AREA_STEP = Decimal("0.0001")  # storage precision of area_mm2


# ---- tables -------------------------------------------------------------------------------


def get_table_or_404(
    db: Session, org_id: uuid.UUID, table_id: uuid.UUID, *, for_update: bool = False
) -> CableTable:
    """With ``for_update`` the row is locked and re-read, so verification and edits cannot
    interleave."""
    stmt = select(CableTable).where(CableTable.id == table_id, CableTable.organization_id == org_id)
    if for_update:
        stmt = stmt.with_for_update().execution_options(populate_existing=True)
    table = db.scalar(stmt)
    if table is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Cable table not found.")
    return table


def require_editable(table: CableTable) -> None:
    if table.verification_status == VerificationStatus.VERIFIED:
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            f"{table.name} is verified and locked. Make a copy to correct or extend it; the "
            "copy starts unverified.",
        )


def reset_verification(table: CableTable) -> bool:
    """An edit to a rejected table sends it back for review."""
    if table.verification_status == VerificationStatus.UNVERIFIED:
        return False
    table.verification_status = VerificationStatus.UNVERIFIED
    table.verified_by = None
    table.verified_at = None
    table.verification_note = None
    return True


def rows_of(db: Session, table: CableTable) -> list[CableTableRow]:
    return list(
        db.scalars(
            select(CableTableRow)
            .where(
                CableTableRow.cable_table_id == table.id,
                CableTableRow.organization_id == table.organization_id,
            )
            .order_by(CableTableRow.area_mm2, CableTableRow.size_label)
        )
    )


def get_row_or_404(db: Session, table: CableTable, row_id: uuid.UUID) -> CableTableRow:
    row = db.scalar(
        select(CableTableRow).where(
            CableTableRow.id == row_id,
            CableTableRow.cable_table_id == table.id,
            CableTableRow.organization_id == table.organization_id,
        )
    )
    if row is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Cable size not found.")
    return row


def row_values(body: RowIn) -> dict[str, Any]:
    """Row columns from the request; AWG/kcmil sizes convert exactly to mm² (rounded to the
    stored 4 decimal places, half-even)."""
    if body.area_mm2 is not None:
        area = body.area_mm2
    elif body.awg:
        try:
            area = units.awg_area_mm2(body.awg)
        except units.UnitError as exc:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(exc)) from exc
    else:
        assert body.kcmil is not None  # noqa: S101 - guaranteed by RowIn
        area = units.convert(body.kcmil, units.Unit.KCMIL, units.Unit.MM2)
    return {
        "size_label": body.size_label,
        "area_mm2": area.quantize(_AREA_STEP, rounding=ROUND_HALF_EVEN),
        "base_ampacity_a": body.base_ampacity_a,
        "resistance_ohm_per_km": body.resistance_ohm_per_km,
        "reactance_ohm_per_km": body.reactance_ohm_per_km,
    }


def table_warnings(table: CableTable, rows: list[CableTableRow]) -> list[str]:
    out: list[str] = []
    if table.verification_status != VerificationStatus.VERIFIED:
        out.append(
            "Not verified against the source document — results that use this table are "
            "WARNING at best (engineer review required)."
        )
    if table.source_file_id is None:
        out.append("No source document attached; it is required before verification.")
    if not rows:
        out.append("No conductor sizes entered yet.")
    if any(r.base_ampacity_a is None for r in rows):
        out.append(
            "Some sizes have no ampacity; their ampacity check shows 'ampacity data unavailable "
            "— engineer selection required'."
        )
    if any(r.resistance_ohm_per_km is None for r in rows):
        out.append("Some sizes have no resistance; voltage drop cannot be calculated for them.")
    if table.conductor_temp_rating_c is None:
        out.append("No conductor temperature rating entered.")
    return out


def _people(db: Session, ids: set[uuid.UUID | None]) -> dict[uuid.UUID, PersonRef]:
    wanted = {i for i in ids if i}
    if not wanted:
        return {}
    return {
        u.id: PersonRef(id=u.id, full_name=u.full_name)
        for u in db.scalars(select(User).where(User.id.in_(wanted)))
    }


def _summary(t: CableTable, row_count: int) -> CableTableSummary:
    return CableTableSummary(
        id=t.id,
        name=t.name,
        country_code=t.country_code,
        source_reference=t.source_reference,
        conductor_material=t.conductor_material,
        insulation=t.insulation,
        conductor_temp_rating_c=plain(t.conductor_temp_rating_c),
        installation_method=t.installation_method,
        verification_status=t.verification_status,
        row_count=row_count,
        archived=t.archived_at is not None,
    )


def summary_of(t: CableTable, row_count: int) -> CableTableSummary:
    return _summary(t, row_count)


def summaries(
    db: Session, org_id: uuid.UUID, *, country: str | None, include_archived: bool
) -> list[CableTableSummary]:
    stmt = select(CableTable).where(CableTable.organization_id == org_id)
    if country:
        stmt = stmt.where(CableTable.country_code == country)
    if not include_archived:
        stmt = stmt.where(CableTable.archived_at.is_(None))
    tables = list(db.scalars(stmt.order_by(CableTable.name)))
    counts = {
        r.cable_table_id: r.n
        for r in db.execute(
            select(CableTableRow.cable_table_id, func.count().label("n"))
            .where(CableTableRow.organization_id == org_id)
            .group_by(CableTableRow.cable_table_id)
        )
    }
    return [_summary(t, int(counts.get(t.id, 0))) for t in tables]


def detail(db: Session, table: CableTable) -> CableTableOut:
    db.refresh(table)
    rows = rows_of(db, table)
    people = _people(db, {table.created_by, table.verified_by})
    source = db.get(StoredFile, table.source_file_id) if table.source_file_id else None
    return CableTableOut(
        **_summary(table, len(rows)).model_dump(),
        ampacity_basis=table.ampacity_basis,
        resistance_basis=table.resistance_basis,
        notes=table.notes,
        source_file_id=table.source_file_id,
        source_filename=source.original_filename if source else None,
        verification_note=table.verification_note,
        verified_by=people.get(table.verified_by) if table.verified_by else None,
        verified_at=table.verified_at,
        copied_from_id=table.copied_from_id,
        editable=table.verification_status != VerificationStatus.VERIFIED,
        rows=[
            RowOut(
                id=r.id,
                size_label=r.size_label,
                area_mm2=plain(r.area_mm2) or r.area_mm2,
                base_ampacity_a=plain(r.base_ampacity_a),
                resistance_ohm_per_km=plain(r.resistance_ohm_per_km),
                reactance_ohm_per_km=plain(r.reactance_ohm_per_km),
            )
            for r in rows
        ],
        warnings=table_warnings(table, rows),
        created_by=people.get(table.created_by) if table.created_by else None,
        created_at=table.created_at,
    )


_COPY_FIELDS = (
    "country_code",
    "source_reference",
    "conductor_material",
    "insulation",
    "conductor_temp_rating_c",
    "installation_method",
    "ampacity_basis",
    "resistance_basis",
    "notes",
)


def copy_table(db: Session, source: CableTable, *, name: str, actor: User) -> CableTable:
    """Start an unverified copy (rows included) to correct or extend a locked table. The source
    document is not carried over: the copy must be checked against its own evidence."""
    new = CableTable(
        organization_id=source.organization_id,
        created_by=actor.id,
        name=name,
        copied_from_id=source.id,
        **{f: getattr(source, f) for f in _COPY_FIELDS},
    )
    db.add(new)
    db.flush()
    for r in rows_of(db, source):
        db.add(
            CableTableRow(
                organization_id=source.organization_id,
                created_by=actor.id,
                cable_table_id=new.id,
                size_label=r.size_label,
                area_mm2=r.area_mm2,
                base_ampacity_a=r.base_ampacity_a,
                resistance_ohm_per_km=r.resistance_ohm_per_km,
                reactance_ohm_per_km=r.reactance_ohm_per_km,
            )
        )
    return new


# ---- cable runs ---------------------------------------------------------------------------


def get_cable_run_or_404(db: Session, rev: DesignRevision, run_id: uuid.UUID) -> CableRun:
    run = db.scalar(
        select(CableRun).where(
            CableRun.id == run_id,
            CableRun.design_revision_id == rev.id,
            CableRun.organization_id == rev.organization_id,
        )
    )
    if run is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Cable run not found.")
    return run


def _validated_values(db: Session, project: Project, body: CableRunIn) -> dict[str, Any]:
    values = body.model_dump(exclude={"derating_factors"})
    values["derating_factors"] = [
        {"name": f.name, "factor": str(f.factor), "source": f.source} for f in body.derating_factors
    ]
    if body.cable_table_id is None:
        return values
    table = db.scalar(
        select(CableTable).where(
            CableTable.id == body.cable_table_id,
            CableTable.organization_id == project.organization_id,
        )
    )
    if table is None:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "Cable table not found.")
    if table.archived_at is not None:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "That cable table is archived.")
    if table.country_code != project.country_code:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            f"{table.name} is a {table.country_code} table; this project uses the "
            f"{project.country_code} country pack. India and US data are kept separate.",
        )
    if body.cable_table_row_id is not None:
        get_row_or_404_422(db, table, body.cable_table_row_id)
    return values


def _require_unique_tag(
    db: Session, rev: DesignRevision, tag: str, exclude: uuid.UUID | None = None
) -> None:
    stmt = select(CableRun.id).where(
        CableRun.design_revision_id == rev.id,
        CableRun.organization_id == rev.organization_id,
        CableRun.tag == tag,
    )
    if exclude is not None:
        stmt = stmt.where(CableRun.id != exclude)
    if db.scalar(stmt) is not None:
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            f"{rev.revision_code} already has a cable run tagged {tag}. Tags must be unique.",
        )


def get_row_or_404_422(db: Session, table: CableTable, row_id: uuid.UUID) -> CableTableRow:
    try:
        return get_row_or_404(db, table, row_id)
    except HTTPException as exc:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT, f"That size is not in {table.name}."
        ) from exc


def add_cable_run(
    db: Session,
    *,
    project: Project,
    rev: DesignRevision,
    actor: User,
    body: CableRunIn,
    ip: str | None,
) -> CableRun:
    require_draft(rev)
    _require_unique_tag(db, rev, body.tag)
    run = CableRun(
        organization_id=project.organization_id,
        project_id=project.id,
        design_revision_id=rev.id,
        created_by=actor.id,
        **_validated_values(db, project, body),
    )
    db.add(run)
    db.flush()
    record_activity(
        db,
        project,
        actor,
        "design.cable_runs_changed",
        f"{rev.revision_code}: added cable run {body.tag}",
        {"revision_id": str(rev.id), "cable_run_id": str(run.id)},
        ip=ip,
        audit_too=False,
    )
    return run


def replace_cable_run(
    db: Session,
    *,
    project: Project,
    rev: DesignRevision,
    actor: User,
    run: CableRun,
    body: CableRunIn,
    ip: str | None,
) -> None:
    require_draft(rev)
    _require_unique_tag(db, rev, body.tag, exclude=run.id)
    values = _validated_values(db, project, body)
    changed = sorted(k for k, v in values.items() if getattr(run, k) != v)
    for key in changed:
        setattr(run, key, values[key])
    if changed:
        record_activity(
            db,
            project,
            actor,
            "design.cable_runs_changed",
            f"{rev.revision_code}: cable run {run.tag} updated",
            {"revision_id": str(rev.id), "cable_run_id": str(run.id), "fields": changed},
            ip=ip,
            audit_too=False,
        )


def remove_cable_run(
    db: Session,
    *,
    project: Project,
    rev: DesignRevision,
    actor: User,
    run: CableRun,
    ip: str | None,
) -> None:
    require_draft(rev)
    record_activity(
        db,
        project,
        actor,
        "design.cable_runs_changed",
        f"{rev.revision_code}: cable run {run.tag} removed",
        {"revision_id": str(rev.id), "cable_run_id": str(run.id)},
        ip=ip,
        audit_too=False,
    )
    db.delete(run)
