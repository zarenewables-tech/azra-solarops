"""Jurisdiction profiles: review workflow, project linking and expiry (Sprint 6, part 2).

# SYNTHETIC TEST FIXTURE — not design data. Authorities, utilities, code editions, checklist
# items and links are invented placeholders and are not real jurisdiction requirements.
"""

from __future__ import annotations

from datetime import date
from typing import Any

import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.exc import DBAPIError

from azra_api.core.config import Settings
from azra_api.rules import service as rules_service

from .conftest import Api, ApiHarness
from .test_calculations import add_string, setup
from .test_rules import admins

UNVERIFIED = "Engineering worksheet — jurisdiction compliance not verified"
VERIFIED = "Jurisdiction profile verified — engineer review still required before issue"
ADMIN = "/api/v1/admin/jurisdiction-profiles"

# SYNTHETIC TEST FIXTURE — not design data
COMPLETE_IN: dict[str, Any] = {
    "state_region": "SYNTHETIC State",
    "utility_name": "SYNTHETIC DISCOM",
    "regulator_name": "SYNTHETIC SERC",
    "checklist_items": [{"item": "SYNTHETIC application form", "evidence": "SYN page 1"}],
    "evidence": [
        {"label": "SYNTHETIC DISCOM page", "url": "https://example.com/x", "accessed": "2026-12-01"}
    ],
    "review_due_at": "2027-06-01",
}


def create(api: Api, country: str = "IN", key: str = "syn-discom", **fields: Any) -> Any:
    return api.post(
        ADMIN,
        json={
            "profile_key": key,
            "profile_version": "1",
            "name": f"SYNTHETIC {country} profile",
            "country_code": country,
            "jurisdiction_level": "utility" if country == "IN" else "local",
            **fields,
        },
    )


def verified(a: Api, b: Api, country: str = "IN", key: str = "syn-discom") -> dict[str, Any]:
    fields = dict(COMPLETE_IN)
    if country == "US":
        fields |= {
            "authority_name": "SYNTHETIC AHJ",
            "code_editions": [
                {
                    "code": "NFPA 70",
                    "edition": "0000",
                    "adopted_from": "2026-01-01",
                    "evidence": "SYNTHETIC adoption notice",
                }
            ],
        }
    pid = create(a, country, key, **fields).json()["id"]
    assert a.post(f"{ADMIN}/{pid}/submit").status_code == 200
    r = b.post(f"{ADMIN}/{pid}/verify", json={"note": "SYNTHETIC evidence checked"})
    assert r.status_code == 200, r.text
    profile: dict[str, Any] = r.json()
    return profile


def test_review_workflow(harness: ApiHarness, api_settings: Settings) -> None:
    a, b = admins(harness, api_settings)
    viewer, _ = harness.signup("viewer@org.example.com", "Viewer")
    assert viewer.post(ADMIN, json={}).status_code in (403, 422)
    r = create(a)
    assert r.status_code == 201, r.text
    draft = r.json()
    pid = draft["id"]
    assert "The DISCOM (distribution licensee) is missing." in draft["review_problems"]
    r = a.post(f"{ADMIN}/{pid}/submit")
    assert r.status_code == 422
    assert viewer.get(f"/api/v1/rules/jurisdictions/{pid}").status_code == 404
    r = a.patch(f"{ADMIN}/{pid}", json=COMPLETE_IN)
    assert r.json()["review_problems"] == []
    assert a.post(f"{ADMIN}/{pid}/submit").json()["status"] == "in_review"
    assert a.patch(f"{ADMIN}/{pid}", json={"notes": "x"}).status_code == 409
    assert a.post(f"{ADMIN}/{pid}/verify", json={"note": "self"}).status_code == 403
    r = b.post(f"{ADMIN}/{pid}/verify", json={"note": "SYNTHETIC evidence checked"})
    assert r.status_code == 200, r.text
    v = r.json()
    assert (v["status"], v["current"], v["verified_by"]["full_name"]) == (
        "verified",
        True,
        "Owner of Platform B",
    )
    assert [p["id"] for p in viewer.get("/api/v1/rules/jurisdictions?country=IN").json()] == [pid]
    assert a.patch(f"{ADMIN}/{pid}", json={"notes": "x"}).status_code == 409
    engine = create_engine(api_settings.database_url.get_secret_value())
    with pytest.raises(DBAPIError, match="locked"), engine.begin() as conn:
        conn.execute(text("UPDATE jurisdiction_profiles SET notes = 'x' WHERE id = :i"), {"i": pid})
    engine.dispose()
    r = a.post(f"{ADMIN}/{pid}/new-version", json={"version": "2", "change_summary": "SYN"})
    v2 = r.json()
    assert (r.status_code, v2["status"], v2["review_due_at"]) == (201, "draft", None)
    assert v2["utility_name"] == "SYNTHETIC DISCOM"
    assert a.delete(f"{ADMIN}/{v2['id']}").status_code == 204


