"""Draft document packages: snapshot, background rendering, immutability, permissions (Sprint 7).

# SYNTHETIC TEST FIXTURE — not design data. Equipment, strings and cable runs come from the
# synthetic fixtures in test_calculations and are not engineering guidance.
"""

from __future__ import annotations

import uuid
from collections.abc import Callable
from typing import Any

import pytest
from pydantic import SecretStr
from redis import Redis
from rq import Queue
from sqlalchemy import create_engine, text
from sqlalchemy.exc import DBAPIError

from azra_api.core.config import Settings
from azra_api.db.session import build_engine, build_session_factory
from azra_api.documents import jobs
from azra_api.files.storage import LocalFileStorage

from .conftest import Api, ApiHarness
from .synthetic_files import PDF_BYTES
from .test_calculations import add_string, setup

UNVERIFIED = "Engineering worksheet — jurisdiction compliance not verified"


@pytest.fixture
def inline(harness_factory: Callable[[Settings], ApiHarness], api_settings: Settings) -> ApiHarness:
    return harness_factory(api_settings.model_copy(update={"job_backend": "inline"}))


def generate(api: Api, s: dict[str, Any]) -> Any:
    return api.post(f"{s['rbase']}/document-packages")


def files_url(s: dict[str, Any]) -> str:
    return f"/api/v1/organizations/{s['org']}/projects/{s['project']['id']}/files"


def test_package_generates_documents_from_a_snapshot(inline: ApiHarness) -> None:
    s = setup(inline, "owner@docs.example.com")
    owner: Api = s["owner"]
    assert add_string(owner, s).status_code == 201
    assert owner.post(f"{s['rbase']}/calculations/pv-strings").status_code == 201

    r = generate(owner, s)
    assert r.status_code == 202, r.text
    pkg = r.json()
    assert (pkg["status"], pkg["package_number"], pkg["job"]["status"]) == (
        "ready",
        1,
        "succeeded",
    )
    numbers = [d["document_number"] for d in pkg["documents"]]
    project_number = s["project"]["project_number"]
    assert numbers == [
        f"{project_number}-IDX",
        f"{project_number}-SLD",
        f"{project_number}-EQS",
        f"{project_number}-STS",
        f"{project_number}-CBS",
        f"{project_number}-BOQ",
        f"{project_number}-CALC-PV-STRINGS",
    ]
    assert all(d["issue_status"] == "draft" and d["approved_by"] is None for d in pkg["documents"])
    # Missing data is visible, never silently assumed.
    assert UNVERIFIED in pkg["notices"]
    assert any("No rule pack is selected" in n for n in pkg["notices"])
    assert any("Cable calculation: no calculation run" in n for n in pkg["notices"])

    index = pkg["documents"][0]
    pdf = owner.get(f"{files_url(s)}/{index['file_id']}/download")
    assert pdf.status_code == 200
    assert pdf.content.startswith(b"%PDF")
    sld = pkg["documents"][1]
    dxf = owner.get(f"{files_url(s)}/{sld['dxf_file_id']}/download")
    assert dxf.status_code == 200
    assert b"SECTION" in dxf.content
    svg = owner.get(f"{files_url(s)}/{sld['svg_file_id']}/download")
    assert svg.content.startswith(b"<svg")
    assert b"<script" not in svg.content
    schedule = pkg["documents"][3]
    csv = owner.get(f"{files_url(s)}/{schedule['csv_file_id']}/download")
    assert csv.status_code == 200
    assert "Modules / string" in csv.content.decode("utf-8-sig")

    # Generated files stay out of the intake file list and cannot be uploaded by hand.
    assert owner.get(files_url(s)).json() == []
    upload = owner.upload(files_url(s), "x.pdf", PDF_BYTES, data={"category": "generated_document"})
    assert upload.status_code == 422

    # A second package gets the next number; the first is unchanged.
    second = generate(owner, s).json()
    assert second["package_number"] == 2
    listed = owner.get(f"{s['rbase']}/document-packages").json()
    assert [p["package_number"] for p in listed] == [2, 1]
    again = owner.get(f"{s['rbase']}/document-packages/{pkg['id']}").json()
    assert again["documents"] == pkg["documents"]
    assert again["input_sha256"] == pkg["input_sha256"]


def test_stale_run_is_flagged(inline: ApiHarness) -> None:
    s = setup(inline, "owner@docs-stale.example.com")
    owner: Api = s["owner"]
    add_string(owner, s)
    owner.post(f"{s['rbase']}/calculations/pv-strings")
    add_string(owner, s, mppt_number=2)  # the design changes after the run
    pkg = generate(owner, s).json()
    assert any("design changed after the run" in n for n in pkg["notices"])


