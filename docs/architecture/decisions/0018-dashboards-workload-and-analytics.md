# ADR 0018: Dashboards, team workload and management analytics

- Status: accepted
- Date: 2026-12-09
- Sprint: 10 (part 1)
- Blueprint: 7.3 (PM assigns engineer and checker; management dashboard on turnaround, rework
  and backlog), APP-02 (main dashboard), APP-28 (team & workload), APP-29 (reports & analytics),
  24 (dashboard requests p95 under 2 s at pilot scale), Part K Sprint 10

## Context

Managers need to see who is doing what, what is late, what is waiting for QA and how long work
takes. Engineers need one place for their own work. Nothing like that existed: a project had
only a project manager, and there was no capacity data. The figures must come from records the
platform already keeps, never from estimates, and they must not read as engineering results.

## Decision

- **Planned team on the project.** `projects.design_engineer_id` and `projects.qa_checker_id`
  join `project_manager_id`. `PUT /projects/{id}/team` (management roles, `projects.status`)
  sets all three. The engineer must hold `design.edit`; the checker must hold `qa.check` and
  must not be the engineer. The change goes on the project timeline and the audit log.
  This is **planning data only**: the review workflow keeps enforcing independence on every
  round (the submitter can't check, approval needs an approving engineer), whoever is planned.
- **Capacity and skills** are columns on `organization_memberships`: `skills` (up to 20 short
  labels) and `capacity_active_projects` (1–200 or blank). They are the organisation's own
  data, edited by admins and PMs (`workload.manage`) and audited. A blank capacity shows
  "Not set" and `over_capacity: null`: nothing is assumed.
- **Main dashboard** (`GET /dashboard`, every internal member): my active projects with my
  role, open QA findings assigned to me, the QA queue (with "you can act" mirroring the review
  rules), active projects by stage, overdue projects, recent activity and this month's usage.
  Credits used appear only for members who can read billing; otherwise the field is null, never
  zero.
- **Workload** (`GET /workload`, `analytics.read` = admins and PMs): per member, active
  projects as PM, engineer and checker, distinct active projects, open findings, overdue
  projects and capacity; active projects missing a team member (leads excluded); the QA queue.
- **Analytics** (`GET /analytics?months=1..24`, `analytics.read`): monthly projects created,
  first deliveries, revisions issued and QA rounds closed; turnaround from creation to first
  delivery and from first *engineering in progress* to first issue (count, median, mean,
  longest, in days to one decimal); re-issues (issued revisions after R0); QA approved,
  returned and first-round approval; findings by severity; credits used (billing readers only).
  Months follow the organisation's time zone. Definitions travel with the response and are
  shown on screen. Engineering hours, margin and outsourcing spend are **listed as not
  tracked** instead of being estimated.
- **Definitions.** Active = not delivered, closed or cancelled. Overdue = active with a due date
  before today in the organisation's time zone. Status times come from the append-only project
  timeline (`project.status_changed`), issue times from `design_revisions.issued_at`, QA times
  from `qa_reviews.closed_at`.
- Statistics are deterministic Python (`dashboards/metrics.py`), unit-tested, with
  `ROUND_HALF_UP` to one decimal. Empty data returns null statistics, shown as "No data".
- Every endpoint is organisation-scoped and permission-checked on the server; client roles get
  403. The UI hides links a role can't use but never relies on that.

## Consequences

- Queries read whole organisation tables in Python. That is fine at pilot scale (hundreds of
  projects); if an organisation grows past that, the analytics move to SQL aggregation or a
  nightly summary table, without changing the API.
- Turnaround depends on teams using the project statuses. Projects delivered before Sprint 10
  have timeline entries already, so history counts.
- A future time-tracking feature can fill "engineering hours" without changing these
  definitions.
