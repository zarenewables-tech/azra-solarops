"""Projects, wizard steps, authority profile, deliverables, intake gate and statuses.

# SYNTHETIC TEST FIXTURE — not design data. Names, voltages and capacities below are invented
# placeholders that only exercise storage, validation and workflow rules.
"""

from __future__ import annotations

import csv
import io
from typing import Any

from .conftest import Api, ApiHarness
from .synthetic_files import PDF_BYTES

UNVERIFIED = "Engineering worksheet — jurisdiction compliance not verified"


def _org(me: dict[str, Any]) -> str:
    return me["memberships"][0]["organization"]["id"]  # type: ignore[no-any-return]


def _new_project(api: Api, org: str, **overrides: Any) -> dict[str, Any]:
    body: dict[str, Any] = {
        "name": "Synthetic Rooftop",
        "project_type": "rooftop_pv",
        "country_code": "IN",
        "currency": "INR",
        "unit_system": "metric",
    }
    body.update(overrides)
    r = api.post(f"/api/v1/organizations/{org}/projects", json=body)
    assert r.status_code == 201, r.text
    return r.json()  # type: ignore[no-any-return]


def _complete_intake(api: Api, org: str, project: dict[str, Any]) -> None:
    """Fill every required intake item for an India rooftop project."""
    base = f"/api/v1/organizations/{org}/projects/{project['id']}"
    client = api.post(
        f"/api/v1/organizations/{org}/clients", json={"company_name": "Synthetic Client"}
    ).json()
    r = api.patch(
        base,
        json={
            "client_id": client["id"],
            "address": "Synthetic street",
            "state_region": "Synthetic state",
            "utility_or_discom": "Synthetic DISCOM",
            "grid_connection": "grid_connected",
            "service_voltage_v": "1",
            "service_phase": "three_phase",
            "target_dc_capacity_kw": "1",
        },
    )
    assert r.status_code == 200, r.text
    r = api.put(f"{base}/deliverables", json={"deliverables": [{"deliverable_type": "sld"}]})
    assert r.status_code == 200, r.text
    r = api.upload(f"{base}/files", "roof.pdf", PDF_BYTES, {"category": "roof_plan"})
    assert r.status_code == 201, r.text
    r = api.post(f"{base}/authority/acknowledge-unverified", json={"confirm": True})
    assert r.status_code == 200, r.text


def test_create_india_project_draft(harness: ApiHarness) -> None:
    owner, me = harness.signup("owner@in.example.com", "India Org", country="IN")
    org = _org(me)
    p = _new_project(owner, org)
    assert p["project_number"] == "PRJ-0001"
    assert p["status"] == "intake"
    assert p["wizard_step"] == 1
    assert p["timezone"] == "Asia/Kolkata"  # organisation default
    assert p["country_code"] == "IN"
    assert p["authority"]["india"]["electrical_inspector_status"] == "not_determined"
    assert p["authority"]["us"] is None
    # No verified jurisdiction profile exists: the worksheet label is mandatory.
    assert p["jurisdiction"]["verified_status"] == "unverified"
    assert p["jurisdiction"]["label"] == UNVERIFIED
    assert "DISCOM" in p["jurisdiction"]["message"]
    assert not p["jurisdiction"]["acknowledged"]
    assert not p["intake"]["ready_for_engineering"]
    assert p["created_by"]["full_name"] == "Owner of India Org"

    assert _new_project(owner, org)["project_number"] == "PRJ-0002"
    assert _new_project(owner, org, project_number="AZ/2026-17")["project_number"] == "AZ/2026-17"
    r = owner.post(
        f"/api/v1/organizations/{org}/projects",
        json={**_payload_us(), "project_number": "az/2026-17"},
    )
    assert r.status_code == 409
    assert _new_project(owner, org)["project_number"] == "PRJ-0003"


def _payload_us() -> dict[str, Any]:
    return {
        "name": "Synthetic US Rooftop",
        "project_type": "rooftop_pv",
        "country_code": "US",
        "currency": "USD",
        "unit_system": "imperial",
        "timezone": "America/Chicago",
    }


