from __future__ import annotations

import uuid
from datetime import timedelta

import pytest
from sqlalchemy import text, update
from sqlalchemy.exc import DBAPIError

from azra_api.audit.models import AuditLog
from azra_api.core.clock import utcnow
from azra_api.identity.models import Invitation

from .conftest import STRONG_PASSWORD, ApiHarness


def _org_id(me: dict[str, object]) -> str:
    memberships = me["memberships"]
    assert isinstance(memberships, list)
    return str(memberships[0]["organization"]["id"])


def _members(api: object, org_id: str) -> dict[str, dict[str, object]]:
    r = api.get(f"/api/v1/organizations/{org_id}/members")  # type: ignore[attr-defined]
    assert r.status_code == 200, r.text
    return {m["email"]: m for m in r.json()}


def test_invite_new_person_creates_account_and_membership(harness: ApiHarness) -> None:
    owner, me = harness.signup("owner@sunrise.example.com", "Sunrise")
    org = _org_id(me)

    r = owner.post(
        f"/api/v1/organizations/{org}/invitations",
        json={"email": "Eng@Sunrise.example.com", "role": "design_engineer"},
    )
    assert r.status_code == 201, r.text
    assert r.json()["email_sent"] is True
    [email] = harness.outbox
    assert email.to == "eng@sunrise.example.com"
    assert "/invite?token=" in email.text

    anon = harness.new_client()
    token = harness.last_link_token("eng@sunrise.example.com")
    lookup = anon.get("/api/v1/invitations/lookup", params={"token": token})
    assert lookup.json() == {
        "organization_name": "Sunrise",
        "email": "eng@sunrise.example.com",
        "role": "design_engineer",
        "role_label": "Design Engineer",
        "account_exists": False,
    }
    missing = anon.post("/api/v1/invitations/accept", json={"token": token})
    assert missing.status_code == 422
    accepted = anon.post(
        "/api/v1/invitations/accept",
        json={"token": token, "full_name": "Ravi", "password": STRONG_PASSWORD},
    )
    assert accepted.status_code == 200
    assert accepted.json()["memberships"][0]["role"] == "design_engineer"
    assert anon.get("/api/v1/auth/me").status_code == 200  # signed in

    again = harness.new_client().post(
        "/api/v1/invitations/accept",
        json={"token": token, "full_name": "X", "password": STRONG_PASSWORD},
    )
    assert again.status_code == 400
    assert _members(owner, org)["eng@sunrise.example.com"]["role"] == "design_engineer"


def test_existing_account_must_be_signed_in_to_accept(harness: ApiHarness) -> None:
    owner_a, me_a = harness.signup("owner@a.example.com", "A")
    other, _ = harness.signup("pm@b.example.com", "B")
    org_a = _org_id(me_a)
    owner_a.post(
        f"/api/v1/organizations/{org_a}/invitations",
        json={"email": "pm@b.example.com", "role": "project_manager"},
    )
    token = harness.last_link_token("pm@b.example.com")

    stranger = harness.new_client().post(
        "/api/v1/invitations/accept",
        json={"token": token, "full_name": "Hijack", "password": STRONG_PASSWORD},
    )
    wrong_user = owner_a.post("/api/v1/invitations/accept", json={"token": token})
    right_user = other.post("/api/v1/invitations/accept", json={"token": token})

    assert stranger.status_code == 409
    assert wrong_user.status_code == 409
    assert right_user.status_code == 200
    assert {m["organization"]["display_name"] for m in right_user.json()["memberships"]} == {
        "A",
        "B",
    }


def test_reinvite_replaces_old_link_and_revoke_blocks_accept(harness: ApiHarness) -> None:
    owner, me = harness.signup("owner@a.example.com", "A")
    org = _org_id(me)
    owner.post(
        f"/api/v1/organizations/{org}/invitations",
        json={"email": "x@a.example.com", "role": "cad_designer"},
    )
    first = harness.last_link_token("x@a.example.com")
    r = owner.post(
        f"/api/v1/organizations/{org}/invitations",
        json={"email": "x@a.example.com", "role": "qa_checker"},
    )
    second_id = r.json()["id"]
    second = harness.last_link_token("x@a.example.com")

    pending = owner.get(f"/api/v1/organizations/{org}/invitations").json()
    assert [(p["email"], p["role"]) for p in pending] == [("x@a.example.com", "qa_checker")]
    assert (
        harness.new_client().get("/api/v1/invitations/lookup", params={"token": first}).status_code
        == 400
    )

    assert owner.delete(f"/api/v1/organizations/{org}/invitations/{second_id}").status_code == 204
    assert (
        harness.new_client().get("/api/v1/invitations/lookup", params={"token": second}).status_code
        == 400
    )


