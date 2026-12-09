# ADR 0019: Error and job monitoring, alerts, backups and the restore drill

- Status: accepted
- Date: 2026-12-09
- Sprint: 10 (part 2)
- Blueprint: 21 (monitoring: structured logs, error monitoring, uptime and job-failure
  alerts), 22 (backups, restore tests and retention; log redaction), 24 (no loss of issued
  documents or calculation records; 99.5 % availability target), Part K Sprint 10

## Context

Before a pilot, Azra must know when something breaks without waiting for a customer to
report it, and must be able to prove that a backup can actually be restored. Logs were already
structured JSON with a request id (Sprint 0). There was no error grouping, no view of failed or
stuck background jobs, no alerting and no backup procedure.

## Decision

- **Error groups, in our own database.** The request middleware and the document job record
  every unexpected exception into `error_groups`, keyed by a SHA-256 fingerprint of source,
  exception class, innermost own-code location (`module:function:line`) and route template.
  Occurrences, first/last seen and the last request id are kept. **Messages, request bodies,
  headers and user data are never stored** (they can hold personal data or secrets); the
  request id leads to the full log line. Recording never raises. A resolved group that recurs
  is reopened. No third-party error service is required; one can be added later without
  changing this.
- **Job monitoring.** `background_jobs` already records status, attempts and a user-safe error
  code. The monitor reports jobs queued longer than `JOB_QUEUED_ALERT_MINUTES` (15) or running
  longer than `JOB_RUNNING_ALERT_MINUTES` (30) as stuck, failed jobs, the RQ queue length,
  RQ's failed registry and the number of workers.
- **Problems and alerts.** A problem is a failing health check (PostgreSQL, Redis), an
  unreachable queue, no RQ worker, a stuck job, a failed job (last 24 h) or an open error
  group. `python -m azra_api.cli monitor` (the `monitor` compose service runs it every 5
  minutes; exit code 2 while a problem is open) emails new problems in one digest. Conditions
  (dependency down, no worker, stuck job) repeat every `ALERT_REPEAT_MINUTES` (60) while they
  last and are announced when they clear; events (failed job, new error) are sent once.
  `monitoring_alerts` remembers what was sent. Recipients: `ALERT_EMAILS`, else every active
  platform admin. Emails carry the problem and job/request ids, never customer data.
- **System health page** for platform admins (`GET /admin/monitoring`): services, queue and
  workers, jobs in the last 24 h, stuck and failed jobs, open and recently resolved errors,
  open problems, alerts sent; "Mark resolved" (audited, with a note) and "Run checks now".
- **Uptime** is checked from outside the hosting (an uptime service polling
  `/api/v1/health/ready`), because a monitor inside a dead server cannot report it. Set up in
  the pilot deployment (part 3).
- **Backups** (`python -m azra_api.cli backup`): a PostgreSQL custom-format dump plus a tar of
  the stored files and a manifest with SHA-256 of both, row counts per table, migration
  version and protection triggers. Counts and dump use **one exported snapshot**
  (`pg_export_snapshot` + `pg_dump --snapshot`), so they describe the same moment while users
  keep working. Old backup folders are pruned after `BACKUP_RETENTION_DAYS` (30). The
  PostgreSQL tools are configurable commands and the dump streams through stdout/stdin, so they
  can run inside the database container (same major version as the server).
- **Restore drill** (`python -m azra_api.cli restore-drill`): fresh backup → restore into a
  scratch database `<db>_restore_drill` → compare every table's row count, the migration
  version and every protection trigger with the manifest → unpack the files and check each
  stored file's SHA-256 against the restored `files` table → drop the scratch database →
  write `restore-drill.md`. CI runs the drill on every change (`test_restore_drill_round_trip`,
  tools run inside the PostgreSQL service container) and checks that a damaged file is caught.
- Production keeps the managed database's own automated backups / point-in-time recovery as
  the first layer; this logical backup is the second, portable layer, stored in a different
  place (see `infra/deployment/backup-and-restore.md`).

## Consequences

- Monitoring data are platform tables with no organisation column; they hold no customer
  content. Error locations are code locations, not customer data.
- The scheduled monitor depends on email delivery; if SMTP fails the page still shows the
  problems, and the outside uptime check still pages.
- Restoring the file archive needs as much free disk as the files themselves; with S3 storage
  (part 3) file backup moves to bucket versioning and replication, and the drill's file check
  reads from the restored bucket copy.
