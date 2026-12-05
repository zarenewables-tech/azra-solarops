import { apiDelete, apiGet, apiPatch, apiPost, apiPut, apiUpload, apiUrl } from "./client";
import type { PersonRef, ServicePhase } from "./projects";

/** Mirrors apps/api/azra_api/{equipment,design}/schemas. */

export type EquipmentType =
  | "module"
  | "inverter"
  | "battery"
  | "pcs"
  | "cable"
  | "protection"
  | "switchgear"
  | "mounting"
  | "transformer"
  | "other";
export type VerificationStatus = "unverified" | "verified" | "rejected";
export type RevisionStatus = "draft" | "in_review" | "approved" | "issued" | "superseded";
export type ChangeSource =
  "initial" | "client" | "ahj" | "utility" | "engineer" | "equipment_substitution" | "site_change";
export type EquipmentSource = "catalogue" | "customer_supplied" | "manual_entry";

export type Specifications = Record<string, unknown>;

export interface Manufacturer {
  id: string;
  name: string;
  website: string | null;
  country: string | null;
  status: "active" | "archived";
}

export interface Certification {
  id: string;
  scheme_or_standard: string;
  certificate_number: string | null;
  issuer: string | null;
  valid_from: string | null;
  valid_to: string | null;
  evidence_file_id: string | null;
  evidence_filename: string | null;
  status: VerificationStatus;
  expired: boolean;
  review_note: string | null;
  reviewed_by: PersonRef | null;
  reviewed_at: string | null;
}

export interface ModelSummary {
  id: string;
  manufacturer: Manufacturer;
  equipment_type: EquipmentType;
  model_number: string;
  datasheet_revision: string;
  has_datasheet: boolean;
  verification_status: VerificationStatus;
  missing_fields: string[];
  archived: boolean;
  updated_at: string;
}

export interface EquipmentModel extends ModelSummary {
  valid_from: string | null;
  valid_to: string | null;
  specifications: Specifications;
  notes: string | null;
  datasheet_file_id: string | null;
  datasheet_filename: string | null;
  verification_note: string | null;
  verified_by: PersonRef | null;
  verified_at: string | null;
  certifications: Certification[];
  created_by: PersonRef | null;
  created_at: string;
}

export interface ModelInput {
  manufacturer_id: string;
  equipment_type: EquipmentType;
  model_number: string;
  datasheet_revision?: string;
  specifications?: Specifications;
  notes?: string | null;
}

export interface ModelFilters {
  equipment_type?: EquipmentType | "";
  verification_status?: VerificationStatus | "";
  q?: string;
  include_archived?: boolean;
}

export interface CertificationInput {
  scheme_or_standard: string;
  certificate_number?: string | null;
  issuer?: string | null;
  valid_from?: string | null;
  valid_to?: string | null;
}

const eq = (orgId: string) => `/api/v1/organizations/${orgId}/equipment`;

function query(params: Record<string, string | boolean | undefined>): string {
  const qs = new URLSearchParams();
  for (const [k, v] of Object.entries(params)) {
    if (v === undefined || v === "" || v === false) continue;
    qs.set(k, String(v));
  }
  const s = qs.toString();
  return s ? `?${s}` : "";
}

