import { apiGet, apiPost, apiUrl } from "./client";
import type { DocumentType } from "./documents";
import type { RevisionStatus } from "./equipment";
import type { PersonRef, ProjectStatus } from "./projects";

/** Mirrors apps/api/azra_api/portal/schemas.py (ADR 0013). */

export type ClientReviewStatus = "open" | "accepted" | "changes_requested" | "withdrawn";
export type ClientDecision = "accepted" | "changes_requested";
export type CommentVisibility = "client" | "internal";

export interface ReviewComment {
  id: string;
  client_review_id: string;
  document_id: string | null;
  reply_to_id: string | null;
  author: PersonRef | null;
  author_side: "client" | "internal";
  text: string;
  location: string;
  visibility: CommentVisibility;
  status: "open" | "resolved";
  resolved_by: PersonRef | null;
  resolved_at: string | null;
  created_at: string;
}

export interface SharedDocument {
  id: string;
  document_type: DocumentType;
  title: string;
  document_number: string;
  revision_code: string;
  file_id: string;
  csv_file_id: string | null;
  dxf_file_id: string | null;
  svg_file_id: string | null;
  sha256: string;
}

export interface ClientReview {
  id: string;
  review_number: number;
  design_revision_id: string;
  revision_code: string;
  revision_status: RevisionStatus;
  package_id: string;
  package_number: number;
  message: string;
  status: ClientReviewStatus;
  shared_by: PersonRef | null;
  shared_at: string;
  decided_by_name: string | null;
  decided_at: string | null;
  decision_comment: string | null;
  decision_statement: string | null;
  withdrawn_by: PersonRef | null;
  withdrawn_at: string | null;
  withdraw_reason: string | null;
  documents: SharedDocument[];
  comments: ReviewComment[];
  open_comment_count: number;
}

export interface ClientRef {
  id: string;
  company_name: string;
}

export interface ProjectClientReviews {
  client: ClientRef | null;
  client_user_count: number;
  share_blockers: string[];
  shareable_revisions: { id: string; revision_code: string }[];
  reviews: ClientReview[];
  notice: string;
}

export interface PortalProjectSummary {
  id: string;
  project_number: string;
  name: string;
  country_code: "IN" | "US";
  location: string;
  status: ProjectStatus;
  awaiting_decision: boolean;
  latest_shared_at: string;
}

export interface IssuedPackage {
  id: string;
  package_number: number;
  revision_code: string;
  purpose: string;
  issued_at: string;
  documents: SharedDocument[];
}

export interface PortalProject extends PortalProjectSummary {
  client: ClientRef;
  reviews: ClientReview[];
  issued_packages: IssuedPackage[];
  decision_statements: Record<ClientDecision, string>;
  notice: string;
}

export interface CommentInput {
  text: string;
  document_id?: string | null;
  location?: string;
  reply_to_id?: string | null;
}

const org = (orgId: string) => `/api/v1/organizations/${encodeURIComponent(orgId)}`;
const shares = (orgId: string, projectId: string) =>
  `${org(orgId)}/projects/${projectId}/client-reviews`;
const portal = (orgId: string) => `${org(orgId)}/portal/projects`;

export const clientReviewsApi = {
  get: async (orgId: string, projectId: string) =>
    (await apiGet<ProjectClientReviews>(shares(orgId, projectId))).data,
  share: async (orgId: string, projectId: string, designRevisionId: string, message: string) =>
    apiPost<ProjectClientReviews>(shares(orgId, projectId), {
      design_revision_id: designRevisionId,
      message,
    }),
  withdraw: async (orgId: string, projectId: string, reviewId: string, reason: string) =>
    apiPost<ProjectClientReviews>(`${shares(orgId, projectId)}/${reviewId}/withdraw`, {
      reason,
    }),
  comment: async (
    orgId: string,
    projectId: string,
    reviewId: string,
    body: CommentInput & { visibility: CommentVisibility },
  ) => apiPost<ProjectClientReviews>(`${shares(orgId, projectId)}/${reviewId}/comments`, body),
  setCommentStatus: async (
    orgId: string,
    projectId: string,
    reviewId: string,
    commentId: string,
    resolved: boolean,
  ) =>
    apiPost<ProjectClientReviews>(
      `${shares(orgId, projectId)}/${reviewId}/comments/${commentId}/${resolved ? "resolve" : "reopen"}`,
    ),
};

export const portalApi = {
  projects: async (orgId: string) => (await apiGet<PortalProjectSummary[]>(portal(orgId))).data,
  project: async (orgId: string, projectId: string) =>
    (await apiGet<PortalProject>(`${portal(orgId)}/${projectId}`)).data,
  comment: async (orgId: string, projectId: string, reviewId: string, body: CommentInput) =>
    apiPost<PortalProject>(`${portal(orgId)}/${projectId}/reviews/${reviewId}/comments`, body),
  decide: async (
    orgId: string,
    projectId: string,
    reviewId: string,
    decision: ClientDecision,
    comment: string,
  ) =>
    apiPost<PortalProject>(`${portal(orgId)}/${projectId}/reviews/${reviewId}/decision`, {
      decision,
      comment,
      confirm_statement: true,
    }),
  fileUrl: (orgId: string, projectId: string, fileId: string) =>
    apiUrl(`${portal(orgId)}/${projectId}/files/${fileId}/download`),
};

export const CLIENT_REVIEW_LABELS: Record<ClientReviewStatus, string> = {
  open: "Waiting for client decision",
  accepted: "Accepted by client",
  changes_requested: "Client requested changes",
  withdrawn: "Withdrawn",
};

export const clientReviewTone = (s: ClientReviewStatus) =>
  s === "accepted"
    ? "success"
    : s === "changes_requested"
      ? "danger"
      : s === "open"
        ? "warning"
        : "neutral";
