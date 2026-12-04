"""Output builders for cable runs, used by the design revision detail (no service imports)."""

from __future__ import annotations

import uuid
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from azra_api.cables.models import CableRun, CableTable, CableTableRow
from azra_api.cables.schemas import CableRunOut, DeratingFactorOut


def plain(value: Decimal | None) -> Decimal | None:
    """Strip trailing zeros without switching to exponent notation."""
    if value is None:
        return None
    normalized = value.normalize()
    exponent = normalized.as_tuple().exponent
    if isinstance(exponent, int) and exponent > 0:
        return normalized.quantize(Decimal(1))
    return normalized


def cable_runs_of(db: Session, revision_id: uuid.UUID, org_id: uuid.UUID) -> list[CableRun]:
    return list(
        db.scalars(
            select(CableRun)
            .where(CableRun.design_revision_id == revision_id, CableRun.organization_id == org_id)
            .order_by(CableRun.created_at, CableRun.id)
        )
    )


def cable_run_outs(db: Session, runs: list[CableRun]) -> list[CableRunOut]:
    table_ids = {r.cable_table_id for r in runs if r.cable_table_id}
    row_ids = {r.cable_table_row_id for r in runs if r.cable_table_row_id}
    tables = (
        {t.id: t for t in db.scalars(select(CableTable).where(CableTable.id.in_(table_ids)))}
        if table_ids
        else {}
    )
    rows = (
        {x.id: x for x in db.scalars(select(CableTableRow).where(CableTableRow.id.in_(row_ids)))}
        if row_ids
        else {}
    )
    out: list[CableRunOut] = []
    for r in runs:
        table = tables.get(r.cable_table_id) if r.cable_table_id else None
        row = rows.get(r.cable_table_row_id) if r.cable_table_row_id else None
        out.append(
            CableRunOut(
                id=r.id,
                tag=r.tag,
                circuit_kind=r.circuit_kind,
                phase=r.phase,
                from_label=r.from_label,
                to_label=r.to_label,
                one_way_length_m=plain(r.one_way_length_m),
                design_current_a=plain(r.design_current_a),
                design_current_basis=r.design_current_basis,
                nominal_voltage_v=plain(r.nominal_voltage_v),
                power_factor=plain(r.power_factor),
                cable_table_id=r.cable_table_id,
                cable_table_name=table.name if table else None,
                cable_table_status=table.verification_status if table else None,
                cable_table_row_id=r.cable_table_row_id,
                size_label=row.size_label if row else None,
                derating_factors=[
                    DeratingFactorOut(
                        name=f["name"],
                        factor=plain(Decimal(f["factor"])) or Decimal(0),
                        source=f["source"],
                    )
                    for f in r.derating_factors
                ],
                voltage_drop_limit_pct=plain(r.voltage_drop_limit_pct),
                voltage_drop_limit_source=r.voltage_drop_limit_source,
                fault_current_a=plain(r.fault_current_a),
                clearing_time_s=plain(r.clearing_time_s),
                k_value=plain(r.k_value),
                k_source=r.k_source,
                notes=r.notes,
            )
        )
    return out