def test_us_project_has_separate_authority_fields(harness: ApiHarness) -> None:
    owner, me = harness.signup("owner@us.example.com", "US Org", country="US")
    org = _org(me)
    r = owner.post(f"/api/v1/organizations/{org}/projects", json=_payload_us())
    assert r.status_code == 201
    p = r.json()
    base = f"/api/v1/organizations/{org}/projects/{p['id']}"
    assert p["authority"]["us"]["pe_stamp_status"] == "not_determined"
    assert p["authority"]["india"] is None
    assert "NEC" in p["jurisdiction"]["message"]
    assert {i["key"] for i in p["intake"]["items"] if i["level"] == "required"} >= {"ahj"}

    # India details are refused on a US project, and unknown fields are refused outright.
    assert owner.put(f"{base}/authority", json={"india": {"serc": "x"}}).status_code == 422
    assert owner.put(f"{base}/authority", json={"us": {"discom": "x"}}).status_code == 422
    r = owner.put(
        f"{base}/authority",
        json={
            "us": {
                "county": "Synthetic County",
                "adopted_nec_edition": "entered-by-team",
                "adopted_code_source": "Synthetic AHJ web page",
                "pe_stamp_status": "required",
            }
        },
    )
    assert r.status_code == 200, r.text
    us = r.json()["authority"]["us"]
    assert us["adopted_nec_edition"] == "entered-by-team"
    # Entering an edition never verifies the jurisdiction.
    assert r.json()["jurisdiction"]["verified_status"] == "unverified"


def test_scheme_flag_is_india_only(harness: ApiHarness) -> None:
    owner, me = harness.signup("owner@scheme.example.com", "Scheme Org")
    org = _org(me)
    r = owner.post(
        f"/api/v1/organizations/{org}/projects",
        json={**_payload_us(), "pm_surya_ghar_scheme": True},
    )
    assert r.status_code == 422
    us = owner.post(f"/api/v1/organizations/{org}/projects", json=_payload_us()).json()
    r = owner.patch(
        f"/api/v1/organizations/{org}/projects/{us['id']}", json={"pm_surya_ghar_scheme": True}
    )
    assert r.status_code == 422
    india = _new_project(owner, org, pm_surya_ghar_scheme=True)
    assert india["pm_surya_ghar_scheme"] is True
    # Never on by default.
    assert _new_project(owner, org)["pm_surya_ghar_scheme"] is False


def test_country_cannot_change_after_creation(harness: ApiHarness) -> None:
    owner, me = harness.signup("owner@country.example.com", "Country Org")
    org = _org(me)
    p = _new_project(owner, org)
    r = owner.patch(f"/api/v1/organizations/{org}/projects/{p['id']}", json={"country_code": "US"})
    assert r.status_code == 422


def test_update_stores_units_and_validates(harness: ApiHarness) -> None:
    owner, me = harness.signup("owner@units.example.com", "Units Org")
    org = _org(me)
    p = _new_project(owner, org)
    base = f"/api/v1/organizations/{org}/projects/{p['id']}"
    r = owner.patch(
        base,
        json={
            "target_dc_capacity_kw": "12.5",
            "target_ac_capacity_kw": "10",
            "service_voltage_v": "415",
            "frequency_hz": "50",
            "latitude": "28.6",
            "longitude": "77.2",
            "wizard_step": 3,
            "equipment_intake": {
                "module": {
                    "manufacturer": "Synthetic Co",
                    "model": "SYN-1",
                    "source": "manual_entry",
                }
            },
        },
    )
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["target_dc_capacity_kw"] == "12.5"
    assert body["target_ac_capacity_kw"] == "10"
    assert body["wizard_step"] == 3
    assert body["equipment_intake"]["module"]["model"] == "SYN-1"

    for bad in (
        {"latitude": "91"},
        {"target_dc_capacity_kw": "-1"},
        {"service_voltage_v": "0"},
        {"wizard_step": 7},
        {"name": None},
        {"currency": "rupees"},
        {"timezone": "Mars/Base"},
        {"equipment_intake": {"module": {"source": "guess"}}},
    ):
        assert owner.patch(base, json=bad).status_code == 422, bad

    # Clearing an optional value is allowed.
    r = owner.patch(base, json={"target_ac_capacity_kw": None})
    assert r.json()["target_ac_capacity_kw"] is None


