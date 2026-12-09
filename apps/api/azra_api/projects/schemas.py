"""Request/response models for projects (blueprint 9.1 wizard, 20.2 tables).

Units at the API boundary: voltage in V, frequency in Hz, capacity in kW (converted to W for
storage). These are intake values reported by the project team, never calculated results.
"""

from __future__ import annotations

import uuid
from datetime import date, datetime
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, field_validator

from azra_api.core.decimals import PlainDecimal
from azra_api.identity.models import UnitSystem
from azra_api.identity.schemas import check_timezone
from azra_api.projects.models import (
    CountryCode,
    DeliverableFormat,
    DeliverableStatus,
    DeliverableType,
    GridConnection,
    Priority,
    ProjectStatus,
    ProjectType,
    ReviewLevel,
    ServicePhase,
    VerifiedStatus,
)

Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]
Text120 = Annotated[str, StringConstraints(strip_whitespace=True, max_length=120)]
Text200 = Annotated[str, StringConstraints(strip_whitespace=True, max_length=200)]
Text300 = Annotated[str, StringConstraints(strip_whitespace=True, max_length=300)]
LongText = Annotated[str, StringConstraints(strip_whitespace=True, max_length=5000)]
ProjectNumber = Annotated[
    str,
    StringConstraints(
        strip_whitespace=True, min_length=1, max_length=40, pattern=r"^[A-Za-z0-9][A-Za-z0-9._/-]*$"
    ),
]
Currency = Annotated[str, StringConstraints(pattern=r"^[A-Z]{3}$")]
PostalCode = Annotated[str, StringConstraints(strip_whitespace=True, max_length=20)]
# Data-entry guards only (catch typos such as a missing decimal point); not engineering limits.
Latitude = Annotated[PlainDecimal, Field(ge=-90, le=90, max_digits=9, decimal_places=6)]
Longitude = Annotated[PlainDecimal, Field(ge=-180, le=180, max_digits=9, decimal_places=6)]
Volts = Annotated[PlainDecimal, Field(gt=0, le=1_000_000, max_digits=12, decimal_places=3)]
Hertz = Annotated[PlainDecimal, Field(gt=0, le=1_000, max_digits=6, decimal_places=3)]
Kilowatts = Annotated[PlainDecimal, Field(gt=0, le=10_000_000, max_digits=13, decimal_places=3)]

InitialStatus = Literal["lead", "intake"]


# ---- Equipment named at intake (verified catalogue arrives in Sprint 3) --------------------


class EquipmentEntry(BaseModel):
    manufacturer: Text200 | None = None
    model: Text200 | None = None
    source: Literal["catalogue", "customer_supplied", "manual_entry"] = "manual_entry"
    datasheet_file_id: uuid.UUID | None = None
    notes: Text300 | None = None


class EquipmentIntake(BaseModel):
    module: EquipmentEntry | None = None
    inverter: EquipmentEntry | None = None
    battery: EquipmentEntry | None = None


# ---- Project -------------------------------------------------------------------------------


class ProjectCreate(BaseModel):
    """Wizard step 1. The project is saved as a draft immediately."""

    name: Name
    project_number: ProjectNumber | None = None
    client_id: uuid.UUID | None = None
    project_type: ProjectType
    country_code: CountryCode
    currency: Currency
    unit_system: UnitSystem
    timezone: str | None = None
    pm_surya_ghar_scheme: bool = False
    status: InitialStatus = "intake"
    priority: Priority = Priority.NORMAL
    project_manager_id: uuid.UUID | None = None
    due_date: date | None = None

    @field_validator("timezone")
    @classmethod
    def _tz(cls, value: str | None) -> str | None:
        return None if value is None else check_timezone(value)


