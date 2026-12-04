"""Public invitation endpoints (the token in the email link is the credential)."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Query, Request, Response

from azra_api.api.deps import RateLimiterDep
from azra_api.api.v1.auth import build_me, start_session
from azra_api.core.http import client_ip
from azra_api.identity import service
from azra_api.identity.deps import AppSettings, DbSession, OptionalUser
from azra_api.identity.schemas import InvitationAccept, InvitationLookup, MeResponse, role_label

router = APIRouter(prefix="/invitations", tags=["invitations"])


@router.get("/lookup", response_model=InvitationLookup)
def lookup(
    request: Request,
    db: DbSession,
    settings: AppSettings,
    limiter: RateLimiterDep,
    token: Annotated[str, Query(min_length=10, max_length=200)],
) -> InvitationLookup:
    limiter.hit("invite-lookup", client_ip(request), settings.rate_limit_login_per_minute, 60)
    invitation, exists = service.lookup_invitation(db, token)
    return InvitationLookup(
        organization_name=invitation.organization.display_name,
        email=invitation.email_normalized,
        role=invitation.role,
        role_label=role_label(invitation.role),
        account_exists=exists,
    )


@router.post("/accept", response_model=MeResponse)
def accept(
    body: InvitationAccept,
    request: Request,
    response: Response,
    db: DbSession,
    settings: AppSettings,
    limiter: RateLimiterDep,
    current: OptionalUser,
) -> MeResponse:
    ip = client_ip(request)
    limiter.hit("invite-accept", ip, settings.rate_limit_login_per_minute, 60)
    user, created = service.accept_invitation(
        db,
        token=body.token,
        signed_in_user=current.user if current else None,
        full_name=body.full_name,
        password=body.password,
        ip=ip,
    )
    if created:
        start_session(db, request, response, user, settings)
    else:
        db.commit()
    return build_me(db, user)
