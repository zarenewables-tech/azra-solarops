"""Internal QA review endpoints (blueprint 21: qa/findings, reviews/signoff; ADR 0011)."""

from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request, status

from azra_api.core.http import client_ip
from azra_api.design import service as design
from azra_api.identity.deps import DbSession, OrgContext, require_permission
from azra_api.identity.roles import Permission, has_permission
from azra_api.projects.service import get_project_or_404
from azra_api.reviews import service
from azra_api.reviews.models import SignoffType, TemplateStatus
from azra_api.reviews.schemas import (
    ChecklistItemIn,
    FindingIn,
    ResolveIn,
    ReviewStateOut,
    SignoffIn,
    SubmitIn,
    TemplateIn,
    TemplateOut,
)

templates_router = APIRouter(
    prefix="/organizations/{org_id}/qa/checklist-templates", tags=["reviews"]
)
router = APIRouter(
    prefix="/organizations/{org_id}/projects/{project_id}/design-revisions/{revision_id}/review",
    tags=["reviews"],
)

CanRead = Annotated[OrgContext, Depends(require_permission(Permission.QA_READ))]
CanManageTemplates = Annotated[
    OrgContext, Depends(require_permission(Permission.QA_TEMPLATES_MANAGE))
]
CanSubmit = Annotated[OrgContext, Depends(require_permission(Permission.REVIEW_SUBMIT))]
CanCheck = Annotated[OrgContext, Depends(require_permission(Permission.QA_CHECK))]
CanResolve = Annotated[OrgContext, Depends(require_permission(Permission.FINDINGS_RESOLVE))]


# ---- Templates -----------------------------------------------------------------------------


@templates_router.get("", response_model=list[TemplateOut])
def list_templates(ctx: CanRead, db: DbSession) -> list[TemplateOut]:
    rows = service.list_templates(db, ctx.organization.id, ctx.user)
    db.commit()
    return service.template_out(db, rows)


@templates_router.post("", response_model=TemplateOut, status_code=status.HTTP_201_CREATED)
def create_template(body: TemplateIn, ctx: CanManageTemplates, db: DbSession) -> TemplateOut:
    template = service.create_template(db, ctx.organization.id, ctx.user, body)
    db.commit()
    return service.template_out(db, [template])[0]


@templates_router.post("/{template_id}/retire", response_model=TemplateOut)
def retire_template(template_id: uuid.UUID, ctx: CanManageTemplates, db: DbSession) -> TemplateOut:
    template = service.get_template_or_404(db, ctx.organization.id, template_id)
    template.status = TemplateStatus.RETIRED
    db.commit()
    return service.template_out(db, [template])[0]


# ---- Review of one revision ----------------------------------------------------------------


@router.get("", response_model=ReviewStateOut)
def get_review_state(
    project_id: uuid.UUID, revision_id: uuid.UUID, ctx: CanRead, db: DbSession
) -> ReviewStateOut:
    project = get_project_or_404(db, ctx.organization.id, project_id)
    rev = design.get_revision_or_404(db, project, revision_id)
    return service.review_state(db, project, rev, ctx.user)


@router.post("/submit", response_model=ReviewStateOut, status_code=status.HTTP_201_CREATED)
def submit_for_review(
    project_id: uuid.UUID,
    revision_id: uuid.UUID,
    body: SubmitIn,
    request: Request,
    ctx: CanSubmit,
    db: DbSession,
) -> ReviewStateOut:
    project = get_project_or_404(db, ctx.organization.id, project_id)
    rev = design.get_revision_or_404(db, project, revision_id, for_edit=True)
    service.submit(
        db,
        project=project,
        rev=rev,
        actor=ctx.user,
        template_id=body.template_id,
        note=body.note,
        ip=client_ip(request),
    )
    db.commit()
    return service.review_state(db, project, rev, ctx.user)


@router.put("/{review_id}/items/{item_id}", response_model=ReviewStateOut)
def update_checklist_item(
    project_id: uuid.UUID,
    revision_id: uuid.UUID,
    review_id: uuid.UUID,
    item_id: uuid.UUID,
    body: ChecklistItemIn,
    ctx: CanCheck,
    db: DbSession,
) -> ReviewStateOut:
    project = get_project_or_404(db, ctx.organization.id, project_id)
    rev = design.get_revision_or_404(db, project, revision_id, for_edit=True)
    review = service.get_review_or_404(db, rev, review_id)
    service.update_item(
        db, project=project, review=review, item_id=item_id, actor=ctx.user, body=body
    )
    db.commit()
    return service.review_state(db, project, rev, ctx.user)


