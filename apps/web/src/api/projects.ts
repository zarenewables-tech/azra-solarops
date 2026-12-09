import { apiDelete, apiGet, apiPatch, apiPost, apiPut, apiUpload, apiUrl } from "./client";

/** Mirrors apps/api/azra_api/{clients,projects,files}/schemas. */

export type CountryCode = "IN" | "US";
export type ProjectType = "rooftop_pv" | "ground_mount_pv" | "pv_bess" | "bess_only" | "other";
export type ProjectStatus =
  | "lead"
  | "intake"
  | "data_incomplete"
  | "ready_for_engineering"
  | "engineering_in_progress"
  | "internal_qa"
  | "client_review"
  | "revision_required"
  | "approved_for_issue"
  | "delivered"
  | "closed"
  | "on_hold"
  | "cancelled"
  | "authority_comments_received"
  | "resubmission"
  | "awaiting_client"
  | "awaiting_utility";
export type Priority = "low" | "normal" | "high" | "urgent";
export type GridConnection = "not_specified" | "grid_connected" | "off_grid" | "hybrid";
export type ServicePhase = "not_specified" | "single_phase" | "split_phase" | "three_phase";
export type DeliverableType =
  | "sld"
  | "cable_schedule"
  | "calculation_report"
  | "boq"
  | "permit_package"
  | "interconnection_documents"
  | "as_built"
  | "other";
export type DeliverableFormat = "pdf" | "dwg" | "dxf" | "xlsx" | "docx" | "other";
export type ReviewLevel = "internal_check" | "independent_check" | "approving_engineer";
export type FileCategory =
  | "site_plan"
  | "roof_plan"
  | "site_survey"
  | "existing_electrical_drawing"
  | "load_profile"
  | "utility_bill"
  | "equipment_datasheet"
  | "photo"
  | "notes"
  | "other";
export type Determination = "required" | "not_required" | "not_determined";

export interface PersonRef {
  id: string;
  full_name: string;
}

export interface Contact {
  id: string;
  client_id: string;
  name: string;
  email: string | null;
  phone: string | null;
  designation: string | null;
  is_primary: boolean;
}

export interface ClientSummary {
  id: string;
  company_name: string;
  country: string | null;
  status: "active" | "archived";
  primary_contact: Contact | null;
  project_count: number;
  created_at: string;
}

export interface ClientDetail extends Omit<ClientSummary, "primary_contact"> {
  billing_address: string | null;
  tax_reference: string | null;
  notes: string | null;
  contacts: Contact[];
  updated_at: string;
}

export interface ContactInput {
  name: string;
  email?: string | null;
  phone?: string | null;
  designation?: string | null;
  is_primary?: boolean;
}

export interface ClientInput {
  company_name: string;
  country?: string | null;
  billing_address?: string | null;
  tax_reference?: string | null;
  notes?: string | null;
  contacts?: ContactInput[];
}

export interface ProjectSummary {
  id: string;
  project_number: string;
  name: string;
  client: { id: string; company_name: string } | null;
  project_type: ProjectType;
  country_code: CountryCode;
  state_region: string | null;
  city_county: string | null;
  status: ProjectStatus;
  priority: Priority;
  target_dc_capacity_kw: string | null;
  target_ac_capacity_kw: string | null;
  project_manager: PersonRef | null;
  due_date: string | null;
  wizard_step: number;
  updated_at: string;
}

export interface ProjectPage {
  items: ProjectSummary[];
  total: number;
  limit: number;
  offset: number;
}

export interface EquipmentEntry {
  manufacturer?: string | null | undefined;
  model?: string | null | undefined;
  source?: "catalogue" | "customer_supplied" | "manual_entry" | undefined;
  datasheet_file_id?: string | null | undefined;
  notes?: string | null | undefined;
}

export interface EquipmentIntake {
  module?: EquipmentEntry | null;
  inverter?: EquipmentEntry | null;
  battery?: EquipmentEntry | null;
}

export interface IndiaAuthority {
  serc?: string | null | undefined;
  consumer_category?: string | null | undefined;
  sanctioned_demand_value?: string | null | undefined;
  sanctioned_demand_unit?: "kW" | "kVA" | null | undefined;
  metering_arrangement?:
    | "net_metering"
    | "net_billing"
    | "gross_metering"
    | "other"
    | "not_determined"
    | null
    | undefined;
  electrical_inspector_status?: Determination | undefined;
  electrical_inspector_source?: string | null | undefined;
  notes?: string | null | undefined;
}

export interface USAuthority {
  county?: string | null | undefined;
  city_municipality?: string | null | undefined;
  adopted_nec_edition?: string | null | undefined;
  adopted_code_source?: string | null | undefined;
  local_amendments?: string | null | undefined;
  building_fire_code_notes?: string | null | undefined;
  interconnection_rules_reference?: string | null | undefined;
  pe_stamp_status?: Determination | undefined;
  pe_stamp_evidence?: string | null | undefined;
  notes?: string | null | undefined;
}

export interface IntakeItem {
  key: string;
  label: string;
  level: "required" | "recommended";
  complete: boolean;
  hint: string;
}

