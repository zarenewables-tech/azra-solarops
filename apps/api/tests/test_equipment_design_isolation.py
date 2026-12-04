"""Tenant isolation for the equipment catalogue and design revisions.

Another organisation's catalogue entries, files and revisions must be invisible (404) and must
never be linkable into a project.

# SYNTHETIC TEST FIXTURE — not design data.
"""

from __future__ import annotations

from .conftest import ApiHarness
from .synthetic_files import PDF_BYTES
from .test_equipment import make_catalogue


def test_equipment_and_design_are_tenant_isolated(harness: ApiHarness) -> None:
    a, me_a = harness.signup("owner@iso-a.example.com", "Iso A")
    b, me_b = harness.signup("owner@iso-b.example.com", "Iso B")
    org_a = me_a["memberships"][0]["organization"]["id"]
    org_b = me_b["memberships"][0]["organization"]["id"]

    model_a = make_catalogue(a, org_a)
    eq_a = f"/api/v1/organizations/{org_a}/equipment"
    up = a.upload(f"{eq_a}/models/{model_a['id']}/datasheet", "ds.pdf", PDF_BYTES)
    assert up.status_code == 200, up.text
    file_id = up.json()["datasheet_file_id"]

    # B cannot see A's organisation endpoints at all.
    assert b.get(f"{eq_a}/models").status_code == 404
    assert b.get(f"{eq_a}/models/{model_a['id']}").status_code == 404
    assert b.get(f"{eq_a}/files/{file_id}/download").status_code == 404

    # Using A's ids through B's own organisation path also finds nothing.
    eq_b = f"/api/v1/organizations/{org_b}/equipment"
    assert b.get(f"{eq_b}/models/{model_a['id']}").status_code == 404
    assert b.patch(f"{eq_b}/models/{model_a['id']}", json={"notes": "x"}).status_code == 404
    assert (
        b.post(f"{eq_b}/models/{model_a['id']}/verification", json={"decision": "rejected"})
    ).status_code == 404
    assert b.get(f"{eq_b}/files/{file_id}/download").status_code == 404
    assert b.get(f"{eq_b}/models").json() == []

    # B cannot link A's catalogue model into B's own project.
    project_b = b.post(
        f"/api/v1/organizations/{org_b}/projects",
        json={
            "name": "Synthetic B",
            "project_type": "rooftop_pv",
            "country_code": "US",
            "currency": "USD",
            "unit_system": "imperial",
        },
    ).json()
    base_b = f"/api/v1/organizations/{org_b}/projects/{project_b['id']}/design-revisions"
    r0_b = b.post(base_b, json={"revision_reason": "Initial", "change_source": "initial"}).json()
    linked = b.post(f"{base_b}/{r0_b['id']}/equipment", json={"equipment_model_id": model_a["id"]})
    assert linked.status_code == 422
    assert b.get(f"{base_b}/{r0_b['id']}").json()["equipment"] == []

    # A's design revisions are invisible to B, by either path.
    project_a = a.post(
        f"/api/v1/organizations/{org_a}/projects",
        json={
            "name": "Synthetic A",
            "project_type": "rooftop_pv",
            "country_code": "IN",
            "currency": "INR",
            "unit_system": "metric",
        },
    ).json()
    base_a = f"/api/v1/organizations/{org_a}/projects/{project_a['id']}/design-revisions"
    r0_a = a.post(base_a, json={"revision_reason": "Initial", "change_source": "initial"}).json()
    assert b.get(base_a).status_code == 404
    assert b.get(f"{base_a}/{r0_a['id']}").status_code == 404
    assert b.get(f"{base_b}/{r0_a['id']}").status_code == 404
    put = b.put(f"{base_b}/{r0_a['id']}/pv-configuration", json={"design_notes": "x"})
    assert put.status_code == 404
    assert b.get(f"{base_b}/compare?base={r0_b['id']}&target={r0_a['id']}").status_code == 404
