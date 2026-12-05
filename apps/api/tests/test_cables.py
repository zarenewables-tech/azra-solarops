"""Cable tables (organisation reference data) and cable runs with stored calculation runs.

# SYNTHETIC TEST FIXTURE — not design data. Every table value, factor, limit and k value below
# is an invented round number (the same style as tests/unit/test_cables.py). None comes from a
# standard or a manufacturer, and none is engineering guidance.
"""

from __future__ import annotations

import json
from decimal import Decimal
from typing import Any

import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.exc import DBAPIError

from azra_api.core.config import Settings

from .conftest import Api, ApiHarness
from .synthetic_files import PDF_BYTES

# SYNTHETIC TEST FIXTURE — not design data
TABLE = {
    "name": "Synthetic copper table",
    "country_code": "IN",
    "source_reference": "SYNTHETIC TEST FIXTURE — no real source",
    "conductor_material": "copper",
    "insulation": "synthetic",
    "conductor_temp_rating_c": "90",
    "installation_method": "synthetic method",
}
# SYNTHETIC TEST FIXTURE — not design data
ROWS = [
    {"size_label": "4 mm²", "area_mm2": "4", "base_ampacity_a": "30", "resistance_ohm_per_km": "5"},
    {"size_label": "25 mm²", "area_mm2": "25", "base_ampacity_a": "100",
     "resistance_ohm_per_km": "0.5"},
]  # fmt: skip


def setup(harness: ApiHarness, email: str = "owner@cables.example.com") -> dict[str, Any]:
    owner, me = harness.signup(email, "Cable Org")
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
    base = f"/api/v1/organizations/{org}/projects/{project['id']}/design-revisions"
    r0 = owner.post(base, json={"revision_reason": "Initial", "change_source": "initial"}).json()
    return {
        "owner": owner,
        "org": org,
        "tables": f"/api/v1/organizations/{org}/equipment/cable-tables",
        "base": base,
        "rbase": f"{base}/{r0['id']}",
    }


def make_table(api: Api, s: dict[str, Any], *, verify: bool = True, **overrides: Any) -> Any:
    r = api.post(s["tables"], json={**TABLE, **overrides})
    assert r.status_code == 201, r.text
    tid = r.json()["id"]
    for row in ROWS:
        assert api.post(f"{s['tables']}/{tid}/rows", json=row).status_code == 201
    if verify:
        assert api.upload(f"{s['tables']}/{tid}/source", "src.pdf", PDF_BYTES).status_code == 200
        v = api.post(f"{s['tables']}/{tid}/verification", json={"decision": "verified"})
        assert v.status_code == 200, v.text
    return api.get(f"{s['tables']}/{tid}").json()


def run_body(table: dict[str, Any], size: str = "4 mm²", **overrides: Any) -> dict[str, Any]:
    row = next(r for r in table["rows"] if r["size_label"] == size)
    return {
        "tag": "C1",
        "circuit_kind": "dc_string",
        "phase": "dc",
        "from_label": "String S1",
        "to_label": "Inverter",
        "one_way_length_m": "50",
        "design_current_a": "10",
        "design_current_basis": "SYNTHETIC",
        "nominal_voltage_v": "500",
        "cable_table_id": table["id"],
        "cable_table_row_id": row["id"],
        "voltage_drop_limit_pct": "2",
        "voltage_drop_limit_source": "SYNTHETIC design basis",
        **overrides,
    }


def checks(run: dict[str, Any]) -> dict[str, str]:
    return {c["key"]: c["status"] for c in run["output"]["checks"]}