def test_client_and_manager_must_belong_to_org(harness: ApiHarness) -> None:
    owner, me = harness.signup("owner@refs.example.com", "Refs Org")
    other, other_me = harness.signup("owner@other.example.com", "Other Org")
    org = _org(me)
    other_client = other.post(
        f"/api/v1/organizations/{_org(other_me)}/clients", json={"company_name": "Theirs"}
    ).json()
    _viewer, viewer_me = harness.invite_and_join(
        owner, org, "viewer@refs.example.com", "client_viewer"
    )
    _pm, pm_me = harness.invite_and_join(owner, org, "pm@refs.example.com", "project_manager")

    r = owner.post(
        f"/api/v1/organizations/{org}/projects",
        json={**_payload_us(), "client_id": other_client["id"]},
    )
    assert r.status_code == 422
    r = owner.post(
        f"/api/v1/organizations/{org}/projects",
        json={**_payload_us(), "project_manager_id": other_me["user"]["id"]},
    )
    assert r.status_code == 422
    r = owner.post(
        f"/api/v1/organizations/{org}/projects",
        json={**_payload_us(), "project_manager_id": viewer_me["user"]["id"]},
    )
    assert r.status_code == 422
    r = owner.post(
        f"/api/v1/organizations/{org}/projects",
        json={**_payload_us(), "project_manager_id": pm_me["user"]["id"]},
    )
    assert r.status_code == 201
    assert r.json()["project_manager"]["id"] == pm_me["user"]["id"]


def test_acknowledgement_is_cleared_when_authority_data_changes(harness: ApiHarness) -> None:
    owner, me = harness.signup("owner@ack.example.com", "Ack Org")
    org = _org(me)
    p = _new_project(owner, org)
    base = f"/api/v1/organizations/{org}/projects/{p['id']}"
    assert (
        owner.post(f"{base}/authority/acknowledge-unverified", json={"confirm": False}).status_code
        == 422
    )
    r = owner.post(f"{base}/authority/acknowledge-unverified", json={"confirm": True})
    j = r.json()["jurisdiction"]
    assert j["acknowledged"] is True
    assert j["acknowledged_by"]["full_name"] == "Owner of Ack Org"
    # The label stays: acknowledging does not verify anything.
    assert j["label"] == UNVERIFIED

    r = owner.put(f"{base}/authority", json={"india": {"metering_arrangement": "net_metering"}})
    assert r.status_code == 200
    assert r.json()["jurisdiction"]["acknowledged"] is False
    summaries = [e["summary"] for e in owner.get(f"{base}/activity").json()]
    assert any("re-review" in s for s in summaries)

    # Same data again is a no-op and keeps a fresh acknowledgement.
    owner.post(f"{base}/authority/acknowledge-unverified", json={"confirm": True})
    r = owner.put(f"{base}/authority", json={"india": {"metering_arrangement": "net_metering"}})
    assert r.json()["jurisdiction"]["acknowledged"] is True

    assert owner.put(f"{base}/authority", json={"us": {"county": "x"}}).status_code == 422


def test_acknowledgement_requires_engineering_role(harness: ApiHarness) -> None:
    owner, me = harness.signup("owner@ackrole.example.com", "Ack Role Org")
    org = _org(me)
    p = _new_project(owner, org)
    url = f"/api/v1/organizations/{org}/projects/{p['id']}/authority/acknowledge-unverified"
    sales, _ = harness.invite_and_join(owner, org, "sales@ackrole.example.com", "sales_estimator")
    cad, _ = harness.invite_and_join(owner, org, "cad@ackrole.example.com", "cad_designer")
    eng, _ = harness.invite_and_join(owner, org, "eng@ackrole.example.com", "design_engineer")
    assert sales.post(url, json={"confirm": True}).status_code == 403
    assert cad.post(url, json={"confirm": True}).status_code == 403
    assert eng.post(url, json={"confirm": True}).status_code == 200