export interface IntakeReport {
  policy_version: string;
  ready_for_engineering: boolean;
  required_missing: number;
  recommended_missing: number;
  items: IntakeItem[];
}

export interface Deliverable {
  id: string;
  deliverable_type: DeliverableType;
  description: string | null;
  required: boolean;
  format: DeliverableFormat;
  review_level: ReviewLevel;
  status: "planned" | "in_progress" | "issued" | "not_required";
  due_date: string | null;
}

export interface DeliverableInput {
  deliverable_type: DeliverableType;
  description?: string | null;
  required?: boolean;
  format?: DeliverableFormat;
  review_level?: ReviewLevel;
  due_date?: string | null;
}

export interface Jurisdiction {
  verified_status: "unverified" | "verified" | "expired";
  label: string;
  message: string;
  acknowledged: boolean;
  acknowledged_by: PersonRef | null;
  acknowledged_at: string | null;
  acknowledgement_statement: string;
  profile: LinkedProfile | null;
  link_statement: string;
}

/** The verified jurisdiction profile linked to a project (projects/schemas.py). */
export interface LinkedProfile {
  id: string;
  label: string;
  status: string;
  review_due_at: string | null;
  linked_by: PersonRef | null;
  linked_at: string | null;
  problem: string | null;
}

/** The one published rule pack a project uses (mirrors projects/schemas.py). */
export interface ProjectRulePack {
  id: string;
  pack_key: string;
  name: string;
  version: string;
  label: string;
  country_code: CountryCode;
  jurisdiction_level: string;
  jurisdiction_key: string;
  effective_from: string | null;
  effective_to: string | null;
  status: string;
  content_sha256: string | null;
  selected_by: PersonRef | null;
  selected_at: string | null;
  reference_date: string;
  usable: boolean;
  problem: string | null;
}

export interface Project {
  id: string;
  project_number: string;
  name: string;
  client: { id: string; company_name: string } | null;
  project_type: ProjectType;
  country_code: CountryCode;
  pm_surya_ghar_scheme: boolean;
  currency: string;
  unit_system: "metric" | "imperial";
  timezone: string;
  address: string | null;
  city_county: string | null;
  district: string | null;
  state_region: string | null;
  postal_code: string | null;
  latitude: string | null;
  longitude: string | null;
  utility_or_discom: string | null;
  ahj_name: string | null;
  grid_connection: GridConnection;
  service_voltage_v: string | null;
  service_phase: ServicePhase;
  frequency_hz: string | null;
  target_dc_capacity_kw: string | null;
  target_ac_capacity_kw: string | null;
  existing_service_notes: string | null;
  equipment_intake: EquipmentIntake;
  status: ProjectStatus;
  priority: Priority;
  project_manager: PersonRef | null;
  design_engineer: PersonRef | null;
  qa_checker: PersonRef | null;
  due_date: string | null;
  permit_submission_date: string | null;
  wizard_step: number;
  notes: string | null;
  authority: {
    country_code: CountryCode;
    india: IndiaAuthority | null;
    us: USAuthority | null;
  };
  jurisdiction: Jurisdiction;
  rule_pack: ProjectRulePack | null;
  rule_pack_statement: string;
  deliverables: Deliverable[];
  intake: IntakeReport;
  created_by: PersonRef | null;
  created_at: string;
  updated_at: string;
}

export interface ProjectCreateInput {
  name: string;
  project_number?: string | null;
  client_id?: string | null;
  project_type: ProjectType;
  country_code: CountryCode;
  currency: string;
  unit_system: "metric" | "imperial";
  timezone?: string | null;
  pm_surya_ghar_scheme?: boolean;
  priority?: Priority;
  project_manager_id?: string | null;
  due_date?: string | null;
}

export type ProjectUpdateInput = Partial<
  Omit<
    Project,
    | "id"
    | "country_code"
    | "client"
    | "project_manager"
    | "status"
    | "authority"
    | "jurisdiction"
    | "rule_pack"
    | "rule_pack_statement"
    | "deliverables"
    | "intake"
    | "created_by"
    | "created_at"
    | "updated_at"
  >
> & { client_id?: string | null; project_manager_id?: string | null };

export interface ActivityEvent {
  id: string;
  event_type: string;
  summary: string;
  actor: PersonRef | null;
  details: Record<string, unknown>;
  created_at: string;
}

export interface StoredFile {
  id: string;
  original_filename: string;
  mime_type: string;
  size_bytes: number;
  sha256: string;
  category: FileCategory;
  description: string | null;
  version: number;
  supersedes_file_id: string | null;
  superseded_by_file_id: string | null;
  malware_scan_status: "not_scanned" | "clean" | "infected" | "failed";
  uploaded_by: PersonRef | null;
  uploaded_at: string;
}

export interface ProjectFilters {
  q?: string;
  status?: ProjectStatus | "";
  country?: CountryCode | "";
  client_id?: string;
  sort?: string;
  limit?: number | undefined;
  offset?: number | undefined;
}

