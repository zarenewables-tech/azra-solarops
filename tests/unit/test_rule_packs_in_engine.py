"""Rule-pack parameters applied by the calculation modules (blueprint 3, 10.2, 11, 12).

# SYNTHETIC TEST FIXTURE — not design data. The design factors and voltage-drop limits in the
# packs below are invented round numbers chosen so results can be worked by hand. They are not
# taken from any code, standard or jurisdiction and must never be used as engineering guidance.
"""

from __future__ import annotations

from typing import Any

import pytest
from pydantic import ValidationError
from test_cables import DC_RUN, TABLE
from test_pv_strings import INVERTER, MODULE, make_input

from calculation_engine.cables import CableInput
from calculation_engine.cables import calculate as calculate_cables
from calculation_engine.pv_strings import calculate as calculate_pv
from calculation_engine.results import CalculationOutput, Check, CheckStatus
from calculation_engine.rules import RuleKey, RulePackInput, evaluate_case

SHA = "0" * 64


def pack(*rules: dict[str, Any]) -> dict[str, Any]:
    # SYNTHETIC TEST FIXTURE — not design data
    return {
        "id": "pack-1",
        "name": "SYNTHETIC pack",
        "version": "1",
        "country_code": "IN",
        "effective_from": "2026-01-01",
        "content_sha256": SHA,
        "rules": list(rules),
    }


def factor_rule(key: RuleKey, factor: str, rule_id: str) -> dict[str, Any]:
    return {
        "rule_id": rule_id,
        "rule_key": key.value,
        "parameters": {"factor": factor},
        "source": "SYNTHETIC source — clause 0",
    }


def vd_rule(kind: str, limit: str, rule_id: str = "vd-1") -> dict[str, Any]:
    return {
        "rule_id": rule_id,
        "rule_key": RuleKey.CABLE_VOLTAGE_DROP_LIMIT.value,
        "parameters": {"circuit_kind": kind, "limit_pct": limit},
        "source": "SYNTHETIC source — table 0",
    }


FACTORS = pack(
    factor_rule(RuleKey.PV_MPPT_OPERATING_CURRENT_FACTOR, "1.25", "op-1"),
    factor_rule(RuleKey.PV_MPPT_SHORT_CIRCUIT_CURRENT_FACTOR, "1.25", "sc-1"),
)


def check(out: CalculationOutput, key: str) -> Check:
    return next(c for c in out.checks if c.key == key)


def test_mppt_currents_use_the_pack_factor() -> None:
    # Imp 9 A × 1 string × 1.25 = 11.25 A ≤ 20 A; Isc 10 A × 1.25 = 12.5 A ≤ 25 A.
    out = calculate_pv(make_input(rule_pack=FACTORS))
    op = check(out, "mppt_operating_current")
    assert op.status == CheckStatus.PASS
    assert (op.value, op.limit, op.rule_ids) == ("11.25", "20", ["op-1"])
    assert "SYNTHETIC pack v1" in op.explanation
    assert "clause 0" in op.explanation
    sc = check(out, "mppt_short_circuit_current")
    assert (sc.status, sc.value, sc.rule_ids) == (CheckStatus.PASS, "12.5", ["sc-1"])
    assert any("SYNTHETIC pack v1" in w for w in out.warnings)


def test_mppt_current_over_the_limit_fails() -> None:
    # 2 strings: 18 A × 1.25 = 22.5 A > 20 A.
    out = calculate_pv(make_input(parallel=2, rule_pack=FACTORS))
    assert check(out, "mppt_operating_current").status == CheckStatus.FAIL
    assert check(out, "mppt_operating_current").value == "22.5"


def test_unverified_equipment_turns_pass_into_warning() -> None:
    out = calculate_pv(make_input(module={**MODULE, "verified": False}, rule_pack=FACTORS))
    assert check(out, "mppt_operating_current").status == CheckStatus.WARNING


def test_missing_rule_or_inputs_is_not_checked() -> None:
    only_op = pack(factor_rule(RuleKey.PV_MPPT_OPERATING_CURRENT_FACTOR, "1.25", "op-1"))
    out = calculate_pv(make_input(rule_pack=only_op))
    sc = check(out, "mppt_short_circuit_current")
    assert sc.status == CheckStatus.NOT_CHECKED
    assert "has no rule for this design factor" in sc.explanation
    out = calculate_pv(
        make_input(rule_pack=FACTORS, inverter={**INVERTER, "max_input_current_per_mppt_a": None})
    )
    op = check(out, "mppt_operating_current")
    assert op.status == CheckStatus.NOT_CHECKED
    assert op.missing == ["max_input_current_per_mppt_a"]
    assert op.rule_ids == ["op-1"]
    out = calculate_pv(make_input())
    assert "no rule pack is selected" in check(out, "mppt_operating_current").explanation


