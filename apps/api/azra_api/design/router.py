"""Design revision endpoints under /api/v1/organizations/{org_id}/projects/{project_id}."""

from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Request, Response, status

from azra_api.core.http import client_ip
from azra_api.design import service
from azra_api.design.schemas import (
    PvConfigurationIn,
    RevisionComparison,
    RevisionCreate,
    RevisionOut,
    RevisionSummary,
    SnapshotFromCatalogue,
    SnapshotManual,
    SnapshotUpdate,
    StringIn,
    StringUpdate,
)
from azra_api.identity.deps import DbSession, OrgContext, require_permission
from azra_api.identity.roles import Permission
from azra_api.projects.service import get_project_or_404

router = APIRouter(
    prefix="/organizations/{org_id}/projects/{project_id}/design-revisions", tags=["design"]
)

CanRead = Annotated[OrgContext, Depends(require_permission(Permission.DESIGN_READ))]
CanEdit = Annotated[OrgContext, Depends(require_permission(Permission.DESIGN_EDIT))]


@router.get("", response_model=list[RevisionSummary])
def list_revisions(project_id: uuid.UUID, ctx: CanRead, db: DbSession) -> list[RevisionSummary]:
    return service.summaries(db, get_project_or_404(db, ctx.organization.id, project_id))


@router.post("", response_model=RevisionOut, status_code=status.HTTP_201_CREATED)
def create_revision(
    project_id: uuid.UUID, body: RevisionCreate, request: Request, ctx: CanEdit, db: DbSession
) -> RevisionOut:
    project = get_project_or_404(db, ctx.organization.id, project_id)
    rev = service.create_revision(
        db,
        project=project,
        actor=ctx.user,
        reason=body.revision_reason,
        change_source=body.change_source,
        ip=client_ip(request),
        outside_original_scope=body.outside_original_scope,
    )
    db.commit()
    return service.detail(db, project, rev)


@router.get("/compare", response_model=RevisionComparison)
def compare_revisions(
    project_id: uuid.UUID, base: uuid.UUID, target: uuid.UUID, ctx: CanRead, db: DbSession
) -> RevisionComparison:
    project = get_project_or_404(db, ctx.organization.id, project_id)
    return service.compare(
        db,
        project,
        service.get_revision_or_404(db, project, base),
        service.get_revision_or_404(db, project, target),
    )


@router.get("/{revision_id}", response_model=RevisionOut)
def get_revision(
    project_id: uuid.UUID, revision_id: uuid.UUID, ctx: CanRead, db: DbSession
) -> RevisionOut:
    project = get_project_or_404(db, ctx.organization.id, project_id)
    return service.detail(db, project, service.get_revision_or_404(db, project, revision_id))


@router.put("/{revision_id}/pv-configuration", response_model=RevisionOut)
def update_configuration(
    project_id: uuid.UUID,
    revision_id: uuid.UUID,
    body: PvConfigurationIn,
    request: Request,
    ctx: CanEdit,
    db: DbSession,
) -> RevisionOut:
    project = get_project_or_404(db, ctx.organization.id, project_id)
    rev = service.get_revision_or_404(db, project, revision_id, for_edit=True)
    service.update_configuration(
        db, project=project, rev=rev, actor=ctx.user, body=body, ip=client_ip(request)
    )
    db.commit()
    return service.detail(db, project, rev)


@router.post(
    "/{revision_id}/equipment", response_model=RevisionOut, status_code=status.HTTP_201_CREATED
)
def add_catalogue_equipment(
    project_id: uuid.UUID,
    revision_id: uuid.UUID,
    body: SnapshotFromCatalogue,
    request: Request,
    ctx: CanEdit,
    db: DbSession,
) -> RevisionOut:
    project = get_project_or_404(db, ctx.organization.id, project_id)
    rev = service.get_revision_or_404(db, project, revision_id, for_edit=True)
    service.add_from_catalogue(
        db, project=project, rev=rev, actor=ctx.user, body=body, ip=client_ip(request)
    )
    db.commit()
    return service.detail(db, project, rev)


