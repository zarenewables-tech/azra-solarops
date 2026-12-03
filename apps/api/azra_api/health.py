"""Dependency health checks used by the readiness endpoint."""

from __future__ import annotations

import logging
import time
from collections.abc import Callable
from typing import Literal

from pydantic import BaseModel
from redis import Redis
from sqlalchemy import Engine, text

logger = logging.getLogger(__name__)


class DependencyStatus(BaseModel):
    name: str
    status: Literal["ok", "error"]
    latency_ms: float
    detail: str | None = None


DependencyCheck = Callable[[], DependencyStatus]


def _timed(name: str, probe: Callable[[], None]) -> DependencyStatus:
    started = time.perf_counter()
    try:
        probe()
    except Exception as exc:  # noqa: BLE001 - any failure means "not ready"
        latency = round((time.perf_counter() - started) * 1000, 2)
        # Log the class name only: driver messages can include hostnames or credentials.
        logger.warning("health check failed: %s (%s)", name, type(exc).__name__)
        return DependencyStatus(
            name=name, status="error", latency_ms=latency, detail=type(exc).__name__
        )
    latency = round((time.perf_counter() - started) * 1000, 2)
    return DependencyStatus(name=name, status="ok", latency_ms=latency)


def database_check(engine: Engine) -> DependencyCheck:
    def probe() -> None:
        with engine.connect() as conn:
            conn.execute(text("SELECT 1"))

    return lambda: _timed("postgres", probe)


def redis_check(client: Redis) -> DependencyCheck:
    def probe() -> None:
        if not client.ping():
            raise ConnectionError("redis ping returned false")

    return lambda: _timed("redis", probe)
