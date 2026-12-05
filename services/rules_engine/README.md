# rules_engine

Versioned India and US rule packs and jurisdiction profiles (blueprint Part B, 20.5).

- `packs.py`: the publish gate (`publish_problems`) and the per-rule regression test runner
  (`run_cases`). Pure functions; the API stores the data and enforces who may approve.
- Rule keys, parameter shapes and the functions that apply them live in
  `calculation_engine/rules.py`, so a pack's test cases run exactly the code a calculation uses.

No rule values ship with the code. Every value is entered by a platform admin with its source,
edition and clause, and approved by a second platform admin. See ADR 0007.
