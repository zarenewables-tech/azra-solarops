"""Backups and the restore drill (blueprint 22: backups, restore tests and retention; ADR 0019).

``backup`` writes a PostgreSQL custom-format dump, a tar of the stored files and a manifest
(SHA-256 of both, row counts per table, migration version and protection triggers).
``drill`` takes a fresh backup, restores it into a scratch database and a scratch folder,
checks that every row count, the migration version, every protection trigger and every stored
file's SHA-256 match, then drops the scratch database and writes a report.

``pg_dump``/``pg_restore`` are run as commands (``PG_DUMP``/``PG_RESTORE``, e.g.
``docker compose exec -T postgres pg_dump`` locally). The dump is streamed through stdout and
stdin, so the commands may run in another container. Production should also keep the managed
database's own point-in-time backups; this logical backup is the second, portable layer.
"""

from __future__ import annotations

import hashlib
import json
import shlex
import subprocess
import tarfile
import tempfile
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from sqlalchemy import Connection, create_engine, text
from sqlalchemy.engine import make_url

DUMP_NAME = "database.dump"
FILES_NAME = "files.tar.gz"
MANIFEST_NAME = "manifest.json"
_CHUNK = 1024 * 1024


@dataclass(frozen=True)
class Commands:
    pg_dump: list[str]
    pg_restore: list[str]

    @classmethod
    def from_strings(cls, pg_dump: str, pg_restore: str) -> Commands:
        return cls(shlex.split(pg_dump), shlex.split(pg_restore))


def libpq_url(sqlalchemy_url: str) -> str:
    """``postgresql+psycopg://...`` -> ``postgresql://...`` for the PostgreSQL tools."""
    return (
        make_url(sqlalchemy_url).set(drivername="postgresql").render_as_string(hide_password=False)
    )


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(_CHUNK), b""):
            digest.update(chunk)
    return digest.hexdigest()


# ---- Database facts ------------------------------------------------------------------------


def database_facts(
    url: str, *, snapshot_callback: Callable[[str], None] | None = None
) -> dict[str, Any]:
    """Row count of every table, the migration version and the protection triggers.

    With ``snapshot_callback`` the facts are read in a REPEATABLE READ transaction whose
    snapshot is exported and passed to the callback (which runs ``pg_dump --snapshot``) while
    the transaction is still open. The counts and the dump then describe exactly the same
    moment, even while users keep working.
    """
    engine = create_engine(url, isolation_level="REPEATABLE READ")
    try:
        with engine.connect() as conn, conn.begin():
            snapshot = str(conn.execute(text("SELECT pg_export_snapshot()")).scalar_one())
            facts = _read_facts(conn)
            if snapshot_callback is not None:
                snapshot_callback(snapshot)
    finally:
        engine.dispose()
    return facts


def _read_facts(conn: Connection) -> dict[str, Any]:
    tables = list(
        conn.execute(
            text("SELECT tablename FROM pg_tables WHERE schemaname = 'public' ORDER BY tablename")
        ).scalars()
    )
    counts = {
        # Table names come from the catalogue above, never from user input.
        t: int(conn.execute(text(f'SELECT count(*) FROM "{t}"')).scalar_one())  # noqa: S608
        for t in tables
    }
    version = conn.execute(text("SELECT version_num FROM alembic_version")).scalar()
    triggers = sorted(
        f"{row.table}.{row.name}"
        for row in conn.execute(
            text(
                "SELECT c.relname AS table, t.tgname AS name FROM pg_trigger t "
                "JOIN pg_class c ON c.oid = t.tgrelid "
                "JOIN pg_namespace n ON n.oid = c.relnamespace "
                "WHERE NOT t.tgisinternal AND n.nspname = 'public'"
            )
        )
    )
    files = [
        (str(r.storage_key), str(r.sha256))
        for r in conn.execute(text("SELECT storage_key, sha256 FROM files"))
    ]
    return {"row_counts": counts, "alembic_version": version, "triggers": triggers, "files": files}


