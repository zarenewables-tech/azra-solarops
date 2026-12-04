import type {
  ChangeSource,
  CircuitKind,
  CircuitPhase,
  ConductorMaterial,
  EquipmentSource,
  EquipmentType,
  RevisionStatus,
} from "./equipment";

export const EQUIPMENT_TYPE_LABELS: Record<EquipmentType, string> = {
  module: "PV module",
  inverter: "Inverter",
  battery: "Battery",
  pcs: "Power conversion system (PCS)",
  cable: "Cable",
  protection: "Protection device",
  switchgear: "Switchgear",
  mounting: "Mounting structure",
  transformer: "Transformer",
  other: "Other",
};

export const CHANGE_SOURCE_LABELS: Record<ChangeSource, string> = {
  initial: "Initial design",
  client: "Client request",
  ahj: "Authority (AHJ) comment",
  utility: "Utility / DISCOM comment",
  engineer: "Engineering change",
  equipment_substitution: "Equipment substitution",
  site_change: "Site change",
};

export const REVISION_STATUS_LABELS: Record<RevisionStatus, string> = {
  draft: "Draft",
  in_review: "In review",
  approved: "Approved",
  issued: "Issued",
  superseded: "Superseded (locked)",
};

export const SOURCE_LABELS: Record<EquipmentSource, string> = {
  catalogue: "Catalogue",
  customer_supplied: "Customer supplied",
  manual_entry: "Manual entry",
};

export interface SpecField {
  key: string;
  label: string;
  unit: string;
  kind?: "number" | "text" | "phases";
}

/**
 * Field names and units of the typed specification schemas in
 * apps/api/azra_api/equipment/specs.py. Only labels live here; the server validates every value.
 */
export const SPEC_FIELDS: Partial<Record<EquipmentType, SpecField[]>> = {
  module: [
    { key: "pmax_stc_w", label: "Maximum power at STC", unit: "W" },
    { key: "voc_v", label: "Open-circuit voltage (Voc)", unit: "V" },
    { key: "vmp_v", label: "Voltage at maximum power (Vmp)", unit: "V" },
    { key: "isc_a", label: "Short-circuit current (Isc)", unit: "A" },
    { key: "imp_a", label: "Current at maximum power (Imp)", unit: "A" },
    { key: "temp_coeff_voc_pct_per_c", label: "Temperature coefficient of Voc", unit: "%/°C" },
    { key: "temp_coeff_vmp_pct_per_c", label: "Temperature coefficient of Vmp", unit: "%/°C" },
    { key: "temp_coeff_isc_pct_per_c", label: "Temperature coefficient of Isc", unit: "%/°C" },
    { key: "max_series_fuse_a", label: "Maximum series fuse rating", unit: "A" },
    { key: "max_system_voltage_v", label: "Maximum system voltage", unit: "V" },
    { key: "operating_temp_min_c", label: "Operating temperature, minimum", unit: "°C" },
    { key: "operating_temp_max_c", label: "Operating temperature, maximum", unit: "°C" },
  ],
  inverter: [
    { key: "rated_ac_power_w", label: "Rated AC power", unit: "W" },
    { key: "rated_apparent_power_va", label: "Rated apparent power", unit: "VA" },
    { key: "max_dc_input_voltage_v", label: "Maximum DC input voltage", unit: "V" },
    { key: "mppt_voltage_min_v", label: "MPPT voltage range, minimum", unit: "V" },
    { key: "mppt_voltage_max_v", label: "MPPT voltage range, maximum", unit: "V" },
    { key: "startup_voltage_v", label: "Start-up voltage", unit: "V" },
    { key: "mppt_count", label: "Number of MPPTs", unit: "" },
    { key: "max_input_current_per_mppt_a", label: "Maximum input current per MPPT", unit: "A" },
    {
      key: "max_short_circuit_current_per_mppt_a",
      label: "Maximum short-circuit current per MPPT",
      unit: "A",
    },
    { key: "max_dc_input_power_w", label: "Maximum DC input power", unit: "W" },
    { key: "ac_voltage_v", label: "AC voltage", unit: "V" },
    { key: "ac_phases", label: "AC phases", unit: "", kind: "phases" },
    { key: "frequency_hz", label: "Frequency", unit: "Hz" },
    { key: "max_output_current_a", label: "Maximum output current", unit: "A" },
    { key: "power_factor_min", label: "Minimum power factor", unit: "" },
  ],
  battery: [
    { key: "chemistry", label: "Chemistry", unit: "", kind: "text" },
    { key: "nominal_energy_wh", label: "Nominal energy", unit: "Wh" },
    { key: "usable_energy_wh", label: "Usable energy", unit: "Wh" },
    { key: "nominal_voltage_v", label: "Nominal voltage", unit: "V" },
    { key: "max_charge_power_w", label: "Maximum charge power", unit: "W" },
    { key: "max_discharge_power_w", label: "Maximum discharge power", unit: "W" },
  ],
  pcs: [
    { key: "rated_power_w", label: "Rated power", unit: "W" },
    { key: "rated_apparent_power_va", label: "Rated apparent power", unit: "VA" },
    { key: "dc_voltage_min_v", label: "DC voltage range, minimum", unit: "V" },
    { key: "dc_voltage_max_v", label: "DC voltage range, maximum", unit: "V" },
    { key: "ac_voltage_v", label: "AC voltage", unit: "V" },
    { key: "ac_phases", label: "AC phases", unit: "", kind: "phases" },
    { key: "frequency_hz", label: "Frequency", unit: "Hz" },
  ],
};

export function specLabel(type: EquipmentType, key: string): string {
  const field = SPEC_FIELDS[type]?.find((f) => f.key === key);
  if (!field) return key;
  return field.unit ? `${field.label} (${field.unit})` : field.label;
}

export const CONFIG_FIELD_LABELS: Record<string, string> = {
  target_dc_capacity_kw: "Target DC capacity (kW)",
  target_ac_capacity_kw: "Target AC capacity (kW)",
  phase_type: "Phase",
  ac_voltage_v: "AC voltage (V)",
  frequency_hz: "Frequency (Hz)",
  design_min_cell_temp_c: "Minimum design cell temperature (°C)",
  design_max_cell_temp_c: "Maximum design cell temperature (°C)",
  temperature_source: "Temperature source",
  design_notes: "Design notes",
};

/** Display a stored value as entered; objects are shown as JSON, empty values as a dash. */
export function formatValue(v: unknown): string {
  if (v === null || v === undefined || v === "") return "—";
  if (typeof v === "string") return v;
  if (typeof v === "number" || typeof v === "boolean") return v.toString();
  return JSON.stringify(v);
}

export const CIRCUIT_KIND_LABELS: Record<CircuitKind, string> = {
  dc_string: "DC string cable",
  dc_feeder: "DC feeder",
  bess_dc: "Battery DC cable",
  ac_inverter_output: "AC inverter output",
  ac_feeder: "AC feeder",
  other: "Other",
};

export const PHASE_LABELS: Record<CircuitPhase, string> = {
  dc: "DC",
  single_phase: "AC single-phase",
  three_phase: "AC three-phase",
};

export const MATERIAL_LABELS: Record<ConductorMaterial, string> = {
  copper: "Copper",
  aluminium: "Aluminium",
};
