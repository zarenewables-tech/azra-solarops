"""Tax rates, quotes and client quote approval (Sprint 9 part 2, ADR 0016).

# SYNTHETIC TEST FIXTURE — not design data, not real tax rates and not Azra's prices. Rates,
# prices and names below exercise the software only.
"""

from __future__ import annotations

from datetime import date
from typing import Any

import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.exc import DBAPIError

from azra_api.core.config import Settings
from azra_api.quotes import service as quote_service

from .conftest import Api, ApiHarness
from .test_projects import _new_project


def rate_body(**over: Any) -> dict[str, Any]:
    # SYNTHETIC TEST FIXTURE — not a real tax rate.
    return {
        "code": "SYN-TAX",
        "name": "Synthetic tax",
        "country": "IN",
        "rate_percent": "12.5",
        "effective_from": "2026-01-01",
        "source_note": "Synthetic test rate",
        **over,
    }


def quote_body(rate_id: str | None, **over: Any) -> dict[str, Any]:
    # SYNTHETIC TEST FIXTURE — not Azra's prices.
    return {
        "title": "Synthetic engineering package",
        "scope_summary": "Synthetic scope",
        "deliverables": ["SLD", "Cable schedule"],
        "assumptions": ["Site survey data supplied by client"],
        "exclusions": ["Structural design"],
        "line_items": [
            {
                "description": "Design",
                "quantity": "3",
                "unit": "sheet",
                "unit_price": "333.33",
                "tax_rate_id": rate_id,
            },
            {"description": "Site visit", "quantity": "1", "unit": "visit", "unit_price": "0.05"},
        ],
        "credits_required": 1,
        "valid_until": "2099-01-01",
        **over,
    }


def setup(h: ApiHarness, domain: str) -> dict[str, Any]:
    owner, me = h.signup(f"owner@{domain}", "Synthetic EPC", country="IN")
    org = me["memberships"][0]["organization"]["id"]
    base = f"/api/v1/organizations/{org}"
    client = owner.post(f"{base}/clients", json={"company_name": "Synthetic Client Co"}).json()
    project = _new_project(owner, org, client_id=client["id"])
    rate = owner.post(f"{base}/tax-rates", json=rate_body())
    assert rate.status_code == 201, rate.text
    client_admin, _ = h.invite_and_join(
        owner, org, f"buyer@{domain}", "client_admin", client_id=client["id"]
    )
    return {
        "owner": owner,
        "org": org,
        "base": base,
        "client": client,
        "project": project,
        "rate": rate.json(),
        "quotes": f"{base}/projects/{project['id']}/quotes",
        "portal": f"{base}/portal/quotes",
        "client_admin": client_admin,
    }


def new_quote(s: dict[str, Any], api: Api | None = None, **over: Any) -> dict[str, Any]:
    r = (api or s["owner"]).post(s["quotes"], json=quote_body(s["rate"]["id"], **over))
    assert r.status_code == 201, r.text
    return r.json()["quotes"][0]  # type: ignore[no-any-return]


