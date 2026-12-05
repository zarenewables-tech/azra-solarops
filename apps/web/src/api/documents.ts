import { apiGet, apiPost, apiUrl } from "./client";
import type { PersonRef } from "./projects";

/** Mirrors apps/api/azra_api/documents/schemas.py. */

export type JobStatus = "queued" | "running" | "succeeded" | "failed";
export type PackageStatus = "generating" | "ready" | "failed";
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
  revision_code: string;
  status: PackageStatus;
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

const base = (orgId: string, projectId: string, revisionId: string) =>
  `/api/v1/organizations/${orgId}/projects/${projectId}/design-revisions/${revisionId}/document-packages`;

export const documentsApi = {
  list: async (orgId: string, projectId: string, revisionId: string) =>
    (await apiGet<PackageSummary[]>(base(orgId, projectId, revisionId))).data,
  get: async (orgId: string, projectId: string, revisionId: string, packageId: string) =>
    (await apiGet<DocumentPackage>(`${base(orgId, projectId, revisionId)}/${packageId}`)).data,
  generate: (orgId: string, projectId: string, revisionId: string) =>
    apiPost<DocumentPackage>(base(orgId, projectId, revisionId)),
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