def test_intake_gate_and_signoff_block(harness: ApiHarness) -> None:
    owner, me = harness.signup("owner@gate.example.com", "Gate Org")
    org = _org(me)
    p = _new_project(owner, org)
    base = f"/api/v1/organizations/{org}/projects/{p['id']}"

    r = owner.post(f"{base}/status", json={"status": "ready_for_engineering"})
    assert r.status_code == 409
    assert "Client selected" in r.json()["detail"]["missing"]

    report = owner.post(f"{base}/intake/validate").json()
    assert report["ready_for_engineering"] is False
    assert report["required_missing"] == 9

    _complete_intake(owner, org, p)
    report = owner.post(f"{base}/intake/validate").json()
    assert report["ready_for_engineering"] is True, report

    r = owner.post(f"{base}/status", json={"status": "ready_for_engineering", "note": "Go"})
    assert r.status_code == 200
    assert r.json()["status"] == "ready_for_engineering"
    assert owner.post(f"{base}/status", json={"status": "ready_for_engineering"}).status_code == 409

    # Approval and delivery need an approved / issued design revision (none exists here).
    for blocked in ("approved_for_issue", "delivered"):
        r = owner.post(f"{base}/status", json={"status": blocked})
        assert r.status_code == 409
        assert "approving engineer" in r.json()["detail"]

    for allowed in ("on_hold", "awaiting_client", "cancelled"):
        assert owner.post(f"{base}/status", json={"status": allowed}).status_code == 200

    activity = owner.get(f"{base}/activity").json()
    types = [e["event_type"] for e in activity]
    assert types[0] == "project.status_changed"
    assert types[-1] == "project.created"
    for expected in (
        "project.updated",
        "project.deliverables_updated",
        "file.uploaded",
        "project.jurisdiction_acknowledged",
        "project.intake_checked",
    ):
        assert expected in types
    first_change = next(
        e for e in reversed(activity) if e["event_type"] == "project.status_changed"
    )
    assert first_change["details"] == {
        "from": "intake",
        "to": "ready_for_engineering",
        "note": "Go",
    }


def test_status_change_permissions(harness: ApiHarness) -> None:
    owner, me = harness.signup("owner@statusperm.example.com", "Status Org")
    org = _org(me)
    p = _new_project(owner, org)
    url = f"/api/v1/organizations/{org}/projects/{p['id']}/status"
    eng, _ = harness.invite_and_join(owner, org, "eng@statusperm.example.com", "design_engineer")
    pm, _ = harness.invite_and_join(owner, org, "pm@statusperm.example.com", "project_manager")
    assert eng.post(url, json={"status": "on_hold"}).status_code == 403
    assert pm.post(url, json={"status": "on_hold"}).status_code == 200


def test_project_role_matrix(harness: ApiHarness) -> None:
    owner, me = harness.signup("owner@matrix.example.com", "Matrix Org")
    org = _org(me)
    p = _new_project(owner, org)
    base = f"/api/v1/organizations/{org}/projects"
    qa, _ = harness.invite_and_join(owner, org, "qa@matrix.example.com", "qa_checker")
    eng, _ = harness.invite_and_join(owner, org, "eng@matrix.example.com", "design_engineer")
    client_admin, _ = harness.invite_and_join(owner, org, "ca@matrix.example.com", "client_admin")

    assert qa.get(base).status_code == 200
    assert qa.get(f"{base}/{p['id']}").status_code == 200
    assert qa.patch(f"{base}/{p['id']}", json={"notes": "x"}).status_code == 403
    assert qa.post(base, json=_payload_us()).status_code == 403
    assert eng.patch(f"{base}/{p['id']}", json={"notes": "x"}).status_code == 200
    assert eng.post(base, json=_payload_us()).status_code == 403
    assert client_admin.get(base).status_code == 403
    assert client_admin.get(f"{base}/{p['id']}").status_code == 403


