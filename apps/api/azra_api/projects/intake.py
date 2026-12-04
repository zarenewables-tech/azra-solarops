"""Intake completeness checklist (blueprint 7.2 step 2, 9.1 step 6).

This is Azra's project-intake *data-completeness* policy: it checks that information and files
an engineer needs have been supplied. It does not check electrical values or compliance, and
"complete" never means "correct". Required items gate the move to Ready for Engineering;
recommended items are shown but never block. Saving an incomplete project is always allowed.

Changing the item list is a reviewed code change and must bump INTAKE_POLICY_VERSION.
"""

from __future__ import annotations

from collections.abc import Collection
from dataclasses import dataclass
from decimal import Decimal
from typing import Any, Literal

from azra_api.files.models import FileCategory
from azra_api.projects.models import (
    CountryCode,
    GridConnection,
    ProjectType,
    ServicePhase,
    VerifiedStatus,
)

INTAKE_POLICY_VERSION = "2026-12-04.1"

Level = Literal["required", "recommended"]

SITE_DOCUMENT_CATEGORIES = frozenset(
    {FileCategory.SITE_PLAN, FileCategory.ROOF_PLAN, FileCategory.SITE_SURVEY}
)


@dataclass(frozen=True)
class IntakeSnapshot:
    """Everything the checklist looks at, decoupled from the ORM so it is easy to test."""

    country_code: CountryCode
    project_type: ProjectType
    has_client: bool
    address: str | None
    city_county: str | None
    state_region: str | None
    latitude: Decimal | None
    longitude: Decimal | None
    utility_or_discom: str | None
    ahj_name: str | None
    grid_connection: GridConnection
    service_voltage_v: Decimal | None
    service_phase: ServicePhase
    frequency_hz: Decimal | None
    target_dc_capacity_w: Decimal | None
    target_ac_capacity_w: Decimal | None
    due_date_set: bool
    required_deliverable_count: int
    file_categories: Collection[FileCategory]
    authority_details: dict[str, Any]
    verified_status: VerifiedStatus
    unverified_acknowledged: bool


@dataclass(frozen=True)
class IntakeItem:
    key: str
    label: str
    level: Level
    complete: bool
    hint: str


@dataclass(frozen=True)
class IntakeResult:
    policy_version: str
    items: tuple[IntakeItem, ...]

    @property
    def required_missing(self) -> list[IntakeItem]:
        return [i for i in self.items if i.level == "required" and not i.complete]

    @property
    def recommended_missing(self) -> list[IntakeItem]:
        return [i for i in self.items if i.level == "recommended" and not i.complete]

    @property
    def ready_for_engineering(self) -> bool:
        return not self.required_missing


def _filled(value: str | None) -> bool:
    return bool(value and value.strip())