@router.post(
    "/{review_id}/findings", response_model=ReviewStateOut, status_code=status.HTTP_201_CREATED
)
def create_finding(
    project_id: uuid.UUID,
    revision_id: uuid.UUID,
    review_id: uuid.UUID,
    body: FindingIn,
    request: Request,
    ctx: CanCheck,
    db: DbSession,
) -> ReviewStateOut:
    project = get_project_or_404(db, ctx.organization.id, project_id)
    rev = design.get_revision_or_404(db, project, revision_id, for_edit=True)
    review = service.get_review_or_404(db, rev, review_id)
    service.create_finding(
        db,
        project=project,
        rev=rev,
        review=review,
        actor=ctx.user,
        body=body,
        ip=client_ip(request),
    )
    db.commit()
    return service.review_state(db, project, rev, ctx.user)


@router.post("/findings/{finding_id}/resolve", response_model=ReviewStateOut)
def resolve_finding(
    project_id: uuid.UUID,
    revision_id: uuid.UUID,
    finding_id: uuid.UUID,
    body: ResolveIn,
    request: Request,
    ctx: CanResolve,
    db: DbSession,
) -> ReviewStateOut:
    project = get_project_or_404(db, ctx.organization.id, project_id)
    rev = design.get_revision_or_404(db, project, revision_id, for_edit=True)
    finding = service.get_finding_or_404(db, rev, finding_id)
    service.resolve_finding(
        db,
        project=project,
        rev=rev,
        finding=finding,
        actor=ctx.user,
        body=body,
        ip=client_ip(request),
    )
    db.commit()
    return service.review_state(db, project, rev, ctx.user)


def _close(
    project_id: uuid.UUID,
    revision_id: uuid.UUID,
    finding_id: uuid.UUID,
    request: Request,
    ctx: OrgContext,
    db: DbSession,
    *,
    reopen: bool,
) -> ReviewStateOut:
    project = get_project_or_404(db, ctx.organization.id, project_id)
    rev = design.get_revision_or_404(db, project, revision_id, for_edit=True)
    finding = service.get_finding_or_404(db, rev, finding_id)
    service.close_finding(
        db,
        project=project,
        rev=rev,
        finding=finding,
        actor=ctx.user,
        reopen=reopen,
        ip=client_ip(request),
    )
    db.commit()
    return service.review_state(db, project, rev, ctx.user)


@router.post("/findings/{finding_id}/close", response_model=ReviewStateOut)
def close_finding(
    project_id: uuid.UUID,
    revision_id: uuid.UUID,
    finding_id: uuid.UUID,
    request: Request,
    ctx: CanCheck,
    db: DbSession,
) -> ReviewStateOut:
    return _close(project_id, revision_id, finding_id, request, ctx, db, reopen=False)


@router.post("/findings/{finding_id}/reopen", response_model=ReviewStateOut)
def reopen_finding(
    project_id: uuid.UUID,
    revision_id: uuid.UUID,
    finding_id: uuid.UUID,
    request: Request,
    ctx: CanCheck,
    db: DbSession,
) -> ReviewStateOut:
    return _close(project_id, revision_id, finding_id, request, ctx, db, reopen=True)


@router.post(
    "/{review_id}/signoffs", response_model=ReviewStateOut, status_code=status.HTTP_201_CREATED
)
def sign_review(
    project_id: uuid.UUID,
    revision_id: uuid.UUID,
    review_id: uuid.UUID,
    body: SignoffIn,
    request: Request,
    ctx: CanRead,
    db: DbSession,
) -> ReviewStateOut:
    needed = (
        Permission.QA_CHECK if body.review_type == SignoffType.CHECK else Permission.REVIEW_APPROVE
    )
    if not has_permission(ctx.membership.role, needed):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Your role does not allow this action.")
    project = get_project_or_404(db, ctx.organization.id, project_id)
    rev = design.get_revision_or_404(db, project, revision_id, for_edit=True)
    review = service.get_review_or_404(db, rev, review_id)
    service.sign(
        db,
        project=project,
        rev=rev,
        review=review,
        actor=ctx.user,
        role=ctx.membership.role,
        kind=body.review_type,
        decision=body.decision,
        comments=body.comments,
        confirm=body.confirm,
        ip=client_ip(request),
    )
    db.commit()
    return service.review_state(db, project, rev, ctx.user)