def test_table_rows_conversion_and_verification_lock(harness: ApiHarness) -> None:
    s = setup(harness)
    api: Api = s["owner"]
    table = make_table(api, s, verify=False)
    tid = table["id"]
    assert [r["size_label"] for r in table["rows"]] == ["4 mm²", "25 mm²"]
    assert any("Not verified" in w for w in table["warnings"])
    assert table["editable"] is True

    awg = api.post(f"{s['tables']}/{tid}/rows", json={"size_label": "10 AWG", "awg": "10"})
    assert awg.status_code == 201, awg.text
    areas = {r["size_label"]: Decimal(r["area_mm2"]) for r in awg.json()["rows"]}
    assert areas["10 AWG"] == Decimal("5.2612")  # ASTM B258 geometric, rounded to 4 places
    kc = api.post(f"{s['tables']}/{tid}/rows", json={"size_label": "250 kcmil", "kcmil": "250"})
    assert {r["size_label"]: r["area_mm2"] for r in kc.json()["rows"]}["250 kcmil"] == "126.6769"
    both = api.post(
        f"{s['tables']}/{tid}/rows", json={"size_label": "x", "area_mm2": "1", "awg": "10"}
    )
    assert both.status_code == 422
    assert api.post(f"{s['tables']}/{tid}/rows", json=ROWS[0]).status_code == 409

    # Verification needs the source document.
    no_source = api.post(f"{s['tables']}/{tid}/verification", json={"decision": "verified"})
    assert no_source.status_code == 409
    assert api.upload(f"{s['tables']}/{tid}/source", "src.pdf", PDF_BYTES).status_code == 200
    ok = api.post(
        f"{s['tables']}/{tid}/verification", json={"decision": "verified", "note": "checked"}
    )
    assert ok.status_code == 200
    assert ok.json()["editable"] is False
    assert ok.json()["verified_by"]["full_name"]

    # Locked: no edits, rows or new source; archiving is still allowed.
    assert (
        api.post(f"{s['tables']}/{tid}/rows", json={**ROWS[0], "size_label": "6"}).status_code
        == 409
    )
    assert api.patch(f"{s['tables']}/{tid}", json={"insulation": "other"}).status_code == 409
    row_id = ok.json()["rows"][0]["id"]
    assert api.delete(f"{s['tables']}/{tid}/rows/{row_id}").status_code == 409
    assert api.upload(f"{s['tables']}/{tid}/source", "s.pdf", PDF_BYTES).status_code == 409
    archived = api.patch(f"{s['tables']}/{tid}", json={"archived": True})
    assert archived.status_code == 200
    assert archived.json()["archived"] is True
    assert api.get(s["tables"]).json() == []
    assert len(api.get(f"{s['tables']}?include_archived=true").json()) == 1

    # A correction starts as an unverified copy with the same rows and no source document.
    copy = api.post(f"{s['tables']}/{tid}/copy", json={"name": "Synthetic copper table v2"})
    assert copy.status_code == 201, copy.text
    assert copy.json()["verification_status"] == "unverified"
    assert copy.json()["source_file_id"] is None
    assert copy.json()["copied_from_id"] == tid
    assert len(copy.json()["rows"]) == 4
    dup = api.post(f"{s['tables']}/{tid}/copy", json={"name": "Synthetic copper table v2"})
    assert dup.status_code == 409


def test_rejected_table_returns_to_unverified_on_edit(harness: ApiHarness) -> None:
    s = setup(harness)
    api: Api = s["owner"]
    tid = make_table(api, s, verify=False)["id"]
    rej = api.post(f"{s['tables']}/{tid}/verification", json={"decision": "rejected"})
    assert rej.json()["verification_status"] == "rejected"
    edited = api.patch(f"{s['tables']}/{tid}", json={"ampacity_basis": "SYNTHETIC basis"})
    assert edited.json()["verification_status"] == "unverified"
    assert edited.json()["verified_by"] is None


def test_verified_table_is_locked_in_the_database(
    harness: ApiHarness, api_settings: Settings
) -> None:
    s = setup(harness)
    table = make_table(s["owner"], s)
    engine = create_engine(api_settings.database_url.get_secret_value())
    try:
        for statement in (
            "UPDATE cable_tables SET insulation = 'x' WHERE id = :t",
            "UPDATE cable_table_rows SET base_ampacity_a = 999 WHERE cable_table_id = :t",
            "DELETE FROM cable_table_rows WHERE cable_table_id = :t",
            "DELETE FROM cable_tables WHERE id = :t",
        ):
            with pytest.raises(DBAPIError, match=r"locked|cannot be deleted"), engine.begin() as c:
                c.execute(text(statement), {"t": table["id"]})
    finally:
        engine.dispose()


def test_cable_run_calculation_is_stored_and_reproducible(harness: ApiHarness) -> None:
    s = setup(harness)
    api: Api = s["owner"]
    table = make_table(api, s)
    rev = api.post(f"{s['rbase']}/cable-runs", json=run_body(table))
    assert rev.status_code == 201, rev.text
    cable = rev.json()["cable_runs"][0]
    assert cable["size_label"] == "4 mm²"
    assert cable["cable_table_status"] == "verified"

    run = api.post(f"{s['rbase']}/calculations/cables")
    assert run.status_code == 201, run.text
    data = run.json()
    assert data["module_key"] == "cables"
    assert data["status"] == "completed"
    assert data["worksheet_label"].startswith("Engineering worksheet")
    by_key = {c["key"]: c for c in data["output"]["checks"]}
    assert by_key["voltage_drop_limit"]["status"] == "PASS"
    assert by_key["voltage_drop_limit"]["value"] == "1"  # 2 * 50 * 10 * 0.005 / 500
    assert by_key["ampacity"]["status"] == "WARNING"  # derating is engineer-entered
    assert by_key["protective_device_and_terminals"]["status"] == "NOT CHECKED"
    assert data["provenance"]["cable_tables"][0]["verification_status"] == "verified"
    assert data["provenance"]["cable_runs"]["C1"]["design_current_basis"] == "SYNTHETIC"

    rep = api.post(f"{s['rbase']}/calculations/{data['id']}/reproduce")
    assert rep.json()["reproduced"] is True
    assert rep.json()["calculation_version_now"] == "1.1.0"

    # The PV string run list and the cable run list are tracked separately for staleness.
    api.put(
        f"{s['rbase']}/cable-runs/{cable['id']}",
        json=run_body(table, voltage_drop_limit_pct="0.5"),
    )
    runs = api.get(f"{s['rbase']}/calculations").json()
    assert runs[0]["inputs_changed_since"] is True
    again = api.post(f"{s['rbase']}/calculations/cables").json()
    assert checks(again)["voltage_drop_limit"] == "FAIL"


