"""Typed calculation outputs (blueprint 9.2, 10.1, 20.4)."""

from __future__ import annotations

from enum import StrEnum

from pydantic import BaseModel, ConfigDict, Field


class CheckStatus(StrEnum):
    """Exactly the five statuses of blueprint 9.2. PASS is a calculation check, not approval."""

    PASS = "PASS"  # noqa: S105 - a status label, not a password
    FAIL = "FAIL"
    WARNING = "WARNING"
    NOT_CHECKED = "NOT CHECKED"
    NOT_APPLICABLE = "NOT APPLICABLE"


class Value(BaseModel):
    """A calculated quantity. ``value`` is a canonical decimal string or ``None`` if it could
    not be calculated; ``missing`` then names the inputs that prevented it."""

    model_config = ConfigDict(frozen=True)

    key: str
    label: str
    value: str | None
    unit: str
    scope: str = "system"
    formula: str = ""
    missing: list[str] = Field(default_factory=list)


class Check(BaseModel):
    """One constraint with its status, the compared numbers and why."""

    model_config = ConfigDict(frozen=True)

    key: str
    label: str
    scope: str
    status: CheckStatus
    explanation: str
    value: str | None = None
    limit: str | None = None
    unit: str = ""
    missing: list[str] = Field(default_factory=list)
    rule_ids: list[str] = Field(default_factory=list)


class CalculationOutput(BaseModel):
    module_key: str
    calculation_version: str
    values: list[Value]
    checks: list[Check]
    warnings: list[str]
    unresolved_inputs: list[str]

    def status_counts(self) -> dict[str, int]:
        counts = {s.value: 0 for s in CheckStatus}
        for c in self.checks:
            counts[c.status.value] += 1
        return counts
