"""Error monitoring, job monitoring, alerts and the backup/restore drill (Sprint 10 part 2).

# SYNTHETIC TEST FIXTURE — not design data. Organisations, users, jobs and errors below exercise
# the software only.
"""

from __future__ import annotations

import os
import uuid
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
from sqlalchemy import create_engine, text

from azra_api.core.config import Settings
from azra_api.dashboards import service as dashboard_service
from azra_api.documents import jobs
from azra_api.ops import backup

from .conftest import Api, ApiHarness
from .synthetic_files import PDF_BYTES
from .test_calculations import setup as calc_setup
from .test_reviews import inline
from .test_rules import _set_admin

__all__ = ["inline"]

MON = "/api/v1/admin/monitoring"
SECRET_LOOKING = "synthetic-message-that-must-not-be-stored"  # noqa: S105 - not a secret


def _admin(h: ApiHarness, settings: Settings, domain: str) -> Api:
    admin, _ = h.signup(f"admin@{domain}", "Azra Platform")
    _set_admin(settings, f"admin@{domain}")
    return admin


def _sql(settings: Settings, statement: str, **params: Any) -> Any:
    engine = create_engine(settings.database_url.get_secret_value())
    try:
        with engine.begin() as conn:
            result = conn.execute(text(statement), params)
            return result.fetchall() if result.returns_rows else None
    finally:
        engine.dispose()


def _boom(*_: Any, **__: Any) -> Any:
    raise RuntimeError(SECRET_LOOKING)


