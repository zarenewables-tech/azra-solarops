"""Organisation-scoped endpoints. Every route resolves the caller's membership in {org_id}
through `require_permission`, and every query filters by that organisation's id."""

from __future__ import annotations

import hashlib
import io
import uuid
from typing import Annotated

from fastapi import (
    APIRouter,
    Depends,
    File,
    HTTPException,
    Query,
    Request,
    Response,
    UploadFile,
    status,
)
from fastapi.responses import StreamingResponse
from sqlalchemy import select, tuple_
from sqlalchemy.orm import aliased

from azra_api.api.deps import MailerDep, RateLimiterDep
from azra_api.audit import describe
from azra_api.audit import service as audit
from azra_api.audit.models import AuditLog
from azra_api.core.clock import utcnow
from azra_api.core.http import client_ip
from azra_api.files import service as file_service
from azra_api.files.models import FileCategory, StoredFile
from azra_api.files.storage import FileStorage, get_storage
from azra_api.files.validation import ALLOWED_TYPES
from azra_api.identity import service
from azra_api.identity.deps import AppSettings, DbSession, OrgContext, require_permission
from azra_api.identity.logo import normalise_logo
from azra_api.identity.models import Invitation, OrganizationMembership, User
from azra_api.identity.roles import ROLE_LABELS, Permission, Role, permissions_for
from azra_api.identity.schemas import (
    AuditLogOut,
    InvitationCreate,
    InvitationOut,
    MemberOut,
    MemberUpdate,
    OrganizationOut,
    OrganizationUpdate,
    RoleOut,
    role_label,
)

router = APIRouter(prefix="/organizations/{org_id}", tags=["organizations"])

CanReadOrg = Annotated[OrgContext, Depends(require_permission(Permission.ORG_READ))]
CanUpdateOrg = Annotated[OrgContext, Depends(require_permission(Permission.ORG_UPDATE))]
CanReadMembers = Annotated[OrgContext, Depends(require_permission(Permission.MEMBERS_READ))]
CanManageMembers = Annotated[OrgContext, Depends(require_permission(Permission.MEMBERS_MANAGE))]
CanReadAudit = Annotated[OrgContext, Depends(require_permission(Permission.AUDIT_READ))]


@router.get("", response_model=OrganizationOut)
def get_organization(ctx: CanReadOrg) -> OrganizationOut:
    return OrganizationOut.model_validate(ctx.organization)


@router.patch("", response_model=OrganizationOut)
def update_organization(
    body: OrganizationUpdate, request: Request, ctx: CanUpdateOrg, db: DbSession
) -> OrganizationOut:
    org = ctx.organization
    changes = body.model_dump(exclude_unset=True, exclude_none=True)
    before = {key: str(getattr(org, key)) for key in changes}
    for key, value in changes.items():
        setattr(org, key, value)
    if changes:
        audit.record(
            db,
            "organization.updated",
            actor_user_id=ctx.user.id,
            organization_id=org.id,
            target_type="organization",
            target_id=org.id,
            details={"before": before, "after": {k: str(v) for k, v in changes.items()}},
            ip_address=client_ip(request),
        )
    db.commit()
    db.refresh(org)
    return OrganizationOut.model_validate(org)


StorageDep = Annotated[FileStorage, Depends(get_storage)]


