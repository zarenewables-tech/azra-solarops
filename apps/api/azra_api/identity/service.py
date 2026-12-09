"""Identity use cases: sign-up, sign-in, invitations, password reset, membership changes.

Each function changes the database inside the caller's session and writes audit events in the
same transaction; the router commits. Errors are raised as HTTPException with plain messages.
"""

from __future__ import annotations

import uuid
from datetime import timedelta

from fastapi import HTTPException, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from azra_api.audit import service as audit
from azra_api.clients.models import Client, ClientStatus
from azra_api.core.clock import utcnow
from azra_api.core.config import Settings
from azra_api.core.email import Mailer, OutgoingEmail
from azra_api.core.tokens import hash_token, new_token
from azra_api.identity import passwords
from azra_api.identity.models import (
    Invitation,
    MembershipStatus,
    Organization,
    OrganizationMembership,
    OrgStatus,
    PasswordResetToken,
    UnitSystem,
    User,
    UserStatus,
)
from azra_api.identity.roles import CLIENT_ROLES, ROLE_LABELS, Role
from azra_api.identity.sessions import revoke_all_sessions

# Suggested organisation defaults by registration country. The owner can change all of them in
# organisation settings; these are not compliance rules.
COUNTRY_DEFAULTS: dict[str, tuple[str, UnitSystem]] = {
    "IN": ("INR", UnitSystem.METRIC),
    "US": ("USD", UnitSystem.IMPERIAL),
}


def normalize_email(email: str) -> str:
    return email.strip().lower()


def _bad_request(message: str) -> HTTPException:
    return HTTPException(status.HTTP_400_BAD_REQUEST, message)


def _check_password(password: str, email: str) -> None:
    problems = passwords.password_problems(password, email)
    if problems:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, " ".join(problems))


def find_user_by_email(db: Session, email: str) -> User | None:
    return db.scalar(select(User).where(User.email_normalized == normalize_email(email)))


# ---------------------------------------------------------------- sign-up / sign-in


def signup(
    db: Session,
    *,
    full_name: str,
    email: str,
    password: str,
    organization_name: str,
    country_code: str,
    timezone: str,
    accept_terms: bool,
    ip: str,
) -> tuple[User, Organization]:
    if not accept_terms:
        raise _bad_request("You must accept the terms of service to create an account.")
    email_n = normalize_email(email)
    _check_password(password, email_n)
    if find_user_by_email(db, email_n) is not None:
        raise HTTPException(
            status.HTTP_409_CONFLICT, "An account with this email already exists. Please sign in."
        )
    currency, units = COUNTRY_DEFAULTS[country_code]
    user = User(
        email_normalized=email_n,
        password_hash=passwords.hash_password(password),
        full_name=full_name,
        mfa_enabled=False,
        is_platform_admin=False,
        status=UserStatus.ACTIVE,
    )
    db.add(user)
    db.flush()
    org = Organization(
        legal_name=organization_name,
        display_name=organization_name,
        registration_country=country_code,
        default_currency=currency,
        timezone=timezone,
        default_unit_system=units,
        status=OrgStatus.ACTIVE,
        terms_accepted_at=utcnow(),
        terms_accepted_by=user.id,
    )
    db.add(org)
    db.flush()
    membership = OrganizationMembership(
        organization_id=org.id,
        user_id=user.id,
        role=Role.ORG_OWNER,
        status=MembershipStatus.ACTIVE,
        accepted_at=utcnow(),
    )
    db.add(membership)
    audit.record(
        db,
        "organization.created",
        actor_user_id=user.id,
        organization_id=org.id,
        target_type="organization",
        target_id=org.id,
        details={"country": country_code},
        ip_address=ip,
    )
    return user, org


def authenticate(db: Session, email: str, password: str, ip: str) -> User:
    user = find_user_by_email(db, email)
    ok = passwords.verify_password(user.password_hash if user else None, password)
    if user is None or not ok or user.status != UserStatus.ACTIVE:
        audit.record(
            db,
            "auth.login_failed",
            actor_user_id=user.id if user else None,
            details={"reason": "invalid_credentials" if not ok else "inactive"},
            ip_address=ip,
        )
        db.commit()
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Invalid email or password.")
    if passwords.needs_rehash(user.password_hash):
        user.password_hash = passwords.hash_password(password)
    if user.mfa_enabled:
        # The password was right; sign-in completes only after the second step (ADR 0020).
        audit.record(db, "auth.mfa_challenged", actor_user_id=user.id, ip_address=ip)
        return user
    complete_login(db, user, ip)
    return user


