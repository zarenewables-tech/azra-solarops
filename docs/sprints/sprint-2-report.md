# Sprint 2 report — Clients, projects and intake

Blueprint: Part K Sprint 2; sections 3, 4.2, 5.2, 7.2, 9.1, 20.1–20.2, 21.3, 22, 23.
Done-criterion: *a user can create a complete India or US project record and upload source files.*
Status: **complete**. The criterion is met and covered by the API tests and the CI Docker smoke test.

## What works

- **Clients and contacts** (`/clients`): create with contacts, search, archive and restore, one
  primary contact per client, project count per client. Audited.
- **Projects** (`/projects`): list with search, status and country filters, sorting, paging and CSV
  export (formula-injection safe). Automatic numbering `PRJ-0001` per organisation, or a custom
  number that must be unique per organisation (case-insensitive).
- **Six-step wizard** (`/projects/new`, then `/projects/{id}/edit?step=N`): basic data → location
  and authority → electrical system → equipment → scope and deliverables → uploads and
  completeness. Each step has *Save and continue* and *Save draft and exit*; the project remembers
  its step, and the project page offers *Continue intake (step N)*.
- **Country separation**: the country pack (India or US) is chosen once and cannot change. India
  shows DISCOM, SERC, consumer category, sanctioned demand (value + kW/kVA), metering arrangement
  and electrical inspector/CEIG applicability with source. US shows AHJ, utility, county, city,
  adopted NEC edition **with its source**, local amendments, building/fire notes, interconnection
  reference and PE stamp status with evidence. The server refuses India fields on a US project and
  the reverse.
- **Jurisdiction warning**: every project shows “Engineering worksheet — jurisdiction compliance
  not verified” with a country-specific explanation. An engineering reviewer (Owner, Admin, PM,
  Design Engineer, QA, Approving Engineer) must acknowledge it; the acknowledgement records who and
  when, never removes the label, and is cleared if the authority data changes. There is no green
  “compliant” state anywhere.
- **PM Surya Ghar flag**: only on India projects, off by default, refused for US projects.
- **Intake checklist** (policy version `2026-12-04.1`): 9–10 required and 10–12 recommended items
  depending on country and project type. Required items gate Ready for Engineering, Engineering in
  Progress, Internal QA and Client Review. Saving incomplete projects is always allowed.
- **Statuses**: all 17 blueprint statuses. *Approved for issue* and *Delivered* are refused until
  the sign-off workflow exists (Sprint 8). Status changes accept a note.
- **Timeline**: every create, update, authority change, acknowledgement, deliverable change, file
  upload, intake check and status change is listed with who and when. The table is append-only
  (database trigger). Important events are also written to the audit log.
- **Files**: upload with category, description and optional “new version of”. Allowed: PDF, PNG,
  JPEG, HEIC/HEIF, TIFF, DWG, DXF, XLSX, DOCX, CSV, TXT, each checked by content signature.
  Macro-enabled Office files, archives, executables and renamed files are refused. SHA-256 stored,
  50 MB default limit, 300 uploads per user per hour, download as attachment, downloads audited.
  Earlier versions stay downloadable.
- **Permissions**: new permissions `clients.read/manage`, `projects.read/create/update/status`,
  `files.read/upload` and `jurisdiction.acknowledge` (matrix in `azra_api/identity/roles.py`).
  Client-portal and external roles see no projects or files until the portal (Sprint 8).

## Database migration

`migrations/versions/20261204_0002_clients_projects_intake_files.py` (revision `5b2c9e1d7a40`,
follows `740316b0a4ee`). Adds `clients`, `client_contacts`, `projects`,
`project_authority_profiles`, `project_deliverables`, `project_activity_events` (with append-only
trigger) and `files`. Upgrade, downgrade and re-upgrade were run against PostgreSQL 17, and
`alembic check` reports no drift.

## Tests actually run (2026-12-04)

```
make check
  ruff check .                → All checks passed!
  ruff format --check .       → clean
  mypy (strict)               → Success: no issues found in 55 source files
  pytest                      → 155 passed, 1 deselected (integration) in ~29 s
  web lint / format / types   → clean
  vitest                      → 25 passed (4 files)
  vite build                  → built
```

New API tests: `test_clients.py`, `test_projects.py`, `test_files.py`, `test_intake_policy.py`,
`test_file_validation.py`, `test_file_storage.py`, plus 3 new organisation-isolation tests in
`test_tenant_isolation.py`. They cover every Sprint 2 endpoint from another organisation's
paths, B's ids through A's paths, linking B's client or file into A's project, and list, search
and CSV leakage. Each case must answer 404 (or 422 for linking).

Docker check (local): the API image was rebuilt and run with the `api-files` volume. Sign-up →
create project → upload PDF → download gave identical bytes, and an `.exe` got 415. The file
was stored under a server-generated key. CI repeats this through nginx.

## Gaps and risks

- **Malware scanning is not available**: files show “Not virus-scanned”. A scanner (e.g. ClamAV
  sidecar) is planned with deployment hardening in Sprint 10.
- **Local disk storage**: files live on the API server's volume. Back it up with the database
  until the S3-compatible private bucket backend arrives (Sprint 10).
- The upload size limit is enforced after the request body is received (and by `Content-Length`
  and nginx up front). Chunked uploads without a length are bounded by nginx (51 MB).
- No project deletion: a project can be cancelled or closed. Deletion and retention rules belong
  with data-retention work (Sprint 10).
- Equipment in the wizard is free-text and unverified. The catalogue, datasheet verification and
  snapshots arrive in Sprint 3.

## Items Azra engineering should review (not blocking development)

- The intake policy's required vs recommended split (`apps/api/azra_api/projects/intake.py`). It
  checks presence of information only. Changes are a code change with a policy version bump.
- The wording of the jurisdiction acknowledgement statement (`ACKNOWLEDGEMENT_STATEMENT` in
  `apps/api/azra_api/projects/service.py`).
- Which roles may acknowledge an unverified jurisdiction (currently Owner, Admin, PM, Design
  Engineer, QA, Approving Engineer).

## Next sprint

Sprint 3: equipment catalogue and design revisions (manufacturers, equipment models, datasheet
upload and verification state, evidence-linked certifications, project equipment snapshots, PV
system configuration and immutable design revisions).