def test_unhandled_errors_are_grouped_redacted_and_resolvable(
    inline: ApiHarness, api_settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    admin = _admin(inline, api_settings, "mon-errors.example.com")
    owner, me = inline.signup("owner@mon-errors.example.com", "Synthetic EPC")
    org = me["memberships"][0]["organization"]["id"]
    monkeypatch.setattr(dashboard_service, "dashboard", _boom)
    for _ in range(2):
        r = owner.get(f"/api/v1/organizations/{org}/dashboard")
        assert r.status_code == 500
        assert SECRET_LOOKING not in r.text

    overview = admin.get(MON)
    assert overview.status_code == 200, overview.text
    body = overview.json()
    [group] = body["open_errors"]
    assert group["route"] == "GET /organizations/{org_id}/dashboard"
    assert group["exception_type"] == "builtins.RuntimeError"
    assert group["occurrences"] == 2
    assert group["source"] == "api"
    assert group["location"].startswith("azra_api.dashboards.router:get_dashboard:")
    assert SECRET_LOOKING not in overview.text
    assert body["healthy"] is False
    assert any(p["key"].startswith("error:") for p in body["problems"])

    url = f"{MON}/errors/{group['id']}/resolve"
    assert admin.post(url, json={"note": "x"}).status_code == 422
    done = admin.post(url, json={"note": "Synthetic fix deployed"})
    assert done.status_code == 200, done.text
    assert admin.post(url, json={"note": "Synthetic fix deployed"}).status_code == 409
    assert admin.get(MON).json()["open_errors"] == []

    # The same error again reopens the group.
    owner.get(f"/api/v1/organizations/{org}/dashboard")
    [again] = admin.get(MON).json()["open_errors"]
    assert (again["id"], again["occurrences"]) == (group["id"], 3)

    # Only platform admins see system health.
    assert owner.get(MON).status_code == 403
    assert owner.post(url, json={"note": "Synthetic"}).status_code == 403
    assert owner.post(f"{MON}/run-checks").status_code == 403


def test_job_failures_are_recorded_and_alerted_once(
    inline: ApiHarness, api_settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    admin = _admin(inline, api_settings, "mon-jobs.example.com")
    monkeypatch.setattr(jobs, "render_pdf", _boom)
    s = calc_setup(inline, "owner@mon-jobs.example.com")
    pkg = s["owner"].post(f"{s['rbase']}/document-packages").json()
    assert pkg["status"] == "failed"

    body = admin.get(MON).json()
    assert [j["error_code"] for j in body["failed_jobs"]] == ["render_error"]
    assert body["jobs_last_24h"]["failed"] == 1
    [group] = body["open_errors"]
    assert (group["source"], group["route"]) == ("job", "job document_package")
    assert body["queue"]["backend"] == "inline"
    assert body["alert_recipients"] == 1  # the platform admin, as no ALERT_EMAILS is set

    inline.outbox.clear()
    first = admin.post(f"{MON}/run-checks")
    assert first.status_code == 200, first.text
    assert len(first.json()["sent"]) == 2  # the failed job and the error group
    [mail] = [m for m in inline.outbox if m.to == "admin@mon-jobs.example.com"]
    assert "2 problem(s) need attention" in mail.subject
    assert "render_error" in mail.text
    assert SECRET_LOOKING not in mail.text

    # Events are sent once, not on every check.
    inline.outbox.clear()
    assert admin.post(f"{MON}/run-checks").json()["sent"] == []
    assert inline.outbox == []


def test_undelivered_alerts_are_retried(
    inline: ApiHarness, api_settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    admin = _admin(inline, api_settings, "mon-retry.example.com")
    monkeypatch.setattr(jobs, "render_pdf", _boom)
    s = calc_setup(inline, "owner@mon-retry.example.com")
    assert s["owner"].post(f"{s['rbase']}/document-packages").json()["status"] == "failed"

    mailer = inline.app.state.mailer
    monkeypatch.setattr(mailer, "send", lambda _email: False)
    failed = admin.post(f"{MON}/run-checks").json()
    assert failed["sent"] == []
    assert failed["delivery_failed"] is True
    assert admin.get(MON).json()["alerts"] == []

    monkeypatch.undo()
    retried = admin.post(f"{MON}/run-checks").json()
    assert len(retried["sent"]) == 2
    assert retried["delivery_failed"] is False


def test_stuck_jobs_repeat_and_clear(inline: ApiHarness, api_settings: Settings) -> None:
    admin = _admin(inline, api_settings, "mon-stuck.example.com")
    _owner, me = inline.signup("owner@mon-stuck.example.com", "Synthetic EPC")
    org = me["memberships"][0]["organization"]["id"]
    job_id = str(uuid.uuid4())
    old = datetime.now(UTC) - timedelta(hours=2)
    _sql(
        api_settings,
        "INSERT INTO background_jobs (id, organization_id, job_type, target_type, target_id, "
        "status, attempts, max_attempts, created_at, updated_at) VALUES (:id, :org, "
        "'document_package', 'document_package', :target, 'queued', 0, 3, :t, :t)",
        id=job_id,
        org=org,
        target=str(uuid.uuid4()),
        t=old,
    )
    body = admin.get(MON).json()
    assert [j["id"] for j in body["stuck_jobs"]] == [job_id]

    inline.outbox.clear()
    run = admin.post(f"{MON}/run-checks").json()
    assert run["sent"] == [f"job_stuck:{job_id}"]
    # A condition is not repeated before ALERT_REPEAT_MINUTES.
    assert admin.post(f"{MON}/run-checks").json()["sent"] == []
    # ... but is once that time has passed.
    _sql(
        api_settings,
        "UPDATE monitoring_alerts SET last_sent_at = :t WHERE alert_key = :k",
        t=old,
        k=f"job_stuck:{job_id}",
    )
    assert admin.post(f"{MON}/run-checks").json()["sent"] == [f"job_stuck:{job_id}"]

    _sql(api_settings, "UPDATE background_jobs SET status = 'succeeded' WHERE id = :id", id=job_id)
    inline.outbox.clear()
    cleared = admin.post(f"{MON}/run-checks").json()
    assert cleared["problems"] == []
    assert len(cleared["cleared"]) == 1
    assert any("problems cleared" in m.subject for m in inline.outbox)
    assert admin.get(MON).json()["healthy"] is True


def test_rq_backend_without_workers_is_a_problem(
    harness: ApiHarness, api_settings: Settings
) -> None:
    admin = _admin(harness, api_settings, "mon-rq.example.com")
    body = admin.get(MON).json()
    assert body["queue"]["backend"] == "rq"
    assert body["queue"]["reachable"] is True
    assert body["queue"]["workers"] == 0
    assert any(p["key"] == "workers:none" for p in body["problems"])


# ---- Backups ---------------------------------------------------------------------------------


def test_compare_facts_and_file_checks(tmp_path: Path) -> None:
    facts = {"alembic_version": "a", "row_counts": {"t": 1}, "triggers": ["t.protect"]}
    assert backup.compare_facts(facts, facts) == []
    problems = backup.compare_facts(
        facts, {"alembic_version": "b", "row_counts": {"t": 2, "u": 0}, "triggers": []}
    )
    assert len(problems) == 4
    (tmp_path / "k").write_bytes(b"synthetic")
    good = backup.sha256_file(tmp_path / "k")
    assert backup.verify_files([("k", good)], tmp_path) == []
    assert "changed" in backup.verify_files([("k", "0" * 64)], tmp_path)[0]
    assert "missing" in backup.verify_files([("gone", good)], tmp_path)[0]


def test_prune_keeps_recent_backups_only(tmp_path: Path) -> None:
    now = datetime(2026, 12, 9, tzinfo=UTC)
    for name in ("azra-backup-20261101T000000Z", "azra-backup-20261208T000000Z", "other"):
        (tmp_path / name).mkdir()
        (tmp_path / name / "manifest.json").write_text("{}")
    removed = backup.prune(tmp_path, keep_days=30, now=now)
    assert [p.name for p in removed] == ["azra-backup-20261101T000000Z"]
    assert sorted(p.name for p in tmp_path.iterdir()) == ["azra-backup-20261208T000000Z", "other"]


def test_libpq_url() -> None:
    url = backup.libpq_url("postgresql+psycopg://u:p@h:5432/db")
    assert url == "postgresql://u:p@h:5432/db"


@pytest.mark.skipif(
    not os.environ.get("AZRA_TEST_PG_DUMP"),
    reason="set AZRA_TEST_PG_DUMP and AZRA_TEST_PG_RESTORE to run the restore drill",
)
def test_restore_drill_round_trip(
    harness: ApiHarness, api_settings: Settings, tmp_path: Path
) -> None:
    owner, me = harness.signup("owner@mon-drill.example.com", "Synthetic EPC")
    org = me["memberships"][0]["organization"]["id"]
    project = owner.post(
        f"/api/v1/organizations/{org}/projects",
        json={
            "name": "Synthetic",
            "project_type": "rooftop_pv",
            "country_code": "IN",
            "currency": "INR",
            "unit_system": "metric",
        },
    ).json()
    up = owner.upload(
        f"/api/v1/organizations/{org}/projects/{project['id']}/files",
        "synthetic.pdf",
        PDF_BYTES,
        {"category": "site_survey"},
    )
    assert up.status_code == 201, up.text
    commands = backup.Commands.from_strings(
        os.environ["AZRA_TEST_PG_DUMP"], os.environ["AZRA_TEST_PG_RESTORE"]
    )
    files = Path(api_settings.file_storage_path)
    report = backup.drill(api_settings.database_url.get_secret_value(), files, tmp_path, commands)
    assert report.problems == []
    assert report.passed
    assert report.files == 1
    assert report.triggers > 10
    assert (report.backup_folder / "restore-drill.md").read_text().count("PASSED") == 1

    # A damaged file is caught.
    [stored] = [p for p in files.rglob("*") if p.is_file()]
    stored.write_bytes(b"tampered")
    bad = backup.drill(api_settings.database_url.get_secret_value(), files, tmp_path, commands)
    assert not bad.passed
    assert any("SHA-256 mismatch" in p for p in bad.problems)
