"""Internal QA review: submit, checklist, findings, independent sign-off, locks (Sprint 8).

# SYNTHETIC TEST FIXTURE — not design data. The design comes from the synthetic fixtures in
# test_calculations and is not engineering guidance.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.exc import DBAPIError

from azra_api.core.config import Settings
from azra_api.reviews.checklist import BASELINE_ITEMS, BASELINE_NAME

from .conftest import Api, ApiHarness
from .synthetic_files import PDF_BYTES
from .test_calculations import add_string, setup


@pytest.fixture
def inline(harness_factory: Callable[[Settings], ApiHarness], api_settings: Settings) -> ApiHarness:
    return harness_factory(api_settings.model_copy(update={"job_backend": "inline"}))


def team(h: ApiHarness, domain: str) -> dict[str, Any]:
    """Owner plus a designer, a checker and an approving engineer."""
    s = setup(h, f"owner@{domain}")
    owner: Api = s["owner"]
    for role in ("design_engineer", "qa_checker", "approving_engineer", "cad_designer"):
        api, _ = h.invite_and_join(owner, s["org"], f"{role}@{domain}", role)
        s[role] = api
    members = owner.get(f"/api/v1/organizations/{s['org']}/members").json()
    s["ids"] = {m["role"]: m["user_id"] for m in members}
    s["review"] = f"{s['rbase']}/review"
    return s


def ready(s: dict[str, Any]) -> None:
    designer: Api = s["design_engineer"]
    assert add_string(s["owner"], s).status_code == 201
    pkg = designer.post(f"{s['rbase']}/document-packages")
    assert pkg.status_code == 202, pkg.text
    assert pkg.json()["status"] == "ready"


def submit(s: dict[str, Any]) -> Any:
    return s["design_engineer"].post(f"{s['review']}/submit", json={"note": "Ready for check"})


def pass_all(s: dict[str, Any], state: dict[str, Any]) -> dict[str, Any]:
    checker: Api = s["qa_checker"]
    review = state["reviews"][0]
    for item in review["items"]:
        r = checker.put(
            f"{s['review']}/{review['id']}/items/{item['id']}",
            json={"result": "NOT APPLICABLE", "note": "Synthetic test"},
        )
        assert r.status_code == 200, r.text
        state = r.json()
    return state


def sign(api: Api, s: dict[str, Any], review_id: str, kind: str, decision: str, **kw: Any) -> Any:
    body = {"review_type": kind, "decision": decision, "confirm": True, **kw}
    return api.post(f"{s['review']}/{review_id}/signoffs", json=body)


def test_full_review_to_approval(inline: ApiHarness) -> None:
    s = team(inline, "rev-full.example.com")
    state = s["design_engineer"].get(s["review"]).json()
    assert state["revision_status"] == "draft"
    assert "Generate a draft document package first" in state["submit_blockers"][0]

    ready(s)
    r = submit(s)
    assert r.status_code == 201, r.text
    state = r.json()
    assert state["revision_status"] == "in_review"
    review = state["reviews"][0]
    assert (review["review_number"], review["status"], review["package_number"]) == (
        1,
        "in_check",
        1,
    )
    assert review["template_name"] == BASELINE_NAME
    assert [i["title"] for i in review["items"]] == [t for _, t in BASELINE_ITEMS]
    assert {i["result"] for i in review["items"]} == {"NOT CHECKED"}
    assert "Internal engineering review record" not in state["check_statement"]
    assert "not a permit, interconnection or authority approval" in state["check_statement"]

    # The revision is frozen while it is reviewed.
    assert add_string(s["owner"], s, mppt_number=2).status_code == 409
    assert s["owner"].post(f"{s['rbase']}/calculations/pv-strings").status_code == 409
    new_rev = s["owner"].post(s["base"], json={"revision_reason": "x", "change_source": "client"})
    assert new_rev.status_code == 409
    assert submit(s).status_code == 409

    # Check sign-off is refused until every item is checked and findings are closed.
    checker: Api = s["qa_checker"]
    refused = sign(checker, s, review["id"], "check", "approved")
    assert refused.status_code == 409
    assert "NOT CHECKED" in refused.json()["detail"]

    finding = checker.post(
        f"{s['review']}/{review['id']}/findings",
        json={
            "category": "sld_matches_data",
            "severity": "major",
            "description": "Cable label differs from the schedule.",
            "location": {"document": "PRJ-SLD", "field": "AC feeder"},
            "assigned_to": s["ids"]["design_engineer"],
            "due_date": "2026-12-20",
        },
    )
    assert finding.status_code == 201, finding.text
    f = finding.json()["findings"][0]
    assert (f["finding_number"], f["status"], f["category_title"]) == (
        1,
        "open",
        "SLD matches structured project data",
    )
    assert f["assigned_to"]["id"] == s["ids"]["design_engineer"]

    state = pass_all(s, finding.json())
    blocked = sign(checker, s, review["id"], "check", "approved")
    assert "1 finding(s) are not closed" in blocked.json()["detail"]

    fbase = f"{s['review']}/findings/{f['id']}"
    resolved = s["design_engineer"].post(f"{fbase}/resolve", json={"note": "Label corrected."})
    assert resolved.status_code == 200, resolved.text
    # The person who resolved it can't close it; a checker closes it.
    assert checker.post(f"{fbase}/close").status_code == 200
    assert checker.post(f"{fbase}/close").status_code == 409

    checked = sign(checker, s, review["id"], "check", "approved", comments="Checked.")
    assert checked.status_code == 201, checked.text
    state = checked.json()
    assert state["reviews"][0]["status"] == "checked"
    assert state["revision_status"] == "in_review"

    # The checker can't also approve; the owner (a management role) can't approve at all.
    approver: Api = s["approving_engineer"]
    assert sign(s["owner"], s, review["id"], "approval", "approved").status_code == 403
    assert sign(approver, s, review["id"], "approval", "approved", confirm=False).status_code == 422

    approved = sign(approver, s, review["id"], "approval", "approved")
    assert approved.status_code == 201, approved.text
    state = approved.json()
    assert state["revision_status"] == "approved"
    assert state["approved_by"]["id"] == s["ids"]["approving_engineer"]
    signoffs = state["reviews"][0]["signoffs"]
    assert [(x["review_type"], x["decision"]) for x in signoffs] == [
        ("check", "approved"),
        ("approval", "approved"),
    ]
    assert signoffs[1]["reviewer_role"] == "Approving Engineer"
    assert signoffs[1]["content_sha256"] == review["content_sha256"]

    # An approved revision can be followed by a new revision; the approval stays on record.
    nxt = s["owner"].post(s["base"], json={"revision_reason": "Client", "change_source": "client"})
    assert nxt.status_code == 201, nxt.text
    old = s["owner"].get(s["review"]).json()
    assert old["revision_status"] == "superseded"
    assert old["reviews"][0]["status"] == "approved"


def test_reject_returns_revision_to_draft_and_resubmit(inline: ApiHarness) -> None:
    s = team(inline, "rev-reject.example.com")
    ready(s)
    review = submit(s).json()["reviews"][0]
    checker: Api = s["qa_checker"]
    no_reason = sign(checker, s, review["id"], "check", "rejected")
    assert no_reason.status_code == 422
    rejected = sign(checker, s, review["id"], "check", "rejected", comments="Add string 2.")
    assert rejected.status_code == 201
    state = rejected.json()
    assert (state["revision_status"], state["reviews"][0]["status"]) == ("draft", "rejected")

    # Checklist results of a finished round are locked.
    item = review["items"][0]
    late = checker.put(f"{s['review']}/{review['id']}/items/{item['id']}", json={"result": "PASS"})
    assert late.status_code == 409

    # The design changes, so the old package no longer matches and resubmission is refused.
    assert add_string(s["owner"], s, mppt_number=2).status_code == 201
    stale = submit(s)
    assert stale.status_code == 409
    assert "changed after draft package 1" in stale.json()["detail"]
    s["design_engineer"].post(f"{s['rbase']}/document-packages")
    again = submit(s)
    assert again.status_code == 201
    assert [r["review_number"] for r in again.json()["reviews"]] == [2, 1]
    assert again.json()["reviews"][0]["package_number"] == 2


def test_independence_and_role_rules(inline: ApiHarness) -> None:
    s = team(inline, "rev-indep.example.com")
    ready(s)
    # An approving engineer may check, but not a round they submitted themselves.
    approver: Api = s["approving_engineer"]
    assert approver.post(f"{s['review']}/submit", json={}).status_code == 403  # can't submit
    review = submit(s).json()["reviews"][0]
    item = review["items"][0]
    url = f"{s['review']}/{review['id']}/items/{item['id']}"
    assert s["design_engineer"].put(url, json={"result": "PASS"}).status_code == 403
    assert s["cad_designer"].put(url, json={"result": "PASS"}).status_code == 403
    no_note = s["qa_checker"].put(url, json={"result": "WARNING"})
    assert no_note.status_code == 422
    assert "note" in no_note.json()["detail"]

    # Evidence must be a file of this project.
    files = f"/api/v1/organizations/{s['org']}/projects/{s['project']['id']}/files"
    owner_up = s["qa_checker"].upload(
        files, "evidence.pdf", PDF_BYTES, data={"category": "qa_evidence"}
    )
    assert owner_up.status_code == 201, owner_up.text
    good = s["qa_checker"].put(
        url, json={"result": "PASS", "evidence_file_id": owner_up.json()["id"]}
    )
    assert good.status_code == 200
    bad = s["qa_checker"].put(url, json={"result": "PASS", "evidence_file_id": s["project"]["id"]})
    assert bad.status_code == 422

    # Findings: category must be on the checklist; assignee must be on the team.
    furl = f"{s['review']}/{review['id']}/findings"
    body = {"category": "nope", "severity": "minor", "description": "Something small."}
    assert s["qa_checker"].post(furl, json=body).status_code == 422
    body["category"] = "datasheets"
    body["assigned_to"] = s["project"]["id"]
    assert s["qa_checker"].post(furl, json=body).status_code == 422
    body.pop("assigned_to")
    created = s["qa_checker"].post(furl, json=body).json()["findings"][0]
    # A reviewer can reopen a resolved finding; closed findings can't change.
    fbase = f"{s['review']}/findings/{created['id']}"
    assert s["qa_checker"].post(f"{fbase}/resolve", json={"note": "x"}).status_code == 403
    s["cad_designer"].post(f"{fbase}/resolve", json={"note": "Datasheet attached."})
    reopened = s["qa_checker"].post(f"{fbase}/reopen").json()["findings"][0]
    assert (reopened["status"], reopened["resolution_note"]) == ("open", "")


def test_signoff_refused_when_project_changes_during_review(inline: ApiHarness) -> None:
    s = team(inline, "rev-drift.example.com")
    ready(s)
    state = pass_all(s, submit(s).json())
    review = state["reviews"][0]
    sign(s["qa_checker"], s, review["id"], "check", "approved")
    # A project-level change (not locked by the revision) changes what the package shows.
    project_url = f"/api/v1/organizations/{s['org']}/projects/{s['project']['id']}"
    changed = s["owner"].patch(project_url, json={"name": "Renamed synthetic"})
    assert changed.status_code == 200, changed.text
    refused = sign(s["approving_engineer"], s, review["id"], "approval", "approved")
    assert refused.status_code == 409
    assert "changed after this review was submitted" in refused.json()["detail"]
    # Rejecting is still possible, and returns the revision to the design team.
    out = sign(s["approving_engineer"], s, review["id"], "approval", "rejected", comments="Redo")
    assert out.json()["revision_status"] == "draft"


def test_templates(inline: ApiHarness) -> None:
    s = team(inline, "rev-tpl.example.com")
    url = f"/api/v1/organizations/{s['org']}/qa/checklist-templates"
    listed = s["qa_checker"].get(url).json()
    assert [t["name"] for t in listed] == [BASELINE_NAME]
    body = {"name": "Short", "items": [{"key": "inputs", "title": "Inputs checked"}]}
    assert s["qa_checker"].post(url, json=body).status_code == 403
    dup = {"name": "Short", "items": [{"key": "a1", "title": "One"}, {"key": "a1", "title": "Two"}]}
    assert s["owner"].post(url, json=dup).status_code == 422
    first = s["owner"].post(url, json=body).json()
    second = s["owner"].post(url, json=body).json()
    assert (first["version"], second["version"]) == (1, 2)
    retired = s["owner"].post(f"{url}/{first['id']}/retire").json()
    assert retired["status"] == "retired"

    ready(s)
    refused = s["design_engineer"].post(f"{s['review']}/submit", json={"template_id": first["id"]})
    assert refused.status_code == 422
    ok = s["design_engineer"].post(f"{s['review']}/submit", json={"template_id": second["id"]})
    assert ok.status_code == 201
    review = ok.json()["reviews"][0]
    assert (review["template_name"], review["template_version"]) == ("Short", 2)
    assert [i["item_key"] for i in review["items"]] == ["inputs"]


def test_tenant_isolation_and_client_roles(inline: ApiHarness) -> None:
    s = team(inline, "rev-iso.example.com")
    ready(s)
    submit(s)
    other, _ = inline.signup("owner@rev-other.example.com", "Other")
    assert other.get(s["review"]).status_code == 404
    client, _ = inline.invite_and_join(
        s["owner"], s["org"], "client@rev-iso.example.com", "client_admin"
    )
    assert client.get(s["review"]).status_code == 403


def test_review_records_are_locked_in_the_database(
    inline: ApiHarness, api_settings: Settings
) -> None:
    s = team(inline, "rev-lock.example.com")
    ready(s)
    state = pass_all(s, submit(s).json())
    review = state["reviews"][0]
    sign(s["qa_checker"], s, review["id"], "check", "rejected", comments="Redo")
    engine = create_engine(api_settings.database_url.get_secret_value())
    statements = [
        "UPDATE review_signoffs SET decision = 'approved'",
        "DELETE FROM review_signoffs",
        "UPDATE qa_reviews SET status = 'approved'",
        "UPDATE qa_checklist_items SET result = 'PASS'",
        "UPDATE qa_checklist_templates SET items = '[]'::jsonb",
        "DELETE FROM qa_checklist_templates",
    ]
    try:
        for sql in statements:
            with engine.begin() as conn, pytest.raises(DBAPIError):
                conn.execute(text(sql))
    finally:
        engine.dispose()
