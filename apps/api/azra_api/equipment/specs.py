"""Typed equipment specifications with explicit units (CLAUDE.md: SI internally, value + unit).

Fields mirror the inputs listed in blueprint section 11. Every field is optional because data
is entered from datasheets as it becomes available; `missing_fields` reports what later
calculations will need so the UI can show "engineer review required" instead of guessing.
Temperature coefficients are stored exactly as datasheets print them (% per °C).
"""

from __future__ import annotations

from decimal import Decimal
from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from azra_api.equipment.models import EquipmentType

Positive = Annotated[Decimal, Field(gt=0, max_digits=16, decimal_places=6)]
Celsius = Annotated[Decimal, Field(ge=-100, le=200, max_digits=8, decimal_places=3)]
PercentPerC = Annotated[Decimal, Field(ge=-5, le=5, max_digits=8, decimal_places=5)]
Count = Annotated[int, Field(ge=1, le=10_000)]
Ratio = Annotated[Decimal, Field(gt=0, le=1, max_digits=6, decimal_places=4)]
ShortText = Annotated[str, StringConstraints(strip_whitespace=True, max_length=120)]


class _Spec(BaseModel):
    model_config = ConfigDict(extra="forbid")


class ModuleSpec(_Spec):
    pmax_stc_w: Positive | None = None
    voc_v: Positive | None = None
    vmp_v: Positive | None = None
    isc_a: Positive | None = None
    imp_a: Positive | None = None
    temp_coeff_voc_pct_per_c: PercentPerC | None = None
    temp_coeff_vmp_pct_per_c: PercentPerC | None = None
    temp_coeff_isc_pct_per_c: PercentPerC | None = None
    max_series_fuse_a: Positive | None = None
    max_system_voltage_v: Positive | None = None
    operating_temp_min_c: Celsius | None = None
    operating_temp_max_c: Celsius | None = None


class InverterSpec(_Spec):
    rated_ac_power_w: Positive | None = None
    rated_apparent_power_va: Positive | None = None
    max_dc_input_voltage_v: Positive | None = None
    mppt_voltage_min_v: Positive | None = None
    mppt_voltage_max_v: Positive | None = None
    startup_voltage_v: Positive | None = None
    mppt_count: Count | None = None
    max_input_current_per_mppt_a: Positive | None = None
    max_short_circuit_current_per_mppt_a: Positive | None = None
    max_dc_input_power_w: Positive | None = None
    ac_voltage_v: Positive | None = None
    ac_phases: Literal[1, 3] | None = None
    frequency_hz: Positive | None = None
    max_output_current_a: Positive | None = None
    power_factor_min: Ratio | None = None


class BatterySpec(_Spec):
    chemistry: ShortText | None = None
    nominal_energy_wh: Positive | None = None
    usable_energy_wh: Positive | None = None
    nominal_voltage_v: Positive | None = None
    max_charge_power_w: Positive | None = None
    max_discharge_power_w: Positive | None = None


class PcsSpec(_Spec):
    rated_power_w: Positive | None = None
    rated_apparent_power_va: Positive | None = None
    dc_voltage_min_v: Positive | None = None
    dc_voltage_max_v: Positive | None = None
    ac_voltage_v: Positive | None = None
    ac_phases: Literal[1, 3] | None = None
    frequency_hz: Positive | None = None


class Parameter(_Spec):
    name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)]
    value: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)]
    unit: Annotated[str, StringConstraints(strip_whitespace=True, max_length=30)] = ""


class GenericSpec(_Spec):
    """Cables, protection, switchgear, mounting, transformers: named values with units, as on the
    datasheet. Verified cable ampacity tables are a separate, reviewed data set (Sprint 5)."""

    parameters: list[Parameter] = Field(default_factory=list, max_length=60)


SPEC_MODELS: dict[EquipmentType, type[_Spec]] = {
    EquipmentType.MODULE: ModuleSpec,
    EquipmentType.INVERTER: InverterSpec,
    EquipmentType.BATTERY: BatterySpec,
    EquipmentType.PCS: PcsSpec,
}

# Inputs blueprint section 11 lists for module/inverter checks. Missing ones are reported, never
# assumed.
CALCULATION_INPUTS: dict[EquipmentType, tuple[str, ...]] = {
    EquipmentType.MODULE: (
        "pmax_stc_w",
        "voc_v",
        "vmp_v",
        "isc_a",
        "imp_a",
        "temp_coeff_voc_pct_per_c",
        "max_series_fuse_a",
        "max_system_voltage_v",
    ),
    EquipmentType.INVERTER: (
        "rated_ac_power_w",
        "max_dc_input_voltage_v",
        "mppt_voltage_min_v",
        "mppt_voltage_max_v",
        "mppt_count",
        "max_input_current_per_mppt_a",
        "max_short_circuit_current_per_mppt_a",
    ),
}


def spec_model(equipment_type: EquipmentType) -> type[_Spec]:
    return SPEC_MODELS.get(equipment_type, GenericSpec)


def validate_specifications(equipment_type: EquipmentType, data: dict[str, Any]) -> dict[str, Any]:
    """Validate against the type's schema and return JSON-safe values (decimals as strings)."""
    model = spec_model(equipment_type).model_validate(data)
    _check_ranges(model)
    return model.model_dump(mode="json", exclude_none=True)


def _check_ranges(model: _Spec) -> None:
    pairs = (
        ("mppt_voltage_min_v", "mppt_voltage_max_v"),
        ("operating_temp_min_c", "operating_temp_max_c"),
        ("dc_voltage_min_v", "dc_voltage_max_v"),
        ("vmp_v", "voc_v"),
        ("imp_a", "isc_a"),
    )
    for low, high in pairs:
        lo, hi = getattr(model, low, None), getattr(model, high, None)
        if lo is not None and hi is not None and lo > hi:
            msg = f"{low} must not be greater than {high}."
            raise ValueError(msg)


def missing_fields(equipment_type: EquipmentType, specs: dict[str, Any]) -> list[str]:
    return [f for f in CALCULATION_INPUTS.get(equipment_type, ()) if specs.get(f) in (None, "")]
