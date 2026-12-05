import { apiDelete, apiGet, apiPatch, apiPost, apiPut } from "./client";

/** Mirrors apps/api/azra_api/rules/schemas.py. */
export type SourceRegion = "IN" | "US" | "INTL";
export type SourceStatus = "registered" | "verified" | "superseded";
export type PackStatus = "draft" | "in_review" | "published" | "retired";
export type JurisdictionLevel = "national" | "state" | "utility" | "local";
export type RuleKey =
  | "pv.mppt_operating_current_factor"
  | "pv.mppt_short_circuit_current_factor"
  | "cable.voltage_drop_limit_pct";

export interface PersonRef {
  id: string;
  full_name: string;
}

export interface StandardsSource {
  id: string;
  region: SourceRegion;
  publisher: string;
  document_title: string;
  document_id: string;
  edition: string;
  amendment: string;
  source_url: string | null;
  access_date: string | null;
  copyright_access_notes: string;
  notes: string;
  status: SourceStatus;
  verified_by: PersonRef | null;
  verified_at: string | null;
  verification_note: string;
  label: string;
}

export interface SourceInput {
  region: SourceRegion;
  publisher: string;
  document_title: string;
  document_id: string;
  edition?: string;
  amendment?: string;
  source_url?: string | null;
  access_date?: string | null;
  copyright_access_notes?: string;
  notes?: string;
}

export interface CatalogueEntry {
  key: RuleKey;
  title: string;
  module_key: string;
  description: string;
  test_output_keys: string[];
}

export interface TestCase {
  name: string;
  input: Record<string, unknown>;
  expected: Record<string, unknown>;
}

export interface CaseResult {
  name: string;
  passed: boolean;
  expected: Record<string, unknown>;
  actual: Record<string, unknown> | null;
  error: string | null;
}

export interface Rule {
  id: string;
  rule_key: RuleKey;
  title: string;
  rule_description: string;
  parameters: Record<string, unknown>;
  source: StandardsSource | null;
  source_clause_reference: string;
  frozen_source: string | null;
  test_cases: TestCase[];
  test_case_reference: string;
  test_results: CaseResult[];
}

export interface RuleInput {
  rule_key: RuleKey;
  rule_description?: string;
  parameters: Record<string, unknown>;
  source_id: string | null;
  source_clause_reference: string;
  test_cases: TestCase[];
  test_case_reference?: string;
}

export interface PackSummary {
  id: string;
  pack_key: string;
  name: string;
  version: string;
  country_code: "IN" | "US";
  scope: string;
  jurisdiction_level: JurisdictionLevel;
  jurisdiction_key: string;
  effective_from: string | null;
  effective_to: string | null;
  status: PackStatus;
  rule_count: number;
  approved_at: string | null;
  content_sha256: string | null;
  label: string;
}

export interface Pack extends PackSummary {
  change_summary: string;
  previous_version_id: string | null;
  created_by: PersonRef | null;
  submitted_by: PersonRef | null;
  submitted_at: string | null;
  approved_by: PersonRef | null;
  review_note: string;
  retired_by: PersonRef | null;
  retired_at: string | null;
  rules: Rule[];
  publish_problems: string[];
}

export interface PackInput {
  pack_key: string;
  name: string;
  version: string;
  country_code: "IN" | "US";
  scope?: string;
  jurisdiction_level: JurisdictionLevel;
  jurisdiction_key?: string;
  effective_from?: string | null;
  effective_to?: string | null;
  change_summary?: string;
}

export const PACK_STATUS_LABELS: Record<PackStatus, string> = {
  draft: "Draft",
  in_review: "Waiting for review",
  published: "Published",
  retired: "Retired",
};

export const SOURCE_STATUS_LABELS: Record<SourceStatus, string> = {
  registered: "Not yet checked",
  verified: "Verified",
  superseded: "Superseded",
};

export const packTone = (s: PackStatus) =>
  s === "published" ? "success" : s === "retired" ? "neutral" : "warning";

const admin = "/api/v1/admin";

export const rulesApi = {
  catalogue: async () => (await apiGet<CatalogueEntry[]>("/api/v1/rules/catalogue")).data,
  sources: async () => (await apiGet<StandardsSource[]>("/api/v1/rules/sources")).data,
  packs: async (country?: "IN" | "US") =>
    (await apiGet<PackSummary[]>(`/api/v1/rules/packs${country ? `?country=${country}` : ""}`))
      .data,
  pack: async (id: string) => (await apiGet<Pack>(`/api/v1/rules/packs/${id}`)).data,
  createSource: (body: SourceInput) => apiPost<StandardsSource>(`${admin}/standards-sources`, body),
  setSourceStatus: (id: string, status: SourceStatus, note: string) =>
    apiPost<StandardsSource>(`${admin}/standards-sources/${id}/status`, { status, note }),
  createPack: (body: PackInput) => apiPost<Pack>(`${admin}/rule-packs`, body),
  updatePack: (id: string, body: Partial<PackInput>) =>
    apiPatch<Pack>(`${admin}/rule-packs/${id}`, body),
  deletePack: (id: string) => apiDelete(`${admin}/rule-packs/${id}`),
  addRule: (id: string, body: RuleInput) => apiPost<Pack>(`${admin}/rule-packs/${id}/rules`, body),
  replaceRule: (id: string, ruleId: string, body: RuleInput) =>
    apiPut<Pack>(`${admin}/rule-packs/${id}/rules/${ruleId}`, body),
  deleteRule: async (id: string, ruleId: string) => {
    await apiDelete(`${admin}/rule-packs/${id}/rules/${ruleId}`);
  },
  submit: (id: string) => apiPost<Pack>(`${admin}/rule-packs/${id}/submit`),
  approve: (id: string, note: string) =>
    apiPost<Pack>(`${admin}/rule-packs/${id}/approve`, { note }),
  reject: (id: string, note: string) => apiPost<Pack>(`${admin}/rule-packs/${id}/reject`, { note }),
  retire: (id: string, note: string) => apiPost<Pack>(`${admin}/rule-packs/${id}/retire`, { note }),
  newVersion: (id: string, version: string, change_summary: string) =>
    apiPost<Pack>(`${admin}/rule-packs/${id}/new-version`, { version, change_summary }),
};
