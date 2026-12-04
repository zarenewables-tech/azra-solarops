"""Equipment catalogue: manufacturers, models, typed specifications, datasheets, verification
and certifications.

# SYNTHETIC TEST FIXTURE — not design data. Manufacturer names, model numbers and every rating
# below are invented placeholders that only exercise validation and workflow rules.
"""

from __future__ import annotations

from typing import Any

from .conftest import Api, ApiHarness
from .synthetic_files import PDF_BYTES

# SYNTHETIC TEST FIXTURE — not design data
MODULE_SPECS = {
    "pmax_stc_w": "100",
    "voc_v": "20",
    "vmp_v": "16",
    "isc_a": "6",
    "imp_a": "5",
    "temp_coeff_voc_pct_per_c": "-0.3",
    "max_series_fuse_a": "10",
    "max_system_voltage_v": "100",
}


def _org(me: dict[str, Any]) -> str:
    return me["memberships"][0]["organization"]["id"]  # type: ignore[no-any-return]


def make_catalogue(api: Api, org: str, specs: dict[str, Any] | None = None) -> dict[str, Any]:
    base = f"/api/v1/organizations/{org}/equipment"
    r = api.post(f"{base}/manufacturers", json={"name": "Synthetic Solar Co", "country": "IN"})
    assert r.status_code == 201, r.text
    manufacturer = r.json()
    r = api.post(
        f"{base}/models",
        json={
            "manufacturer_id": manufacturer["id"],
            "equipment_type": "module",
            "model_number": "SYN-100",
            "datasheet_revision": "A",
            "specifications": MODULE_SPECS if specs is None else specs,
        },
    )
    assert r.status_code == 201, r.text
    return r.json()  # type: ignore[no-any-return]


def test_create_model_with_typed_specifications(harness: ApiHarness) -> None:
    owner, me = harness.signup("owner@equip.example.com", "Equip Org")
    org = _org(me)
    model = make_catalogue(owner, org)
    assert model["verification_status"] == "unverified"
    assert model["has_datasheet"] is False
    assert model["specifications"]["pmax_stc_w"] == "100"
    assert model["missing_fields"] == []
    assert model["manufacturer"]["name"] == "Synthetic Solar Co"

    base = f"/api/v1/organizations/{org}/equipment"
    # Duplicate manufacturer and duplicate model + revision are refused.
    assert (
        owner.post(f"{base}/manufacturers", json={"name": "Synthetic Solar Co"}).status_code == 409
    )
    dup = owner.post(
        f"{base}/models",
        json={
            "manufacturer_id": model["manufacturer"]["id"],
            "equipment_type": "module",
            "model_number": "SYN-100",
            "datasheet_revision": "A",
        },
    )
    assert dup.status_code == 409

    listing = owner.get(f"{base}/models?equipment_type=module").json()
    assert [m["model_number"] for m in listing] == ["SYN-100"]
    assert owner.get(f"{base}/models?equipment_type=inverter").json() == []
    assert owner.get(f"{base}/models?q=synthetic").json()[0]["id"] == model["id"]


def test_specification_validation(harness: ApiHarness) -> None:
    owner, me = harness.signup("owner@specs.example.com", "Specs Org")
    org = _org(me)
    model = make_catalogue(owner, org, specs={})
    assert "voc_v" in model["missing_fields"]
    url = f"/api/v1/organizations/{org}/equipment/models/{model['id']}"
    for bad in (
        {"voc_v": "-1"},
        {"made_up_rating": "1"},
        {"vmp_v": "30", "voc_v": "20"},
        {"temp_coeff_voc_pct_per_c": "-50"},
    ):
        r = owner.patch(url, json={"specifications": bad})
        assert r.status_code == 422, bad

    inverter = owner.post(
        f"/api/v1/organizations/{org}/equipment/models",
        json={
            "manufacturer_id": model["manufacturer"]["id"],
            "equipment_type": "inverter",
            "model_number": "SYN-INV",
            "specifications": {"mppt_voltage_min_v": "500", "mppt_voltage_max_v": "100"},
        },
    )
    assert inverter.status_code == 422

    cable = owner.post(
        f"/api/v1/organizations/{org}/equipment/models",
        json={
            "manufacturer_id": model["manufacturer"]["id"],
            "equipment_type": "cable",
            "model_number": "SYN-CABLE",
            "specifications": {"parameters": [{"name": "Conductor", "value": "Cu", "unit": ""}]},
        },
    )
    assert cable.status_code == 201, cable.text
    assert cable.json()["missing_fields"] == []


