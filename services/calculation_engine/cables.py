"""Cable voltage drop, ampacity (with derating) and short-circuit thermal check (blueprint 12).

Equations, exactly as in blueprint 12 (R and X in Ω/km, L in m, so R·L/1000 is in Ω):

    ΔV_DC = 2 × L_one_way × I × R_per_length
    ΔV_1φ = 2 × L_one_way × I × (R cosφ + X sinφ)
    ΔV_3φ = √3 × L_one_way × I × (R cosφ + X sinφ)
    Voltage_drop_percent = 100 × ΔV / V_nominal
    I_corrected = I_base × Π(derating factors)
    S_required = I_fault × sqrt(t_clearing) / k

Data rules (CLAUDE.md rules 6 and 9; blueprint 12 "Do not invent generic ampacity tables"):
- Base ampacity, R and X come only from a cable table row supplied by the caller, with its
  source. Without a table the ampacity check is NOT CHECKED with
  "ampacity data unavailable — engineer selection required".
- No derating factor, k value or voltage-drop limit is built in. They are inputs with sources.
  A voltage-drop limit entered on a run wins; otherwise the project's published rule pack may
  supply one for the run's circuit kind, and the check records the rule id and source.
- Derating factors are engineer-entered (no rule key exists for them yet), so the ampacity result
  is at best WARNING. Protective-device and terminal-temperature relationships are NOT CHECKED.
- A PASS that depends on an unverified cable table becomes WARNING.
- AC with no reactance uses resistance only and says so.
"""

from __future__ import annotations

from decimal import Decimal, localcontext
from enum import StrEnum
from typing import Annotated, Self

from pydantic import BaseModel, ConfigDict, Field, model_validator

from calculation_engine.numbers import CONTEXT, plain
from calculation_engine.results import CalculationOutput, Check, CheckStatus, Value
from calculation_engine.rules import CircuitKind, RulePackInput, find_voltage_drop_limit

MODULE_KEY = "cables"
CALCULATION_VERSION = "1.1.0"
AMPACITY_UNAVAILABLE = "ampacity data unavailable — engineer selection required"

Positive = Annotated[Decimal, Field(gt=0)]
NonNegative = Annotated[Decimal, Field(ge=0)]


class CircuitPhase(StrEnum):
    DC = "dc"
    SINGLE_PHASE = "single_phase"
    THREE_PHASE = "three_phase"


