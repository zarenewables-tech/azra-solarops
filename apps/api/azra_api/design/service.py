"""Design revision logic. Callers commit; every query is scoped to one organisation."""

from __future__ import annotations

import uuid
from decimal import Decimal
from typing import Any

from fastapi import HTTPException, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from azra_api.cables.models import CableRun
from azra_api.cables.views import cable_run_outs, cable_runs_of
from azra_api.core.clock import utcnow
from azra_api.design.models import (
    ChangeSource,
    DesignRevision,
    EquipmentSource,
    ProjectEquipmentSnapshot,
    PvString,
    PvSystemConfiguration,
    RevisionStatus,
)
from azra_api.design.schemas import (
    EquipmentChange,
    FieldChange,
    PersonRef,
    PvConfigurationIn,
    PvConfigurationOut,
    RevisionComparison,
    RevisionOut,
    RevisionSummary,
    SnapshotFromCatalogue,
    SnapshotManual,
    SnapshotOut,
    StringIn,
    StringOut,
    StringUpdate,
    Warning,
)
from azra_api.equipment.models import (
    EquipmentManufacturer,
    EquipmentModel,
    EquipmentType,
    VerificationStatus,
)
from azra_api.equipment.specs import missing_fields, validate_specifications
from azra_api.identity.models import User
from azra_api.projects.models import Project, ProjectType
from azra_api.projects.service import record_activity

_KW = Decimal(1000)
_CABLE_RUN_COPY_FIELDS = (
    "tag",
    "circuit_kind",
    "phase",
    "from_label",
    "to_label",
    "one_way_length_m",
    "design_current_a",
    "design_current_basis",
    "nominal_voltage_v",
    "power_factor",
    "cable_table_id",
    "cable_table_row_id",
    "derating_factors",
    "voltage_drop_limit_pct",
    "voltage_drop_limit_source",
    "fault_current_a",
    "clearing_time_s",
    "k_value",
    "k_source",
    "notes",
)


def revision_code(number: int) -> str:
    return f"R{number}"


# ---- lookups ------------------------------------------------------------------------------


def get_revision_or_404(
    db: Session, project: Project, revision_id: uuid.UUID, *, for_edit: bool = False
) -> DesignRevision:
    """Load a revision of the project. With ``for_edit`` the project row is locked first (the
    same lock ``create_revision`` takes) and the revision is re-read, so an edit can never race
    with a new revision that supersedes and copies this one."""
    if for_edit:
        db.execute(select(Project.id).where(Project.id == project.id).with_for_update())
    stmt = select(DesignRevision).where(
        DesignRevision.id == revision_id,
        DesignRevision.project_id == project.id,
        DesignRevision.organization_id == project.organization_id,
    )
    if for_edit:
        stmt = stmt.execution_options(populate_existing=True)
    rev = db.scalar(stmt)
    if rev is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Design revision not found.")
    return rev


def require_draft(rev: DesignRevision) -> None:
    if rev.status != RevisionStatus.DRAFT:
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            f"Revision {rev.revision_code} is {rev.status.value} and can no longer be changed. "
            "Start a new revision to make changes.",
        )


def require_not_in_review(rev: DesignRevision) -> None:
    """Results are frozen while a revision is reviewed, approved or issued: the reviewers sign
    against one package, and a new run would change what that package shows."""
    if rev.status in (RevisionStatus.IN_REVIEW, RevisionStatus.APPROVED, RevisionStatus.ISSUED):
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            f"Revision {rev.revision_code} is {rev.status.value.replace('_', ' ')}: its "
            "calculation results are frozen. Start a new revision to run calculations again.",
        )


def _snapshots(db: Session, rev: DesignRevision) -> list[ProjectEquipmentSnapshot]:
    return list(
        db.scalars(
            select(ProjectEquipmentSnapshot)
            .where(
                ProjectEquipmentSnapshot.design_revision_id == rev.id,
                ProjectEquipmentSnapshot.organization_id == rev.organization_id,
            )
            .order_by(ProjectEquipmentSnapshot.created_at, ProjectEquipmentSnapshot.id)
        )
    )


