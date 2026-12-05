"""Project file uploads and downloads.

# SYNTHETIC TEST FIXTURE — not design data. Uploaded bytes are tiny invented files.
"""

from __future__ import annotations

import hashlib
from collections.abc import Callable
from pathlib import Path
from typing import Any

from azra_api.core.config import Settings

from .conftest import Api, ApiHarness
from .synthetic_files import CSV_BYTES, PDF_BYTES, PNG_BYTES, ooxml


def _setup(harness: ApiHarness) -> tuple[Api, str, str]:
    owner, me = harness.signup("owner@files.example.com", "Files Org")
    org = me["memberships"][0]["organization"]["id"]
    p = owner.post(
        f"/api/v1/organizations/{org}/projects",
        json={
            "name": "Synthetic",
            "project_type": "rooftop_pv",
            "country_code": "IN",
            "currency": "INR",
            "unit_system": "metric",
        },
    ).json()
    return owner, org, f"/api/v1/organizations/{org}/projects/{p['id']}/files"


def test_upload_list_download(harness: ApiHarness, api_settings: Settings) -> None:
    owner, _, url = _setup(harness)
    r = owner.upload(
        url, "../Roof Plan ✓.pdf", PDF_BYTES, {"category": "roof_plan", "description": "Rev A"}
    )
    assert r.status_code == 201, r.text
    f = r.json()
    assert f["original_filename"] == "Roof Plan ✓.pdf"
    assert f["mime_type"] == "application/pdf"  # from the allow-list, not the browser
    assert f["size_bytes"] == len(PDF_BYTES)
    assert f["sha256"] == hashlib.sha256(PDF_BYTES).hexdigest()
    assert f["version"] == 1
    assert f["malware_scan_status"] == "not_scanned"
    assert f["uploaded_by"]["full_name"] == "Owner of Files Org"

    listing = owner.get(url).json()
    assert [x["id"] for x in listing] == [f["id"]]
    assert owner.get(f"{url}?category=photo").json() == []

    r = owner.get(f"{url}/{f['id']}/download")
    assert r.status_code == 200
    assert r.content == PDF_BYTES
    assert r.headers["content-disposition"].startswith("attachment;")
    assert "filename*=UTF-8''Roof%20Plan%20%E2%9C%93.pdf" in r.headers["content-disposition"]
    assert r.headers["cache-control"] == "private, no-store"
    assert r.headers["x-content-type-options"] == "nosniff"

    # Stored under a server-generated key, never the user's filename.
    stored = [p for p in Path(api_settings.file_storage_path).rglob("*") if p.is_file()]
    assert len(stored) == 1
    assert "Roof" not in str(stored[0])

    events = [e["event_type"] for e in owner.get(url.split("/projects")[0] + "/audit-logs").json()]
    assert "file.uploaded" in events
    assert "file.downloaded" in events


def test_new_version_supersedes_without_replacing(harness: ApiHarness) -> None:
    owner, _, url = _setup(harness)
    v1 = owner.upload(url, "survey.pdf", PDF_BYTES, {"category": "site_survey"}).json()
    v2_bytes = PDF_BYTES + b"% revision 2\n"
    r = owner.upload(
        url,
        "survey-rev2.pdf",
        v2_bytes,
        {"category": "site_survey", "supersedes_file_id": v1["id"]},
    )
    assert r.status_code == 201, r.text
    v2 = r.json()
    assert v2["version"] == 2
    assert v2["supersedes_file_id"] == v1["id"]

    assert [x["id"] for x in owner.get(url).json()] == [v2["id"]]
    everything = owner.get(f"{url}?include_superseded=true").json()
    assert {x["id"] for x in everything} == {v1["id"], v2["id"]}
    old = next(x for x in everything if x["id"] == v1["id"])
    assert old["superseded_by_file_id"] == v2["id"]
    # The original bytes stay retrievable and unchanged.
    assert owner.get(f"{url}/{v1['id']}/download").content == PDF_BYTES

    r = owner.upload(
        url, "again.pdf", PDF_BYTES, {"category": "site_survey", "supersedes_file_id": v1["id"]}
    )
    assert r.status_code == 409


def test_refuses_bad_files(harness: ApiHarness, api_settings: Settings) -> None:
    owner, _, url = _setup(harness)
    cases: list[tuple[str, bytes, int]] = [
        ("tool.exe", b"MZ\x90\x00", 415),
        ("renamed.pdf", PNG_BYTES, 415),
        ("macro.xlsx", ooxml("xl/", with_macros=True), 415),
        ("empty.pdf", b"", 422),
    ]
    for name, content, expected in cases:
        r = owner.upload(url, name, content, {"category": "other"})
        assert r.status_code == expected, (name, r.text)
    assert owner.upload(url, "a.pdf", PDF_BYTES, {"category": "nonsense"}).status_code == 422
    assert owner.upload(url, "load.csv", CSV_BYTES, {"category": "load_profile"}).status_code == 201
    # Refused uploads leave nothing behind.
    stored = [p for p in Path(api_settings.file_storage_path).rglob("*") if p.is_file()]
    assert len(stored) == 1


