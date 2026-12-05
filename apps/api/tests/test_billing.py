"""Plans, subscriptions and the project-credit ledger (Sprint 9 part 1, ADR 0015).

# SYNTHETIC TEST FIXTURE — not design data and not Azra's prices. Plan names, prices and
# credit amounts below exercise the software only.
"""

from __future__ import annotations

from typing import Any

import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.exc import DBAPIError

from azra_api.billing import service as billing_service
from azra_api.core.config import Settings

from .conftest import Api, ApiHarness
from .test_projects import _complete_intake, _new_project
from .test_reviews import inline
from .test_rules import _set_admin

__all__ = ["inline"]

PLANS = "/api/v1/billing/plans"


def plan_body(**over: Any) -> dict[str, Any]:
    # SYNTHETIC TEST FIXTURE — not Azra's prices.
    return {
        "plan_code": "syn-starter",
        "market_country": "IN",
        "name": "Synthetic Starter",
        "billing_interval": "month",
        "base_price": "1000.00",
        "currency": "INR",
        "price_includes_tax": False,
        "included_seats": 3,
        "included_credits": 2,
        "credits_per_project": 1,
        "credits_per_revision": 1,
        "effective_from": "2026-01-01",
        **over,
    }


def setup(h: ApiHarness, settings: Settings, domain: str) -> dict[str, Any]:
    admin, _ = h.signup(f"admin@{domain}", "Azra Platform")
    _set_admin(settings, f"admin@{domain}")
    owner, me = h.signup(f"owner@{domain}", "Synthetic EPC", country="IN")
    org = me["memberships"][0]["organization"]["id"]
    plan = admin.post(PLANS, json=plan_body(plan_code="syn-" + domain.split(".")[0]))
    assert plan.status_code == 201, plan.text
    published = admin.post(f"{PLANS}/{plan.json()['id']}/publish")
    assert published.status_code == 200, published.text
    return {
        "admin": admin,
        "owner": owner,
        "org": org,
        "plan": published.json(),
        "billing": f"/api/v1/organizations/{org}/billing",
        "admin_org": f"/api/v1/admin/billing/organizations/{org}",
    }


def subscribe(s: dict[str, Any]) -> Any:
    return s["admin"].post(
        f"{s['admin_org']}/subscription",
        json={"plan_id": s["plan"]["id"], "period_start": "2026-12-01"},
    )


def start_engineering(api: Api, org: str, project: dict[str, Any]) -> Any:
    base = f"/api/v1/organizations/{org}/projects/{project['id']}"
    _complete_intake(api, org, project)
    return api.post(f"{base}/status", json={"status": "engineering_in_progress"})


def test_plans_are_data_and_frozen_once_offered(
    harness: ApiHarness, api_settings: Settings
) -> None:
    s = setup(harness, api_settings, "bill-plans.example.com")
    admin: Api = s["admin"]
    owner: Api = s["owner"]
    # Only platform administrators manage plans.
    assert owner.post(PLANS, json=plan_body(plan_code="x-owner")).status_code == 403
    # Currency must match the market; dates must make sense.
    assert admin.post(PLANS, json=plan_body(currency="USD")).status_code == 422
    bad = admin.post(PLANS, json=plan_body(effective_to="2025-01-01"))
    assert bad.status_code == 422
    # A draft can be edited; an offered plan can't, only retired.
    code = s["plan"]["plan_code"]
    draft = admin.post(PLANS, json=plan_body(plan_code=code, base_price="1200.00")).json()
    assert draft["version"] == 2
    edited = admin.put(
        f"{PLANS}/{draft['id']}", json=plan_body(plan_code=code, base_price="1300.50")
    )
    assert edited.status_code == 200
    assert edited.json()["base_price"] == "1300.5"
    engine = create_engine(api_settings.database_url.get_secret_value())
    try:
        with engine.begin() as conn:
            logged = conn.execute(
                text("SELECT details FROM audit_logs WHERE event_type = 'billing.plan_updated'")
            ).all()
    finally:
        engine.dispose()
    assert any(row[0].get("base_price") == "1300.50" for row in logged)
    assert (
        admin.put(f"{PLANS}/{s['plan']['id']}", json=plan_body(plan_code=code)).status_code == 409
    )
    # Owners see offered plans only.
    seen = {p["id"] for p in owner.get(PLANS).json()}
    assert s["plan"]["id"] in seen
    assert draft["id"] not in seen
    assert admin.post(f"{PLANS}/{s['plan']['id']}/retire").status_code == 200
    assert s["plan"]["id"] not in {p["id"] for p in owner.get(PLANS).json()}

    engine = create_engine(api_settings.database_url.get_secret_value())
    try:
        for sql in (
            "UPDATE plans SET base_price = 1 WHERE status <> 'draft'",
            "UPDATE plans SET status = 'active' WHERE status = 'retired'",
            "DELETE FROM plans",
        ):
            with engine.begin() as conn, pytest.raises(DBAPIError):
                conn.execute(text(sql))
    finally:
        engine.dispose()


