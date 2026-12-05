"""PV module temperature-corrected voltages, string sizing, MPPT and inverter capacity checks.

Implements blueprint section 11 exactly as written there:

    Voc_cold = Voc_STC × [1 + beta_Voc × (T_cell_min − 25 °C)]
    Vmp_hot  = Vmp_STC × [1 + beta_Vmp × (T_cell_max − 25 °C)]
    N_series_max_voltage = floor(inverter_max_DC_voltage / Voc_cold)
    N_series_min_MPPT    = ceil(inverter_MPPT_min_voltage / Vmp_hot)
    DC_capacity_kWp = module_count × module_Pmax_W / 1000
    DC_AC_ratio     = total_DC_STC_kWp / total_inverter_AC_kW

The same Vmp equation at T_cell_min gives Vmp_cold for the MPPT upper-limit comparison, and the
Voc_cold limit is also compared with the module's maximum system voltage. 25 °C is the cell
temperature that defines STC. Coefficients are entered as datasheets print them (%/°C) and
converted to fraction per °C explicitly.

What this version deliberately does **not** decide (status NOT CHECKED, with the numbers shown):
- MPPT current and short-circuit current checks without a design factor from the project's
  published rule pack (blueprint 11). With one, ``Σ I × factor`` is compared with the inverter
  limit and the rule id and source are recorded on the check. Currents are STC values; no
  temperature correction is applied.
- String fuse condition: it also needs the inverter reverse-current contribution, which is not
  captured yet.
- Start-up voltage: the comparison condition is manufacturer-specific; the engineer confirms it.
- DC/AC ratio limit: no limit is defined without a rule pack or manufacturer guidance.

Any PASS computed from equipment that is not verified against its datasheet is reported as
WARNING instead (CLAUDE.md rule 9: no false PASS).
"""

from __future__ import annotations

from collections import defaultdict
from decimal import Decimal, localcontext
from typing import Annotated, Self

from pydantic import BaseModel, ConfigDict, Field, model_validator

from calculation_engine.numbers import CONTEXT, ceil_int, floor_int, plain
from calculation_engine.results import CalculationOutput, Check, CheckStatus, Value
from calculation_engine.rules import (
    RuleInput,
    RuleKey,
    RulePackInput,
    design_current,
    find_factor,
)
from calculation_engine.units import percent_per_c_to_fraction

MODULE_KEY = "pv_strings"
CALCULATION_VERSION = "1.1.0"
STC_CELL_TEMP_C = Decimal(25)  # definition of Standard Test Conditions (blueprint 11)

OptDec = Decimal | None
Ref = Annotated[str, Field(min_length=1, max_length=100)]


