"""Cable reference tables and cable runs (blueprint 12, 20.4 ``cable_runs``).

Cable tables are organisation-scoped reference data typed in by people from a named source
document (a standard's table or a manufacturer's datasheet). The software ships no ampacity,
resistance or reactance values (CLAUDE.md rule 6). A table stays "unverified" until a reviewer
checks it against the attached source; once verified it is locked (also by a database trigger)
and a correction means a new table, so a verified table never changes under an earlier run.

Cable runs belong to a design revision and follow the revision lock like every other child.
"""

from __future__ import annotations

import uuid
from datetime import datetime
from decimal import Decimal
from enum import StrEnum
from typing import Any

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Numeric,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from azra_api.db.base import Base
from azra_api.db.mixins import OrgOwned, Timestamps, UUIDPrimaryKey
from azra_api.db.types import string_enum
from azra_api.equipment.models import VerificationStatus
from calculation_engine.cables import CircuitPhase


class ConductorMaterial(StrEnum):
    COPPER = "copper"
    ALUMINIUM = "aluminium"


class CircuitKind(StrEnum):
    DC_STRING = "dc_string"
    DC_FEEDER = "dc_feeder"
    BESS_DC = "bess_dc"
    AC_INVERTER_OUTPUT = "ac_inverter_output"
    AC_FEEDER = "ac_feeder"
    OTHER = "other"


class CableTable(UUIDPrimaryKey, OrgOwned, Timestamps, Base):
    __tablename__ = "cable_tables"
    __table_args__ = (
        UniqueConstraint("organization_id", "name", name="uq_cable_table_org_name"),
        CheckConstraint("country_code IN ('IN', 'US')", name="country_code_known"),
    )

    name: Mapped[str] = mapped_column(String(200))
    # India and US tables are kept apart (CLAUDE.md rule 17); a project uses its own country's.
    country_code: Mapped[str] = mapped_column(String(2))
    # Publisher, document, edition and table number exactly as printed, e.g. "<publisher>
    # <document> <edition>, Table <n>". Typed by a person; never generated.
    source_reference: Mapped[str] = mapped_column(String(500))
    source_file_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("files.id", ondelete="RESTRICT")
    )
    conductor_material: Mapped[ConductorMaterial] = mapped_column(
        string_enum(ConductorMaterial, "conductor_material")
    )
    insulation: Mapped[str] = mapped_column(String(120))
    conductor_temp_rating_c: Mapped[Decimal | None] = mapped_column(Numeric(6, 2))
    installation_method: Mapped[str] = mapped_column(String(300))
    # The basis of the ampacity column (reference ambient, grouping, etc.) as the source states.
    ampacity_basis: Mapped[str] = mapped_column(String(500), default="")
    # The basis of the R/X columns (DC or AC, conductor temperature) as the source states.
    resistance_basis: Mapped[str] = mapped_column(String(500), default="")
    notes: Mapped[str | None] = mapped_column(Text)
    verification_status: Mapped[VerificationStatus] = mapped_column(
        string_enum(VerificationStatus, "cable_table_verification"),
        default=VerificationStatus.UNVERIFIED,
    )
    verification_note: Mapped[str | None] = mapped_column(String(500))
    verified_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="RESTRICT")
    )
    verified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    archived_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # Set when this table was started as a copy of another (for corrections).
    copied_from_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("cable_tables.id", ondelete="RESTRICT")
    )


