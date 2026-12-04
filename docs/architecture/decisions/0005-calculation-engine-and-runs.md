# ADR 0005 — Calculation engine, stored runs and golden cases (Sprint 4)

Status: accepted · Date: 2026-12-04

## Decisions

1. **Pure engine package.** `services/calculation_engine` has no FastAPI/SQLAlchemy imports.
   Inputs and outputs are Pydantic models with units in field names; arithmetic is `Decimal` in a
   fixed context (28 digits, round-half-even); floats are refused. The API only gathers inputs
   and stores results.
2. **Only blueprint equations; no invented limits.** `pv_strings` 1.0.0 implements blueprint 11.
   Anything that needs a design factor, jurisdiction limit or manufacturer-specific condition
   (MPPT current, fuse, DC/AC ratio limit, start-up) is NOT CHECKED with the numbers shown, until
   rule packs exist (Sprint 6). A PASS that depends on unverified equipment becomes WARNING.
3. **Values versus checks.** Calculated quantities (no status) are kept apart from checks (one
   of the five blueprint statuses), so no informational number is ever shown as PASS.
4. **Immutable runs.** `calculation_runs` stores the exact input snapshot, its SHA-256,
   provenance (equipment verification, datasheet revision and file, temperature source), output,
   warnings, engine and calculation versions, Git commit, country and jurisdiction status.
   `calculation_results` stores one row per value or check. Both are append-only by trigger.
   Reviewer sign-off on runs will be a separate table (Sprint 8).
5. **Staleness and reproducibility.** A run is "inputs changed since" when the revision's
   current input hash differs. "Check reproducibility" recalculates from the stored input and
   compares outputs field by field.
6. **String layout per revision.** `pv_strings` rows reference the revision's own equipment
   snapshots, are copied forward to the next revision, follow the revision lock trigger, and are
   deleted with their equipment in a draft.
7. **Golden cases.** `calculation_engine.golden` loads `case.json` + `REVIEW_SIGNOFF.md` folders and
   compares listed values within reviewer-agreed absolute tolerances and statuses exactly. The
   test is skipped with a visible reason until Azra supplies signed cases; the Sprint 4
   done-criterion is therefore pending Azra.
