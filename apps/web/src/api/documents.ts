import { apiGet, apiPost, apiUrl } from "./client";
import type { PersonRef } from "./projects";

/** Mirrors apps/api/azra_api/documents/schemas.py. */

export type JobStatus = "queued" | "running" | "succeeded" | "failed";
export type PackageStatus = "generating" | "ready" | "failed";
export type PackageKind = "draft" | "issue";
export type IssuePurpose = "A" | "B" | "C" | "D";
export type DocumentType =
  | "package_index"
  | "equipment_schedule"
  | "string_schedule"
  | "cable_schedule"
  | "calculation_report"
  | "single_line_diagram"
  | "boq";

export interface Job {
  id: string;
  status: JobStatus;
  attempts: number;
  max_attempts: number;
  error_code: string | null;
  error_message: string | null;
  created_at: string;
  started_at: string | null;
  finished_at: string | null;
}

export interface GeneratedDocument {
  id: string;
  document_type: DocumentType;
  title: string;
  document_number: string;
  revision_code: string;
  issue_status: string;
  template_version: string;
  file_id: string;
  csv_file_id: string | null;
  dxf_file_id: string | null;
  svg_file_id: string | null;
  sha256: string;
  approved_by: PersonRef | null;
  approved_at: string | null;
}

export interface PackageSummary {
  id: string;
  package_number: number;
  design_revision_id: string;
  revision_code: string;
  status: PackageStatus;
  package_kind: PackageKind;
  issue_purpose: IssuePurpose | null;
  issue_purpose_label: string | null;
  issued_by: PersonRef | null;
  source_package_number: number | null;
  document_count: number;
  notices: string[];
  generated_by: PersonRef | null;
  created_at: string;
  generated_at: string | null;
  failure_message: string | null;
  job: Job | null;
}

export interface DocumentPackage extends PackageSummary {
  input_sha256: string;
  document_engine_version: string;
  template_version: string;
  git_commit: string;
  documents: GeneratedDocument[];
}

export interface IssueState {
  revision_id: string;
  revision_code: string;
  revision_status: string;
  issued_at: string | null;
  purposes: Record<IssuePurpose, string>;
  approved_package_number: number | null;
  approved_by: string | null;
  checked_by: string | null;
  statements: Record<IssuePurpose, string>;
  blockers: string[];
  warnings: string[];
  issue_packages: PackageSummary[];
  can_retry: boolean;
}

export interface PackageRef {
  id: string;
  package_number: number;
  revision_code: string;
  package_kind: PackageKind;
  issue_purpose_label: string | null;
  created_at: string;
}

export interface Change {
  section: string;
  item: string;
  field: string;
  before: string | null;
  after: string | null;
}

export interface Comparison {
  base: PackageRef;
  other: PackageRef;
  same_content: boolean;
  changes: Change[];
  truncated: boolean;
  documents_added: string[];
  documents_removed: string[];
  notices_added: string[];
  notices_removed: string[];
}

const projectBase = (orgId: string, projectId: string) =>
  `/api/v1/organizations/${orgId}/projects/${projectId}`;

const base = (orgId: string, projectId: string, revisionId: string) =>
  `/api/v1/organizations/${orgId}/projects/${projectId}/design-revisions/${revisionId}/document-packages`;

export const documentsApi = {
  list: async (orgId: string, projectId: string, revisionId: string) =>
    (await apiGet<PackageSummary[]>(base(orgId, projectId, revisionId))).data,
  get: async (orgId: string, projectId: string, revisionId: string, packageId: string) =>
    (await apiGet<DocumentPackage>(`${base(orgId, projectId, revisionId)}/${packageId}`)).data,
  generate: (orgId: string, projectId: string, revisionId: string) =>
    apiPost<DocumentPackage>(base(orgId, projectId, revisionId)),
  issueState: async (orgId: string, projectId: string, revisionId: string) =>
    (
      await apiGet<IssueState>(
        `${projectBase(orgId, projectId)}/design-revisions/${revisionId}/issue`,
      )
    ).data,
  issue: (
    orgId: string,
    projectId: string,
    revisionId: string,
    body: { purpose: IssuePurpose; note: string; confirm: boolean },
  ) =>
    apiPost<IssueState>(
      `${projectBase(orgId, projectId)}/design-revisions/${revisionId}/issue`,
      body,
    ),
  projectPackages: async (orgId: string, projectId: string) =>
    (await apiGet<PackageSummary[]>(`${projectBase(orgId, projectId)}/document-packages`)).data,
  compare: async (orgId: string, projectId: string, baseId: string, otherId: string) =>
    (
      await apiGet<Comparison>(
        `${projectBase(orgId, projectId)}/document-packages/compare?base=${encodeURIComponent(baseId)}&other=${encodeURIComponent(otherId)}`,
      )
    ).data,
  fileUrl: (orgId: string, projectId: string, fileId: string) =>
    apiUrl(`/api/v1/organizations/${orgId}/projects/${projectId}/files/${fileId}/download`),
};

export const PACKAGE_STATUS_LABELS: Record<PackageStatus, string> = {
  generating: "Generating",
  ready: "Draft ready",
  failed: "Failed",
};

export const packageTone = (s: PackageStatus) =>
  s === "ready" ? "neutral" : s === "failed" ? "danger" : "warning";

export const packageName = (p: {
  package_kind: PackageKind;
  package_number: number;
  issue_purpose_label: string | null;
}) =>
  p.package_kind === "issue"
    ? `Issued package ${String(p.package_number)}${p.issue_purpose_label ? ` (${p.issue_purpose_label})` : ""}`
    : `Draft package ${String(p.package_number)}`;
