# ADR 0006 — Cable tables and cable runs

Date: 2026-12-04 · Status: accepted · Sprint 5

## Context

Blueprint section 12 requires voltage drop, ampacity with derating and an optional short-circuit
check, and forbids generic ampacity tables. CLAUDE.md rules 6, 8, 9 and 12 forbid invented data,
require sources and reviewers, require an explicit "engineer review required" state and keep
earlier runs immutable.

## Decision

1. **Cable tables are organisation-scoped reference data** (`cable_tables`, `cable_table_rows`),
   like the equipment catalogue (ADR 0004). Each table records its country (IN or US), source
   reference (publisher, document, edition, table number as printed), source document file,
   conductor material, insulation, temperature rating, installation method and the bases of its
   ampacity and R/X columns. Rows hold the size label, area in mm², base ampacity, R and X, each
   optional, exactly as printed. The software ships no data.
2. **Verification locks a table.** Only a user with `equipment.verify` can verify, and only once a
   source document and at least one size exist. A database trigger refuses any change to a
   verified table or its rows (archiving excepted) and any delete. Corrections use "make a copy",
   which starts unverified and without the source document. A rejected table goes back to
   unverified when edited.
3. Tables reuse the equipment permissions (`equipment.read/manage/verify`) instead of adding new
   ones: they are catalogue data maintained by the same people.
4. **Cable runs belong to a design revision** (`cable_runs`), follow the existing revision lock
   trigger and are copied forward to a new revision. Runs point at a table row by id (RESTRICT),
   so a size used by a run cannot be deleted. A run can only use a table of its project's country.
5. The calculation service now has a **module registry** (`pv_strings`, `cables`), so input
   gathering, input hashing, staleness and reproduction work per module, and new modules plug in
   without copying the run logic. Each run snapshots the full table rows it used, so a run stays
   reproducible even if an unverified table is later edited.
6. Until rule packs exist (Sprint 6), derating factors are engineer-entered, the ampacity result is
   at best WARNING, and protective-device and terminal-temperature checks are NOT CHECKED.

## Consequences

- Nothing can be calculated against real tables until Azra engineers enter and verify them.
- An unverified table can still change under a superseded revision's cable run. Stored runs are
  unaffected (they snapshot the rows), and every result using an unverified table is WARNING at
  best. Verified tables cannot change at all.
- Parallel conductors, derived design currents and resistance temperature correction are left for
  review (see `docs/engineering-methods/cables.md`).

## Addendum (2026-12-04): importing tables from a file

`POST .../cable-tables/import` creates several tables from one JSON file (`azra-cable-tables/1`),
all unverified, optionally linking one source document to all of them. Import never verifies:
each table still needs an engineer's check against the source.

Data transcribed from a published standard is not committed to this repository or shipped to
every organisation, because standards are copyrighted and licensed per purchaser. Azra keeps its
transcription of IS 3961 (Part 6):2016 in its own project files
(`cable-data/IS3961-Part6-2016-current-ratings.json`) and imports it into its own organisation.
