# Cable calculation (`cables` 1.0.0)

Status: **implemented, awaiting Azra engineering review.** Not approved for design use until the
engineering lead has reviewed this note and signed golden cases exist (blueprint 25–26).

Code: `services/calculation_engine/cables.py`. Tests: `tests/unit/test_cables.py` (hand-worked
synthetic numbers), `apps/api/tests/test_cables.py`.

## Purpose

For each cable run in a design revision: voltage drop, current rating after derating, the sizes
in the chosen table that meet both, and an optional adiabatic short-circuit withstand check
(blueprint section 12). It assists the engineer; it does not select or approve a cable.

## Data rules

- **No cable data is built in.** Base ampacity, resistance R and reactance X come only from a
  cable table row that a person typed in from a named source (standard table or manufacturer
  datasheet), with the source document attached. The software ships no tables.
- **Derating factors, the k value and the voltage-drop limit** are inputs, each with a required
  source. None is defaulted.
- A table is **unverified** until an engineer checks it against the source document. Any PASS that
  relies on an unverified table becomes WARNING. A verified table is locked; corrections are made
  on a copy, so a verified table never changes under an earlier run.
- India and US tables are separate. A cable run can only use a table of its project's country.

## Equations (as implemented)

R and X are in Ω/km, the one-way length L in m, so `R·L/1000` is in Ω. Arithmetic is decimal with
28 significant digits, round-half-even.

| Quantity | Equation |
|---|---|
| DC voltage drop | ΔV = 2 × L × I × R / 1000 |
| Single-phase AC | ΔV = 2 × L × I × (R cos φ + X sin φ) / 1000 |
| Three-phase AC (line-to-line) | ΔV = √3 × L × I × (R cos φ + X sin φ) / 1000 |
| Voltage drop % | 100 × ΔV / V_nominal |
| Corrected ampacity | I_corrected = I_base × Π(derating factors) |
| Adiabatic minimum area | S_required = I_fault × √t / k |

sin φ = √(1 − cos² φ). For AC, if the table gives no reactance the calculation uses resistance
only, labels the value "AC, resistance only" and adds a warning.

Units: A, V, m, Ω/km, mm², s. AWG and kcmil sizes are converted to mm² exactly when a table row
is entered (ASTM B258 geometric AWG; 1 kcmil = 0.506 707 479 097 5 mm²) and stored to 4 decimal
places; this is a geometric conversion, not cable data.

## Checks and statuses

| Check | Result |
|---|---|
| Voltage drop within the design limit | PASS / FAIL against the entered limit; NOT CHECKED if an input or the limit is missing |
| Corrected ampacity ≥ design current | FAIL if below; otherwise **WARNING** (derating factors are engineer-entered while no rule pack is active); NOT CHECKED with "ampacity data unavailable — engineer selection required" when there is no table, size or base ampacity |
| Protective device relationship and terminal temperature limits | Always NOT CHECKED (needs a rule pack and equipment terminal ratings) |
| Short-circuit thermal withstand | NOT APPLICABLE if no fault inputs; NOT CHECKED if some are missing; otherwise PASS / FAIL (selected area ≥ S_required) |

The "candidate sizes" value lists the table sizes whose corrected ampacity meets the design
current and, if a limit is entered, whose voltage drop is within it. It is information for the
engineer, never a selection.

## Known simplifications (for review)

1. One conductor per phase/pole; parallel conductors are not modelled yet.
2. The design current is entered by the engineer with its basis; it is not derived from the
   string or inverter data (the continuous-current multipliers depend on the rule pack).
3. R is used as given by the table; no temperature correction of resistance is applied. The table
   records its resistance basis so the engineer can judge it.
4. Voltage drop uses the conventional approximate formula above (no sending/receiving-end phasor
   solution).
5. The short-circuit check is the adiabatic formula only. It does not replace protection
   coordination, equipment withstand or a fault study.
6. Ambient temperature, grouping and installation factors are not looked up; they are entered
   as derating factors with their sources.

## Golden cases

None yet. Azra reviewers must supply signed cases (see `golden-case-template/`) before the method
can be marked approved.

## Version 1.1.0 (Sprint 6): rule-pack voltage-drop limits

A voltage-drop limit entered on the cable run (with its source) is a project-specific override
and is always used. If the run has none, the limit for the run's circuit kind from the project's
published rule pack (`cable.voltage_drop_limit_pct`) is used. The check names the pack, its source
and clause, and the rule id. Candidate sizes use the same effective limit. With neither, the check
is NOT CHECKED.