@router.post(
    "/{revision_id}/equipment/manual",
    response_model=RevisionOut,
    status_code=status.HTTP_201_CREATED,
)
def add_manual_equipment(
    project_id: uuid.UUID,
    revision_id: uuid.UUID,
    body: SnapshotManual,
    request: Request,
    ctx: CanEdit,
    db: DbSession,
) -> RevisionOut:
    project = get_project_or_404(db, ctx.organization.id, project_id)
    rev = service.get_revision_or_404(db, project, revision_id, for_edit=True)
    service.add_manual(
        db, project=project, rev=rev, actor=ctx.user, body=body, ip=client_ip(request)
    )
    db.commit()
    return service.detail(db, project, rev)


@router.patch("/{revision_id}/equipment/{snapshot_id}", response_model=RevisionOut)
def update_equipment(
    project_id: uuid.UUID,
    revision_id: uuid.UUID,
    snapshot_id: uuid.UUID,
    body: SnapshotUpdate,
    ctx: CanEdit,
    db: DbSession,
) -> RevisionOut:
    project = get_project_or_404(db, ctx.organization.id, project_id)
    rev = service.get_revision_or_404(db, project, revision_id, for_edit=True)
    snap = service.get_snapshot_or_404(db, rev, snapshot_id)
    service.require_draft(rev)
    for key, value in body.model_dump(exclude_unset=True).items():
        setattr(snap, key, value)
    db.commit()
    return service.detail(db, project, rev)


@router.delete("/{revision_id}/equipment/{snapshot_id}", status_code=status.HTTP_204_NO_CONTENT)
def remove_equipment(
    project_id: uuid.UUID,
    revision_id: uuid.UUID,
    snapshot_id: uuid.UUID,
    request: Request,
    ctx: CanEdit,
    db: DbSession,
) -> Response:
    project = get_project_or_404(db, ctx.organization.id, project_id)
    rev = service.get_revision_or_404(db, project, revision_id, for_edit=True)
    snap = service.get_snapshot_or_404(db, rev, snapshot_id)
    service.remove_snapshot(
        db, project=project, rev=rev, actor=ctx.user, snap=snap, ip=client_ip(request)
    )
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


# ---- string layout ------------------------------------------------------------------------


@router.post(
    "/{revision_id}/strings", response_model=RevisionOut, status_code=status.HTTP_201_CREATED
)
def add_string(
    project_id: uuid.UUID,
    revision_id: uuid.UUID,
    body: StringIn,
    request: Request,
    ctx: CanEdit,
    db: DbSession,
) -> RevisionOut:
    project = get_project_or_404(db, ctx.organization.id, project_id)
    rev = service.get_revision_or_404(db, project, revision_id, for_edit=True)
    service.add_string(
        db, project=project, rev=rev, actor=ctx.user, body=body, ip=client_ip(request)
    )
    db.commit()
    return service.detail(db, project, rev)


@router.patch("/{revision_id}/strings/{string_id}", response_model=RevisionOut)
def update_string(
    project_id: uuid.UUID,
    revision_id: uuid.UUID,
    string_id: uuid.UUID,
    body: StringUpdate,
    request: Request,
    ctx: CanEdit,
    db: DbSession,
) -> RevisionOut:
    project = get_project_or_404(db, ctx.organization.id, project_id)
    rev = service.get_revision_or_404(db, project, revision_id, for_edit=True)
    row = service.get_string_or_404(db, rev, string_id)
    service.update_string(
        db, project=project, rev=rev, actor=ctx.user, row=row, body=body, ip=client_ip(request)
    )
    db.commit()
    return service.detail(db, project, rev)


@router.delete("/{revision_id}/strings/{string_id}", status_code=status.HTTP_204_NO_CONTENT)
def remove_string(
    project_id: uuid.UUID,
    revision_id: uuid.UUID,
    string_id: uuid.UUID,
    request: Request,
    ctx: CanEdit,
    db: DbSession,
) -> Response:
    project = get_project_or_404(db, ctx.organization.id, project_id)
    rev = service.get_revision_or_404(db, project, revision_id, for_edit=True)
    row = service.get_string_or_404(db, rev, string_id)
    service.remove_string(
        db, project=project, rev=rev, actor=ctx.user, row=row, ip=client_ip(request)
    )
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)
