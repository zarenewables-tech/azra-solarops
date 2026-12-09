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

# Part 3 — Account security, security headers and the security review

Design: ADR 0020; review `docs/security/security-review.md`; test plan
`docs/security/penetration-test-plan.md`. Status: **part 3 done in software;** the independent
penetration test waits for Azra to engage a tester.

## What works

- **My account** page (link in the header): profile, and **two-step sign-in** set-up with a QR
  code (or a key to type), turned on with password + code, ten recovery codes shown once,
  making new codes, turning it off. A warning appears when two or fewer codes remain.
- Sign-in asks for the code (or a recovery code) after the password when it is on. Used codes
  cannot be replayed; wrong codes are rate limited and audited.
- Turning it on signs the user out of every other session.
- **Azra admin pages require two-step sign-in** in staging and production; admins without it
  get a plain message telling them where to turn it on.
- **Security headers** on every page, asset and API response: Content-Security-Policy,
  Permissions-Policy, X-Frame-Options, X-Content-Type-Options, Referrer-Policy and
  Cross-Origin-Opener-Policy. Before this, nginx silently dropped headers on the app and asset
  routes; one shared snippet now fixes that and CI checks it.
- **Dependency audits** in CI for Python and npm.

## Checked in a real browser

The built app was served by nginx with the new headers and the local API, and driven in
Chromium: sign-up, set-up with a real TOTP code, recovery codes shown, sign-out, sign-in with a
recovery code, status showing 9 codes left. **No Content-Security-Policy violations** were
reported. This check found a real defect that the unit tests had missed — the QR code image did
not display, because the SVG lacked its namespace — fixed, and a test now checks for it.

## Migration

`20261209_0019_two_step_sign_in` — four columns on `users`, table `mfa_recovery_codes`.
Upgrade → `alembic check` → downgrade → upgrade checked.

## Open findings (from the security review)

F-1 malware scanning and F-2 object storage/off-site backups move to part 4 with the hosting
choice; F-3 PostgreSQL row-level security and F-4 owner-enforced two-step sign-in after the
pilot.

## Needs Azra

- Engage an independent penetration tester (plan attached), and say whether any pilot
  customer requires a CERT-In empanelled auditor.
- Platform admins set up two-step sign-in at first sign-in to the pilot.

# Part 4 — Pilot deployment

Design: ADR 0021; guide `infra/deployment/pilot-deployment.md`. Status: **part 4 done in
software. The pilot itself waits for Azra's hosting account, domain, email account and backup
storage.**

## What works

- **Virus scanning of every upload** with ClamAV before anything is stored. Infected files are
  refused with the signature name; if the scanner does not answer, the upload is refused with
  "try again" rather than stored unscanned. The file list shows "Virus-scanned: clean".
- **Production stack** on one server: automatic HTTPS certificates (Caddy), HTTP→HTTPS,
  Strict-Transport-Security, only ports 80/443 open, API documentation off, nightly backups at
  01:30, the monitor, ClamAV.
- **deploy.sh** (backup, build, start, wait for health), **rollback.sh** (backup, undo newer
  migrations only after typed confirmation, start the earlier version) and **smoke-test.sh**
  (read-only outside checks).
- **Guide** for the server set-up, first deploy, granting the two Azra platform admins, every
  release, rollback, off-site backup copies, outside uptime check, housekeeping and a **support
  plan** (contact route, hours, response times, severity handling, lost-phone procedure).

## Defect found and fixed

While preparing the proxy chain, a client could choose its own IP address with an
`X-Forwarded-For` header (uvicorn trusted every proxy and nginx appended to the client's value).
Reproduced: forged addresses appeared in the audit log and per-IP limits could be dodged
(per-account limits still applied). Fixed in nginx and Caddy; re-tested (real address recorded);
CI now checks it. Security review F-5.

## Checked (actual)

- Real ClamAV 1.5 with our `clamd.conf`: clean PDF → clean; EICAR test file →
  `Eicar-Test-Signature`; a 40 MB file → clean (proves the raised 55 MB stream limit applies).
- Caddy 2.10 accepted the Caddyfile (`caddy validate`); `docker compose config` accepted the
  production file.
- The full production stack could not be built on this development machine (its network proxy
  blocks package downloads inside Docker builds), so CI's new **pilot** job deploys it end to
  end on every change: HTTPS, smoke test, scanning with EICAR blocked, forged-address check,
  restore drill inside the production image, rollback and roll-forward.

## Needs Azra

- A server (Ubuntu 24.04, 4 vCPU, 8 GB RAM, 100 GB SSD) in the region customers need, the
  domain name and DNS access, an SMTP account, off-site backup storage, alert recipients, an
  outside uptime-check service, and names/hours for the support plan.