def cables(runs: list[dict[str, Any]], rule_pack: dict[str, Any] | None) -> CalculationOutput:
    return calculate_cables(
        CableInput.model_validate({"tables": [TABLE], "runs": runs, "rule_pack": rule_pack})
    )


def test_cable_voltage_drop_limit_from_the_pack() -> None:
    no_own_limit = {
        **DC_RUN,
        "circuit_kind": "dc_string",
        "voltage_drop_limit_pct": None,
        "voltage_drop_limit_source": None,
    }
    out = cables([no_own_limit], pack(vd_rule("dc_string", "2")))
    vd = check(out, "voltage_drop_limit")  # 1 % ≤ 2 %
    assert (vd.status, vd.limit, vd.rule_ids) == (CheckStatus.PASS, "2", ["vd-1"])
    assert "SYNTHETIC pack v1: SYNTHETIC source — table 0" in vd.explanation
    out = cables([no_own_limit], pack(vd_rule("dc_string", "0.5")))
    assert check(out, "voltage_drop_limit").status == CheckStatus.FAIL
    out = cables([no_own_limit], pack(vd_rule("ac_feeder", "2")))
    vd = check(out, "voltage_drop_limit")
    assert vd.status == CheckStatus.NOT_CHECKED
    assert "no voltage-drop limit for dc_string circuits" in vd.explanation
    out = cables([{**no_own_limit, "circuit_kind": None}], pack(vd_rule("dc_string", "2")))
    assert "no circuit kind" in check(out, "voltage_drop_limit").explanation
    out = cables([no_own_limit], None)
    assert "no rule pack is selected" in check(out, "voltage_drop_limit").explanation


def test_project_limit_on_the_run_wins_over_the_pack() -> None:
    run = {**DC_RUN, "circuit_kind": "dc_string"}  # its own limit: 2 % (SYNTHETIC design basis)
    out = cables([run], pack(vd_rule("dc_string", "0.5")))
    vd = check(out, "voltage_drop_limit")
    assert (vd.status, vd.limit, vd.rule_ids) == (CheckStatus.PASS, "2", [])
    assert "SYNTHETIC design basis" in vd.explanation


def test_pack_validation() -> None:
    with pytest.raises(ValidationError, match="more than one rule"):
        RulePackInput.model_validate(pack(vd_rule("dc_string", "2"), vd_rule("dc_string", "3")))
    RulePackInput.model_validate(pack(vd_rule("dc_string", "2"), vd_rule("ac_feeder", "3")))
    with pytest.raises(ValidationError, match="more than one rule"):
        RulePackInput.model_validate(
            pack(*FACTORS["rules"], factor_rule(RuleKey.PV_MPPT_OPERATING_CURRENT_FACTOR, "1", "x"))
        )
    with pytest.raises(ValidationError, match="parameters are not valid"):
        RulePackInput.model_validate(
            pack(factor_rule(RuleKey.PV_MPPT_OPERATING_CURRENT_FACTOR, "125", "typo"))
        )
    with pytest.raises(ValidationError):
        RulePackInput.model_validate({**pack(), "country_code": "GB"})


def test_evaluate_case_uses_the_same_functions() -> None:
    assert evaluate_case(
        RuleKey.PV_MPPT_OPERATING_CURRENT_FACTOR, {"factor": "1.25"}, {"current_a": "8"}
    ) == {"design_current_a": "10"}
    params = {"circuit_kind": "dc_string", "limit_pct": "1.5"}
    assert evaluate_case(
        RuleKey.CABLE_VOLTAGE_DROP_LIMIT,
        params,
        {"circuit_kind": "dc_string", "voltage_drop_pct": "1.6"},
    ) == {"applies": True, "limit_pct": "1.5", "within_limit": False}
    assert evaluate_case(
        RuleKey.CABLE_VOLTAGE_DROP_LIMIT,
        params,
        {"circuit_kind": "ac_feeder", "voltage_drop_pct": "1"},
    ) == {"applies": False, "limit_pct": None, "within_limit": None}
