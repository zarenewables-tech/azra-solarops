"""Rule-pack publish gate and regression tests (blueprint 20.5, CLAUDE.md rule 8).

A rule pack can be published only when every rule:
- uses a rule key the calculation engine understands, with valid parameters;
- cites a standards source that a reviewer has marked verified, plus the exact clause or table;
- carries at least one regression test case, and every case passes when run through the same
  function a calculation run uses (``calculation_engine.rules.evaluate_case``).

The pack itself needs an effective-from date (and an effective-to date after it, if set), at
least one rule, and an approval by a platform admin other than the person who submitted it.
The approval check lives in the API; this module holds the pure, testable parts.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field
from datetime import date
from typing import Any

from pydantic import ValidationError

from calculation_engine.rules import CATALOGUE, RuleKey, RulePackInput, evaluate_case

MAX_CASES_PER_RULE = 20


@dataclass(frozen=True)
class CaseResult:
    name: str
    passed: bool
    expected: dict[str, Any]
    actual: dict[str, Any] | None
    error: str | None = None


@dataclass(frozen=True)
class DraftRule:
    rule_id: str
    rule_key: str
    parameters: dict[str, Any]
    source_verified: bool
    source_label: str | None
    clause_reference: str
    test_cases: list[dict[str, Any]] = field(default_factory=list)


@dataclass(frozen=True)
class DraftPack:
    country_code: str
    effective_from: date | None
    effective_to: date | None
    rules: list[DraftRule]


def _jsonable(value: Any) -> Any:
    """Expected outputs are compared as JSON values: decimals as canonical strings."""
    return json.loads(json.dumps(value, default=str))


def run_cases(rule: DraftRule) -> list[CaseResult]:
    results: list[CaseResult] = []
    try:
        key = RuleKey(rule.rule_key)
    except ValueError:
        return results
    for n, case in enumerate(rule.test_cases, start=1):
        name = str(case.get("name") or f"case {n}")
        expected = case.get("expected")
        if not isinstance(expected, dict):
            results.append(CaseResult(name, False, {}, None, "Expected output is missing."))
            continue
        try:
            actual = evaluate_case(key, rule.parameters, case.get("input") or {})
        except (ValidationError, ValueError, TypeError) as exc:
            results.append(CaseResult(name, False, expected, None, f"Input not valid: {exc}"))
            continue
        actual_json = _jsonable(actual)
        results.append(CaseResult(name, actual_json == _jsonable(expected), expected, actual_json))
    return results


def rule_problems(rule: DraftRule) -> list[str]:
    where = f"Rule {rule.rule_key}"
    problems: list[str] = []
    try:
        key = RuleKey(rule.rule_key)
    except ValueError:
        return [f"{where}: the calculation engine does not know this rule key."]
    spec = CATALOGUE[key]
    try:
        spec.params_model.model_validate(rule.parameters)
    except ValidationError as exc:
        problems.append(f"{where}: parameters are not valid ({exc.error_count()} errors).")
    if not rule.source_label:
        problems.append(f"{where}: no standards source is linked.")
    elif not rule.source_verified:
        problems.append(
            f"{where}: source “{rule.source_label}” is not verified in the standards register."
        )
    if not rule.clause_reference.strip():
        problems.append(f"{where}: the clause or table reference is missing.")
    if not rule.test_cases:
        problems.append(f"{where}: at least one regression test case is required.")
    elif len(rule.test_cases) > MAX_CASES_PER_RULE:
        problems.append(f"{where}: at most {MAX_CASES_PER_RULE} test cases.")
    for result in run_cases(rule):
        if not result.passed:
            problems.append(
                f"{where}: test case “{result.name}” failed"
                + (f" ({result.error})" if result.error else f" (got {result.actual}).")
            )
    return problems


def publish_problems(pack: DraftPack) -> list[str]:
    """Everything that stops this draft from being published, in plain words. Empty = ready
    for a second person's approval."""
    problems: list[str] = []
    if pack.effective_from is None:
        problems.append("The effective-from date is missing.")
    elif pack.effective_to is not None and pack.effective_to <= pack.effective_from:
        problems.append("The effective-to date must be after the effective-from date.")
    if not pack.rules:
        problems.append("The pack has no rules.")
    for rule in pack.rules:
        problems.extend(rule_problems(rule))
    if not problems:
        # Uniqueness (one rule per key, or per circuit kind) is checked by the same model the
        # calculation input uses, so a published pack is always a valid calculation input.
        try:
            RulePackInput.model_validate(
                {
                    "id": "check",
                    "name": "check",
                    "version": "check",
                    "country_code": pack.country_code,
                    "effective_from": pack.effective_from,
                    "content_sha256": "0" * 64,
                    "rules": [
                        {
                            "rule_id": r.rule_id,
                            "rule_key": r.rule_key,
                            "parameters": r.parameters,
                            "source": "check",
                        }
                        for r in pack.rules
                    ],
                }
            )
        except ValidationError as exc:
            problems.extend(str(e["msg"]).removeprefix("Value error, ") for e in exc.errors())
    return problems


def content_sha256(content: dict[str, Any]) -> str:
    """Hash of a pack's published content (canonical JSON), stored with the pack and carried
    into every run that uses it."""
    text = json.dumps(
        content, sort_keys=True, separators=(",", ":"), ensure_ascii=False, default=str
    )
    return hashlib.sha256(text.encode()).hexdigest()


def is_effective(effective_from: date, effective_to: date | None, on: date) -> bool:
    return effective_from <= on and (effective_to is None or on < effective_to)
