"""Design revisions and equipment snapshots.

Sprint 3 done-criterion: equipment changes cannot silently mutate a previous revision.

# SYNTHETIC TEST FIXTURE — not design data. All ratings and values are invented placeholders.
"""

from __future__ import annotations

from typing import Any

import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.exc import DBAPIError

from azra_api.core.config import Settings

from .conftest import Api, ApiHarness
from .test_equipment import MODULE_SPECS, make_catalogue


def _setup(harness: ApiHarness, email: str = "owner@design.example.com") -> dict[str, Any]:
    owner, me = harness.signup(email, "Design Org")
    org = me["memberships"][0]["organization"]["id"]
    project = owner.post(
        f"/api/v1/organizations/{org}/projects",
        json={
            "name": "Synthetic",
            "project_type": "rooftop_pv",
            "country_code": "IN",
            "currency": "INR",
            "unit_system": "metric",
        },
    ).json()
    owner.patch(
        f"/api/v1/organizations/{org}/projects/{project['id']}",
        json={
            "target_dc_capacity_kw": "10",
            "service_voltage_v": "1",
            "service_phase": "three_phase",
        },
    )
    model = make_catalogue(owner, org)
    return {
        "owner": owner,
        "org": org,
        "project": project,
        "model": model,
        "base": f"/api/v1/organizations/{org}/projects/{project['id']}/design-revisions",
    }


def _start_r0(api: Api, base: str) -> dict[str, Any]:
    r = api.post(base, json={"revision_reason": "Initial design", "change_source": "initial"})
    assert r.status_code == 201, r.text
    return r.json()  # type: ignore[no-any-return]


def test_r0_copies_intake_values_and_warns(harness: ApiHarness) -> None:
    s = _setup(harness)
    r0 = _start_r0(s["owner"], s["base"])
    assert r0["revision_code"] == "R0"
    assert r0["status"] == "draft"
    assert r0["editable"] is True
    config = r0["configuration"]
    assert config["target_dc_capacity_kw"] == "10"
    assert config["phase_type"] == "three_phase"
    # Temperatures are never prefilled.
    assert config["design_min_cell_temp_c"] is None
    codes = {w["code"] for w in r0["warnings"]}
    assert {"no_module", "no_inverter", "no_design_temperatures"} <= codes


def test_catalogue_edit_does_not_change_existing_snapshot(harness: ApiHarness) -> None:
    s = _setup(harness)
    api: Api = s["owner"]
    r0 = _start_r0(api, s["base"])
    r = api.post(
        f"{s['base']}/{r0['id']}/equipment",
        json={"equipment_model_id": s["model"]["id"], "quantity": 20, "tag": "M1"},
    )
    assert r.status_code == 201, r.text
    snap = r.json()["equipment"][0]
    assert snap["source_type"] == "catalogue"
    assert snap["specifications"]["pmax_stc_w"] == "100"
    assert snap["verified_status"] == "unverified"
    assert any(w["code"] == "unverified_equipment" for w in r.json()["warnings"])

    # Change the catalogue entry afterwards.
    model_url = f"/api/v1/organizations/{s['org']}/equipment/models/{s['model']['id']}"
    api.patch(model_url, json={"specifications": {**MODULE_SPECS, "pmax_stc_w": "999"}})

    again = api.get(f"{s['base']}/{r0['id']}").json()
    assert again["equipment"][0]["specifications"]["pmax_stc_w"] == "100"


def test_new_revision_locks_previous_and_copies_forward(harness: ApiHarness) -> None:
    s = _setup(harness)
    api: Api = s["owner"]
    r0 = _start_r0(api, s["base"])
    api.post(f"{s['base']}/{r0['id']}/equipment", json={"equipment_model_id": s["model"]["id"]})
    r = api.put(
        f"{s['base']}/{r0['id']}/pv-configuration",
        json={
            "target_dc_capacity_kw": "10",
            "phase_type": "three_phase",
            "design_min_cell_temp_c": "-5",
            "design_max_cell_temp_c": "70",
            "temperature_source": "Synthetic site data",
        },
    )
    assert r.status_code == 200, r.text

    # The next revision must give a real reason.
    assert (
        api.post(s["base"], json={"revision_reason": "x", "change_source": "initial"}).status_code
        == 422
    )
    r = api.post(
        s["base"], json={"revision_reason": "Client changed module", "change_source": "client"}
    )
    assert r.status_code == 201, r.text
    r1 = r.json()
    assert r1["revision_code"] == "R1"
    assert r1["supersedes_revision_id"] == r0["id"]
    assert len(r1["equipment"]) == 1
    assert r1["configuration"]["design_min_cell_temp_c"] == "-5"

    old = api.get(f"{s['base']}/{r0['id']}").json()
    assert old["status"] == "superseded"
    assert old["editable"] is False

    # Every write to the locked revision is refused.
    refused = [
        api.post(
            f"{s['base']}/{r0['id']}/equipment", json={"equipment_model_id": s["model"]["id"]}
        ),
        api.put(f"{s['base']}/{r0['id']}/pv-configuration", json={"phase_type": "single_phase"}),
        api.patch(
            f"{s['base']}/{r0['id']}/equipment/{old['equipment'][0]['id']}", json={"quantity": 2}
        ),
        api.delete(f"{s['base']}/{r0['id']}/equipment/{old['equipment'][0]['id']}"),
    ]
    assert [r.status_code for r in refused] == [409, 409, 409, 409]

    # Change R1 and compare.
    api.delete(f"{s['base']}/{r1['id']}/equipment/{r1['equipment'][0]['id']}")
    api.post(
        f"{s['base']}/{r1['id']}/equipment/manual",
        json={
            "equipment_type": "inverter",
            "manufacturer": "Synthetic Inverter Co",
            "model": "SYN-INV-1",
            "source_type": "customer_supplied",
            "specifications": {"mppt_count": 2},
        },
    )
    api.put(
        f"{s['base']}/{r1['id']}/pv-configuration",
        json={
            "target_dc_capacity_kw": "12",
            "phase_type": "three_phase",
            "design_min_cell_temp_c": "-5",
            "design_max_cell_temp_c": "70",
            "temperature_source": "Synthetic site data",
        },
    )
    cmp = api.get(f"{s['base']}/compare?base={r0['id']}&target={r1['id']}").json()
    assert {c["field"] for c in cmp["configuration_changes"]} == {"target_dc_capacity_kw"}
    assert sorted(c["change"] for c in cmp["equipment_changes"]) == ["added", "removed"]

    summaries = api.get(s["base"]).json()
    assert [x["revision_code"] for x in summaries] == ["R1", "R0"]

    activity = [
        e["event_type"]
        for e in api.get(s["base"].removesuffix("/design-revisions") + "/activity").json()
    ]
    assert "design.revision_created" in activity
    assert "design.equipment_added" in activity


