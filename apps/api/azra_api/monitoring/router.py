"""System health for Azra platform admins (ADR 0019)."""

from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, Field
from redis import Redis

from azra_api.api.deps import MailerDep
from azra_api.api.v1.health import get_dependency_checks
from azra_api.core.http import client_ip
from azra_api.health import DependencyCheck
from azra_api.identity.deps import AppSettings, DbSession, PlatformAdmin
from azra_api.monitoring import service
from azra_api.monitoring.service import AlertRunOut, ErrorGroupOut, MonitoringOut

router = APIRouter(prefix="/admin/monitoring", tags=["monitoring"])

Checks = Annotated[list[DependencyCheck], Depends(get_dependency_checks)]


class ResolveIn(BaseModel):
    note: str = Field(min_length=3, max_length=500)


def _redis(request: Request) -> Redis | None:
    return getattr(request.app.state, "redis", None)


@router.get("", response_model=MonitoringOut)
def get_overview(
    request: Request, admin: PlatformAdmin, db: DbSession, settings: AppSettings, checks: Checks
) -> MonitoringOut:
    return service.overview(db, settings, checks, _redis(request))


@router.post("/errors/{group_id}/resolve", response_model=ErrorGroupOut)
def resolve_error(
    group_id: uuid.UUID, body: ResolveIn, request: Request, admin: PlatformAdmin, db: DbSession
) -> ErrorGroupOut:
    out = service.resolve_error(db, admin.user, group_id, body.note, client_ip(request))
    db.commit()
    return out


@router.post("/run-checks", response_model=AlertRunOut)
def run_checks(
    request: Request,
    admin: PlatformAdmin,
    db: DbSession,
    settings: AppSettings,
    checks: Checks,
    mailer: MailerDep,
) -> AlertRunOut:
    """Run the alert checks now (the scheduled monitor runs them every few minutes)."""
    out = service.run_alerts(db, settings, mailer, checks, _redis(request))
    db.commit()
    return out
