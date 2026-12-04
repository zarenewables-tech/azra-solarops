"""String layout per revision and stored, reproducible calculation runs.

# SYNTHETIC TEST FIXTURE — not design data. Ratings are invented round numbers (the same as
# tests/unit/test_pv_strings.py) and are not real products or engineering guidance.
"""

from __future__ import annotations

from decimal import Decimal
from typing import Any

import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.exc import DBAPIError

from azra_api.core.config import Settings

from .conftest import Api, ApiHarness
from .synthetic_files import PDF_BYTES

# SYNTHETIC TEST FIXTURE — not design data
MODULE_SPECS = {
    "pmax_stc_w": "400",
    "voc_v": "40",
    "vmp_v": "32",
    "isc_a": "10",
    "imp_a": "9",
    "temp_coeff_voc_pct_per_c": "-0.3",
    "temp_coeff_vmp_pct_per_c": "-0.4",
    "max_series_fuse_a": "20",
    "max_system_voltage_v": "1000",
}
# SYNTHETIC TEST FIXTURE — not design data
INVERTER_SPECS = {
    "rated_ac_power_w": "10000",
    "max_dc_input_voltage_v": "600",
    "mppt_voltage_min_v": "200",
    "mppt_voltage_max_v": "500",
    "mppt_count": 2,
    "max_input_current_per_mppt_a": "20",
    "max_short_circuit_current_per_mppt_a": "25",
    "max_dc_input_power_w": "15000",
}


def _model(api: Api, org: str, manufacturer_id: str, kind: str, number: str, specs: Any) -> str:
    base = f"/api/v1/organizations/{org}/equipment/models"
    r = api.post(
        base,
        json={
            "manufacturer_id": manufacturer_id,
            "equipment_type": kind,
            "model_number": number,
            "datasheet_revision": "A",
            "specifications": specs,
        },
    )
    assert r.status_code == 201, r.text
    model_id: str = r.json()["id"]
    assert api.upload(f"{base}/{model_id}/datasheet", "ds.pdf", PDF_BYTES).status_code == 200
    v = api.post(f"{base}/{model_id}/verification", json={"decision": "verified"})
    assert v.status_code == 200, v.text
    return model_id


def setup(harness: ApiHarness, email: str = "owner@calc.example.com") -> dict[str, Any]:
    owner, me = harness.signup(email, "Calc Org")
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
    mf = owner.post(
        f"/api/v1/organizations/{org}/equipment/manufacturers", json={"name": "Synthetic Co"}
    ).json()
    module_id = _model(owner, org, mf["id"], "module", "SYN-M", MODULE_SPECS)
    inverter_id = _model(owner, org, mf["id"], "inverter", "SYN-I", INVERTER_SPECS)
    base = f"/api/v1/organizations/{org}/projects/{project['id']}/design-revisions"
    r0 = owner.post(base, json={"revision_reason": "Initial", "change_source": "initial"}).json()
    rbase = f"{base}/{r0['id']}"
    owner.post(f"{rbase}/equipment", json={"equipment_model_id": module_id, "quantity": 12})
    rev = owner.post(f"{rbase}/equipment", json={"equipment_model_id": inverter_id}).json()
    by_type = {e["equipment_type"]: e["id"] for e in rev["equipment"]}
    put = owner.put(
        f"{rbase}/pv-configuration",
        json={
            "design_min_cell_temp_c": "-5",
            "design_max_cell_temp_c": "70",
            "temperature_source": "SYNTHETIC TEST FIXTURE",
        },
    )
    assert put.status_code == 200, put.text
    return {
        "owner": owner,
        "org": org,
        "project": project,
        "base": base,
        "rbase": rbase,
        "r0": r0,
        "module": by_type["module"],
        "inverter": by_type["inverter"],
    }


def add_string(api: Api, s: dict[str, Any], **overrides: Any) -> Any:
    body = {
        "inverter_snapshot_id": s["inverter"],
        "module_snapshot_id": s["module"],
        "mppt_number": 1,
        "modules_per_string": 12,
        "parallel_string_count": 1,
        **overrides,
    }
    return api.post(f"{s['rbase']}/strings", json=body)


def checks_by_key(run: dict[str, Any]) -> dict[str, dict[str, Any]]:
    return {c["key"]: c for c in run["output"]["checks"]}


def test_run_stores_inputs_outputs_and_reproduces(harness: ApiHarness) -> None:
    s = setup(harness)
    api: Api = s["owner"]
    r = add_string(api, s)
    assert r.status_code == 201, r.text
    assert r.json()["strings"][0]["modules_per_string"] == 12

    run = api.post(f"{s['rbase']}/calculations/pv-strings")
    assert run.status_code == 201, run.text
    data = run.json()
    assert data["status"] == "completed"
    assert data["engine_version"]
    assert data["calculation_version"] == "1.0.0"
    assert data["rule_pack_id"] is None
    assert data["worksheet_label"].startswith("Engineering worksheet")
    assert data["inputs_changed_since"] is False
    checks = checks_by_key(data)
    assert checks["string_voc_cold_vs_inverter_max_dc"]["status"] == "PASS"
    assert checks["string_voc_cold_vs_inverter_max_dc"]["value"] == "523.2"
    assert checks["mppt_operating_current"]["status"] == "NOT CHECKED"
    assert checks["module_quantity_matches_layout"]["status"] == "PASS"
    assert Decimal(data["input_snapshot"]["t_cell_min_c"]) == Decimal(-5)
    equipment = {e["equipment_type"]: e for e in data["provenance"]["equipment"]}
    assert equipment["module"]["verified_status"] == "verified"
    assert equipment["module"]["datasheet_revision"] == "A"
    assert data["provenance"]["temperatures"]["source"] == "SYNTHETIC TEST FIXTURE"

    rep = api.post(f"{s['rbase']}/calculations/{data['id']}/reproduce")
    assert rep.status_code == 200
    assert rep.json()["reproduced"] is True

    # Changing an input marks the stored run as stale; the stored run itself never changes.
    add_string(api, s, mppt_number=2, modules_per_string=10)
    runs = api.get(f"{s['rbase']}/calculations").json()
    assert len(runs) == 1
    assert runs[0]["inputs_changed_since"] is True
    again = api.get(f"{s['rbase']}/calculations/{data['id']}").json()
    assert again["output"] == data["output"]


