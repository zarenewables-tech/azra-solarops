# Sprint 5 report — Cable calculation modules

Blueprint: Part K Sprint 5; sections 9.2, 12, 20.4, 25, 26.
Done-criterion: *reviewer-verified cable test cases pass and incomplete data never produces false
approval.*
Status: **software complete; done-criterion blocked on Azra** (no verified cable tables or signed
cable golden cases yet). Incomplete data produces NOT CHECKED or WARNING, never a false PASS.

## What works

- **Cable engine** `cables` 1.0.0 (`services/calculation_engine/cables.py`, method note
  `docs/engineering-methods/cables.md`): DC, single-phase and three-phase voltage drop (R and X
  from the table; resistance-only with a warning when X is absent), corrected ampacity from
  engineer-entered derating factors with sources, candidate sizes, adiabatic short-circuit check.
  "ampacity data unavailable — engineer selection required" when the table, size or ampacity is
  missing. Ampacity is at best WARNING while no rule pack exists. Protective-device and terminal
  checks are NOT CHECKED. A PASS relying on an unverified table becomes WARNING.
- **Cable tables** (`/equipment/cable-tables`): create (country IN or US, source reference,
  material, insulation, temperature rating, installation method, ampacity and R/X bases), add or
  remove sizes (mm², or AWG/kcmil converted exactly), attach the source document, verify or reject,
  copy, archive. Verified tables are locked in the API and by a database trigger.
- **Cable runs** per design revision (design page): circuit, from/to, length, design current and
  basis, voltage, power factor (AC only), table and size, derating factors with sources,
  voltage-drop limit with source, optional fault current, clearing time and k with source. Copied
  into the next revision and locked with the old one. A table of the other country is refused.
- **Stored cable runs**: same immutable run records as Sprint 4 (inputs incl. the full table rows,
  SHA-256, provenance with table sources and current bases, versions, Git commit). The
  calculation service is now a module registry, so PV string and cable runs are stored, checked
  for staleness and reproduced separately.
- Screens checked in a real browser against a live API (create table → sizes → source → verify →
  cable run → run calculation → reproduce → edit → stale banner), desktop and phone width.
  Cards on every page are now labelled regions for screen readers.

## Database migration

`migrations/versions/20261204_0005_cable_tables_and_cable_runs.py` (revision `7c2e5d9a4b16`,
follows `3f6a9b1c8e25`): `cable_tables`, `cable_table_rows`, `cable_runs`; file category
`cable_table_source`; revision lock trigger on `cable_runs`; lock/no-delete triggers on cable
tables and rows. Upgrade, downgrade and re-upgrade were run on PostgreSQL 17; `alembic check`
reports no drift.

## Tests actually run (2026-12-04)

```
ruff check / ruff format --check   → clean
mypy (strict)                      → Success: no issues found in 83 source files
pytest                             → 221 passed, 1 skipped (no signed golden cases), 1 deselected
web lint / format / typecheck      → clean
vitest                             → 43 passed (7 files)
vite build                         → built
```

New tests: `tests/unit/test_cables.py` (17: hand-worked DC/1φ/3φ values, limits, missing data,
unverified downgrade, AWG-free engine, short circuit, validation, determinism),
`apps/api/tests/test_cables.py` (7: table lifecycle and locking incl. database triggers, AWG/kcmil
conversion, copy, rejected → unverified, stored/reproducible runs, staleness, country separation,
revision lock and copy-forward, row-in-use protection, permissions, tenant isolation), web
`cables.test.tsx` (6) and an updated `design.test.tsx`.

## Gaps and risks

- **No real cable data**: until Azra enters and verifies tables, every current-rating check says
  "ampacity data unavailable — engineer selection required".
- No signed golden cases for cables.
- Single conductor per phase; design current is engineer-entered; no resistance temperature
  correction; adiabatic check only (see the method note).
- Revision comparison does not list cable-run differences yet.
- An unverified table can still change under a superseded revision (stored runs are unaffected).

## What Azra engineering must provide

1. **The cable tables you use**, typed in on the Cable tables page, with the source document
   attached, then verified by an engineer: at least one India table and one US table if possible.
2. **At least 3 signed cable golden cases** (DC string, AC single-phase, AC three-phase), each with
   the table values, derating factors and their sources, the limit, your checked results and a
   signed `REVIEW_SIGNOFF.md`.
3. A review of `docs/engineering-methods/cables.md`, especially the simplifications listed.

## Next sprint

Sprint 6: country packs and jurisdiction rules (standards source register, versioned India and US
profile schemas, effective dates, reviewer workflow). Rule values themselves must come from Azra's
verified sources.