def test_deliverables_replace(harness: ApiHarness) -> None:
    owner, me = harness.signup("owner@deliv.example.com", "Deliv Org")
    org = _org(me)
    p = _new_project(owner, org)
    url = f"/api/v1/organizations/{org}/projects/{p['id']}/deliverables"
    r = owner.put(
        url,
        json={
            "deliverables": [
                {"deliverable_type": "sld", "format": "dwg", "due_date": "2027-01-15"},
                {"deliverable_type": "other", "description": "Synthetic extra", "required": False},
            ]
        },
    )
    assert r.status_code == 200
    items = r.json()["deliverables"]
    assert [d["deliverable_type"] for d in items] == ["sld", "other"]
    assert items[0]["status"] == "planned"
    assert items[0]["review_level"] == "independent_check"
    r = owner.put(url, json={"deliverables": [{"deliverable_type": "boq"}]})
    assert [d["deliverable_type"] for d in r.json()["deliverables"]] == ["boq"]
    assert owner.put(url, json={"deliverables": [{"deliverable_type": "magic"}]}).status_code == 422


def test_list_filters_sort_and_export(harness: ApiHarness) -> None:
    owner, me = harness.signup("owner@list.example.com", "List Org")
    org = _org(me)
    client = owner.post(
        f"/api/v1/organizations/{org}/clients", json={"company_name": "Acme Synthetic"}
    ).json()
    a = _new_project(owner, org, name="Alpha", client_id=client["id"])
    _new_project(owner, org, name="=HYPERLINK(evil)")
    owner.post(f"/api/v1/organizations/{org}/projects", json={**_payload_us(), "name": "Bravo"})
    owner.patch(
        f"/api/v1/organizations/{org}/projects/{a['id']}", json={"target_dc_capacity_kw": "5"}
    )

    base = f"/api/v1/organizations/{org}/projects"
    page = owner.get(base).json()
    assert page["total"] == 3
    assert owner.get(f"{base}?country=US").json()["items"][0]["name"] == "Bravo"
    assert owner.get(f"{base}?q=acme").json()["items"][0]["id"] == a["id"]
    assert owner.get(f"{base}?client_id={client['id']}").json()["total"] == 1
    assert owner.get(f"{base}?status=intake&status=lead").json()["total"] == 3
    assert owner.get(f"{base}?status=closed").json()["total"] == 0
    assert owner.get(f"{base}?sort=capacity_desc").json()["items"][0]["name"] == "Alpha"
    names = [i["name"] for i in owner.get(f"{base}?sort=name_asc").json()["items"]]
    assert names == sorted(names)
    paged = owner.get(f"{base}?limit=2&offset=2").json()
    assert len(paged["items"]) == 1
    assert owner.get(f"{base}?limit=0").status_code == 422
    assert owner.get(f"{base}?status=bogus").status_code == 422

    r = owner.get(f"{base}/export.csv?sort=name_asc")
    assert r.status_code == 200
    assert r.headers["content-type"].startswith("text/csv")
    rows = list(csv.reader(io.StringIO(r.text)))
    assert rows[0][0] == "Project number"
    assert len(rows) == 4
    # Formula injection is neutralised.
    assert any(row[1] == "'=HYPERLINK(evil)" for row in rows[1:])
    alpha = next(row for row in rows if row[1] == "Alpha")
    assert alpha[2] == "Acme Synthetic"
    assert alpha[9] == "5"


def test_activity_timeline_is_append_only(harness: ApiHarness, api_settings: Any) -> None:
    import pytest
    from sqlalchemy import create_engine, text
    from sqlalchemy.exc import DBAPIError

    owner, me = harness.signup("owner@append.example.com", "Append Org")
    _new_project(owner, _org(me))
    engine = create_engine(api_settings.database_url.get_secret_value())
    try:
        for statement in (
            "UPDATE project_activity_events SET summary = 'rewritten'",
            "DELETE FROM project_activity_events",
        ):
            with pytest.raises(DBAPIError, match="append-only"), engine.begin() as conn:
                conn.execute(text(statement))
    finally:
        engine.dispose()
