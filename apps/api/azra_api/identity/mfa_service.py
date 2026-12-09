"""Turning two-step sign-in on and off, and checking codes (ADR 0020)."""

from __future__ import annotations

from fastapi import HTTPException, status
from sqlalchemy import delete, or_, select, update
from sqlalchemy.orm import Session

from azra_api.audit import service as audit
from azra_api.core.clock import utcnow
from azra_api.core.config import Settings
from azra_api.identity import mfa, passwords
from azra_api.identity.models import MfaRecoveryCode, User


def _key(settings: Settings) -> str:
    return settings.secret_key.get_secret_value()


def _check_password(user: User, password: str) -> None:
    if not passwords.verify_password(user.password_hash, password):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "That password is not correct.")


def start_setup(db: Session, settings: Settings, user: User) -> dict[str, str]:
    if user.mfa_enabled:
        raise HTTPException(status.HTTP_409_CONFLICT, "Two-step sign-in is already on.")
    secret = mfa.new_secret()
    user.mfa_pending_secret_encrypted = mfa.encrypt_secret(_key(settings), secret)
    uri = mfa.otpauth_uri(secret, user.email_normalized)
    return {"secret": secret, "otpauth_uri": uri, "qr_code": mfa.qr_data_uri(uri)}


def _new_codes(db: Session, user: User) -> list[str]:
    db.execute(delete(MfaRecoveryCode).where(MfaRecoveryCode.user_id == user.id))
    codes = mfa.new_recovery_codes()
    now = utcnow()
    for code in codes:
        db.add(
            MfaRecoveryCode(user_id=user.id, code_hash=mfa.hash_recovery_code(code), created_at=now)
        )
    return codes


def enable(
    db: Session, settings: Settings, user: User, password: str, code: str, ip: str | None
) -> list[str]:
    if user.mfa_enabled:
        raise HTTPException(status.HTTP_409_CONFLICT, "Two-step sign-in is already on.")
    _check_password(user, password)
    pending = (
        mfa.decrypt_secret(_key(settings), user.mfa_pending_secret_encrypted)
        if user.mfa_pending_secret_encrypted
        else None
    )
    if pending is None:
        raise HTTPException(status.HTTP_409_CONFLICT, "Start the set-up again.")
    step = mfa.matching_step(pending, code)
    if step is None:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            "That code is not right. Check the time on your phone and try the newest code.",
        )
    user.mfa_secret_encrypted = user.mfa_pending_secret_encrypted
    user.mfa_pending_secret_encrypted = None
    user.mfa_enabled = True
    user.mfa_enabled_at = utcnow()
    user.mfa_last_step = step
    codes = _new_codes(db, user)
    audit.record(db, "auth.mfa_enabled", actor_user_id=user.id, ip_address=ip)
    return codes


def check_code(db: Session, settings: Settings, user: User, code: str) -> str | None:
    """Accept an authenticator code (not replayed) or an unused recovery code.
    Returns "totp" or "recovery", or None when the code is wrong."""
    secret = (
        mfa.decrypt_secret(_key(settings), user.mfa_secret_encrypted)
        if user.mfa_secret_encrypted
        else None
    )
    if secret is not None:
        step = mfa.matching_step(secret, code)
        if step is not None:
            # Claim the step in one conditional UPDATE, so two requests racing with the same
            # code cannot both pass (the row lock makes the second re-check and match nothing).
            claimed = db.execute(
                update(User)
                .where(
                    User.id == user.id,
                    or_(User.mfa_last_step.is_(None), User.mfa_last_step < step),
                )
                .values(mfa_last_step=step)
                .returning(User.id)
            ).first()
            if claimed is not None:
                return "totp"
    hashed = mfa.hash_recovery_code(code)
    used = db.execute(
        update(MfaRecoveryCode)
        .where(
            MfaRecoveryCode.user_id == user.id,
            MfaRecoveryCode.code_hash == hashed,
            MfaRecoveryCode.used_at.is_(None),
        )
        .values(used_at=utcnow())
        .returning(MfaRecoveryCode.id)
    ).first()
    return "recovery" if used is not None else None


def _require_code(db: Session, settings: Settings, user: User, code: str) -> str:
    kind = check_code(db, settings, user, code)
    if kind is None:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "That code is not right.")
    return kind


def disable(
    db: Session, settings: Settings, user: User, password: str, code: str, ip: str | None
) -> None:
    if not user.mfa_enabled:
        raise HTTPException(status.HTTP_409_CONFLICT, "Two-step sign-in is already off.")
    _check_password(user, password)
    kind = _require_code(db, settings, user, code)
    user.mfa_enabled = False
    user.mfa_secret_encrypted = None
    user.mfa_pending_secret_encrypted = None
    user.mfa_last_step = None
    user.mfa_enabled_at = None
    db.execute(delete(MfaRecoveryCode).where(MfaRecoveryCode.user_id == user.id))
    audit.record(
        db, "auth.mfa_disabled", actor_user_id=user.id, details={"with": kind}, ip_address=ip
    )


def regenerate_codes(
    db: Session, settings: Settings, user: User, password: str, code: str, ip: str | None
) -> list[str]:
    if not user.mfa_enabled:
        raise HTTPException(status.HTTP_409_CONFLICT, "Turn on two-step sign-in first.")
    _check_password(user, password)
    _require_code(db, settings, user, code)
    codes = _new_codes(db, user)
    audit.record(db, "auth.mfa_recovery_codes_regenerated", actor_user_id=user.id, ip_address=ip)
    return codes


def unused_codes(db: Session, user: User) -> int:
    return len(
        db.scalars(
            select(MfaRecoveryCode.id).where(
                MfaRecoveryCode.user_id == user.id, MfaRecoveryCode.used_at.is_(None)
            )
        ).all()
    )