def _configuration(db: Session, rev: DesignRevision) -> PvSystemConfiguration:
    config = db.scalar(
        select(PvSystemConfiguration).where(
            PvSystemConfiguration.design_revision_id == rev.id,
            PvSystemConfiguration.organization_id == rev.organization_id,
        )
    )
    if config is None:  # pragma: no cover - created with every revision
        msg = "revision has no configuration"
        raise RuntimeError(msg)
    return config


# ---- create -------------------------------------------------------------------------------


def create_revision(
    db: Session,
    *,
    project: Project,
    actor: User,
    reason: str,
    change_source: ChangeSource,
    ip: str | None,
    outside_original_scope: bool = False,
) -> DesignRevision:
    # Serialise revision creation per project.
    db.execute(select(Project.id).where(Project.id == project.id).with_for_update())
    latest = db.scalar(
        select(DesignRevision)
        .where(
            DesignRevision.project_id == project.id,
            DesignRevision.organization_id == project.organization_id,
        )
        .order_by(DesignRevision.revision_number.desc())
        .limit(1)
    )
    if latest is None:
        rev = DesignRevision(
            organization_id=project.organization_id,
            project_id=project.id,
            created_by=actor.id,
            revision_number=0,
            revision_code=revision_code(0),
            revision_reason=reason,
            change_source=ChangeSource.INITIAL,
        )
        db.add(rev)
        db.flush()
        # The first configuration starts from the intake values the team entered (copied, so
        # later intake edits do not change this revision). Temperatures are never prefilled.
        db.add(
            PvSystemConfiguration(
                organization_id=project.organization_id,
                project_id=project.id,
                design_revision_id=rev.id,
                created_by=actor.id,
                target_dc_capacity_w=project.target_dc_capacity_w,
                target_ac_capacity_w=project.target_ac_capacity_w,
                phase_type=project.service_phase,
                ac_voltage_v=project.service_voltage_v,
                frequency_hz=project.frequency_hz,
                design_basis={"initialised_from": "project intake"},
            )
        )
        record_activity(
            db,
            project,
            actor,
            "design.revision_created",
            "Design revision R0 started",
            {"revision_id": str(rev.id), "reason": reason},
            ip=ip,
        )
        return rev

    if change_source == ChangeSource.INITIAL:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            "Choose why this revision is needed (client, AHJ, utility, engineer, equipment "
            "substitution or site change).",
        )
    if latest.status == RevisionStatus.IN_REVIEW:
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            f"Revision {latest.revision_code} is under review. Wait for the review decision "
            "before starting a new revision.",
        )
    old_config = _configuration(db, latest)
    old_snapshots = _snapshots(db, latest)
    if latest.status in (RevisionStatus.DRAFT, RevisionStatus.APPROVED):
        latest.status = RevisionStatus.SUPERSEDED
        latest.superseded_at = utcnow()
        db.flush()
    number = latest.revision_number + 1
    rev = DesignRevision(
        organization_id=project.organization_id,
        project_id=project.id,
        created_by=actor.id,
        revision_number=number,
        revision_code=revision_code(number),
        revision_reason=reason,
        change_source=change_source,
        supersedes_revision_id=latest.id,
        outside_original_scope=outside_original_scope,
    )
    db.add(rev)
    db.flush()
    db.add(
        PvSystemConfiguration(
            organization_id=project.organization_id,
            project_id=project.id,
            design_revision_id=rev.id,
            created_by=actor.id,
            target_dc_capacity_w=old_config.target_dc_capacity_w,
            target_ac_capacity_w=old_config.target_ac_capacity_w,
            phase_type=old_config.phase_type,
            ac_voltage_v=old_config.ac_voltage_v,
            frequency_hz=old_config.frequency_hz,
            design_min_cell_temp_c=old_config.design_min_cell_temp_c,
            design_max_cell_temp_c=old_config.design_max_cell_temp_c,
            temperature_source=old_config.temperature_source,
            design_basis=dict(old_config.design_basis),
        )
    )
    new_ids: dict[uuid.UUID, uuid.UUID] = {}
    for s in old_snapshots:
        new_ids[s.id] = uuid.uuid4()
        db.add(
            ProjectEquipmentSnapshot(
                id=new_ids[s.id],
                organization_id=s.organization_id,
                project_id=s.project_id,
                design_revision_id=rev.id,
                created_by=actor.id,
                lineage_id=s.lineage_id,
                equipment_model_id=s.equipment_model_id,
                equipment_type=s.equipment_type,
                manufacturer_snapshot=s.manufacturer_snapshot,
                model_snapshot=s.model_snapshot,
                datasheet_revision_snapshot=s.datasheet_revision_snapshot,
                specifications_snapshot=dict(s.specifications_snapshot),
                datasheet_file_id=s.datasheet_file_id,
                source_type=s.source_type,
                verified_status=s.verified_status,
                quantity=s.quantity,
                tag=s.tag,
                notes=s.notes,
            )
        )
    db.flush()
    for st in strings_of(db, latest):
        db.add(
            PvString(
                organization_id=st.organization_id,
                project_id=st.project_id,
                design_revision_id=rev.id,
                created_by=actor.id,
                lineage_id=st.lineage_id,
                inverter_snapshot_id=new_ids[st.inverter_snapshot_id],
                module_snapshot_id=new_ids[st.module_snapshot_id],
                mppt_number=st.mppt_number,
                modules_per_string=st.modules_per_string,
                parallel_string_count=st.parallel_string_count,
                orientation_group=st.orientation_group,
                tilt_degrees=st.tilt_degrees,
                notes=st.notes,
            )
        )
    for cr in cable_runs_of(db, latest.id, latest.organization_id):
        db.add(
            CableRun(
                organization_id=cr.organization_id,
                project_id=cr.project_id,
                design_revision_id=rev.id,
                created_by=actor.id,
                lineage_id=cr.lineage_id,
                **{k: getattr(cr, k) for k in _CABLE_RUN_COPY_FIELDS},
            )
        )
    record_activity(
        db,
        project,
        actor,
        "design.revision_created",
        f"Design revision {rev.revision_code} started ({change_source.value.replace('_', ' ')}); "
        f"{latest.revision_code} is now read-only",
        {
            "revision_id": str(rev.id),
            "reason": reason,
            "supersedes": latest.revision_code,
            "outside_original_scope": outside_original_scope,
        },
        ip=ip,
    )
    if outside_original_scope:
        from azra_api.billing.service import charge_revision  # import cycle: billing reads design

        charge_revision(db, project, rev, actor)
    return rev


