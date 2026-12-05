# ADR 0014: Issued packages and package version compare

- Status: accepted
- Date: 2026-12-05
- Sprint: 8 (part 3)
- Blueprint: 7.2 steps 11-14, 7.3 ("approver authorises issue"), 7.4 ("never overwrite a
  previously issued package"), 19.2 (revision and issue purpose; drawn, checked, approved by),
  19.3 (PDF for issued documents), 20.6 (`generated_documents.approved_by`), APP-24

## Context

An internally approved revision must be issued as a final, immutable package that names who
prepared, checked and approved it, without the software ever inventing a name, seal or
signature, and without claiming any permit or authority approval. Engineers also need to see
what changed between two package versions.

## Decision

- **Who issues.** New permission `documents.issue`, approving engineers only. The person who
  submitted the revision for review can't issue it.
- **What is issued.** Only an `approved` revision whose approval record is complete (approved
  QA review, check and approval sign-offs, ready package). The draft package the reviewers
  signed is re-rendered unchanged as a new package of kind `issue` with the next package
  number. Its snapshot adds an `issue` block: purpose A-D (blueprint title-block purposes),
  prepared by (who generated the approved draft), checked by and approved by (names stored in
  the sign-offs), approval date, issuer, source package and an optional note.
- **Refused when** the project changed after approval (same content-fingerprint check as the
  sign-offs), the client is still reviewing the revision, or the client's latest decision on it
  was "changes requested". Package notices (for example an unverified jurisdiction) are shown
  before issuing and stay on the issued documents.
- **Title block.** The chosen purpose is ticked, the names fill prepared/checked/approved, the
  stamp reads "ISSUED FOR ... - NOT A PERMIT, INTERCONNECTION OR AUTHORITY APPROVAL", and the
  disclaimer and jurisdiction label are unchanged. No seal or signature image is drawn.
  Document engine 1.1.0, templates 1.1.0.
- **Records.** The revision becomes `issued` (and `issued_at` set) when the issue is requested;
  the existing revision trigger then locks it for good, and no new draft packages are made for
  it. Each issued document gets `issue_status = issued` and `approved_by`/`approved_at` from the
  approval sign-off. `document_packages` gains `package_kind`, `source_package_id`,
  `approval_signoff_id`, `issue_purpose` and `issued_by`, tied together by a check constraint;
  the package trigger now also freezes these columns. A partial unique index allows one issue
  package per revision that has not failed, so a failed render can be retried with the same
  purpose and nothing else.
- **Client portal.** Client users see the issued package of a revision they reviewed (share not
  withdrawn) and can download its files. Nothing else is shared automatically.
- **Compare.** `GET .../projects/{id}/document-packages/compare?base=&other=` diffs two stored
  package snapshots of the same project: project fields, equipment (by tag), strings (by
  inverter and MPPT), cables (by tag), calculation runs (versions, inputs and results) and issue
  details, plus documents and notices added or removed. Who requested a package and when are
  left out. At most 500 changes are returned.
- The content fingerprint ignores the `issue` block, so an issued package has the same content
  fingerprint as the draft it came from.

## Consequences

- Issuing is never a permit, interconnection, utility, DISCOM or authority approval. Any
  required professional seal is applied outside the software by the professional.
- Changes after issue need a new revision; the issued revision and its packages stay
  retrievable.