def test_us_profile_needs_the_adopted_nec_edition(
    harness: ApiHarness, api_settings: Settings
) -> None:
    a, _ = admins(harness, api_settings)
    r = create(a, "US", "syn-ahj", **COMPLETE_IN, authority_name="SYNTHETIC AHJ")
    assert any("adopted NFPA 70 (NEC) edition" in p for p in r.json()["review_problems"])


def test_project_link_verifies_and_expires(
    harness: ApiHarness, api_settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    s = setup(harness)
    owner: Api = s["owner"]
    a, b = admins(harness, api_settings)
    india = verified(a, b)
    us = verified(a, b, "US", "syn-ahj")
    url = f"/api/v1/organizations/{s['org']}/projects/{s['project']['id']}"
    body = {"profile_id": us["id"], "confirm": True}
    assert owner.put(f"{url}/jurisdiction-profile", json=body).status_code == 409
    r = owner.put(f"{url}/jurisdiction-profile", json={"profile_id": india["id"], "confirm": True})
    assert r.status_code == 200, r.text
    j = r.json()["jurisdiction"]
    assert (j["verified_status"], j["label"]) == ("verified", VERIFIED)
    assert j["profile"]["linked_by"]["full_name"] == "Owner of Calc Org"
    assert r.json()["authority"]["profile_version"] == "1"
    r = owner.post(f"{url}/authority/acknowledge-unverified", json={"confirm": True})
    assert r.status_code == 409

    assert add_string(owner, s).status_code == 201
    run = owner.post(f"{s['rbase']}/calculations/pv-strings").json()
    assert (run["jurisdiction_status"], run["worksheet_label"]) == ("verified", VERIFIED)
    detail = owner.get(f"{s['rbase']}/calculations/{run['id']}").json()
    assert detail["provenance"]["jurisdiction_profile"]["id"] == india["id"]

    # Past the re-review date the project shows the unverified label again.
    monkeypatch.setattr(rules_service, "today", lambda: date(2027, 6, 1))
    j = owner.get(url).json()["jurisdiction"]
    assert (j["verified_status"], j["label"]) == ("expired", UNVERIFIED)
    assert "no longer current" in j["profile"]["problem"]
    run = owner.post(f"{s['rbase']}/calculations/pv-strings").json()
    assert (run["jurisdiction_status"], run["worksheet_label"]) == ("expired", UNVERIFIED)
    monkeypatch.undo()

    # Withdrawn: expired as well; changing authority details unlinks.
    a.post(f"{ADMIN}/{india['id']}/withdraw", json={"note": "SYNTHETIC"})
    assert owner.get(url).json()["jurisdiction"]["verified_status"] == "expired"
    ack = owner.post(f"{url}/authority/acknowledge-unverified", json={"confirm": True})
    assert ack.status_code == 200
    r = owner.put(
        f"{url}/authority",
        json={"india": {"electrical_inspector_status": "not_determined", "serc": "SYN"}},
    )
    assert r.status_code == 200, r.text
    assert r.json()["jurisdiction"]["profile"] is None
    assert r.json()["jurisdiction"]["verified_status"] == "unverified"


def test_link_permissions(harness: ApiHarness, api_settings: Settings) -> None:
    s = setup(harness)
    owner: Api = s["owner"]
    a, b = admins(harness, api_settings)
    india = verified(a, b)
    url = f"/api/v1/organizations/{s['org']}/projects/{s['project']['id']}/jurisdiction-profile"
    body = {"profile_id": india["id"], "confirm": True}
    cad, _ = harness.invite_and_join(owner, s["org"], "cad@calc.example.com", "cad_designer")
    assert cad.put(url, json=body).status_code == 403
    other, _ = harness.signup("other@else.example.com", "Else")
    assert other.put(url, json=body).status_code == 404
    assert owner.put(url, json={"profile_id": india["id"]}).status_code == 422
    assert owner.put(url, json=body).status_code == 200
    r = owner.put(url, json={"profile_id": None, "confirm": True})
    assert r.json()["jurisdiction"]["verified_status"] == "unverified"
