"""Plain numbers and plain-language audit entries (polish).

# SYNTHETIC TEST FIXTURE — not design data
"""

from __future__ import annotations

import re

from .conftest import ApiHarness


def test_numbers_come_back_without_storage_padding(harness: ApiHarness) -> None:
    owner, me = harness.signup("owner@polish.example.com", "Polish Org")
    org = me["memberships"][0]["organization"]["id"]
    made = owner.post(
        f"/api/v1/organizations/{org}/projects",
        json={
            "name": "Synthetic",
            "project_type": "rooftop_pv",
            "country_code": "IN",
            "currency": "INR",
            "unit_system": "metric",
        },
    )
    assert made.status_code == 201, made.text
    url = f"/api/v1/organizations/{org}/projects/{made.json()['id']}"
    patched = owner.patch(
        url,
        json={
            "service_voltage_v": "415",
            "frequency_hz": "50",
            "latitude": "18.5204",
            "longitude": "73.8567",
        },
    )
    assert patched.status_code == 200, patched.text
    got = owner.get(url).json()
    assert (got["service_voltage_v"], got["frequency_hz"]) == ("415", "50")
    assert (got["latitude"], got["longitude"]) == ("18.5204", "73.8567")


def test_audit_log_reads_as_sentences(harness: ApiHarness) -> None:
    owner, me = harness.signup("owner@audit-words.example.com", "Audit Org")
    org = me["memberships"][0]["organization"]["id"]
    owner.post(
        f"/api/v1/organizations/{org}/invitations",
        json={"email": "eng@audit-words.example.com", "role": "design_engineer"},
    )
    owner.post(
        f"/api/v1/organizations/{org}/projects",
        json={
            "name": "Synthetic",
            "project_type": "rooftop_pv",
            "country_code": "IN",
            "currency": "INR",
            "unit_system": "metric",
        },
    )
    events = owner.get(f"/api/v1/organizations/{org}/audit-logs").json()
    by_type = {e["event_type"]: e for e in events}
    invited = by_type["member.invited"]
    assert invited["summary"] == "Person invited"
    assert invited["detail_lines"] == ["Role: Design Engineer"]
    assert invited["actor_name"]
    created = by_type["project.created"]
    assert created["summary"].startswith("Project PRJ-0001 created")
    uuid_like = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-")
    for e in events:
        for line in e["detail_lines"]:
            assert not uuid_like.search(line), line
            assert "{" not in line
