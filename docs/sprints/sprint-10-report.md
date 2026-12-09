# Sprint 10 report — Dashboards, monitoring and production hardening

Blueprint: Part K Sprint 10; sections 7.3, 21, 22, 24, APP-02, APP-28, APP-29.
Done-criterion: *pilot customers can use the platform on live projects with support and
rollback plans.*

# Part 1 — Dashboards, team workload, QA queue and analytics

Design: ADR 0018. Status: **part 1 done in software.** Monitoring and backup/restore (part 2)
and the security review, penetration test plan and pilot deployment (part 3) follow.

## What works

- **Project team**: on each project page, managers assign the project manager, design engineer
  and QA checker. The checker must be someone who is allowed to check and not the engineer.
  Every change goes on the project timeline.
- **Main dashboard** for every team member: my projects (with my role and due dates), QA
  findings assigned to me, the QA queue with "you can act" where the review rules allow it,
  active projects by stage, overdue projects, recent activity and this month's usage.
- **Team & workload** (admins and PMs): each person's projects as PM, engineer and checker,
  open findings, overdue work, skills and capacity, with an "over capacity" flag; projects that
  are missing a team member; the QA queue. Managers edit skills and capacity.
- **Reports & analytics** (admins and PMs): monthly throughput, turnaround from intake to
  delivery and from engineering start to first issue (median, average, longest), re-issue
  rate, QA approvals, returns and first-pass rate, findings by severity, credits used. Each
  figure's definition is on the page, and engineering hours, margin and outsourcing spend are
  listed as "not measured yet" instead of being estimated.

## Migration

`20261209_0017_team_assignments_and_workload` — `projects.design_engineer_id`,
`projects.qa_checker_id`, `organization_memberships.skills`,
`organization_memberships.capacity_active_projects` (1–200 check). Upgrade → `alembic check` →
downgrade → upgrade checked.

## Tests (actual results)

- `uv run pytest -q`: 328 passed, 1 skipped (no Azra-signed golden cases yet), including
  `test_dashboards.py` (7).
- `npx vitest run`: 96 passed (14 files), including `dashboards.test.tsx` (7).
- ruff, ruff format, mypy strict, ESLint, Prettier, TypeScript and the web build: clean.

## Needs Azra

- Each engineer's skills and capacity (active projects at once), if Azra wants the capacity
  flag used.
- Whether engineering hours should be recorded (a time log), so hours and cost per project can
  be reported. Until then they are shown as not measured.

# Part 2 — Error and job monitoring, alerts, backups and the restore drill

Design: ADR 0019; runbook `infra/deployment/backup-and-restore.md`. Status: **part 2 done in
software.**

## What works

- **System health (Azra)** page for platform admins: PostgreSQL and Redis answering or not,
  background workers and queue, jobs in the last 24 hours, stuck and failed jobs, unexpected
  errors grouped by where they happen (with how often and the last request id), open problems
  and the alerts sent. Errors can be marked resolved with a note; they reopen if they recur.
- Unexpected errors in the API and in document jobs are recorded automatically. Only the error
  type, code location and route are kept, never the message or any request data.
- A **monitor** (a new service in docker compose, every 5 minutes) emails new problems to
  `ALERT_EMAILS` or to the platform admins: a service not answering, no worker, a stuck or
  failed job, a new error. Ongoing problems repeat hourly and are announced when cleared.
- **Backups**: one command writes the database dump, the stored files and a checksummed
  manifest; old backups are removed after 30 days.
- **Restore drill**: one command backs up, restores into a scratch database, checks every
  table's row count, the migration version, every protection trigger and every stored file's
  checksum, then deletes the scratch copy and writes a PASSED/FAILED report.

## Drill results (actual)

- Automated drill (`test_restore_drill_round_trip`, real `pg_dump`/`pg_restore` inside the
  PostgreSQL 17 container): **PASSED** with synthetic data, and a deliberately damaged file was
  caught as "SHA-256 mismatch". It now runs in CI on every change.
- Drill on this developer machine's database: the database restored exactly (50 tables,
  1,287 rows, 29 protection triggers, migration version matched); the drill reported 199
  stored files **missing**, because that database holds records from earlier demo sessions
  whose files were never on this machine. This shows the drill catches lost files instead of
  passing silently.

## Migration

`20261209_0018_monitoring` — `error_groups`, `monitoring_alerts`. Upgrade → `alembic check` →
downgrade → upgrade checked.

## Needs Azra

- Who should receive system alerts (`ALERT_EMAILS`), until then every platform admin does.
- The hosting choice (part 3) decides where the off-site backup copy is kept, and whether
  contracts require keeping backups longer than 30 days.
