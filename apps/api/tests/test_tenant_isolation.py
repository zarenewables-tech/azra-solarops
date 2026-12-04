"""Sprint 1 done-criterion: two organisations are isolated at the API and service layers.

Organisation B's ids are used against organisation A's owner (and the reverse path forms).
Every attempt must answer 404 (not 403) so ids cannot be probed, and B must be unchanged.
File-layer isolation is added with file uploads in Sprint 2.
"""

from __future__ import annotations

from typing import Any

from .conftest import Api, ApiHarness


def _setup(harness: ApiHarness) -> dict[str, Any]:
    owner_a, me_a = harness.signup("owner@a.example.com", "Org A", country="IN")
    owner_b, me_b = harness.signup("owner@b.example.com", "Org B", country="US")
    org_a = me_a["memberships"][0]["organization"]["id"]
    org_b = me_b["memberships"][0]["organization"]["id"]
    harness.invite_and_join(owner_b, org_b, "eng@b.example.com", "design_engineer")
    owner_b.post(
        f"/api/v1/organizations/{org_b}/invitations",
        json={"email": "pending@b.example.com", "role": "cad_designer"},
    )
    members_b = owner_b.get(f"/api/v1/organizations/{org_b}/members").json()
    invites_b = owner_b.get(f"/api/v1/organizations/{org_b}/invitations").json()
    return {
        "owner_a": owner_a,
        "owner_b": owner_b,
        "org_a": org_a,
        "org_b": org_b,
        "b_member_id": next(
            m["membership_id"] for m in members_b if m["email"] == "eng@b.example.com"
        ),
        "b_invite_id": invites_b[0]["id"],
    }


def test_owner_of_a_cannot_reach_any_endpoint_of_b(harness: ApiHarness) -> None:
    s = _setup(harness)
    a: Api = s["owner_a"]
    b_base = f"/api/v1/organizations/{s['org_b']}"

    attempts = {
        "get org": a.get(b_base),
        "patch org": a.patch(b_base, json={"display_name": "pwned"}),
        "roles": a.get(f"{b_base}/roles"),
        "members": a.get(f"{b_base}/members"),
        "patch member": a.patch(f"{b_base}/members/{s['b_member_id']}", json={"role": "org_admin"}),
        "delete member": a.delete(f"{b_base}/members/{s['b_member_id']}"),
        "invitations": a.get(f"{b_base}/invitations"),
        "invite": a.post(
            f"{b_base}/invitations", json={"email": "spy@a.example.com", "role": "org_admin"}
        ),
        "revoke invite": a.delete(f"{b_base}/invitations/{s['b_invite_id']}"),
        "audit": a.get(f"{b_base}/audit-logs"),
    }

    assert {name: r.status_code for name, r in attempts.items()} == dict.fromkeys(attempts, 404)


def test_b_ids_through_a_path_are_not_found(harness: ApiHarness) -> None:
    """A's owner has full rights in A, but B's member/invitation ids must not resolve there."""
    s = _setup(harness)
    a: Api = s["owner_a"]
    a_base = f"/api/v1/organizations/{s['org_a']}"

    patch = a.patch(f"{a_base}/members/{s['b_member_id']}", json={"role": "client_viewer"})
    delete = a.delete(f"{a_base}/members/{s['b_member_id']}")
    revoke = a.delete(f"{a_base}/invitations/{s['b_invite_id']}")

    assert (patch.status_code, delete.status_code, revoke.status_code) == (404, 404, 404)


def test_b_is_unchanged_and_lists_do_not_leak(harness: ApiHarness) -> None:
    s = _setup(harness)
    a: Api = s["owner_a"]
    b: Api = s["owner_b"]
    a.patch(f"/api/v1/organizations/{s['org_b']}", json={"display_name": "pwned"})
    a.delete(f"/api/v1/organizations/{s['org_b']}/members/{s['b_member_id']}")

    org_b = b.get(f"/api/v1/organizations/{s['org_b']}").json()
    members_b = {m["email"] for m in b.get(f"/api/v1/organizations/{s['org_b']}/members").json()}
    members_a = {m["email"] for m in a.get(f"/api/v1/organizations/{s['org_a']}/members").json()}
    audit_a = a.get(f"/api/v1/organizations/{s['org_a']}/audit-logs").json()
    me_a = a.get("/api/v1/auth/me").json()

    assert org_b["display_name"] == "Org B"
    assert members_b == {"owner@b.example.com", "eng@b.example.com"}
    assert members_a == {"owner@a.example.com"}
    assert all("b.example.com" not in str(e) for e in audit_a)
    assert [m["organization"]["display_name"] for m in me_a["memberships"]] == ["Org A"]


def test_unknown_org_id_is_not_found_not_forbidden(harness: ApiHarness) -> None:
    s = _setup(harness)

    r = s["owner_a"].get("/api/v1/organizations/00000000-0000-4000-8000-000000000000")

    assert r.status_code == 404