def complete_login(db: Session, user: User, ip: str, *, via: str | None = None) -> None:
    user.last_login_at = utcnow()
    audit.record(
        db,
        "auth.login",
        actor_user_id=user.id,
        details={"mfa": via} if via else None,
        ip_address=ip,
    )


# ---------------------------------------------------------------- password reset


def request_password_reset(
    db: Session, settings: Settings, email: str, ip: str
) -> OutgoingEmail | None:
    """Create a reset token and return the email to send, or None for unknown/inactive accounts.

    The caller sends the email after the response (background task) so response time does not
    reveal whether an account exists. The response is identical either way.
    """
    user = find_user_by_email(db, email)
    if user is None or user.status != UserStatus.ACTIVE:
        return None
    token = new_token()
    now = utcnow()
    db.add(
        PasswordResetToken(
            user_id=user.id,
            token_hash=hash_token(token),
            created_at=now,
            expires_at=now + timedelta(minutes=settings.password_reset_ttl_minutes),
        )
    )
    audit.record(db, "auth.password_reset_requested", actor_user_id=user.id, ip_address=ip)
    db.commit()
    link = f"{settings.web_base_url.rstrip('/')}/reset-password?token={token}"
    return OutgoingEmail(
        to=user.email_normalized,
        subject="Reset your Azra SolarOps password",
        text=(
            f"Hello {user.full_name},\n\n"
            "Someone asked to reset the password for your Azra SolarOps account.\n"
            f"Open this link within {settings.password_reset_ttl_minutes} minutes to choose "
            f"a new password:\n\n{link}\n\n"
            "If you did not ask for this, you can ignore this email.\n"
        ),
    )


def confirm_password_reset(db: Session, token: str, new_password: str, ip: str) -> None:
    record = db.scalar(
        select(PasswordResetToken).where(PasswordResetToken.token_hash == hash_token(token))
    )
    now = utcnow()
    if record is None or record.used_at is not None or record.expires_at <= now:
        raise _bad_request("This reset link is invalid or has expired. Request a new one.")
    user = db.get(User, record.user_id)
    if user is None or user.status != UserStatus.ACTIVE:
        raise _bad_request("This reset link is invalid or has expired. Request a new one.")
    _check_password(new_password, user.email_normalized)
    user.password_hash = passwords.hash_password(new_password)
    record.used_at = now
    revoke_all_sessions(db, user)
    audit.record(db, "auth.password_reset_completed", actor_user_id=user.id, ip_address=ip)


# ---------------------------------------------------------------- invitations


def _active_member_by_email(
    db: Session, org_id: uuid.UUID, email_n: str
) -> OrganizationMembership | None:
    return db.scalar(
        select(OrganizationMembership)
        .join(User, User.id == OrganizationMembership.user_id)
        .where(
            OrganizationMembership.organization_id == org_id,
            User.email_normalized == email_n,
        )
    )


def _check_can_assign(actor_role: Role, role: Role) -> None:
    if role == Role.ORG_OWNER and actor_role != Role.ORG_OWNER:
        raise HTTPException(
            status.HTTP_403_FORBIDDEN, "Only an Organisation Owner can grant the Owner role."
        )


def _check_client_link(
    db: Session, org_id: uuid.UUID, role: Role, client_id: uuid.UUID | None
) -> Client | None:
    """Client roles need one active client company of this organisation; internal roles none."""
    if role not in CLIENT_ROLES:
        if client_id is not None:
            raise HTTPException(
                status.HTTP_422_UNPROCESSABLE_CONTENT,
                "Only Client Admin and Client Viewer users are linked to a client company.",
            )
        return None
    if client_id is None:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            "Choose the client company this client user belongs to.",
        )
    client = db.scalar(
        select(Client).where(
            Client.id == client_id,
            Client.organization_id == org_id,
            Client.status == ClientStatus.ACTIVE,
        )
    )
    if client is None:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "Client not found.")
    return client


