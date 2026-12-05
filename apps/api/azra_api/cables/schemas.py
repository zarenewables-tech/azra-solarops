"""Request/response models for cable tables and cable runs."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator

from azra_api.cables.models import ConductorMaterial
from azra_api.core.decimals import PlainDecimal
from azra_api.equipment.models import VerificationStatus
from calculation_engine.cables import CircuitPhase
from calculation_engine.rules import CircuitKind

Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]
Required120 = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)]
Required300 = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=300)]
Required500 = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=500)]
Text200 = Annotated[str, StringConstraints(strip_whitespace=True, max_length=200)]
Text500 = Annotated[str, StringConstraints(strip_whitespace=True, max_length=500)]
Notes = Annotated[str, StringConstraints(strip_whitespace=True, max_length=5000)]
Tag = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=60)]
SizeLabel = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=40)]


Celsius = Annotated[PlainDecimal, Field(ge=-100, le=400, max_digits=6, decimal_places=2)]
AreaMm2 = Annotated[PlainDecimal, Field(gt=0, le=10_000, max_digits=12, decimal_places=4)]
Amps = Annotated[PlainDecimal, Field(gt=0, le=1_000_000, max_digits=12, decimal_places=3)]
OhmPerKm = Annotated[PlainDecimal, Field(gt=0, le=100_000, max_digits=14, decimal_places=6)]
OhmPerKmOrZero = Annotated[PlainDecimal, Field(ge=0, le=100_000, max_digits=14, decimal_places=6)]
Metres = Annotated[PlainDecimal, Field(gt=0, le=1_000_000, max_digits=12, decimal_places=3)]
Volts = Annotated[PlainDecimal, Field(gt=0, le=1_000_000, max_digits=12, decimal_places=3)]
PowerFactor = Annotated[PlainDecimal, Field(gt=0, le=1, max_digits=5, decimal_places=4)]
Percent = Annotated[PlainDecimal, Field(gt=0, le=100, max_digits=7, decimal_places=4)]
FaultAmps = Annotated[PlainDecimal, Field(gt=0, le=10_000_000, max_digits=14, decimal_places=3)]
Seconds = Annotated[PlainDecimal, Field(gt=0, le=10_000, max_digits=10, decimal_places=5)]
KValue = Annotated[PlainDecimal, Field(gt=0, le=10_000, max_digits=10, decimal_places=3)]
Factor = Annotated[PlainDecimal, Field(gt=0, le=2, max_digits=6, decimal_places=4)]


class PersonRef(BaseModel):
    id: uuid.UUID
    full_name: str


# ---- tables -------------------------------------------------------------------------------


class CableTableIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: Name
    country_code: Literal["IN", "US"]
    source_reference: Required500
    conductor_material: ConductorMaterial
    insulation: Required120
    conductor_temp_rating_c: Celsius | None = None
    installation_method: Required300
    ampacity_basis: Text500 = ""
    resistance_basis: Text500 = ""
    notes: Notes | None = None


class CableTableUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: Name | None = None
    source_reference: Required500 | None = None
    conductor_material: ConductorMaterial | None = None
    insulation: Required120 | None = None
    conductor_temp_rating_c: Celsius | None = None
    installation_method: Required300 | None = None
    ampacity_basis: Text500 | None = None
    resistance_basis: Text500 | None = None
    notes: Notes | None = None
    archived: bool | None = None


class CableTableCopy(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: Name


class RowIn(BaseModel):
    """A conductor size. Give the area in mm² directly, or an AWG/kcmil size to convert exactly
    (ASTM B258 geometric AWG; 1 kcmil = 0.506 707 479 097 5 mm²). The area is a geometric
    conversion only; it is not an ampacity or resistance value."""

    model_config = ConfigDict(extra="forbid")

    size_label: SizeLabel
    area_mm2: AreaMm2 | None = None
    awg: Annotated[str, StringConstraints(strip_whitespace=True, max_length=10)] | None = None
    kcmil: (
        Annotated[PlainDecimal, Field(gt=0, le=10_000, max_digits=8, decimal_places=2)] | None
    ) = None
    base_ampacity_a: Amps | None = None
    resistance_ohm_per_km: OhmPerKm | None = None
    reactance_ohm_per_km: OhmPerKmOrZero | None = None

    @model_validator(mode="after")
    def _one_area(self) -> RowIn:
        given = [x for x in (self.area_mm2, self.awg, self.kcmil) if x not in (None, "")]
        if len(given) != 1:
            msg = "Give exactly one of area_mm2, awg or kcmil."
            raise ValueError(msg)
        return self


class RowOut(BaseModel):
    id: uuid.UUID
    size_label: str
    area_mm2: PlainDecimal
    base_ampacity_a: PlainDecimal | None
    resistance_ohm_per_km: PlainDecimal | None
    reactance_ohm_per_km: PlainDecimal | None


class CableTableImportItem(CableTableIn):
    rows: Annotated[list[RowIn], Field(max_length=200)] = Field(default_factory=list)


class CableTableImportFile(BaseModel):
    """A file of cable tables to import. Everything imported starts unverified."""

    model_config = ConfigDict(extra="forbid")

    format: Literal["azra-cable-tables/1"]
    tables: Annotated[list[CableTableImportItem], Field(min_length=1, max_length=200)]


class VerifyRequest(BaseModel):
    decision: Literal["verified", "rejected"]
    note: Text500 | None = None


class CableTableSummary(BaseModel):
    id: uuid.UUID
    name: str
    country_code: str
    source_reference: str
    conductor_material: ConductorMaterial
    insulation: str
    conductor_temp_rating_c: PlainDecimal | None
    installation_method: str
    verification_status: VerificationStatus
    row_count: int
    archived: bool


class CableTableImportResult(BaseModel):
    created: list[CableTableSummary]
    source_file_id: uuid.UUID | None


class CableTableOut(CableTableSummary):
    ampacity_basis: str
    resistance_basis: str
    notes: str | None
    source_file_id: uuid.UUID | None
    source_filename: str | None
    verification_note: str | None
    verified_by: PersonRef | None
    verified_at: datetime | None
    copied_from_id: uuid.UUID | None
    editable: bool
    rows: list[RowOut]
    warnings: list[str]
    created_by: PersonRef | None
    created_at: datetime


# ---- runs ---------------------------------------------------------------------------------


class DeratingFactorIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: Required120
    factor: Factor
    source: Required500


class CableRunIn(BaseModel):
    """A cable run in a design revision. Every limit and factor carries its source; nothing is
    defaulted by the software."""

    model_config = ConfigDict(extra="forbid")

    tag: Tag
    circuit_kind: CircuitKind
    phase: CircuitPhase
    from_label: Text200 = ""
    to_label: Text200 = ""
    one_way_length_m: Metres | None = None
    design_current_a: Amps | None = None
    design_current_basis: Text500 = ""
    nominal_voltage_v: Volts | None = None
    power_factor: PowerFactor | None = None
    cable_table_id: uuid.UUID | None = None
    cable_table_row_id: uuid.UUID | None = None
    derating_factors: Annotated[list[DeratingFactorIn], Field(max_length=20)] = Field(
        default_factory=list
    )
    voltage_drop_limit_pct: Percent | None = None
    voltage_drop_limit_source: Text500 | None = None
    fault_current_a: FaultAmps | None = None
    clearing_time_s: Seconds | None = None
    k_value: KValue | None = None
    k_source: Text500 | None = None
    notes: Notes | None = None

    @model_validator(mode="after")
    def _consistent(self) -> CableRunIn:
        if self.cable_table_row_id is not None and self.cable_table_id is None:
            msg = "Choose the cable table before choosing a size."
            raise ValueError(msg)
        if self.voltage_drop_limit_pct is not None and not self.voltage_drop_limit_source:
            msg = "Enter where the voltage-drop limit comes from (design basis, spec or code)."
            raise ValueError(msg)
        if self.k_value is not None and not self.k_source:
            msg = "Enter where the k value comes from."
            raise ValueError(msg)
        if self.phase == CircuitPhase.DC and self.power_factor is not None:
            msg = "A DC circuit has no power factor."
            raise ValueError(msg)
        if not self.voltage_drop_limit_source:
            self.voltage_drop_limit_source = None
        if not self.k_source:
            self.k_source = None
        return self


class DeratingFactorOut(BaseModel):
    name: str
    factor: PlainDecimal
    source: str


class CableRunOut(BaseModel):
    id: uuid.UUID
    tag: str
    circuit_kind: CircuitKind
    phase: CircuitPhase
    from_label: str
    to_label: str
    one_way_length_m: PlainDecimal | None
    design_current_a: PlainDecimal | None
    design_current_basis: str
    nominal_voltage_v: PlainDecimal | None
    power_factor: PlainDecimal | None
    cable_table_id: uuid.UUID | None
    cable_table_name: str | None
    cable_table_status: VerificationStatus | None
    cable_table_row_id: uuid.UUID | None
    size_label: str | None
    derating_factors: list[DeratingFactorOut]
    voltage_drop_limit_pct: PlainDecimal | None
    voltage_drop_limit_source: str | None
    fault_current_a: PlainDecimal | None
    clearing_time_s: PlainDecimal | None
    k_value: PlainDecimal | None
    k_source: str | None
    notes: str | None
