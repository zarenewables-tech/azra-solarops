"""Liveness and readiness endpoints.

- GET /api/v1/health        : process is up (no dependency calls). For container liveness.
- GET /api/v1/health/ready  : PostgreSQL and Redis reachable. 503 when any dependency fails.
"""

from __future__ import annotations

from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Request, Response, status
from pydantic import BaseModel

from azra_api import __version__
from azra_api.core.config import Settings, get_app_settings
from azra_api.health import DependencyCheck, DependencyStatus, database_check, redis_check

router = APIRouter(prefix="/health", tags=["health"])


class LivenessResponse(BaseModel):
    status: Literal["ok"]
    service: str
    version: str
    environment: str
    git_commit: str


class ReadinessResponse(BaseModel):
    status: Literal["ok", "unavailable"]
    checks: list[DependencyStatus]


def get_dependency_checks(request: Request) -> list[DependencyCheck]:
    state = request.app.state
    timeout = state.settings.health_check_timeout_seconds
    return [database_check(state.db_engine, timeout), redis_check(state.redis, timeout)]


@router.get("", response_model=LivenessResponse)
def liveness(settings: Annotated[Settings, Depends(get_app_settings)]) -> LivenessResponse:
    return LivenessResponse(
        status="ok",
        service=settings.app_name,
        version=__version__,
        environment=settings.app_env,
        git_commit=settings.git_commit,
    )


@router.get(
    "/ready",
    response_model=ReadinessResponse,
    responses={503: {"model": ReadinessResponse, "description": "A dependency is unavailable"}},
)
def readiness(
    response: Response,
    checks: Annotated[list[DependencyCheck], Depends(get_dependency_checks)],
) -> ReadinessResponse:
    results = [check() for check in checks]
    healthy = all(result.status == "ok" for result in results)
    if not healthy:
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE
    return ReadinessResponse(status="ok" if healthy else "unavailable", checks=results)