export const equipmentApi = {
  manufacturers: async (orgId: string) =>
    (await apiGet<Manufacturer[]>(`${eq(orgId)}/manufacturers`)).data,
  createManufacturer: (orgId: string, body: { name: string; country?: string | null }) =>
    apiPost<Manufacturer>(`${eq(orgId)}/manufacturers`, body),
  models: async (orgId: string, filters: ModelFilters = {}) =>
    (
      await apiGet<ModelSummary[]>(
        `${eq(orgId)}/models${query({
          equipment_type: filters.equipment_type,
          verification_status: filters.verification_status,
          q: filters.q?.trim(),
          include_archived: filters.include_archived,
        })}`,
      )
    ).data,
  model: async (orgId: string, id: string) =>
    (await apiGet<EquipmentModel>(`${eq(orgId)}/models/${id}`)).data,
  createModel: (orgId: string, body: ModelInput) =>
    apiPost<EquipmentModel>(`${eq(orgId)}/models`, body),
  updateModel: (orgId: string, id: string, body: Record<string, unknown>) =>
    apiPatch<EquipmentModel>(`${eq(orgId)}/models/${id}`, body),
  uploadDatasheet: (orgId: string, id: string, file: File, revision?: string) => {
    const form = new FormData();
    form.append("file", file);
    if (revision) form.append("datasheet_revision", revision);
    return apiUpload<EquipmentModel>(`${eq(orgId)}/models/${id}/datasheet`, form);
  },
  verify: (orgId: string, id: string, decision: "verified" | "rejected", note?: string) =>
    apiPost<EquipmentModel>(`${eq(orgId)}/models/${id}/verification`, {
      decision,
      note: note || null,
    }),
  addCertification: (orgId: string, id: string, body: CertificationInput) =>
    apiPost<EquipmentModel>(`${eq(orgId)}/models/${id}/certifications`, body),
  uploadEvidence: (orgId: string, id: string, certId: string, file: File) => {
    const form = new FormData();
    form.append("file", file);
    return apiUpload<EquipmentModel>(
      `${eq(orgId)}/models/${id}/certifications/${certId}/evidence`,
      form,
    );
  },
  reviewCertification: (
    orgId: string,
    id: string,
    certId: string,
    decision: "verified" | "rejected",
    note?: string,
  ) =>
    apiPost<EquipmentModel>(`${eq(orgId)}/models/${id}/certifications/${certId}/review`, {
      decision,
      note: note || null,
    }),
  downloadUrl: (orgId: string, fileId: string) => apiUrl(`${eq(orgId)}/files/${fileId}/download`),
};

// ---- design revisions ---------------------------------------------------------------------

export interface RevisionSummary {
  id: string;
  revision_code: string;
  revision_number: number;
  status: RevisionStatus;
  revision_reason: string;
  change_source: ChangeSource;
  supersedes_revision_id: string | null;
  equipment_count: number;
  created_by: PersonRef | null;
  created_at: string;
  superseded_at: string | null;
}

export interface PvConfiguration {
  target_dc_capacity_kw: string | null;
  target_ac_capacity_kw: string | null;
  phase_type: ServicePhase;
  ac_voltage_v: string | null;
  frequency_hz: string | null;
  design_min_cell_temp_c: string | null;
  design_max_cell_temp_c: string | null;
  temperature_source: string | null;
  design_notes: string | null;
}

export interface Snapshot {
  id: string;
  equipment_model_id: string | null;
  equipment_type: EquipmentType;
  manufacturer: string;
  model: string;
  datasheet_revision: string;
  specifications: Specifications;
  datasheet_file_id: string | null;
  source_type: EquipmentSource;
  verified_status: VerificationStatus;
  missing_fields: string[];
  quantity: number | null;
  tag: string | null;
  notes: string | null;
  created_at: string;
}

export interface DesignWarning {
  code: string;
  message: string;
}

export interface PvString {
  id: string;
  inverter_snapshot_id: string;
  inverter_label: string;
  module_snapshot_id: string;
  module_label: string;
  mppt_number: number;
  modules_per_string: number;
  parallel_string_count: number;
  orientation_group: string | null;
  tilt_degrees: string | null;
  notes: string | null;
}

export interface StringInput {
  inverter_snapshot_id: string;
  module_snapshot_id: string;
  mppt_number: number;
  modules_per_string: number;
  parallel_string_count: number;
}

export type CircuitPhase = "dc" | "single_phase" | "three_phase";
export type CircuitKind =
  "dc_string" | "dc_feeder" | "bess_dc" | "ac_inverter_output" | "ac_feeder" | "other";

export interface DeratingFactor {
  name: string;
  factor: string;
  source: string;
}

export interface CableRun {
  id: string;
  tag: string;
  circuit_kind: CircuitKind;
  phase: CircuitPhase;
  from_label: string;
  to_label: string;
  one_way_length_m: string | null;
  design_current_a: string | null;
  design_current_basis: string;
  nominal_voltage_v: string | null;
  power_factor: string | null;
  cable_table_id: string | null;
  cable_table_name: string | null;
  cable_table_status: VerificationStatus | null;
  cable_table_row_id: string | null;
  size_label: string | null;
  derating_factors: DeratingFactor[];
  voltage_drop_limit_pct: string | null;
  voltage_drop_limit_source: string | null;
  fault_current_a: string | null;
  clearing_time_s: string | null;
  k_value: string | null;
  k_source: string | null;
  notes: string | null;
}