def compare_facts(expected: dict[str, Any], actual: dict[str, Any]) -> list[str]:
    """Differences between the backed-up database and the restored one (empty when equal)."""
    problems = []
    if expected["alembic_version"] != actual["alembic_version"]:
        problems.append(
            f"Migration version differs: {expected['alembic_version']} backed up, "
            f"{actual['alembic_version']} restored."
        )
    exp_counts: dict[str, int] = expected["row_counts"]
    act_counts: dict[str, int] = actual["row_counts"]
    for table in sorted(set(exp_counts) | set(act_counts)):
        if exp_counts.get(table) != act_counts.get(table):
            problems.append(
                f"Table {table}: {exp_counts.get(table, 'missing')} rows backed up, "
                f"{act_counts.get(table, 'missing')} restored."
            )
    missing = sorted(set(expected["triggers"]) - set(actual["triggers"]))
    if missing:
        problems.append("Protection triggers missing after restore: " + ", ".join(missing))
    return problems


def verify_files(files: list[tuple[str, str]], root: Path) -> list[str]:
    """Every stored file exists under ``root`` with the SHA-256 recorded in the database."""
    problems = []
    for key, expected in files:
        path = root / key
        if not path.is_file():
            problems.append(f"Stored file missing after restore: {key}")
        elif sha256_file(path) != expected:
            problems.append(f"Stored file changed (SHA-256 mismatch): {key}")
    return problems


# ---- Backup ---------------------------------------------------------------------------------


@dataclass
class BackupResult:
    folder: Path
    manifest: dict[str, Any] = field(default_factory=dict)


def backup(database_url: str, files_root: Path, out_dir: Path, commands: Commands) -> BackupResult:
    stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
    folder = out_dir / f"azra-backup-{stamp}"
    folder.mkdir(parents=True, exist_ok=False, mode=0o700)
    dump_path = folder / DUMP_NAME

    def dump(snapshot: str) -> None:
        with dump_path.open("wb") as out:
            subprocess.run(  # noqa: S603 - operator-configured PostgreSQL tool, no shell
                [
                    *commands.pg_dump,
                    "--format=custom",
                    "--no-owner",
                    f"--snapshot={snapshot}",
                    f"--dbname={libpq_url(database_url)}",
                ],
                stdout=out,
                check=True,
            )

    facts = database_facts(database_url, snapshot_callback=dump)
    files_path = folder / FILES_NAME
    with tarfile.open(files_path, "w:gz") as tar:
        if files_root.is_dir():
            tar.add(files_root, arcname="files")
    manifest = {
        "created_at": datetime.now(UTC).isoformat(),
        "database_dump": {"name": DUMP_NAME, "sha256": sha256_file(dump_path)},
        "files_archive": {"name": FILES_NAME, "sha256": sha256_file(files_path)},
        "alembic_version": facts["alembic_version"],
        "row_counts": facts["row_counts"],
        "triggers": facts["triggers"],
        "stored_files": len(facts["files"]),
    }
    (folder / MANIFEST_NAME).write_text(json.dumps(manifest, indent=2, sort_keys=True))
    return BackupResult(folder=folder, manifest=manifest)


def prune(out_dir: Path, keep_days: int, now: datetime | None = None) -> list[Path]:
    """Delete backup folders older than ``keep_days`` (retention policy). Only folders this
    module created (``azra-backup-<UTC stamp>``) are considered."""
    cutoff = (now or datetime.now(UTC)) - timedelta(days=keep_days)
    removed = []
    for folder in sorted(out_dir.glob("azra-backup-*")):
        try:
            stamp = datetime.strptime(
                folder.name.removeprefix("azra-backup-") + "+0000", "%Y%m%dT%H%M%SZ%z"
            )
        except ValueError:
            continue
        if folder.is_dir() and stamp < cutoff:
            for child in folder.iterdir():
                child.unlink()
            folder.rmdir()
            removed.append(folder)
    return removed