@router.post("/logo", response_model=OrganizationOut)
def set_logo(
    request: Request,
    ctx: CanUpdateOrg,
    db: DbSession,
    settings: AppSettings,
    storage: StorageDep,
    limiter: RateLimiterDep,
    file: Annotated[UploadFile, File()],
) -> OrganizationOut:
    """Upload the organisation logo used in generated title blocks (PNG or JPEG)."""
    # Same per-user limit as project uploads: every logo version is kept.
    limiter.hit("upload", str(ctx.user.id), settings.rate_limit_upload_per_hour, 3600)
    inspected = file_service.inspect_upload(file, settings.max_upload_bytes)
    png = normalise_logo(inspected.source.read())
    org = ctx.organization
    stored = file_service.store_upload(
        db,
        storage,
        organization_id=org.id,
        project_id=None,
        actor_id=ctx.user.id,
        upload=file_service.InspectedUpload(
            "organisation-logo.png",
            ALLOWED_TYPES["png"],
            len(png),
            hashlib.sha256(png).hexdigest(),
            io.BytesIO(png),
        ),
        category=FileCategory.ORGANIZATION_LOGO,
    )
    try:
        org.logo_file_id = stored.id
        audit.record(
            db,
            "organization.logo_set",
            actor_user_id=ctx.user.id,
            organization_id=org.id,
            target_type="organization",
            target_id=org.id,
            details={"file_id": str(stored.id), "sha256": stored.sha256},
            ip_address=client_ip(request),
        )
        db.commit()
    except Exception:
        storage.delete(stored.storage_key)
        raise
    db.refresh(org)
    return OrganizationOut.model_validate(org)


@router.delete("/logo", response_model=OrganizationOut)
def remove_logo(request: Request, ctx: CanUpdateOrg, db: DbSession) -> OrganizationOut:
    """Stop using the logo. The stored file is kept for packages that already used it."""
    org = ctx.organization
    if org.logo_file_id is not None:
        audit.record(
            db,
            "organization.logo_removed",
            actor_user_id=ctx.user.id,
            organization_id=org.id,
            target_type="organization",
            target_id=org.id,
            details={"file_id": str(org.logo_file_id)},
            ip_address=client_ip(request),
        )
        org.logo_file_id = None
        db.commit()
        db.refresh(org)
    return OrganizationOut.model_validate(org)


@router.get("/logo")
def get_logo(ctx: CanReadOrg, db: DbSession, storage: StorageDep) -> StreamingResponse:
    stored = (
        db.get(StoredFile, ctx.organization.logo_file_id) if ctx.organization.logo_file_id else None
    )
    if stored is None or stored.organization_id != ctx.organization.id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No logo is set.")
    return file_service.download_response(storage, stored)


@router.get("/roles", response_model=list[RoleOut])
def list_roles(ctx: CanReadMembers) -> list[RoleOut]:
    return [RoleOut(role=r, label=ROLE_LABELS[r], permissions=permissions_for(r)) for r in Role]


@router.get("/members", response_model=list[MemberOut])
def list_members(ctx: CanReadMembers, db: DbSession) -> list[MemberOut]:
    rows = db.execute(
        select(OrganizationMembership, User)
        .join(User, User.id == OrganizationMembership.user_id)
        .where(OrganizationMembership.organization_id == ctx.organization.id)
        .order_by(User.full_name)
    ).all()
    return [
        MemberOut(
            membership_id=m.id,
            user_id=u.id,
            email=u.email_normalized,
            full_name=u.full_name,
            role=m.role,
            role_label=role_label(m.role),
            client_id=m.client_id,
            status=m.status,
            joined_at=m.accepted_at,
        )
        for m, u in rows
    ]


@router.patch("/members/{membership_id}", response_model=MemberOut)
def update_member(
    membership_id: uuid.UUID,
    body: MemberUpdate,
    request: Request,
    ctx: CanManageMembers,
    db: DbSession,
) -> MemberOut:
    m = service.update_member(
        db,
        org=ctx.organization,
        actor=ctx.user,
        actor_role=ctx.membership.role,
        membership_id=membership_id,
        role=body.role,
        member_status=body.status,
        ip=client_ip(request),
    )
    db.commit()
    u = m.user
    return MemberOut(
        membership_id=m.id,
        user_id=u.id,
        email=u.email_normalized,
        full_name=u.full_name,
        role=m.role,
        role_label=role_label(m.role),
        client_id=m.client_id,
        status=m.status,
        joined_at=m.accepted_at,
    )


