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
