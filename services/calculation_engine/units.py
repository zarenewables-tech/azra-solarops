"""Unit conversions with exact factors (blueprint 10.2).

Internal units are SI. Every factor here is a definition, not an engineering value:

- 1 ft = 0.3048 m and 1 in = 25.4 mm exactly (International Yard and Pound Agreement, 1959).
- °F = °C × 9/5 + 32 and K = °C + 273.15 (definitions of the scales).
- 1 circular mil is the area of a circle 0.001 in in diameter, so
  1 kcmil = 1000 × π/4 × (0.0254 mm)² ≈ 0.506707479 mm².
- American Wire Gauge diameters follow the geometric definition in ASTM B258:
  d(n) = 0.005 in × 92^((36 − n) / 39), with 0 = 1/0, −1 = 2/0, −2 = 3/0, −3 = 4/0.
  This gives the *nominal solid-conductor* area; it is not a cable table and says nothing about
  ampacity or stranded construction.

All arithmetic uses Decimal in a fixed context so results are reproducible bit-for-bit.
"""

from __future__ import annotations

from collections.abc import Callable
from decimal import Decimal, localcontext
from enum import StrEnum

from calculation_engine.numbers import CONTEXT, D

FOOT_M = Decimal("0.3048")
INCH_MM = Decimal("25.4")
KELVIN_OFFSET = Decimal("273.15")

# π to 34 significant digits; the context below keeps 28, so this is not the limiting factor.
_PI = Decimal("3.141592653589793238462643383279503")


class Unit(StrEnum):
    METRE = "m"
    FOOT = "ft"
    MILLIMETRE = "mm"
    INCH = "in"
    DEGREE_C = "degC"
    DEGREE_F = "degF"
    KELVIN = "K"
    MM2 = "mm2"
    KCMIL = "kcmil"
    WATT = "W"
    KILOWATT = "kW"
    VOLT_AMPERE = "VA"
    KILOVOLT_AMPERE = "kVA"
    WATT_HOUR = "Wh"
    KILOWATT_HOUR = "kWh"
    VOLT = "V"
    AMPERE = "A"
    HERTZ = "Hz"
    PERCENT_PER_C = "%/degC"
    PER_C = "1/degC"


class UnitError(ValueError):
    """Raised for an unknown or incompatible unit pair. Never silently converted."""


def _scale(factor: Decimal) -> Callable[[Decimal], Decimal]:
    return lambda v: v * factor


def _inverse(factor: Decimal) -> Callable[[Decimal], Decimal]:
    return lambda v: v / factor


_THOUSAND = Decimal(1000)

_CONVERSIONS: dict[tuple[Unit, Unit], Callable[[Decimal], Decimal]] = {
    (Unit.FOOT, Unit.METRE): _scale(FOOT_M),
    (Unit.METRE, Unit.FOOT): _inverse(FOOT_M),
    (Unit.INCH, Unit.MILLIMETRE): _scale(INCH_MM),
    (Unit.MILLIMETRE, Unit.INCH): _inverse(INCH_MM),
    (Unit.METRE, Unit.MILLIMETRE): _scale(_THOUSAND),
    (Unit.MILLIMETRE, Unit.METRE): _inverse(_THOUSAND),
    (Unit.DEGREE_F, Unit.DEGREE_C): lambda v: (v - 32) * 5 / 9,
    (Unit.DEGREE_C, Unit.DEGREE_F): lambda v: v * 9 / 5 + 32,
    (Unit.DEGREE_C, Unit.KELVIN): lambda v: v + KELVIN_OFFSET,
    (Unit.KELVIN, Unit.DEGREE_C): lambda v: v - KELVIN_OFFSET,
    (Unit.KILOWATT, Unit.WATT): _scale(_THOUSAND),
    (Unit.WATT, Unit.KILOWATT): _inverse(_THOUSAND),
    (Unit.KILOVOLT_AMPERE, Unit.VOLT_AMPERE): _scale(_THOUSAND),
    (Unit.VOLT_AMPERE, Unit.KILOVOLT_AMPERE): _inverse(_THOUSAND),
    (Unit.KILOWATT_HOUR, Unit.WATT_HOUR): _scale(_THOUSAND),
    (Unit.WATT_HOUR, Unit.KILOWATT_HOUR): _inverse(_THOUSAND),
    (Unit.PERCENT_PER_C, Unit.PER_C): _inverse(Decimal(100)),
    (Unit.PER_C, Unit.PERCENT_PER_C): _scale(Decimal(100)),
}


def kcmil_mm2() -> Decimal:
    """Area of 1 kcmil in mm² (exact definition, evaluated in the fixed context)."""
    with localcontext(CONTEXT):
        return _THOUSAND * _PI / 4 * INCH_MM / 1000 * INCH_MM / 1000


def convert(value: Decimal | int | str, from_unit: Unit | str, to_unit: Unit | str) -> Decimal:
    """Convert ``value`` between units. Unknown or mismatched units raise ``UnitError``."""
    try:
        src, dst = Unit(from_unit), Unit(to_unit)
    except ValueError as exc:
        raise UnitError(str(exc)) from exc
    v = D(value)
    if src == dst:
        return v
    with localcontext(CONTEXT):
        if {src, dst} == {Unit.MM2, Unit.KCMIL}:
            factor = kcmil_mm2()
            return +(v * factor if src == Unit.KCMIL else v / factor)
        fn = _CONVERSIONS.get((src, dst))
        if fn is None:
            msg = f"Cannot convert {src.value} to {dst.value}."
            raise UnitError(msg)
        return +fn(v)


def percent_per_c_to_fraction(value: Decimal | int | str) -> Decimal:
    """Datasheet temperature coefficients are printed in %/°C; equations use fraction per °C."""
    return convert(value, Unit.PERCENT_PER_C, Unit.PER_C)


_AWG_ALIASES = {"1/0": 0, "2/0": -1, "3/0": -2, "4/0": -3}


def awg_number(size: str | int) -> int:
    """Parse an AWG size such as ``"10"``, ``"1/0"`` or ``"4/0"`` into the gauge number n."""
    if isinstance(size, int):
        n = size
    else:
        text = size.strip().upper().removesuffix("AWG").strip()
        if text in _AWG_ALIASES:
            n = _AWG_ALIASES[text]
        else:
            try:
                n = int(text)
            except ValueError as exc:
                msg = f"Unknown AWG size {size!r}."
                raise UnitError(msg) from exc
    if not -3 <= n <= 40:
        msg = f"AWG size {size!r} is outside 4/0 to 40."
        raise UnitError(msg)
    return n


def awg_diameter_mm(size: str | int) -> Decimal:
    """Nominal solid-conductor diameter (ASTM B258 geometric definition)."""
    n = awg_number(size)
    with localcontext(CONTEXT):
        return +(Decimal("0.127") * Decimal(92) ** (Decimal(36 - n) / Decimal(39)))


def awg_area_mm2(size: str | int) -> Decimal:
    """Nominal solid-conductor cross-section in mm². Not an ampacity or cable-table value."""
    d = awg_diameter_mm(size)
    with localcontext(CONTEXT):
        return +(_PI / 4 * d * d)
