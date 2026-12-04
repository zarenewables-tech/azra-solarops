# Sprint 3 report — Equipment catalogue and design revisions

Blueprint: Part K Sprint 3; sections 10, 11 (inputs only), 20.3, 20.4, 22.
Done-criterion: *equipment changes cannot silently mutate a previous revision.*
Status: **complete**. The criterion is enforced by copying data into snapshots and by database
triggers that refuse edits to locked revisions; both are covered by tests.

## What works

- **Equipment library** (`/equipment`): manufacturers and equipment models for modules,
  inverters, batteries, PCS, cables, protection devices, switchgear, mounting, transformers and
  other equipment. Search and filter by type and verification state; archive and restore.
- **Ratings with units**: modules, inverters, batteries and PCS have named fields with units (for
  example "Open-circuit voltage (Voc) (V)"). Other types take name/value/unit rows copied from the
  datasheet. Empty fields stay empty; inputs needed by later calculations are listed as
  "engineer review required".
- **Datasheets**: upload (PDF or image, same checks as project files), replace with a new version,
  download. Each model records its datasheet revision.
- **Verification**: Owner, Admin, Design Engineer, QA Checker and Approving Engineer can mark an
  entry verified or rejected with a note, only after a datasheet exists. Any change to ratings,
  model number, datasheet revision or datasheet file sends it back to unverified.
- **Certifications**: scheme or standard as written on the certificate, number, issuer, validity
  dates, certificate file, and engineer review (verified/rejected). Expired certificates are
  flagged. Nothing is looked up or assumed.
- **Design revisions** (`/projects/{id}/design`): start R0 (intake values copied in, design
  temperatures never prefilled), then R1, R2 … each with a reason and trigger (client, AHJ,
  utility/DISCOM, engineering change, equipment substitution, site change). Creating a revision
  locks the previous one permanently.
- **PV system configuration** per revision: target DC/AC capacity (kW), phase, AC voltage (V),
  frequency (Hz), minimum/maximum design cell temperature (°C) with a required source, and notes.
- **Equipment in a revision**: from the library (frozen copy) or customer-supplied/manual (always
  unverified), with quantity and tag. Warnings: no module, no inverter, no design temperatures,
  unverified equipment, no datasheet, missing ratings.
- **Compare** any two revisions: configuration changes and equipment added, removed or changed.
- **Permissions**: `equipment.read` (internal roles), `equipment.manage` (Owner, Admin, PM, Design
  Engineer, CAD Designer), `equipment.verify` (Owner, Admin, Design Engineer, QA Checker,
  Approving Engineer), `design.read` (internal roles), `design.edit` (Owner, Admin, PM, Design
  Engineer). Everything is audited.

## Database migration

`migrations/versions/20261204_0003_equipment_catalogue_and_design_revisions.py` (revision
`8d41c7e2f9a3`, follows `5b2c9e1d7a40`). Adds `equipment_manufacturers`, `equipment_models`,
`equipment_certifications`, `design_revisions`, `pv_system_configurations` and
`project_equipment_snapshots`; makes `files.project_id` nullable for org-level files and adds the
`certificate_evidence` file category; adds the revision-lock triggers. Upgrade, downgrade and
re-upgrade were run against PostgreSQL 17, and `alembic check` reports no drift.

## Tests actually run (2026-12-04)

```
ruff check . / ruff format --check .   → clean
mypy (strict)                          → Success: no issues found in 66 source files
pytest                                 → 169 passed, 1 deselected (integration)
web lint / format / typecheck          → clean
vitest                                 → 34 passed (6 files)
vite build                             → built
```

New API tests: `test_equipment.py` (creation, typed validation, verification rules and reset,
permissions, certifications, archive, org-level downloads), `test_design.py` (R0 warnings,
catalogue edits not changing a snapshot, new revision locking and copying forward, compare,
manual entries unverified, temperature source, permissions, direct database writes to a locked
revision refused) and `test_equipment_design_isolation.py` (another organisation gets 404 on
every catalogue, file and revision path, and 422 when linking a foreign catalogue model).
New web tests: `equipment.test.tsx` and `design.test.tsx`.

## Gaps and risks

- The library is per organisation; there is no shared, Azra-verified library yet (ADR 0004).
- Datasheet values are typed in by people. Automatic extraction from PDFs (with human
  confirmation and page references) is planned with the AI assistant work (Sprint 9).
- Revisions can be drafted and superseded; *approve* and *issue* arrive with the sign-off
  workflow (Sprint 8).
- No calculations run yet. Sprint 4 adds the deterministic calculation engine, which will read
  only snapshot values from a revision.

## Items Azra engineering should review (not blocking development)

- The list of ratings per equipment type and which ones are "needed for calculations"
  (`CALCULATION_INPUTS` in `apps/api/azra_api/equipment/specs.py`).
- Which roles may verify equipment and certifications.
- The wording of the design warnings (`apps/api/azra_api/design/service.py`, `warnings_for`).

## Next sprint

Sprint 4: calculation engine foundations (unit conversion library, typed calculation schemas
with PASS/FAIL/WARNING/NOT CHECKED/NOT APPLICABLE, temperature-corrected voltage and string/MPPT
checks using only verified inputs, calculation run persistence, golden-case harness that accepts
only Azra-signed-off cases).
