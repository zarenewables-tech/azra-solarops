from __future__ import annotations

from collections.abc import Iterator

import pytest
from fastapi.testclient import TestClient

from azra_api.api.v1.health import get_dependency_checks
from azra_api.core.config import Settings
from azra_api.health import DependencyCheck, DependencyStatus
from azra_api.main import create_app


def _fake_check(name: str, ok: bool) -> DependencyCheck:
    def check() -> DependencyStatus:
        return DependencyStatus(
            name=name,
            status="ok" if ok else "error",
            latency_ms=0.0,
            detail=None if ok else "ConnectionError",
        )

    return check


@pytest.fixture
def settings() -> Settings:
    return Settings(app_env="test", log_format="console", git_commit="test-sha")


@pytest.fixture
def client(settings: Settings) -> Iterator[TestClient]:
    app = create_app(settings)
    with TestClient(app) as test_client:
        yield test_client


@pytest.fixture
def make_client(settings: Settings) -> Iterator[object]:
    """Build a client whose readiness checks are replaced by fakes."""
    clients: list[TestClient] = []

    def factory(*, postgres_ok: bool, redis_ok: bool) -> TestClient:
        app = create_app(settings)
        app.dependency_overrides[get_dependency_checks] = lambda: [
            _fake_check("postgres", postgres_ok),
            _fake_check("redis", redis_ok),
        ]
        c = TestClient(app)
        c.__enter__()
        clients.append(c)
        return c

    yield factory
    for c in clients:
        c.__exit__(None, None, None)