def test_expired_invitation_is_rejected(harness: ApiHarness) -> None:
    owner, me = harness.signup("owner@a.example.com", "A")
    owner.post(
        f"/api/v1/organizations/{_org_id(me)}/invitations",
        json={"email": "x@a.example.com", "role": "cad_designer"},
    )
    token = harness.last_link_token("x@a.example.com")
    with harness.app.state.session_factory() as db:
        db.execute(update(Invitation).values(expires_at=utcnow() - timedelta(seconds=1)))
        db.commit()

    assert (
        harness.new_client().get("/api/v1/invitations/lookup", params={"token": token}).status_code
        == 400
    )


def test_inviting_existing_member_conflicts(harness: ApiHarness) -> None:
    owner, me = harness.signup("owner@a.example.com", "A")

    r = owner.post(
        f"/api/v1/organizations/{_org_id(me)}/invitations",
        json={"email": "owner@a.example.com", "role": "org_admin"},
    )

    assert r.status_code == 409


@pytest.mark.parametrize(
    ("role", "expected"),
    [
        ("org_owner", {"org": 200, "update": 200, "members": 200, "invite": 201, "audit": 200}),
        ("org_admin", {"org": 200, "update": 200, "members": 200, "invite": 201, "audit": 200}),
        (
            "project_manager",
            {"org": 200, "update": 403, "members": 200, "invite": 403, "audit": 403},
        ),
        (
            "design_engineer",
            {"org": 200, "update": 403, "members": 200, "invite": 403, "audit": 403},
        ),
        ("qa_checker", {"org": 200, "update": 403, "members": 200, "invite": 403, "audit": 403}),
        ("client_admin", {"org": 200, "update": 403, "members": 403, "invite": 403, "audit": 403}),
        ("client_viewer", {"org": 200, "update": 403, "members": 403, "invite": 403, "audit": 403}),
        (
            "external_reviewer",
            {"org": 200, "update": 403, "members": 403, "invite": 403, "audit": 403},
        ),
    ],
)
def test_role_permissions_enforced_by_api(
    harness: ApiHarness, role: str, expected: dict[str, int]
) -> None:
    owner, me = harness.signup("owner@a.example.com", "A")
    org = _org_id(me)
    api, _ = (
        (owner, me)
        if role == "org_owner"
        else harness.invite_and_join(owner, org, f"{role}@a.example.com", role)
    )
    base = f"/api/v1/organizations/{org}"

    actual = {
        "org": api.get(base).status_code,
        "update": api.patch(base, json={"display_name": "A Renamed"}).status_code,
        "members": api.get(f"{base}/members").status_code,
        "invite": api.post(
            f"{base}/invitations", json={"email": "new@a.example.com", "role": "cad_designer"}
        ).status_code,
        "audit": api.get(f"{base}/audit-logs").status_code,
    }

    assert actual == expected


def test_admin_cannot_grant_or_change_owner(harness: ApiHarness) -> None:
    owner, me = harness.signup("owner@a.example.com", "A")
    org = _org_id(me)
    admin, _ = harness.invite_and_join(owner, org, "admin@a.example.com", "org_admin")
    eng, _ = harness.invite_and_join(owner, org, "eng@a.example.com", "design_engineer")
    members = _members(owner, org)
    base = f"/api/v1/organizations/{org}"

    grant = admin.patch(
        f"{base}/members/{members['eng@a.example.com']['membership_id']}",
        json={"role": "org_owner"},
    )
    invite_owner = admin.post(
        f"{base}/invitations", json={"email": "boss@a.example.com", "role": "org_owner"}
    )
    demote_owner = admin.patch(
        f"{base}/members/{members['owner@a.example.com']['membership_id']}",
        json={"role": "client_viewer"},
    )
    remove_owner = admin.delete(f"{base}/members/{members['owner@a.example.com']['membership_id']}")
    change_self = admin.patch(
        f"{base}/members/{members['admin@a.example.com']['membership_id']}",
        json={"role": "org_owner"},
    )
    ok = admin.patch(
        f"{base}/members/{members['eng@a.example.com']['membership_id']}",
        json={"role": "qa_checker"},
    )

    assert [
        grant.status_code,
        invite_owner.status_code,
        demote_owner.status_code,
        remove_owner.status_code,
        change_self.status_code,
    ] == [403] * 5
    assert ok.status_code == 200
    assert ok.json()["role"] == "qa_checker"
    assert eng.get(base).status_code == 200


