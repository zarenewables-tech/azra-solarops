"""Calculation endpoints under a design revision."""

from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Request, status
from sqlalchemy.orm import Session

from azra_api.audit import service as audit
from azra_api.calculations import service
from azra_api.calculations.schemas import ReproduceResult, RunDetail, RunSummary
from azra_api.core.http import client_ip
from azra_api.design import service as design
from azra_api.identity.deps import AppSettings, DbSession, OrgContext, require_permission
from azra_api.identity.roles import Permission
from azra_api.projects.service import get_project_or_404

router = APIRouter(
    prefix="/organizations/{org_id}/projects/{project_id}/design-revisions/{revision_id}"
    "/calculations",
    tags=["calculations"],
)

CanRead = Annotated[OrgContext, Depends(require_permission(Permission.CALCULATIONS_READ))]
CanRun = Annotated[OrgContext, Depends(require_permission(Permission.CALCULATIONS_RUN))]


@router.get("", response_model=list[RunSummary])
def list_runs(
    project_id: uuid.UUID, revision_id: uuid.UUID, ctx: CanRead, db: DbSession
) -> list[RunSummary]:
    project = get_project_or_404(db, ctx.organization.id, project_id)
    rev = design.get_revision_or_404(db, project, revision_id)
    return service.summaries(db, rev)


def _run(
    module_key: str,
    project_id: uuid.UUID,
    revision_id: uuid.UUID,
    request: Request,
    ctx: OrgContext,
    db: Session,
    git_commit: str,
) -> RunDetail:
    project = get_project_or_404(db, ctx.organization.id, project_id)
    # Same lock as edits, so the inputs cannot change while they are read.
    rev = design.get_revision_or_404(db, project, revision_id, for_edit=True)
    design.require_not_in_review(rev)
    run = service.run_module(
        db,
        module_key=module_key,
        project=project,
        rev=rev,
        actor=ctx.user,
        git_commit=git_commit,
        ip=client_ip(request),
    )
    db.commit()
    return service.detail(db, rev, run)


@router.post("/pv-strings", response_model=RunDetail, status_code=status.HTTP_201_CREATED)
def run_pv_strings(
    project_id: uuid.UUID,
    revision_id: uuid.UUID,
    request: Request,
    ctx: CanRun,
    db: DbSession,
    settings: AppSettings,
) -> RunDetail:
    return _run(service.PV_STRINGS, project_id, revision_id, request, ctx, db, settings.git_commit)


@router.post("/cables", response_model=RunDetail, status_code=status.HTTP_201_CREATED)
def run_cables(
    project_id: uuid.UUID,
    revision_id: uuid.UUID,
    request: Request,
    ctx: CanRun,
    db: DbSession,
    settings: AppSettings,
) -> RunDetail:
    return _run(service.CABLES, project_id, revision_id, request, ctx, db, settings.git_commit)


@router.get("/{run_id}", response_model=RunDetail)
def get_run(
    project_id: uuid.UUID, revision_id: uuid.UUID, run_id: uuid.UUID, ctx: CanRead, db: DbSession
) -> RunDetail:
    project = get_project_or_404(db, ctx.organization.id, project_id)
    rev = design.get_revision_or_404(db, project, revision_id)
    return service.detail(db, rev, service.get_run_or_404(db, rev, run_id))


@router.post("/{run_id}/reproduce", response_model=ReproduceResult)
def reproduce_run(
    project_id: uuid.UUID,
    revision_id: uuid.UUID,
    run_id: uuid.UUID,
    request: Request,
    ctx: CanRead,
    db: DbSession,
) -> ReproduceResult:
    project = get_project_or_404(db, ctx.organization.id, project_id)
    rev = design.get_revision_or_404(db, project, revision_id)
    result = service.reproduce(service.get_run_or_404(db, rev, run_id))
    audit.record(
        db,
        "calculation.reproduced",
        actor_user_id=ctx.user.id,
        organization_id=ctx.organization.id,
        target_type="calculation_run",
        target_id=run_id,
        details={"reproduced": result.reproduced, "differences": result.differences[:20]},
        ip_address=client_ip(request),
    )
    db.commit()
    return result