class ProjectUpdate(BaseModel):
    """Any wizard step or edit. Country cannot change: a project keeps one country pack."""

    model_config = ConfigDict(extra="forbid")

    name: Name | None = None
    project_number: ProjectNumber | None = None
    client_id: uuid.UUID | None = None
    project_type: ProjectType | None = None
    pm_surya_ghar_scheme: bool | None = None
    currency: Currency | None = None
    unit_system: UnitSystem | None = None
    timezone: str | None = None

    address: LongText | None = None
    city_county: Text120 | None = None
    district: Text120 | None = None
    state_region: Text120 | None = None
    postal_code: PostalCode | None = None
    latitude: Latitude | None = None
    longitude: Longitude | None = None
    utility_or_discom: Text200 | None = None
    ahj_name: Text200 | None = None

    grid_connection: GridConnection | None = None
    service_voltage_v: Volts | None = None
    service_phase: ServicePhase | None = None
    frequency_hz: Hertz | None = None
    target_dc_capacity_kw: Kilowatts | None = None
    target_ac_capacity_kw: Kilowatts | None = None
    existing_service_notes: LongText | None = None
    equipment_intake: EquipmentIntake | None = None

    priority: Priority | None = None
    project_manager_id: uuid.UUID | None = None
    due_date: date | None = None
    permit_submission_date: date | None = None
    wizard_step: int | None = Field(default=None, ge=1, le=6)
    notes: LongText | None = None

    @field_validator("timezone")
    @classmethod
    def _tz(cls, value: str | None) -> str | None:
        return None if value is None else check_timezone(value)


class PersonRef(BaseModel):
    id: uuid.UUID
    full_name: str


class ClientRef(BaseModel):
    id: uuid.UUID
    company_name: str


class ProjectSummary(BaseModel):
    id: uuid.UUID
    project_number: str
    name: str
    client: ClientRef | None
    project_type: ProjectType
    country_code: CountryCode
    state_region: str | None
    city_county: str | None
    status: ProjectStatus
    priority: Priority
    target_dc_capacity_kw: PlainDecimal | None
    target_ac_capacity_kw: PlainDecimal | None
    project_manager: PersonRef | None
    due_date: date | None
    wizard_step: int
    updated_at: datetime


class ProjectPage(BaseModel):
    items: list[ProjectSummary]
    total: int
    limit: int
    offset: int


# ---- Authority / jurisdiction (blueprint 4.2, 5.2, 9.1 step 2) ------------------------------

DeterminationStatus = Literal["required", "not_required", "not_determined"]


class IndiaAuthorityDetails(BaseModel):
    model_config = ConfigDict(extra="forbid")

    serc: Text200 | None = None
    consumer_category: Text120 | None = None
    sanctioned_demand_value: (
        Annotated[PlainDecimal, Field(gt=0, max_digits=12, decimal_places=3)] | None
    ) = None
    sanctioned_demand_unit: Literal["kW", "kVA"] | None = None
    # Selected by the project team; never inferred from the state (blueprint 4.2).
    metering_arrangement: (
        Literal["net_metering", "net_billing", "gross_metering", "other", "not_determined"] | None
    ) = None
    electrical_inspector_status: DeterminationStatus = "not_determined"
    electrical_inspector_source: Text300 | None = None
    notes: LongText | None = None


class USAuthorityDetails(BaseModel):
    model_config = ConfigDict(extra="forbid")

    county: Text120 | None = None
    city_municipality: Text120 | None = None
    # As adopted by the AHJ and entered by the team with its source. Never inferred from the
    # latest published edition (CLAUDE.md engineering-safety rules).
    adopted_nec_edition: (
        Annotated[str, StringConstraints(strip_whitespace=True, max_length=40)] | None
    ) = None
    adopted_code_source: Text300 | None = None
    local_amendments: LongText | None = None
    building_fire_code_notes: LongText | None = None
    interconnection_rules_reference: Text300 | None = None
    pe_stamp_status: DeterminationStatus = "not_determined"
    pe_stamp_evidence: Text300 | None = None
    notes: LongText | None = None


class AuthorityUpdate(BaseModel):
    india: IndiaAuthorityDetails | None = None
    us: USAuthorityDetails | None = None


class LinkedProfile(BaseModel):
    id: uuid.UUID
    label: str
    status: str
    review_due_at: date | None
    linked_by: PersonRef | None
    linked_at: datetime | None
    problem: str | None


class JurisdictionState(BaseModel):
    verified_status: VerifiedStatus
    label: str
    message: str
    acknowledged: bool
    acknowledged_by: PersonRef | None
    acknowledged_at: datetime | None
    acknowledgement_statement: str
    profile: LinkedProfile | None
    link_statement: str


class AuthorityOut(BaseModel):
    country_code: CountryCode
    india: IndiaAuthorityDetails | None
    us: USAuthorityDetails | None
    profile_id: uuid.UUID | None
    profile_version: str | None