# ---- configuration ------------------------------------------------------------------------


def update_configuration(
    db: Session,
    *,
    project: Project,
    rev: DesignRevision,
    actor: User,
    body: PvConfigurationIn,
    ip: str | None,
) -> None:
    require_draft(rev)
    config = _configuration(db, rev)
    values: dict[str, Any] = {
        "target_dc_capacity_w": None
        if body.target_dc_capacity_kw is None
        else body.target_dc_capacity_kw * _KW,
        "target_ac_capacity_w": None
        if body.target_ac_capacity_kw is None
        else body.target_ac_capacity_kw * _KW,
        "phase_type": body.phase_type,
        "ac_voltage_v": body.ac_voltage_v,
        "frequency_hz": body.frequency_hz,
        "design_min_cell_temp_c": body.design_min_cell_temp_c,
        "design_max_cell_temp_c": body.design_max_cell_temp_c,
        "temperature_source": body.temperature_source,
    }
    changed = [k for k, v in values.items() if getattr(config, k) != v]
    for key in changed:
        setattr(config, key, values[key])
    basis = dict(config.design_basis)
    if basis.get("notes") != body.design_notes:
        basis["notes"] = body.design_notes
        config.design_basis = basis
        changed.append("design_notes")
    if changed:
        record_activity(
            db,
            project,
            actor,
            "design.configuration_updated",
            f"{rev.revision_code} system configuration updated",
            {"revision_id": str(rev.id), "fields": sorted(changed)},
            ip=ip,
        )


# ---- equipment snapshots ------------------------------------------------------------------


