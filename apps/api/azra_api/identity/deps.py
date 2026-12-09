"""Authentication and organisation-permission dependencies.

Every organisation-scoped endpoint takes `require_permission(...)`. It answers 404 when the
caller is not an active member (so organisation ids cannot be probed) and 403 when the caller is
a member without the permission. Front-end hiding is never relied on (CLAUDE.md rule 13).
"""

from __future__ import annotations

import uuid
from collections.abc import Callable
from dataclasses import dataclass
from typing import Annotated

from fastapi import Depends, HTTPException, Request, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from azra_api.core.config import Settings, get_app_settings
from azra_api.core.tokens import tokens_match
from azra_api.db.session import get_db
from azra_api.identity.models import (
    AuthSession,
    MembershipStatus,
    Organization,
    OrganizationMembership,
    OrgStatus,
    User,
)
from azra_api.identity.roles import Permission, has_permission
from azra_api.identity.sessions import CSRF_HEADER, SESSION_COOKIE, resolve_session

SAFE_METHODS = frozenset({"GET", "HEAD", "OPTIONS"})

DbSession = Annotated[Session, Depends(get_db)]
AppSettings = Annotated[Settings, Depends(get_app_settings)]


@dataclass(frozen=True)
class CurrentUser:
    user: User
    session: AuthSession


def _authenticate(request: Request, db: Session, settings: Settings) -> CurrentUser | None:
    token = request.cookies.get(SESSION_COOKIE)
    if not token:
        return None
    record = resolve_session(db, token, settings)
    if record is None:
        return None
    if request.method not in SAFE_METHODS:
        csrf = request.headers.get(CSRF_HEADER, "")
        if not csrf or not tokens_match(csrf, record.csrf_token_hash):
            raise HTTPException(status.HTTP_403_FORBIDDEN, "Missing or invalid CSRF token.")
    return CurrentUser(user=record.user, session=record)


def get_current_user(request: Request, db: DbSession, settings: AppSettings) -> CurrentUser:
    current = _authenticate(request, db, settings)
    if current is None:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Sign in required.")
    return current


def get_optional_user(request: Request, db: DbSession, settings: AppSettings) -> CurrentUser | None:
    return _authenticate(request, db, settings)


AuthenticatedUser = Annotated[CurrentUser, Depends(get_current_user)]
OptionalUser = Annotated[CurrentUser | None, Depends(get_optional_user)]


@dataclass(frozen=True)
class OrgContext:
    user: User
    organization: Organization
    membership: OrganizationMembership


def load_org_context(db: Session, user: User, org_id: uuid.UUID) -> OrgContext | None:
    row = db.execute(
        select(OrganizationMembership, Organization)
        .join(Organization, Organization.id == OrganizationMembership.organization_id)
        .where(
            OrganizationMembership.organization_id == org_id,
            OrganizationMembership.user_id == user.id,
            OrganizationMembership.status == MembershipStatus.ACTIVE,
            Organization.status == OrgStatus.ACTIVE,
        )
    ).one_or_none()
    if row is None:
        return None
    membership, organization = row
    return OrgContext(user=user, organization=organization, membership=membership)


def require_permission(permission: Permission) -> Callable[..., OrgContext]:
    def dependency(org_id: uuid.UUID, current: AuthenticatedUser, db: DbSession) -> OrgContext:
        context = load_org_context(db, current.user, org_id)
        if context is None:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "Organisation not found.")
        if not has_permission(context.membership.role, permission):
            raise HTTPException(status.HTTP_403_FORBIDDEN, "Your role does not allow this action.")
        return context

    return dependency


def require_platform_admin(current: AuthenticatedUser, settings: AppSettings) -> CurrentUser:
    """Platform Super Admin only (blueprint 6: rule-pack administration). The flag is set
    outside the organisation APIs (`azra_api.cli grant-platform-admin`). In staging and
    production a platform admin must also have two-step sign-in on (blueprint 22, ADR 0020)."""
    if not current.user.is_platform_admin:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Platform administrators only.")
    if settings.app_env in ("staging", "production") and not current.user.mfa_enabled:
        raise HTTPException(
            status.HTTP_403_FORBIDDEN,
            "Turn on two-step sign-in under My account before using Azra admin pages.",
        )
    return current


PlatformAdmin = Annotated[CurrentUser, Depends(require_platform_admin)]
