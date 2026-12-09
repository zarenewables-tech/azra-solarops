"""Authentication endpoints: sign-up, sign-in, sign-out, current user, password reset."""

from __future__ import annotations

from fastapi import APIRouter, BackgroundTasks, HTTPException, Request, Response, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from azra_api.api.deps import MailerDep, RateLimiterDep
from azra_api.audit import service as audit
from azra_api.core.http import client_ip
from azra_api.identity import mfa, mfa_service, service
from azra_api.identity.deps import AppSettings, AuthenticatedUser, DbSession
from azra_api.identity.models import (
    MembershipStatus,
    OrganizationMembership,
    OrgStatus,
    User,
    UserStatus,
)
from azra_api.identity.roles import permissions_for
from azra_api.identity.schemas import (
    LoginRequest,
    MembershipSummary,
    MeResponse,
    MfaChallenge,
    MfaConfirmRequest,
    MfaSetupOut,
    MfaStatusOut,
    MfaVerifyRequest,
    OrganizationOut,
    PasswordResetConfirm,
    PasswordResetRequest,
    RecoveryCodesOut,
    SignupRequest,
    UserOut,
    role_label,
)
from azra_api.identity.sessions import (
    clear_session_cookies,
    create_session,
    revoke_all_sessions,
    revoke_session,
    set_session_cookies,
)

router = APIRouter(prefix="/auth", tags=["auth"])


def build_me(db: Session, user: User) -> MeResponse:
    memberships = db.scalars(
        select(OrganizationMembership)
        .where(
            OrganizationMembership.user_id == user.id,
            OrganizationMembership.status == MembershipStatus.ACTIVE,
        )
        .order_by(OrganizationMembership.created_at)
    ).all()
    summaries = [
        MembershipSummary(
            membership_id=m.id,
            organization=OrganizationOut.model_validate(m.organization),
            role=m.role,
            role_label=role_label(m.role),
            client_id=m.client_id,
            permissions=permissions_for(m.role),
        )
        for m in memberships
        if m.organization.status == OrgStatus.ACTIVE
    ]
    return MeResponse(
        user=UserOut(
            id=user.id,
            email=user.email_normalized,
            full_name=user.full_name,
            mfa_enabled=user.mfa_enabled,
            is_platform_admin=user.is_platform_admin,
        ),
        memberships=summaries,
    )


def start_session(
    db: Session, request: Request, response: Response, user: User, settings: AppSettings
) -> None:
    issued = create_session(
        db, user, settings, client_ip(request), request.headers.get("user-agent")
    )
    db.commit()
    set_session_cookies(response, issued, settings)


@router.post("/signup", response_model=MeResponse, status_code=status.HTTP_201_CREATED)
def signup(
    body: SignupRequest,
    request: Request,
    response: Response,
    db: DbSession,
    settings: AppSettings,
    limiter: RateLimiterDep,
) -> MeResponse:
    if not settings.allow_self_signup:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Self sign-up is disabled.")
    ip = client_ip(request)
    limiter.hit("signup", ip, settings.rate_limit_signup_per_hour, 3600)
    user, _org = service.signup(
        db,
        full_name=body.full_name,
        email=str(body.email),
        password=body.password,
        organization_name=body.organization_name,
        country_code=body.country_code,
        timezone=body.timezone,
        accept_terms=body.accept_terms,
        ip=ip,
    )
    start_session(db, request, response, user, settings)
    return build_me(db, user)


@router.post("/login", response_model=MeResponse | MfaChallenge)
def login(
    body: LoginRequest,
    request: Request,
    response: Response,
    db: DbSession,
    settings: AppSettings,
    limiter: RateLimiterDep,
) -> MeResponse | MfaChallenge:
    ip = client_ip(request)
    limiter.hit("login-ip", ip, settings.rate_limit_login_per_minute, 60)
    limiter.hit(
        "login-email",
        service.normalize_email(str(body.email)),
        settings.rate_limit_login_per_minute,
        60,
    )
    user = service.authenticate(db, str(body.email), body.password, ip)
    if user.mfa_enabled:
        db.commit()
        return MfaChallenge(
            challenge=mfa.issue_challenge(settings.secret_key.get_secret_value(), user.id),
            expires_in_seconds=mfa.CHALLENGE_SECONDS,
        )
    start_session(db, request, response, user, settings)
    return build_me(db, user)


@router.post("/mfa/verify", response_model=MeResponse)
def mfa_verify(
    body: MfaVerifyRequest,
    request: Request,
    response: Response,
    db: DbSession,
    settings: AppSettings,
    limiter: RateLimiterDep,
) -> MeResponse:
    """Second step of sign-in: a code from the authenticator app or a recovery code."""
    ip = client_ip(request)
    limiter.hit("mfa-ip", ip, settings.rate_limit_login_per_minute, 60)
    user_id = mfa.read_challenge(settings.secret_key.get_secret_value(), body.challenge)
    if user_id is None:
        raise HTTPException(
            status.HTTP_401_UNAUTHORIZED, "The sign-in has expired. Enter your password again."
        )
    limiter.hit("mfa-user", str(user_id), settings.rate_limit_login_per_minute, 60)
    user = db.get(User, user_id)
    if user is None or not user.mfa_enabled or user.status != UserStatus.ACTIVE:
        raise HTTPException(
            status.HTTP_401_UNAUTHORIZED, "The sign-in has expired. Enter your password again."
        )
    kind = mfa_service.check_code(db, settings, user, body.code)
    if kind is None:
        audit.record(
            db,
            "auth.login_failed",
            actor_user_id=user.id,
            details={"reason": "mfa_code"},
            ip_address=ip,
        )
        db.commit()
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "That code is not right.")
    service.complete_login(db, user, ip, via=kind)
    start_session(db, request, response, user, settings)
    return build_me(db, user)