class _In(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class ModuleInput(_In):
    ref: Ref
    label: str
    verified: bool
    has_datasheet: bool
    quantity: Annotated[int, Field(ge=1)] | None = None
    pmax_stc_w: OptDec = None
    voc_v: OptDec = None
    vmp_v: OptDec = None
    isc_a: OptDec = None
    imp_a: OptDec = None
    temp_coeff_voc_pct_per_c: OptDec = None
    temp_coeff_vmp_pct_per_c: OptDec = None
    max_series_fuse_a: OptDec = None
    max_system_voltage_v: OptDec = None


class InverterInput(_In):
    ref: Ref
    label: str
    verified: bool
    has_datasheet: bool
    quantity: Annotated[int, Field(ge=1)] = 1
    rated_ac_power_w: OptDec = None
    max_dc_input_voltage_v: OptDec = None
    mppt_voltage_min_v: OptDec = None
    mppt_voltage_max_v: OptDec = None
    startup_voltage_v: OptDec = None
    mppt_count: Annotated[int, Field(ge=1)] | None = None
    max_input_current_per_mppt_a: OptDec = None
    max_short_circuit_current_per_mppt_a: OptDec = None
    max_dc_input_power_w: OptDec = None


class StringGroup(_In):
    """``parallel_strings`` identical strings of ``modules_per_string`` modules on one MPPT of
    each unit of the inverter entry (the layout repeats on every identical unit)."""

    ref: Ref
    inverter_ref: Ref
    module_ref: Ref
    mppt_number: Annotated[int, Field(ge=1, le=1000)]
    modules_per_string: Annotated[int, Field(ge=1, le=1000)]
    parallel_strings: Annotated[int, Field(ge=1, le=1000)]


class PvStringInput(_In):
    t_cell_min_c: OptDec = None
    t_cell_max_c: OptDec = None
    temperature_source: str | None = None
    modules: list[ModuleInput]
    inverters: list[InverterInput]
    strings: list[StringGroup]
    rule_pack: RulePackInput | None = None
    # Calculation version 1.0.0 snapshots carry ``rule_pack_id: null``; it is still accepted
    # (only as null) so those snapshots can be re-read.
    rule_pack_id: None = None

    @model_validator(mode="after")
    def _references(self) -> Self:
        modules = {m.ref for m in self.modules}
        inverters = {i.ref for i in self.inverters}
        if len(modules) != len(self.modules) or len(inverters) != len(self.inverters):
            msg = "Equipment references must be unique."
            raise ValueError(msg)
        for s in self.strings:
            if s.module_ref not in modules:
                msg = f"String {s.ref} refers to an unknown module {s.module_ref}."
                raise ValueError(msg)
            if s.inverter_ref not in inverters:
                msg = f"String {s.ref} refers to an unknown inverter {s.inverter_ref}."
                raise ValueError(msg)
        return self


# ---- helpers ------------------------------------------------------------------------------


def _fmt(v: Decimal | None) -> str | None:
    return None if v is None else plain(v)


def _need(**inputs: object) -> list[str]:
    return [name for name, value in inputs.items() if value is None]


def _unverified(*items: ModuleInput | InverterInput) -> list[str]:
    return [i.label for i in items if not (i.verified and i.has_datasheet)]


def _compare(
    *,
    key: str,
    label: str,
    scope: str,
    ok: bool,
    value: Decimal,
    limit: Decimal,
    unit: str,
    relation: str,
    unverified: list[str],
) -> Check:
    verb = "within" if ok else "outside"
    explanation = f"{plain(value)} {unit} {relation} {plain(limit)} {unit}: {verb} the limit."
    status = CheckStatus.PASS if ok else CheckStatus.FAIL
    if ok and unverified:
        status = CheckStatus.WARNING
        explanation += (
            f" Would pass, but {', '.join(unverified)} is not verified against its datasheet"
            " — engineer review required."
        )
    return Check(
        key=key,
        label=label,
        scope=scope,
        status=status,
        explanation=explanation,
        value=plain(value),
        limit=plain(limit),
        unit=unit,
    )


def _not_checked(
    key: str, label: str, scope: str, missing: list[str], unit: str = "", why: str = ""
) -> Check:
    text = why or f"Not checked: missing {', '.join(missing)} — engineer review required."
    return Check(
        key=key,
        label=label,
        scope=scope,
        status=CheckStatus.NOT_CHECKED,
        explanation=text,
        unit=unit,
        missing=missing,
    )


def _mppt_current_check(
    *,
    key: str,
    label: str,
    scope: str,
    total: OptDec,
    total_name: str,
    limit: OptDec,
    limit_name: str,
    missing: list[str],
    rule: tuple[Decimal, RuleInput] | None,
    pack: RulePackInput | None,
    unverified: list[str],
) -> Check:
    """Compare ``total × factor`` with the inverter limit. The factor comes only from the
    project's published rule pack; without one the check is NOT CHECKED."""
    if rule is None:
        why = (
            "no rule pack is selected for this project"
            if pack is None
            else f"rule pack {pack.label()} has no rule for this design factor"
        )
        return Check(
            key=key,
            label=label,
            scope=scope,
            status=CheckStatus.NOT_CHECKED,
            explanation=f"Not checked: the comparison needs a design factor from the project's"
            f" country/jurisdiction rule pack, and {why} — engineer review required.",
            value=_fmt(total),
            limit=_fmt(limit),
            unit="A",
            missing=["rule pack design factor"],
        )
    factor, r = rule
    need = [*missing, *([limit_name] if limit is None else [])]
    if total is None or limit is None:
        return Check(
            key=key,
            label=label,
            scope=scope,
            status=CheckStatus.NOT_CHECKED,
            explanation=f"Not checked: missing {', '.join(need)} — engineer review required.",
            limit=_fmt(limit),
            unit="A",
            missing=need,
            rule_ids=[r.rule_id],
        )
    design = design_current(total, factor)
    result = _compare(
        key=key,
        label=label,
        scope=scope,
        ok=design <= limit,
        value=design,
        limit=limit,
        unit="A",
        relation="≤" if design <= limit else ">",
        unverified=unverified,
    )
    basis = (
        f"{total_name} {plain(total)} A × design factor {plain(factor)}"
        f" ({pack.label() if pack else ''}: {r.source}) = {plain(design)} A. "
    )
    return result.model_copy(
        update={"explanation": basis + result.explanation, "rule_ids": [r.rule_id]}
    )


class _ModuleVoltages:
    def __init__(self, m: ModuleInput, t_min: OptDec, t_max: OptDec) -> None:
        beta_voc = (
            percent_per_c_to_fraction(m.temp_coeff_voc_pct_per_c)
            if m.temp_coeff_voc_pct_per_c is not None
            else None
        )
        beta_vmp = (
            percent_per_c_to_fraction(m.temp_coeff_vmp_pct_per_c)
            if m.temp_coeff_vmp_pct_per_c is not None
            else None
        )
        self.voc_cold_missing = _need(
            voc_v=m.voc_v,
            temp_coeff_voc_pct_per_c=beta_voc,
            design_min_cell_temp_c=t_min,
        )
        self.vmp_hot_missing = _need(
            vmp_v=m.vmp_v,
            temp_coeff_vmp_pct_per_c=beta_vmp,
            design_max_cell_temp_c=t_max,
        )
        self.vmp_cold_missing = _need(
            vmp_v=m.vmp_v,
            temp_coeff_vmp_pct_per_c=beta_vmp,
            design_min_cell_temp_c=t_min,
        )
        self.voc_cold = _corrected(m.voc_v, beta_voc, t_min)
        self.vmp_hot = _corrected(m.vmp_v, beta_vmp, t_max)
        self.vmp_cold = _corrected(m.vmp_v, beta_vmp, t_min)


def _corrected(v_stc: OptDec, beta: OptDec, t_cell: OptDec) -> OptDec:
    """V_STC × [1 + beta × (T_cell − 25 °C)], or None if any input is missing."""
    if v_stc is None or beta is None or t_cell is None:
        return None
    return v_stc * (1 + beta * (t_cell - STC_CELL_TEMP_C))


# ---- calculation --------------------------------------------------------------------------


def calculate(inp: PvStringInput) -> CalculationOutput:
    """Deterministic: the same input always yields the same output, whatever the caller's
    decimal context."""
    with localcontext(CONTEXT):
        return _calculate(inp)


def _calculate(inp: PvStringInput) -> CalculationOutput:
    values: list[Value] = []
    checks: list[Check] = []
    warnings: list[str] = []
    modules = {m.ref: m for m in inp.modules}
    inverters = {i.ref: i for i in inp.inverters}
    t_min, t_max = inp.t_cell_min_c, inp.t_cell_max_c

    if t_min is None or t_max is None:
        warnings.append(
            "Design cell temperatures are not entered; temperature-corrected voltages and string"
            " limits cannot be calculated."
        )
    if not inp.strings:
        warnings.append("No strings are defined for this revision.")

    # Module temperature-corrected voltages (only modules used by strings).
    used_modules = list(dict.fromkeys(s.module_ref for s in inp.strings))
    volts: dict[str, _ModuleVoltages] = {}
    for ref in used_modules:
        m = modules[ref]
        mv = _ModuleVoltages(m, t_min, t_max)
        volts[ref] = mv
        scope = f"module:{m.label}"
        values += [
            Value(
                key="voc_cold",
                label="Open-circuit voltage at minimum cell temperature (Voc,cold)",
                value=_fmt(mv.voc_cold),
                unit="V",
                scope=scope,
                formula="Voc_STC × [1 + beta_Voc × (T_cell_min − 25 °C)]",
                missing=mv.voc_cold_missing,
            ),
            Value(
                key="vmp_hot",
                label="Voltage at maximum power, maximum cell temperature (Vmp,hot)",
                value=_fmt(mv.vmp_hot),
                unit="V",
                scope=scope,
                formula="Vmp_STC × [1 + beta_Vmp × (T_cell_max − 25 °C)]",
                missing=mv.vmp_hot_missing,
            ),
            Value(
                key="vmp_cold",
                label="Voltage at maximum power, minimum cell temperature (Vmp,cold)",
                value=_fmt(mv.vmp_cold),
                unit="V",
                scope=scope,
                formula="Vmp_STC × [1 + beta_Vmp × (T_cell_min − 25 °C)]",
                missing=mv.vmp_cold_missing,
            ),
        ]

    # String-length limits per inverter/module pair.
    pairs = list(dict.fromkeys((s.inverter_ref, s.module_ref) for s in inp.strings))
    for inv_ref, mod_ref in pairs:
        inv, m, mv = inverters[inv_ref], modules[mod_ref], volts[mod_ref]
        scope = f"pair:{inv.label} + {m.label}"
        limits: dict[str, int | None] = {}
        specs = [
            (
                "n_max_inverter_voltage",
                "Maximum modules per string (inverter maximum DC voltage)",
                "floor(inverter_max_DC_voltage / Voc_cold)",
                inv.max_dc_input_voltage_v,
                mv.voc_cold,
                "max_dc_input_voltage_v",
                mv.voc_cold_missing,
                floor_int,
            ),
            (
                "n_max_module_voltage",
                "Maximum modules per string (module maximum system voltage)",
                "floor(module_max_system_voltage / Voc_cold)",
                m.max_system_voltage_v,
                mv.voc_cold,
                "max_system_voltage_v",
                mv.voc_cold_missing,
                floor_int,
            ),
            (
                "n_min_mppt",
                "Minimum modules per string (MPPT minimum voltage)",
                "ceil(inverter_MPPT_min_voltage / Vmp_hot)",
                inv.mppt_voltage_min_v,
                mv.vmp_hot,
                "mppt_voltage_min_v",
                mv.vmp_hot_missing,
                ceil_int,
            ),
            (
                "n_max_mppt",
                "Maximum modules per string (MPPT maximum voltage)",
                "floor(inverter_MPPT_max_voltage / Vmp_cold)",
                inv.mppt_voltage_max_v,
                mv.vmp_cold,
                "mppt_voltage_max_v",
                mv.vmp_cold_missing,
                floor_int,
            ),
        ]
        all_missing: list[str] = []
        for key, label, formula, limit_v, per_module, limit_name, upstream, rounder in specs:
            missing = ([limit_name] if limit_v is None else []) + upstream
            n: int | None = None
            if not missing and per_module is not None and limit_v is not None:
                n = rounder(limit_v / per_module) if per_module > 0 else None
                if n is None:
                    missing = ["positive per-module voltage"]
            limits[key] = n
            all_missing += missing
            values.append(
                Value(
                    key=key,
                    label=label,
                    value=None if n is None else str(n),
                    unit="modules",
                    scope=scope,
                    formula=formula,
                    missing=missing,
                )
            )
        if all(v is not None for v in limits.values()):
            low = limits["n_min_mppt"]
            high = min(v for k, v in limits.items() if k != "n_min_mppt" and v is not None)
            assert low is not None  # noqa: S101
            candidates = list(range(max(low, 1), high + 1))
            values.append(
                Value(
                    key="feasible_string_lengths",
                    label="Modules per string satisfying all voltage limits",
                    value=", ".join(str(c) for c in candidates) if candidates else "none",
                    unit="modules",
                    scope=scope,
                    formula="n_min_mppt ≤ N ≤ min(n_max_inverter_voltage, n_max_module_voltage,"
                    " n_max_mppt)",
                )
            )
            if not candidates:
                warnings.append(
                    f"No string length satisfies every voltage limit for {inv.label} with"
                    f" {m.label}."
                )
        else:
            values.append(
                Value(
                    key="feasible_string_lengths",
                    label="Modules per string satisfying all voltage limits",
                    value=None,
                    unit="modules",
                    scope=scope,
                    missing=sorted(set(all_missing)),
                )
            )

    # Per string group voltage checks.
    for s in inp.strings:
        inv, m, mv = inverters[s.inverter_ref], modules[s.module_ref], volts[s.module_ref]
        scope = f"string:{s.ref} ({inv.label} MPPT {s.mppt_number})"
        n_series = Decimal(s.modules_per_string)
        unverified = _unverified(inv, m)

        def voltage_check(
            key: str,
            label: str,
            per_module: OptDec,
            upstream: list[str],
            limit: OptDec,
            limit_name: str,
            *,
            upper: bool,
            scope: str = scope,
            n_series: Decimal = n_series,
            unverified: list[str] = unverified,
        ) -> Check:
            missing = upstream + ([limit_name] if limit is None else [])
            if missing or per_module is None or limit is None:
                return _not_checked(key, label, scope, missing, "V")
            string_v = n_series * per_module
            ok = string_v <= limit if upper else string_v >= limit
            return _compare(
                key=key,
                label=label,
                scope=scope,
                ok=ok,
                value=string_v,
                limit=limit,
                unit="V",
                relation="≤" if upper else "≥",
                unverified=unverified,
            )

        checks += [
            voltage_check(
                "string_voc_cold_vs_inverter_max_dc",
                "String Voc,cold vs inverter maximum DC input voltage",
                mv.voc_cold,
                mv.voc_cold_missing,
                inv.max_dc_input_voltage_v,
                "max_dc_input_voltage_v",
                upper=True,
            ),
            voltage_check(
                "string_voc_cold_vs_module_max_system",
                "String Voc,cold vs module maximum system voltage",
                mv.voc_cold,
                mv.voc_cold_missing,
                m.max_system_voltage_v,
                "max_system_voltage_v",
                upper=True,
            ),
            voltage_check(
                "string_vmp_hot_vs_mppt_min",
                "String Vmp,hot vs inverter MPPT minimum voltage",
                mv.vmp_hot,
                mv.vmp_hot_missing,
                inv.mppt_voltage_min_v,
                "mppt_voltage_min_v",
                upper=False,
            ),
            voltage_check(
                "string_vmp_cold_vs_mppt_max",
                "String Vmp,cold vs inverter MPPT maximum voltage",
                mv.vmp_cold,
                mv.vmp_cold_missing,
                inv.mppt_voltage_max_v,
                "mppt_voltage_max_v",
                upper=True,
            ),
        ]
        startup_detail = (
            f" Inverter start-up voltage {plain(inv.startup_voltage_v)} V;"
            if inv.startup_voltage_v is not None
            else " Inverter start-up voltage not entered;"
        )
        vmp_hot_detail = (
            f" string Vmp,hot {plain(n_series * mv.vmp_hot)} V." if mv.vmp_hot is not None else ""
        )
        checks.append(
            _not_checked(
                "startup_voltage",
                "Inverter start-up voltage condition",
                scope,
                [],
                "V",
                why="Not checked: the start-up condition is manufacturer-specific and must be"
                " confirmed by the engineer." + startup_detail + vmp_hot_detail,
            )
        )
        if inv.mppt_count is None:
            checks.append(
                _not_checked("mppt_exists", "MPPT number exists on inverter", scope, ["mppt_count"])
            )
        else:
            ok = s.mppt_number <= inv.mppt_count
            mppt_status = CheckStatus.PASS if ok else CheckStatus.FAIL
            mppt_text = f"MPPT {s.mppt_number} of {inv.mppt_count} on {inv.label}."
            if ok and _unverified(inv):
                mppt_status = CheckStatus.WARNING
                mppt_text += (
                    f" Would pass, but {inv.label} is not verified against its datasheet"
                    " — engineer review required."
                )
            checks.append(
                Check(
                    key="mppt_exists",
                    label="MPPT number exists on inverter",
                    scope=scope,
                    status=mppt_status,
                    explanation=mppt_text,
                    value=str(s.mppt_number),
                    limit=str(inv.mppt_count),
                )
            )
        checks.append(
            _not_checked(
                "string_fuse",
                "String fuse condition",
                scope,
                [],
                "A",
                why="Not checked: needs the module maximum series fuse rating, inverter reverse"
                " current contribution (not captured yet) and the project's jurisdiction rules."
                f" Module maximum series fuse: {_fmt(m.max_series_fuse_a) or '—'}"
                f" A; parallel strings on this MPPT entry: {s.parallel_strings}.",
            )
        )

    # Per MPPT aggregation (current checks need a rule-pack design factor).
    mppts: dict[tuple[str, int], list[StringGroup]] = defaultdict(list)
    for s in inp.strings:
        mppts[(s.inverter_ref, s.mppt_number)].append(s)
    for (inv_ref, mppt), groups in mppts.items():
        inv = inverters[inv_ref]
        scope = f"mppt:{inv.label} MPPT {mppt}"
        imp_total: Decimal | None = Decimal(0)
        isc_total: Decimal | None = Decimal(0)
        current_missing: list[str] = []
        for g in groups:
            m = modules[g.module_ref]
            if m.imp_a is None:
                imp_total = None
                current_missing.append(f"imp_a ({m.label})")
            elif imp_total is not None:
                imp_total += m.imp_a * g.parallel_strings
            if m.isc_a is None:
                isc_total = None
                current_missing.append(f"isc_a ({m.label})")
            elif isc_total is not None:
                isc_total += m.isc_a * g.parallel_strings
        values += [
            Value(
                key="mppt_imp_stc_total",
                label="Sum of string Imp at STC on this MPPT (no design factor applied)",
                value=_fmt(imp_total),
                unit="A",
                scope=scope,
                formula="Σ Imp_STC × parallel strings",
                missing=[x for x in current_missing if x.startswith("imp_a")],
            ),
            Value(
                key="mppt_isc_stc_total",
                label="Sum of string Isc at STC on this MPPT (no design factor applied)",
                value=_fmt(isc_total),
                unit="A",
                scope=scope,
                formula="Σ Isc_STC × parallel strings",
                missing=[x for x in current_missing if x.startswith("isc_a")],
            ),
        ]
        unverified = _unverified(
            inv, *{g.module_ref: modules[g.module_ref] for g in groups}.values()
        )
        checks += [
            _mppt_current_check(
                key="mppt_operating_current",
                label="MPPT operating current vs inverter maximum input current",
                scope=scope,
                total=imp_total,
                total_name="Σ Imp_STC",
                limit=inv.max_input_current_per_mppt_a,
                limit_name="max_input_current_per_mppt_a",
                missing=[x for x in current_missing if x.startswith("imp_a")],
                rule=find_factor(inp.rule_pack, RuleKey.PV_MPPT_OPERATING_CURRENT_FACTOR),
                pack=inp.rule_pack,
                unverified=unverified,
            ),
            _mppt_current_check(
                key="mppt_short_circuit_current",
                label="MPPT short-circuit current vs inverter maximum short-circuit current",
                scope=scope,
                total=isc_total,
                total_name="Σ Isc_STC",
                limit=inv.max_short_circuit_current_per_mppt_a,
                limit_name="max_short_circuit_current_per_mppt_a",
                missing=[x for x in current_missing if x.startswith("isc_a")],
                rule=find_factor(inp.rule_pack, RuleKey.PV_MPPT_SHORT_CIRCUIT_CURRENT_FACTOR),
                pack=inp.rule_pack,
                unverified=unverified,
            ),
        ]
        layouts = {(g.module_ref, g.modules_per_string) for g in groups}
        if len(layouts) > 1:
            checks.append(
                Check(
                    key="mppt_mixed_strings",
                    label="Strings on one MPPT are identical",
                    scope=scope,
                    status=CheckStatus.WARNING,
                    explanation="Strings with different modules or lengths share this MPPT;"
                    " engineer review required.",
                )
            )

    # Per inverter DC power and system totals.
    total_modules = 0
    dc_w: Decimal | None = Decimal(0)
    dc_missing: list[str] = []
    for inv in inp.inverters:
        groups = [s for s in inp.strings if s.inverter_ref == inv.ref]
        scope = f"inverter:{inv.label}"
        if not groups:
            warnings.append(f"No strings are assigned to {inv.label}.")
            continue
        per_unit_w: Decimal | None = Decimal(0)
        per_unit_missing: list[str] = []
        for g in groups:
            m = modules[g.module_ref]
            count = g.modules_per_string * g.parallel_strings
            total_modules += count * inv.quantity
            if m.pmax_stc_w is None or per_unit_w is None:
                per_unit_w = None
                per_unit_missing.append(f"pmax_stc_w ({m.label})")
            else:
                per_unit_w += count * m.pmax_stc_w
        values.append(
            Value(
                key="inverter_dc_stc_power",
                label="DC STC power connected to each unit",
                value=None if per_unit_w is None else plain(per_unit_w / 1000),
                unit="kWp",
                scope=scope,
                formula="Σ modules × Pmax_STC / 1000",
                missing=per_unit_missing,
            )
        )
        if per_unit_w is None or dc_w is None:
            dc_w = None
            dc_missing += per_unit_missing
        else:
            dc_w += per_unit_w * inv.quantity
        label = "DC STC power vs inverter maximum DC input power"
        if inv.max_dc_input_power_w is None or per_unit_w is None:
            miss = (["max_dc_input_power_w"] if inv.max_dc_input_power_w is None else []) + (
                per_unit_missing
            )
            checks.append(_not_checked("inverter_max_dc_power", label, scope, miss, "kW"))
        else:
            checks.append(
                _compare(
                    key="inverter_max_dc_power",
                    label=label,
                    scope=scope,
                    ok=per_unit_w <= inv.max_dc_input_power_w,
                    value=per_unit_w / 1000,
                    limit=inv.max_dc_input_power_w / 1000,
                    unit="kW",
                    relation="≤",
                    unverified=_unverified(inv, *(modules[g.module_ref] for g in groups)),
                )
            )

    ac_w: Decimal | None = Decimal(0)
    ac_missing: list[str] = []
    for inv in inp.inverters:
        if inv.rated_ac_power_w is None or ac_w is None:
            ac_w = None
            ac_missing.append(f"rated_ac_power_w ({inv.label})")
        else:
            ac_w += inv.rated_ac_power_w * inv.quantity
    dc_kwp = None if dc_w is None else dc_w / 1000
    ac_kw = None if ac_w is None else ac_w / 1000
    ratio = dc_kwp / ac_kw if dc_kwp is not None and ac_kw is not None and ac_kw > 0 else None
    values += [
        Value(
            key="total_modules",
            label="Modules in the string layout",
            value=str(total_modules),
            unit="modules",
            formula="Σ modules per string × parallel strings × inverter units",
        ),
        Value(
            key="dc_capacity_kwp",
            label="Total DC capacity at STC",
            value=_fmt(dc_kwp),
            unit="kWp",
            formula="module_count × module_Pmax_W / 1000",
            missing=dc_missing,
        ),
        Value(
            key="ac_capacity_kw",
            label="Total inverter rated AC power",
            value=_fmt(ac_kw),
            unit="kW",
            formula="Σ inverter rated AC power × quantity / 1000",
            missing=ac_missing,
        ),
        Value(
            key="dc_ac_ratio",
            label="DC/AC ratio",
            value=_fmt(ratio),
            unit="",
            formula="total_DC_STC_kWp / total_inverter_AC_kW",
            missing=dc_missing + ac_missing,
        ),
    ]
    checks.append(
        Check(
            key="dc_ac_ratio_limit",
            label="DC/AC ratio within allowed range",
            scope="system",
            status=CheckStatus.NOT_CHECKED,
            explanation="Not checked: no DC/AC ratio limit is defined in this calculation"
            " version; the engineer compares it with manufacturer guidance.",
            value=_fmt(ratio),
        )
    )
    for m in inp.modules:
        if m.quantity is None or m.ref not in used_modules:
            continue
        in_layout = sum(
            s.modules_per_string * s.parallel_strings * inverters[s.inverter_ref].quantity
            for s in inp.strings
            if s.module_ref == m.ref
        )
        ok = in_layout == m.quantity
        checks.append(
            Check(
                key="module_quantity_matches_layout",
                label="Module quantity matches the string layout",
                scope=f"module:{m.label}",
                status=CheckStatus.PASS if ok else CheckStatus.WARNING,
                explanation=f"{in_layout} modules in strings; {m.quantity} listed in the"
                " revision's equipment.",
                value=str(in_layout),
                limit=str(m.quantity),
                unit="modules",
            )
        )

    unverified_items = _unverified(*inp.modules, *inp.inverters)
    if unverified_items:
        warnings.append(
            "Not verified against a datasheet: "
            + ", ".join(unverified_items)
            + ". Results using them are WARNING at best."
        )
    if inp.rule_pack is None:
        warnings.append(
            "No country/jurisdiction rule pack is selected for this project: MPPT current checks"
            " are NOT CHECKED. String fuse and DC/AC ratio limits are NOT CHECKED in this"
            " calculation version."
        )
    else:
        warnings.append(
            f"Rule pack {inp.rule_pack.label()} ({inp.rule_pack.country_code}, effective"
            f" {inp.rule_pack.effective_from.isoformat()}) supplied the design factors used."
            " String fuse and DC/AC ratio limits are NOT CHECKED in this calculation version."
        )
    unresolved = sorted(
        {name for v in values for name in v.missing} | {n for c in checks for n in c.missing}
    )
    return CalculationOutput(
        module_key=MODULE_KEY,
        calculation_version=CALCULATION_VERSION,
        values=values,
        checks=checks,
        warnings=warnings,
        unresolved_inputs=unresolved,
    )
