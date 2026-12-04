# Sprint 4 report — Calculation engine foundations

Blueprint: Part K Sprint 4; sections 9.2, 10, 11, 20.4, 25, 26.
Done-criterion: *Azra reviewers approve the first golden cases and results reproduce exactly
within agreed tolerances.*
Status: **software complete; done-criterion blocked on Azra** (no signed golden cases yet).

## What works

- **Units library** (`calculation_engine/units.py`): exact m/ft, mm/in, °C/°F/K, W/kW, VA/kVA,
  Wh/kWh, %/°C to 1/°C, mm²/kcmil (circular-mil definition) and nominal AWG diameter/area (ASTM
  B258 geometric definition; not a cable table). Unknown pairs raise an error, floats are refused.
- **Typed results**: calculated values (with formula, unit and any missing inputs) and checks
  (exactly PASS, FAIL, WARNING, NOT CHECKED, NOT APPLICABLE, with the compared numbers and an
  explanation).
- **PV string calculation** `pv_strings` 1.0.0 (method: `docs/engineering-methods/pv-strings.md`):
  Voc,cold, Vmp,hot, Vmp,cold; string-length limits and feasible lengths; string voltage checks
  against inverter maximum DC voltage, module maximum system voltage and the MPPT range; MPPT
  number; DC power per inverter against its maximum; module count against the revision; DC
  capacity, AC capacity and DC/AC ratio. Current, fuse, start-up and ratio-limit checks are NOT
  CHECKED (no rule pack yet), with the numbers shown. Unverified equipment turns a PASS into a
  WARNING.
- **String layout** per revision (screen and API), copied forward and locked with the revision.
- **Stored runs**: inputs, SHA-256, provenance, outputs, versions, Git commit, country and
  jurisdiction status; append-only in the database; "inputs changed since calculation" flag;
  "Check reproducibility" button.
- **Golden-case harness** and a template for Azra engineers
  (`docs/engineering-methods/golden-case-template/`).
- **Permissions**: `calculations.read` (internal roles), `calculations.run` (Owner, Admin, PM,
  Design Engineer, QA Checker, Approving Engineer).

## Database migration

`migrations/versions/20261204_0004_pv_strings_and_calculation_runs.py` (revision `3f6a9b1c8e25`,
follows `8d41c7e2f9a3`): `pv_strings`, `calculation_runs`, `calculation_results`, the revision
lock trigger on `pv_strings` and append-only triggers on runs and results. Upgrade, downgrade and
re-upgrade were run against PostgreSQL 17; `alembic check` reports no drift.

## Tests actually run (2026-12-04)

```
ruff check / ruff format --check   → clean
mypy (strict)                      → Success: no issues found in 76 source files
pytest                             → 195 passed, 1 skipped (no signed golden cases), 1 deselected
web lint / format / typecheck      → clean
vitest                             → 37 passed (6 files)
vite build                         → built
```

New tests: `tests/unit/test_units.py`, `tests/unit/test_pv_strings.py` (hand-worked synthetic
numbers, missing data, unverified downgrade, reproducibility under a different decimal context),
`tests/unit/test_golden_cases.py`, `apps/api/tests/test_calculations.py` (runs, provenance,
staleness, reproduce, append-only triggers, string locking and copy-forward, permissions,
isolation), web `design.test.tsx` additions. A browser run against a live API was also done.

## Gaps and risks

- **No signed golden cases**: the engine is verified only against hand-worked synthetic numbers.
- No rule packs, so current and fuse checks are not performed (Sprint 6).
- Module current is not temperature-corrected; bifacial gain and mismatch are not modelled.
- kW/kVA conversion needs a power factor and is not a unit conversion; it is left to the AC
  modules (Sprint 5/6).

## What Azra engineering must provide

1. **At least 3 golden cases** for the PV string calculation (India and US mix if possible), each
   with the datasheet values used, the design temperatures and their source, the string layout,
   your own checked results, a tolerance, and a signed `REVIEW_SIGNOFF.md`.
2. A review of `docs/engineering-methods/pv-strings.md`, including the simplifications listed.
3. A decision on how the start-up voltage condition should be checked.

## Next sprint

Sprint 5: cable calculation modules. It needs **verified ampacity tables from Azra** (blueprint
12 and 26); until then the cable module will report "ampacity data unavailable — engineer
selection required" and only run voltage drop.
