"""Request/response models for design revisions."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator

from azra_api.cables.schemas import CableRunOut
from azra_api.core.decimals import PlainDecimal
from azra_api.design.models import ChangeSource, EquipmentSource, RevisionStatus
from azra_api.equipment.models import EquipmentType, VerificationStatus
from azra_api.projects.models import ServicePhase

Text500 = Annotated[str, StringConstraints(strip_whitespace=True, max_length=500)]
Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]
Kilowatts = Annotated[PlainDecimal, Field(gt=0, le=10_000_000, max_digits=13, decimal_places=3)]
Volts = Annotated[PlainDecimal, Field(gt=0, le=1_000_000, max_digits=12, decimal_places=3)]
Hertz = Annotated[PlainDecimal, Field(gt=0, le=1_000, max_digits=6, decimal_places=3)]
Celsius = Annotated[PlainDecimal, Field(ge=-100, le=150, max_digits=7, decimal_places=3)]


class PersonRef(BaseModel):
    id: uuid.UUID
    full_name: str


class RevisionCreate(BaseModel):
    revision_reason: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=1, max_length=500)
    ]
    change_source: ChangeSource
    # Blueprint 7.4: a revision outside the original scope uses the plan's revision credits.
    outside_original_scope: bool = False


class RevisionSummary(BaseModel):
    id: uuid.UUID
    revision_code: str
    revision_number: int
    status: RevisionStatus
    revision_reason: str
    change_source: ChangeSource
    supersedes_revision_id: uuid.UUID | None
    equipment_count: int
    created_by: PersonRef | None
    created_at: datetime
    superseded_at: datetime | None
    outside_original_scope: bool = False


class PvConfigurationIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    target_dc_capacity_kw: Kilowatts | None = None
    target_ac_capacity_kw: Kilowatts | None = None
    phase_type: ServicePhase = ServicePhase.NOT_SPECIFIED
    ac_voltage_v: Volts | None = None
    frequency_hz: Hertz | None = None
    design_min_cell_temp_c: Celsius | None = None
    design_max_cell_temp_c: Celsius | None = None
    temperature_source: Text500 | None = None
    design_notes: (
        Annotated[str, StringConstraints(strip_whitespace=True, max_length=5000)] | None
    ) = None

    @model_validator(mode="after")
    def _temperatures(self) -> PvConfigurationIn:
        low, high = self.design_min_cell_temp_c, self.design_max_cell_temp_c
        if low is not None and high is not None and low > high:
            msg = "The minimum design cell temperature must not exceed the maximum."
            raise ValueError(msg)
        if (low is not None or high is not None) and not self.temperature_source:
            msg = "Enter where the design cell temperatures come from (temperature source)."
            raise ValueError(msg)
        return self


class PvConfigurationOut(BaseModel):
    target_dc_capacity_kw: PlainDecimal | None
    target_ac_capacity_kw: PlainDecimal | None
    phase_type: ServicePhase
    ac_voltage_v: PlainDecimal | None
    frequency_hz: PlainDecimal | None
    design_min_cell_temp_c: PlainDecimal | None
    design_max_cell_temp_c: PlainDecimal | None
    temperature_source: str | None
    design_notes: str | None


class SnapshotFromCatalogue(BaseModel):
    equipment_model_id: uuid.UUID
    quantity: Annotated[int, Field(ge=1, le=10_000_000)] | None = None
    tag: Annotated[str, StringConstraints(strip_whitespace=True, max_length=60)] | None = None
    notes: Text500 | None = None


class SnapshotManual(BaseModel):
    equipment_type: EquipmentType
    manufacturer: Name
    model: Name
    datasheet_revision: Annotated[str, StringConstraints(strip_whitespace=True, max_length=80)] = ""
    source_type: Literal["customer_supplied", "manual_entry"] = "manual_entry"
    specifications: dict[str, Any] = Field(default_factory=dict)
    quantity: Annotated[int, Field(ge=1, le=10_000_000)] | None = None
    tag: Annotated[str, StringConstraints(strip_whitespace=True, max_length=60)] | None = None
    notes: Text500 | None = None


class SnapshotUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    quantity: Annotated[int, Field(ge=1, le=10_000_000)] | None = None
    tag: Annotated[str, StringConstraints(strip_whitespace=True, max_length=60)] | None = None
    notes: Text500 | None = None


class SnapshotOut(BaseModel):
    id: uuid.UUID
    equipment_model_id: uuid.UUID | None
    equipment_type: EquipmentType
    manufacturer: str
    model: str
    datasheet_revision: str
    specifications: dict[str, Any]
    datasheet_file_id: uuid.UUID | None
    source_type: EquipmentSource
    verified_status: VerificationStatus
    missing_fields: list[str]
    quantity: int | None
    tag: str | None
    notes: str | None
    created_at: datetime


class Warning(BaseModel):
    code: str
    message: str


class StringIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    inverter_snapshot_id: uuid.UUID
    module_snapshot_id: uuid.UUID
    mppt_number: Annotated[int, Field(ge=1, le=1000)]
    modules_per_string: Annotated[int, Field(ge=1, le=1000)]
    parallel_string_count: Annotated[int, Field(ge=1, le=1000)] = 1
    orientation_group: (
        Annotated[str, StringConstraints(strip_whitespace=True, max_length=60)] | None
    ) = None
    tilt_degrees: (
        Annotated[PlainDecimal, Field(ge=0, le=90, max_digits=5, decimal_places=2)] | None
    ) = None
    notes: Text500 | None = None


class StringUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    mppt_number: Annotated[int, Field(ge=1, le=1000)] | None = None
    modules_per_string: Annotated[int, Field(ge=1, le=1000)] | None = None
    parallel_string_count: Annotated[int, Field(ge=1, le=1000)] | None = None
    orientation_group: (
        Annotated[str, StringConstraints(strip_whitespace=True, max_length=60)] | None
    ) = None
    tilt_degrees: (
        Annotated[PlainDecimal, Field(ge=0, le=90, max_digits=5, decimal_places=2)] | None
    ) = None
    notes: Text500 | None = None


class StringOut(BaseModel):
    id: uuid.UUID
    inverter_snapshot_id: uuid.UUID
    inverter_label: str
    module_snapshot_id: uuid.UUID
    module_label: str
    mppt_number: int
    modules_per_string: int
    parallel_string_count: int
    orientation_group: str | None
    tilt_degrees: PlainDecimal | None
    notes: str | None


class RevisionOut(RevisionSummary):
    editable: bool
    configuration: PvConfigurationOut
    equipment: list[SnapshotOut]
    strings: list[StringOut]
    cable_runs: list[CableRunOut]
    warnings: list[Warning]


class FieldChange(BaseModel):
    field: str
    before: Any
    after: Any


class EquipmentChange(BaseModel):
    change: Literal["added", "removed", "changed"]
    equipment_type: EquipmentType
    label: str
    fields: list[FieldChange]


class RevisionComparison(BaseModel):
    base: RevisionSummary
    target: RevisionSummary
    configuration_changes: list[FieldChange]
    equipment_changes: list[EquipmentChange]
