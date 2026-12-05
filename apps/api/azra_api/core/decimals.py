"""Decimal output without storage padding (polish: "415" instead of "415.000").

Database NUMERIC columns pad values to their scale. The API returns the same value without
trailing zeros and never in exponent notation. Only the JSON text changes: the number is
identical, so nothing is rounded or lost.
"""

from __future__ import annotations

from decimal import Decimal
from typing import Annotated

from pydantic import PlainSerializer


def plain_decimal(value: Decimal) -> str:
    if not value.is_finite():  # pragma: no cover - NUMERIC columns hold finite values
        return str(value)
    return format(value.normalize(), "f")


PlainDecimal = Annotated[Decimal, PlainSerializer(plain_decimal, return_type=str, when_used="json")]
