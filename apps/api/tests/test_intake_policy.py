"""Intake completeness policy (pure function).

# SYNTHETIC TEST FIXTURE — not design data. Values below only exercise the checklist logic.
"""

from __future__ import annotations

from dataclasses import replace
from decimal import Decimal

from azra_api.files.models import FileCategory
from azra_api.projects.intake import INTAKE_POLICY_VERSION, IntakeSnapshot, evaluate_intake
from azra_api.projects.models import (
    CountryCode,
    GridConnection,
    ProjectType,
    ServicePhase,
    VerifiedStatus,
)

# SYNTHETIC TEST FIXTURE — not design data
COMPLETE_INDIA = IntakeSnapshot(
    country_code=CountryCode.IN,
    project_type=ProjectType.ROOFTOP_PV,
    has_client=True,
    address="Synthetic address",
    city_county=None,
    state_region="Synthetic state",
    latitude=None,
    longitude=None,
    utility_or_discom="Synthetic DISCOM",
    ahj_name=None,
    grid_connection=GridConnection.GRID_CONNECTED,
    service_voltage_v=Decimal(1),
    service_phase=ServicePhase.THREE_PHASE,
    frequency_hz=None,
    target_dc_capacity_w=Decimal(1),
    target_ac_capacity_w=None,
    due_date_set=False,
    required_deliverable_count=1,
    file_categories={FileCategory.ROOF_PLAN},
    authority_details={},
    verified_status=VerifiedStatus.UNVERIFIED,
    unverified_acknowledged=True,
)


def _keys(result: object, level: str) -> set[str]:
    return {i.key for i in getattr(result, "items", ()) if i.level == level and not i.complete}


def test_complete_required_items_make_project_ready() -> None:
    result = evaluate_intake(COMPLETE_INDIA)
    assert result.policy_version == INTAKE_POLICY_VERSION
    assert result.ready_for_engineering
    assert result.required_missing == []
    # Recommended items never block.
    assert result.recommended_missing


def test_empty_project_lists_every_required_item() -> None:
    empty = replace(
        COMPLETE_INDIA,
        has_client=False,
        address=None,
        state_region=None,
        utility_or_discom=None,
        grid_connection=GridConnection.NOT_SPECIFIED,
        service_voltage_v=None,
        service_phase=ServicePhase.NOT_SPECIFIED,
        target_dc_capacity_w=None,
        required_deliverable_count=0,
        file_categories=set(),
        unverified_acknowledged=False,
    )
    result = evaluate_intake(empty)
    assert not result.ready_for_engineering
    assert _keys(result, "required") == {
        "client",
        "location",
        "utility",
        "grid_connection",
        "service",
        "dc_capacity",
        "deliverables",
        "site_documents",
        "jurisdiction",
    }


def test_unacknowledged_unverified_jurisdiction_blocks() -> None:
    result = evaluate_intake(replace(COMPLETE_INDIA, unverified_acknowledged=False))
    assert _keys(result, "required") == {"jurisdiction"}


def test_verified_profile_needs_no_acknowledgement() -> None:
    snapshot = replace(
        COMPLETE_INDIA, verified_status=VerifiedStatus.VERIFIED, unverified_acknowledged=False
    )
    assert evaluate_intake(snapshot).ready_for_engineering


def test_voltage_without_phase_is_incomplete() -> None:
    result = evaluate_intake(replace(COMPLETE_INDIA, service_phase=ServicePhase.NOT_SPECIFIED))
    assert "service" in _keys(result, "required")


def test_us_projects_require_ahj_and_show_us_items_only() -> None:
    us = replace(COMPLETE_INDIA, country_code=CountryCode.US)
    result = evaluate_intake(us)
    assert _keys(result, "required") == {"ahj"}
    keys = {i.key for i in result.items}
    assert {"nec_edition", "pe_stamp"} <= keys
    assert not keys & {"metering", "electrical_inspector", "consumer_category"}
    assert evaluate_intake(replace(us, ahj_name="Synthetic AHJ")).ready_for_engineering


def test_india_projects_show_india_items_only() -> None:
    keys = {i.key for i in evaluate_intake(COMPLETE_INDIA).items}
    assert {"metering", "electrical_inspector", "consumer_category"} <= keys
    assert not keys & {"ahj", "nec_edition", "pe_stamp"}


def test_metering_not_determined_counts_as_missing() -> None:
    result = evaluate_intake(
        replace(COMPLETE_INDIA, authority_details={"metering_arrangement": "not_determined"})
    )
    assert "metering" in _keys(result, "recommended")
    result = evaluate_intake(
        replace(COMPLETE_INDIA, authority_details={"metering_arrangement": "net_metering"})
    )
    assert "metering" not in _keys(result, "recommended")


def test_nec_edition_needs_its_source() -> None:
    us = replace(COMPLETE_INDIA, country_code=CountryCode.US, ahj_name="Synthetic AHJ")
    only_edition = replace(us, authority_details={"adopted_nec_edition": "synthetic"})
    assert "nec_edition" in _keys(evaluate_intake(only_edition), "recommended")
    with_source = replace(
        us,
        authority_details={"adopted_nec_edition": "synthetic", "adopted_code_source": "doc"},
    )
    assert "nec_edition" not in _keys(evaluate_intake(with_source), "recommended")


def test_bess_only_requires_ac_capacity_instead_of_dc() -> None:
    bess = replace(COMPLETE_INDIA, project_type=ProjectType.BESS_ONLY, target_dc_capacity_w=None)
    result = evaluate_intake(bess)
    assert _keys(result, "required") == {"ac_capacity"}
    assert "dc_capacity" not in {i.key for i in result.items}
    assert evaluate_intake(replace(bess, target_ac_capacity_w=Decimal(1))).ready_for_engineering


def test_only_site_documents_satisfy_the_file_requirement() -> None:
    photos_only = replace(COMPLETE_INDIA, file_categories={FileCategory.PHOTO})
    assert "site_documents" in _keys(evaluate_intake(photos_only), "required")
    for category in (FileCategory.SITE_PLAN, FileCategory.SITE_SURVEY):
        snapshot = replace(COMPLETE_INDIA, file_categories={category})
        assert evaluate_intake(snapshot).ready_for_engineering


def test_whitespace_is_not_a_value() -> None:
    result = evaluate_intake(replace(COMPLETE_INDIA, utility_or_discom="   "))
    assert "utility" in _keys(result, "required")
