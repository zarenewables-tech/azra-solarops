"""Builds calculation inputs from a design revision, runs the engine and stores the run.

The engine (``services/calculation_engine``) holds every formula. This module only gathers
inputs with their provenance, persists immutable records and reports staleness.
"""

from __future__ import annotations

import hashlib
import json
import uuid
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from fastapi import HTTPException, status
from pydantic import BaseModel, ValidationError
from sqlalchemy import select
from sqlalchemy.orm import Session

from azra_api.cables.models import CableTable, CableTableRow
from azra_api.cables.views import cable_runs_of
from azra_api.calculations.models import (
    CalculationResult,
    CalculationRun,
    ResultKind,
    RunStatus,
)
from azra_api.calculations.schemas import PersonRef, ReproduceResult, RunDetail, RunSummary
from azra_api.design import service as design
from azra_api.design.models import DesignRevision, ProjectEquipmentSnapshot
from azra_api.equipment.models import EquipmentType, VerificationStatus
from azra_api.identity.models import User
from azra_api.projects.models import Project, ProjectAuthorityProfile, VerifiedStatus
from azra_api.projects.service import (
    UNVERIFIED_LABEL,
    VERIFIED_LABEL,
    effective_status,
    get_authority,
    linked_profile,
    record_activity,
)
from azra_api.rules import service as rules
from azra_api.rules.models import RulePack
from calculation_engine import ENGINE_VERSION, cables
from calculation_engine import pv_strings as engine
from calculation_engine.results import CalculationOutput

PV_STRINGS = engine.MODULE_KEY
CABLES = cables.MODULE_KEY
_MODULE_FIELDS = set(engine.ModuleInput.model_fields) - {
    "ref",
    "label",
    "verified",
    "has_datasheet",
    "quantity",
}
_INVERTER_FIELDS = set(engine.InverterInput.model_fields) - {
    "ref",
    "label",
    "verified",
    "has_datasheet",
    "quantity",
}


def _specs(snap: ProjectEquipmentSnapshot, fields: set[str]) -> dict[str, Any]:
    return {k: v for k, v in snap.specifications_snapshot.items() if k in fields}


def _equipment_common(snap: ProjectEquipmentSnapshot) -> dict[str, Any]:
    return {
        "ref": str(snap.id),
        "label": design.snapshot_label(snap),
        "verified": snap.verified_status == VerificationStatus.VERIFIED,
        "has_datasheet": snap.datasheet_file_id is not None,
    }


def _selected_pack(db: Session, rev: DesignRevision) -> tuple[RulePack | None, Any]:
    profile = db.scalar(
        select(ProjectAuthorityProfile).where(
            ProjectAuthorityProfile.project_id == rev.project_id,
            ProjectAuthorityProfile.organization_id == rev.organization_id,
        )
    )
    if profile is None:  # pragma: no cover - created with every project
        return None, None
    return rules.selected_pack(db, profile), profile


def _with_rule_pack(
    db: Session, rev: DesignRevision, raw: dict[str, Any], provenance: dict[str, Any]
) -> tuple[dict[str, Any], dict[str, Any]]:
    """Put the project's selected rule pack (its frozen published content) into the input,
    and who approved and selected it into the provenance."""
    pack, profile = _selected_pack(db, rev)
    if pack is None:
        return raw, {**provenance, "rule_pack": None}
    return {**raw, "rule_pack": rules.calculation_input(pack)}, {
        **provenance,
        "rule_pack": {
            "id": str(pack.id),
            "pack_key": pack.pack_key,
            "name": pack.name,
            "version": pack.version,
            "status_at_run": pack.status.value,
            "jurisdiction_level": pack.jurisdiction_level.value,
            "jurisdiction_key": pack.jurisdiction_key,
            "effective_from": pack.effective_from.isoformat() if pack.effective_from else None,
            "effective_to": pack.effective_to.isoformat() if pack.effective_to else None,
            "content_sha256": pack.content_sha256,
            "approved_by": str(pack.approved_by) if pack.approved_by else None,
            "approved_at": pack.approved_at.isoformat() if pack.approved_at else None,
            "selected_by": str(profile.rule_pack_selected_by)
            if profile.rule_pack_selected_by
            else None,
            "selected_at": profile.rule_pack_selected_at.isoformat()
            if profile.rule_pack_selected_at
            else None,
        },
    }