def add_from_catalogue(
    db: Session,
    *,
    project: Project,
    rev: DesignRevision,
    actor: User,
    body: SnapshotFromCatalogue,
    ip: str | None,
) -> ProjectEquipmentSnapshot:
    require_draft(rev)
    row = db.execute(
        select(EquipmentModel, EquipmentManufacturer)
        .join(EquipmentManufacturer, EquipmentManufacturer.id == EquipmentModel.manufacturer_id)
        .where(
            EquipmentModel.id == body.equipment_model_id,
            EquipmentModel.organization_id == project.organization_id,
        )
    ).one_or_none()
    if row is None:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "Equipment model not found.")
    model, manufacturer = row
    if model.archived_at is not None:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT, "That catalogue entry is archived."
        )
    snap = ProjectEquipmentSnapshot(
        organization_id=project.organization_id,
        project_id=project.id,
        design_revision_id=rev.id,
        created_by=actor.id,
        equipment_model_id=model.id,
        equipment_type=model.equipment_type,
        manufacturer_snapshot=manufacturer.name,
        model_snapshot=model.model_number,
        datasheet_revision_snapshot=model.datasheet_revision,
        specifications_snapshot=dict(model.specifications),
        datasheet_file_id=model.datasheet_file_id,
        source_type=EquipmentSource.CATALOGUE,
        verified_status=model.verification_status,
        quantity=body.quantity,
        tag=body.tag,
        notes=body.notes,
    )
    db.add(snap)
    db.flush()
    _snapshot_activity(db, project, rev, actor, snap, "added", ip)
    return snap


def add_manual(
    db: Session,
    *,
    project: Project,
    rev: DesignRevision,
    actor: User,
    body: SnapshotManual,
    ip: str | None,
) -> ProjectEquipmentSnapshot:
    require_draft(rev)
    try:
        specs = validate_specifications(body.equipment_type, body.specifications)
    except ValueError as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(exc)) from exc
    snap = ProjectEquipmentSnapshot(
        organization_id=project.organization_id,
        project_id=project.id,
        design_revision_id=rev.id,
        created_by=actor.id,
        equipment_type=body.equipment_type,
        manufacturer_snapshot=body.manufacturer,
        model_snapshot=body.model,
        datasheet_revision_snapshot=body.datasheet_revision,
        specifications_snapshot=specs,
        source_type=EquipmentSource(body.source_type),
        # Manually entered ratings are never verified by entry alone.
        verified_status=VerificationStatus.UNVERIFIED,
        quantity=body.quantity,
        tag=body.tag,
        notes=body.notes,
    )
    db.add(snap)
    db.flush()
    _snapshot_activity(db, project, rev, actor, snap, "added", ip)
    return snap


def get_snapshot_or_404(
    db: Session, rev: DesignRevision, snapshot_id: uuid.UUID
) -> ProjectEquipmentSnapshot:
    snap = db.scalar(
        select(ProjectEquipmentSnapshot).where(
            ProjectEquipmentSnapshot.id == snapshot_id,
            ProjectEquipmentSnapshot.design_revision_id == rev.id,
            ProjectEquipmentSnapshot.organization_id == rev.organization_id,
        )
    )
    if snap is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Equipment item not found.")
    return snap


def _snapshot_activity(
    db: Session,
    project: Project,
    rev: DesignRevision,
    actor: User,
    snap: ProjectEquipmentSnapshot,
    verb: str,
    ip: str | None,
) -> None:
    record_activity(
        db,
        project,
        actor,
        f"design.equipment_{verb}",
        f"{rev.revision_code}: {verb} {snap.equipment_type.value} "
        f"{snap.manufacturer_snapshot} {snap.model_snapshot}",
        {"revision_id": str(rev.id), "snapshot_id": str(snap.id)},
        ip=ip,
    )


def remove_snapshot(
    db: Session,
    *,
    project: Project,
    rev: DesignRevision,
    actor: User,
    snap: ProjectEquipmentSnapshot,
    ip: str | None,
) -> None:
    require_draft(rev)
    _snapshot_activity(db, project, rev, actor, snap, "removed", ip)
    db.delete(snap)


def snapshots_of(db: Session, rev: DesignRevision) -> list[ProjectEquipmentSnapshot]:
    return _snapshots(db, rev)


def configuration_of(db: Session, rev: DesignRevision) -> PvSystemConfiguration:
    return _configuration(db, rev)


# ---- strings ------------------------------------------------------------------------------


def strings_of(db: Session, rev: DesignRevision) -> list[PvString]:
    return list(
        db.scalars(
            select(PvString)
            .where(
                PvString.design_revision_id == rev.id,
                PvString.organization_id == rev.organization_id,
            )
            .order_by(PvString.created_at, PvString.id)
        )
    )