class AcknowledgeRequest(BaseModel):
    confirm: Literal[True]


class JurisdictionProfileLink(BaseModel):
    """Link (or unlink, with ``null``) a verified jurisdiction profile to the project."""

    model_config = ConfigDict(extra="forbid")

    profile_id: uuid.UUID | None
    confirm: Literal[True]


class RulePackSelect(BaseModel):
    """Select (or clear, with ``null``) the project's rule pack. Selecting is a reviewer's
    confirmation that the pack applies to this project (blueprint 3)."""

    model_config = ConfigDict(extra="forbid")

    rule_pack_id: uuid.UUID | None
    confirm: Literal[True]


class ProjectRulePack(BaseModel):
    id: uuid.UUID
    pack_key: str
    name: str
    version: str
    label: str
    country_code: str
    jurisdiction_level: str
    jurisdiction_key: str
    effective_from: date | None
    effective_to: date | None
    status: str
    content_sha256: str | None
    selected_by: PersonRef | None
    selected_at: datetime | None
    reference_date: date
    usable: bool
    problem: str | None


# ---- Deliverables (wizard step 5) ----------------------------------------------------------


class DeliverableIn(BaseModel):
    deliverable_type: DeliverableType
    description: Text300 | None = None
    required: bool = True
    format: DeliverableFormat = DeliverableFormat.PDF
    review_level: ReviewLevel = ReviewLevel.INDEPENDENT_CHECK
    due_date: date | None = None


class DeliverablesUpdate(BaseModel):
    deliverables: list[DeliverableIn] = Field(max_length=30)


class DeliverableOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    deliverable_type: DeliverableType
    description: str | None
    required: bool
    format: DeliverableFormat
    review_level: ReviewLevel
    status: DeliverableStatus
    due_date: date | None


# ---- Intake completeness --------------------------------------------------------------------


class IntakeItemOut(BaseModel):
    key: str
    label: str
    level: Literal["required", "recommended"]
    complete: bool
    hint: str


class IntakeReport(BaseModel):
    policy_version: str
    ready_for_engineering: bool
    required_missing: int
    recommended_missing: int
    items: list[IntakeItemOut]


# ---- Status and activity --------------------------------------------------------------------


class TeamUpdate(BaseModel):
    """The planned project team (blueprint 7.3). Every field is replaced; null clears it."""

    model_config = ConfigDict(extra="forbid")

    project_manager_id: uuid.UUID | None = None
    design_engineer_id: uuid.UUID | None = None
    qa_checker_id: uuid.UUID | None = None


class StatusChange(BaseModel):
    status: ProjectStatus
    note: Text300 | None = None


class ActivityOut(BaseModel):
    id: uuid.UUID
    event_type: str
    summary: str
    actor: PersonRef | None
    details: dict[str, object]
    created_at: datetime


# ---- Detail ---------------------------------------------------------------------------------


class ProjectOut(BaseModel):
    id: uuid.UUID
    project_number: str
    name: str
    client: ClientRef | None
    project_type: ProjectType
    country_code: CountryCode
    pm_surya_ghar_scheme: bool
    currency: str
    unit_system: UnitSystem
    timezone: str

    address: str | None
    city_county: str | None
    district: str | None
    state_region: str | None
    postal_code: str | None
    latitude: PlainDecimal | None
    longitude: PlainDecimal | None
    utility_or_discom: str | None
    ahj_name: str | None

    grid_connection: GridConnection
    service_voltage_v: PlainDecimal | None
    service_phase: ServicePhase
    frequency_hz: PlainDecimal | None
    target_dc_capacity_kw: PlainDecimal | None
    target_ac_capacity_kw: PlainDecimal | None
    existing_service_notes: str | None
    equipment_intake: EquipmentIntake

    status: ProjectStatus
    priority: Priority
    project_manager: PersonRef | None
    design_engineer: PersonRef | None = None
    qa_checker: PersonRef | None = None
    due_date: date | None
    permit_submission_date: date | None
    wizard_step: int
    notes: str | None

    authority: AuthorityOut
    jurisdiction: JurisdictionState
    rule_pack: ProjectRulePack | None
    rule_pack_statement: str
    deliverables: list[DeliverableOut]
    intake: IntakeReport
    created_by: PersonRef | None
    created_at: datetime
    updated_at: datetime
