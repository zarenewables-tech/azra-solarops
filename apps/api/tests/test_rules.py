"""Standards register, rule-pack publishing and project rule-pack use (Sprint 6).

# SYNTHETIC TEST FIXTURE — not design data. Sources, clause numbers, design factors and limits
# below are invented placeholders for software tests. They are not taken from any code,
# standard or jurisdiction and must never be used as engineering guidance.
"""

from __future__ import annotations

from typing import Any

import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.exc import DBAPIError

from azra_api.core.config import Settings

from .conftest import Api, ApiHarness
from .test_calculations import add_string, checks_by_key, setup

SOURCE = {
    "region": "IN",
    "publisher": "SYNTHETIC publisher",
    "document_title": "SYNTHETIC document for tests",
    "document_id": "SYN-1",
    "edition": "2000",
    "source_url": "https://example.com/synthetic",
}
# SYNTHETIC TEST FIXTURE — not design data
OP_RULE = {
    "rule_key": "pv.mppt_operating_current_factor",
    "parameters": {"factor": "1.25"},
    "source_clause_reference": "SYNTHETIC clause 0",
    "test_cases": [
        {"name": "8 A", "input": {"current_a": "8"}, "expected": {"design_current_a": "10"}}
    ],
}


def _set_admin(settings: Settings, email: str) -> None:
    engine = create_engine(settings.database_url.get_secret_value())
    with engine.begin() as conn:
        conn.execute(
            text("UPDATE users SET is_platform_admin = true WHERE email_normalized = :e"),
            {"e": email},
        )
    engine.dispose()


def admins(harness: ApiHarness, settings: Settings) -> tuple[Api, Api]:
    a, _ = harness.signup("rules-a@platform.example.com", "Platform A")
    b, _ = harness.signup("rules-b@platform.example.com", "Platform B")
    _set_admin(settings, "rules-a@platform.example.com")
    _set_admin(settings, "rules-b@platform.example.com")
    return a, b


def verified_source(api: Api, **overrides: Any) -> str:
    r = api.post("/api/v1/admin/standards-sources", json={**SOURCE, **overrides})
    assert r.status_code == 201, r.text
    sid: str = r.json()["id"]
    r = api.post(
        f"/api/v1/admin/standards-sources/{sid}/status",
        json={"status": "verified", "note": "SYNTHETIC: edition confirmed"},
    )
    assert r.status_code == 200, r.text
    return sid


def publish(
    a: Api,
    b: Api,
    *,
    country: str = "IN",
    key: str = "syn-pack",
    version: str = "1",
    rules: list[dict[str, Any]] | None = None,
    effective_from: str = "2026-01-01",
) -> dict[str, Any]:
    sid = verified_source(a, document_id=f"SYN-{key}-{version}", region=country)
    r = a.post(
        "/api/v1/admin/rule-packs",
        json={
            "pack_key": key,
            "name": f"SYNTHETIC {country} pack",
            "version": version,
            "country_code": country,
            "jurisdiction_level": "national",
            "effective_from": effective_from,
        },
    )
    assert r.status_code == 201, r.text
    pid = r.json()["id"]
    for rule in rules or [OP_RULE]:
        r = a.post(f"/api/v1/admin/rule-packs/{pid}/rules", json={**rule, "source_id": sid})
        assert r.status_code == 200, r.text
    assert a.post(f"/api/v1/admin/rule-packs/{pid}/submit").status_code == 200
    r = b.post(f"/api/v1/admin/rule-packs/{pid}/approve", json={"note": "SYNTHETIC review"})
    assert r.status_code == 200, r.text
    pack: dict[str, Any] = r.json()
    return pack


def test_only_platform_admins_write_rules(harness: ApiHarness) -> None:
    anon = harness.new_client()
    assert anon.get("/api/v1/rules/packs").status_code == 401
    user, me = harness.signup("plain@org.example.com", "Plain")
    assert me["user"]["is_platform_admin"] is False
    assert user.get("/api/v1/rules/packs").json() == []
    assert user.get("/api/v1/rules/catalogue").status_code == 200
    r = user.post("/api/v1/admin/standards-sources", json=SOURCE)
    assert r.status_code == 403
    r = user.post(
        "/api/v1/admin/rule-packs",
        json={
            "pack_key": "x1",
            "name": "x",
            "version": "1",
            "country_code": "IN",
            "jurisdiction_level": "national",
        },
    )
    assert r.status_code == 403


def test_source_register_workflow(harness: ApiHarness, api_settings: Settings) -> None:
    a, _ = admins(harness, api_settings)
    r = a.post("/api/v1/admin/standards-sources", json=SOURCE)
    assert r.status_code == 201
    src = r.json()
    assert src["status"] == "registered"
    assert src["label"] == "SYNTHETIC publisher — SYN-1, 2000"
    assert a.post("/api/v1/admin/standards-sources", json=SOURCE).status_code == 409
    url = f"/api/v1/admin/standards-sources/{src['id']}"
    assert a.patch(url, json={"amendment": "SYN Amd 1"}).json()["amendment"] == "SYN Amd 1"
    r = a.post(f"{url}/status", json={"status": "verified", "note": "SYNTHETIC check"})
    assert r.json()["verified_by"]["full_name"] == "Owner of Platform A"
    assert a.patch(url, json={"edition": "2001"}).status_code == 409  # verified is locked
    r = a.post(f"{url}/status", json={"status": "registered", "note": "Edition query"})
    assert r.json()["verified_by"] is None
    assert a.patch(url, json={"edition": "2001"}).status_code == 200
    listed = a.get("/api/v1/rules/sources", params={"region": "IN"}).json()
    assert [s["edition"] for s in listed] == ["2001"]


