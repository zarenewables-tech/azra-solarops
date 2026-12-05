# PV string calculation (`pv_strings` 1.0.0)

Status: **implemented, awaiting Azra engineering review**. Not approved until Azra's engineering
lead reviews this method and signs the first golden cases.

Code: `services/calculation_engine/pv_strings.py`. Tests: `tests/unit/test_pv_strings.py`
(synthetic) and `tests/unit/test_golden_cases.py` (Azra-signed cases).

## Inputs (all taken from the design revision, never from the live catalogue)

| Input | Unit | Source in the app |
| --- | --- | --- |
| Minimum / maximum design cell temperature, with source | °C | Revision PV configuration |
| Module Pmax STC, Voc, Vmp, Isc, Imp | W, V, A | Module snapshot (from datasheet) |
| Module Voc and Vmp temperature coefficients | %/°C as printed, converted to 1/°C | Module snapshot |
| Module maximum series fuse, maximum system voltage | A, V | Module snapshot |
| Inverter rated AC power, max DC input voltage, MPPT min/max, start-up voltage | W, V | Inverter snapshot |
| Inverter MPPT count, max input / short-circuit current per MPPT, max DC input power | –, A, W | Inverter snapshot |
| Strings: inverter, MPPT number, module, modules per string, parallel strings | – | Revision string layout |

Each equipment item carries its verification status, datasheet revision and file in the run's
provenance.

## Equations (blueprint 11, implemented exactly)

- Voc,cold = Voc_STC × [1 + β_Voc × (T_cell,min − 25 °C)]
- Vmp,hot = Vmp_STC × [1 + β_Vmp × (T_cell,max − 25 °C)]
- Vmp,cold = Vmp_STC × [1 + β_Vmp × (T_cell,min − 25 °C)] (for the MPPT upper limit)
- N_max (inverter) = floor(V_dc,max / Voc,cold); N_max (module) = floor(V_sys,max / Voc,cold)
- N_min (MPPT) = ceil(V_mppt,min / Vmp,hot); N_max (MPPT) = floor(V_mppt,max / Vmp,cold)
- Feasible lengths: N_min (MPPT) ≤ N ≤ min of the three maxima (only shown when all four exist)
- DC capacity (kWp) = Σ modules × Pmax_STC / 1000; DC/AC ratio = DC kWp / Σ inverter AC kW

25 °C is the STC cell temperature. Arithmetic is Decimal with 28 significant digits and
round-half-even, so a stored input always reproduces the same output.

## Statuses

| Check | Status rule |
| --- | --- |
| String Voc,cold ≤ inverter max DC voltage; ≤ module max system voltage | PASS / FAIL |
| String Vmp,hot ≥ MPPT minimum; string Vmp,cold ≤ MPPT maximum | PASS / FAIL |
| MPPT number ≤ inverter MPPT count | PASS / FAIL |
| DC STC power per inverter unit ≤ inverter max DC input power | PASS / FAIL |
| Module quantity in the revision = modules in strings | PASS / WARNING |
| Different strings on one MPPT | WARNING |
| MPPT operating and short-circuit current, string fuse | NOT CHECKED (needs a rule-pack design factor) |
| Start-up voltage | NOT CHECKED (manufacturer-specific condition; values shown) |
| DC/AC ratio limit | NOT CHECKED (no limit defined) |

Any missing input gives NOT CHECKED with the missing field named. A PASS that relies on equipment
not verified against its datasheet is reported as WARNING.

## Known simplifications for review

- Module current is not temperature-corrected (blueprint 11 allows it only with a rule).
- The string layout is repeated on every unit of an inverter entry.
- Bifacial gain, mismatch and module degradation are not modelled.

## Version 1.1.0 (Sprint 6): rule-pack design factors

With a published rule pack selected for the project, the MPPT checks compare
`Σ Imp(STC) × pv.mppt_operating_current_factor` with the inverter maximum input current per MPPT,
and `Σ Isc(STC) × pv.mppt_short_circuit_current_factor` with the inverter maximum short-circuit
current per MPPT. Each factor is used only if the pack has it. Currents are STC values; no
temperature correction is applied. Unverified equipment still turns a PASS into WARNING. The check
records the rule id and the source and clause. Without a pack, or without the rule, the check is
NOT CHECKED, as in 1.0.0. **Needs Azra review** with the first approved pack.