const org = (orgId: string) => `/api/v1/organizations/${orgId}`;
const proj = (orgId: string, id: string) => `${org(orgId)}/projects/${id}`;

export function filterQuery(filters: ProjectFilters): string {
  const params = new URLSearchParams();
  for (const [key, value] of Object.entries(filters)) {
    if (value !== undefined && value !== "") params.set(key, String(value));
  }
  const text = params.toString();
  return text ? `?${text}` : "";
}

export const clientsApi = {
  list: async (orgId: string, q = "", includeArchived = false) => {
    const params = new URLSearchParams();
    if (q) params.set("q", q);
    if (includeArchived) params.set("include_archived", "true");
    const query = params.toString();
    return (await apiGet<ClientSummary[]>(`${org(orgId)}/clients${query ? `?${query}` : ""}`)).data;
  },
  get: async (orgId: string, id: string) =>
    (await apiGet<ClientDetail>(`${org(orgId)}/clients/${id}`)).data,
  create: (orgId: string, body: ClientInput) =>
    apiPost<ClientDetail>(`${org(orgId)}/clients`, body),
  update: (orgId: string, id: string, body: Partial<ClientInput> & { status?: string }) =>
    apiPatch<ClientDetail>(`${org(orgId)}/clients/${id}`, body),
  addContact: (orgId: string, id: string, body: ContactInput) =>
    apiPost<Contact>(`${org(orgId)}/clients/${id}/contacts`, body),
  removeContact: (orgId: string, id: string, contactId: string) =>
    apiDelete(`${org(orgId)}/clients/${id}/contacts/${contactId}`),
};

/** The planned project team (blueprint 7.3). Every field is replaced; null clears it. */
export interface TeamInput {
  project_manager_id: string | null;
  design_engineer_id: string | null;
  qa_checker_id: string | null;
}

export const projectsApi = {
  list: async (orgId: string, filters: ProjectFilters) =>
    (await apiGet<ProjectPage>(`${org(orgId)}/projects${filterQuery(filters)}`)).data,
  exportUrl: (orgId: string, filters: ProjectFilters) =>
    apiUrl(
      `${org(orgId)}/projects/export.csv${filterQuery({ ...filters, limit: undefined, offset: undefined })}`,
    ),
  get: async (orgId: string, id: string) => (await apiGet<Project>(proj(orgId, id))).data,
  create: (orgId: string, body: ProjectCreateInput) =>
    apiPost<Project>(`${org(orgId)}/projects`, body),
  update: (orgId: string, id: string, body: ProjectUpdateInput) =>
    apiPatch<Project>(proj(orgId, id), body),
  updateAuthority: (
    orgId: string,
    id: string,
    body: { india?: IndiaAuthority | null; us?: USAuthority | null },
  ) => apiPut<Project>(`${proj(orgId, id)}/authority`, body),
  acknowledgeUnverified: (orgId: string, id: string) =>
    apiPost<Project>(`${proj(orgId, id)}/authority/acknowledge-unverified`, { confirm: true }),
  linkJurisdictionProfile: (orgId: string, id: string, profileId: string | null) =>
    apiPut<Project>(`${proj(orgId, id)}/jurisdiction-profile`, {
      profile_id: profileId,
      confirm: true,
    }),
  selectRulePack: (orgId: string, id: string, rulePackId: string | null) =>
    apiPut<Project>(`${proj(orgId, id)}/rule-pack`, { rule_pack_id: rulePackId, confirm: true }),
  replaceDeliverables: (orgId: string, id: string, deliverables: DeliverableInput[]) =>
    apiPut<Project>(`${proj(orgId, id)}/deliverables`, { deliverables }),
  validateIntake: (orgId: string, id: string) =>
    apiPost<IntakeReport>(`${proj(orgId, id)}/intake/validate`),
  updateTeam: (orgId: string, id: string, body: TeamInput) =>
    apiPut<Project>(`${proj(orgId, id)}/team`, body),
  changeStatus: (orgId: string, id: string, status: ProjectStatus, note?: string) =>
    apiPost<Project>(`${proj(orgId, id)}/status`, { status, note: note ?? null }),
  activity: async (orgId: string, id: string) =>
    (await apiGet<ActivityEvent[]>(`${proj(orgId, id)}/activity`)).data,
  files: async (orgId: string, id: string, includeSuperseded = false) =>
    (
      await apiGet<StoredFile[]>(
        `${proj(orgId, id)}/files${includeSuperseded ? "?include_superseded=true" : ""}`,
      )
    ).data,
  upload: (
    orgId: string,
    id: string,
    file: File,
    category: FileCategory,
    description?: string,
    supersedesFileId?: string,
  ) => {
    const form = new FormData();
    form.append("file", file);
    form.append("category", category);
    if (description) form.append("description", description);
    if (supersedesFileId) form.append("supersedes_file_id", supersedesFileId);
    return apiUpload<StoredFile>(`${proj(orgId, id)}/files`, form);
  },
  downloadUrl: (orgId: string, id: string, fileId: string) =>
    apiUrl(`${proj(orgId, id)}/files/${fileId}/download`),
};
