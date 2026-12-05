# ADR 0012: Organisation logo and drawing title block

- Status: accepted
- Date: 2026-12-05
- Sprint: 8
- Blueprint: 19.1, 19.2, 20.1 (`logo_file_id`), section 32 item 8 (owner's template)

## Context

Azra supplied its logo and a module layout drawing whose right-hand title block is the house
style. Generated sheets should follow it without putting any customer branding into the code.

## Decision

- **Logo as tenant data.** `organizations.logo_file_id` points to an organisation-level file
  (category `organization_logo`). Admins upload it in organisation settings
  (`POST /organizations/{id}/logo`, PNG or JPEG). The image is decoded and re-encoded as PNG,
  scaled to at most 800 px, so only pixels are kept. It can't be set through project uploads.
- **Snapshot.** A package snapshot records the logo's file id and SHA-256, the client's company
  name and the site coordinates. The worker draws the logo only if the stored bytes still match
  the SHA-256, so a package always shows the logo it was generated with. Removing or replacing
  the logo affects new packages only.
- **Title block.** A 64 mm panel down the right edge of every PDF page, following the supplied
  drawing: consultancy (organisation name and logo), client, project, location, sheet title,
  drawing number, revision and package, jurisdiction, rule pack, confidentiality and units
  note, date, prepared by, checked by and approved by (blank), a revision table, the A to D
  issue purposes (information, approval, construction, as built) with **no box ticked** and a
  "not issued - draft for internal review" line, scale and sheet number. The DXF title text
  carries the same identity fields.
- Third-party logos on the supplied drawing (for example a developer's) are not reproduced.
  A developer field and a north arrow are left out until the data model holds them.

## Consequences

- Ticking an issue purpose and filling checked/approved names belongs to the issue workflow
  (Sprint 8 part 3), from recorded sign-offs only.
