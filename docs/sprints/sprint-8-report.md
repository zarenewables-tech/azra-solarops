# Sprint 8 report — QA, comments and customer portal

Blueprint: Part K Sprint 8; sections 6, 7.2, 19.4, 20.6, 21, 24.
Done-criterion: *a client can review a package and request revision without email/file
confusion.*

# Part 1 — Internal QA review and sign-off

Design: ADR 0011. Status: **part 1 done in software.** Customer portal, comments and revision
requests (part 2) and issued packages with version compare (part 3) follow.

## What works

- **Submit for review** (design engineer, PM, admins) against the newest ready draft package.
  Refused with a plain reason if there is no package or the design changed after it.
- The revision is locked while reviewed; calculations can't be re-run on it.
- **Checklist** from a versioned template (baseline: the 15 categories of blueprint 19.4).
  Results are PASS / FAIL / WARNING / NOT CHECKED / NOT APPLICABLE; FAIL, WARNING and NOT
  APPLICABLE need a note; evidence must be a file of the project.
- **Findings** with category, severity, description, document/field, assignee, due date,
  resolution note and evidence, resolved by, closed by and timestamps.
- **Independent check sign-off** and **approving engineer sign-off**, each with a confirmation
  statement that says it is an internal record, not a permit, interconnection or authority
  approval. Rejecting needs comments and returns the revision to draft.
- Independence enforced by the API: submitter can't check or approve; checker can't approve;
  owners and admins can't approve. Sign-offs, finished rounds, closed findings and template
  items are locked by database triggers.
- Checked in a real browser with four people (owner, designer, checker, approving engineer):
  submit, checklist, finding raised, resolved, closed, check signed, revision approved.

## Database migration

`migrations/versions/20261205_0010_qa_review_checklists_findings_and_signoffs.py` (revision
`4f7b2c9e1a30`, follows `9c2d4e6f8a10`): `qa_checklist_templates`, `qa_reviews`,
`qa_checklist_items`, `qa_findings`, `review_signoffs`, five protect triggers, and the
`qa_evidence` file category. Upgrade, downgrade and re-upgrade run on PostgreSQL 17;
`alembic check` reports no drift.

## Tests (actual results)

- `uv run pytest`: 279 passed, 1 skipped (no signed golden cases). New
  `apps/api/tests/test_reviews.py`: full flow to approval, reject and resubmit with a stale
  package refused, independence and role rules, evidence and assignee checks, sign-off refused
  after a project change, templates, tenant isolation and client roles, database locks.
- `npm test`: 62 passed (new: submit blockers, submit, checker records a result and signs only
  after confirming the statement).
- ruff, ruff format, mypy --strict, eslint, prettier, tsc, vite build: clean.

## Needs Azra

- Your own QA checklist wording and procedure (the baseline only names the blueprint
  categories).
- Whether a one-engineer organisation may ever self-approve (currently never).

# Logo and title block (owner's template)

Design: ADR 0012. Azra supplied its logo and a module layout drawing. Admins now upload the
organisation logo in settings; every generated PDF page has a right-hand title block following
that drawing (consultancy with logo, client, project, location, sheet title, drawing number,
revision table, A to D issue purposes left unticked, scale, sheet number). The logo is
snapshotted by SHA-256 so a package keeps the logo it was made with. Migration
`20261205_0011_organization_logo.py` (revision `7d3e5a9b2c41`).

The two Azra rule administrators are recorded in the project's onboarding note (outside the
repository, as it holds contact details); they are granted at the pilot deployment.