def test_unverified_table_and_missing_table(harness: ApiHarness) -> None:
    s = setup(harness)
    api: Api = s["owner"]
    table = make_table(api, s, verify=False)
    api.post(f"{s['rbase']}/cable-runs", json=run_body(table))
    api.post(
        f"{s['rbase']}/cable-runs",
        json={"tag": "C2", "circuit_kind": "ac_feeder", "phase": "three_phase"},
    )
    data = api.post(f"{s['rbase']}/calculations/cables").json()
    by_scope = {(c["scope"], c["key"]): c for c in data["output"]["checks"]}
    assert by_scope[("cable:C1", "voltage_drop_limit")]["status"] == "WARNING"
    c2 = by_scope[("cable:C2", "ampacity")]
    assert c2["status"] == "NOT CHECKED"
    assert "ampacity data unavailable — engineer selection required" in c2["explanation"]
    assert any("not verified" in w for w in data["warnings"])


def test_cable_run_validation_country_and_revision_lock(harness: ApiHarness) -> None:
    s = setup(harness)
    api: Api = s["owner"]
    table = make_table(api, s)
    url = f"{s['rbase']}/cable-runs"
    assert api.post(url, json=run_body(table, voltage_drop_limit_source="")).status_code == 422
    assert api.post(url, json=run_body(table, power_factor="0.9")).status_code == 422
    assert api.post(url, json=run_body(table, k_value="100")).status_code == 422
    no_table = run_body(table)
    no_table["cable_table_id"] = None
    assert api.post(url, json=no_table).status_code == 422

    us = make_table(api, s, name="Synthetic US table", country_code="US")
    mismatch = api.post(url, json=run_body(us))
    assert mismatch.status_code == 422
    assert "kept separate" in mismatch.json()["detail"]
    wrong_row = run_body(table)
    wrong_row["cable_table_row_id"] = us["rows"][0]["id"]
    assert api.post(url, json=wrong_row).status_code == 422

    rev = api.post(url, json=run_body(table)).json()
    cable_id = rev["cable_runs"][0]["id"]
    # Tags are unique per revision (results and provenance are keyed by tag).
    assert api.post(url, json=run_body(table)).status_code == 409
    other = api.post(url, json=run_body(table, tag="C2")).json()
    c2 = next(c for c in other["cable_runs"] if c["tag"] == "C2")["id"]
    assert api.put(f"{url}/{c2}", json=run_body(table)).status_code == 409
    assert (
        api.put(f"{url}/{cable_id}", json=run_body(table, one_way_length_m="60")).status_code == 200
    )
    assert api.delete(f"{url}/{c2}").status_code == 204
    # A size used by a run cannot be removed from an (unverified) table.
    copy = api.post(f"{s['tables']}/{table['id']}/copy", json={"name": "Copy"}).json()
    rev2 = api.post(url, json=run_body(copy, tag="C9")).json()
    used_row = next(c for c in rev2["cable_runs"] if c["tag"] == "C9")["cable_table_row_id"]
    assert api.delete(f"{s['tables']}/{copy['id']}/rows/{used_row}").status_code == 409

    r1 = api.post(s["base"], json={"revision_reason": "Change", "change_source": "client"}).json()
    assert sorted(c["tag"] for c in r1["cable_runs"]) == ["C1", "C9"]
    assert {c["id"] for c in r1["cable_runs"]}.isdisjoint({cable_id})
    assert api.post(url, json=run_body(table, tag="C3")).status_code == 409
    assert api.put(f"{url}/{cable_id}", json=run_body(table)).status_code == 409
    assert api.delete(f"{url}/{cable_id}").status_code == 409
    r1url = f"{s['base']}/{r1['id']}/cable-runs"
    c1 = next(c for c in r1["cable_runs"] if c["tag"] == "C1")
    assert api.delete(f"{r1url}/{c1['id']}").status_code == 204