/** Body of POST/PUT cable-runs: every optional number is a decimal string or null. */
export interface CableRunInput {
  tag: string;
  circuit_kind: CircuitKind;
  phase: CircuitPhase;
  from_label: string;
  to_label: string;
  one_way_length_m: string | null;
  design_current_a: string | null;
  design_current_basis: string;
  nominal_voltage_v: string | null;
  power_factor: string | null;
  cable_table_id: string | null;
  cable_table_row_id: string | null;
  derating_factors: DeratingFactor[];
  voltage_drop_limit_pct: string | null;
  voltage_drop_limit_source: string | null;
  fault_current_a: string | null;
  clearing_time_s: string | null;
  k_value: string | null;
  k_source: string | null;
  notes: string | null;
}

export interface Revision extends RevisionSummary {
  editable: boolean;
  configuration: PvConfiguration;
  equipment: Snapshot[];
  strings: PvString[];
  cable_runs: CableRun[];
  warnings: DesignWarning[];
}

export interface FieldChange {
  field: string;
  before: unknown;
  after: unknown;
}

export interface RevisionComparison {
  base: RevisionSummary;
  target: RevisionSummary;
  configuration_changes: FieldChange[];
  equipment_changes: {
    change: "added" | "removed" | "changed";
    equipment_type: EquipmentType;
    label: string;
    fields: FieldChange[];
  }[];
}

export interface ManualEquipmentInput {
  equipment_type: EquipmentType;
  manufacturer: string;
  model: string;
  datasheet_revision?: string;
  source_type: "customer_supplied" | "manual_entry";
  quantity?: number | null;
  tag?: string | null;
}

const rev = (orgId: string, projectId: string) =>
  `/api/v1/organizations/${orgId}/projects/${projectId}/design-revisions`;

export const designApi = {
  list: async (orgId: string, projectId: string) =>
    (await apiGet<RevisionSummary[]>(rev(orgId, projectId))).data,
  get: async (orgId: string, projectId: string, id: string) =>
    (await apiGet<Revision>(`${rev(orgId, projectId)}/${id}`)).data,
  create: (
    orgId: string,
    projectId: string,
    body: { revision_reason: string; change_source: ChangeSource },
  ) => apiPost<Revision>(rev(orgId, projectId), body),
  saveConfiguration: (
    orgId: string,
    projectId: string,
    id: string,
    body: Record<string, string | null>,
  ) => apiPut<Revision>(`${rev(orgId, projectId)}/${id}/pv-configuration`, body),
  addFromCatalogue: (
    orgId: string,
    projectId: string,
    id: string,
    body: { equipment_model_id: string; quantity?: number | null; tag?: string | null },
  ) => apiPost<Revision>(`${rev(orgId, projectId)}/${id}/equipment`, body),
  addManual: (orgId: string, projectId: string, id: string, body: ManualEquipmentInput) =>
    apiPost<Revision>(`${rev(orgId, projectId)}/${id}/equipment/manual`, body),
  removeEquipment: (orgId: string, projectId: string, id: string, snapshotId: string) =>
    apiDelete(`${rev(orgId, projectId)}/${id}/equipment/${snapshotId}`),
  addString: (orgId: string, projectId: string, id: string, body: StringInput) =>
    apiPost<Revision>(`${rev(orgId, projectId)}/${id}/strings`, body),
  removeString: (orgId: string, projectId: string, id: string, stringId: string) =>
    apiDelete(`${rev(orgId, projectId)}/${id}/strings/${stringId}`),
  addCableRun: (orgId: string, projectId: string, id: string, body: CableRunInput) =>
    apiPost<Revision>(`${rev(orgId, projectId)}/${id}/cable-runs`, body),
  saveCableRun: (
    orgId: string,
    projectId: string,
    id: string,
    cableRunId: string,
    body: CableRunInput,
  ) => apiPut<Revision>(`${rev(orgId, projectId)}/${id}/cable-runs/${cableRunId}`, body),
  removeCableRun: (orgId: string, projectId: string, id: string, cableRunId: string) =>
    apiDelete(`${rev(orgId, projectId)}/${id}/cable-runs/${cableRunId}`),
  compare: async (orgId: string, projectId: string, base: string, target: string) =>
    (await apiGet<RevisionComparison>(`${rev(orgId, projectId)}/compare${query({ base, target })}`))
      .data,
};