def _snapshot_of_type(
    db: Session, rev: DesignRevision, snapshot_id: uuid.UUID, kind: EquipmentType
) -> ProjectEquipmentSnapshot:
    snap = db.scalar(
        select(ProjectEquipmentSnapshot).where(
            ProjectEquipmentSnapshot.id == snapshot_id,
            ProjectEquipmentSnapshot.design_revision_id == rev.id,
            ProjectEquipmentSnapshot.organization_id == rev.organization_id,
        )
    )
    if snap is None or snap.equipment_type != kind:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            f"Choose a {kind.value} that is part of this revision.",
        )
    return snap


def add_string(
    db: Session,
    *,
    project: Project,
    rev: DesignRevision,
    actor: User,
    body: StringIn,
    ip: str | None,
) -> PvString:
    require_draft(rev)
    inverter = _snapshot_of_type(db, rev, body.inverter_snapshot_id, EquipmentType.INVERTER)
    module = _snapshot_of_type(db, rev, body.module_snapshot_id, EquipmentType.MODULE)
    row = PvString(
        organization_id=project.organization_id,
        project_id=project.id,
        design_revision_id=rev.id,
        created_by=actor.id,
        **body.model_dump(),
    )
    db.add(row)
    db.flush()
    record_activity(
        db,
        project,
        actor,
        "design.strings_changed",
        f"{rev.revision_code}: added {body.parallel_string_count} x {body.modules_per_string}"
        f" modules on MPPT {body.mppt_number} of {inverter.manufacturer_snapshot}"
        f" {inverter.model_snapshot} ({module.manufacturer_snapshot} {module.model_snapshot})",
        {"revision_id": str(rev.id), "string_id": str(row.id)},
        ip=ip,
        audit_too=False,
    )
    return row


def get_string_or_404(db: Session, rev: DesignRevision, string_id: uuid.UUID) -> PvString:
    row = db.scalar(
        select(PvString).where(
            PvString.id == string_id,
            PvString.design_revision_id == rev.id,
            PvString.organization_id == rev.organization_id,
        )
    )
    if row is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "String not found.")
    return row


def update_string(
    db: Session,
    *,
    project: Project,
    rev: DesignRevision,
    actor: User,
    row: PvString,
    body: StringUpdate,
    ip: str | None,
) -> None:
    require_draft(rev)
    changes = body.model_dump(exclude_unset=True)
    for key in ("mppt_number", "modules_per_string", "parallel_string_count"):
        if key in changes and changes[key] is None:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, f"{key} cannot be empty.")
    for key, value in changes.items():
        setattr(row, key, value)
    record_activity(
        db,
        project,
        actor,
        "design.strings_changed",
        f"{rev.revision_code}: string layout updated",
        {"revision_id": str(rev.id), "string_id": str(row.id), "fields": sorted(changes)},
        ip=ip,
        audit_too=False,
    )


def remove_string(
    db: Session,
    *,
    project: Project,
    rev: DesignRevision,
    actor: User,
    row: PvString,
    ip: str | None,
) -> None:
    require_draft(rev)
    record_activity(
        db,
        project,
        actor,
        "design.strings_changed",
        f"{rev.revision_code}: string group removed",
        {"revision_id": str(rev.id), "string_id": str(row.id)},
        ip=ip,
        audit_too=False,
    )
    db.delete(row)


def _string_out(row: PvString, labels: dict[uuid.UUID, str]) -> StringOut:
    return StringOut(
        id=row.id,
        inverter_snapshot_id=row.inverter_snapshot_id,
        inverter_label=labels.get(row.inverter_snapshot_id, "?"),
        module_snapshot_id=row.module_snapshot_id,
        module_label=labels.get(row.module_snapshot_id, "?"),
        mppt_number=row.mppt_number,
        modules_per_string=row.modules_per_string,
        parallel_string_count=row.parallel_string_count,
        orientation_group=row.orientation_group,
        tilt_degrees=_plain(row.tilt_degrees),
        notes=row.notes,
    )


def snapshot_label(s: ProjectEquipmentSnapshot) -> str:
    base = f"{s.manufacturer_snapshot} {s.model_snapshot}"
    return f"{s.tag}: {base}" if s.tag else base


# ---- output -------------------------------------------------------------------------------