def gather_pv_string_input(
    db: Session, rev: DesignRevision
) -> tuple[dict[str, Any], dict[str, Any]]:
    """Return (raw input, provenance) for the PV string calculation of ``rev``."""
    config = design.configuration_of(db, rev)
    snaps = design.snapshots_of(db, rev)
    modules = [s for s in snaps if s.equipment_type == EquipmentType.MODULE]
    inverters = [s for s in snaps if s.equipment_type == EquipmentType.INVERTER]
    raw: dict[str, Any] = {
        "t_cell_min_c": config.design_min_cell_temp_c,
        "t_cell_max_c": config.design_max_cell_temp_c,
        "temperature_source": config.temperature_source,
        "modules": [
            {**_equipment_common(s), "quantity": s.quantity, **_specs(s, _MODULE_FIELDS)}
            for s in modules
        ],
        "inverters": [
            {**_equipment_common(s), "quantity": s.quantity or 1, **_specs(s, _INVERTER_FIELDS)}
            for s in inverters
        ],
        "strings": [
            {
                "ref": f"S{n}",  # readable label in results; order is creation order
                "inverter_ref": str(row.inverter_snapshot_id),
                "module_ref": str(row.module_snapshot_id),
                "mppt_number": row.mppt_number,
                "modules_per_string": row.modules_per_string,
                "parallel_strings": row.parallel_string_count,
            }
            for n, row in enumerate(design.strings_of(db, rev), start=1)
        ],
        "rule_pack": None,
    }
    provenance = {
        "revision_code": rev.revision_code,
        "temperatures": {"source": config.temperature_source, "entered_in": "pv_configuration"},
        "equipment": [
            {
                "ref": str(s.id),
                "label": design.snapshot_label(s),
                "equipment_type": s.equipment_type.value,
                "source_type": s.source_type.value,
                "verified_status": s.verified_status.value,
                "catalogue_model_id": str(s.equipment_model_id) if s.equipment_model_id else None,
                "datasheet_revision": s.datasheet_revision_snapshot,
                "datasheet_file_id": str(s.datasheet_file_id) if s.datasheet_file_id else None,
            }
            for s in (*modules, *inverters)
        ],
        "strings": {
            f"S{n}": str(row.id) for n, row in enumerate(design.strings_of(db, rev), start=1)
        },
    }
    return _with_rule_pack(db, rev, raw, provenance)


def _decimal_text(value: Any) -> str | None:
    return None if value is None else str(value)


