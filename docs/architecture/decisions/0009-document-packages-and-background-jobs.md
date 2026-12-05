# ADR 0009 — Document packages, PDF route and background jobs

Status: accepted (Sprint 7, part 1) · Date: 2026-12-05

## Context

Blueprint 19, 21 and Part K Sprint 7 ask for a template engine with a title block, schedules,
a calculation report PDF and a package index with a revision stamp. Generation must run as a
background job with visible progress and retry status (blueprint 24). The blueprint leaves two
choices open: RQ or Celery for jobs, and HTML + Playwright or ReportLab for PDFs.

## Decision

1. **RQ** for background jobs (queue `documents`). It needs only the Redis we already run, has
   one moving part (`rq worker`), and supports retries. Celery's extra features (beat, routing,
   result backends) are not needed yet. A `background_jobs` row records status, attempts, a
   short error code and a user-safe message; the UI reads that row, not Redis.
   `JOB_BACKEND=inline` runs the job in the API process (tests, single-process demos).
2. **ReportLab** for PDFs. Pure Python, no browser in the API image, and byte-for-byte
   reproducible output in invariant mode. Text outside the built-in fonts' character set is
   written out (`≤` → `<=`, `Σ` → `sum`) instead of being dropped.
3. **Snapshot at request, render in the job.** Generating a package locks the revision, gathers
   everything shown (project, equipment snapshots, strings, cable runs, the newest completed run
   of each calculation, jurisdiction and rule-pack state) into `document_packages.input_snapshot`
   with its SHA-256, and queues the job. The job renders only that snapshot, so retries and
   duplicate deliveries give the same documents. Package numbers increase per project.
4. **Documents are drafts.** Every page carries "DRAFT FOR ENGINEERING REVIEW - NOT FOR
   CONSTRUCTION - NOT ISSUED", the disclaimer, and a title block whose checked-by and
   approved-by fields stay blank. `generated_documents.approved_by` stays empty until the
   review and issue workflow (Sprint 8). The package index lists every gap: unverified
   jurisdiction, no rule pack, unverified equipment, missing or out-of-date calculation runs,
   and open FAIL / WARNING / NOT CHECKED results.
5. **Immutable records.** Database triggers make `generated_documents` append-only and lock a
   package once it is ready or failed (its snapshot can never change). Files are stored with
   category `generated_document`, which cannot be uploaded by hand and is kept out of the
   intake file list. Downloads use the existing file endpoint and permission checks.
6. **Formats.** PDF for every document; CSV (UTF-8 with BOM) for schedules. PDFs are never
   described as DWG. Page size: landscape A4 for India, landscape Letter for the US. Lengths
   are SI; imperial projects also show feet, converted only for display.

## Consequences

- A worker process is part of the stack (`worker` service in docker compose, `make worker`
  locally). If it is down, packages stay "generating" and the screen says so after 30 seconds;
  if Redis is unreachable the request records a failed package with a clear message.
- Single-line diagrams, BOQ and DXF arrive in part 2 as further document types.
