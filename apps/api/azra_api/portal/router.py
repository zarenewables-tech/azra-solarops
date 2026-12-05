"""Client review endpoints (organisation side) and the client portal (ADR 0013).

Organisation side: /organizations/{org}/projects/{project}/client-reviews
Client portal:     /organizations/{org}/portal/...

Every portal route needs a client role (`portal.*` permissions) and a membership linked to a
client company; it then reaches only that client's projects and shared packages.
"""

from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Request, status
from fastapi.responses import StreamingResponse

from azra_api.api.deps import MailerDep
from azra_api.audit import service as audit
from azra_api.core.http import client_ip
from azra_api.design import service as design
from azra_api.files import service as file_service
from azra_api.files.storage import FileStorage, get_storage
from azra_api.identity.deps import AppSettings, DbSession, OrgContext, require_permission
from azra_api.identity.roles import Permission
from azra_api.portal import service
from azra_api.portal.models import AuthorSide
from azra_api.portal.schemas import (
    CommentIn,
    DecisionIn,
    InternalCommentIn,
    PortalProjectOut,
    PortalProjectSummary,
    ProjectClientReviewsOut,
    ShareIn,
    WithdrawIn,
)
from azra_api.projects.service import get_project_or_404

router = APIRouter(
    prefix="/organizations/{org_id}/projects/{project_id}/client-reviews", tags=["client-reviews"]
)
portal_router = APIRouter(prefix="/organizations/{org_id}/portal", tags=["portal"])

CanRead = Annotated[OrgContext, Depends(require_permission(Permission.DOCUMENTS_READ))]
CanShare = Annotated[OrgContext, Depends(require_permission(Permission.CLIENT_REVIEW_SHARE))]
CanRespond = Annotated[OrgContext, Depends(require_permission(Permission.CLIENT_REVIEW_RESPOND))]
PortalRead = Annotated[OrgContext, Depends(require_permission(Permission.PORTAL_READ))]
PortalComment = Annotated[OrgContext, Depends(require_permission(Permission.PORTAL_COMMENT))]
PortalDecide = Annotated[OrgContext, Depends(require_permission(Permission.PORTAL_DECIDE))]
StorageDep = Annotated[FileStorage, Depends(get_storage)]


# ---- Organisation side ---------------------------------------------------------------------


@router.get("", response_model=ProjectClientReviewsOut)
def list_client_reviews(
    project_id: uuid.UUID, ctx: CanRead, db: DbSession
) -> ProjectClientReviewsOut:
    project = get_project_or_404(db, ctx.organization.id, project_id)
    return service.project_reviews(db, project)


@router.post("", response_model=ProjectClientReviewsOut, status_code=status.HTTP_201_CREATED)
def share_with_client(
    project_id: uuid.UUID,
    body: ShareIn,
    request: Request,
    ctx: CanShare,
    db: DbSession,
    settings: AppSettings,
    mailer: MailerDep,
) -> ProjectClientReviewsOut:
    project = get_project_or_404(db, ctx.organization.id, project_id)
    # Same project lock as issuing and new revisions, so the status checked is current.
    rev = design.get_revision_or_404(db, project, body.design_revision_id, for_edit=True)
    service.share(
        db,
        mailer,
        settings,
        project=project,
        rev=rev,
        actor=ctx.user,
        org_name=ctx.organization.display_name,
        message=body.message,
        ip=client_ip(request),
    )
    return service.project_reviews(db, project)


@router.post("/{review_id}/withdraw", response_model=ProjectClientReviewsOut)
def withdraw_client_review(
    project_id: uuid.UUID,
    review_id: uuid.UUID,
    body: WithdrawIn,
    request: Request,
    ctx: CanShare,
    db: DbSession,
) -> ProjectClientReviewsOut:
    project = get_project_or_404(db, ctx.organization.id, project_id)
    review = service.get_client_review_or_404(db, project, review_id)
    service.withdraw(
        db,
        project=project,
        review=review,
        actor=ctx.user,
        reason=body.reason,
        ip=client_ip(request),
    )
    db.commit()
    return service.project_reviews(db, project)


@router.post(
    "/{review_id}/comments",
    response_model=ProjectClientReviewsOut,
    status_code=status.HTTP_201_CREATED,
)
def add_team_comment(
    project_id: uuid.UUID,
    review_id: uuid.UUID,
    body: InternalCommentIn,
    request: Request,
    ctx: CanRespond,
    db: DbSession,
) -> ProjectClientReviewsOut:
    project = get_project_or_404(db, ctx.organization.id, project_id)
    review = service.get_client_review_or_404(db, project, review_id)
    service.add_comment(
        db,
        project=project,
        review=review,
        actor=ctx.user,
        body=body,
        side=AuthorSide.INTERNAL,
        ip=client_ip(request),
    )
    db.commit()
    return service.project_reviews(db, project)


