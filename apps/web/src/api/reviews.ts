import { apiGet, apiPost, apiPut, apiUpload, apiUrl } from "./client";
import type { RevisionStatus } from "./equipment";
import type { PersonRef } from "./projects";

/** Mirrors apps/api/azra_api/reviews/schemas.py. */

export type ChecklistResult = "PASS" | "FAIL" | "WARNING" | "NOT CHECKED" | "NOT APPLICABLE";
export type ReviewStatus = "in_check" | "checked" | "approved" | "rejected";
export type FindingSeverity = "critical" | "major" | "minor" | "observation";
export type FindingStatus = "open" | "resolved" | "closed";
export type SignoffType = "check" | "approval";
export type SignoffDecision = "approved" | "rejected";

export interface ChecklistItem {
  id: string;
  position: number;
  item_key: string;
  title: string;
  guidance: string;
  result: ChecklistResult;
  note: string;
  evidence_file_id: string | null;
  checked_by: PersonRef | null;
  checked_at: string | null;
}

export interface Signoff {
  id: string;
  review_type: SignoffType;
  reviewer: PersonRef;
  reviewer_role: string;
  decision: SignoffDecision;
  comments: string;
  statement: string;
  revision_code: string;
  document_package_id: string;
  content_sha256: string;
  signed_at: string;
}

export interface Review {
  id: string;
  review_number: number;
  status: ReviewStatus;
  submitted_by: PersonRef | null;
  submitted_at: string;
  submission_note: string;
  document_package_id: string;
  package_number: number;
  content_sha256: string;
  template_name: string;
  template_version: number;
  items: ChecklistItem[];
  signoffs: Signoff[];
  closed_at: string | null;
}

export interface Finding {
  id: string;
  finding_number: number;
  review_id: string;
  review_number: number;
  category: string;
  category_title: string;
  severity: FindingSeverity;
  description: string;
  location: { document: string; field: string };
  assigned_to: PersonRef | null;
  due_date: string | null;
  status: FindingStatus;
  resolution_note: string;
  resolution_evidence_file_id: string | null;
  resolved_by: PersonRef | null;
  resolved_at: string | null;
  closed_by: PersonRef | null;
  closed_at: string | null;
  created_by: PersonRef | null;
  created_at: string;
}

export interface ReviewState {
  revision_id: string;
  revision_code: string;
  revision_status: RevisionStatus;
  approved_by: PersonRef | null;
  approved_at: string | null;
  reviews: Review[];
  findings: Finding[];
  open_findings: number;
  submit_blockers: string[];
  check_blockers: string[];
  approval_blockers: string[];
  check_statement: string;
  approval_statement: string;
}

export interface FindingInput {
  category: string;
  severity: FindingSeverity;
  description: string;
  location: { document: string; field: string };
  assigned_to: string | null;
  due_date: string | null;
}

const base = (orgId: string, projectId: string, revisionId: string) =>
  `/api/v1/organizations/${orgId}/projects/${projectId}/design-revisions/${revisionId}/review`;

export const reviewsApi = {
  state: async (orgId: string, projectId: string, revisionId: string) =>
    (await apiGet<ReviewState>(base(orgId, projectId, revisionId))).data,
  submit: (orgId: string, projectId: string, revisionId: string, note: string) =>
    apiPost<ReviewState>(`${base(orgId, projectId, revisionId)}/submit`, { note }),
  setItem: (
    orgId: string,
    projectId: string,
    revisionId: string,
    reviewId: string,
    itemId: string,
    body: { result: ChecklistResult; note: string; evidence_file_id: string | null },
  ) =>
    apiPut<ReviewState>(`${base(orgId, projectId, revisionId)}/${reviewId}/items/${itemId}`, body),
  addFinding: (
    orgId: string,
    projectId: string,
    revisionId: string,
    reviewId: string,
    body: FindingInput,
  ) => apiPost<ReviewState>(`${base(orgId, projectId, revisionId)}/${reviewId}/findings`, body),
  resolve: (
    orgId: string,
    projectId: string,
    revisionId: string,
    findingId: string,
    note: string,
    evidenceFileId: string | null,
  ) =>
    apiPost<ReviewState>(`${base(orgId, projectId, revisionId)}/findings/${findingId}/resolve`, {
      note,
      evidence_file_id: evidenceFileId,
    }),
  close: (orgId: string, projectId: string, revisionId: string, findingId: string) =>
    apiPost<ReviewState>(`${base(orgId, projectId, revisionId)}/findings/${findingId}/close`),
  reopen: (orgId: string, projectId: string, revisionId: string, findingId: string) =>
    apiPost<ReviewState>(`${base(orgId, projectId, revisionId)}/findings/${findingId}/reopen`),
  sign: (
    orgId: string,
    projectId: string,
    revisionId: string,
    reviewId: string,
    body: {
      review_type: SignoffType;
      decision: SignoffDecision;
      comments: string;
      confirm: boolean;
    },
  ) => apiPost<ReviewState>(`${base(orgId, projectId, revisionId)}/${reviewId}/signoffs`, body),
};

/** Upload a QA evidence file to the project; returns its file id. */
export async function uploadEvidence(orgId: string, projectId: string, file: File) {
  const form = new FormData();
  form.append("file", file);
  form.append("category", "qa_evidence");
  const stored = await apiUpload<{ id: string }>(
    `/api/v1/organizations/${orgId}/projects/${projectId}/files`,
    form,
  );
  return stored.id;
}

export const evidenceUrl = (orgId: string, projectId: string, fileId: string) =>
  apiUrl(`/api/v1/organizations/${orgId}/projects/${projectId}/files/${fileId}/download`);

export const REVIEW_STATUS_LABELS: Record<ReviewStatus, string> = {
  in_check: "Waiting for checker",
  checked: "Checked, waiting for approval",
  approved: "Approved (internal)",
  rejected: "Returned to design",
};

export const SEVERITY_LABELS: Record<FindingSeverity, string> = {
  critical: "Critical",
  major: "Major",
  minor: "Minor",
  observation: "Observation",
};

export const FINDING_STATUS_LABELS: Record<FindingStatus, string> = {
  open: "Open",
  resolved: "Resolved, waiting for checker",
  closed: "Closed",
};

export const RESULTS: ChecklistResult[] = [
  "NOT CHECKED",
  "PASS",
  "WARNING",
  "FAIL",
  "NOT APPLICABLE",
];