def test_quote_totals_send_and_client_approval(harness: ApiHarness) -> None:
    s = setup(harness, "quote-flow.example.com")
    owner: Api = s["owner"]
    q = new_quote(s)
    # 3 x 333.33 = 999.99; tax 12.5 % = 124.99875 -> 125.00; untaxed 0.05.
    assert q["quote_number"] == "Q-0001"
    assert q["revision"] == 0
    assert [line["amount"] for line in q["line_items"]] == ["999.99", "0.05"]
    assert [line["tax_amount"] for line in q["line_items"]] == ["125.00", "0.00"]
    assert (q["subtotal"], q["tax"], q["total"]) == ("1000.04", "125.00", "1125.04")
    assert q["untaxed_lines"] == 1
    assert q["currency"] == "INR"
    assert q["status"] == "draft"
    assert q["line_items"][0]["tax_code"] == "SYN-TAX"

    # Drafts are not visible to the client.
    assert s["client_admin"].get(s["portal"]).json() == []

    edited = owner.put(f"{s['quotes']}/{q['id']}", json=quote_body(None, title="Edited"))
    assert edited.status_code == 200, edited.text
    assert edited.json()["quotes"][0]["tax"] == "0.00"

    sent = owner.post(f"{s['quotes']}/{q['id']}/send")
    assert sent.status_code == 200, sent.text
    assert sent.json()["quotes"][0]["status"] == "sent"
    assert any("Q-0001" in m.subject for m in harness.outbox if "buyer@" in m.to)
    assert owner.put(f"{s['quotes']}/{q['id']}", json=quote_body(None)).status_code == 409
    assert owner.delete(f"{s['quotes']}/{q['id']}").status_code == 409

    portal = s["client_admin"].get(s["portal"]).json()
    assert len(portal) == 1
    assert "not an engineering, permit" in portal[0]["approve_statement"]
    assert "credits_required" not in portal[0]

    decide = f"{s['portal']}/{q['id']}/decision"
    no_confirm = s["client_admin"].post(decide, json={"decision": "approved"})
    assert no_confirm.status_code == 422
    ok = s["client_admin"].post(decide, json={"decision": "approved", "confirm_statement": True})
    assert ok.status_code == 200, ok.text
    assert ok.json()[0]["status"] == "approved"
    again = s["client_admin"].post(decide, json={"decision": "declined", "comment": "No thanks"})
    assert again.status_code == 422  # confirm checked first
    again = s["client_admin"].post(
        decide, json={"decision": "declined", "comment": "No thanks", "confirm_statement": True}
    )
    assert again.status_code == 409

    out = owner.get(s["quotes"]).json()
    assert out["quotes"][0]["decision_source"] == "portal"
    assert out["quotes"][0]["decided_by_name"] == "Member"
    assert owner.post(f"{s['quotes']}/{q['id']}/revise").status_code == 409
    listed = owner.get(f"{s['base']}/quotes").json()
    assert listed[0]["status"] == "approved"
    assert listed[0]["client_name"] == "Synthetic Client Co"
    activity = owner.get(f"{s['base']}/projects/{s['project']['id']}/activity").json()
    assert any(a["event_type"] == "quote.approved" for a in activity)


