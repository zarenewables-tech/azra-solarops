"""Clients and contacts API.

# SYNTHETIC TEST FIXTURE — not design data. Company and contact names are invented.
"""

from __future__ import annotations

from .conftest import ApiHarness


def _org(me: dict[str, object]) -> str:
    return me["memberships"][0]["organization"]["id"]  # type: ignore[index, no-any-return]


def test_create_list_update_client_with_contacts(harness: ApiHarness) -> None:
    owner, me = harness.signup("owner@clients.example.com", "Clients Org")
    org = _org(me)
    r = owner.post(
        f"/api/v1/organizations/{org}/clients",
        json={
            "company_name": "  Synthetic Foods Pvt Ltd  ",
            "country": "IN",
            "tax_reference": "SYNTHETIC-TAX-REF",
            "contacts": [
                {"name": "Priya", "email": "Priya@Example.com", "is_primary": True},
                {"name": "Ravi", "phone": "+91 00000 00000"},
            ],
        },
    )
    assert r.status_code == 201, r.text
    client = r.json()
    assert client["company_name"] == "Synthetic Foods Pvt Ltd"
    assert [c["name"] for c in client["contacts"]] == ["Priya", "Ravi"]
    assert client["contacts"][0]["email"] == "priya@example.com"
    assert client["project_count"] == 0

    listing = owner.get(f"/api/v1/organizations/{org}/clients").json()
    assert len(listing) == 1
    assert listing[0]["primary_contact"]["name"] == "Priya"

    assert owner.get(f"/api/v1/organizations/{org}/clients?q=foods").json()[0]["id"] == client["id"]
    assert owner.get(f"/api/v1/organizations/{org}/clients?q=%25").json() == []

    r = owner.patch(
        f"/api/v1/organizations/{org}/clients/{client['id']}",
        json={"status": "archived", "notes": "Synthetic note"},
    )
    assert r.status_code == 200
    assert r.json()["status"] == "archived"
    assert owner.get(f"/api/v1/organizations/{org}/clients").json() == []
    assert len(owner.get(f"/api/v1/organizations/{org}/clients?include_archived=true").json()) == 1

    events = [e["event_type"] for e in owner.get(f"/api/v1/organizations/{org}/audit-logs").json()]
    assert "client.created" in events
    assert "client.updated" in events


def test_only_one_primary_contact(harness: ApiHarness) -> None:
    owner, me = harness.signup("owner@primary.example.com", "Primary Org")
    org = _org(me)
    r = owner.post(
        f"/api/v1/organizations/{org}/clients",
        json={
            "company_name": "Two Primaries",
            "contacts": [{"name": "A", "is_primary": True}, {"name": "B", "is_primary": True}],
        },
    )
    assert r.status_code == 422

    client = owner.post(
        f"/api/v1/organizations/{org}/clients",
        json={"company_name": "Synthetic Client", "contacts": [{"name": "A", "is_primary": True}]},
    ).json()
    base = f"/api/v1/organizations/{org}/clients/{client['id']}/contacts"
    b = owner.post(base, json={"name": "B", "is_primary": True}).json()
    contacts = owner.get(f"/api/v1/organizations/{org}/clients/{client['id']}").json()["contacts"]
    assert {c["name"]: c["is_primary"] for c in contacts} == {"A": False, "B": True}

    a_id = next(c["id"] for c in contacts if c["name"] == "A")
    r = owner.patch(f"{base}/{a_id}", json={"is_primary": True, "designation": "Plant head"})
    assert r.status_code == 200
    assert r.json()["designation"] == "Plant head"
    contacts = owner.get(f"/api/v1/organizations/{org}/clients/{client['id']}").json()["contacts"]
    assert {c["name"]: c["is_primary"] for c in contacts} == {"A": True, "B": False}

    assert owner.delete(f"{base}/{b['id']}").status_code == 204
    assert owner.delete(f"{base}/{b['id']}").status_code == 404


def test_client_validation(harness: ApiHarness) -> None:
    owner, me = harness.signup("owner@valid.example.com", "Valid Org")
    org = _org(me)
    for body in (
        {"company_name": ""},
        {"company_name": "X", "country": "india"},
        {"company_name": "X", "contacts": [{"name": "A", "email": "not-an-email"}]},
    ):
        assert owner.post(f"/api/v1/organizations/{org}/clients", json=body).status_code == 422


def test_client_permissions(harness: ApiHarness) -> None:
    owner, me = harness.signup("owner@perm.example.com", "Perm Org")
    org = _org(me)
    client = owner.post(
        f"/api/v1/organizations/{org}/clients", json={"company_name": "Synthetic"}
    ).json()
    cad, _ = harness.invite_and_join(owner, org, "cad@perm.example.com", "cad_designer")
    viewer, _ = harness.invite_and_join(owner, org, "viewer@perm.example.com", "client_viewer")
    sales, _ = harness.invite_and_join(owner, org, "sales@perm.example.com", "sales_estimator")

    # Internal roles can read; only managers can change.
    assert cad.get(f"/api/v1/organizations/{org}/clients").status_code == 200
    assert (
        cad.post(f"/api/v1/organizations/{org}/clients", json={"company_name": "X"}).status_code
        == 403
    )
    assert (
        cad.patch(
            f"/api/v1/organizations/{org}/clients/{client['id']}", json={"notes": "x"}
        ).status_code
        == 403
    )
    # Client-portal roles see no client records until the portal (Sprint 8).
    assert viewer.get(f"/api/v1/organizations/{org}/clients").status_code == 403
    assert (
        sales.post(f"/api/v1/organizations/{org}/clients", json={"company_name": "Y"}).status_code
        == 201
    )


def test_database_allows_only_one_primary_contact(
    harness: ApiHarness, api_settings: object
) -> None:
    """Defence in depth for concurrent requests: the database itself refuses a second primary."""
    import pytest
    from sqlalchemy import create_engine, text
    from sqlalchemy.exc import IntegrityError

    owner, me = harness.signup("owner@dbprimary.example.com", "DB Primary Org")
    org = _org(me)
    client = owner.post(
        f"/api/v1/organizations/{org}/clients",
        json={"company_name": "Synthetic", "contacts": [{"name": "A", "is_primary": True}]},
    ).json()
    engine = create_engine(api_settings.database_url.get_secret_value())  # type: ignore[attr-defined]
    try:
        with (
            pytest.raises(IntegrityError, match="uq_client_contacts_one_primary"),
            engine.begin() as conn,
        ):
            conn.execute(
                text(
                    "INSERT INTO client_contacts (id, organization_id, client_id, name, is_primary,"
                    " notification_preferences) VALUES (gen_random_uuid(), :org, :client, 'B',"
                    " true, '{}')"
                ),
                {"org": org, "client": client["id"]},
            )
    finally:
        engine.dispose()