def test_publish_gate_and_independent_approval(harness: ApiHarness, api_settings: Settings) -> None:
    a, b = admins(harness, api_settings)
    viewer, _ = harness.signup("viewer@org.example.com", "Viewer Org")
    unverified = a.post("/api/v1/admin/standards-sources", json=SOURCE).json()["id"]
    r = a.post(
        "/api/v1/admin/rule-packs",
        json={
            "pack_key": "in-test",
            "name": "SYNTHETIC IN pack",
            "version": "1",
            "country_code": "IN",
            "jurisdiction_level": "national",
        },
    )
    pid = r.json()["id"]
    url = f"/api/v1/admin/rule-packs/{pid}"
    assert "The pack has no rules." in r.json()["publish_problems"]
    bad_case = {
        **OP_RULE,
        "source_id": unverified,
        "test_cases": [
            {"name": "typo", "input": {"current_a": "8"}, "expected": {"design_current_a": "11"}}
        ],
    }
    pack = a.post(f"{url}/rules", json=bad_case).json()
    rule_id = pack["rules"][0]["id"]
    assert pack["rules"][0]["test_results"][0]["passed"] is False
    problems = " ".join(pack["publish_problems"])
    assert "effective-from date is missing" in problems
    assert "is not verified in the standards register" in problems
    assert "test case “typo” failed" in problems
    r = a.post(f"{url}/submit")
    assert r.status_code == 422
    assert r.json()["detail"]["problems"]
    # Drafts are invisible to organisation users.
    assert viewer.get(f"/api/v1/rules/packs/{pid}").status_code == 404

    a.post(
        f"/api/v1/admin/standards-sources/{unverified}/status",
        json={"status": "verified", "note": "SYNTHETIC"},
    )
    a.put(f"{url}/rules/{rule_id}", json={**OP_RULE, "source_id": unverified})
    pack = a.patch(url, json={"effective_from": "2026-01-01"}).json()
    assert pack["publish_problems"] == []
    assert a.post(f"{url}/submit").json()["status"] == "in_review"
    assert a.post(f"{url}/rules", json=OP_RULE).status_code == 409  # locked in review
    r = a.post(f"{url}/approve", json={"note": "self"})
    assert r.status_code == 403
    r = b.post(f"{url}/approve", json={"note": "SYNTHETIC independent review"})
    assert r.status_code == 200, r.text
    pub = r.json()
    assert pub["status"] == "published"
    assert pub["approved_by"]["full_name"] == "Owner of Platform B"
    assert len(pub["content_sha256"]) == 64
    assert pub["test_report"][0]["cases"][0]["passed"] is True
    assert viewer.get(f"/api/v1/rules/packs/{pid}").json()["status"] == "published"
    assert (
        pub["rules"][0]["frozen_source"] == "SYNTHETIC publisher — SYN-1, 2000 — SYNTHETIC clause 0"
    )
    # The cited source's metadata is now part of the frozen pack: it cannot be reopened.
    r = a.post(
        f"/api/v1/admin/standards-sources/{unverified}/status",
        json={"status": "registered", "note": "edit edition"},
    )
    assert r.status_code == 409
    assert [p["id"] for p in viewer.get("/api/v1/rules/packs?country=IN").json()] == [pid]

    # Published packs are locked, in the API and in the database.
    assert a.patch(url, json={"name": "changed"}).status_code == 409
    assert a.delete(url).status_code == 409
    engine = create_engine(api_settings.database_url.get_secret_value())
    with pytest.raises(DBAPIError, match="locked"), engine.begin() as conn:
        conn.execute(text("UPDATE rule_packs SET name = 'x' WHERE id = :i"), {"i": pid})
    with pytest.raises(DBAPIError, match="only while"), engine.begin() as conn:
        conn.execute(
            text("UPDATE rule_pack_rules SET parameters = '{}' WHERE rule_pack_id = :i"),
            {"i": pid},
        )
    engine.dispose()

    # A correction is a new version; the old one is untouched.
    r = a.post(f"{url}/new-version", json={"version": "1", "change_summary": "dup"})
    assert r.status_code == 409
    r = a.post(f"{url}/new-version", json={"version": "2", "change_summary": "SYNTHETIC change"})
    assert r.status_code == 201
    v2 = r.json()
    assert (v2["status"], v2["previous_version_id"], len(v2["rules"])) == ("draft", pid, 1)
    assert v2["effective_from"] is None
    assert a.delete(f"/api/v1/admin/rule-packs/{v2['id']}").status_code == 204
    r = a.post(f"{url}/retire", json={"note": "SYNTHETIC superseded"})
    assert r.json()["status"] == "retired"
    assert a.post(f"{url}/retire", json={"note": "again"}).status_code == 409


