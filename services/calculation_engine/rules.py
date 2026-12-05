"""Rule-pack parameters the calculation modules understand (blueprint 3, 10.2, 20.5).

Country and jurisdiction multipliers and limits never live in shared code as constants. A
published rule pack supplies them as data. Each rule names a source, edition and clause that a
person typed and a second person approved. The run's input snapshot carries the whole pack, so the
run can be reproduced from the snapshot alone.

This module ships **no values**. It defines which rule keys exist, the shape and sanity range
of their parameters, and the small deterministic functions that apply them. The calculation
modules and the publish-time regression tests (``rules_engine``) call the same functions, so a
pack's test cases exercise exactly the code a run uses.

The ranges below only reject typing mistakes (for example 125 for a factor). They are not
engineering limits and say nothing about which value is right for a jurisdiction.
"""

from __future__ import annotations

from datetime import date
from decimal import Decimal, localcontext
from enum import StrEnum
from typing import Annotated, Any, Self

from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator

from calculation_engine.numbers import CONTEXT, plain


class RuleKey(StrEnum):
    PV_MPPT_OPERATING_CURRENT_FACTOR = "pv.mppt_operating_current_factor"
    PV_MPPT_SHORT_CIRCUIT_CURRENT_FACTOR = "pv.mppt_short_circuit_current_factor"
    CABLE_VOLTAGE_DROP_LIMIT = "cable.voltage_drop_limit_pct"


class CircuitKind(StrEnum):
    """Cable circuit kinds (blueprint 12 inputs). Rule packs may set limits per kind."""

    DC_STRING = "dc_string"
    DC_FEEDER = "dc_feeder"
    BESS_DC = "bess_dc"
    AC_INVERTER_OUTPUT = "ac_inverter_output"
    AC_FEEDER = "ac_feeder"
    OTHER = "other"