def _plain(value: Decimal | None) -> Decimal | None:
    """Strip trailing zeros without switching to exponent notation (10 stays 10, not 1E+1)."""
    if value is None:
        return None
    normalized = value.normalize()
    exponent = normalized.as_tuple().exponent
    if isinstance(exponent, int) and exponent > 0:
        return normalized.quantize(Decimal(1))
    return normalized


def _kw(value: Decimal | None) -> Decimal | None:
    return None if value is None else _plain(value / _KW)


def _people(db: Session, ids: set[uuid.UUID | None]) -> dict[uuid.UUID, PersonRef]:
    wanted = {i for i in ids if i}
    if not wanted:
        return {}
    return {
        u.id: PersonRef(id=u.id, full_name=u.full_name)
        for u in db.scalars(select(User).where(User.id.in_(wanted)))
    }


def summaries(db: Session, project: Project) -> list[RevisionSummary]:
    revs = list(
        db.scalars(
            select(DesignRevision)
            .where(
                DesignRevision.project_id == project.id,
                DesignRevision.organization_id == project.organization_id,
            )
            .order_by(DesignRevision.revision_number.desc())
        )
    )
    count_rows = db.execute(
        select(ProjectEquipmentSnapshot.design_revision_id, func.count().label("n"))
        .where(
            ProjectEquipmentSnapshot.project_id == project.id,
            ProjectEquipmentSnapshot.organization_id == project.organization_id,
        )
        .group_by(ProjectEquipmentSnapshot.design_revision_id)
    )
    counts = {row.design_revision_id: row.n for row in count_rows}
    people = _people(db, {r.created_by for r in revs})
    return [_summary(r, int(counts.get(r.id, 0)), people) for r in revs]


def _summary(r: DesignRevision, count: int, people: dict[uuid.UUID, PersonRef]) -> RevisionSummary:
    return RevisionSummary(
        id=r.id,
        revision_code=r.revision_code,
        revision_number=r.revision_number,
        status=r.status,
        revision_reason=r.revision_reason,
        change_source=r.change_source,
        supersedes_revision_id=r.supersedes_revision_id,
        equipment_count=count,
        created_by=people.get(r.created_by) if r.created_by else None,
        created_at=r.created_at,
        superseded_at=r.superseded_at,
        outside_original_scope=r.outside_original_scope,
    )


def _config_out(c: PvSystemConfiguration) -> PvConfigurationOut:
    notes = c.design_basis.get("notes")
    return PvConfigurationOut(
        target_dc_capacity_kw=_kw(c.target_dc_capacity_w),
        target_ac_capacity_kw=_kw(c.target_ac_capacity_w),
        phase_type=c.phase_type,
        ac_voltage_v=c.ac_voltage_v,
        frequency_hz=c.frequency_hz,
        design_min_cell_temp_c=_plain(c.design_min_cell_temp_c),
        design_max_cell_temp_c=_plain(c.design_max_cell_temp_c),
        temperature_source=c.temperature_source,
        design_notes=notes if isinstance(notes, str) else None,
    )


def _snapshot_out(s: ProjectEquipmentSnapshot) -> SnapshotOut:
    return SnapshotOut(
        id=s.id,
        equipment_model_id=s.equipment_model_id,
        equipment_type=s.equipment_type,
        manufacturer=s.manufacturer_snapshot,
        model=s.model_snapshot,
        datasheet_revision=s.datasheet_revision_snapshot,
        specifications=s.specifications_snapshot,
        datasheet_file_id=s.datasheet_file_id,
        source_type=s.source_type,
        verified_status=s.verified_status,
        missing_fields=missing_fields(s.equipment_type, s.specifications_snapshot),
        quantity=s.quantity,
        tag=s.tag,
        notes=s.notes,
        created_at=s.created_at,
    )


