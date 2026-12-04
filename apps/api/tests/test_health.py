from __future__ import annotations

import threading
import time
from collections.abc import Callable

import pytest
from fastapi.testclient import TestClient
from redis import Redis
from sqlalchemy import create_engine

from azra_api import __version__
from azra_api.health import _timed, database_check, redis_check

ClientFactory = Callable[..., TestClient]


def test_liveness_reports_service_metadata(client: TestClient) -> None:
    response = client.get("/api/v1/health")

    assert response.status_code == 200
    assert response.json() == {
        "status": "ok",
        "service": "Azra SolarOps API",
        "version": __version__,
        "environment": "test",
        "git_commit": "test-sha",
    }


def test_readiness_ok_when_all_dependencies_ok(make_client: ClientFactory) -> None:
    response = make_client(postgres_ok=True, redis_ok=True).get("/api/v1/health/ready")

    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "ok"
    assert [c["name"] for c in body["checks"]] == ["postgres", "redis"]


@pytest.mark.parametrize(
    ("postgres_ok", "redis_ok"),
    [(False, True), (True, False), (False, False)],
)
def test_readiness_503_when_any_dependency_fails(
    make_client: ClientFactory, postgres_ok: bool, redis_ok: bool
) -> None:
    response = make_client(postgres_ok=postgres_ok, redis_ok=redis_ok).get("/api/v1/health/ready")

    assert response.status_code == 503
    assert response.json()["status"] == "unavailable"


def test_database_check_reports_error_without_leaking_connection_details() -> None:
    # Port 1 on localhost: nothing listens, connection is refused immediately.
    engine = create_engine(
        "postgresql+psycopg://user:secret-password@127.0.0.1:1/db",
        connect_args={"connect_timeout": 1},
    )
    result = database_check(engine, 1.0)()
    engine.dispose()

    assert result.status == "error"
    assert result.name == "postgres"
    assert "secret-password" not in (result.detail or "")


def test_redis_check_reports_error_when_unreachable() -> None:
    client = Redis(host="127.0.0.1", port=1, socket_connect_timeout=1)
    result = redis_check(client, 1.0)()
    client.close()

    assert result.status == "error"
    assert result.name == "redis"


def test_openapi_schema_is_published(client: TestClient) -> None:
    response = client.get("/api/openapi.json")

    assert response.status_code == 200
    paths = response.json()["paths"]
    assert "/api/v1/health" in paths
    assert "/api/v1/health/ready" in paths


def test_probe_that_never_answers_is_reported_within_deadline() -> None:
    release = threading.Event()

    def hanging_probe() -> None:
        release.wait(5)

    started = time.perf_counter()
    result = _timed("postgres", hanging_probe, timeout_seconds=0.2)
    elapsed = time.perf_counter() - started
    release.set()

    assert result.status == "error"
    assert result.detail == "ProbeTimeoutError"
    assert elapsed < 1.0