def test_runs_are_append_only_in_the_database(harness: ApiHarness, api_settings: Settings) -> None:
    s = setup(harness)
    add_string(s["owner"], s)
    run = s["owner"].post(f"{s['rbase']}/calculations/pv-strings").json()
    engine = create_engine(api_settings.database_url.get_secret_value())
    try:
        for statement in (
            "UPDATE calculation_runs SET status = 'failed' WHERE id = :r",
            "DELETE FROM calculation_runs WHERE id = :r",
            "UPDATE calculation_results SET status = 'PASS' WHERE calculation_run_id = :r",
            "DELETE FROM calculation_results WHERE calculation_run_id = :r",
        ):
            with pytest.raises(DBAPIError, match="append-only"), engine.begin() as conn:
                conn.execute(text(statement), {"r": run["id"]})
    finally:
        engine.dispose()


def test_failing_and_unverified_inputs_are_reported(harness: ApiHarness) -> None:
    s = setup(harness)
    api: Api = s["owner"]
    add_string(api, s, modules_per_string=14)
    rev = api.post(
        f"{s['rbase']}/equipment/manual",
        json={"equipment_type": "inverter", "manufacturer": "Customer", "model": "X"},
    ).json()
    manual_inverter = next(e["id"] for e in rev["equipment"] if e["source_type"] == "manual_entry")
    add_string(api, s, inverter_snapshot_id=manual_inverter)
    data = api.post(f"{s['rbase']}/calculations/pv-strings").json()
    statuses = [
        c["status"]
        for c in data["output"]["checks"]
        if c["key"] == "string_voc_cold_vs_inverter_max_dc"
    ]
    # 14 modules exceed the synthetic 600 V limit; the manual inverter has no ratings.
    assert sorted(statuses) == ["FAIL", "NOT CHECKED"]
    assert any("Not verified" in w for w in data["warnings"])
    assert "max_dc_input_voltage_v" in data["output"]["unresolved_inputs"]


def test_string_validation_and_locking(harness: ApiHarness) -> None:
    s = setup(harness)
    api: Api = s["owner"]
    swapped = add_string(api, s, inverter_snapshot_id=s["module"], module_snapshot_id=s["inverter"])
    assert swapped.status_code == 422
    assert add_string(api, s, modules_per_string=0).status_code == 422
    sid = add_string(api, s).json()["strings"][0]["id"]
    patched = api.patch(f"{s['rbase']}/strings/{sid}", json={"parallel_string_count": 2})
    assert patched.json()["strings"][0]["parallel_string_count"] == 2

    r1 = api.post(s["base"], json={"revision_reason": "Change", "change_source": "client"}).json()
    # Strings are copied forward and point at R1's own equipment copies.
    assert len(r1["strings"]) == 1
    r1_equipment = {e["id"] for e in r1["equipment"]}
    assert r1["strings"][0]["inverter_snapshot_id"] in r1_equipment
    assert r1["strings"][0]["module_snapshot_id"] in r1_equipment
    # R0 is now locked.
    assert add_string(api, s).status_code == 409
    assert api.delete(f"{s['rbase']}/strings/{sid}").status_code == 409
    # Calculations can still run on a locked revision (its inputs cannot change).
    assert api.post(f"{s['rbase']}/calculations/pv-strings").status_code == 201

    # Removing equipment in the draft removes its strings.
    r1base = f"{s['base']}/{r1['id']}"
    module_copy = r1["strings"][0]["module_snapshot_id"]
    assert api.delete(f"{r1base}/equipment/{module_copy}").status_code == 204
    assert api.get(r1base).json()["strings"] == []


def test_calculation_permissions_and_isolation(harness: ApiHarness) -> None:
    s = setup(harness)
    owner: Api = s["owner"]
    add_string(owner, s)
    cad, _ = harness.invite_and_join(owner, s["org"], "cad@calc.example.com", "cad_designer")
    qa, _ = harness.invite_and_join(owner, s["org"], "qa@calc.example.com", "qa_checker")
    viewer, _ = harness.invite_and_join(owner, s["org"], "v@calc.example.com", "client_viewer")
    assert cad.post(f"{s['rbase']}/calculations/pv-strings").status_code == 403
    assert cad.get(f"{s['rbase']}/calculations").status_code == 200
    assert add_string(cad, s).status_code == 403
    run = qa.post(f"{s['rbase']}/calculations/pv-strings")
    assert run.status_code == 201
    assert viewer.get(f"{s['rbase']}/calculations").status_code == 403

    other, _ = harness.signup("owner@calc-other.example.com", "Other Org")
    assert other.get(f"{s['rbase']}/calculations").status_code == 404
    assert other.get(f"{s['rbase']}/calculations/{run.json()['id']}").status_code == 404
    assert other.post(f"{s['rbase']}/calculations/pv-strings").status_code == 404
    assert other.post(f"{s['rbase']}/calculations/{run.json()['id']}/reproduce").status_code == 404