class _In(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class TableRow(_In):
    """One conductor size from a cable table, with values exactly as the source gives them."""

    ref: str
    size_label: str
    area_mm2: Positive
    base_ampacity_a: Positive | None = None
    resistance_ohm_per_km: Positive | None = None
    reactance_ohm_per_km: NonNegative | None = None


class CableTable(_In):
    ref: str
    name: str
    verified: bool
    source: str
    conductor_material: str
    insulation: str
    conductor_temp_rating_c: Decimal | None = None
    installation_method: str
    resistance_basis: str = ""
    rows: list[TableRow]


class DeratingFactor(_In):
    name: str
    factor: Annotated[Decimal, Field(gt=0, le=2)]
    source: Annotated[str, Field(min_length=1)]


class CableRun(_In):
    ref: str
    label: str
    phase: CircuitPhase
    circuit_kind: CircuitKind | None = None
    one_way_length_m: Positive | None = None
    design_current_a: Positive | None = None
    nominal_voltage_v: Positive | None = None
    power_factor: Annotated[Decimal, Field(gt=0, le=1)] | None = None
    table_ref: str | None = None
    selected_row_ref: str | None = None
    derating_factors: list[DeratingFactor] = Field(default_factory=list)
    voltage_drop_limit_pct: Annotated[Decimal, Field(gt=0, le=100)] | None = None
    voltage_drop_limit_source: str | None = None
    fault_current_a: Positive | None = None
    clearing_time_s: Positive | None = None
    k_value: Positive | None = None
    k_source: str | None = None

    @model_validator(mode="after")
    def _sources(self) -> Self:
        if self.voltage_drop_limit_pct is not None and not self.voltage_drop_limit_source:
            msg = f"{self.label}: give the source of the voltage-drop limit."
            raise ValueError(msg)
        if self.k_value is not None and not self.k_source:
            msg = f"{self.label}: give the source of the k value."
            raise ValueError(msg)
        return self


class CableInput(_In):
    tables: list[CableTable]
    runs: list[CableRun]
    rule_pack: RulePackInput | None = None
    # Calculation version 1.0.0 snapshots carry ``rule_pack_id: null``; accepted only as null.
    rule_pack_id: None = None

    @model_validator(mode="after")
    def _references(self) -> Self:
        tables = {t.ref: t for t in self.tables}
        labels = [r.label for r in self.runs]
        if len(labels) != len(set(labels)):
            msg = "Every cable run needs a unique label (results are reported per label)."
            raise ValueError(msg)
        for r in self.runs:
            if r.table_ref is None:
                continue
            table = tables.get(r.table_ref)
            if table is None:
                msg = f"{r.label}: unknown cable table {r.table_ref}."
                raise ValueError(msg)
            if r.selected_row_ref and r.selected_row_ref not in {x.ref for x in table.rows}:
                msg = f"{r.label}: the selected size is not in table {table.name}."
                raise ValueError(msg)
        return self


def _sqrt(value: Decimal) -> Decimal:
    return value.sqrt(CONTEXT)


def voltage_drop_v(
    phase: CircuitPhase,
    length_m: Decimal,
    current_a: Decimal,
    r_ohm_per_km: Decimal,
    x_ohm_per_km: Decimal | None,
    power_factor: Decimal | None,
) -> Decimal:
    """ΔV in volts. AC needs a power factor; X None means resistance-only."""
    with localcontext(CONTEXT):
        r = r_ohm_per_km / 1000
        if phase == CircuitPhase.DC:
            return 2 * length_m * current_a * r
        if power_factor is None:
            msg = "AC voltage drop needs a power factor."
            raise ValueError(msg)
        x = (x_ohm_per_km or Decimal(0)) / 1000
        sin_phi = _sqrt(1 - power_factor * power_factor)
        impedance = r * power_factor + x * sin_phi
        multiplier = Decimal(2) if phase == CircuitPhase.SINGLE_PHASE else _sqrt(Decimal(3))
        return multiplier * length_m * current_a * impedance


def corrected_ampacity(base_a: Decimal, factors: list[Decimal]) -> Decimal:
    with localcontext(CONTEXT):
        result = base_a
        for f in factors:
            result *= f
        return result


def required_area_mm2(fault_a: Decimal, clearing_s: Decimal, k: Decimal) -> Decimal:
    with localcontext(CONTEXT):
        return fault_a * _sqrt(clearing_s) / k


def _no_pack_limit_reason(pack: RulePackInput | None, kind: CircuitKind | None) -> str:
    if pack is None:
        return "no rule pack is selected for this project"
    if kind is None:
        return f"the run has no circuit kind to look up in rule pack {pack.label()}"
    return f"rule pack {pack.label()} has no voltage-drop limit for {kind.value} circuits"


def calculate(inp: CableInput) -> CalculationOutput:
    with localcontext(CONTEXT):
        return _calculate(inp)


def _formula(phase: CircuitPhase) -> str:
    return {
        CircuitPhase.DC: "ΔV = 2 × L × I × R",
        CircuitPhase.SINGLE_PHASE: "ΔV = 2 × L × I × (R cosφ + X sinφ)",
        CircuitPhase.THREE_PHASE: "ΔV = √3 × L × I × (R cosφ + X sinφ)",
    }[phase]


def _calculate(inp: CableInput) -> CalculationOutput:
    tables = {t.ref: t for t in inp.tables}
    values: list[Value] = []
    checks: list[Check] = []
    warnings: list[str] = []
    if not inp.runs:
        warnings.append("No cable runs are defined for this revision.")

    for run in inp.runs:
        scope = f"cable:{run.label}"
        table = tables.get(run.table_ref) if run.table_ref else None
        row = (
            next((x for x in table.rows if x.ref == run.selected_row_ref), None)
            if table and run.selected_row_ref
            else None
        )
        downgrade = table is not None and not table.verified
        # A limit entered on the run is a project-specific override and wins; otherwise the
        # project's published rule pack may set one for the run's circuit kind (blueprint 3).
        vd_limit = run.voltage_drop_limit_pct
        vd_source = run.voltage_drop_limit_source or ""
        vd_rule_ids: list[str] = []
        if vd_limit is None:
            found = find_voltage_drop_limit(inp.rule_pack, run.circuit_kind)
            if found is not None and inp.rule_pack is not None:
                vd_limit, rule = found
                vd_source = f"{inp.rule_pack.label()}: {rule.source}"
                vd_rule_ids = [rule.rule_id]

        def soften(
            status: CheckStatus, text: str, *, downgrade: bool = downgrade
        ) -> tuple[CheckStatus, str]:
            if status == CheckStatus.PASS and downgrade:
                return (
                    CheckStatus.WARNING,
                    text + " Would pass, but the cable table is not verified — engineer review"
                    " required.",
                )
            return status, text

        # ---- voltage drop ----
        vd_missing = [
            name
            for name, v in (
                ("one_way_length_m", run.one_way_length_m),
                ("design_current_a", run.design_current_a),
                ("nominal_voltage_v", run.nominal_voltage_v),
                ("selected cable size", row),
            )
            if v is None
        ]
        if row is not None and row.resistance_ohm_per_km is None:
            vd_missing.append("resistance_ohm_per_km (cable table)")
        if run.phase != CircuitPhase.DC and run.power_factor is None:
            vd_missing.append("power_factor")
        dv: Decimal | None = None
        pct: Decimal | None = None
        method = ""
        if not vd_missing:
            assert row is not None  # noqa: S101
            assert row.resistance_ohm_per_km is not None  # noqa: S101
            assert run.one_way_length_m is not None  # noqa: S101
            assert run.design_current_a is not None  # noqa: S101
            assert run.nominal_voltage_v is not None  # noqa: S101
            dv = voltage_drop_v(
                run.phase,
                run.one_way_length_m,
                run.design_current_a,
                row.resistance_ohm_per_km,
                row.reactance_ohm_per_km,
                run.power_factor,
            )
            pct = 100 * dv / run.nominal_voltage_v
            if run.phase == CircuitPhase.DC:
                method = "DC, resistance"
            elif row.reactance_ohm_per_km is None:
                method = "AC, resistance only (no reactance in the cable table)"
                warnings.append(
                    f"{run.label}: AC voltage drop uses resistance only because the cable table"
                    " gives no reactance."
                )
            else:
                method = "AC, full impedance (R and X)"
        values += [
            Value(
                key="voltage_drop_v",
                label=f"Voltage drop ({method or 'not calculated'})",
                value=None if dv is None else plain(dv),
                unit="V",
                scope=scope,
                formula=_formula(run.phase) + "  (R, X in Ω/km × L/1000)",
                missing=vd_missing,
            ),
            Value(
                key="voltage_drop_pct",
                label="Voltage drop",
                value=None if pct is None else plain(pct),
                unit="%",
                scope=scope,
                formula="100 × ΔV / V_nominal",
                missing=vd_missing,
            ),
        ]
        label = "Voltage drop within the design limit"
        if pct is None:
            checks.append(
                Check(
                    key="voltage_drop_limit",
                    label=label,
                    scope=scope,
                    status=CheckStatus.NOT_CHECKED,
                    explanation="Not checked: missing " + ", ".join(vd_missing) + ".",
                    unit="%",
                    missing=vd_missing,
                )
            )
        elif vd_limit is None:
            checks.append(
                Check(
                    key="voltage_drop_limit",
                    label=label,
                    scope=scope,
                    status=CheckStatus.NOT_CHECKED,
                    explanation="Not checked: no voltage-drop limit has been entered for this"
                    " run, and "
                    + _no_pack_limit_reason(inp.rule_pack, run.circuit_kind)
                    + " — engineer review required.",
                    value=plain(pct),
                    unit="%",
                    missing=["voltage_drop_limit_pct"],
                )
            )
        else:
            ok = pct <= vd_limit
            status, text = soften(
                CheckStatus.PASS if ok else CheckStatus.FAIL,
                f"{plain(pct)} % {'≤' if ok else '>'} {plain(vd_limit)} %"
                f" ({vd_source}): {'within' if ok else 'outside'} the limit.",
            )
            checks.append(
                Check(
                    key="voltage_drop_limit",
                    label=label,
                    scope=scope,
                    status=status,
                    explanation=text,
                    value=plain(pct),
                    limit=plain(vd_limit),
                    unit="%",
                    rule_ids=vd_rule_ids,
                )
            )

        # ---- ampacity ----
        amp_label = "Corrected ampacity ≥ design current"
        if table is None or row is None or row.base_ampacity_a is None:
            missing = (
                ["cable table"]
                if table is None
                else ["selected cable size"]
                if row is None
                else ["base_ampacity_a (cable table)"]
            )
            checks.append(
                Check(
                    key="ampacity",
                    label=amp_label,
                    scope=scope,
                    status=CheckStatus.NOT_CHECKED,
                    explanation=f"Not checked: {AMPACITY_UNAVAILABLE}.",
                    unit="A",
                    missing=missing,
                )
            )
        else:
            factors = [f.factor for f in run.derating_factors]
            corrected = corrected_ampacity(row.base_ampacity_a, factors)
            values += [
                Value(
                    key="base_ampacity_a",
                    label=f"Base ampacity ({table.name}, {row.size_label})",
                    value=plain(row.base_ampacity_a),
                    unit="A",
                    scope=scope,
                    formula=f"Source: {table.source}",
                ),
                *[
                    Value(
                        key=f"derating_factor_{i}",
                        label=f"Derating factor: {f.name}",
                        value=plain(f.factor),
                        unit="",
                        scope=scope,
                        formula=f"Source: {f.source}",
                    )
                    for i, f in enumerate(run.derating_factors, start=1)
                ],
                Value(
                    key="corrected_ampacity_a",
                    label="Corrected ampacity",
                    value=plain(corrected),
                    unit="A",
                    scope=scope,
                    formula="I_base × Π derating factors",
                ),
            ]
            if run.design_current_a is None:
                checks.append(
                    Check(
                        key="ampacity",
                        label=amp_label,
                        scope=scope,
                        status=CheckStatus.NOT_CHECKED,
                        explanation="Not checked: missing design_current_a.",
                        unit="A",
                        missing=["design_current_a"],
                    )
                )
            else:
                ok = corrected >= run.design_current_a
                text = (
                    f"{plain(corrected)} A {'≥' if ok else '<'} {plain(run.design_current_a)} A:"
                    f" {'sufficient' if ok else 'insufficient'}."
                )
                status = CheckStatus.FAIL
                if ok:
                    status = CheckStatus.WARNING
                    text += (
                        " Derating factors are engineer-entered; confirm"
                        " that every applicable factor is included — engineer review required."
                    )
                    if downgrade:
                        text += " The cable table is not verified."
                checks.append(
                    Check(
                        key="ampacity",
                        label=amp_label,
                        scope=scope,
                        status=status,
                        explanation=text,
                        value=plain(corrected),
                        limit=plain(run.design_current_a),
                        unit="A",
                    )
                )
            if table.conductor_temp_rating_c is None:
                warnings.append(
                    f"{run.label}: the cable table has no conductor temperature rating."
                )
        checks.append(
            Check(
                key="protective_device_and_terminals",
                label="Protective device relationship and terminal temperature limits",
                scope=scope,
                status=CheckStatus.NOT_CHECKED,
                explanation="Not checked: these relationships come from the active code/rule"
                " pack (none loaded) and equipment terminal ratings — engineer review required.",
            )
        )

        # ---- candidate sizes ----
        if table is not None and run.design_current_a is not None:
            factors = [f.factor for f in run.derating_factors]
            candidates = []
            for r in table.rows:
                if r.base_ampacity_a is None:
                    continue
                if corrected_ampacity(r.base_ampacity_a, factors) < run.design_current_a:
                    continue
                if vd_limit is not None:
                    if (
                        r.resistance_ohm_per_km is None
                        or run.one_way_length_m is None
                        or run.nominal_voltage_v is None
                        or (run.phase != CircuitPhase.DC and run.power_factor is None)
                    ):
                        continue
                    drop = voltage_drop_v(
                        run.phase,
                        run.one_way_length_m,
                        run.design_current_a,
                        r.resistance_ohm_per_km,
                        r.reactance_ohm_per_km,
                        run.power_factor,
                    )
                    if 100 * drop / run.nominal_voltage_v > vd_limit:
                        continue
                candidates.append(r)
            candidates.sort(key=lambda r: r.area_mm2)
            values.append(
                Value(
                    key="candidate_sizes",
                    label="Sizes in this table meeting ampacity"
                    + (" and voltage drop" if vd_limit is not None else ""),
                    value=", ".join(r.size_label for r in candidates) if candidates else "none",
                    unit="",
                    scope=scope,
                    formula="Engineer selection required; see the checks for limitations.",
                )
            )

        # ---- short-circuit thermal ----
        sc_label = "Short-circuit thermal withstand (adiabatic)"
        if run.fault_current_a is None and run.clearing_time_s is None and run.k_value is None:
            checks.append(
                Check(
                    key="short_circuit_thermal",
                    label=sc_label,
                    scope=scope,
                    status=CheckStatus.NOT_APPLICABLE,
                    explanation="Not requested: no fault current, clearing time or k value"
                    " entered. This does not replace protection coordination or a fault study.",
                )
            )
        else:
            sc_missing = [
                n
                for n, v in (
                    ("fault_current_a", run.fault_current_a),
                    ("clearing_time_s", run.clearing_time_s),
                    ("k_value", run.k_value),
                    ("selected cable size", row),
                )
                if v is None
            ]
            if sc_missing:
                checks.append(
                    Check(
                        key="short_circuit_thermal",
                        label=sc_label,
                        scope=scope,
                        status=CheckStatus.NOT_CHECKED,
                        explanation="Not checked: missing " + ", ".join(sc_missing) + ".",
                        unit="mm²",
                        missing=sc_missing,
                    )
                )
            else:
                assert run.fault_current_a is not None  # noqa: S101
                assert run.clearing_time_s is not None  # noqa: S101
                assert run.k_value is not None  # noqa: S101
                assert row is not None  # noqa: S101
                s_req = required_area_mm2(run.fault_current_a, run.clearing_time_s, run.k_value)
                values.append(
                    Value(
                        key="required_area_mm2",
                        label="Minimum area for fault withstand",
                        value=plain(s_req),
                        unit="mm²",
                        scope=scope,
                        formula=f"I_fault × √t / k  (k from {run.k_source})",
                    )
                )
                ok = row.area_mm2 >= s_req
                status, text = soften(
                    CheckStatus.PASS if ok else CheckStatus.FAIL,
                    f"{plain(row.area_mm2)} mm² {'≥' if ok else '<'} {plain(s_req)} mm²:"
                    f" {'within' if ok else 'outside'} the limit. This does not replace"
                    " protective-device coordination, equipment withstand or a fault study.",
                )
                checks.append(
                    Check(
                        key="short_circuit_thermal",
                        label=sc_label,
                        scope=scope,
                        status=status,
                        explanation=text,
                        value=plain(row.area_mm2),
                        limit=plain(s_req),
                        unit="mm²",
                    )
                )

    unverified = sorted({t.name for t in inp.tables if not t.verified})
    if unverified:
        warnings.append(
            "Cable tables not verified: " + ", ".join(unverified) + ". Results using them are"
            " WARNING at best."
        )
    pack_text = (
        "No country/jurisdiction rule pack is selected for this project."
        if inp.rule_pack is None
        else f"Rule pack {inp.rule_pack.label()} ({inp.rule_pack.country_code}) supplied any"
        " voltage-drop limits marked with its name."
    )
    warnings.append(
        pack_text + " Derating factors are engineer-entered and protective-device relationships"
        " are NOT CHECKED in this calculation version."
    )
    unresolved = sorted(
        {n for v in values for n in v.missing} | {n for c in checks for n in c.missing}
    )
    return CalculationOutput(
        module_key=MODULE_KEY,
        calculation_version=CALCULATION_VERSION,
        values=values,
        checks=checks,
        warnings=warnings,
        unresolved_inputs=unresolved,
    )
