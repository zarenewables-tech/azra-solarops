"""Issuing an approved revision and comparing package versions (Sprint 8 part 3, ADR 0014).

# SYNTHETIC TEST FIXTURE — not design data. The design comes from the synthetic fixtures in
# test_calculations and is not engineering guidance.
"""

from __future__ import annotations

from typing import Any

import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.exc import DBAPIError

from azra_api.core.config import Settings

from .conftest import Api, ApiHarness
from .test_portal import approve, approved_project, decide, share
from .test_reviews import inline, ready, team

__all__ = ["inline"]


def urls(s: dict[str, Any]) -> dict[str, str]:
    project = f"/api/v1/organizations/{s['org']}/projects/{s['project']['id']}"
    return {
        "issue": f"{s['rbase']}/issue",
        "packages": f"{project}/document-packages",
        "revisions": f"{project}/design-revisions",
    }


def issue(api: Api, s: dict[str, Any], purpose: str = "B", **kw: Any) -> Any:
    body = {"purpose": purpose, "confirm": True, "note": "Synthetic issue", **kw}
    return api.post(urls(s)["issue"], json=body)


def test_issue_approved_revision(inline: ApiHarness) -> None:
    s = team(inline, "issue-full.example.com")
    u = urls(s)
    ae: Api = s["approving_engineer"]

    # A draft revision can't be issued, and only approving engineers may try.
    state = ae.get(u["issue"]).json()
    assert state["revision_status"] == "draft"
    assert "Only an approved revision can be issued" in state["blockers"][0]
    assert issue(ae, s).status_code == 409
    approve(s)
    for role in ("owner", "design_engineer", "qa_checker", "cad_designer"):
        assert issue(s[role], s).status_code == 403, role

    state = ae.get(u["issue"]).json()
    assert state["blockers"] == []
    assert state["approved_package_number"] == 1
    assert state["checked_by"]
    assert state["approved_by"]
    assert "not a permit" in state["statements"]["C"]
    assert "C - Issued for construction" in state["statements"]["C"]
    assert state["purposes"]["C"] == "Issued for construction"
    # The unverified jurisdiction is shown before issuing.
    assert any("jurisdiction compliance not verified" in w for w in state["warnings"])
    assert issue(ae, s, confirm=False).status_code == 422
    assert ae.post(u["issue"], json={"purpose": "Z", "confirm": True}).status_code == 422

    done = issue(ae, s, "B")
    assert done.status_code == 202, done.text
    state = done.json()
    assert state["revision_status"] == "issued"
    assert state["issued_at"]
    [pkg] = state["issue_packages"]
    assert pkg["package_kind"] == "issue"
    assert pkg["status"] == "ready"
    assert pkg["issue_purpose_label"] == "Issued for approval"
    assert pkg["source_package_number"] == 1
    assert pkg["package_number"] == 2
    assert state["blockers"] == ["Revision R0 is already issued."]
    assert issue(ae, s).status_code == 409

    # Every issued document records the approving engineer's sign-off.
    detail = ae.get(f"{s['rbase']}/document-packages/{pkg['id']}").json()
    assert detail["documents"]
    approver_id = s["ids"]["approving_engineer"]
    for d in detail["documents"]:
        assert d["issue_status"] == "issued"
        assert d["approved_by"]["id"] == approver_id
        assert d["approved_at"]
    # The draft package keeps its draft documents.
    drafts = [
        p for p in ae.get(f"{s['rbase']}/document-packages").json() if p["package_number"] == 1
    ]
    draft = ae.get(f"{s['rbase']}/document-packages/{drafts[0]['id']}").json()
    assert {d["issue_status"] for d in draft["documents"]} == {"draft"}

    # An issued revision is final: no new draft packages; a new revision starts from it.
    assert s["design_engineer"].post(f"{s['rbase']}/document-packages").status_code == 409
    nxt = s["owner"].post(
        u["revisions"], json={"revision_reason": "Client change", "change_source": "client"}
    )
    assert nxt.status_code == 201, nxt.text
    revs = {r["revision_code"]: r for r in s["owner"].get(u["revisions"]).json()}
    assert revs["R0"]["status"] == "issued"

    # Audit trail in plain words.
    activity = s["owner"].get(u["revisions"].removesuffix("/design-revisions") + "/activity")
    assert any("issued as package 2" in e["summary"] for e in activity.json())


def test_issue_blocked_by_client_review(inline: ApiHarness) -> None:
    s = approved_project(inline, "issue-client.example.com")
    ae: Api = s["approving_engineer"]
    approve(s)
    shared = share(s)
    assert shared.status_code == 201, shared.text
    review_id = shared.json()["reviews"][0]["id"]
    state = ae.get(urls(s)["issue"]).json()
    assert "client is still reviewing" in state["blockers"][0]
    assert issue(ae, s).status_code == 409

    # Changes requested: start a new revision instead of issuing this one.
    asked = decide(
        s["client_admin"],
        s,
        review_id,
        decision="changes_requested",
        comment="Move the inverter.",
        confirm_statement=True,
    )
    assert asked.status_code == 200, asked.text
    state = ae.get(urls(s)["issue"]).json()
    assert "requested changes" in state["blockers"][0]
    assert issue(ae, s).status_code == 409

    # No issued documents are visible to the client.
    assert s["client_admin"].get(s["pportal"]).json()["issued_packages"] == []


