"""Cable voltage drop, ampacity and short-circuit checks (blueprint 12).

# SYNTHETIC TEST FIXTURE — not design data. The cable table, resistances, ampacities, derating
# factors, k values and limits below are invented round numbers chosen so the expected results
# can be worked by hand. They are not taken from any standard or manufacturer and must never be
# used as engineering guidance.

Hand calculations:
  DC:  ΔV = 2 × 50 m × 10 A × (5 Ω/km / 1000) = 5 V;  5 / 500 V = 1 %
  1φ:  ΔV = 2 × 20 × 10 × (0.002 × 0.8 + 0.0001 × 0.6) = 0.664 V
  3φ:  ΔV = √3 × 100 × 100 × 0.0005 = 5 × 1.732050807568877293527446342
           = 8.66025403784438646763723171 V (R only, 28 significant digits)
  Ampacity: 100 A × 0.8 × 0.9 = 72 A
  Short circuit: 10000 A × √0.04 / 100 = 20 mm²
"""

from __future__ import annotations

from decimal import Decimal
from typing import Any

import pytest
from pydantic import ValidationError

from calculation_engine.cables import (
    AMPACITY_UNAVAILABLE,
    CableInput,
    CircuitPhase,
    calculate,
    corrected_ampacity,
    required_area_mm2,
    voltage_drop_v,
)
from calculation_engine.results import CalculationOutput, Check, CheckStatus, Value

# SYNTHETIC TEST FIXTURE — not design data
TABLE: dict[str, Any] = {
    "ref": "t1",
    "name": "Synthetic table",
    "verified": True,
    "source": "SYNTHETIC — test only",
    "conductor_material": "copper",
    "insulation": "synthetic",
    "conductor_temp_rating_c": "90",
    "installation_method": "synthetic",
    "rows": [
        {"ref": "r4", "size_label": "4 mm²", "area_mm2": "4", "base_ampacity_a": "30",
         "resistance_ohm_per_km": "5"},
        {"ref": "r6", "size_label": "6 mm²", "area_mm2": "6", "base_ampacity_a": "40",
         "resistance_ohm_per_km": "3"},
        {"ref": "r25", "size_label": "25 mm²", "area_mm2": "25", "base_ampacity_a": "100",
         "resistance_ohm_per_km": "0.5"},
    ],
}  # fmt: skip

# SYNTHETIC TEST FIXTURE — not design data
DC_RUN: dict[str, Any] = {
    "ref": "c1",
    "label": "C1",
    "phase": "dc",
    "one_way_length_m": "50",
    "design_current_a": "10",
    "nominal_voltage_v": "500",
    "table_ref": "t1",
    "selected_row_ref": "r4",
    "voltage_drop_limit_pct": "2",
    "voltage_drop_limit_source": "SYNTHETIC design basis",
}


def run(
    runs: list[dict[str, Any]], tables: list[dict[str, Any]] | None = None
) -> CalculationOutput:
    return calculate(
        CableInput.model_validate({"tables": [TABLE] if tables is None else tables, "runs": runs})
    )


def check(out: CalculationOutput, key: str, scope: str = "cable:C1") -> Check:
    return next(c for c in out.checks if c.key == key and c.scope == scope)


def value(out: CalculationOutput, key: str, scope: str = "cable:C1") -> Value:
    return next(v for v in out.values if v.key == key and v.scope == scope)


def test_dc_voltage_drop_hand_value() -> None:
    out = run([DC_RUN])
    assert value(out, "voltage_drop_v").value == "5"
    assert value(out, "voltage_drop_pct").value == "1"
    c = check(out, "voltage_drop_limit")
    assert c.status == CheckStatus.PASS
    assert "≤" in c.explanation


def test_voltage_drop_over_limit_fails() -> None:
    out = run([{**DC_RUN, "voltage_drop_limit_pct": "0.5"}])
    c = check(out, "voltage_drop_limit")
    assert c.status == CheckStatus.FAIL
    assert "1 % > 0.5 %" in c.explanation


