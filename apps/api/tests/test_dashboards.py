"""Team assignment, main dashboard, team workload and analytics (Sprint 10 part 1, ADR 0018).

# SYNTHETIC TEST FIXTURE — not design data. Projects, people, dates and designs below exercise
# the software only and are not engineering guidance.
"""

from __future__ import annotations

import uuid
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from typing import Any

from sqlalchemy import create_engine, text

from azra_api.core.config import Settings
from azra_api.dashboards import metrics

from .conftest import Api, ApiHarness
from .test_issue import issue
from .test_portal import approve
from .test_projects import _new_project
from .test_reviews import inline, ready, submit, team

__all__ = ["inline"]


# ---- Pure helpers --------------------------------------------------------------------------


def test_duration_stats_and_percent() -> None:
    assert metrics.duration_stats([]) == metrics.DurationStats(0, None, None, None)
    odd = metrics.duration_stats([Decimal("3"), Decimal("1"), Decimal("2.25")])
    assert (odd.count, odd.median_days, odd.mean_days, odd.max_days) == (
        3,
        Decimal("2.3"),
        Decimal("2.1"),
        Decimal("3.0"),
    )
    even = metrics.duration_stats([Decimal("1"), Decimal("4")])
    assert even.median_days == Decimal("2.5")
    assert metrics.percent(1, 3) == Decimal("33.3")
    assert metrics.percent(0, 0) is None


def test_month_keys_cross_year_and_days_between() -> None:
    assert metrics.month_keys(date(2026, 2, 14), 4) == [
        date(2025, 11, 1),
        date(2025, 12, 1),
        date(2026, 1, 1),
        date(2026, 2, 1),
    ]
    assert metrics.add_months(date(2026, 12, 31), 1) == date(2027, 1, 1)
    start = datetime(2026, 1, 1, tzinfo=UTC)
    assert metrics.days_between(start, start + timedelta(hours=36)) == Decimal("1.5")
    assert metrics.days_between(start, start - timedelta(days=1)) == Decimal("0.0")


# ---- Team assignment -----------------------------------------------------------------------


def _team_url(s: dict[str, Any], project_id: str | None = None) -> str:
    return f"/api/v1/organizations/{s['org']}/projects/{project_id or s['project']['id']}/team"


def assign(s: dict[str, Any], project_id: str | None = None, api: Api | None = None) -> Any:
    return (api or s["owner"]).put(
        _team_url(s, project_id),
        json={
            "project_manager_id": s["ids"]["org_owner"],
            "design_engineer_id": s["ids"]["design_engineer"],
            "qa_checker_id": s["ids"]["qa_checker"],
        },
    )


def test_team_assignment_rules(inline: ApiHarness) -> None:
    s = team(inline, "dash-team.example.com")
    owner: Api = s["owner"]
    ids = s["ids"]
    r = assign(s)
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["design_engineer"]["id"] == ids["design_engineer"]
    assert body["qa_checker"]["id"] == ids["qa_checker"]
    assert body["project_manager"]["id"] == ids["org_owner"]

    activity = owner.get(f"/api/v1/organizations/{s['org']}/projects/{s['project']['id']}/activity")
    assert any(a["event_type"] == "project.team_updated" for a in activity.json())

    url = _team_url(s)
    # The engineer needs design rights and the checker needs QA-check rights.
    assert owner.put(url, json={"design_engineer_id": ids["cad_designer"]}).status_code == 422
    assert owner.put(url, json={"qa_checker_id": ids["design_engineer"]}).status_code == 422
    assert owner.put(url, json={"qa_checker_id": str(uuid.uuid4())}).status_code == 422
    other, other_me = inline.signup("owner@dash-other.example.com", "Other Org")
    stranger = other_me["user"]["id"]
    assert owner.put(url, json={"design_engineer_id": stranger}).status_code == 422
    assert owner.put(url, json={"bogus": 1}).status_code == 422
    # Only management roles plan the team; other organisations see nothing.
    assert assign(s, api=s["design_engineer"]).status_code == 403
    assert assign(s, api=other).status_code in (403, 404)

    cleared = owner.put(url, json={})
    assert cleared.status_code == 200
    assert cleared.json()["design_engineer"] is None


# ---- Main dashboard ------------------------------------------------------------------------


