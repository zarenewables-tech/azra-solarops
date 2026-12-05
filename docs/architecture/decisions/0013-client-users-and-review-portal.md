# ADR 0013: Client users and the client review portal

- Status: accepted
- Date: 2026-12-05
- Sprint: 8 (part 2)
- Blueprint: 6 (Client Admin, Client Viewer), 7 step 12, 20 (`comments`), APP-25, 27 (a customer
  sees no other customer's projects)

## Context

The blueprint asks for a secure portal where the client reviews the package, comments, and
approves or requests a revision, without seeing other customers' projects and without the
software claiming any permit or authority approval.

## Decision

- **Client users belong to one client company.** `organization_memberships.client_id` and
  `invitations.client_id` link a Client Admin or Client Viewer to one client record of the
  organisation. A database check makes the link required for client roles and forbidden for
  internal roles (added `NOT VALID`, so rows from before this change stay readable; every new
  or changed row is checked; the migration suspends old client memberships without a client).
  A member can move between Client Admin and Client Viewer, but never between client and
  internal roles: that needs a new invitation.
- **Client roles never use the internal APIs.** They have `org.read` plus `portal.read`;
  Client Admin also has `portal.comment` and `portal.decide`. Every portal route checks the
  permission, then filters by the organisation and by the caller's own client company.
- **Sharing.** `client_reviews` records one package shared with the project's client. Only a
  design revision **approved in internal review** can be shared, and the shared package is the
  one the approving engineer signed (`qa_review_id`, `document_package_id`). One review waits
  for the client per project at a time; the same revision can't be shared again with the same
  client unless the earlier share was withdrawn. Sharing is limited to owners, admins and
  project managers (`client_review.share`) and emails the client's users a portal link.
- **What the client sees.** Projects of their own client that have a share that is not
  withdrawn; for each share, the package's documents (PDF, CSV, DXF; downloads limited to those
  file ids and audited as `portal.file_downloaded`) and comments marked visible to the client.
  If the project is later linked to another client, earlier shares disappear for the first
  client.
- **Comments** (`comments` table, blueprint 20): author, side (client or project team), text,
  optional document and location note (`anchor_json`), optional reply, visibility (client or
  project team only), open or resolved. Text never changes after posting (database trigger);
  only the status can. Clients comment while the review is open; the team
  (`client_review.respond`) can reply, add internal notes and resolve.
- **Client decision.** A Client Admin accepts the documents or requests a revision (a
  description is required), and must confirm the statement shown. The stored statement for an
  acceptance says it records the client's review only and is not a permit, utility, DISCOM or
  authority approval and does not replace engineering sign-off. Decided and withdrawn reviews are
  locked by a database trigger. The internal revision status does not change: a requested
  revision is made as a new design revision that goes through internal review again.
- Every share, withdrawal, comment, status change and decision is a project activity and an
  audit event.

## Consequences

- The PDF title blocks still say "not issued - draft for internal review"; issuing documents and
  filling the title block's checked/approved names come with issued packages (Sprint 8 part 3).
- Client users can't upload files yet, and a Client Admin can't invite colleagues; the
  organisation invites them. Both are follow-ups.
- Project status is not changed automatically by sharing or by a client decision; the project
  manager sets it.