class _Params(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class FactorParams(_Params):
    """A dimensionless multiplier applied to a summed current before it is compared."""

    factor: Annotated[Decimal, Field(ge=1, le=3)]


class VoltageDropLimitParams(_Params):
    """A maximum voltage drop in percent of nominal voltage for one circuit kind."""

    circuit_kind: CircuitKind
    limit_pct: Annotated[Decimal, Field(gt=0, le=20)]


class _CaseIn(_Params):
    pass


class CurrentCaseIn(_CaseIn):
    current_a: Annotated[Decimal, Field(ge=0)]


class VoltageDropCaseIn(_CaseIn):
    circuit_kind: CircuitKind
    voltage_drop_pct: Annotated[Decimal, Field(ge=0)]


class RuleSpec(BaseModel):
    model_config = ConfigDict(frozen=True)

    key: RuleKey
    title: str
    module_key: str
    description: str
    params_model: type[_Params]
    case_input_model: type[_CaseIn]
    case_output_keys: tuple[str, ...]


CATALOGUE: dict[RuleKey, RuleSpec] = {
    RuleKey.PV_MPPT_OPERATING_CURRENT_FACTOR: RuleSpec(
        key=RuleKey.PV_MPPT_OPERATING_CURRENT_FACTOR,
        title="MPPT operating-current design factor",
        module_key="pv_strings",
        description="Multiplies the sum of string Imp (STC) on one MPPT before it is compared with"
        " the inverter's maximum input current per MPPT.",
        params_model=FactorParams,
        case_input_model=CurrentCaseIn,
        case_output_keys=("design_current_a",),
    ),
    RuleKey.PV_MPPT_SHORT_CIRCUIT_CURRENT_FACTOR: RuleSpec(
        key=RuleKey.PV_MPPT_SHORT_CIRCUIT_CURRENT_FACTOR,
        title="MPPT short-circuit-current design factor",
        module_key="pv_strings",
        description="Multiplies the sum of string Isc (STC) on one MPPT before it is compared with"
        " the inverter's maximum short-circuit current per MPPT.",
        params_model=FactorParams,
        case_input_model=CurrentCaseIn,
        case_output_keys=("design_current_a",),
    ),
    RuleKey.CABLE_VOLTAGE_DROP_LIMIT: RuleSpec(
        key=RuleKey.CABLE_VOLTAGE_DROP_LIMIT,
        title="Voltage-drop limit for a circuit kind",
        module_key="cables",
        description="The maximum voltage drop (% of nominal voltage) for cable runs of one circuit"
        " kind that have no project-specific limit of their own.",
        params_model=VoltageDropLimitParams,
        case_input_model=VoltageDropCaseIn,
        case_output_keys=("applies", "limit_pct", "within_limit"),
    ),
}


def parse_params(key: RuleKey, parameters: dict[str, Any]) -> _Params:
    return CATALOGUE[key].params_model.model_validate(parameters)


# ---- the snapshot of a published pack, as a calculation input ------------------------------


class RuleInput(_Params):
    rule_id: Annotated[str, Field(min_length=1, max_length=100)]
    rule_key: RuleKey
    parameters: dict[str, Any]
    # "<publisher> <document> <edition> — <clause/table>", as the approved rule records it.
    source: Annotated[str, Field(min_length=1, max_length=800)]

    @model_validator(mode="after")
    def _params(self) -> Self:
        try:
            parse_params(self.rule_key, self.parameters)
        except ValidationError as exc:
            msg = f"Rule {self.rule_key}: parameters are not valid ({exc.error_count()} errors)."
            raise ValueError(msg) from exc
        return self


class RulePackInput(_Params):
    id: Annotated[str, Field(min_length=1, max_length=100)]
    name: str
    version: Annotated[str, Field(min_length=1, max_length=30)]
    country_code: Annotated[str, Field(pattern="^(IN|US)$")]
    effective_from: date
    effective_to: date | None = None
    content_sha256: Annotated[str, Field(pattern="^[0-9a-f]{64}$")]
    rules: list[RuleInput]

    @model_validator(mode="after")
    def _unique(self) -> Self:
        seen: set[tuple[str, str]] = set()
        for r in self.rules:
            spec = CATALOGUE[r.rule_key]
            params = parse_params(r.rule_key, r.parameters)
            sub = str(params.circuit_kind) if isinstance(params, VoltageDropLimitParams) else ""
            if (r.rule_key, sub) in seen:
                msg = f"The pack has more than one rule for {spec.title}" + (
                    f" ({sub})." if sub else "."
                )
                raise ValueError(msg)
            seen.add((r.rule_key, sub))
        return self

    def label(self) -> str:
        return f"{self.name} v{self.version}"


# ---- deterministic application functions (used by the modules and by pack tests) ------------


def find_factor(pack: RulePackInput | None, key: RuleKey) -> tuple[Decimal, RuleInput] | None:
    if pack is None:
        return None
    for r in pack.rules:
        if r.rule_key == key:
            return FactorParams.model_validate(r.parameters).factor, r
    return None


def find_voltage_drop_limit(
    pack: RulePackInput | None, circuit_kind: CircuitKind | None
) -> tuple[Decimal, RuleInput] | None:
    if pack is None or circuit_kind is None:
        return None
    for r in pack.rules:
        if r.rule_key != RuleKey.CABLE_VOLTAGE_DROP_LIMIT:
            continue
        params = VoltageDropLimitParams.model_validate(r.parameters)
        if params.circuit_kind == circuit_kind:
            return params.limit_pct, r
    return None


def design_current(current_a: Decimal, factor: Decimal) -> Decimal:
    """``I_design = I × factor`` (the factor comes from the active rule pack)."""
    with localcontext(CONTEXT):
        return current_a * factor


def evaluate_case(
    key: RuleKey, parameters: dict[str, Any], case_input: dict[str, Any]
) -> dict[str, str | bool | None]:
    """Apply one rule to a test-case input with the same functions a run uses. Every output
    value is a canonical string (or a boolean), so expected outputs compare exactly."""
    if CATALOGUE[key].params_model is FactorParams:
        factor = FactorParams.model_validate(parameters).factor
        current = CurrentCaseIn.model_validate(case_input).current_a
        return {"design_current_a": plain(design_current(current, factor))}
    limit = VoltageDropLimitParams.model_validate(parameters)
    case = VoltageDropCaseIn.model_validate(case_input)
    if case.circuit_kind != limit.circuit_kind:
        return {"applies": False, "limit_pct": None, "within_limit": None}
    return {
        "applies": True,
        "limit_pct": plain(limit.limit_pct),
        "within_limit": case.voltage_drop_pct <= limit.limit_pct,
    }
