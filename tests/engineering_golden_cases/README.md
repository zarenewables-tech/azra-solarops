# Engineering golden cases

Reference projects with known, **reviewer-approved** expected values (blueprint 25 and 26).

Rules:
- Cases are supplied and signed off by Azra's engineering reviewers. Claude/developers must not
  invent “known good” values.
- One folder per case, e.g. `in-ci-rooftop-001/`, containing `case.json` (input, expected
  results, tolerance) and `REVIEW_SIGNOFF.md` (reviewer, date, scope, evidence). Start from
  `docs/engineering-methods/golden-case-template/`. `tests/unit/test_golden_cases.py` runs
  every case.
- A test (`tests/unit/test_repository_governance.py`) fails if a case folder has no
  `REVIEW_SIGNOFF.md`.
- Synthetic fixtures used for software tests belong in normal test folders, labelled
  `# SYNTHETIC TEST FIXTURE — not design data`, never here.

Azra must supply before Sprint 4 can finish: 3 module datasheets, 3 inverter datasheets,
3 cable tables, 5 reference PV projects (India + US), 2 SLDs with schedules (blueprint 26).