def test_packages_are_immutable_in_the_database(inline: ApiHarness, api_settings: Settings) -> None:
    s = setup(inline, "owner@docs-lock.example.com")
    pkg = generate(s["owner"], s).json()
    engine = create_engine(api_settings.database_url.get_secret_value())
    try:
        with engine.begin() as conn, pytest.raises(DBAPIError, match="can no longer change"):
            conn.execute(
                text("UPDATE document_packages SET notices = '[]' WHERE id = :id"),
                {"id": pkg["id"]},
            )
        with engine.begin() as conn, pytest.raises(DBAPIError, match="append-only"):
            conn.execute(
                text("UPDATE generated_documents SET title = 'x' WHERE package_id = :id"),
                {"id": pkg["id"]},
            )
        with engine.begin() as conn, pytest.raises(DBAPIError, match="never deleted"):
            conn.execute(text("DELETE FROM document_packages WHERE id = :id"), {"id": pkg["id"]})
    finally:
        engine.dispose()


def test_worker_renders_a_queued_package(harness: ApiHarness, api_settings: Settings) -> None:
    s = setup(harness, "owner@docs-rq.example.com")
    pkg = generate(s["owner"], s).json()
    assert (pkg["status"], pkg["job"]["status"], pkg["documents"]) == ("generating", "queued", [])
    queue = Queue("documents", connection=Redis.from_url(api_settings.redis_url.get_secret_value()))
    assert pkg["job"]["id"] in queue.job_ids

    engine = build_engine(api_settings)
    try:
        factory = build_session_factory(engine)
        storage = LocalFileStorage(api_settings.file_storage_path)
        job_id = uuid.UUID(pkg["job"]["id"])
        assert jobs.execute(factory, storage, job_id).value == "succeeded"
        # Running it again (a duplicate delivery) changes nothing.
        assert jobs.execute(factory, storage, job_id).value == "succeeded"
    finally:
        engine.dispose()
    done = s["owner"].get(f"{s['rbase']}/document-packages/{pkg['id']}").json()
    assert (done["status"], len(done["documents"])) == ("ready", 6)


def test_unreachable_queue_fails_visibly(
    harness_factory: Callable[[Settings], ApiHarness], api_settings: Settings
) -> None:
    broken = harness_factory(
        api_settings.model_copy(update={"redis_url": SecretStr("redis://127.0.0.1:1/0")})
    )
    s = setup(broken, "owner@docs-down.example.com")
    pkg = generate(s["owner"], s).json()
    assert (pkg["status"], pkg["job"]["error_code"]) == ("failed", "queue_unavailable")
    assert "could not be reached" in pkg["failure_message"]


def test_render_failure_is_recorded(inline: ApiHarness, monkeypatch: pytest.MonkeyPatch) -> None:
    def boom(*_: Any) -> bytes:
        raise RuntimeError("synthetic failure")

    monkeypatch.setattr(jobs, "render_pdf", boom)
    s = setup(inline, "owner@docs-fail.example.com")
    pkg = generate(s["owner"], s).json()
    assert pkg["status"] == "failed"
    assert pkg["job"]["error_code"] == "render_error"
    assert pkg["documents"] == []


def test_document_permissions_and_isolation(inline: ApiHarness) -> None:
    s = setup(inline, "owner@docs-perm.example.com")
    owner: Api = s["owner"]
    cad, _ = inline.invite_and_join(owner, s["org"], "cad@docs-perm.example.com", "cad_designer")
    sales, _ = inline.invite_and_join(
        owner, s["org"], "sales@docs-perm.example.com", "sales_estimator"
    )
    viewer, _ = inline.invite_and_join(owner, s["org"], "v@docs-perm.example.com", "client_viewer")
    pkg = generate(cad, s)
    assert pkg.status_code == 202
    assert generate(sales, s).status_code == 403
    assert sales.get(f"{s['rbase']}/document-packages").status_code == 200
    assert viewer.get(f"{s['rbase']}/document-packages").status_code == 403

    other, _ = inline.signup("owner@docs-other.example.com", "Other Org")
    assert other.get(f"{s['rbase']}/document-packages").status_code == 404
    assert other.post(f"{s['rbase']}/document-packages").status_code == 404
    assert other.get(f"{s['rbase']}/document-packages/{pkg.json()['id']}").status_code == 404