def test_revise_decline_withdraw_and_recorded_decision(harness: ApiHarness) -> None:
    s = setup(harness, "quote-revise.example.com")
    owner: Api = s["owner"]
    q = new_quote(s)
    owner.post(f"{s['quotes']}/{q['id']}/send")

    # Declining needs a reason.
    decide = f"{s['portal']}/{q['id']}/decision"
    body = {"decision": "declined", "confirm_statement": True}
    assert s["client_admin"].post(decide, json=body).status_code == 422
    r = s["client_admin"].post(decide, json={**body, "comment": "Fee too high"})
    assert r.status_code == 200, r.text

    revised = owner.post(f"{s['quotes']}/{q['id']}/revise")
    assert revised.status_code == 200, revised.text
    rev1 = revised.json()["quotes"][0]
    assert (rev1["quote_number"], rev1["revision"], rev1["status"]) == ("Q-0001", 1, "draft")
    assert owner.post(f"{s['quotes']}/{q['id']}/revise").status_code == 409  # newer exists

    owner.post(f"{s['quotes']}/{rev1['id']}/send")
    rev2 = owner.post(f"{s['quotes']}/{rev1['id']}/revise").json()["quotes"][0]
    statuses = {x["revision"]: x["status"] for x in owner.get(s["quotes"]).json()["quotes"]}
    assert statuses == {0: "declined", 1: "superseded", 2: "draft"}
    # A superseded quote can't be approved by the client.
    sup = s["client_admin"].post(
        f"{s['portal']}/{rev1['id']}/decision",
        json={"decision": "approved", "confirm_statement": True},
    )
    assert sup.status_code == 409

    owner.post(f"{s['quotes']}/{rev2['id']}/send")
    withdrawn = owner.post(f"{s['quotes']}/{rev2['id']}/withdraw")
    assert withdrawn.json()["quotes"][0]["status"] == "withdrawn"

    # A decision received outside the software is recorded with a reference.
    q2 = new_quote(s)
    assert q2["quote_number"] == "Q-0002"
    owner.post(f"{s['quotes']}/{q2['id']}/send")
    rec = f"{s['quotes']}/{q2['id']}/decision"
    body2 = {"decision": "approved", "decided_by_name": "Synthetic Buyer", "reference": "PO-1"}
    assert owner.post(rec, json=body2).status_code == 422  # must confirm
    r = owner.post(rec, json={**body2, "confirm": True})
    assert r.status_code == 200, r.text
    got = next(x for x in r.json()["quotes"] if x["id"] == q2["id"])
    assert got["decision_source"] == "recorded"
    assert "Recorded by" in got["decision_statement"]
    assert "PO-1" in got["decision_statement"]

    # A sent quote holds the project's client until it is withdrawn.
    q4 = new_quote(s)
    owner.post(f"{s['quotes']}/{q4['id']}/send")
    project_url = f"{s['base']}/projects/{s['project']['id']}"
    moved = owner.patch(project_url, json={"client_id": None})
    assert moved.status_code == 409
    assert q4["quote_number"] in moved.json()["detail"]
    owner.post(f"{s['quotes']}/{q4['id']}/withdraw")
    assert owner.patch(project_url, json={"client_id": None}).status_code == 200

    # Totals must fit the stored amounts.
    huge = quote_body(None)
    huge["line_items"] = [
        {"description": "X", "quantity": "999999999", "unit": "lot", "unit_price": "9999999999"}
    ]
    too_big = owner.post(s["quotes"], json=huge)
    assert too_big.status_code == 422
    assert "too large" in too_big.json()["detail"]

    # Draft delete works; sent quotes stay.
    q3 = new_quote(s)
    assert owner.delete(f"{s['quotes']}/{q3['id']}").status_code == 204


def test_expired_quote_and_send_blockers(
    harness: ApiHarness, monkeypatch: pytest.MonkeyPatch
) -> None:
    s = setup(harness, "quote-expiry.example.com")
    owner: Api = s["owner"]
    # A project without a client can't send a quote.
    loose = _new_project(owner, s["org"])
    loose_quotes = f"{s['base']}/projects/{loose['id']}/quotes"
    q = owner.post(loose_quotes, json=quote_body(None)).json()
    assert q["send_blockers"] == ["Link the project to a client before sending a quote."]
    blocked = owner.post(f"{loose_quotes}/{q['quotes'][0]['id']}/send")
    assert blocked.status_code == 422
    assert "client" in blocked.json()["detail"]

    empty = new_quote(s, line_items=[])
    assert owner.post(f"{s['quotes']}/{empty['id']}/send").status_code == 422

    sent = new_quote(s, valid_until="2099-01-01")
    owner.post(f"{s['quotes']}/{sent['id']}/send")
    monkeypatch.setattr(quote_service, "org_today", lambda org: date(2099, 1, 2))
    view = s["client_admin"].get(s["portal"]).json()
    assert view[0]["expired"] is True
    late = s["client_admin"].post(
        f"{s['portal']}/{sent['id']}/decision",
        json={"decision": "approved", "confirm_statement": True},
    )
    assert late.status_code == 409
    assert "expired" in late.json()["detail"]


