"""Operator commands: ``uv run python -m azra_api.cli <command>``.

Platform Super Admin is deliberately not assignable through any API (blueprint 6), so the
operator grants it here, on the server, and the change is written to the audit log.
"""

from __future__ import annotations

import argparse
import sys

from sqlalchemy import select

from azra_api.audit import service as audit
from azra_api.core.config import get_settings
from azra_api.db.session import build_engine, build_session_factory
from azra_api.identity.models import User
from azra_api.identity.service import normalize_email


def set_platform_admin(email: str, *, value: bool) -> str:
    engine = build_engine(get_settings())
    try:
        with build_session_factory(engine)() as db:
            user = db.scalar(select(User).where(User.email_normalized == normalize_email(email)))
            if user is None:
                return f"No user with that email address. They must sign up first: {email}"
            user.is_platform_admin = value
            audit.record(
                db,
                "platform_admin.granted" if value else "platform_admin.revoked",
                target_type="user",
                target_id=user.id,
                details={"via": "cli"},
            )
            db.commit()
            return f"{'Granted' if value else 'Revoked'} platform admin for {user.full_name}."
    finally:
        engine.dispose()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m azra_api.cli")
    sub = parser.add_subparsers(dest="command", required=True)
    for name in ("grant-platform-admin", "revoke-platform-admin"):
        cmd = sub.add_parser(name)
        cmd.add_argument("email")
    args = parser.parse_args(argv)
    message = set_platform_admin(args.email, value=args.command == "grant-platform-admin")
    print(message)
    return 0 if message.startswith(("Granted", "Revoked")) else 1


if __name__ == "__main__":
    sys.exit(main())