# ---- Restore drill --------------------------------------------------------------------------


@dataclass
class DrillReport:
    backup_folder: Path
    scratch_database: str
    started_at: datetime
    finished_at: datetime | None = None
    problems: list[str] = field(default_factory=list)
    tables: int = 0
    rows: int = 0
    triggers: int = 0
    files: int = 0

    @property
    def passed(self) -> bool:
        return self.finished_at is not None and not self.problems

    def markdown(self) -> str:
        lines = [
            "# Restore drill report",
            "",
            f"- Result: **{'PASSED' if self.passed else 'FAILED'}**",
            f"- Started: {self.started_at.isoformat()}",
            f"- Finished: {self.finished_at.isoformat() if self.finished_at else 'did not finish'}",
            f"- Backup: `{self.backup_folder.name}`",
            f"- Restored into scratch database `{self.scratch_database}` (dropped afterwards)",
            f"- Checked: {self.tables} tables, {self.rows} rows, {self.triggers} protection "
            f"triggers, {self.files} stored files (SHA-256)",
            "",
        ]
        if self.problems:
            lines += ["## Problems", "", *[f"- {p}" for p in self.problems], ""]
        return "\n".join(lines)


def _admin_url(database_url: str) -> str:
    return make_url(database_url).set(database="postgres").render_as_string(hide_password=False)


def _run_admin(database_url: str, statement: str) -> None:
    engine = create_engine(_admin_url(database_url), isolation_level="AUTOCOMMIT")
    try:
        with engine.connect() as conn:
            conn.execute(text(statement))
    finally:
        engine.dispose()


def drill(database_url: str, files_root: Path, out_dir: Path, commands: Commands) -> DrillReport:
    result = backup(database_url, files_root, out_dir, commands)
    source_db = make_url(database_url).database or "azra"
    scratch = f"{source_db}_restore_drill"
    report = DrillReport(
        backup_folder=result.folder, scratch_database=scratch, started_at=datetime.now(UTC)
    )
    scratch_url = make_url(database_url).set(database=scratch).render_as_string(hide_password=False)
    manifest = result.manifest
    # The name is derived from the configured database name, not from user input.
    _run_admin(database_url, f'DROP DATABASE IF EXISTS "{scratch}"')
    _run_admin(database_url, f'CREATE DATABASE "{scratch}"')
    try:
        dump = result.folder / DUMP_NAME
        if sha256_file(dump) != manifest["database_dump"]["sha256"]:
            report.problems.append("The database dump does not match its manifest checksum.")
        with dump.open("rb") as source:
            subprocess.run(  # noqa: S603 - operator-configured PostgreSQL tool, no shell
                [
                    *commands.pg_restore,
                    "--no-owner",
                    "--exit-on-error",
                    f"--dbname={libpq_url(scratch_url)}",
                ],
                stdin=source,
                check=True,
            )
        restored = database_facts(scratch_url)
        report.problems += compare_facts(
            {
                "alembic_version": manifest["alembic_version"],
                "row_counts": manifest["row_counts"],
                "triggers": manifest["triggers"],
            },
            restored,
        )
        with tempfile.TemporaryDirectory(prefix="azra-restore-") as tmp:
            with tarfile.open(result.folder / FILES_NAME, "r:gz") as tar:
                tar.extractall(tmp, filter="data")
            report.problems += verify_files(restored["files"], Path(tmp) / "files")
        report.tables = len(restored["row_counts"])
        report.rows = sum(restored["row_counts"].values())
        report.triggers = len(restored["triggers"])
        report.files = len(restored["files"])
        report.finished_at = datetime.now(UTC)
    finally:
        _run_admin(database_url, f'DROP DATABASE IF EXISTS "{scratch}"')
    (result.folder / "restore-drill.md").write_text(report.markdown())
    return report