def _admin_mfa_required(settings: AppSettings) -> bool:
    return settings.app_env in ("staging", "production")


@router.get("/mfa", response_model=MfaStatusOut)
def mfa_status(current: AuthenticatedUser, db: DbSession, settings: AppSettings) -> MfaStatusOut:
    user = current.user
    return MfaStatusOut(
        enabled=user.mfa_enabled,
        enabled_at=user.mfa_enabled_at,
        recovery_codes_left=mfa_service.unused_codes(db, user),
        required_for_platform_admin=user.is_platform_admin and _admin_mfa_required(settings),
    )


@router.post("/mfa/setup", response_model=MfaSetupOut)
def mfa_setup(current: AuthenticatedUser, db: DbSession, settings: AppSettings) -> MfaSetupOut:
    out = mfa_service.start_setup(db, settings, current.user)
    db.commit()
    return MfaSetupOut(**out)


@router.post("/mfa/enable", response_model=RecoveryCodesOut)
def mfa_enable(
    body: MfaConfirmRequest,
    request: Request,
    current: AuthenticatedUser,
    db: DbSession,
    settings: AppSettings,
    limiter: RateLimiterDep,
) -> RecoveryCodesOut:
    limiter.hit("mfa-user", str(current.user.id), settings.rate_limit_login_per_minute, 60)
    codes = mfa_service.enable(
        db, settings, current.user, body.password, body.code, client_ip(request)
    )
    # Anyone already signed in with this password elsewhere is signed out (ADR 0020).
    revoke_all_sessions(db, current.user, keep=current.session)
    db.commit()
    return RecoveryCodesOut(recovery_codes=codes)


@router.post("/mfa/disable", status_code=status.HTTP_204_NO_CONTENT)
def mfa_disable(
    body: MfaConfirmRequest,
    request: Request,
    current: AuthenticatedUser,
    db: DbSession,
    settings: AppSettings,
    limiter: RateLimiterDep,
) -> Response:
    limiter.hit("mfa-user", str(current.user.id), settings.rate_limit_login_per_minute, 60)
    mfa_service.disable(db, settings, current.user, body.password, body.code, client_ip(request))
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post("/mfa/recovery-codes", response_model=RecoveryCodesOut)
def mfa_recovery_codes(
    body: MfaConfirmRequest,
    request: Request,
    current: AuthenticatedUser,
    db: DbSession,
    settings: AppSettings,
    limiter: RateLimiterDep,
) -> RecoveryCodesOut:
    limiter.hit("mfa-user", str(current.user.id), settings.rate_limit_login_per_minute, 60)
    codes = mfa_service.regenerate_codes(
        db, settings, current.user, body.password, body.code, client_ip(request)
    )
    db.commit()
    return RecoveryCodesOut(recovery_codes=codes)


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
def logout(
    request: Request, current: AuthenticatedUser, db: DbSession, settings: AppSettings
) -> Response:
    revoke_session(db, current.session)
    audit.record(db, "auth.logout", actor_user_id=current.user.id, ip_address=client_ip(request))
    db.commit()
    response = Response(status_code=status.HTTP_204_NO_CONTENT)
    clear_session_cookies(response, settings)
    return response


@router.get("/me", response_model=MeResponse)
def me(current: AuthenticatedUser, db: DbSession) -> MeResponse:
    return build_me(db, current.user)


@router.post("/password-reset", status_code=status.HTTP_202_ACCEPTED)
def password_reset_request(
    body: PasswordResetRequest,
    request: Request,
    background: BackgroundTasks,
    db: DbSession,
    settings: AppSettings,
    mailer: MailerDep,
    limiter: RateLimiterDep,
) -> dict[str, str]:
    ip = client_ip(request)
    limiter.hit("reset-ip", ip, settings.rate_limit_password_reset_per_hour, 3600)
    limiter.hit(
        "reset-email",
        service.normalize_email(str(body.email)),
        settings.rate_limit_password_reset_per_hour,
        3600,
    )
    email = service.request_password_reset(db, settings, str(body.email), ip)
    if email is not None:
        background.add_task(mailer.send, email)
    return {"detail": "If an account exists for that email, a reset link has been sent."}


@router.post("/password-reset/confirm", status_code=status.HTTP_204_NO_CONTENT)
def password_reset_confirm(
    body: PasswordResetConfirm,
    request: Request,
    db: DbSession,
    settings: AppSettings,
    limiter: RateLimiterDep,
) -> Response:
    ip = client_ip(request)
    limiter.hit("reset-confirm-ip", ip, settings.rate_limit_password_reset_per_hour * 2, 3600)
    service.confirm_password_reset(db, body.token, body.new_password, ip)
    db.commit()
    response = Response(status_code=status.HTTP_204_NO_CONTENT)
    clear_session_cookies(response, settings)
    return response
