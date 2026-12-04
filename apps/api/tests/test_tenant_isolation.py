"""Sprint 1 done-criterion: two organisations are isolated at the API and service layers.

Organisation B's ids are used against organisation A's owner (and the reverse path forms).
Every attempt must answer 404 (not 403) so ids cannot be probed, and B must be unchanged.
Sprint 2 extends this to clients, contacts, projects, authority data, activity and files.
"""

from __future__ import annotations

from typing import Any

from .conftest import Api, ApiHarness
from .synthetic_files import PDF_BYTES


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


# ---- Sprint 2: clients, projects and files -----------------------------------------------


def _setup_projects(harness: ApiHarness) -> dict[str, Any]:
    s = _setup(harness)
    b: Api = s["owner_b"]
    a: Api = s["owner_a"]
    b_base = f"/api/v1/organizations/{s['org_b']}"
    client = b.post(
        f"{b_base}/clients",
        json={"company_name": "B Client", "contacts": [{"name": "B Contact"}]},
    ).json()
    project = b.post(
        f"{b_base}/projects",
        json={
            "name": "B Project",
            "project_type": "rooftop_pv",
            "country_code": "US",
            "currency": "USD",
            "unit_system": "imperial",
            "client_id": client["id"],
        },
    ).json()
    file = b.upload(
        f"{b_base}/projects/{project['id']}/files", "b.pdf", PDF_BYTES, {"category": "site_plan"}
    ).json()
    a_project = a.post(
        f"/api/v1/organizations/{s['org_a']}/projects",
        json={
            "name": "A Project",
            "project_type": "rooftop_pv",
            "country_code": "IN",
            "currency": "INR",
            "unit_system": "metric",
        },
    ).json()
    return {
        **s,
        "b_client": client["id"],
        "b_contact": client["contacts"][0]["id"],
        "b_project": project["id"],
        "b_file": file["id"],
        "a_project": a_project["id"],
    }


def test_a_cannot_reach_b_clients_projects_or_files(harness: ApiHarness) -> None:
    s = _setup_projects(harness)
    a: Api = s["owner_a"]
    b_base = f"/api/v1/organizations/{s['org_b']}"
    bp = f"{b_base}/projects/{s['b_project']}"
    attempts = {
        "list clients": a.get(f"{b_base}/clients"),
        "get client": a.get(f"{b_base}/clients/{s['b_client']}"),
        "patch client": a.patch(f"{b_base}/clients/{s['b_client']}", json={"notes": "x"}),
        "add contact": a.post(f"{b_base}/clients/{s['b_client']}/contacts", json={"name": "x"}),
        "list projects": a.get(f"{b_base}/projects"),
        "export": a.get(f"{b_base}/projects/export.csv"),
        "create project": a.post(
            f"{b_base}/projects",
            json={
                "name": "x",
                "project_type": "rooftop_pv",
                "country_code": "US",
                "currency": "USD",
                "unit_system": "imperial",
            },
        ),
        "get project": a.get(bp),
        "patch project": a.patch(bp, json={"name": "pwned"}),
        "authority": a.put(f"{bp}/authority", json={"us": {"county": "x"}}),
        "acknowledge": a.post(f"{bp}/authority/acknowledge-unverified", json={"confirm": True}),
        "deliverables": a.put(f"{bp}/deliverables", json={"deliverables": []}),
        "intake": a.post(f"{bp}/intake/validate"),
        "status": a.post(f"{bp}/status", json={"status": "on_hold"}),
        "activity": a.get(f"{bp}/activity"),
        "list files": a.get(f"{bp}/files"),
        "upload": a.upload(f"{bp}/files", "x.pdf", PDF_BYTES, {"category": "other"}),
        "download": a.get(f"{bp}/files/{s['b_file']}/download"),
    }
    assert {k: r.status_code for k, r in attempts.items()} == dict.fromkeys(attempts, 404)


def test_b_resource_ids_through_a_paths_are_not_found(harness: ApiHarness) -> None:
    s = _setup_projects(harness)
    a: Api = s["owner_a"]
    a_base = f"/api/v1/organizations/{s['org_a']}"
    ap = f"{a_base}/projects/{s['a_project']}"
    attempts = {
        "client": a.get(f"{a_base}/clients/{s['b_client']}"),
        "patch client": a.patch(f"{a_base}/clients/{s['b_client']}", json={"notes": "x"}),
        "contact": a.patch(
            f"{a_base}/clients/{s['b_client']}/contacts/{s['b_contact']}", json={"name": "x"}
        ),
        "project": a.get(f"{a_base}/projects/{s['b_project']}"),
        "patch project": a.patch(f"{a_base}/projects/{s['b_project']}", json={"name": "x"}),
        "b project files": a.get(f"{a_base}/projects/{s['b_project']}/files"),
        "b file via a project": a.get(f"{ap}/files/{s['b_file']}/download"),
        "supersede b file": a.upload(
            f"{ap}/files",
            "x.pdf",
            PDF_BYTES,
            {"category": "other", "supersedes_file_id": s["b_file"]},
        ),
    }
    assert {k: r.status_code for k, r in attempts.items()} == dict.fromkeys(attempts, 404)

    # B's client and B's file cannot be linked into A's project.
    assert a.patch(ap, json={"client_id": s["b_client"]}).status_code == 422
    r = a.patch(ap, json={"equipment_intake": {"module": {"datasheet_file_id": s["b_file"]}}})
    assert r.status_code == 422


def test_b_project_data_unchanged_and_not_listed_to_a(harness: ApiHarness) -> None:
    s = _setup_projects(harness)
    a: Api = s["owner_a"]
    b: Api = s["owner_b"]
    b_base = f"/api/v1/organizations/{s['org_b']}"
    a.patch(f"{b_base}/projects/{s['b_project']}", json={"name": "pwned"})

    project = b.get(f"{b_base}/projects/{s['b_project']}").json()
    assert project["name"] == "B Project"
    assert project["client"]["company_name"] == "B Client"
    assert b.get(f"{b_base}/projects/{s['b_project']}/files/{s['b_file']}/download").content == (
        PDF_BYTES
    )

    a_base = f"/api/v1/organizations/{s['org_a']}"
    a_projects = a.get(f"{a_base}/projects").json()
    assert [p["name"] for p in a_projects["items"]] == ["A Project"]
    assert a.get(f"{a_base}/projects?q=B%20Project").json()["total"] == 0
    assert a.get(f"{a_base}/clients").json() == []
    assert "B Project" not in a.get(f"{a_base}/projects/export.csv").text