def gather_cable_input(db: Session, rev: DesignRevision) -> tuple[dict[str, Any], dict[str, Any]]:
    """Return (raw input, provenance) for the cable calculation of ``rev``. Cable runs are
    labelled by their tag; tables and rows by their ids."""
    runs = cable_runs_of(db, rev.id, rev.organization_id)
    table_ids = {r.cable_table_id for r in runs if r.cable_table_id}
    tables = (
        list(
            db.scalars(
                select(CableTable)
                .where(
                    CableTable.id.in_(table_ids),
                    CableTable.organization_id == rev.organization_id,
                )
                .order_by(CableTable.name, CableTable.id)
            )
        )
        if table_ids
        else []
    )
    rows: dict[uuid.UUID, list[CableTableRow]] = {t.id: [] for t in tables}
    if tables:
        for row in db.scalars(
            select(CableTableRow)
            .where(
                CableTableRow.cable_table_id.in_(rows),
                CableTableRow.organization_id == rev.organization_id,
            )
            .order_by(CableTableRow.area_mm2, CableTableRow.size_label)
        ):
            rows[row.cable_table_id].append(row)
    raw: dict[str, Any] = {
        "tables": [
            {
                "ref": str(t.id),
                "name": t.name,
                "verified": t.verification_status == VerificationStatus.VERIFIED,
                "source": t.source_reference,
                "conductor_material": t.conductor_material.value,
                "insulation": t.insulation,
                "conductor_temp_rating_c": _decimal_text(t.conductor_temp_rating_c),
                "installation_method": t.installation_method,
                "resistance_basis": t.resistance_basis,
                "rows": [
                    {
                        "ref": str(r.id),
                        "size_label": r.size_label,
                        "area_mm2": str(r.area_mm2),
                        "base_ampacity_a": _decimal_text(r.base_ampacity_a),
                        "resistance_ohm_per_km": _decimal_text(r.resistance_ohm_per_km),
                        "reactance_ohm_per_km": _decimal_text(r.reactance_ohm_per_km),
                    }
                    for r in rows[t.id]
                ],
            }
            for t in tables
        ],
        "runs": [
            {
                "ref": str(r.id),
                "label": r.tag,
                "phase": r.phase.value,
                "one_way_length_m": _decimal_text(r.one_way_length_m),
                "design_current_a": _decimal_text(r.design_current_a),
                "nominal_voltage_v": _decimal_text(r.nominal_voltage_v),
                "power_factor": _decimal_text(r.power_factor),
                "table_ref": str(r.cable_table_id) if r.cable_table_id else None,
                "selected_row_ref": str(r.cable_table_row_id) if r.cable_table_row_id else None,
                "derating_factors": r.derating_factors,
                "circuit_kind": r.circuit_kind.value,
                "voltage_drop_limit_pct": _decimal_text(r.voltage_drop_limit_pct),
                "voltage_drop_limit_source": r.voltage_drop_limit_source,
                "fault_current_a": _decimal_text(r.fault_current_a),
                "clearing_time_s": _decimal_text(r.clearing_time_s),
                "k_value": _decimal_text(r.k_value),
                "k_source": r.k_source,
            }
            for r in runs
        ],
        "rule_pack": None,
    }
    provenance = {
        "revision_code": rev.revision_code,
        "cable_tables": [
            {
                "ref": str(t.id),
                "name": t.name,
                "country_code": t.country_code,
                "source_reference": t.source_reference,
                "source_file_id": str(t.source_file_id) if t.source_file_id else None,
                "verification_status": t.verification_status.value,
                "ampacity_basis": t.ampacity_basis,
                "resistance_basis": t.resistance_basis,
            }
            for t in tables
        ],
        "cable_runs": {
            r.tag: {
                "id": str(r.id),
                "circuit_kind": r.circuit_kind.value,
                "from": r.from_label,
                "to": r.to_label,
                "design_current_basis": r.design_current_basis,
            }
            for r in runs
        },
    }
    return _with_rule_pack(db, rev, raw, provenance)


@dataclass(frozen=True)
class CalculationModule:
    key: str
    title: str
    version: str
    input_model: type[BaseModel]
    gather: Callable[[Session, DesignRevision], tuple[dict[str, Any], dict[str, Any]]]
    calculate: Callable[[Any], CalculationOutput]


MODULES: dict[str, CalculationModule] = {
    PV_STRINGS: CalculationModule(
        key=PV_STRINGS,
        title="PV string calculation",
        version=engine.CALCULATION_VERSION,
        input_model=engine.PvStringInput,
        gather=gather_pv_string_input,
        calculate=engine.calculate,
    ),
    CABLES: CalculationModule(
        key=CABLES,
        title="Cable calculation",
        version=cables.CALCULATION_VERSION,
        input_model=cables.CableInput,
        gather=gather_cable_input,
        calculate=cables.calculate,
    ),
}


def _canonical(data: Any) -> str:
    return json.dumps(data, sort_keys=True, separators=(",", ":"), ensure_ascii=False, default=str)


def _sha256(snapshot: dict[str, Any]) -> str:
    return hashlib.sha256(_canonical(snapshot).encode()).hexdigest()


def input_snapshot(inp: BaseModel) -> dict[str, Any]:
    """The stored and hashed form of a calculation input. ``rule_pack`` is left out when no
    pack is selected, so runs stored before rule packs existed (calculation version 1.0.0,
    which had only ``rule_pack_id: null``) keep the same hash and are not reported as stale."""
    snapshot = inp.model_dump(mode="json")
    if snapshot.get("rule_pack", ...) is None:
        del snapshot["rule_pack"]
    return snapshot


