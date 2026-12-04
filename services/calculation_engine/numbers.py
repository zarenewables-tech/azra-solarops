"""Deterministic decimal arithmetic shared by every calculation."""

from __future__ import annotations

from decimal import ROUND_CEILING, ROUND_FLOOR, ROUND_HALF_EVEN, Context, Decimal, localcontext

# Fixed precision and rounding so a stored input snapshot always reproduces the same output,
# whatever the caller's thread-local decimal context is.
CONTEXT = Context(prec=28, rounding=ROUND_HALF_EVEN)


def D(value: Decimal | int | str) -> Decimal:  # noqa: N802 - short, conventional name
    """Exact Decimal from a Decimal, int or decimal string. Floats are refused (binary error)."""
    if isinstance(value, bool | float):
        msg = "Use Decimal, int or a decimal string, not float or bool."
        raise TypeError(msg)
    result = value if isinstance(value, Decimal) else Decimal(value)
    if not result.is_finite():
        msg = f"Not a finite number: {value!r}."
        raise ValueError(msg)
    return result


def floor_int(value: Decimal) -> int:
    with localcontext(CONTEXT):
        return int(value.to_integral_value(rounding=ROUND_FLOOR))


def ceil_int(value: Decimal) -> int:
    with localcontext(CONTEXT):
        return int(value.to_integral_value(rounding=ROUND_CEILING))


def plain(value: Decimal) -> str:
    """Canonical string for snapshots: no exponent notation, no trailing zeros."""
    with localcontext(CONTEXT):
        normalized = (+value).normalize()
    if normalized == normalized.to_integral_value():
        return str(normalized.quantize(Decimal(1)))
    return format(normalized, "f")