def test_dashboard_my_work_qa_queue_and_overdue(inline: ApiHarness) -> None:
    s = team(inline, "dash-main.example.com")
    owner: Api = s["owner"]
    designer: Api = s["design_engineer"]
    checker: Api = s["qa_checker"]
    dash = f"/api/v1/organizations/{s['org']}/dashboard"

    empty = designer.get(dash)
    assert empty.status_code == 200, empty.text
    assert empty.json()["my_projects"] == []
    assert empty.json()["qa_queue"] == []

    assert assign(s).status_code == 200
    yesterday = (datetime.now(UTC).date() - timedelta(days=2)).isoformat()
    patched = owner.patch(
        f"/api/v1/organizations/{s['org']}/projects/{s['project']['id']}",
        json={"due_date": yesterday},
    )
    assert patched.status_code == 200, patched.text

    ready(s)
    assert submit(s).status_code == 201
    review = checker.get(s["review"]).json()["reviews"][0]
    finding = checker.post(
        f"{s['review']}/{review['id']}/findings",
        json={
            "category": review["items"][0]["item_key"],
            "severity": "major",
            "description": "Synthetic finding",
            "assigned_to": s["ids"]["design_engineer"],
        },
    )
    assert finding.status_code == 201, finding.text

    mine = designer.get(dash).json()
    [project] = mine["my_projects"]
    assert project["roles"] == ["design_engineer"]
    assert project["overdue"] is True
    assert mine["overdue_total"] == 1
    assert [f["severity"] for f in mine["my_findings"]] == ["major"]
    [queued] = mine["qa_queue"]
    assert queued["waiting_for"] == "check"
    # The designer submitted the round, so cannot check it.
    assert queued["you_can_act"] is False
    assert queued["assigned_checker"]
    assert mine["usage"]["credits_used"] is None  # designers can't read billing
    assert mine["usage"]["packages_generated"] >= 1
    assert {c["status"] for c in mine["stage_counts"]} == {s["project"]["status"]}
    assert mine["recent_activity"]

    as_checker = checker.get(dash).json()
    assert as_checker["qa_queue"][0]["you_can_act"] is True
    assert as_checker["my_projects"][0]["roles"] == ["qa_checker"]
    assert isinstance(owner.get(dash).json()["usage"]["credits_used"], int)


def test_dashboard_is_internal_only(inline: ApiHarness) -> None:
    s = team(inline, "dash-client.example.com")
    owner: Api = s["owner"]
    client = owner.post(
        f"/api/v1/organizations/{s['org']}/clients", json={"company_name": "Synthetic Client"}
    ).json()
    client_admin, _ = inline.invite_and_join(
        owner, s["org"], "buyer@dash-client.example.com", "client_admin", client_id=client["id"]
    )
    base = f"/api/v1/organizations/{s['org']}"
    for path in ("/dashboard", "/workload", "/analytics"):
        assert client_admin.get(base + path).status_code == 403, path


# ---- Workload ------------------------------------------------------------------------------


def test_workload_capacity_and_unassigned(inline: ApiHarness, api_settings: Settings) -> None:
    s = team(inline, "dash-load.example.com")
    owner: Api = s["owner"]
    base = f"/api/v1/organizations/{s['org']}"
    assert assign(s).status_code == 200
    second = _new_project(owner, s["org"])

    load = owner.get(f"{base}/workload")
    assert load.status_code == 200, load.text
    body = load.json()
    by_role = {m["role"]: m for m in body["members"]}
    designer = by_role["design_engineer"]
    assert (designer["designing"], designer["active_projects"]) == (1, 1)
    assert designer["over_capacity"] is None  # no capacity set: nothing assumed
    assert by_role["org_owner"]["managing"] == 1
    [unassigned] = body["unassigned"]
    assert unassigned["id"] == second["id"]
    assert unassigned["missing"] == ["project_manager", "design_engineer", "qa_checker"]

    url = f"{base}/workload/members/{designer['membership_id']}"
    updated = owner.put(
        url, json={"skills": [" Rooftop PV ", "rooftop pv", "BESS"], "capacity_active_projects": 1}
    )
    assert updated.status_code == 200, updated.text
    row = next(m for m in updated.json()["members"] if m["role"] == "design_engineer")
    assert row["skills"] == ["Rooftop PV", "BESS"]
    assert row["over_capacity"] is False

    r = owner.put(
        _team_url(s, second["id"]), json={"design_engineer_id": s["ids"]["design_engineer"]}
    )
    assert r.status_code == 200, r.text
    row = next(
        m for m in owner.get(f"{base}/workload").json()["members"] if m["role"] == "design_engineer"
    )
    assert (row["active_projects"], row["over_capacity"]) == (2, True)

    assert owner.put(url, json={"capacity_active_projects": 0}).status_code == 422
    assert owner.put(url, json={"skills": ["x" * 61]}).status_code == 422
    assert owner.put(f"{base}/workload/members/{uuid.uuid4()}", json={}).status_code == 404
    # Engineers can't see everyone's workload or edit it.
    assert s["design_engineer"].get(f"{base}/workload").status_code == 403
    assert s["design_engineer"].put(url, json={}).status_code == 403

    # A suspended assignee counts as missing, so the project shows up as needing someone.
    suspended = owner.patch(
        f"{base}/members/{designer['membership_id']}", json={"status": "suspended"}
    )
    assert suspended.status_code == 200, suspended.text
    gaps = {p["id"]: p["missing"] for p in owner.get(f"{base}/workload").json()["unassigned"]}
    assert gaps[s["project"]["id"]] == ["design_engineer"]
    assert gaps[second["id"]] == ["project_manager", "design_engineer", "qa_checker"]

    engine = create_engine(api_settings.database_url.get_secret_value())
    try:
        with engine.connect() as conn:
            audited = conn.execute(
                text("SELECT count(*) FROM audit_logs WHERE event_type = 'member.workload_updated'")
            ).scalar_one()
    finally:
        engine.dispose()
    assert audited == 1


