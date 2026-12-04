"""Golden-case harness: compares engine output with reviewer-approved expected results.

A case folder (``tests/engineering_golden_cases/<case-id>/``) holds:

- ``case.json``::

      {
        "module": "pv_strings",
        "description": "...",
        "input": { ...the module's input schema... },
        "expected": {
          "values": {"<scope>|<key>": "<decimal or text>"},
          "checks": {"<scope>|<key>": "PASS" | "FAIL" | "WARNING" | "NOT CHECKED" |
                                      "NOT APPLICABLE"}
        },
        "tolerance": {"default_abs": "0.01", "per_key": {"<scope>|<key>": "0.001"}}
      }

- ``REVIEW_SIGNOFF.md``: reviewer name, role, date, scope and evidence (required; a
  governance test refuses a case without it).

Only listed results are compared; anything not listed is not asserted. Numbers compare within
an absolute tolerance agreed by the reviewer; text and statuses compare exactly.
"""

from __future__ import annotations

import json
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from calculation_engine import pv_strings
from calculation_engine.results import CalculationOutput, CheckStatus

SIGNOFF_FILE = "REVIEW_SIGNOFF.md"


class Tolerance(BaseModel):
    model_config = ConfigDict(extra="forbid")

    default_abs: Decimal = Decimal(0)
    per_key: dict[str, Decimal] = Field(default_factory=dict)


class Expected(BaseModel):
    model_config = ConfigDict(extra="forbid")

    values: dict[str, str] = Field(default_factory=dict)
    checks: dict[str, CheckStatus] = Field(default_factory=dict)


class GoldenCase(BaseModel):
    model_config = ConfigDict(extra="forbid")

    module: str
    description: str = ""
    input: dict[str, Any]
    expected: Expected
    tolerance: Tolerance = Field(default_factory=Tolerance)


def load_case(folder: Path) -> GoldenCase:
    if not (folder / SIGNOFF_FILE).is_file():
        msg = f"{folder.name}: missing {SIGNOFF_FILE}; only reviewer-approved cases may run."
        raise ValueError(msg)
    return GoldenCase.model_validate(json.loads((folder / "case.json").read_text("utf-8")))


def run_case(case: GoldenCase) -> CalculationOutput:
    if case.module != pv_strings.MODULE_KEY:
        msg = f"Unknown calculation module {case.module!r}."
        raise ValueError(msg)
    return pv_strings.calculate(pv_strings.PvStringInput.model_validate(case.input))


def compare(case: GoldenCase, output: CalculationOutput) -> list[str]:
    """Return human-readable mismatches (empty list = the case reproduces)."""
    problems: list[str] = []
    values = {f"{v.scope}|{v.key}": v.value for v in output.values}
    checks = {f"{c.scope}|{c.key}": c.status for c in output.checks}
    for key, expected in case.expected.values.items():
        if key not in values:
            problems.append(f"{key}: not in output")
            continue
        actual = values[key]
        tol = case.tolerance.per_key.get(key, case.tolerance.default_abs)
        try:
            exp_d, act_d = Decimal(expected), Decimal(actual or "")
        except InvalidOperation:
            if actual != expected:
                problems.append(f"{key}: expected {expected!r}, got {actual!r}")
            continue
        if abs(exp_d - act_d) > tol:
            problems.append(f"{key}: expected {expected} ± {tol}, got {actual}")
    for key, expected_status in case.expected.checks.items():
        if key not in checks:
            problems.append(f"{key}: check not in output")
        elif checks[key] != expected_status:
            problems.append(f"{key}: expected {expected_status.value}, got {checks[key].value}")
    return problems
