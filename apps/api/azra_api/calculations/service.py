"""Builds calculation inputs from a design revision, runs the engine and stores the run.

The engine (``services/calculation_engine``) holds every formula. This module only gathers
inputs with their provenance, persists immutable records and reports staleness.
"""

from __future__ import annotations

import hashlib
import json
import uuid
from typing import Any

from fastapi import HTTPException, status
from pydantic import ValidationError
from sqlalchemy import select
from sqlalchemy.orm import Session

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
from azra_api.projects.models import Project, VerifiedStatus
from azra_api.projects.service import (
    UNVERIFIED_LABEL,
    VERIFIED_LABEL,
    get_authority,
    record_activity,
)
from calculation_engine import ENGINE_VERSION
from calculation_engine import pv_strings as engine
from calculation_engine.results import CalculationOutput

PV_STRINGS = engine.MODULE_KEY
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
        "rule_pack_id": None,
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
        "rule_pack": None,
    }
    return raw, provenance


def _canonical(data: Any) -> str:
    return json.dumps(data, sort_keys=True, separators=(",", ":"), ensure_ascii=False, default=str)


def _sha256(snapshot: dict[str, Any]) -> str:
    return hashlib.sha256(_canonical(snapshot).encode()).hexdigest()


def current_input_sha256(db: Session, rev: DesignRevision) -> str | None:
    raw, _ = gather_pv_string_input(db, rev)
    try:
        inp = engine.PvStringInput.model_validate(raw)
    except ValidationError:
        return None
    return _sha256(inp.model_dump(mode="json"))


def run_pv_strings(
    db: Session,
    *,
    project: Project,
    rev: DesignRevision,
    actor: User,
    git_commit: str,
    ip: str | None,
) -> CalculationRun:
    raw, provenance = gather_pv_string_input(db, rev)
    profile = get_authority(db, project)
    output: CalculationOutput | None = None
    errors: list[str] = []
    try:
        inp = engine.PvStringInput.model_validate(raw)
        snapshot = inp.model_dump(mode="json")
        output = engine.calculate(inp)
    except ValidationError as exc:
        snapshot = json.loads(_canonical(raw))  # keep what was attempted, for traceability
        errors = [f"{'.'.join(str(p) for p in e['loc'])}: {e['msg']}" for e in exc.errors()]
    run = CalculationRun(
        organization_id=project.organization_id,
        project_id=project.id,
        design_revision_id=rev.id,
        created_by=actor.id,
        module_key=PV_STRINGS,
        calculation_version=engine.CALCULATION_VERSION,
        engine_version=ENGINE_VERSION,
        git_commit=git_commit,
        country_code=project.country_code,
        jurisdiction_status=profile.verified_status.value,
        rule_pack_id=None,
        rule_pack_version=None,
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
    summary = f"{rev.revision_code}: PV string calculation run" + (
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
        {"run_id": str(run.id), "module": PV_STRINGS, "status": run.status.value},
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
    current = current_input_sha256(db, rev)
    people = _people(db, {r.created_by for r in runs})
    return [summary(r, rev, current, people) for r in runs]


def detail(db: Session, rev: DesignRevision, run: CalculationRun) -> RunDetail:
    base = summary(run, rev, current_input_sha256(db, rev), _people(db, {run.created_by}))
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
    if run.status != RunStatus.COMPLETED or run.output_snapshot is None:
        differences.append("The run did not complete, so there is no output to reproduce.")
    else:
        try:
            again = engine.calculate(engine.PvStringInput.model_validate(run.input_snapshot))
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
        calculation_version_now=engine.CALCULATION_VERSION,
        engine_version_at_run=run.engine_version,
        engine_version_now=ENGINE_VERSION,
        differences=differences,
    )