def test_credits_are_charged_once_and_reconciled(
    harness: ApiHarness, api_settings: Settings
) -> None:
    s = setup(harness, api_settings, "bill-charge.example.com")
    owner: Api = s["owner"]
    admin: Api = s["admin"]
    org = s["org"]

    # Without a plan nothing is charged, and the page says so.
    p0 = _new_project(owner, org)
    assert start_engineering(owner, org, p0).status_code == 200
    state = owner.get(s["billing"]).json()
    assert state["subscription"] is None
    assert state["balance"] == 0
    assert "not charged" in state["charging"]

    # Starting a plan grants its included credits once for the period.
    started = subscribe(s)
    assert started.status_code == 201, started.text
    body = started.json()
    assert body["balance"] == 2
    assert body["subscription"]["period_end"] == "2027-01-01"
    assert subscribe(s).status_code == 409  # one live plan

    # A project starting engineering uses one credit, once.
    p1 = _new_project(owner, org, name="Synthetic B")
    assert start_engineering(owner, org, p1).status_code == 200
    base1 = f"/api/v1/organizations/{org}/projects/{p1['id']}"
    assert owner.post(f"{base1}/status", json={"status": "on_hold"}).status_code == 200
    again = owner.post(f"{base1}/status", json={"status": "engineering_in_progress"})
    assert again.status_code == 200
    state = owner.get(s["billing"]).json()
    assert state["balance"] == 1
    charges = [e for e in state["entries"] if e["event_type"] == "project_charge"]
    assert len(charges) == 1
    assert charges[0]["project_number"] == p1["project_number"]
    # Only the first move to engineering reports credits used.
    activity = owner.get(f"{base1}/activity").json()
    to_engineering = [
        a["details"]
        for a in activity
        if a["event_type"] == "project.status_changed"
        and a["details"].get("to") == "engineering_in_progress"
    ]
    assert len(to_engineering) == 2
    assert sorted(d.get("credits_used", 0) for d in to_engineering) == [0, 1]

    # A revision outside the original scope uses a credit; an in-scope one doesn't.
    revs = f"{base1}/design-revisions"
    assert owner.post(revs, json={"revision_reason": "Initial", "change_source": "initial"})
    r1 = owner.post(
        revs,
        json={
            "revision_reason": "Client added a carport",
            "change_source": "client",
            "outside_original_scope": True,
        },
    )
    assert r1.status_code == 201, r1.text
    assert r1.json()["outside_original_scope"] is True
    assert owner.get(s["billing"]).json()["balance"] == 0

    # No credits left: the next charge is refused and nothing changes.
    p2 = _new_project(owner, org, name="Synthetic C")
    refused = start_engineering(owner, org, p2)
    assert refused.status_code == 409
    assert "Not enough project credits" in refused.json()["detail"]
    p2_now = owner.get(f"/api/v1/organizations/{org}/projects/{p2['id']}").json()
    assert p2_now["status"] != "engineering_in_progress"

    # Azra records a purchase; a retried request with the same key adds nothing.
    purchase = {
        "event_type": "purchase",
        "credit_delta": 5,
        "description": "Synthetic credit pack",
        "provider_reference": "SYN-INV-0001",
        "idempotency_key": "syn-purchase-0001",
    }
    assert admin.post(f"{s['admin_org']}/credits", json=purchase).status_code == 201
    assert admin.post(f"{s['admin_org']}/credits", json=purchase).json()["balance"] == 5
    no_ref = {**purchase, "provider_reference": None, "idempotency_key": "syn-purchase-0002"}
    assert admin.post(f"{s['admin_org']}/credits", json=no_ref).status_code == 422
    assert owner.post(f"{s['admin_org']}/credits", json=purchase).status_code == 403

    # Refund a charge once.
    charge_id = charges[0]["id"]
    refund_url = f"{s['admin_org']}/credits/{charge_id}/refund"
    assert admin.post(refund_url, json={"reason": "Synthetic duplicate"}).status_code == 201
    state = admin.post(refund_url, json={"reason": "Again"}).json()
    assert state["balance"] == 6
    assert next(e for e in state["entries"] if e["id"] == charge_id)["refunded"] is True

    # A renewal grants the next period's credits; the ledger reconciles.
    renewed = admin.post(f"{s['admin_org']}/subscription/renew").json()
    assert renewed["subscription"]["period_start"] == "2027-01-01"
    assert renewed["balance"] == 8
    assert renewed["reconciliation"] == {
        "ok": True,
        "entries": 6,
        "total_delta": 8,
        "balance": 8,
        "problems": [],
    }

    # Only owners and admins read billing; the ledger can't be edited.
    designer, _ = harness.invite_and_join(
        owner, org, "de@bill-charge.example.com", "design_engineer"
    )
    assert designer.get(s["billing"]).status_code == 403
    other, _ = harness.signup("other@bill-charge.example.com", "Other EPC")
    assert other.get(s["billing"]).status_code == 404
    assert other.get("/api/v1/admin/billing/organizations").status_code == 403
    listed = admin.get("/api/v1/admin/billing/organizations").json()
    assert any(o["organization_id"] == org and o["balance"] == 8 for o in listed)
    engine = create_engine(api_settings.database_url.get_secret_value())
    try:
        for sql in ("UPDATE credit_ledger SET credit_delta = 100", "DELETE FROM credit_ledger"):
            with engine.begin() as conn, pytest.raises(DBAPIError):
                conn.execute(text(sql))
    finally:
        engine.dispose()


