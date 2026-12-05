# ADR 0011: Internal QA review, findings and sign-off

- Status: accepted
- Date: 2026-12-05
- Sprint: 8 (part 1)
- Blueprint: 6 (roles and segregation), 7.2 steps 9-11, 19.4, 20.6, 21, 24

## Context

A checker must be able to reject a design revision and raise findings, and every issue needs an
authorised sign-off with identity, role, timestamp and design revision. Reviewers must sign
against exactly what they saw, and nobody may check or approve their own work.

## Decision

- **Review rounds.** A draft revision is submitted against its newest ready document package.
  The submit is refused unless the package's *content fingerprint* equals the revision's
  current content (`documents.service.content_sha256`: the package snapshot without who asked
  and when). Submitting sets the revision to `in_review`, which locks it (existing triggers), and
  calculation runs are refused while a revision is in review, approved or issued.
- **Checklist templates.** Organisation-owned, versioned and immutable (trigger). The baseline
  template is the fifteen categories of blueprint 19.4, created on first use. Admins create new
  templates or retire old ones. A round copies the template's items.
- **Checklist results** use exactly the five statuses. FAIL, WARNING and NOT APPLICABLE need a
  note. Evidence must be a file of the same project; checkers may upload files in the new
  `qa_evidence` category only.
- **Findings** carry the blueprint 19.4 fields. Flow: open → resolved (design team, with a note)
  → closed (checker, not the person who resolved it), or reopened. Closed findings are locked.
- **Sign-offs** are append-only records (trigger) holding the reviewer's name and role at the
  time, decision, comments, the confirmation statement, revision code, package and content
  fingerprint. No signature image or seal is generated; `signature_evidence_id` stays empty.
- **Independence.** The check needs `qa.check` (QA checker, approving engineer) and the
  approval needs `review.approve` (approving engineer only; owners and admins can't approve).
  The submitter can't check or approve, and the checker can't approve the same round.
- **Gates.** Check approval needs no NOT CHECKED or FAIL items and every finding on the revision
  closed. Approval needs a signed check. Both are refused if the project changed since submit
  (for example jurisdiction label or rule pack), because the package no longer shows it.
  Either reviewer can reject with comments, which returns the revision to draft.
- An approved revision is an internal record. It is not issued to the client, and it never
  stands in for a permit, interconnection or authority approval. A new revision may follow an
  approved one; the old one becomes superseded and its review record stays.

## Consequences

- Organisations with one engineer can't self-approve; they need a second qualified person.
  An organisation-level policy switch may be added later if Azra decides it is acceptable.
- Issuing to the client, comments and revision requests follow in Sprint 8 parts 2 and 3.