def test_tax_rates_are_country_and_date_bound(harness: ApiHarness) -> None:
    s = setup(harness, "quote-tax.example.com")
    owner: Api = s["owner"]
    base = s["base"]
    us = owner.post(f"{base}/tax-rates", json=rate_body(code="SYN-US", country="US")).json()
    future = owner.post(
        f"{base}/tax-rates", json=rate_body(code="SYN-LATER", effective_from="2098-01-01")
    ).json()
    dup = owner.post(f"{base}/tax-rates", json=rate_body())
    assert dup.status_code == 409
    bad = owner.post(f"{base}/tax-rates", json=rate_body(code="X", effective_to="2025-01-01"))
    assert bad.status_code == 422

    wrong_country = owner.post(s["quotes"], json=quote_body(us["id"]))
    assert wrong_country.status_code == 422
    assert "country pack" in wrong_country.json()["detail"]
    not_yet = owner.post(s["quotes"], json=quote_body(future["id"]))
    assert not_yet.status_code == 422
    assert "not in force" in not_yet.json()["detail"]
    offered = owner.get(s["quotes"]).json()["tax_rates"]
    assert [r["code"] for r in offered] == ["SYN-TAX"]

    # A rate retired after the draft was saved stops the send.
    q = new_quote(s)
    retired = owner.post(f"{base}/tax-rates/{s['rate']['id']}/retire")
    assert retired.status_code == 200
    assert retired.json()["status"] == "retired"
    assert owner.post(f"{base}/tax-rates/{s['rate']['id']}/retire").status_code == 409
    stop = owner.post(f"{s['quotes']}/{q['id']}/send")
    assert stop.status_code == 422
    assert "not in force" in stop.json()["detail"]


def test_quote_permissions_and_isolation(harness: ApiHarness) -> None:
    s = setup(harness, "quote-perm.example.com")
    owner: Api = s["owner"]
    q = new_quote(s)
    owner.post(f"{s['quotes']}/{q['id']}/send")

    designer, _ = harness.invite_and_join(
        owner, s["org"], "designer@quote-perm.example.com", "design_engineer"
    )
    assert designer.get(s["quotes"]).status_code == 403
    assert designer.post(s["quotes"], json=quote_body(None)).status_code == 403

    sales, _ = harness.invite_and_join(
        owner, s["org"], "sales@quote-perm.example.com", "sales_estimator"
    )
    assert sales.get(s["quotes"]).status_code == 200
    assert sales.post(f"{s['base']}/tax-rates", json=rate_body(code="S")).status_code == 403

    viewer, _ = harness.invite_and_join(
        owner, s["org"], "viewer@quote-perm.example.com", "client_viewer", s["client"]["id"]
    )
    assert len(viewer.get(s["portal"]).json()) == 1
    no = viewer.post(
        f"{s['portal']}/{q['id']}/decision",
        json={"decision": "approved", "confirm_statement": True},
    )
    assert no.status_code == 403
    assert viewer.get(s["quotes"]).status_code == 403

    # Another client of the same organisation sees nothing and can't decide.
    other, _ = harness.invite_and_join(
        owner, s["org"], "other@quote-perm.example.com", "client_admin"
    )
    assert other.get(s["portal"]).json() == []
    miss = other.post(
        f"{s['portal']}/{q['id']}/decision",
        json={"decision": "approved", "confirm_statement": True},
    )
    assert miss.status_code == 404

    # Another organisation can't reach the quote.
    stranger, me = harness.signup("owner@quote-other.example.com", "Other EPC")
    other_org = me["memberships"][0]["organization"]["id"]
    path = s["quotes"].replace(s["org"], other_org)
    assert stranger.get(path).status_code == 404


def test_sent_quotes_and_tax_rates_are_locked_in_the_database(
    harness: ApiHarness, api_settings: Settings
) -> None:
    s = setup(harness, "quote-lock.example.com")
    q = new_quote(s)
    s["owner"].post(f"{s['quotes']}/{q['id']}/send")
    engine = create_engine(api_settings.database_url.get_secret_value())
    try:
        for sql, target in (
            ("UPDATE quotes SET total = 1, subtotal = 1, tax = 0 WHERE id = :id", q["id"]),
            ("DELETE FROM quotes WHERE id = :id", q["id"]),
            ("UPDATE quotes SET status = 'draft' WHERE id = :id", q["id"]),
            ("UPDATE tax_rates SET rate_percent = 1 WHERE id = :id", s["rate"]["id"]),
            ("DELETE FROM tax_rates WHERE id = :id", s["rate"]["id"]),
        ):
            with engine.begin() as conn, pytest.raises(DBAPIError):
                conn.execute(text(sql), {"id": target})
    finally:
        engine.dispose()
