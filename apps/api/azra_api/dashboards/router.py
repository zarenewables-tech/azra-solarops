"""Dashboard, team workload and analytics endpoints (APP-02, APP-28, APP-29; ADR 0018).

/organizations/{org}/dashboard is for every internal member; workload and analytics need
analytics.read, and editing a member's skills or capacity needs workload.manage.
"""

from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Query, Request

from azra_api.core.http import client_ip
from azra_api.dashboards import service
from azra_api.dashboards.schemas import AnalyticsOut, DashboardOut, WorkloadOut, WorkloadUpdate
from azra_api.identity.deps import DbSession, OrgContext, require_permission
from azra_api.identity.roles import Permission

router = APIRouter(prefix="/organizations/{org_id}", tags=["dashboards"])

CanReadProjects = Annotated[OrgContext, Depends(require_permission(Permission.PROJECTS_READ))]
CanAnalyse = Annotated[OrgContext, Depends(require_permission(Permission.ANALYTICS_READ))]
CanManageWorkload = Annotated[OrgContext, Depends(require_permission(Permission.WORKLOAD_MANAGE))]


@router.get("/dashboard", response_model=DashboardOut)
def get_dashboard(ctx: CanReadProjects, db: DbSession) -> DashboardOut:
    return service.dashboard(db, ctx.organization, ctx.membership, ctx.user)


@router.get("/workload", response_model=WorkloadOut)
def get_workload(ctx: CanAnalyse, db: DbSession) -> WorkloadOut:
    return service.workload(db, ctx.organization, ctx.membership, ctx.user)


@router.put("/workload/members/{membership_id}", response_model=WorkloadOut)
def update_member_workload(
    membership_id: uuid.UUID,
    body: WorkloadUpdate,
    request: Request,
    ctx: CanManageWorkload,
    db: DbSession,
) -> WorkloadOut:
    service.update_member_workload(
        db, ctx.organization, ctx.user, membership_id, body, client_ip(request)
    )
    db.commit()
    return service.workload(db, ctx.organization, ctx.membership, ctx.user)


@router.get("/analytics", response_model=AnalyticsOut)
def get_analytics(
    ctx: CanAnalyse,
    db: DbSession,
    months: Annotated[int, Query(ge=1, le=24)] = 6,
) -> AnalyticsOut:
    return service.analytics(db, ctx.organization, ctx.membership, months)
