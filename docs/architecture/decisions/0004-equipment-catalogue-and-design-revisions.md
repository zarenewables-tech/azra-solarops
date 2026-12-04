# ADR 0004 — Equipment catalogue, snapshots and immutable design revisions (Sprint 3)

Status: accepted · Date: 2026-12-04

## Context

Blueprint Part K Sprint 3 asks for a manufacturer and equipment model catalogue, datasheet upload
and verification state, evidence-linked certifications, project equipment snapshots, PV system
configuration and design revisions. Done-criterion: *equipment changes cannot silently mutate a
previous revision.* Blueprint 20.3 describes the catalogue tables without an `organization_id`
and refers to "a global catalogue"; 20.4 describes `design_revisions` and
`pv_system_configurations`.

## Decisions

1. **The catalogue is organisation-scoped for now (deviation from blueprint 20.3).** Every
   `equipment_manufacturers`, `equipment_models` and `equipment_certifications` row carries
   `organization_id` and is invisible to other organisations. Reasons: CLAUDE.md rule 13 (tenant
   isolation on every endpoint) and rule 6 (no invented ratings or certification status). A shared
   catalogue would need someone to own and verify its data; Azra has not yet named that process.
   A later "Azra-verified shared library" can be added as a separate, read-only source that
   organisations copy from, without changing the snapshot model.
2. **Typed specifications with units in the field names.** `equipment/specs.py` defines one
   Pydantic model per type (module, inverter, battery, PCS) with `extra="forbid"` and names such
   as `voc_v`, `temp_coeff_voc_pct_per_c`. Other types use a list of `{name, value, unit}`
   parameters copied from the datasheet. Values are stored as decimal strings in JSONB. Only
   internal consistency is checked (min ≤ max, Vmp ≤ Voc, Imp ≤ Isc); nothing is filled in.
   `missing_fields` lists the inputs later calculations will need so the UI can say
   "engineer review required".
3. **Verification needs evidence and is reset by change.** A model can only be marked verified by
   a role with `equipment.verify` and only after a datasheet is uploaded. Changing the model
   number, datasheet revision, specifications or datasheet file returns it to unverified. A
   certification can only be verified after its certificate file is uploaded; expiry is shown,
   never inferred.
4. **Snapshots, not references.** Adding equipment to a design revision copies the manufacturer,
   model, datasheet revision, specifications, datasheet file and verification status into
   `project_equipment_snapshots`. Later catalogue edits do not reach existing snapshots. Manual and
   customer-supplied entries are always unverified. Archived catalogue entries cannot be added.
5. **Revisions are immutable once superseded or issued.** R0 starts from the intake values (never
   the design temperatures). Creating the next revision requires a reason and a non-initial change
   source, supersedes the current draft and copies its configuration and snapshots forward with a
   shared `lineage_id` so comparisons can track the same item across revisions. Only one draft may
   exist per project (partial unique index).
6. **The database enforces the lock, not just the API.** Triggers refuse any insert, update or
   delete of snapshots and PV configurations whose revision is not `draft`, refuse deleting a
   revision, and refuse updating a revision that is `superseded` or `issued`. A test writes
   directly to the database to prove it.
7. **Org-level files.** Datasheets and certificates are stored through the same `FileStorage`
   interface with `files.project_id` NULL and an all-zero project segment in the storage key, and
   are downloaded through `/equipment/files/{id}/download`, which only serves org-level files of
   the caller's organisation.

## Consequences

- Each organisation maintains its own equipment data and verification; nothing is shared between
  customers.
- Calculations (Sprint 4+) read snapshot values from a revision, never the live catalogue, so a
  calculation run is reproducible from the revision it was run on.
- Approve and issue actions on revisions arrive with the sign-off workflow (Sprint 8); the status
  values and trigger behaviour already exist.
