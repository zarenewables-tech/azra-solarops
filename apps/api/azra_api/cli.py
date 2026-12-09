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


def monitor() -> int:
    """Run the alert checks once (schedule every 5 minutes). Exit 0 when healthy, 2 when a
    problem is open, so a scheduler can also flag it."""
    from redis import Redis

    from azra_api.core.email import Mailer
    from azra_api.health import database_check, redis_check
    from azra_api.monitoring.service import run_alerts

    settings = get_settings()
    engine = build_engine(settings)
    redis = Redis.from_url(
        settings.redis_url.get_secret_value(),
        socket_connect_timeout=settings.health_check_timeout_seconds,
        socket_timeout=settings.health_check_timeout_seconds,
    )
    timeout = settings.health_check_timeout_seconds
    try:
        with build_session_factory(engine)() as db:
            out = run_alerts(
                db,
                settings,
                Mailer(settings),
                [database_check(engine, timeout), redis_check(redis, timeout)],
                redis,
            )
            db.commit()
    finally:
        redis.close()
        engine.dispose()
    for problem in out.problems:
        print(f"PROBLEM {problem.summary}")
    print(f"{len(out.problems)} problem(s); {len(out.sent)} alert(s) sent to {out.recipients}.")
    return 2 if out.problems else 0


def run_backup(*, drill_too: bool) -> int:
    from pathlib import Path

    from azra_api.ops import backup

    settings = get_settings()
    url = settings.database_url.get_secret_value()
    out_dir = Path(settings.backup_dir)
    out_dir.mkdir(parents=True, exist_ok=True, mode=0o700)
    commands = backup.Commands.from_strings(settings.pg_dump_command, settings.pg_restore_command)
    files = Path(settings.file_storage_path)
    if drill_too:
        report = backup.drill(url, files, out_dir, commands)
        print(report.markdown())
        return 0 if report.passed else 1
    result = backup.backup(url, files, out_dir, commands)
    removed = backup.prune(out_dir, settings.backup_retention_days)
    print(f"Backup written to {result.folder}; {len(removed)} old backup(s) removed.")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m azra_api.cli")
    sub = parser.add_subparsers(dest="command", required=True)
    for name in ("grant-platform-admin", "revoke-platform-admin"):
        cmd = sub.add_parser(name)
        cmd.add_argument("email")
    sub.add_parser("monitor", help="Run the monitoring checks once and email alerts")
    sub.add_parser("backup", help="Back up the database and stored files")
    sub.add_parser("restore-drill", help="Back up, restore into a scratch database and verify")
    args = parser.parse_args(argv)
    if args.command == "monitor":
        return monitor()
    if args.command in ("backup", "restore-drill"):
        return run_backup(drill_too=args.command == "restore-drill")
    message = set_platform_admin(args.email, value=args.command == "grant-platform-admin")
    print(message)
    return 0 if message.startswith(("Granted", "Revoked")) else 1


if __name__ == "__main__":
    sys.exit(main())