def evaluate_intake(s: IntakeSnapshot) -> IntakeResult:
    india = s.country_code == CountryCode.IN
    has_pv = s.project_type != ProjectType.BESS_ONLY
    has_storage = s.project_type in (ProjectType.PV_BESS, ProjectType.BESS_ONLY)
    files = set(s.file_categories)
    details = s.authority_details
    items: list[IntakeItem] = []

    def add(key: str, label: str, level: Level, complete: bool, hint: str) -> None:
        items.append(IntakeItem(key, label, level, complete, hint))

    # ---- Required ----
    add("client", "Client selected", "required", s.has_client, "Choose or create the client.")
    add(
        "location",
        "Site address and state",
        "required",
        (_filled(s.address) or _filled(s.city_county)) and _filled(s.state_region),
        "Enter the street address or city, and the state.",
    )
    add(
        "utility",
        "DISCOM / distribution licensee" if india else "Utility / interconnection provider",
        "required",
        _filled(s.utility_or_discom),
        "Enter the name as shown on the client's utility records.",
    )
    if not india:
        add(
            "ahj",
            "AHJ / building department",
            "required",
            _filled(s.ahj_name),
            "Enter the authority having jurisdiction for this address.",
        )
    add(
        "grid_connection",
        "Grid connection type",
        "required",
        s.grid_connection != GridConnection.NOT_SPECIFIED,
        "Grid-connected, off-grid or hybrid.",
    )
    add(
        "service",
        "Service voltage and phase",
        "required",
        s.service_voltage_v is not None and s.service_phase != ServicePhase.NOT_SPECIFIED,
        "As confirmed from utility or site records. Do not guess.",
    )
    if has_pv:
        add(
            "dc_capacity",
            "Target DC capacity",
            "required",
            s.target_dc_capacity_w is not None,
            "The client's target PV array size, in kW.",
        )
    else:
        add(
            "ac_capacity",
            "Target AC (power) capacity",
            "required",
            s.target_ac_capacity_w is not None,
            "The client's target storage power rating, in kW.",
        )
    add(
        "deliverables",
        "At least one required deliverable",
        "required",
        s.required_deliverable_count > 0,
        "Choose what the client needs (SLD, cable schedule, calculation report ...).",
    )
    add(
        "site_documents",
        "Site plan, roof plan or site survey uploaded",
        "required",
        bool(files & SITE_DOCUMENT_CATEGORIES),
        "Upload at least one site plan, roof plan or survey.",
    )
    add(
        "jurisdiction",
        "Jurisdiction status reviewed",
        "required",
        s.verified_status == VerifiedStatus.VERIFIED or s.unverified_acknowledged,
        "No verified jurisdiction profile exists yet: an engineer must acknowledge this.",
    )

    # ---- Recommended ----
    add(
        "coordinates",
        "Site coordinates",
        "recommended",
        s.latitude is not None and s.longitude is not None,
        "Latitude and longitude help later shading and weather steps.",
    )
    add(
        "frequency",
        "Grid frequency",
        "recommended",
        s.frequency_hz is not None,
        "As stated by the utility.",
    )
    if has_pv:
        add(
            "ac_capacity",
            "Target AC capacity",
            "recommended",
            s.target_ac_capacity_w is not None,
            "The client's target inverter AC rating, in kW.",
        )
    add(
        "existing_drawings",
        "Existing electrical drawings",
        "recommended",
        FileCategory.EXISTING_ELECTRICAL_DRAWING in files,
        "Existing SLD or switchboard drawings.",
    )
    add(
        "utility_bill",
        "Utility bill",
        "recommended",
        FileCategory.UTILITY_BILL in files,
        "A recent bill confirms consumer details and supply.",
    )
    add(
        "load_profile",
        "Load profile",
        "recommended",
        FileCategory.LOAD_PROFILE in files,
        "Needed for storage sizing." if has_storage else "Helps size self-consumption.",
    )
    add(
        "datasheets",
        "Equipment datasheets",
        "recommended",
        FileCategory.EQUIPMENT_DATASHEET in files,
        "Module, inverter or battery datasheets the client has chosen.",
    )
    add("photos", "Site photos", "recommended", FileCategory.PHOTO in files, "Roof, meter, panels.")
    add("due_date", "Due date", "recommended", s.due_date_set, "When the client needs the work.")
    if india:
        add(
            "consumer_category",
            "Consumer category",
            "recommended",
            _filled(details.get("consumer_category")),
            "As shown on the electricity bill.",
        )
        add(
            "metering",
            "Metering arrangement selected",
            "recommended",
            details.get("metering_arrangement") not in (None, "not_determined"),
            "Chosen by the project team; not inferred from the state.",
        )
        add(
            "electrical_inspector",
            "Electrical inspector / CEIG applicability",
            "recommended",
            details.get("electrical_inspector_status", "not_determined") != "not_determined",
            "Record whether inspection applies, with its source.",
        )
    else:
        add(
            "nec_edition",
            "Adopted NEC edition with source",
            "recommended",
            _filled(details.get("adopted_nec_edition"))
            and _filled(details.get("adopted_code_source")),
            "Enter the edition the AHJ has adopted and where you confirmed it.",
        )
        add(
            "pe_stamp",
            "PE stamp requirement",
            "recommended",
            details.get("pe_stamp_status", "not_determined") != "not_determined",
            "Required, not required, with evidence.",
        )

    return IntakeResult(policy_version=INTAKE_POLICY_VERSION, items=tuple(items))