def test_client_sees_issued_package_after_accepting(inline: ApiHarness) -> None:
    s = approved_project(inline, "issue-portal.example.com")
    ae: Api = s["approving_engineer"]
    approve(s)
    review_id = share(s).json()["reviews"][0]["id"]
    ok = decide(s["client_admin"], s, review_id, decision="accepted", confirm_statement=True)
    assert ok.status_code == 200, ok.text
    done = issue(ae, s, "C")
    assert done.status_code == 202

    portal = s["client_viewer"].get(s["pportal"]).json()
    [issued] = portal["issued_packages"]
    assert issued["purpose"] == "Issued for construction"
    # The issue time, not when rendering finished.
    assert issued["issued_at"][:16] == done.json()["issued_at"][:16]
    # An issued revision can no longer be shared for client review.
    again = share(s)
    assert again.status_code == 409
    assert "issued" in again.json()["detail"]
    doc = issued["documents"][0]
    dl = s["client_viewer"].get(f"{s['pportal']}/files/{doc['file_id']}/download")
    assert dl.status_code == 200
    assert dl.content.startswith(b"%PDF")


def test_compare_packages(inline: ApiHarness) -> None:
    s = team(inline, "issue-compare.example.com")
    u = urls(s)
    owner: Api = s["owner"]
    ready(s)
    assert [p["package_number"] for p in owner.get(u["packages"]).json()] == [1]

    # A design change, then a second draft package.
    string_id = owner.get(s["rbase"]).json()["strings"][0]["id"]
    changed = owner.patch(f"{s['rbase']}/strings/{string_id}", json={"modules_per_string": 10})
    assert changed.status_code == 200, changed.text
    second = s["design_engineer"].post(f"{s['rbase']}/document-packages")
    assert second.status_code == 202, second.text
    listed = owner.get(u["packages"]).json()
    assert [p["package_number"] for p in listed] == [2, 1]
    a, b = listed[1]["id"], listed[0]["id"]

    compare = f"{u['packages']}/compare"
    cmp = owner.get(compare, params={"base": a, "other": b})
    assert cmp.status_code == 200, cmp.text
    body = cmp.json()
    assert body["same_content"] is False
    assert any(
        c["section"] == "Strings"
        and c["field"] == "modules per string"
        and (c["before"], c["after"]) == ("12", "10")
        for c in body["changes"]
    ), body["changes"]
    same = owner.get(compare, params={"base": a, "other": a}).json()
    assert same["same_content"] is True
    assert same["changes"] == []
    assert s["qa_checker"].get(compare, params={"base": a, "other": b}).status_code == 200

    # Packages of another organisation are never found.
    other = team(inline, "issue-compare-other.example.com")
    ready(other)
    foreign = str(other["owner"].get(urls(other)["packages"]).json()[0]["id"])
    assert owner.get(compare, params={"base": a, "other": foreign}).status_code == 404
    assert other["owner"].get(compare, params={"base": a, "other": b}).status_code == 404


def test_issue_records_are_locked_in_the_database(
    inline: ApiHarness, api_settings: Settings
) -> None:
    s = team(inline, "issue-lock.example.com")
    approve(s)
    assert issue(s["approving_engineer"], s).status_code == 202
    engine = create_engine(api_settings.database_url.get_secret_value())
    statements = [
        "UPDATE document_packages SET issue_purpose = 'A' WHERE package_kind = 'issue'",
        "UPDATE document_packages SET status = 'failed' WHERE package_kind = 'issue'",
        "DELETE FROM document_packages WHERE package_kind = 'issue'",
        "UPDATE generated_documents SET issue_status = 'draft'",
        "UPDATE design_revisions SET status = 'approved' WHERE status = 'issued'",
    ]
    try:
        for sql in statements:
            with engine.begin() as conn, pytest.raises(DBAPIError):
                conn.execute(text(sql))
    finally:
        engine.dispose()


def test_failed_issue_render_can_be_retried_with_the_same_purpose(
    inline: ApiHarness, monkeypatch: pytest.MonkeyPatch
) -> None:
    from azra_api.documents import jobs

    s = team(inline, "issue-retry.example.com")
    ae: Api = s["approving_engineer"]
    approve(s)
    real = jobs.render_package

    def broken(*args: Any, **kwargs: Any) -> None:
        raise jobs.JobFailedError("render_error", "Synthetic render failure.")

    monkeypatch.setattr(jobs, "render_package", broken)
    failed = issue(ae, s, "D")
    assert failed.status_code == 202, failed.text
    state = failed.json()
    assert state["revision_status"] == "issued"  # the decision stands
    assert state["issue_packages"][0]["status"] == "failed"
    assert state["can_retry"] is True
    assert state["blockers"] == []

    monkeypatch.setattr(jobs, "render_package", real)
    assert issue(ae, s, "A").status_code == 409  # a retry keeps the purpose
    retried = issue(ae, s, "D")
    assert retried.status_code == 202, retried.text
    state = retried.json()
    assert [p["status"] for p in state["issue_packages"]] == ["ready", "failed"]
    assert state["can_retry"] is False
