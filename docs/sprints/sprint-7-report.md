# Sprint 7 report — Drawings and document pack

Blueprint: Part K Sprint 7; sections 9.3, 18, 19, 20.6, 20.8, 21, 24.
Done-criterion: *a reviewer can generate a consistent draft package from a reference project.*

# Part 1 — Document packages, schedules and calculation reports

Design: ADR 0009. Status: **part 1 done in software.** Single-line diagram, BOQ and DXF follow in
part 2.

## What works

- **Generate draft package** on a design revision (`documents.generate`): the API locks the
  revision, snapshots everything shown into the package (with SHA-256) and queues an RQ job.
  The worker renders:
  - the package index, with revision stamp, document list and every open gap;
  - equipment, string and cable schedules (PDF and CSV);
  - a calculation report for the newest completed run of each module (basis, checks, values,
    warnings and the exact stored inputs).
- Every page: "DRAFT FOR ENGINEERING REVIEW - NOT FOR CONSTRUCTION - NOT ISSUED", the
  disclaimer, and a title block (organisation, project, site, document number and revision,
  draft package number, purpose, drawn by, date, scale, units, jurisdiction and rule pack).
  Checked-by and approved-by stay blank. Landscape A4 for India and Letter for the US.
- Gaps are always visible: unverified jurisdiction label, no rule pack, unverified equipment,
  missing runs, runs made before the design changed, and open FAIL / WARNING / NOT CHECKED.
- The screen polls while a package is generating, says if the worker seems to be down, shows
  failures with a plain message, and lists every earlier package. PDFs are PDF only (not DWG).
- Records are immutable: generated documents are append-only and a finished package can't
  change (database triggers). Generated files can't be uploaded by hand and stay out of the
  intake file list.
- Docker compose runs a `worker` service; CI now generates a package through nginx and downloads
  the PDF.
- Checked in a real browser with a live API and RQ worker: generate, documents appear, PDF
  downloads (desktop and phone width).

## Database migration

`migrations/versions/20261205_0008_document_packages_and_background_jobs.py` (revision
`3e8a6d1f9c54`, follows `5b9e3c7a1d42`): `background_jobs`, `document_packages`,
`generated_documents`, the two protect triggers, and the `generated_document` file category.
Upgrade, downgrade and re-upgrade run on PostgreSQL 17; `alembic check` reports no drift.

## Tests (actual results)

- `uv run pytest`: 264 passed, 1 skipped (no signed golden cases), 1 deselected (integration).
  New: `tests/unit/test_document_engine.py` (order and numbering, blank signatures, every
  notice, schedules as entered, feet display, reproducible PDF bytes, page size per country,
  symbol transliteration, CSV) and `apps/api/tests/test_documents.py` (snapshot and documents,
  downloads, intake list and upload guard, numbering, stale run notice, database locks, RQ
  worker path and duplicate delivery, unreachable queue, render failure, roles and tenant
  isolation).
- `npm test`: 59 passed (new: generate and list documents with notices, failed package,
  generate button hidden without permission).
- ruff, ruff format, mypy --strict, eslint, prettier, tsc, vite build: clean.

## Needs Azra

- Title-block and template preferences (logo, numbering scheme, issue purposes) and sample
  drawings (blueprint 32 item 8). The current layout is a neutral default.

## Gaps and risks

- No logo upload yet; the organisation's display name is used.
- Reports show stored results only; protection schedule and BOQ are not in the package yet.

# Part 2: single-line diagram, BOQ and DXF

## Implemented

- Template single-line diagram built from the revision's strings, inverters and cable runs
  (arrays → inverters → AC nodes, cables labelled). One geometry feeds a PDF sheet, an SVG
  preview on the design screen and a DXF file (R2013, mm, named layers). Missing inverters,
  strings or AC runs show notes; protection, isolators, earthing and metering are not drawn
  and the sheet says so. ADR 0010.
- Unpriced bill of quantities (PDF and CSV) from structured quantities only, with notices for
  module-count mismatches, missing cable lengths and conductor counts.
- Package order: index, SLD, equipment, string and cable schedules, BOQ, calculation reports.
- DXF and PDF bytes are reproducible for the same snapshot. Nothing is labelled DWG.

## Database migration

`migrations/versions/20261205_0009_sld_and_boq_documents.py` (revision `9c2d4e6f8a10`, follows
`3e8a6d1f9c54`): `dxf_file_id` and `svg_file_id` on `generated_documents`, and the new document
types. Upgrade, downgrade and re-upgrade run on PostgreSQL 17; `alembic check` reports no drift.

## Tests (actual results, part 2)

- `uv run pytest`: 270 passed, 1 skipped (no signed golden cases).
- `npm test`: 59 passed (SLD preview and DXF link).
- ruff, ruff format, mypy --strict, eslint, prettier, tsc, vite build: clean.

## Needs Azra engineering verification

- SLD template conventions, symbols and title block; sample drawings (blueprint 32 item 8).
- Protection, earthing and metering data model before anything is drawn for them.