def current_input_sha256(db: Session, rev: DesignRevision, module_key: str) -> str | None:
    module = MODULES.get(module_key)
    if module is None:  # pragma: no cover - every stored key is registered
        return None
    raw, _ = module.gather(db, rev)
    try:
        inp = module.input_model.model_validate(raw)
    except ValidationError:
        return None
    return _sha256(input_snapshot(inp))


def run_module(
    db: Session,
    *,
    module_key: str,
    project: Project,
    rev: DesignRevision,
    actor: User,
    git_commit: str,
    ip: str | None,
) -> CalculationRun:
    module = MODULES[module_key]
    pack, _ = _selected_pack(db, rev)
    if pack is not None:
        problem = rules.pack_problem(pack, project)
        if problem:
            raise HTTPException(
                status.HTTP_409_CONFLICT,
                f"{problem} Choose a current rule pack for the project (or clear it) first.",
            )
    raw, provenance = module.gather(db, rev)
    profile = get_authority(db, project)
    linked = linked_profile(db, profile)
    provenance = {
        **provenance,
        "jurisdiction_profile": {
            "id": str(linked.id),
            "profile_key": linked.profile_key,
            "version": linked.profile_version,
            "status_at_run": linked.status.value,
            "review_due_at": linked.review_due_at.isoformat() if linked.review_due_at else None,
            "verified_at": linked.verified_at.isoformat() if linked.verified_at else None,
        }
        if linked
        else None,
    }
    output: CalculationOutput | None = None
    errors: list[str] = []
    try:
        inp = module.input_model.model_validate(raw)
        snapshot = input_snapshot(inp)
        output = module.calculate(inp)
    except ValidationError as exc:
        snapshot = json.loads(_canonical(raw))  # keep what was attempted, for traceability
        errors = [f"{'.'.join(str(p) for p in e['loc'])}: {e['msg']}" for e in exc.errors()]
    run = CalculationRun(
        organization_id=project.organization_id,
        project_id=project.id,
        design_revision_id=rev.id,
        created_by=actor.id,
        module_key=module.key,
        calculation_version=module.version,
        engine_version=ENGINE_VERSION,
        git_commit=git_commit,
        country_code=project.country_code,
        jurisdiction_status=effective_status(db, profile).value,
        rule_pack_id=str(pack.id) if pack else None,
        rule_pack_version=pack.version if pack else None,
        input_snapshot=snapshot,
        input_sha256=_sha256(snapshot),
        provenance=provenance,
        output_snapshot=output.model_dump(mode="json") if output else None,
        warnings=output.warnings if output else [],
        errors=errors,
        status=RunStatus.COMPLETED if output else RunStatus.FAILED,
    )
    db.add(run)
    db.flush()
    if output:
        for v in output.values:
            db.add(
                CalculationResult(
                    organization_id=project.organization_id,
                    created_by=actor.id,
                    calculation_run_id=run.id,
                    kind=ResultKind.VALUE,
                    result_key=v.key,
                    scope=v.scope,
                    quantity_value=v.value,
                    unit=v.unit,
                    explanation=v.formula,
                    source_reference={"missing": v.missing},
                )
            )
        for c in output.checks:
            db.add(
                CalculationResult(
                    organization_id=project.organization_id,
                    created_by=actor.id,
                    calculation_run_id=run.id,
                    kind=ResultKind.CHECK,
                    result_key=c.key,
                    scope=c.scope,
                    quantity_value=c.value,
                    limit_value=c.limit,
                    unit=c.unit,
                    status=c.status,
                    explanation=c.explanation,
                    source_reference={"missing": c.missing, "rule_ids": c.rule_ids},
                )
            )
    counts = output.status_counts() if output else {}
    summary = f"{rev.revision_code}: {module.title} run" + (
        " — " + ", ".join(f"{n} {k}" for k, n in counts.items() if n)
        if output
        else " failed: inputs are not valid"
    )
    record_activity(
        db,
        project,
        actor,
        "calculation.run",
        summary,
        {"run_id": str(run.id), "module": module.key, "status": run.status.value},
        ip=ip,
    )
    return run