def test_cable_permissions_and_isolation(harness: ApiHarness) -> None:
    s = setup(harness)
    owner: Api = s["owner"]
    cad, _ = harness.invite_and_join(owner, s["org"], "cad@cables.example.com", "cad_designer")
    viewer, _ = harness.invite_and_join(owner, s["org"], "v@cables.example.com", "client_viewer")
    # CAD designers may type in tables but not verify them or edit designs.
    t = cad.post(s["tables"], json=TABLE)
    assert t.status_code == 201
    tid = t.json()["id"]
    assert (
        cad.post(f"{s['tables']}/{tid}/verification", json={"decision": "verified"}).status_code
        == 403
    )
    table = make_table(owner, s, name="Owner table")
    assert cad.post(f"{s['rbase']}/cable-runs", json=run_body(table)).status_code == 403
    assert cad.post(f"{s['rbase']}/calculations/cables").status_code == 403
    assert viewer.get(s["tables"]).status_code == 403

    other, me = harness.signup("owner@cables-other.example.com", "Other Org")
    assert other.get(f"{s['tables']}/{tid}").status_code == 404
    assert other.post(f"{s['rbase']}/cable-runs", json=run_body(table)).status_code == 404
    # Another organisation's table cannot be referenced from your own design.
    other_org = me["memberships"][0]["organization"]["id"]
    project = other.post(
        f"/api/v1/organizations/{other_org}/projects",
        json={"name": "P", "project_type": "rooftop_pv", "country_code": "IN",
              "currency": "INR", "unit_system": "metric"},
    ).json()  # fmt: skip
    base = f"/api/v1/organizations/{other_org}/projects/{project['id']}/design-revisions"
    r0 = other.post(base, json={"revision_reason": "x", "change_source": "initial"}).json()
    stolen = other.post(f"{base}/{r0['id']}/cable-runs", json=run_body(table))
    assert stolen.status_code == 422


def _import_file(*names: str, rows: list[dict[str, Any]] | None = None) -> bytes:

    return json.dumps(
        {
            "format": "azra-cable-tables/1",
            "tables": [{**TABLE, "name": n, "rows": ROWS if rows is None else rows} for n in names],
        }
    ).encode()


def test_import_tables_from_file(harness: ApiHarness) -> None:
    s = setup(harness)
    api: Api = s["owner"]
    url = f"{s['tables']}/import"
    r = api.upload_files(
        url,
        {
            "tables_file": ("t.json", _import_file("Imp A", "Imp B"), "application/json"),
            "source": ("src.pdf", PDF_BYTES, "application/pdf"),
        },
    )
    assert r.status_code == 201, r.text
    created = r.json()["created"]
    assert [t["name"] for t in created] == ["Imp A", "Imp B"]
    assert all(t["verification_status"] == "unverified" for t in created)
    assert all(t["row_count"] == 2 for t in created)
    detail = api.get(f"{s['tables']}/{created[0]['id']}").json()
    assert detail["source_file_id"] == r.json()["source_file_id"]
    # Imported tables can be verified only by a person; the source is already attached.
    v = api.post(f"{s['tables']}/{created[0]['id']}/verification", json={"decision": "verified"})
    assert v.status_code == 200

    # A repeated name rolls the whole import back.
    dup = api.upload_files(
        url, {"tables_file": ("t.json", _import_file("Imp C", "Imp A"), "application/json")}
    )
    assert dup.status_code == 409
    names = [t["name"] for t in api.get(s["tables"]).json()]
    assert "Imp C" not in names
    bad = api.upload_files(
        url,
        {
            "tables_file": (
                "t.json",
                _import_file("Imp D", rows=[{"size_label": "x"}]),
                "application/json",
            )
        },
    )
    assert bad.status_code == 422
    assert "not valid" in bad.json()["detail"]
    junk = api.upload_files(url, {"tables_file": ("t.json", b"not json", "application/json")})
    assert junk.status_code == 422

    cad, _ = harness.invite_and_join(api, s["org"], "cad2@cables.example.com", "cad_designer")
    viewer, _ = harness.invite_and_join(api, s["org"], "v2@cables.example.com", "client_viewer")
    ok = cad.upload_files(url, {"tables_file": ("t.json", _import_file("Cad"), "application/json")})
    assert ok.status_code == 201
    no = viewer.upload_files(
        url, {"tables_file": ("t.json", _import_file("V"), "application/json")}
    )
    assert no.status_code == 403