def create_invitation(
    db: Session,
    mailer: Mailer,
    settings: Settings,
    *,
    org: Organization,
    actor: User,
    actor_role: Role,
    email: str,
    role: Role,
    ip: str,
    client_id: uuid.UUID | None = None,
) -> tuple[Invitation, bool]:
    email_n = normalize_email(email)
    _check_can_assign(actor_role, role)
    client = _check_client_link(db, org.id, role, client_id)
    if _active_member_by_email(db, org.id, email_n) is not None:
        raise HTTPException(
            status.HTTP_409_CONFLICT, "This person is already a member of the organisation."
        )
    now = utcnow()
    for pending in db.scalars(
        select(Invitation).where(
            Invitation.organization_id == org.id,
            Invitation.email_normalized == email_n,
            Invitation.accepted_at.is_(None),
            Invitation.revoked_at.is_(None),
        )
    ):
        pending.revoked_at = now
    token = new_token()
    invitation = Invitation(
        organization_id=org.id,
        email_normalized=email_n,
        role=role,
        client_id=client.id if client else None,
        token_hash=hash_token(token),
        invited_by=actor.id,
        expires_at=now + timedelta(hours=settings.invite_ttl_hours),
    )
    db.add(invitation)
    db.flush()
    audit.record(
        db,
        "member.invited",
        actor_user_id=actor.id,
        organization_id=org.id,
        target_type="invitation",
        target_id=invitation.id,
        details={"role": role.value, "client_id": str(client.id) if client else None},
        ip_address=ip,
    )
    db.commit()
    link = f"{settings.web_base_url.rstrip('/')}/invite?token={token}"
    sent = mailer.send(
        OutgoingEmail(
            to=email_n,
            subject=f"You're invited to {org.display_name} on Azra SolarOps",
            text=(
                f"{actor.full_name} invited you to join {org.display_name} on Azra SolarOps "
                f"as {ROLE_LABELS[role]}"
                + (f" for {client.company_name}" if client else "")
                + ".\n\n"
                f"Accept the invitation within {settings.invite_ttl_hours // 24} days:\n\n"
                f"{link}\n\nIf you were not expecting this, you can ignore this email.\n"
            ),
        )
    )
    return invitation, sent


def _usable_invitation(db: Session, token: str) -> Invitation:
    invitation = db.scalar(select(Invitation).where(Invitation.token_hash == hash_token(token)))
    if (
        invitation is None
        or invitation.accepted_at is not None
        or invitation.revoked_at is not None
        or invitation.expires_at <= utcnow()
        or invitation.organization.status != OrgStatus.ACTIVE
    ):
        raise _bad_request("This invitation is invalid, expired or already used.")
    return invitation


def lookup_invitation(db: Session, token: str) -> tuple[Invitation, bool]:
    invitation = _usable_invitation(db, token)
    exists = find_user_by_email(db, invitation.email_normalized) is not None
    return invitation, exists


def accept_invitation(
    db: Session,
    *,
    token: str,
    signed_in_user: User | None,
    full_name: str | None,
    password: str | None,
    ip: str,
) -> tuple[User, bool]:
    """Returns (user, created). A new account is created only if none exists for the email.
    An existing account must be signed in as that same email, so an invitation link alone can
    never grant access to someone else's account."""
    invitation = _usable_invitation(db, token)
    existing = find_user_by_email(db, invitation.email_normalized)
    created = False
    if existing is not None:
        if signed_in_user is None or signed_in_user.id != existing.id:
            raise HTTPException(
                status.HTTP_409_CONFLICT,
                "An account already exists for this email. Sign in as that account to accept.",
            )
        user = existing
    else:
        if not full_name or not password:
            raise HTTPException(
                status.HTTP_422_UNPROCESSABLE_CONTENT,
                "Enter your name and choose a password to create your account.",
            )
        _check_password(password, invitation.email_normalized)
        user = User(
            email_normalized=invitation.email_normalized,
            password_hash=passwords.hash_password(password),
            full_name=full_name,
            mfa_enabled=False,
            is_platform_admin=False,
            status=UserStatus.ACTIVE,
        )
        db.add(user)
        db.flush()
        created = True

    membership = db.scalar(
        select(OrganizationMembership).where(
            OrganizationMembership.organization_id == invitation.organization_id,
            OrganizationMembership.user_id == user.id,
        )
    )
    now = utcnow()
    if membership is None:
        membership = OrganizationMembership(
            organization_id=invitation.organization_id,
            user_id=user.id,
            role=invitation.role,
            client_id=invitation.client_id,
            status=MembershipStatus.ACTIVE,
            invited_by=invitation.invited_by,
            accepted_at=now,
        )
        db.add(membership)
    else:
        raise HTTPException(
            status.HTTP_409_CONFLICT, "You are already a member of this organisation."
        )
    invitation.accepted_at = now
    db.flush()
    audit.record(
        db,
        "member.joined",
        actor_user_id=user.id,
        organization_id=invitation.organization_id,
        target_type="membership",
        target_id=membership.id,
        details={"role": invitation.role.value, "invitation_id": str(invitation.id)},
        ip_address=ip,
    )
    return user, created