def test_manual_equipment_is_never_verified(harness: ApiHarness) -> None:
    s = _setup(harness)
    r0 = _start_r0(s["owner"], s["base"])
    r = s["owner"].post(
        f"{s['base']}/{r0['id']}/equipment/manual",
        json={
            "equipment_type": "module",
            "manufacturer": "Synthetic",
            "model": "SYN-M",
            "specifications": {"pmax_stc_w": "100"},
        },
    )
    assert r.status_code == 201
    snap = r.json()["equipment"][0]
    assert snap["verified_status"] == "unverified"
    assert "voc_v" in snap["missing_fields"]
    bad = s["owner"].post(
        f"{s['base']}/{r0['id']}/equipment/manual",
        json={
            "equipment_type": "module",
            "manufacturer": "Synthetic",
            "model": "SYN-M",
            "specifications": {"invented": "1"},
        },
    )
    assert bad.status_code == 422


def test_temperatures_need_a_source(harness: ApiHarness) -> None:
    s = _setup(harness)
    r0 = _start_r0(s["owner"], s["base"])
    url = f"{s['base']}/{r0['id']}/pv-configuration"
    assert s["owner"].put(url, json={"design_min_cell_temp_c": "-5"}).status_code == 422
    assert (
        s["owner"]
        .put(
            url,
            json={
                "design_min_cell_temp_c": "80",
                "design_max_cell_temp_c": "70",
                "temperature_source": "x",
            },
        )
        .status_code
        == 422
    )


def test_design_permissions(harness: ApiHarness) -> None:
    s = _setup(harness)
    r0 = _start_r0(s["owner"], s["base"])
    qa, _ = harness.invite_and_join(s["owner"], s["org"], "qa@design.example.com", "qa_checker")
    eng, _ = harness.invite_and_join(
        s["owner"], s["org"], "eng@design.example.com", "design_engineer"
    )
    assert qa.get(f"{s['base']}/{r0['id']}").status_code == 200
    assert qa.put(f"{s['base']}/{r0['id']}/pv-configuration", json={}).status_code == 403
    assert eng.put(f"{s['base']}/{r0['id']}/pv-configuration", json={}).status_code == 200


def test_database_rejects_edits_to_locked_revisions(
    harness: ApiHarness, api_settings: Settings
) -> None:
    s = _setup(harness)
    api: Api = s["owner"]
    r0 = _start_r0(api, s["base"])
    api.post(f"{s['base']}/{r0['id']}/equipment", json={"equipment_model_id": s["model"]["id"]})
    r1 = api.post(
        s["base"], json={"revision_reason": "Synthetic change", "change_source": "engineer"}
    ).json()
    engine = create_engine(api_settings.database_url.get_secret_value())
    try:
        # Moving a snapshot from the locked R0 into the draft R1 is refused too.
        with pytest.raises(DBAPIError, match="locked"), engine.begin() as conn:
            conn.execute(
                text(
                    "UPDATE project_equipment_snapshots SET design_revision_id = :d"
                    " WHERE design_revision_id = :r"
                ),
                {"r": r0["id"], "d": r1["id"]},
            )
        for statement in (
            "UPDATE project_equipment_snapshots SET quantity = 99 WHERE design_revision_id = :r",
            "DELETE FROM project_equipment_snapshots WHERE design_revision_id = :r",
            "UPDATE pv_system_configurations SET frequency_hz = 1 WHERE design_revision_id = :r",
            "UPDATE design_revisions SET revision_reason = 'rewritten' WHERE id = :r",
            "DELETE FROM design_revisions WHERE id = :r",
        ):
            with (
                pytest.raises(DBAPIError, match=r"locked|cannot be deleted"),
                engine.begin() as conn,
            ):
                conn.execute(text(statement), {"r": r0["id"]})
    finally:
        engine.dispose()
