"""Readiness against real PostgreSQL and Redis.

Run with services up:  uv run pytest -m integration
(DATABASE_URL / REDIS_URL from the environment or .env.)
"""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from azra_api.core.config import Settings
from azra_api.main import create_app

pytestmark = pytest.mark.integration


def test_readiness_ok_against_real_services() -> None:
    app = create_app(Settings(app_env="test", log_format="console"))
    with TestClient(app) as client:
        response = client.get("/api/v1/health/ready")

    assert response.status_code == 200, response.json()
    assert {c["name"]: c["status"] for c in response.json()["checks"]} == {
        "postgres": "ok",
        "redis": "ok",
    }