def test_ledger_pages_through_every_entry(
    harness: ApiHarness, api_settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    s = setup(harness, api_settings, "bill-pages.example.com")
    admin: Api = s["admin"]
    for n in range(5):
        r = admin.post(
            f"{s['admin_org']}/credits",
            json={
                "event_type": "adjustment",
                "credit_delta": 1,
                "description": f"Synthetic correction {n}",
                "idempotency_key": f"syn-adjust-{n}",
            },
        )
        assert r.status_code == 201, r.text
    monkeypatch.setattr(billing_service, "LEDGER_PAGE", 2)
    first = s["owner"].get(s["billing"]).json()
    assert [e["entry_number"] for e in first["entries"]] == [5, 4]
    assert first["has_more_entries"] is True
    seen = [e["entry_number"] for e in first["entries"]]
    before = seen[-1]
    while True:
        page = s["owner"].get(f"{s['billing']}/ledger", params={"before": before}).json()
        seen += [e["entry_number"] for e in page["entries"]]
        if not page["has_more"]:
            break
        before = page["entries"][-1]["entry_number"]
    assert seen == [5, 4, 3, 2, 1]
    admin_page = admin.get(f"{s['admin_org']}/ledger", params={"before": 2}).json()
    assert [e["entry_number"] for e in admin_page["entries"]] == [1]
    assert admin_page["has_more"] is False


def test_subscription_rules(harness: ApiHarness, api_settings: Settings) -> None:
    s = setup(harness, api_settings, "bill-subs.example.com")
    admin: Api = s["admin"]
    # A US plan can't be given to an India organisation, nor a plan before it is offered.
    us = admin.post(
        PLANS, json=plan_body(plan_code="syn-us", market_country="US", currency="USD")
    ).json()
    admin.post(f"{PLANS}/{us['id']}/publish")
    r = admin.post(
        f"{s['admin_org']}/subscription", json={"plan_id": us["id"], "period_start": "2026-12-01"}
    )
    assert r.status_code == 409
    early = admin.post(
        f"{s['admin_org']}/subscription",
        json={"plan_id": s["plan"]["id"], "period_start": "2025-12-01"},
    )
    assert early.status_code == 409
    assert subscribe(s).status_code == 201
    cancelled = admin.post(f"{s['admin_org']}/subscription/cancel").json()
    assert cancelled["subscription"] is None
    assert "not charged" in cancelled["charging"]
    assert cancelled["balance"] == 2  # credits already granted stay


def test_project_status_follows_signoffs(inline: ApiHarness) -> None:
    from .test_issue import issue
    from .test_portal import approve
    from .test_reviews import team

    s = team(inline, "bill-status.example.com")
    project = f"/api/v1/organizations/{s['org']}/projects/{s['project']['id']}"
    owner: Api = s["owner"]

    def move(to: str) -> Any:
        return owner.post(f"{project}/status", json={"status": to})

    assert move("approved_for_issue").status_code == 409
    approve(s)
    assert move("delivered").status_code == 409
    assert move("approved_for_issue").status_code == 200
    assert issue(s["approving_engineer"], s).status_code == 202
    assert move("delivered").status_code == 200