# ---- Analytics -----------------------------------------------------------------------------


def test_analytics_turnaround_qa_and_revisions(inline: ApiHarness, api_settings: Settings) -> None:
    s = team(inline, "dash-analytics.example.com")
    owner: Api = s["owner"]
    base = f"/api/v1/organizations/{s['org']}"

    before = owner.get(f"{base}/analytics").json()
    assert before["intake_to_delivery"] == {
        "count": 0,
        "median_days": None,
        "mean_days": None,
        "max_days": None,
    }
    assert before["qa"]["first_pass_percent"] is None
    assert len(before["months"]) == 6
    assert any("Engineering hours" in n for n in before["not_tracked"])

    approve(s)
    assert issue(s["approving_engineer"], s).status_code == 202

    # Synthetic timeline: created 10 days ago, engineering started 8 days ago, delivered now.
    now = datetime.now(UTC)
    project_id = s["project"]["id"]
    engine = create_engine(api_settings.database_url.get_secret_value())
    try:
        with engine.begin() as conn:
            conn.execute(
                text("UPDATE projects SET created_at = :t WHERE id = :p"),
                {"t": now - timedelta(days=10), "p": project_id},
            )
            for to, moment in (
                ("engineering_in_progress", now - timedelta(days=8)),
                ("delivered", now - timedelta(minutes=1)),
            ):
                conn.execute(
                    text(
                        "INSERT INTO project_activity_events (id, organization_id, project_id, "
                        "event_type, summary, details, created_at) VALUES (:id, :o, :p, "
                        "'project.status_changed', 'Synthetic status change', "
                        "CAST(:d AS jsonb), :t)"
                    ),
                    {
                        "id": str(uuid.uuid4()),
                        "o": s["org"],
                        "p": project_id,
                        "d": f'{{"from": "x", "to": "{to}"}}',
                        "t": moment,
                    },
                )
            issued_at = conn.execute(
                text("SELECT issued_at FROM design_revisions WHERE project_id = :p"),
                {"p": project_id},
            ).scalar_one()
    finally:
        engine.dispose()

    r = owner.get(f"{base}/analytics", params={"months": 3})
    assert r.status_code == 200, r.text
    a = r.json()
    assert len(a["months"]) == 3
    assert a["intake_to_delivery"]["count"] == 1
    assert a["intake_to_delivery"]["median_days"] == "10"
    expected = metrics.days_between(now - timedelta(days=8), issued_at)
    assert Decimal(a["engineering_to_first_issue"]["median_days"]) == expected
    assert a["revisions"] == {"issued": 1, "reissues": 0, "reissue_percent": "0"}
    assert (a["qa"]["rounds_closed"], a["qa"]["approved"], a["qa"]["returned"]) == (1, 1, 0)
    assert a["qa"]["first_pass_percent"] == "100"  # noqa: S105 - a percentage, not a secret
    assert sum(m["projects_delivered"] for m in a["months"]) == 1
    assert sum(m["revisions_issued"] for m in a["months"]) == 1
    assert isinstance(a["credits_used"], int)

    assert owner.get(f"{base}/analytics", params={"months": 0}).status_code == 422
    assert owner.get(f"{base}/analytics", params={"months": 25}).status_code == 422
    assert s["qa_checker"].get(f"{base}/analytics").status_code == 403
