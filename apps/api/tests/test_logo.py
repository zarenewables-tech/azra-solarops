"""Organisation logo: upload, validation, permissions, and use in generated title blocks.

# SYNTHETIC TEST FIXTURE — not design data. The images are generated solid-colour squares.
"""

from __future__ import annotations

import io
from collections.abc import Callable

import pytest
from PIL import Image

from azra_api.core.config import Settings

from .conftest import Api, ApiHarness
from .synthetic_files import PDF_BYTES
from .test_calculations import setup


def png(size: tuple[int, int] = (1200, 900)) -> bytes:
    out = io.BytesIO()
    Image.new("RGBA", size, (30, 58, 138, 255)).save(out, format="PNG")
    return out.getvalue()


def test_logo_uploads_are_rate_limited(
    harness_factory: Callable[[Settings], ApiHarness], api_settings: Settings
) -> None:
    h = harness_factory(api_settings.model_copy(update={"rate_limit_upload_per_hour": 2}))
    owner, me = h.signup("owner@logo-limit.example.com", "Limit")
    org = f"/api/v1/organizations/{me['memberships'][0]['organization']['id']}"
    assert owner.upload(f"{org}/logo", "a.png", png((32, 32))).status_code == 200
    assert owner.upload(f"{org}/logo", "b.png", png((32, 32))).status_code == 200
    assert owner.upload(f"{org}/logo", "c.png", png((32, 32))).status_code == 429


@pytest.fixture
def inline(harness_factory: Callable[[Settings], ApiHarness], api_settings: Settings) -> ApiHarness:
    return harness_factory(api_settings.model_copy(update={"job_backend": "inline"}))


def test_logo_upload_is_normalised_and_used_in_packages(inline: ApiHarness) -> None:
    s = setup(inline, "owner@logo.example.com")
    owner: Api = s["owner"]
    org = f"/api/v1/organizations/{s['org']}"
    assert owner.get(f"{org}/logo").status_code == 404

    r = owner.upload(f"{org}/logo", "logo.png", png())
    assert r.status_code == 200, r.text
    logo_id = r.json()["logo_file_id"]
    assert logo_id
    got = owner.get(f"{org}/logo")
    assert got.status_code == 200
    with Image.open(io.BytesIO(got.content)) as img:
        assert img.format == "PNG"
        assert max(img.size) == 800  # scaled down

    pkg = owner.post(f"{s['rbase']}/document-packages")
    assert pkg.status_code == 202, pkg.text
    body = pkg.json()
    assert body["status"] == "ready", body
    snapshot_logo = owner.get(f"{s['rbase']}/document-packages/{body['id']}").json()
    assert snapshot_logo["status"] == "ready"

    # Removing the logo affects new packages only.
    assert owner.delete(f"{org}/logo").json()["logo_file_id"] is None
    assert owner.get(f"{org}/logo").status_code == 404
    again = owner.post(f"{s['rbase']}/document-packages").json()
    assert again["status"] == "ready"
    assert again["input_sha256"] != body["input_sha256"]


def test_logo_validation_and_permissions(inline: ApiHarness) -> None:
    s = setup(inline, "owner@logo-perm.example.com")
    owner: Api = s["owner"]
    org = f"/api/v1/organizations/{s['org']}"
    assert owner.upload(f"{org}/logo", "logo.pdf", PDF_BYTES).status_code == 415
    assert (
        owner.upload(f"{org}/logo", "logo.png", b"\x89PNG\r\n\x1a\nnot really").status_code == 415
    )
    designer, _ = inline.invite_and_join(
        owner, s["org"], "d@logo-perm.example.com", "design_engineer"
    )
    assert designer.upload(f"{org}/logo", "logo.png", png()).status_code == 403
    assert designer.delete(f"{org}/logo").status_code == 403
    owner.upload(f"{org}/logo", "logo.png", png((64, 64)))
    assert designer.get(f"{org}/logo").status_code == 200
    other, _ = inline.signup("owner@logo-other.example.com", "Other")
    assert other.get(f"{org}/logo").status_code == 404
    # The project file upload can't be used to plant a logo.
    files = f"{org}/projects/{s['project']['id']}/files"
    planted = owner.upload(files, "logo.png", png(), data={"category": "organization_logo"})
    assert planted.status_code == 422
