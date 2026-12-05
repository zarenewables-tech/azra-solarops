"""PV string calculations (blueprint 11).

# SYNTHETIC TEST FIXTURE — not design data. Every rating and temperature below is an invented
# round number chosen so the expected results can be worked by hand. They are not real products
# and must never be used as engineering guidance.

Hand calculation for the fixture (Tmin = -5 °C, Tmax = 70 °C):
  Voc,cold = 40 × (1 + (-0.003) × (-30)) = 43.6 V
  Vmp,hot  = 32 × (1 + (-0.004) × 45)    = 26.24 V
  Vmp,cold = 32 × (1 + (-0.004) × (-30)) = 35.84 V
  N max (inverter 600 V) = floor(13.76…) = 13
  N max (module 1000 V)  = floor(22.93…) = 22
  N min (MPPT 200 V)     = ceil(7.62…)   = 8
  N max (MPPT 500 V)     = floor(13.95…) = 13
"""

from __future__ import annotations

from decimal import Decimal, localcontext
from typing import Any

import pytest
from pydantic import ValidationError

from calculation_engine.pv_strings import PvStringInput, calculate
from calculation_engine.results import CalculationOutput, CheckStatus

# SYNTHETIC TEST FIXTURE — not design data
MODULE: dict[str, Any] = {
    "ref": "m1",
    "label": "Synthetic module",
    "verified": True,
    "has_datasheet": True,
    "pmax_stc_w": "400",
    "voc_v": "40",
    "vmp_v": "32",
    "isc_a": "10",
    "imp_a": "9",
    "temp_coeff_voc_pct_per_c": "-0.3",
    "temp_coeff_vmp_pct_per_c": "-0.4",
    "max_series_fuse_a": "20",
    "max_system_voltage_v": "1000",
}
# SYNTHETIC TEST FIXTURE — not design data
INVERTER: dict[str, Any] = {
    "ref": "i1",
    "label": "Synthetic inverter",
    "verified": True,
    "has_datasheet": True,
    "quantity": 1,
    "rated_ac_power_w": "10000",
    "max_dc_input_voltage_v": "600",
    "mppt_voltage_min_v": "200",
    "mppt_voltage_max_v": "500",
    "mppt_count": 2,
    "max_input_current_per_mppt_a": "20",
    "max_short_circuit_current_per_mppt_a": "25",
    "max_dc_input_power_w": "15000",
}


def make_input(
    *,
    modules_per_string: int = 12,
    parallel: int = 1,
    module: dict[str, Any] | None = None,
    inverter: dict[str, Any] | None = None,
    **overrides: Any,
) -> PvStringInput:
    data: dict[str, Any] = {
        "t_cell_min_c": "-5",
        "t_cell_max_c": "70",
        "temperature_source": "SYNTHETIC TEST FIXTURE",
        "modules": [module or MODULE],
        "inverters": [inverter or INVERTER],
        "strings": [
            {
                "ref": "s1",
                "inverter_ref": "i1",
                "module_ref": "m1",
                "mppt_number": 1,
                "modules_per_string": modules_per_string,
                "parallel_strings": parallel,
            }
        ],
    }
    data.update(overrides)
    return PvStringInput.model_validate(data)


def value(out: CalculationOutput, key: str, scope_prefix: str = "") -> str | None:
    matches = [v for v in out.values if v.key == key and v.scope.startswith(scope_prefix)]
    assert len(matches) == 1, f"{key}: {matches}"
    return matches[0].value


def check(out: CalculationOutput, key: str) -> Any:
    matches = [c for c in out.checks if c.key == key]
    assert len(matches) == 1, f"{key}: {matches}"
    return matches[0]


def test_temperature_corrected_voltages_and_limits_match_hand_calculation() -> None:
    out = calculate(make_input())
    assert value(out, "voc_cold") == "43.6"
    assert value(out, "vmp_hot") == "26.24"
    assert value(out, "vmp_cold") == "35.84"
    assert value(out, "n_max_inverter_voltage") == "13"
    assert value(out, "n_max_module_voltage") == "22"
    assert value(out, "n_min_mppt") == "8"
    assert value(out, "n_max_mppt") == "13"
    assert value(out, "feasible_string_lengths") == "8, 9, 10, 11, 12, 13"


def test_selected_string_checks_pass_and_fail() -> None:
    ok = calculate(make_input(modules_per_string=12))
    assert check(ok, "string_voc_cold_vs_inverter_max_dc").status == CheckStatus.PASS
    assert check(ok, "string_voc_cold_vs_inverter_max_dc").value == "523.2"
    assert check(ok, "string_vmp_hot_vs_mppt_min").status == CheckStatus.PASS
    assert check(ok, "string_vmp_cold_vs_mppt_max").value == "430.08"
    assert check(ok, "mppt_exists").status == CheckStatus.PASS

    too_long = calculate(make_input(modules_per_string=14))
    voc = check(too_long, "string_voc_cold_vs_inverter_max_dc")
    assert voc.status == CheckStatus.FAIL
    assert voc.value == "610.4"
    assert voc.limit == "600"
    assert "outside" in voc.explanation

    too_short = calculate(make_input(modules_per_string=7))
    assert check(too_short, "string_vmp_hot_vs_mppt_min").status == CheckStatus.FAIL


def test_capacity_and_ratio() -> None:
    out = calculate(make_input(modules_per_string=12, parallel=2))
    assert value(out, "total_modules") == "24"
    assert value(out, "dc_capacity_kwp") == "9.6"
    assert value(out, "ac_capacity_kw") == "10"
    assert value(out, "dc_ac_ratio") == "0.96"
    assert check(out, "inverter_max_dc_power").status == CheckStatus.PASS
    assert value(out, "mppt_imp_stc_total") == "18"
    assert value(out, "mppt_isc_stc_total") == "20"