def test_single_phase_full_impedance() -> None:
    assert voltage_drop_v(
        CircuitPhase.SINGLE_PHASE,
        Decimal(20),
        Decimal(10),
        Decimal(2),
        Decimal("0.1"),
        Decimal("0.8"),
    ) == Decimal("0.664")


def test_three_phase_resistance_only_warns() -> None:
    out = run(
        [
            {
                **DC_RUN,
                "phase": "three_phase",
                "one_way_length_m": "100",
                "design_current_a": "100",
                "nominal_voltage_v": "415",
                "power_factor": "1",
                "selected_row_ref": "r25",
            }
        ]
    )
    assert value(out, "voltage_drop_v").value == "8.66025403784438646763723171"
    assert "resistance only" in value(out, "voltage_drop_v").label
    assert any("resistance only" in w for w in out.warnings)


def test_ac_without_power_factor_is_not_checked() -> None:
    out = run([{**DC_RUN, "phase": "single_phase"}])
    c = check(out, "voltage_drop_limit")
    assert c.status == CheckStatus.NOT_CHECKED
    assert "power_factor" in c.missing
    assert value(out, "voltage_drop_v").value is None
    with pytest.raises(ValueError, match="power factor"):
        voltage_drop_v(CircuitPhase.THREE_PHASE, Decimal(1), Decimal(1), Decimal(1), None, None)


def test_no_limit_entered_is_not_checked_but_value_shown() -> None:
    out = run([{**DC_RUN, "voltage_drop_limit_pct": None, "voltage_drop_limit_source": None}])
    c = check(out, "voltage_drop_limit")
    assert c.status == CheckStatus.NOT_CHECKED
    assert c.value == "1"
    assert "engineer review required" in c.explanation


def test_limit_requires_source() -> None:
    with pytest.raises(ValidationError, match="source of the voltage-drop limit"):
        run([{**DC_RUN, "voltage_drop_limit_source": ""}])


def test_ampacity_with_derating_is_warning_at_best() -> None:
    factors = [
        {"name": "Synthetic ambient", "factor": "0.8", "source": "SYNTHETIC"},
        {"name": "Synthetic grouping", "factor": "0.9", "source": "SYNTHETIC"},
    ]
    out = run([{**DC_RUN, "selected_row_ref": "r25", "design_current_a": "70",
                "derating_factors": factors}])  # fmt: skip
    assert value(out, "corrected_ampacity_a").value == "72"
    c = check(out, "ampacity")
    assert c.status == CheckStatus.WARNING
    assert "engineer review required" in c.explanation
    assert corrected_ampacity(Decimal(100), [Decimal("0.8"), Decimal("0.9")]) == Decimal(72)

    out = run([{**DC_RUN, "selected_row_ref": "r25", "design_current_a": "80",
                "derating_factors": factors}])  # fmt: skip
    c = check(out, "ampacity")
    assert c.status == CheckStatus.FAIL
    assert "72 A < 80 A" in c.explanation


def test_no_table_means_ampacity_unavailable() -> None:
    out = run([{**DC_RUN, "table_ref": None, "selected_row_ref": None}], tables=[])
    c = check(out, "ampacity")
    assert c.status == CheckStatus.NOT_CHECKED
    assert AMPACITY_UNAVAILABLE in c.explanation
    assert check(out, "voltage_drop_limit").status == CheckStatus.NOT_CHECKED
    assert "selected cable size" in out.unresolved_inputs


def test_row_without_ampacity_means_unavailable() -> None:
    table = {**TABLE, "rows": [{**TABLE["rows"][0], "base_ampacity_a": None}]}
    out = run([DC_RUN], tables=[table])
    c = check(out, "ampacity")
    assert c.status == CheckStatus.NOT_CHECKED
    assert AMPACITY_UNAVAILABLE in c.explanation
    assert c.missing == ["base_ampacity_a (cable table)"]


