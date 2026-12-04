# Review of the existing `solar-design-suite` prototype

- **Repository:** `zarenewables-tech/solar-design-suite` (public), commit `fd34927`
- **Contents:** `README.md` and one `index.html` (≈124 KB): a client-side React 18 app loaded from
  CDNs and compiled in the browser with Babel standalone. Six pages: Project Setup, Equipment,
  String Sizing, Cable Sizing, Breakers, Summary. No backend, persistence, tests or build step.
- **Reviewed:** 2026-12-03, during Sprint 0. **Not modified.**

## Decision

Keep it as a UX reference for the engineering workflow and page flow. **Do not port its data or
formulas.** Every engineering function will be rebuilt in `services/calculation_engine` with typed
units, sourced rule-pack data, tests and Azra-reviewed golden cases (Sprints 4–5).

## Findings that block reuse (engineering safety)

These are observations about the code, not engineering judgements on what the right values are.
Azra's engineers should confirm them.

1. **Cable ampacity table has no recorded source** (`AC_CABLES`, `DC_CABLES`): no standard,
   manufacturer, insulation type, installation method reference or edition. Blueprint section 12
   forbids generic ampacity tables without a verified source.
2. **Internal inconsistencies in the table**, which suggest transcription errors:
   - `r90` (Ω/km) is `1.28` for 1.5, 2.5, 4 and 6 mm², then `3.93` for 10 mm²; resistance should
     fall as cross-section rises.
   - The same `r90` value is used for copper and aluminium conductors.
   - Aluminium “duct” ampacity for 185 mm² (138 A) and 240 mm² (176 A) is lower than for
     150 mm² (209 A).
3. **Temperature and tray grouping derating factors** (`TEMP_F`, `TRAY_F`) have no source,
   insulation type or reference ambient recorded.
4. **A hard-coded `× 1.25` design-current multiplier** is applied globally to AC circuits. In the
   blueprint this kind of factor must come from the active country/jurisdiction rule pack, never a
   global constant (section 10.2, rule 16).
5. **Silent zero on missing data:** `acVD` returns a 0 V / 0 % voltage drop when a cable size is not
   in the table, and `getBase` returns 0 A. A missing input can therefore display as “OK”, which is
   the false-PASS failure mode the blueprint forbids (rule 9).
6. **AC voltage drop is resistance-only** (`√3 × I × R`), ignoring reactance and power factor, and
   it does not record that simplification (section 12 requires recording it).
7. **Breaker size lists** (MCB/MCCB/ACB) and type thresholds are fixed constants with no
   manufacturer or rule-pack source.
8. No India/US separation, no rule versions, no provenance, no reviewer state, no audit trail.

## What is worth carrying forward

- The six-step page flow (setup → equipment → strings → cables → breakers → summary) matches
  blueprint screens APP-10 to APP-17 and is a useful UX reference.
- Equipment entry forms and the summary layout can inform Sprint 3–4 UI design.

## Recommendation for the owner

Consider making `solar-design-suite` private, or adding a clear “unverified prototype, not for
design use” notice to it, because its tables are public and could be mistaken for verified data.