def warnings_for(
    project: Project, config: PvSystemConfiguration, snaps: list[ProjectEquipmentSnapshot]
) -> list[Warning]:
    """Visible "engineer review required" items (CLAUDE.md rules 9 and 20)."""
    out: list[Warning] = []
    has_pv = project.project_type != ProjectType.BESS_ONLY
    types = {s.equipment_type for s in snaps}
    if has_pv and EquipmentType.MODULE not in types:
        out.append(Warning(code="no_module", message="No PV module selected for this revision."))
    if has_pv and EquipmentType.INVERTER not in types:
        out.append(Warning(code="no_inverter", message="No inverter selected for this revision."))
    if has_pv and (config.design_min_cell_temp_c is None or config.design_max_cell_temp_c is None):
        out.append(
            Warning(
                code="no_design_temperatures",
                message="Design cell temperatures are not entered. An engineer must enter them "
                "with their source; the software does not assume them.",
            )
        )
    for s in snaps:
        label = f"{s.manufacturer_snapshot} {s.model_snapshot}"
        if s.verified_status != VerificationStatus.VERIFIED:
            out.append(
                Warning(
                    code="unverified_equipment",
                    message=f"{label}: ratings not verified against the datasheet — engineer "
                    "review required.",
                )
            )
        if s.datasheet_file_id is None:
            out.append(Warning(code="no_datasheet", message=f"{label}: no datasheet attached."))
        missing = missing_fields(s.equipment_type, s.specifications_snapshot)
        if missing:
            out.append(
                Warning(
                    code="missing_ratings",
                    message=f"{label}: missing {', '.join(missing)} — calculations that need "
                    "them will show NOT CHECKED.",
                )
            )
    return out


def detail(db: Session, project: Project, rev: DesignRevision) -> RevisionOut:
    db.refresh(rev)
    snaps = _snapshots(db, rev)
    config = _configuration(db, rev)
    people = _people(db, {rev.created_by})
    base = _summary(rev, len(snaps), people)
    labels = {s.id: snapshot_label(s) for s in snaps}
    return RevisionOut(
        **base.model_dump(),
        editable=rev.status == RevisionStatus.DRAFT,
        configuration=_config_out(config),
        equipment=[_snapshot_out(s) for s in snaps],
        strings=[_string_out(r, labels) for r in strings_of(db, rev)],
        cable_runs=cable_run_outs(db, cable_runs_of(db, rev.id, rev.organization_id)),
        warnings=warnings_for(project, config, snaps),
    )


# ---- compare ------------------------------------------------------------------------------

_SNAPSHOT_FIELDS = (
    "manufacturer_snapshot",
    "model_snapshot",
    "datasheet_revision_snapshot",
    "specifications_snapshot",
    "source_type",
    "verified_status",
    "quantity",
    "tag",
    "notes",
)


def _jsonable(value: Any) -> Any:
    if isinstance(value, Decimal):
        return str(value)
    if hasattr(value, "value"):
        return value.value
    return value


def compare(
    db: Session, project: Project, base: DesignRevision, target: DesignRevision
) -> RevisionComparison:
    base_cfg = _config_out(_configuration(db, base)).model_dump()
    target_cfg = _config_out(_configuration(db, target)).model_dump()
    config_changes = [
        FieldChange(field=k, before=_jsonable(base_cfg[k]), after=_jsonable(target_cfg[k]))
        for k in base_cfg
        if base_cfg[k] != target_cfg[k]
    ]
    before = {s.lineage_id: s for s in _snapshots(db, base)}
    after = {s.lineage_id: s for s in _snapshots(db, target)}
    changes: list[EquipmentChange] = []
    for lineage, s in after.items():
        label = f"{s.manufacturer_snapshot} {s.model_snapshot}"
        old = before.get(lineage)
        if old is None:
            changes.append(
                EquipmentChange(
                    change="added", equipment_type=s.equipment_type, label=label, fields=[]
                )
            )
            continue
        fields = [
            FieldChange(
                field=f.removesuffix("_snapshot"),
                before=_jsonable(getattr(old, f)),
                after=_jsonable(getattr(s, f)),
            )
            for f in _SNAPSHOT_FIELDS
            if getattr(old, f) != getattr(s, f)
        ]
        if fields:
            changes.append(
                EquipmentChange(
                    change="changed", equipment_type=s.equipment_type, label=label, fields=fields
                )
            )
    for lineage, s in before.items():
        if lineage not in after:
            changes.append(
                EquipmentChange(
                    change="removed",
                    equipment_type=s.equipment_type,
                    label=f"{s.manufacturer_snapshot} {s.model_snapshot}",
                    fields=[],
                )
            )
    people = _people(db, {base.created_by, target.created_by})
    return RevisionComparison(
        base=_summary(base, len(before), people),
        target=_summary(target, len(after), people),
        configuration_changes=config_changes,
        equipment_changes=changes,
    )