def test_unverified_table_turns_pass_into_warning() -> None:
    out = run([DC_RUN], tables=[{**TABLE, "verified": False}])
    c = check(out, "voltage_drop_limit")
    assert c.status == CheckStatus.WARNING
    assert "not verified" in c.explanation
    assert any("not verified" in w for w in out.warnings)
    # A failure is never softened.
    out = run([{**DC_RUN, "voltage_drop_limit_pct": "0.5"}], tables=[{**TABLE, "verified": False}])
    assert check(out, "voltage_drop_limit").status == CheckStatus.FAIL


def test_protective_device_always_not_checked() -> None:
    out = run([DC_RUN])
    assert check(out, "protective_device_and_terminals").status == CheckStatus.NOT_CHECKED
    assert all(c.status != CheckStatus.PASS or c.key == "voltage_drop_limit" for c in out.checks)


def test_candidate_sizes_meet_ampacity_and_voltage_drop() -> None:
    # 20 A: every row passes ampacity (30, 40, 100 A ≥ 20 A). VD: r4 = 2 %, r6 = 1.2 %,
    # r25 = 0.2 % → limit 1.5 % keeps r6 and r25.
    out = run([{**DC_RUN, "design_current_a": "20", "voltage_drop_limit_pct": "1.5"}])
    assert value(out, "candidate_sizes").value == "6 mm², 25 mm²"
    out = run([{**DC_RUN, "design_current_a": "200"}])
    assert value(out, "candidate_sizes").value == "none"


def test_short_circuit_thermal() -> None:
    assert required_area_mm2(Decimal(10000), Decimal("0.04"), Decimal(100)) == Decimal(20)
    sc = {"fault_current_a": "10000", "clearing_time_s": "0.04", "k_value": "100",
          "k_source": "SYNTHETIC"}  # fmt: skip
    out = run([{**DC_RUN, **sc, "selected_row_ref": "r25"}])
    assert value(out, "required_area_mm2").value == "20"
    assert check(out, "short_circuit_thermal").status == CheckStatus.PASS
    out = run([{**DC_RUN, **sc, "selected_row_ref": "r6"}])
    c = check(out, "short_circuit_thermal")
    assert c.status == CheckStatus.FAIL
    assert "6 mm² < 20 mm²" in c.explanation


def test_short_circuit_partial_and_absent() -> None:
    assert check(run([DC_RUN]), "short_circuit_thermal").status == CheckStatus.NOT_APPLICABLE
    out = run([{**DC_RUN, "fault_current_a": "10000"}])
    c = check(out, "short_circuit_thermal")
    assert c.status == CheckStatus.NOT_CHECKED
    assert c.missing == ["clearing_time_s", "k_value"]
    with pytest.raises(ValidationError, match="source of the k value"):
        run([{**DC_RUN, "k_value": "100"}])


def test_reference_validation_and_rule_pack() -> None:
    with pytest.raises(ValidationError, match="unknown cable table"):
        run([{**DC_RUN, "table_ref": "nope"}])
    with pytest.raises(ValidationError, match="not in table"):
        run([{**DC_RUN, "selected_row_ref": "nope"}])
    with pytest.raises(ValidationError, match="unique label"):
        run([DC_RUN, {**DC_RUN, "ref": "c2"}])
    with pytest.raises(ValidationError, match="rule_pack_id"):
        calculate(CableInput.model_validate({"tables": [], "runs": [], "rule_pack_id": "x"}))
    legacy = CableInput.model_validate({"tables": [], "runs": [], "rule_pack_id": None})
    assert legacy.rule_pack is None  # version 1.0.0 snapshots stay readable


def test_empty_and_deterministic() -> None:
    out = run([], tables=[])
    assert "No cable runs" in out.warnings[0]
    a = run([DC_RUN]).model_dump_json()
    assert a == run([DC_RUN]).model_dump_json()