def revoke_invitation(
    db: Session, *, org: Organization, actor: User, invitation_id: uuid.UUID, ip: str
) -> None:
    invitation = db.scalar(
        select(Invitation).where(
            Invitation.id == invitation_id, Invitation.organization_id == org.id
        )
    )
    if invitation is None or invitation.accepted_at is not None or invitation.revoked_at:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Invitation not found.")
    invitation.revoked_at = utcnow()
    audit.record(
        db,
        "member.invitation_revoked",
        actor_user_id=actor.id,
        organization_id=org.id,
        target_type="invitation",
        target_id=invitation.id,
        ip_address=ip,
    )


# ---------------------------------------------------------------- membership changes


def _active_owner_count(db: Session, org_id: uuid.UUID) -> int:
    return int(
        db.scalar(
            select(func.count())
            .select_from(OrganizationMembership)
            .where(
                OrganizationMembership.organization_id == org_id,
                OrganizationMembership.role == Role.ORG_OWNER,
                OrganizationMembership.status == MembershipStatus.ACTIVE,
            )
        )
        or 0
    )


def _member_in_org(
    db: Session, org_id: uuid.UUID, membership_id: uuid.UUID
) -> OrganizationMembership:
    membership = db.scalar(
        select(OrganizationMembership).where(
            OrganizationMembership.id == membership_id,
            OrganizationMembership.organization_id == org_id,
        )
    )
    if membership is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Member not found.")
    return membership


def _guard_owner_change(
    db: Session, actor: User, actor_role: Role, target: OrganizationMembership
) -> None:
    if target.user_id == actor.id:
        raise HTTPException(
            status.HTTP_403_FORBIDDEN,
            "You cannot change your own role or access. Ask another administrator.",
        )
    if target.role == Role.ORG_OWNER and actor_role != Role.ORG_OWNER:
        raise HTTPException(
            status.HTTP_403_FORBIDDEN, "Only an Organisation Owner can change another Owner."
        )


def update_member(
    db: Session,
    *,
    org: Organization,
    actor: User,
    actor_role: Role,
    membership_id: uuid.UUID,
    role: Role | None,
    member_status: MembershipStatus | None,
    ip: str,
) -> OrganizationMembership:
    target = _member_in_org(db, org.id, membership_id)
    _guard_owner_change(db, actor, actor_role, target)
    before = {"role": target.role.value, "status": target.status.value}
    if role is not None:
        _check_can_assign(actor_role, role)
        if (role in CLIENT_ROLES) != (target.role in CLIENT_ROLES) or (
            role in CLIENT_ROLES and target.client_id is None
        ):
            raise HTTPException(
                status.HTTP_409_CONFLICT,
                "A client user cannot become an internal user, or the other way round. "
                "Remove the member and send a new invitation instead.",
            )
    leaving_owner = target.role == Role.ORG_OWNER and (
        (role is not None and role != Role.ORG_OWNER)
        or (member_status is not None and member_status != MembershipStatus.ACTIVE)
    )
    if leaving_owner and _active_owner_count(db, org.id) <= 1:
        raise HTTPException(
            status.HTTP_409_CONFLICT, "An organisation must keep at least one active Owner."
        )
    if role is not None:
        target.role = role
    if member_status is not None:
        target.status = member_status
    audit.record(
        db,
        "member.updated",
        actor_user_id=actor.id,
        organization_id=org.id,
        target_type="membership",
        target_id=target.id,
        details={
            "before": before,
            "after": {"role": target.role.value, "status": target.status.value},
        },
        ip_address=ip,
    )
    return target


def remove_member(
    db: Session,
    *,
    org: Organization,
    actor: User,
    actor_role: Role,
    membership_id: uuid.UUID,
    ip: str,
) -> None:
    target = _member_in_org(db, org.id, membership_id)
    _guard_owner_change(db, actor, actor_role, target)
    if target.role == Role.ORG_OWNER and _active_owner_count(db, org.id) <= 1:
        raise HTTPException(
            status.HTTP_409_CONFLICT, "An organisation must keep at least one active Owner."
        )
    audit.record(
        db,
        "member.removed",
        actor_user_id=actor.id,
        organization_id=org.id,
        target_type="membership",
        target_id=target.id,
        details={"role": target.role.value, "user_id": str(target.user_id)},
        ip_address=ip,
    )
    db.delete(target)
