"""Rule-pack publish gate (rules_engine.packs).

# SYNTHETIC TEST FIXTURE — not design data. Factors, limits and sources are invented
# placeholders for software tests, not engineering guidance.
"""

from __future__ import annotations

from dataclasses import replace
from datetime import date

from rules_engine.packs import (
    DraftPack,
    DraftRule,
    content_sha256,
    is_effective,
    publish_problems,
    run_cases,
)

# SYNTHETIC TEST FIXTURE — not design data
GOOD = DraftRule(
    rule_id="r1",
    rule_key="cable.voltage_drop_limit_pct",
    parameters={"circuit_kind": "dc_string", "limit_pct": "1.5"},
    source_verified=True,
    source_label="SYNTHETIC source",
    clause_reference="SYNTHETIC table 0",
    test_cases=[
        {
            "name": "inside",
            "input": {"circuit_kind": "dc_string", "voltage_drop_pct": "1.5"},
            "expected": {"applies": True, "limit_pct": "1.5", "within_limit": True},
        }
    ],
)


def pack(*rules: DraftRule, start: date | None = date(2026, 1, 1)) -> DraftPack:
    return DraftPack(country_code="US", effective_from=start, effective_to=None, rules=list(rules))


def test_a_complete_pack_has_no_problems() -> None:
    assert publish_problems(pack(GOOD)) == []
    assert run_cases(GOOD)[0].passed


def test_each_missing_element_is_reported() -> None:
    problems = publish_problems(
        pack(
            replace(
                GOOD,
                source_verified=False,
                clause_reference=" ",
                parameters={"circuit_kind": "dc_string", "limit_pct": "150"},
                test_cases=[],
            ),
            start=None,
        )
    )
    text = " | ".join(problems)
    assert "effective-from date is missing" in text
    assert "parameters are not valid" in text
    assert "not verified in the standards register" in text
    assert "clause or table reference is missing" in text
    assert "at least one regression test case" in text
    assert publish_problems(pack()) == ["The pack has no rules."]
    assert "no standards source" in publish_problems(pack(replace(GOOD, source_label=None)))[0]
    unknown = publish_problems(pack(replace(GOOD, rule_key="made.up")))
    assert unknown == ["Rule made.up: the calculation engine does not know this rule key."]
    late = DraftPack("US", date(2026, 1, 1), date(2025, 1, 1), [GOOD])
    assert "after the effective-from date" in publish_problems(late)[0]


def test_failing_and_malformed_cases_block_publishing() -> None:
    wrong = {**GOOD.test_cases[0], "name": "wrong", "expected": {"applies": False}}
    broken = {"name": "broken", "input": {"voltage_drop_pct": "x"}, "expected": {}}
    no_expected = {"name": "empty", "input": {}}
    results = run_cases(replace(GOOD, test_cases=[wrong, broken, no_expected]))
    assert [r.passed for r in results] == [False, False, False]
    assert results[1].error
    assert results[1].error.startswith("Input not valid")
    assert results[2].error == "Expected output is missing."
    problems = publish_problems(pack(replace(GOOD, test_cases=[wrong])))
    assert problems == [
        "Rule cable.voltage_drop_limit_pct: test case “wrong” failed (got {'applies': True,"
        " 'limit_pct': '1.5', 'within_limit': True})."
    ]


def test_duplicate_rules_are_refused() -> None:
    problems = publish_problems(pack(GOOD, replace(GOOD, rule_id="r2")))
    assert problems
    assert "more than one rule" in problems[0]


def test_hash_and_effective_window() -> None:
    assert content_sha256({"b": 1, "a": "x"}) == content_sha256({"a": "x", "b": 1})
    assert content_sha256({"a": "x"}) != content_sha256({"a": "y"})
    assert is_effective(date(2026, 1, 1), None, date(2026, 1, 1))
    assert not is_effective(date(2026, 1, 1), date(2027, 1, 1), date(2027, 1, 1))
    assert not is_effective(date(2026, 1, 1), None, date(2025, 12, 31))