def test_rule_pack_dependent_checks_are_never_passed() -> None:
    out = calculate(make_input())
    for key in (
        "mppt_operating_current",
        "mppt_short_circuit_current",
        "string_fuse",
        "dc_ac_ratio_limit",
        "startup_voltage",
    ):
        assert check(out, key).status == CheckStatus.NOT_CHECKED, key
    assert any("rule pack" in w for w in out.warnings)


def test_missing_coefficient_never_produces_pass() -> None:
    module = {**MODULE, "temp_coeff_vmp_pct_per_c": None}
    out = calculate(make_input(module=module))
    assert value(out, "vmp_hot") is None
    assert value(out, "feasible_string_lengths") is None
    mppt = check(out, "string_vmp_hot_vs_mppt_min")
    assert mppt.status == CheckStatus.NOT_CHECKED
    assert "temp_coeff_vmp_pct_per_c" in mppt.missing
    assert "temp_coeff_vmp_pct_per_c" in out.unresolved_inputs
    # The Voc check does not depend on the Vmp coefficient and still runs.
    assert check(out, "string_voc_cold_vs_inverter_max_dc").status == CheckStatus.PASS


def test_missing_temperatures_block_voltage_checks() -> None:
    out = calculate(make_input(t_cell_min_c=None, t_cell_max_c=None))
    for v in out.values:
        if v.key in {"voc_cold", "vmp_hot", "vmp_cold"}:
            assert v.value is None
    assert all(
        c.status == CheckStatus.NOT_CHECKED for c in out.checks if c.key.startswith("string_v")
    )
    assert any("temperatures" in w for w in out.warnings)


def test_unverified_equipment_downgrades_pass_to_warning() -> None:
    out = calculate(make_input(module={**MODULE, "verified": False}))
    voc = check(out, "string_voc_cold_vs_inverter_max_dc")
    assert voc.status == CheckStatus.WARNING
    assert "not verified" in voc.explanation
    # A real failure is still a failure.
    bad = calculate(make_input(modules_per_string=14, module={**MODULE, "verified": False}))
    assert check(bad, "string_voc_cold_vs_inverter_max_dc").status == CheckStatus.FAIL
    assert not any(c.status == CheckStatus.PASS and c.key.startswith("string_") for c in out.checks)


def test_mppt_beyond_inverter_count_and_mixed_strings() -> None:
    data = make_input().model_dump(mode="json")
    data["strings"] = [
        {**data["strings"][0], "ref": "s1", "mppt_number": 3},
        {**data["strings"][0], "ref": "s2", "mppt_number": 3, "modules_per_string": 10},
    ]
    out = calculate(PvStringInput.model_validate(data))
    assert all(c.status == CheckStatus.FAIL for c in out.checks if c.key == "mppt_exists")
    assert check(out, "mppt_mixed_strings").status == CheckStatus.WARNING


def test_module_quantity_mismatch_is_a_warning() -> None:
    out = calculate(make_input(module={**MODULE, "quantity": 20}))
    q = check(out, "module_quantity_matches_layout")
    assert q.status == CheckStatus.WARNING
    assert q.value == "12"


def test_input_validation() -> None:
    with pytest.raises(ValidationError, match="unknown module"):
        PvStringInput.model_validate(
            {**make_input().model_dump(mode="json"), "modules": [{**MODULE, "ref": "other"}]}
        )
    with pytest.raises(ValidationError, match="rule_pack_id"):
        make_input(rule_pack_id="anything")
    assert make_input(rule_pack_id=None).rule_pack is None  # version 1.0.0 snapshots
    with pytest.raises(ValidationError):
        make_input(module={**MODULE, "unexpected_field": 1})


def test_output_is_reproducible_regardless_of_caller_context() -> None:
    inp = make_input(parallel=2)
    first = calculate(inp).model_dump(mode="json")
    with localcontext() as ctx:
        ctx.prec = 5
        second = calculate(inp).model_dump(mode="json")
    replayed = calculate(PvStringInput.model_validate_json(inp.model_dump_json()))
    assert first == second == replayed.model_dump(mode="json")
    assert Decimal(value(calculate(inp), "voc_cold") or "0") == Decimal("43.6")


def test_missing_current_is_reported_only_for_the_group_lacking_it() -> None:
    data = make_input().model_dump(mode="json")
    data["modules"] = [
        {**MODULE, "ref": "m1", "label": "Module A", "imp_a": None},
        {**MODULE, "ref": "m2", "label": "Module B"},
    ]
    data["strings"] = [
        {**data["strings"][0], "ref": "s1", "module_ref": "m1"},
        {**data["strings"][0], "ref": "s2", "module_ref": "m2"},
    ]
    out = calculate(PvStringInput.model_validate(data))
    imp = next(v for v in out.values if v.key == "mppt_imp_stc_total")
    isc = next(v for v in out.values if v.key == "mppt_isc_stc_total")
    assert imp.value is None
    assert imp.missing == ["imp_a (Module A)"]
    assert isc.value == "20"
    assert isc.missing == []
    assert "imp_a (Module B)" not in out.unresolved_inputs


def test_mppt_count_pass_is_downgraded_for_unverified_inverter() -> None:
    out = calculate(make_input(inverter={**INVERTER, "has_datasheet": False}))
    assert check(out, "mppt_exists").status == CheckStatus.WARNING