@router.delete("/members/{membership_id}", status_code=status.HTTP_204_NO_CONTENT)
def remove_member(
    membership_id: uuid.UUID, request: Request, ctx: CanManageMembers, db: DbSession
) -> Response:
    service.remove_member(
        db,
        org=ctx.organization,
        actor=ctx.user,
        actor_role=ctx.membership.role,
        membership_id=membership_id,
        ip=client_ip(request),
    )
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


def _invitation_out(inv: Invitation, email_sent: bool | None = None) -> InvitationOut:
    return InvitationOut(
        id=inv.id,
        email=inv.email_normalized,
        role=inv.role,
        role_label=role_label(inv.role),
        client_id=inv.client_id,
        expires_at=inv.expires_at,
        created_at=inv.created_at,
        email_sent=email_sent,
    )


@router.get("/invitations", response_model=list[InvitationOut])
def list_invitations(ctx: CanManageMembers, db: DbSession) -> list[InvitationOut]:
    invitations = db.scalars(
        select(Invitation)
        .where(
            Invitation.organization_id == ctx.organization.id,
            Invitation.accepted_at.is_(None),
            Invitation.revoked_at.is_(None),
            Invitation.expires_at > utcnow(),
        )
        .order_by(Invitation.created_at.desc())
    ).all()
    return [_invitation_out(inv) for inv in invitations]


@router.post("/invitations", response_model=InvitationOut, status_code=status.HTTP_201_CREATED)
def create_invitation(
    body: InvitationCreate,
    request: Request,
    ctx: CanManageMembers,
    db: DbSession,
    settings: AppSettings,
    mailer: MailerDep,
) -> InvitationOut:
    invitation, sent = service.create_invitation(
        db,
        mailer,
        settings,
        org=ctx.organization,
        actor=ctx.user,
        actor_role=ctx.membership.role,
        email=str(body.email),
        role=body.role,
        ip=client_ip(request),
        client_id=body.client_id,
    )
    return _invitation_out(invitation, email_sent=sent)


@router.delete("/invitations/{invitation_id}", status_code=status.HTTP_204_NO_CONTENT)
def revoke_invitation(
    invitation_id: uuid.UUID, request: Request, ctx: CanManageMembers, db: DbSession
) -> Response:
    service.revoke_invitation(
        db,
        org=ctx.organization,
        actor=ctx.user,
        invitation_id=invitation_id,
        ip=client_ip(request),
    )
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/audit-logs", response_model=list[AuditLogOut])
def list_audit_logs(
    ctx: CanReadAudit,
    db: DbSession,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
    before: Annotated[uuid.UUID | None, Query(description="Older than this event id")] = None,
) -> list[AuditLogOut]:
    actor = aliased(User)
    query = (
        select(AuditLog, actor.email_normalized, actor.full_name)
        .outerjoin(actor, actor.id == AuditLog.actor_user_id)
        .where(AuditLog.organization_id == ctx.organization.id)
    )
    if before is not None:
        anchor = db.execute(
            select(AuditLog.created_at, AuditLog.id).where(
                AuditLog.id == before, AuditLog.organization_id == ctx.organization.id
            )
        ).one_or_none()
        if anchor is not None:
            # Keyset pagination on (created_at, id): events sharing a timestamp are never skipped.
            query = query.where(
                tuple_(AuditLog.created_at, AuditLog.id) < tuple_(anchor.created_at, anchor.id)
            )
    rows = db.execute(
        query.order_by(AuditLog.created_at.desc(), AuditLog.id.desc()).limit(limit)
    ).all()
    return [
        AuditLogOut(
            id=log.id,
            event_type=log.event_type,
            actor_user_id=log.actor_user_id,
            actor_email=email,
            actor_name=name,
            summary=describe.summary(log.event_type, log.details or {}),
            detail_lines=describe.detail_lines(log.details or {}),
            target_type=log.target_type,
            target_id=log.target_id,
            details=log.details,
            created_at=log.created_at,
        )
        for log, email, name in rows
    ]