// ---- calculations -------------------------------------------------------------------------

export type CheckStatus = "PASS" | "FAIL" | "WARNING" | "NOT CHECKED" | "NOT APPLICABLE";

export interface CalcValue {
  key: string;
  label: string;
  value: string | null;
  unit: string;
  scope: string;
  formula: string;
  missing: string[];
}

export interface CalcCheck {
  key: string;
  label: string;
  scope: string;
  status: CheckStatus;
  explanation: string;
  value: string | null;
  limit: string | null;
  unit: string;
  missing: string[];
  rule_ids: string[];
}

export interface CalcOutput {
  module_key: string;
  calculation_version: string;
  values: CalcValue[];
  checks: CalcCheck[];
  warnings: string[];
  unresolved_inputs: string[];
}

export interface RunSummary {
  id: string;
  design_revision_id: string;
  revision_code: string;
  module_key: string;
  calculation_version: string;
  engine_version: string;
  git_commit: string;
  status: "completed" | "failed";
  status_counts: Record<string, number>;
  jurisdiction_status: string;
  worksheet_label: string;
  rule_pack_id: string | null;
  rule_pack_version: string | null;
  input_sha256: string;
  inputs_changed_since: boolean;
  created_by: PersonRef | null;
  created_at: string;
}

export interface ProvenanceItem {
  ref: string;
  label: string;
  equipment_type: EquipmentType;
  source_type: EquipmentSource;
  verified_status: VerificationStatus;
  catalogue_model_id: string | null;
  datasheet_revision: string;
  datasheet_file_id: string | null;
}

export interface CableTableProvenance {
  ref: string;
  name: string;
  country_code: string;
  source_reference: string;
  source_file_id: string | null;
  verification_status: VerificationStatus;
  ampacity_basis: string;
  resistance_basis: string;
}

export interface RunDetail extends RunSummary {
  input_snapshot: Record<string, unknown>;
  /** PV string runs carry temperatures/equipment; cable runs carry cable_tables/cable_runs. */
  provenance: {
    revision_code: string;
    temperatures?: { source: string | null };
    equipment?: ProvenanceItem[];
    cable_tables?: CableTableProvenance[];
    cable_runs?: Record<
      string,
      {
        id: string;
        circuit_kind: CircuitKind;
        from: string;
        to: string;
        design_current_basis: string;
      }
    >;
    rule_pack: null | RunRulePack;
  };
  output: CalcOutput | null;
  warnings: string[];
  errors: string[];
}

export interface ReproduceResult {
  run_id: string;
  reproduced: boolean;
  calculation_version_at_run: string;
  calculation_version_now: string;
  engine_version_at_run: string;
  engine_version_now: string;
  differences: string[];
}

export type CalcModule = "pv_strings" | "cables";
const CALC_PATHS: Record<CalcModule, string> = { pv_strings: "pv-strings", cables: "cables" };

const calc = (orgId: string, projectId: string, revisionId: string) =>
  `${rev(orgId, projectId)}/${revisionId}/calculations`;

export const calculationsApi = {
  list: async (orgId: string, projectId: string, revisionId: string) =>
    (await apiGet<RunSummary[]>(calc(orgId, projectId, revisionId))).data,
  get: async (orgId: string, projectId: string, revisionId: string, runId: string) =>
    (await apiGet<RunDetail>(`${calc(orgId, projectId, revisionId)}/${runId}`)).data,
  run: (orgId: string, projectId: string, revisionId: string, module: CalcModule) =>
    apiPost<RunDetail>(`${calc(orgId, projectId, revisionId)}/${CALC_PATHS[module]}`),
  reproduce: (orgId: string, projectId: string, revisionId: string, runId: string) =>
    apiPost<ReproduceResult>(`${calc(orgId, projectId, revisionId)}/${runId}/reproduce`),
};

