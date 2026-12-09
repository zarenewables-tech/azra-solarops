"""Server-side sessions (ADR 0002). The browser holds an opaque token in an HttpOnly cookie;
the database holds only its hash, so a database leak does not leak usable sessions."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import timedelta

from fastapi import Response
from sqlalchemy import select, update
from sqlalchemy.orm import Session

from azra_api.core.clock import utcnow
from azra_api.core.config import Settings
from azra_api.core.tokens import hash_token, new_token
from azra_api.identity.models import AuthSession, User, UserStatus

SESSION_COOKIE = "azra_session"
CSRF_COOKIE = "azra_csrf"
CSRF_HEADER = "X-CSRF-Token"
_TOUCH_INTERVAL = timedelta(minutes=1)


@dataclass(frozen=True)
class IssuedSession:
    session: AuthSession
    session_token: str
    csrf_token: str


def create_session(
    db: Session, user: User, settings: Settings, ip: str | None, user_agent: str | None
) -> IssuedSession:
    now = utcnow()
    session_token, csrf_token = new_token(), new_token()
    record = AuthSession(
        user_id=user.id,
        token_hash=hash_token(session_token),
        csrf_token_hash=hash_token(csrf_token),
        created_at=now,
        last_seen_at=now,
        expires_at=now + timedelta(hours=settings.session_ttl_hours),
        ip_address=ip,
        user_agent=(user_agent or "")[:300] or None,
    )
    db.add(record)
    return IssuedSession(record, session_token, csrf_token)


def resolve_session(db: Session, token: str, settings: Settings) -> AuthSession | None:
    record = db.scalar(select(AuthSession).where(AuthSession.token_hash == hash_token(token)))
    if record is None or record.revoked_at is not None:
        return None
    now = utcnow()
    idle_limit = timedelta(minutes=settings.session_idle_minutes)
    if now >= record.expires_at or now - record.last_seen_at > idle_limit:
        return None
    if record.user.status != UserStatus.ACTIVE:
        return None
    if now - record.last_seen_at > _TOUCH_INTERVAL:
        record.last_seen_at = now
        db.commit()
    return record


def revoke_session(db: Session, record: AuthSession) -> None:
    record.revoked_at = utcnow()


def revoke_all_sessions(db: Session, user: User, *, keep: AuthSession | None = None) -> None:
    """Sign the user out everywhere, except the session in ``keep`` when one is given."""
    stmt = update(AuthSession).where(
        AuthSession.user_id == user.id, AuthSession.revoked_at.is_(None)
    )
    if keep is not None:
        stmt = stmt.where(AuthSession.id != keep.id)
    db.execute(stmt.values(revoked_at=utcnow()))


def set_session_cookies(response: Response, issued: IssuedSession, settings: Settings) -> None:
    max_age = settings.session_ttl_hours * 3600
    response.set_cookie(
        SESSION_COOKIE,
        issued.session_token,
        max_age=max_age,
        httponly=True,
        secure=settings.session_cookie_secure,
        samesite="lax",
        path="/",
    )
    # Readable by the web app, which echoes it in the X-CSRF-Token header (double submit).
    response.set_cookie(
        CSRF_COOKIE,
        issued.csrf_token,
        max_age=max_age,
        httponly=False,
        secure=settings.session_cookie_secure,
        samesite="lax",
        path="/",
    )


def clear_session_cookies(response: Response, settings: Settings) -> None:
    for name in (SESSION_COOKIE, CSRF_COOKIE):
        response.delete_cookie(
            name, path="/", secure=settings.session_cookie_secure, samesite="lax"
        )
