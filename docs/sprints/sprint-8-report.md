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

# Part 2 — Client portal, comments and client decisions

Design: ADR 0013. Status: **part 2 done in software.**

## What works

- **Client users**: inviting a Client Admin or Client Viewer asks which client company they
  belong to. They see only the **Client portal**: no internal projects, files, equipment or
  rules pages (the API refuses them with 403).
- **Share for client review** (owners, admins, project managers) from the project page. Only a
  revision approved in internal review can be shared; the client's users get an email with the
  portal link.
- **Portal**: the client sees their own company's shared projects, downloads the PDF, CSV and
  DXF files of the shared package, and a notice that the documents are not issued and that a
  client decision is not a permit, utility, DISCOM or authority approval.
- **Comments** on the package or a document, with an optional location note and replies.
  The project team can reply, add internal-only notes and resolve comments.
- **Decision**: the Client Admin accepts or requests a revision (a description is required) and
  confirms the statement shown. The person who shared it gets an email. Withdrawing a share
  hides it from the client.
- Isolation tested: another client company of the same organisation, another organisation, and
  internal users can't reach the portal data; downloads are limited to the shared files.
- Checked in a real browser: owner shares R0, client admin downloads a PDF, comments, requests a
  revision; the team sees the comment and the decision.

## Database migration

`migrations/versions/20261205_0012_client_reviews_comments_and_client_users.py` (revision
`9c1e4b7d2a58`, follows `7d3e5a9b2c41`): `client_id` on memberships and invitations with a
`NOT VALID` check, `client_reviews`, `comments`, two protect triggers. Old client memberships
without a client are suspended. Upgrade, downgrade and re-upgrade run on PostgreSQL 17;
`alembic check` reports no drift.

## Tests (actual results)

- `uv run pytest`: 291 passed, 1 skipped (no signed golden cases). New
  `apps/api/tests/test_portal.py`: share, comment, accept; request changes; withdraw and
  re-share; client isolation; invitation rules; database locks. `test_roles.py` updated.
- `npm test`: 68 passed (new: portal list, revision request, viewer read-only, empty state,
  sharing from the project page, client invitation).
- ruff, ruff format, mypy --strict, eslint, prettier, tsc, vite build: clean.

## Gaps

- Client users can't upload files or invite colleagues yet.
- Sharing and client decisions don't change the project status automatically.
- Issued packages, filling the title block's checked/approved names and version compare: done
  in part 3 below.

# Polish fixes (screen tour)

- Numbers come back without database padding (for example 415 V, not 415.000 V) on every
  screen and in generated documents. Only the text changes; values are not rounded.
- Single-line diagram (template version 1.1.0): wider spacing between columns, box text and
  wire labels shortened to fit, labels placed so they never overlap each other or a box, links
  within one column drawn along its side, labels drawn above the wires.
- Dashboard: shortcuts to the main areas instead of placeholder text.
- Audit log: each event as a plain sentence, the person's name, and details in words (role
  names, changed fields with units); identifiers and fingerprints are left out of the wording
  but kept in the stored record.

# Part 3 — Issued packages and version compare

Design: ADR 0014. Status: **part 3 done in software. Sprint 8 is complete.**

## What works

- **Issue card** on an approved revision. An approving engineer chooses the purpose (A for
  information, B for approval, C for construction, D as built), may add a note, confirms the
  statement and issues. The approved draft package is rendered again unchanged as an issued
  package: the purpose is ticked, prepared/checked/approved by are filled from the recorded
  sign-offs, and the red stamp says the issue is not a permit, interconnection or authority
  approval. No seal or signature is drawn. Package notices (for example the unverified
  jurisdiction label) are shown before issuing and stay on every issued sheet.
- **Refused** for anyone but an approving engineer, for the person who submitted the revision
  for review, while the client is still reviewing, after the client requested changes, or when
  the project changed after approval.
- **Locked**: the revision becomes issued at once and can't change; no new draft packages are
  made for it; changes need a new revision. Issued packages and documents can't be edited or
  deleted (database triggers). A failed render can be retried, keeping the same purpose.
- **Client portal**: the client sees and downloads the issued documents of a revision they
  reviewed.
- **Compare package versions** on the project page: any two finished packages, with changes by
  section (project, equipment, strings, cables, calculations, issue details) and documents and
  notices added or removed.
- Checked in a real browser: designer, checker and approver take a synthetic project to
  approval; the approver issues it for approval; the issued package shows "approved by" on every
  document; the issued PDF title block shows the names and the ticked purpose; the compare card
  shows the draft and the issued package have the same design content.

## Database migration

`migrations/versions/20261205_0013_issued_document_packages.py` (revision `4f7a2c9e1b63`,
follows `9c1e4b7d2a58`): issue columns on `document_packages` with a consistency check, one
live issue package per revision (partial unique index), and the package trigger extended to
freeze the issue columns. Upgrade, downgrade and re-upgrade run on PostgreSQL 17;
`alembic check` reports no drift.

## Tests (actual results)

- `uv run pytest`: 304 passed, 1 skipped (no signed golden cases). New
  `apps/api/tests/test_issue.py` (issue flow and roles, client blockers, client sees issued
  documents, compare and tenant isolation, failed-render retry, database locks) and a document
  engine test for the issued title block.
- `npm test`: 75 passed (new: issuing from the Issue card, blockers, other roles, compare card,
  issued documents in the portal).
- ruff, ruff format, mypy --strict, eslint, prettier, tsc, vite build: clean.

## Needs Azra

- Confirm the four issue purposes match Azra's drawing practice (they follow the title-block
  template Azra supplied).
- Whether an organisation with a single engineer may issue its own work (currently refused).

## Gaps

- Issuing does not change the project status (for example to delivered) automatically.
- Comparing PDFs page by page is not offered; the comparison is on the stored design data.