def test_verification_needs_datasheet_and_resets_on_change(harness: ApiHarness) -> None:
    owner, me = harness.signup("owner@verify.example.com", "Verify Org")
    org = _org(me)
    model = make_catalogue(owner, org)
    url = f"/api/v1/organizations/{org}/equipment/models/{model['id']}"

    r = owner.post(f"{url}/verification", json={"decision": "verified"})
    assert r.status_code == 409
    assert "datasheet" in r.json()["detail"]

    r = owner.upload(f"{url}/datasheet", "ds.pdf", PDF_BYTES, {"datasheet_revision": "B"})
    assert r.status_code == 200, r.text
    assert r.json()["has_datasheet"] is True
    assert r.json()["datasheet_revision"] == "B"
    assert r.json()["datasheet_filename"] == "ds.pdf"

    r = owner.post(f"{url}/verification", json={"decision": "verified", "note": "Checked"})
    assert r.status_code == 200
    body = r.json()
    assert body["verification_status"] == "verified"
    assert body["verified_by"]["full_name"] == "Owner of Verify Org"

    # Notes do not affect verification; ratings do.
    assert owner.patch(url, json={"notes": "x"}).json()["verification_status"] == "verified"
    r = owner.patch(url, json={"specifications": {**MODULE_SPECS, "pmax_stc_w": "101"}})
    assert r.json()["verification_status"] == "unverified"
    assert r.json()["verified_by"] is None

    # The datasheet is downloadable through the catalogue file endpoint.
    file_id = r.json()["datasheet_file_id"]
    d = owner.get(f"/api/v1/organizations/{org}/equipment/files/{file_id}/download")
    assert d.status_code == 200
    assert d.content == PDF_BYTES


def test_verify_permission(harness: ApiHarness) -> None:
    owner, me = harness.signup("owner@verperm.example.com", "VerPerm Org")
    org = _org(me)
    model = make_catalogue(owner, org)
    url = f"/api/v1/organizations/{org}/equipment/models/{model['id']}"
    owner.upload(f"{url}/datasheet", "ds.pdf", PDF_BYTES)
    cad, _ = harness.invite_and_join(owner, org, "cad@verperm.example.com", "cad_designer")
    qa, _ = harness.invite_and_join(owner, org, "qa@verperm.example.com", "qa_checker")
    sales, _ = harness.invite_and_join(owner, org, "sales@verperm.example.com", "sales_estimator")
    viewer, _ = harness.invite_and_join(owner, org, "v@verperm.example.com", "client_viewer")

    assert cad.patch(url, json={"notes": "cad can edit"}).status_code == 200
    assert cad.post(f"{url}/verification", json={"decision": "verified"}).status_code == 403
    assert qa.patch(url, json={"notes": "qa cannot edit"}).status_code == 403
    assert qa.post(f"{url}/verification", json={"decision": "verified"}).status_code == 200
    assert sales.get(url).status_code == 200
    assert sales.patch(url, json={"notes": "x"}).status_code == 403
    assert viewer.get(url).status_code == 403


def test_certifications(harness: ApiHarness) -> None:
    owner, me = harness.signup("owner@cert.example.com", "Cert Org")
    org = _org(me)
    model = make_catalogue(owner, org)
    url = f"/api/v1/organizations/{org}/equipment/models/{model['id']}"
    r = owner.post(
        f"{url}/certifications",
        json={
            "scheme_or_standard": "Synthetic scheme",
            "certificate_number": "SYN-0001",
            "valid_from": "2020-01-01",
            "valid_to": "2021-01-01",
        },
    )
    assert r.status_code == 201, r.text
    cert = r.json()["certifications"][0]
    assert cert["status"] == "unverified"
    assert cert["expired"] is True  # the end date is in the past

    review = f"{url}/certifications/{cert['id']}/review"
    assert owner.post(review, json={"decision": "verified"}).status_code == 409
    r = owner.upload(f"{url}/certifications/{cert['id']}/evidence", "cert.pdf", PDF_BYTES)
    assert r.status_code == 200, r.text
    assert r.json()["certifications"][0]["evidence_filename"] == "cert.pdf"
    r = owner.post(review, json={"decision": "verified"})
    assert r.json()["certifications"][0]["status"] == "verified"

    bad = owner.post(
        f"{url}/certifications",
        json={"scheme_or_standard": "X", "valid_from": "2022-01-01", "valid_to": "2021-01-01"},
    )
    assert bad.status_code == 422


def test_archived_models_are_hidden_by_default(harness: ApiHarness) -> None:
    owner, me = harness.signup("owner@arch.example.com", "Arch Org")
    org = _org(me)
    model = make_catalogue(owner, org)
    base = f"/api/v1/organizations/{org}/equipment/models"
    assert owner.patch(f"{base}/{model['id']}", json={"archived": True}).json()["archived"] is True
    assert owner.get(base).json() == []
    assert len(owner.get(f"{base}?include_archived=true").json()) == 1