def test_size_limit(
    harness_factory: Callable[[Settings], ApiHarness], api_settings: Settings
) -> None:
    harness = harness_factory(api_settings.model_copy(update={"max_upload_bytes": 2048}))
    owner, _, url = _setup(harness)
    big = PDF_BYTES + b"0" * 4096
    r = owner.upload(url, "big.pdf", big, {"category": "other"})
    assert r.status_code == 413
    assert "MB upload limit" in r.json()["detail"]
    assert owner.upload(url, "small.pdf", PDF_BYTES, {"category": "other"}).status_code == 201


def test_upload_rate_limit(
    harness_factory: Callable[[Settings], ApiHarness], api_settings: Settings
) -> None:
    harness = harness_factory(api_settings.model_copy(update={"rate_limit_upload_per_hour": 2}))
    owner, _, url = _setup(harness)
    codes = [
        owner.upload(url, "a.pdf", PDF_BYTES, {"category": "other"}).status_code for _ in range(3)
    ]
    assert codes == [201, 201, 429]


def test_file_permissions_and_csrf(harness: ApiHarness) -> None:
    owner, org, url = _setup(harness)
    f = owner.upload(url, "plan.pdf", PDF_BYTES, {"category": "site_plan"}).json()
    qa, _ = harness.invite_and_join(owner, org, "qa@files.example.com", "qa_checker")
    cad, _ = harness.invite_and_join(owner, org, "cad@files.example.com", "cad_designer")
    viewer, _ = harness.invite_and_join(owner, org, "viewer@files.example.com", "client_viewer")

    assert qa.get(url).status_code == 200
    assert qa.get(f"{url}/{f['id']}/download").status_code == 200
    assert qa.upload(url, "x.pdf", PDF_BYTES, {"category": "other"}).status_code == 403
    # A checker may upload review evidence, and only that.
    assert qa.upload(url, "e.pdf", PDF_BYTES, {"category": "qa_evidence"}).status_code == 201
    assert viewer.upload(url, "e.pdf", PDF_BYTES, {"category": "qa_evidence"}).status_code == 403
    assert cad.upload(url, "x.pdf", PDF_BYTES, {"category": "other"}).status_code == 201
    assert viewer.get(url).status_code == 403
    assert viewer.get(f"{url}/{f['id']}/download").status_code == 403

    # A write without the CSRF header is refused even for the owner.
    r = owner.client.post(
        url, files={"file": ("a.pdf", PDF_BYTES, "application/pdf")}, data={"category": "other"}
    )
    assert r.status_code == 403

    anonymous = harness.new_client()
    assert anonymous.get(url).status_code == 401


def test_datasheet_link_must_be_a_file_of_the_project(harness: ApiHarness) -> None:
    owner, org, url = _setup(harness)
    project_url = url.removesuffix("/files")
    other = owner.post(
        f"/api/v1/organizations/{org}/projects",
        json={
            "name": "Other",
            "project_type": "rooftop_pv",
            "country_code": "IN",
            "currency": "INR",
            "unit_system": "metric",
        },
    ).json()
    other_file = owner.upload(
        f"/api/v1/organizations/{org}/projects/{other['id']}/files",
        "ds.pdf",
        PDF_BYTES,
        {"category": "equipment_datasheet"},
    ).json()
    own_file = owner.upload(url, "ds.pdf", PDF_BYTES, {"category": "equipment_datasheet"}).json()

    def link(file_id: str) -> Any:
        return owner.patch(
            project_url,
            json={"equipment_intake": {"inverter": {"model": "SYN", "datasheet_file_id": file_id}}},
        )

    assert link(other_file["id"]).status_code == 422
    r = link(own_file["id"])
    assert r.status_code == 200
    assert r.json()["equipment_intake"]["inverter"]["datasheet_file_id"] == own_file["id"]


def test_database_allows_only_one_successor_per_file(
    harness: ApiHarness, api_settings: Settings
) -> None:
    """Defence in depth for concurrent uploads: a file cannot be superseded twice."""
    import pytest
    from sqlalchemy import create_engine, text
    from sqlalchemy.exc import IntegrityError

    owner, _, url = _setup(harness)
    v1 = owner.upload(url, "a.pdf", PDF_BYTES, {"category": "other"}).json()
    owner.upload(url, "b.pdf", PDF_BYTES, {"category": "other", "supersedes_file_id": v1["id"]})
    engine = create_engine(api_settings.database_url.get_secret_value())
    try:
        with (
            pytest.raises(IntegrityError, match="uq_files_supersedes_file_id"),
            engine.begin() as conn,
        ):
            conn.execute(
                text(
                    "INSERT INTO files (id, organization_id, project_id, storage_key,"
                    " original_filename, mime_type, size_bytes, sha256, category, version,"
                    " supersedes_file_id, malware_scan_status, retention_status)"
                    " SELECT gen_random_uuid(), organization_id, project_id, 'dup-key', 'c.pdf',"
                    " mime_type, size_bytes, sha256, category, 2, id, 'not_scanned', 'active'"
                    " FROM files WHERE id = :id"
                ),
                {"id": v1["id"]},
            )
    finally:
        engine.dispose()
