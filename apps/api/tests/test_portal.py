"""Client users, sharing approved packages, the client portal, comments and client decisions
(Sprint 8 part 2, ADR 0013).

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
from .synthetic_files import PDF_BYTES
from .test_reviews import inline, pass_all, ready, sign, submit, team

__all__ = ["inline"]


def approved_project(h: ApiHarness, domain: str) -> dict[str, Any]:
    """A project of client "Synthetic Client A" whose revision R0 is internally approved, with
    a client admin and a client viewer of that client."""
    s = team(h, domain)
    owner: Api = s["owner"]
    org_base = f"/api/v1/organizations/{s['org']}"
    # SYNTHETIC TEST FIXTURE — not design data
    client = owner.post(f"{org_base}/clients", json={"company_name": "Synthetic Client A"})
    assert client.status_code == 201, client.text
    s["client_id"] = client.json()["id"]
    pid = s["project"]["id"]
    linked = owner.patch(f"{org_base}/projects/{pid}", json={"client_id": s["client_id"]})
    assert linked.status_code == 200, linked.text
    s["client_admin"], _ = h.invite_and_join(
        owner, s["org"], f"ca@{domain}", "client_admin", s["client_id"]
    )
    s["client_viewer"], _ = h.invite_and_join(
        owner, s["org"], f"cv@{domain}", "client_viewer", s["client_id"]
    )
    s["shares"] = f"{org_base}/projects/{pid}/client-reviews"
    s["portal"] = f"{org_base}/portal/projects"
    s["pportal"] = f"{s['portal']}/{pid}"
    return s


def approve(s: dict[str, Any]) -> None:
    ready(s)
    state = pass_all(s, submit(s).json())
    review = state["reviews"][0]
    assert sign(s["qa_checker"], s, review["id"], "check", "approved").status_code == 201
    done = sign(s["approving_engineer"], s, review["id"], "approval", "approved")
    assert done.status_code == 201, done.text


def share(s: dict[str, Any], api: Api | None = None) -> Any:
    return (api or s["owner"]).post(
        s["shares"], json={"design_revision_id": s["r0"]["id"], "message": "Please review."}
    )


def decide(api: Api, s: dict[str, Any], review_id: str, **body: Any) -> Any:
    return api.post(f"{s['pportal']}/reviews/{review_id}/decision", json=body)


def test_share_review_comment_and_accept(inline: ApiHarness) -> None:
    s = approved_project(inline, "portal-full.example.com")
    owner: Api = s["owner"]
    ca: Api = s["client_admin"]
    cv: Api = s["client_viewer"]

    # Nothing is visible to the client before a package is shared.
    assert ca.get(s["portal"]).json() == []
    assert ca.get(s["pportal"]).status_code == 404

    # Only an internally approved revision can be shared.
    ready(s)
    state = owner.get(s["shares"]).json()
    assert state["client"]["company_name"] == "Synthetic Client A"
    assert state["client_user_count"] == 2
    assert any("approved in internal review" in b for b in state["share_blockers"])
    assert state["shareable_revisions"] == []
    assert share(s).status_code == 409

    state_rev = pass_all(s, submit(s).json())
    review = state_rev["reviews"][0]
    sign(s["qa_checker"], s, review["id"], "check", "approved")
    sign(s["approving_engineer"], s, review["id"], "approval", "approved")

    # Designers can't share; owners, admins and project managers can.
    assert share(s, s["design_engineer"]).status_code == 403
    shared = share(s)
    assert shared.status_code == 201, shared.text
    body = shared.json()
    cr = body["reviews"][0]
    assert (cr["status"], cr["revision_code"], cr["package_number"]) == ("open", "R0", 1)
    assert cr["documents"], "the shared package lists its documents"
    assert "not a permit" in body["notice"]
    assert share(s).status_code == 409  # one open review per project
    sent = {e.to for e in inline.outbox if "ready for your review" in e.subject}
    assert sent == {"ca@portal-full.example.com", "cv@portal-full.example.com"}

    # The client sees the project and the shared documents, and can download them.
    listed = ca.get(s["portal"]).json()
    assert [p["id"] for p in listed] == [s["project"]["id"]]
    assert listed[0]["awaiting_decision"] is True
    detail = ca.get(s["pportal"]).json()
    assert detail["client"]["company_name"] == "Synthetic Client A"
    assert "not a permit" in detail["decision_statements"]["accepted"]
    doc = detail["reviews"][0]["documents"][0]
    dl = cv.get(f"{s['pportal']}/files/{doc['file_id']}/download")
    assert dl.status_code == 200
    assert dl.content.startswith(b"%PDF")

    # Client users never reach the internal project APIs or other project files.
    project_url = f"/api/v1/organizations/{s['org']}/projects/{s['project']['id']}"
    assert ca.get(project_url).status_code == 403
    assert ca.get(s["shares"]).status_code == 403
    upload = owner.upload(
        f"{project_url}/files", "site.pdf", PDF_BYTES, data={"category": "site_plan"}
    )
    assert upload.status_code == 201, upload.text
    hidden = upload.json()["id"]
    assert cv.get(f"{s['pportal']}/files/{hidden}/download").status_code == 404

    # Comments: the viewer reads only; the client admin comments.
    rid = cr["id"]
    comment_url = f"{s['pportal']}/reviews/{rid}/comments"
    assert cv.post(comment_url, json={"text": "Hello"}).status_code == 403
    c1 = ca.post(
        comment_url,
        json={
            "text": "Please check the inverter tag.",
            "location": "Sheet 2",
            "document_id": doc["id"],
        },
    )
    assert c1.status_code == 201, c1.text
    client_comment = c1.json()["reviews"][0]["comments"][0]
    assert (client_comment["author_side"], client_comment["location"]) == ("client", "Sheet 2")
    bad_doc = ca.post(comment_url, json={"text": "x", "document_id": s["project"]["id"]})
    assert bad_doc.status_code == 422

    team_url = f"{s['shares']}/{rid}/comments"
    note = s["design_engineer"].post(
        team_url, json={"text": "Internal: confirm with site team.", "visibility": "internal"}
    )
    assert note.status_code == 201, note.text
    reply = s["design_engineer"].post(
        team_url,
        json={"text": "Tag corrected in the next revision.", "reply_to_id": client_comment["id"]},
    )
    assert reply.status_code == 201
    assert s["qa_checker"].post(team_url, json={"text": "x"}).status_code == 403

    client_view = ca.get(s["pportal"]).json()["reviews"][0]["comments"]
    assert [c["text"] for c in client_view] == [
        "Please check the inverter tag.",
        "Tag corrected in the next revision.",
    ]
    team_view = owner.get(s["shares"]).json()["reviews"][0]
    assert len(team_view["comments"]) == 3
    assert team_view["open_comment_count"] == 3
    resolved = s["design_engineer"].post(f"{team_url}/{client_comment['id']}/resolve")
    assert resolved.status_code == 200
    assert resolved.json()["reviews"][0]["open_comment_count"] == 2
    assert (
        s["design_engineer"].post(f"{team_url}/{client_comment['id']}/resolve").status_code == 409
    )

    # Decision: the viewer can't decide; the statement must be confirmed.
    assert decide(cv, s, rid, decision="accepted", confirm_statement=True).status_code == 403
    assert decide(ca, s, rid, decision="accepted", confirm_statement=False).status_code == 422
    assert (
        decide(ca, s, rid, decision="changes_requested", confirm_statement=True).status_code == 422
    )
    accepted = decide(ca, s, rid, decision="accepted", comment="OK", confirm_statement=True)
    assert accepted.status_code == 200, accepted.text
    final = accepted.json()["reviews"][0]
    assert final["status"] == "accepted"
    assert final["decided_by_name"] == "Member"
    assert "not a permit" in final["decision_statement"]
    assert decide(ca, s, rid, decision="accepted", confirm_statement=True).status_code == 409
    assert ca.post(comment_url, json={"text": "Late"}).status_code == 409
    assert any("Client decision" in e.subject for e in inline.outbox)

    # The internal revision stays approved; the client decision is not an issue or a permit.
    assert owner.get(s["review"]).json()["revision_status"] == "approved"
    activity = owner.get(f"{project_url}/activity").json()
    assert any(a["event_type"] == "client_review.accepted" for a in activity)


def test_request_changes_and_withdraw(inline: ApiHarness) -> None:
    s = approved_project(inline, "portal-changes.example.com")
    approve(s)
    rid = share(s).json()["reviews"][0]["id"]
    ca: Api = s["client_admin"]
    changes = decide(
        ca,
        s,
        rid,
        decision="changes_requested",
        comment="Move the inverter to the north wall.",
        confirm_statement=True,
    )
    assert changes.status_code == 200, changes.text
    assert changes.json()["reviews"][0]["status"] == "changes_requested"
    state = s["owner"].get(s["shares"]).json()
    assert state["shareable_revisions"] == []
    assert "No revision is ready to share" in state["share_blockers"][0]
    # The same package can't be shared again; a decided review can't be withdrawn.
    assert share(s).status_code == 409
    assert (
        s["owner"].post(f"{s['shares']}/{rid}/withdraw", json={"reason": "x" * 5}).status_code
        == 409
    )


def test_withdrawn_share_disappears_from_the_portal(inline: ApiHarness) -> None:
    s = approved_project(inline, "portal-withdraw.example.com")
    approve(s)
    rid = share(s).json()["reviews"][0]["id"]
    pm, _ = inline.invite_and_join(
        s["owner"], s["org"], "pm@portal-withdraw.example.com", "project_manager"
    )
    gone = pm.post(f"{s['shares']}/{rid}/withdraw", json={"reason": "Wrong package"})
    assert gone.status_code == 200, gone.text
    assert gone.json()["reviews"][0]["status"] == "withdrawn"
    assert s["client_admin"].get(s["portal"]).json() == []
    assert s["client_admin"].get(s["pportal"]).status_code == 404
    # After a withdrawal the package can be shared again.
    again = share(s, pm)
    assert again.status_code == 201, again.text
    assert [r["review_number"] for r in again.json()["reviews"]] == [2, 1]
    assert [r["review_number"] for r in s["client_admin"].get(s["pportal"]).json()["reviews"]] == [
        2
    ]


def test_clients_are_isolated(inline: ApiHarness) -> None:
    s = approved_project(inline, "portal-iso.example.com")
    approve(s)
    rid = share(s).json()["reviews"][0]["id"]
    doc = s["client_admin"].get(s["pportal"]).json()["reviews"][0]["documents"][0]

    # A client user of another client company of the same organisation sees nothing.
    other, _ = inline.invite_and_join(
        s["owner"], s["org"], "other@portal-iso.example.com", "client_admin"
    )
    assert other.get(s["portal"]).json() == []
    assert other.get(s["pportal"]).status_code == 404
    assert other.get(f"{s['pportal']}/files/{doc['file_id']}/download").status_code == 404
    assert (
        other.post(f"{s['pportal']}/reviews/{rid}/comments", json={"text": "x"}).status_code == 404
    )

    # Internal users don't use the portal; other organisations can't reach it at all.
    assert s["owner"].get(s["portal"]).status_code == 403
    stranger, _ = inline.signup("owner@portal-stranger.example.com", "Stranger")
    assert stranger.get(s["portal"]).status_code == 404
    assert stranger.get(s["shares"]).status_code == 404

    # Re-linking the project to another client hides earlier shares from the first client.
    org_base = f"/api/v1/organizations/{s['org']}"
    # SYNTHETIC TEST FIXTURE — not design data
    b = s["owner"].post(f"{org_base}/clients", json={"company_name": "Synthetic Client B"}).json()
    s["owner"].patch(f"{org_base}/projects/{s['project']['id']}", json={"client_id": b["id"]})
    assert s["client_admin"].get(s["portal"]).json() == []


def test_client_user_invitations_need_a_client(inline: ApiHarness) -> None:
    s = approved_project(inline, "portal-invite.example.com")
    owner: Api = s["owner"]
    base = f"/api/v1/organizations/{s['org']}"
    invite = f"{base}/invitations"

    no_client = owner.post(invite, json={"email": "a@x.example.com", "role": "client_viewer"})
    assert no_client.status_code == 422
    internal_with_client = owner.post(
        invite,
        json={"email": "b@x.example.com", "role": "design_engineer", "client_id": s["client_id"]},
    )
    assert internal_with_client.status_code == 422
    stranger, me = inline.signup("owner@portal-invite-other.example.com", "Other")
    other_org = me["memberships"][0]["organization"]["id"]
    # SYNTHETIC TEST FIXTURE — not design data
    foreign = stranger.post(
        f"/api/v1/organizations/{other_org}/clients", json={"company_name": "Foreign"}
    ).json()
    cross = owner.post(
        invite,
        json={"email": "c@x.example.com", "role": "client_admin", "client_id": foreign["id"]},
    )
    assert cross.status_code == 422

    ok = owner.post(
        invite,
        json={"email": "d@x.example.com", "role": "client_admin", "client_id": s["client_id"]},
    )
    assert ok.status_code == 201
    assert ok.json()["client_id"] == s["client_id"]
    assert "for Synthetic Client A" in inline.outbox[-1].text

    members = {m["email"]: m for m in owner.get(f"{base}/members").json()}
    viewer = members["cv@portal-invite.example.com"]
    assert viewer["client_id"] == s["client_id"]
    url = f"{base}/members/{viewer['membership_id']}"
    assert owner.patch(url, json={"role": "design_engineer"}).status_code == 409
    promoted = owner.patch(url, json={"role": "client_admin"})
    assert promoted.status_code == 200
    assert promoted.json()["client_id"] == s["client_id"]
    engineer = members["design_engineer@portal-invite.example.com"]
    to_client = owner.patch(
        f"{base}/members/{engineer['membership_id']}", json={"role": "client_viewer"}
    )
    assert to_client.status_code == 409

    me_view = s["client_viewer"].get("/api/v1/auth/me").json()
    assert me_view["memberships"][0]["client_id"] == s["client_id"]


def test_client_review_records_are_locked_in_the_database(
    inline: ApiHarness, api_settings: Settings
) -> None:
    s = approved_project(inline, "portal-lock.example.com")
    approve(s)
    rid = share(s).json()["reviews"][0]["id"]
    s["client_admin"].post(f"{s['pportal']}/reviews/{rid}/comments", json={"text": "First"})
    decide(s["client_admin"], s, rid, decision="accepted", confirm_statement=True)
    engine = create_engine(api_settings.database_url.get_secret_value())
    statements = [
        "UPDATE client_reviews SET status = 'open'",
        "DELETE FROM client_reviews",
        "UPDATE comments SET comment_text = 'Edited'",
        "DELETE FROM comments",
        "UPDATE organization_memberships SET client_id = NULL WHERE role = 'client_admin'",
        "UPDATE organization_memberships SET client_id = "
        "(SELECT id FROM clients LIMIT 1) WHERE role = 'design_engineer'",
    ]
    try:
        for sql in statements:
            with engine.begin() as conn, pytest.raises(DBAPIError):
                conn.execute(text(sql))
        # Resolving a comment is still allowed.
        with engine.begin() as conn:
            conn.execute(text("UPDATE comments SET status = 'resolved'"))
    finally:
        engine.dispose()


def test_disabled_client_users_get_no_share_email(
    inline: ApiHarness, api_settings: Settings
) -> None:
    s = approved_project(inline, "portal-disabled.example.com")
    approve(s)
    engine = create_engine(api_settings.database_url.get_secret_value())
    try:
        with engine.begin() as conn:
            conn.execute(
                text("UPDATE users SET status = 'disabled' WHERE email_normalized = :e"),
                {"e": "cv@portal-disabled.example.com"},
            )
    finally:
        engine.dispose()
    assert share(s).status_code == 201
    sent = {e.to for e in inline.outbox if "ready for your review" in e.subject}
    assert sent == {"ca@portal-disabled.example.com"}