def test_owner_can_appoint_second_owner_then_be_demoted_by_them(harness: ApiHarness) -> None:
    owner, me = harness.signup("owner@a.example.com", "A")
    org = _org_id(me)
    admin, _ = harness.invite_and_join(owner, org, "admin@a.example.com", "org_admin")
    members = _members(owner, org)
    base = f"/api/v1/organizations/{org}"

    promote = owner.patch(
        f"{base}/members/{members['admin@a.example.com']['membership_id']}",
        json={"role": "org_owner"},
    )
    demote = admin.patch(
        f"{base}/members/{members['owner@a.example.com']['membership_id']}",
        json={"role": "org_admin"},
    )

    assert (promote.status_code, demote.status_code) == (200, 200)


def test_suspended_or_removed_member_loses_access(harness: ApiHarness) -> None:
    owner, me = harness.signup("owner@a.example.com", "A")
    org = _org_id(me)
    eng, _ = harness.invite_and_join(owner, org, "eng@a.example.com", "design_engineer")
    pm, _ = harness.invite_and_join(owner, org, "pm@a.example.com", "project_manager")
    members = _members(owner, org)
    base = f"/api/v1/organizations/{org}"

    owner.patch(
        f"{base}/members/{members['eng@a.example.com']['membership_id']}",
        json={"status": "suspended"},
    )
    owner.delete(f"{base}/members/{members['pm@a.example.com']['membership_id']}")

    assert eng.get(base).status_code == 404
    assert pm.get(base).status_code == 404
    assert eng.get("/api/v1/auth/me").json()["memberships"] == []


def test_update_organization_and_audit_trail(harness: ApiHarness) -> None:
    owner, me = harness.signup("owner@a.example.com", "A")
    org = _org_id(me)
    base = f"/api/v1/organizations/{org}"

    bad_tz = owner.patch(base, json={"timezone": "Nowhere/Land"})
    bad_currency = owner.patch(base, json={"default_currency": "rupees"})
    r = owner.patch(base, json={"display_name": "Sunrise Solar", "default_unit_system": "imperial"})
    harness.invite_and_join(owner, org, "eng@a.example.com", "design_engineer")
    events = owner.get(f"{base}/audit-logs").json()

    assert (bad_tz.status_code, bad_currency.status_code) == (422, 422)
    assert r.json()["display_name"] == "Sunrise Solar"
    assert [e["event_type"] for e in events][:3] == [
        "member.joined",
        "member.invited",
        "organization.updated",
    ]
    assert events[-1]["event_type"] == "organization.created"
    assert events[2]["details"]["after"] == {
        "display_name": "Sunrise Solar",
        "default_unit_system": "imperial",
    }
    assert events[2]["actor_email"] == "owner@a.example.com"


def test_audit_log_rows_cannot_be_changed_or_deleted(harness: ApiHarness) -> None:
    harness.signup("owner@a.example.com", "A")
    engine = harness.app.state.db_engine

    for statement in ("UPDATE audit_logs SET event_type = 'tampered'", "DELETE FROM audit_logs"):
        with pytest.raises(DBAPIError, match="append-only"), engine.begin() as conn:
            conn.execute(text(statement))


def test_audit_pagination_does_not_skip_events_with_equal_timestamps(harness: ApiHarness) -> None:
    owner, me = harness.signup("owner@a.example.com", "A")
    org = _org_id(me)
    same_time = utcnow()
    with harness.app.state.session_factory() as db:
        for i in range(5):
            db.add(
                AuditLog(
                    organization_id=uuid.UUID(org),
                    event_type=f"test.event_{i}",
                    details={},
                    created_at=same_time,
                )
            )
        db.commit()

    seen: list[str] = []
    before: str | None = None
    while True:
        params = {"limit": 2, **({"before": before} if before else {})}
        page = owner.get(f"/api/v1/organizations/{org}/audit-logs", params=params).json()
        if not page:
            break
        seen.extend(e["id"] for e in page)
        before = page[-1]["id"]

    assert len(seen) == len(set(seen)) == 6  # 5 inserted + organization.created