// ---- cable tables -------------------------------------------------------------------------

export type ConductorMaterial = "copper" | "aluminium";

export interface CableTableSummary {
  id: string;
  name: string;
  country_code: "IN" | "US";
  source_reference: string;
  conductor_material: ConductorMaterial;
  insulation: string;
  conductor_temp_rating_c: string | null;
  installation_method: string;
  verification_status: VerificationStatus;
  row_count: number;
  archived: boolean;
}

export interface CableTableRow {
  id: string;
  size_label: string;
  area_mm2: string;
  base_ampacity_a: string | null;
  resistance_ohm_per_km: string | null;
  reactance_ohm_per_km: string | null;
}

export interface CableTable extends CableTableSummary {
  ampacity_basis: string;
  resistance_basis: string;
  notes: string | null;
  source_file_id: string | null;
  source_filename: string | null;
  verification_note: string | null;
  verified_by: PersonRef | null;
  verified_at: string | null;
  copied_from_id: string | null;
  editable: boolean;
  rows: CableTableRow[];
  warnings: string[];
  created_by: PersonRef | null;
  created_at: string;
}

export interface CableTableInput {
  name: string;
  country_code: "IN" | "US";
  source_reference: string;
  conductor_material: ConductorMaterial;
  insulation: string;
  conductor_temp_rating_c: string | null;
  installation_method: string;
  ampacity_basis: string;
  resistance_basis: string;
}

export interface CableRowInput {
  size_label: string;
  area_mm2?: string | null;
  awg?: string | null;
  kcmil?: string | null;
  base_ampacity_a: string | null;
  resistance_ohm_per_km: string | null;
  reactance_ohm_per_km: string | null;
}

const ct = (orgId: string) => `${eq(orgId)}/cable-tables`;

export const cableTablesApi = {
  list: async (
    orgId: string,
    filters: { country?: "IN" | "US" | undefined; include_archived?: boolean } = {},
  ) =>
    (
      await apiGet<CableTableSummary[]>(
        `${ct(orgId)}${query({ country: filters.country, include_archived: filters.include_archived })}`,
      )
    ).data,
  get: async (orgId: string, id: string) => (await apiGet<CableTable>(`${ct(orgId)}/${id}`)).data,
  create: (orgId: string, body: CableTableInput) => apiPost<CableTable>(ct(orgId), body),
  update: (orgId: string, id: string, body: Record<string, unknown>) =>
    apiPatch<CableTable>(`${ct(orgId)}/${id}`, body),
  copy: (orgId: string, id: string, name: string) =>
    apiPost<CableTable>(`${ct(orgId)}/${id}/copy`, { name }),
  addRow: (orgId: string, id: string, body: CableRowInput) =>
    apiPost<CableTable>(`${ct(orgId)}/${id}/rows`, body),
  removeRow: (orgId: string, id: string, rowId: string) =>
    apiDelete(`${ct(orgId)}/${id}/rows/${rowId}`),
  uploadSource: (orgId: string, id: string, file: File) => {
    const form = new FormData();
    form.append("file", file);
    return apiUpload<CableTable>(`${ct(orgId)}/${id}/source`, form);
  },
  verify: (orgId: string, id: string, decision: "verified" | "rejected", note?: string) =>
    apiPost<CableTable>(`${ct(orgId)}/${id}/verification`, { decision, note: note || null }),
  importFile: (orgId: string, tablesFile: File, source: File | null) => {
    const form = new FormData();
    form.append("tables_file", tablesFile);
    if (source) form.append("source", source);
    return apiUpload<{ created: CableTableSummary[]; source_file_id: string | null }>(
      `${ct(orgId)}/import`,
      form,
    );
  },
};

/** The rule pack recorded in a run's provenance (calculations/service.py). */
export interface RunRulePack {
  id: string;
  name: string;
  version: string;
  effective_from: string | null;
  effective_to: string | null;
  content_sha256: string | null;
  approved_at: string | null;
}