class CableTableRow(UUIDPrimaryKey, OrgOwned, Timestamps, Base):
    """One conductor size. Every value is as printed in the source, in the stated unit."""

    __tablename__ = "cable_table_rows"
    __table_args__ = (
        UniqueConstraint("cable_table_id", "size_label", name="uq_cable_row_size"),
        CheckConstraint("area_mm2 > 0", name="area_positive"),
        CheckConstraint("base_ampacity_a IS NULL OR base_ampacity_a > 0", name="ampacity_positive"),
        CheckConstraint(
            "resistance_ohm_per_km IS NULL OR resistance_ohm_per_km > 0", name="r_positive"
        ),
        CheckConstraint(
            "reactance_ohm_per_km IS NULL OR reactance_ohm_per_km >= 0", name="x_non_negative"
        ),
    )

    cable_table_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("cable_tables.id", ondelete="RESTRICT"), index=True
    )
    size_label: Mapped[str] = mapped_column(String(40))
    area_mm2: Mapped[Decimal] = mapped_column(Numeric(12, 4))
    base_ampacity_a: Mapped[Decimal | None] = mapped_column(Numeric(12, 3))
    resistance_ohm_per_km: Mapped[Decimal | None] = mapped_column(Numeric(14, 6))
    reactance_ohm_per_km: Mapped[Decimal | None] = mapped_column(Numeric(14, 6))


class CableRun(UUIDPrimaryKey, OrgOwned, Timestamps, Base):
    __tablename__ = "cable_runs"
    __table_args__ = (
        Index("ix_cable_runs_revision", "design_revision_id"),
        UniqueConstraint("design_revision_id", "tag", name="uq_cable_run_tag"),
        CheckConstraint("one_way_length_m IS NULL OR one_way_length_m > 0", name="length_pos"),
        CheckConstraint("design_current_a IS NULL OR design_current_a > 0", name="current_pos"),
        CheckConstraint("nominal_voltage_v IS NULL OR nominal_voltage_v > 0", name="voltage_pos"),
        CheckConstraint(
            "power_factor IS NULL OR (power_factor > 0 AND power_factor <= 1)", name="pf_range"
        ),
        CheckConstraint(
            "voltage_drop_limit_pct IS NULL OR voltage_drop_limit_source IS NOT NULL",
            name="vd_limit_has_source",
        ),
        CheckConstraint("k_value IS NULL OR k_source IS NOT NULL", name="k_has_source"),
    )

    project_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("projects.id", ondelete="RESTRICT")
    )
    design_revision_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("design_revisions.id", ondelete="CASCADE")
    )
    lineage_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), default=uuid.uuid4)
    tag: Mapped[str] = mapped_column(String(60))
    circuit_kind: Mapped[CircuitKind] = mapped_column(string_enum(CircuitKind, "circuit_kind"))
    phase: Mapped[CircuitPhase] = mapped_column(string_enum(CircuitPhase, "circuit_phase"))
    from_label: Mapped[str] = mapped_column(String(200), default="")
    to_label: Mapped[str] = mapped_column(String(200), default="")
    one_way_length_m: Mapped[Decimal | None] = mapped_column(Numeric(12, 3))
    design_current_a: Mapped[Decimal | None] = mapped_column(Numeric(12, 3))
    # Where the design current comes from (the engineer's basis); shown with every result.
    design_current_basis: Mapped[str] = mapped_column(String(500), default="")
    nominal_voltage_v: Mapped[Decimal | None] = mapped_column(Numeric(12, 3))
    power_factor: Mapped[Decimal | None] = mapped_column(Numeric(5, 4))
    cable_table_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("cable_tables.id", ondelete="RESTRICT")
    )
    cable_table_row_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("cable_table_rows.id", ondelete="RESTRICT")
    )
    # [{"name": ..., "factor": "0.87", "source": ...}] — every factor carries its source.
    derating_factors: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, default=list)
    voltage_drop_limit_pct: Mapped[Decimal | None] = mapped_column(Numeric(7, 4))
    voltage_drop_limit_source: Mapped[str | None] = mapped_column(String(500))
    fault_current_a: Mapped[Decimal | None] = mapped_column(Numeric(14, 3))
    clearing_time_s: Mapped[Decimal | None] = mapped_column(Numeric(10, 5))
    k_value: Mapped[Decimal | None] = mapped_column(Numeric(10, 3))
    k_source: Mapped[str | None] = mapped_column(String(500))
    notes: Mapped[str | None] = mapped_column(Text)