def _comment_status(
    project_id: uuid.UUID,
    review_id: uuid.UUID,
    comment_id: uuid.UUID,
    request: Request,
    ctx: OrgContext,
    db: DbSession,
    *,
    resolved: bool,
) -> ProjectClientReviewsOut:
    project = get_project_or_404(db, ctx.organization.id, project_id)
    review = service.get_client_review_or_404(db, project, review_id)
    service.set_comment_status(
        db,
        project=project,
        review=review,
        comment_id=comment_id,
        actor=ctx.user,
        resolved=resolved,
        ip=client_ip(request),
    )
    db.commit()
    return service.project_reviews(db, project)


@router.post("/{review_id}/comments/{comment_id}/resolve", response_model=ProjectClientReviewsOut)
def resolve_comment(
    project_id: uuid.UUID,
    review_id: uuid.UUID,
    comment_id: uuid.UUID,
    request: Request,
    ctx: CanRespond,
    db: DbSession,
) -> ProjectClientReviewsOut:
    return _comment_status(project_id, review_id, comment_id, request, ctx, db, resolved=True)


@router.post("/{review_id}/comments/{comment_id}/reopen", response_model=ProjectClientReviewsOut)
def reopen_comment(
    project_id: uuid.UUID,
    review_id: uuid.UUID,
    comment_id: uuid.UUID,
    request: Request,
    ctx: CanRespond,
    db: DbSession,
) -> ProjectClientReviewsOut:
    return _comment_status(project_id, review_id, comment_id, request, ctx, db, resolved=False)


# ---- Client portal -------------------------------------------------------------------------


@portal_router.get("/projects", response_model=list[PortalProjectSummary])
def portal_projects(ctx: PortalRead, db: DbSession) -> list[PortalProjectSummary]:
    client_id = service.require_client_id(ctx.membership)
    return service.portal_projects(db, ctx.organization.id, client_id)


@portal_router.get("/projects/{project_id}", response_model=PortalProjectOut)
def portal_project(project_id: uuid.UUID, ctx: PortalRead, db: DbSession) -> PortalProjectOut:
    client_id = service.require_client_id(ctx.membership)
    project = service.portal_project_or_404(db, ctx.organization.id, client_id, project_id)
    return service.portal_project(db, project)


@portal_router.get("/projects/{project_id}/files/{file_id}/download")
def portal_download(
    project_id: uuid.UUID,
    file_id: uuid.UUID,
    request: Request,
    ctx: PortalRead,
    db: DbSession,
    storage: StorageDep,
) -> StreamingResponse:
    client_id = service.require_client_id(ctx.membership)
    project = service.portal_project_or_404(db, ctx.organization.id, client_id, project_id)
    stored = service.portal_file_or_404(db, project, file_id)
    audit.record(
        db,
        "portal.file_downloaded",
        actor_user_id=ctx.user.id,
        organization_id=ctx.organization.id,
        target_type="file",
        target_id=stored.id,
        details={"project_id": str(project.id), "filename": stored.original_filename},
        ip_address=client_ip(request),
    )
    db.commit()
    return file_service.download_response(storage, stored)


@portal_router.post(
    "/projects/{project_id}/reviews/{review_id}/comments",
    response_model=PortalProjectOut,
    status_code=status.HTTP_201_CREATED,
)
def portal_comment(
    project_id: uuid.UUID,
    review_id: uuid.UUID,
    body: CommentIn,
    request: Request,
    ctx: PortalComment,
    db: DbSession,
) -> PortalProjectOut:
    client_id = service.require_client_id(ctx.membership)
    project = service.portal_project_or_404(db, ctx.organization.id, client_id, project_id)
    review = service.get_client_review_or_404(db, project, review_id, client_view=True)
    service.add_comment(
        db,
        project=project,
        review=review,
        actor=ctx.user,
        body=body,
        side=AuthorSide.CLIENT,
        ip=client_ip(request),
    )
    db.commit()
    return service.portal_project(db, project)


@portal_router.post(
    "/projects/{project_id}/reviews/{review_id}/decision", response_model=PortalProjectOut
)
def portal_decision(
    project_id: uuid.UUID,
    review_id: uuid.UUID,
    body: DecisionIn,
    request: Request,
    ctx: PortalDecide,
    db: DbSession,
    settings: AppSettings,
    mailer: MailerDep,
) -> PortalProjectOut:
    client_id = service.require_client_id(ctx.membership)
    project = service.portal_project_or_404(db, ctx.organization.id, client_id, project_id)
    review = service.get_client_review_or_404(db, project, review_id, client_view=True)
    service.decide(
        db,
        mailer,
        settings,
        project=project,
        review=review,
        actor=ctx.user,
        body=body,
        ip=client_ip(request),
    )
    return service.portal_project(db, project)