def get_run_or_404(db: Session, rev: DesignRevision, run_id: uuid.UUID) -> CalculationRun:
    run = db.scalar(
        select(CalculationRun).where(
            CalculationRun.id == run_id,
            CalculationRun.design_revision_id == rev.id,
            CalculationRun.organization_id == rev.organization_id,
        )
    )
    if run is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Calculation run not found.")
    return run


def runs_of(db: Session, rev: DesignRevision) -> list[CalculationRun]:
    return list(
        db.scalars(
            select(CalculationRun)
            .where(
                CalculationRun.design_revision_id == rev.id,
                CalculationRun.organization_id == rev.organization_id,
            )
            .order_by(CalculationRun.created_at.desc(), CalculationRun.id)
        )
    )


def _people(db: Session, ids: set[uuid.UUID | None]) -> dict[uuid.UUID, PersonRef]:
    wanted = {i for i in ids if i}
    if not wanted:
        return {}
    return {
        u.id: PersonRef(id=u.id, full_name=u.full_name)
        for u in db.scalars(select(User).where(User.id.in_(wanted)))
    }


def _counts(run: CalculationRun) -> dict[str, int]:
    if not run.output_snapshot:
        return {}
    return CalculationOutput.model_validate(run.output_snapshot).status_counts()


def summary(
    run: CalculationRun,
    rev: DesignRevision,
    current_sha: str | None,
    people: dict[uuid.UUID, PersonRef],
) -> RunSummary:
    verified = run.jurisdiction_status == VerifiedStatus.VERIFIED.value
    return RunSummary(
        id=run.id,
        design_revision_id=run.design_revision_id,
        revision_code=rev.revision_code,
        module_key=run.module_key,
        calculation_version=run.calculation_version,
        engine_version=run.engine_version,
        git_commit=run.git_commit,
        status=run.status,
        status_counts=_counts(run),
        jurisdiction_status=run.jurisdiction_status,
        worksheet_label=VERIFIED_LABEL if verified else UNVERIFIED_LABEL,
        rule_pack_id=run.rule_pack_id,
        rule_pack_version=run.rule_pack_version,
        input_sha256=run.input_sha256,
        inputs_changed_since=current_sha != run.input_sha256,
        created_by=people.get(run.created_by) if run.created_by else None,
        created_at=run.created_at,
    )


def summaries(db: Session, rev: DesignRevision) -> list[RunSummary]:
    runs = runs_of(db, rev)
    current = {k: current_input_sha256(db, rev, k) for k in {r.module_key for r in runs}}
    people = _people(db, {r.created_by for r in runs})
    return [summary(r, rev, current[r.module_key], people) for r in runs]


def detail(db: Session, rev: DesignRevision, run: CalculationRun) -> RunDetail:
    current = current_input_sha256(db, rev, run.module_key)
    base = summary(run, rev, current, _people(db, {run.created_by}))
    return RunDetail(
        **base.model_dump(),
        input_snapshot=run.input_snapshot,
        provenance=run.provenance,
        output=run.output_snapshot,
        warnings=run.warnings,
        errors=run.errors,
    )


def reproduce(run: CalculationRun) -> ReproduceResult:
    """Recalculate from the stored input snapshot and compare with the stored output."""
    differences: list[str] = []
    module = MODULES[run.module_key]
    if run.status != RunStatus.COMPLETED or run.output_snapshot is None:
        differences.append("The run did not complete, so there is no output to reproduce.")
    else:
        try:
            again = module.calculate(module.input_model.model_validate(run.input_snapshot))
        except ValidationError as exc:
            differences.append(
                f"The stored input is no longer accepted: {exc.error_count()} errors."
            )
        else:
            new = again.model_dump(mode="json")
            for key in sorted(set(new) | set(run.output_snapshot)):
                if new.get(key) != run.output_snapshot.get(key):
                    differences.append(key)
    return ReproduceResult(
        run_id=run.id,
        reproduced=not differences,
        calculation_version_at_run=run.calculation_version,
        calculation_version_now=module.version,
        engine_version_at_run=run.engine_version,
        engine_version_now=ENGINE_VERSION,
        differences=differences,
    )
