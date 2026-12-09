# Backups, retention and restore (runbook)

Design: ADR 0019. Blueprint 22 (backups, restore tests and retention) and 24 (no loss of issued
documents or calculation records).

## Two layers

1. **Managed database backups** (production): the hosting provider's automated daily backups
   with point-in-time recovery, kept at least 7 days. Turn this on when the database is
   created.
2. **Portable logical backup** (this repository): `python -m azra_api.cli backup` writes
   `azra-backup-<UTC time>/` with `database.dump`, `files.tar.gz` and `manifest.json`.
   Run it daily (for example 02:00 server time) and copy the folder to storage in a different
   account or region from the live system. Folders older than `BACKUP_RETENTION_DAYS`
   (default 30) are deleted from `BACKUP_DIR` by the same command.

Retention: 30 daily portable backups plus the provider's point-in-time window. Azra should
confirm whether contracts require longer retention (blueprint 22: customer export/deletion is
subject to contractual and legal retention duties).

## Monthly restore drill

`python -m azra_api.cli restore-drill` (or `make restore-drill` on a developer machine):

1. takes a fresh backup;
2. restores it into a scratch database named `<database>_restore_drill`;
3. checks every table's row count, the migration version and every protection trigger against
   the manifest, and the SHA-256 of every stored file;
4. drops the scratch database and writes `restore-drill.md` into the backup folder.

Exit code 0 means PASSED. Keep the report; record the date and result in the operations log.
CI runs the same drill on every change with synthetic data.

## Real restore (disaster recovery)

1. Stop the API, worker and monitor so nothing writes.
2. Create an empty database (never restore over the only copy of the live database).
3. `pg_restore --no-owner --exit-on-error --dbname=<new database url> database.dump`
4. Unpack `files.tar.gz`; move the `files/` folder to `FILE_STORAGE_PATH`.
5. Point `DATABASE_URL` at the new database, start the API (it runs `alembic upgrade head`,
   which does nothing when the versions match), then the worker and monitor.
6. Check the System health page and open a few issued packages to confirm downloads work.

## Commands on a developer machine

`.env`: `PG_DUMP_COMMAND="docker compose exec -T postgres pg_dump"` and
`PG_RESTORE_COMMAND="docker compose exec -T postgres pg_restore"` so the tools run inside the
PostgreSQL container with the server's own version.
