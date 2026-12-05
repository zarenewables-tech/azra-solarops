"""Unit conversions. Expected values follow from the exact definitions in units.py."""

from __future__ import annotations

from decimal import Decimal

import pytest

from calculation_engine.numbers import D, ceil_int, floor_int, plain
from calculation_engine.units import (
    Unit,
    UnitError,
    awg_area_mm2,
    awg_diameter_mm,
    awg_number,
    convert,
    kcmil_mm2,
    percent_per_c_to_fraction,
)


def test_exact_length_conversions() -> None:
    assert convert("100", Unit.FOOT, Unit.METRE) == Decimal("30.48")
    assert convert("30.48", "m", "ft") == Decimal(100)
    assert convert(1, Unit.INCH, Unit.MILLIMETRE) == Decimal("25.4")
    assert convert("2500", "mm", "m") == Decimal("2.5")


def test_temperature_scales() -> None:
    assert convert(-40, Unit.DEGREE_C, Unit.DEGREE_F) == Decimal(-40)
    assert convert(212, Unit.DEGREE_F, Unit.DEGREE_C) == Decimal(100)
    assert convert(0, Unit.DEGREE_C, Unit.KELVIN) == Decimal("273.15")


def test_power_energy_and_coefficients() -> None:
    assert convert("12.5", Unit.KILOWATT, Unit.WATT) == Decimal(12500)
    assert convert(5000, "VA", "kVA") == Decimal(5)
    assert convert(3, "kWh", "Wh") == Decimal(3000)
    assert percent_per_c_to_fraction("-0.29") == Decimal("-0.0029")


def test_kcmil_is_the_circular_mil_definition() -> None:
    assert plain(kcmil_mm2()).startswith("0.50670747")
    assert convert(250, Unit.KCMIL, Unit.MM2).quantize(Decimal("0.001")) == Decimal("126.677")
    assert convert(convert(250, "kcmil", "mm2"), "mm2", "kcmil").quantize(Decimal("1E-20")) == 250


def test_awg_geometric_definition() -> None:
    # 36 AWG is 0.005 in = 0.127 mm by definition; 0000 (4/0) is 0.46 in = 11.684 mm.
    assert awg_diameter_mm(36) == Decimal("0.127")
    assert awg_diameter_mm("4/0").quantize(Decimal("0.001")) == Decimal("11.684")
    assert awg_number("1/0") == 0
    assert awg_number("10 AWG") == 10
    assert awg_area_mm2(36) > 0
    with pytest.raises(UnitError):
        awg_number("5/0")
    with pytest.raises(UnitError):
        awg_number("x")


def test_incompatible_units_are_refused() -> None:
    with pytest.raises(UnitError):
        convert(1, Unit.METRE, Unit.WATT)
    with pytest.raises(UnitError):
        convert(1, "furlong", "m")


def test_numbers_refuse_float_and_round_deterministically() -> None:
    with pytest.raises(TypeError):
        D(0.1)  # type: ignore[arg-type]
    with pytest.raises(ValueError, match="finite"):
        D("NaN")
    assert floor_int(Decimal("13.99")) == 13
    assert ceil_int(Decimal("7.01")) == 8
    assert ceil_int(Decimal(8)) == 8
    assert plain(Decimal("1E+1")) == "10"
    assert plain(Decimal("43.600")) == "43.6"


def test_plain_decimal_drops_storage_padding_only() -> None:
    from decimal import Decimal

    from azra_api.core.decimals import plain_decimal

    # SYNTHETIC TEST FIXTURE — not design data
    assert plain_decimal(Decimal("415.000")) == "415"
    assert plain_decimal(Decimal("18.520400")) == "18.5204"
    assert plain_decimal(Decimal("1000.000")) == "1000"
    assert plain_decimal(Decimal("0.000")) == "0"
    assert plain_decimal(Decimal("-5.500")) == "-5.5"
    assert plain_decimal(Decimal("0.0001")) == "0.0001"
