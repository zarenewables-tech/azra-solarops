"""Deterministic helpers for management analytics (Sprint 10, ADR 0018).

These are operational statistics about the organisation's own work (counts, durations in
days). They are not engineering calculations and never judge a design.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime
from decimal import ROUND_HALF_UP, Decimal
from zoneinfo import ZoneInfo

_ONE_DP = Decimal("0.1")
_SECONDS_PER_DAY = Decimal(86400)


def local_date(moment: datetime, tz: ZoneInfo) -> date:
    return moment.astimezone(tz).date()


def month_start(day: date) -> date:
    return day.replace(day=1)


def add_months(day: date, months: int) -> date:
    """The first day of the month ``months`` after (or before) ``day``'s month."""
    index = day.year * 12 + (day.month - 1) + months
    return date(index // 12, index % 12 + 1, 1)


def month_keys(today: date, months: int) -> list[date]:
    """The first day of each of the last ``months`` calendar months, oldest first."""
    current = month_start(today)
    return [add_months(current, -offset) for offset in range(months - 1, -1, -1)]


def days_between(start: datetime, end: datetime) -> Decimal:
    """Elapsed calendar time in days, to one decimal place (never negative)."""
    seconds = Decimal(str(max((end - start).total_seconds(), 0.0)))
    return (seconds / _SECONDS_PER_DAY).quantize(_ONE_DP, rounding=ROUND_HALF_UP)


@dataclass(frozen=True)
class DurationStats:
    count: int
    median_days: Decimal | None
    mean_days: Decimal | None
    max_days: Decimal | None


def duration_stats(values: list[Decimal]) -> DurationStats:
    """Count, median, mean and maximum of durations in days, each to one decimal place.

    An empty list gives ``None`` for every statistic: no value is invented for missing data.
    """
    if not values:
        return DurationStats(0, None, None, None)
    ordered = sorted(values)
    n = len(ordered)
    mid = n // 2
    median = ordered[mid] if n % 2 else (ordered[mid - 1] + ordered[mid]) / 2
    mean = sum(ordered, Decimal(0)) / n
    return DurationStats(
        count=n,
        median_days=median.quantize(_ONE_DP, rounding=ROUND_HALF_UP),
        mean_days=mean.quantize(_ONE_DP, rounding=ROUND_HALF_UP),
        max_days=ordered[-1].quantize(_ONE_DP, rounding=ROUND_HALF_UP),
    )


def percent(part: int, whole: int) -> Decimal | None:
    """``part`` as a percentage of ``whole`` to one decimal place; ``None`` when whole is 0."""
    if whole <= 0:
        return None
    return (Decimal(part) * 100 / Decimal(whole)).quantize(_ONE_DP, rounding=ROUND_HALF_UP)
