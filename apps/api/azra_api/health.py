"""Dependency health checks used by the readiness endpoint."""

from __future__ import annotations

import logging
import time
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from concurrent.futures import TimeoutError as FutureTimeoutError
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

# Probes run here so a dependency that accepts a connection but never answers cannot hold the
# readiness request past its deadline. A stuck probe keeps its worker thread until the driver
# gives up, so the pool is small and shared.
_probe_pool = ThreadPoolExecutor(max_workers=4, thread_name_prefix="health-probe")


class ProbeTimeoutError(TimeoutError):
    """The dependency did not answer within the health-check deadline."""


def _timed(name: str, probe: Callable[[], None], timeout_seconds: float) -> DependencyStatus:
    started = time.perf_counter()
    try:
        try:
            _probe_pool.submit(probe).result(timeout=timeout_seconds)
        except FutureTimeoutError as exc:
            raise ProbeTimeoutError from exc
    except Exception as exc:  # noqa: BLE001 - any failure means "not ready"
        latency = round((time.perf_counter() - started) * 1000, 2)
        # Log the class name only: driver messages can include hostnames or credentials.
        logger.warning("health check failed: %s (%s)", name, type(exc).__name__)
        return DependencyStatus(
            name=name, status="error", latency_ms=latency, detail=type(exc).__name__
        )
    latency = round((time.perf_counter() - started) * 1000, 2)
    return DependencyStatus(name=name, status="ok", latency_ms=latency)


def database_check(engine: Engine, timeout_seconds: float) -> DependencyCheck:
    timeout_ms = str(max(1, int(timeout_seconds * 1000)))

    def probe() -> None:
        with engine.connect() as conn:
            # Server-side bound as well, scoped to this transaction only.
            conn.execute(
                text("SELECT set_config('statement_timeout', :ms, true)"), {"ms": timeout_ms}
            )
            conn.execute(text("SELECT 1"))

    return lambda: _timed("postgres", probe, timeout_seconds)


def redis_check(client: Redis, timeout_seconds: float) -> DependencyCheck:
    def probe() -> None:
        if not client.ping():
            raise ConnectionError("redis ping returned false")

    return lambda: _timed("redis", probe, timeout_seconds)