def test_project_run_records_the_rule_pack(harness: ApiHarness, api_settings: Settings) -> None:
    s = setup(harness)
    owner: Api = s["owner"]
    a, b = admins(harness, api_settings)
    pack = publish(
        a,
        b,
        rules=[
            OP_RULE,
            {
                **OP_RULE,
                "rule_key": "pv.mppt_short_circuit_current_factor",
                "source_clause_reference": "SYNTHETIC clause 1",
            },
        ],
    )
    us_pack = publish(a, b, country="US", key="syn-us")
    project_url = f"/api/v1/organizations/{s['org']}/projects/{s['project']['id']}"
    assert add_string(owner, s).status_code == 201

    run = owner.post(f"{s['rbase']}/calculations/pv-strings").json()
    assert run["rule_pack_id"] is None
    no_pack = owner.get(f"{s['rbase']}/calculations/{run['id']}").json()
    # Without a pack the snapshot has the 1.0.0 shape (rule_pack_id only), so runs stored
    # before rule packs existed keep their hash and are not reported as changed.
    assert "rule_pack" not in no_pack["input_snapshot"]
    assert no_pack["input_snapshot"]["rule_pack_id"] is None
    assert no_pack["inputs_changed_since"] is False
    assert checks_by_key(run)["mppt_operating_current"]["status"] == "NOT CHECKED"

    r = owner.put(f"{project_url}/rule-pack", json={"rule_pack_id": us_pack["id"], "confirm": True})
    assert r.status_code == 409  # US pack on an India project
    r = owner.put(f"{project_url}/rule-pack", json={"rule_pack_id": pack["id"], "confirm": True})
    assert r.status_code == 200, r.text
    selected = r.json()["rule_pack"]
    assert (selected["label"], selected["usable"]) == ("SYNTHETIC IN pack v1", True)
    assert selected["selected_by"]["full_name"] == "Owner of Calc Org"

    runs = owner.get(f"{s['rbase']}/calculations").json()
    assert runs[0]["inputs_changed_since"] is True  # the pack is part of the input
    run = owner.post(f"{s['rbase']}/calculations/pv-strings").json()
    assert (run["rule_pack_id"], run["rule_pack_version"]) == (pack["id"], "1")
    detail = owner.get(f"{s['rbase']}/calculations/{run['id']}").json()
    assert detail["input_snapshot"]["rule_pack"]["content_sha256"] == pack["content_sha256"]
    assert detail["provenance"]["rule_pack"]["approved_at"]
    op = checks_by_key(detail)["mppt_operating_current"]
    assert (op["status"], op["value"], op["limit"]) == ("PASS", "11.25", "20")
    assert op["rule_ids"] == [pack["rules"][0]["id"]]  # rules are listed by key
    assert "SYNTHETIC clause" in op["explanation"]
    rep = owner.post(f"{s['rbase']}/calculations/{run['id']}/reproduce").json()
    assert rep["reproduced"] is True

    # A retired pack cannot be used for new runs; the earlier run still reproduces.
    a.post(f"/api/v1/admin/rule-packs/{pack['id']}/retire", json={"note": "SYNTHETIC"})
    assert owner.get(project_url).json()["rule_pack"]["usable"] is False
    r = owner.post(f"{s['rbase']}/calculations/pv-strings")
    assert r.status_code == 409
    assert "retired" in r.json()["detail"]
    rep = owner.post(f"{s['rbase']}/calculations/{run['id']}/reproduce").json()
    assert rep["reproduced"] is True
    r = owner.put(f"{project_url}/rule-pack", json={"rule_pack_id": None, "confirm": True})
    assert r.json()["rule_pack"] is None
    assert owner.post(f"{s['rbase']}/calculations/pv-strings").status_code == 201


def test_rule_pack_must_be_effective_and_role_checked(
    harness: ApiHarness, api_settings: Settings
) -> None:
    s = setup(harness)
    owner: Api = s["owner"]
    a, b = admins(harness, api_settings)
    future = publish(a, b, key="syn-future", effective_from="2030-01-01")
    project_url = f"/api/v1/organizations/{s['org']}/projects/{s['project']['id']}"
    body = {"rule_pack_id": future["id"], "confirm": True}
    r = owner.put(f"{project_url}/rule-pack", json=body)
    assert r.status_code == 409
    assert "not effective" in r.json()["detail"]
    owner.patch(project_url, json={"permit_submission_date": "2030-06-01"})
    assert owner.put(f"{project_url}/rule-pack", json=body).status_code == 200
    cad, _ = harness.invite_and_join(owner, s["org"], "cad@calc.example.com", "cad_designer")
    assert cad.put(f"{project_url}/rule-pack", json=body).status_code == 403
    other, _ = harness.signup("other@else.example.com", "Else")
    assert other.put(f"{project_url}/rule-pack", json=body).status_code == 404
    assert (
        owner.put(f"{project_url}/rule-pack", json={"rule_pack_id": future["id"]}).status_code
        == 422
    )
