import type {
  DeliverableFormat,
  DeliverableType,
  FileCategory,
  GridConnection,
  Priority,
  ProjectStatus,
  ProjectType,
  ReviewLevel,
  ServicePhase,
} from "./projects";

export const STATUS_LABELS: Record<ProjectStatus, string> = {
  lead: "Lead",
  intake: "Intake",
  data_incomplete: "Data incomplete",
  ready_for_engineering: "Ready for engineering",
  engineering_in_progress: "Engineering in progress",
  internal_qa: "Internal QA",
  client_review: "Client review",
  revision_required: "Revision required",
  approved_for_issue: "Approved for issue",
  delivered: "Delivered",
  closed: "Closed",
  on_hold: "On hold",
  cancelled: "Cancelled",
  authority_comments_received: "Authority comments received",
  resubmission: "Resubmission",
  awaiting_client: "Awaiting client",
  awaiting_utility: "Awaiting utility",
};

/** Statuses that need the approving-engineer sign-off workflow (not yet available). */
export const SIGNOFF_STATUSES: ProjectStatus[] = ["approved_for_issue", "delivered"];

export const TYPE_LABELS: Record<ProjectType, string> = {
  rooftop_pv: "Rooftop PV",
  ground_mount_pv: "Ground-mount PV",
  pv_bess: "PV + battery storage",
  bess_only: "Battery storage only",
  other: "Other",
};

export const PRIORITY_LABELS: Record<Priority, string> = {
  low: "Low",
  normal: "Normal",
  high: "High",
  urgent: "Urgent",
};

export const GRID_LABELS: Record<GridConnection, string> = {
  not_specified: "Not specified yet",
  grid_connected: "Grid-connected",
  off_grid: "Off-grid",
  hybrid: "Hybrid",
};

export const PHASE_LABELS: Record<ServicePhase, string> = {
  not_specified: "Not specified yet",
  single_phase: "Single-phase",
  split_phase: "Split-phase",
  three_phase: "Three-phase",
};

export const DELIVERABLE_LABELS: Record<DeliverableType, string> = {
  sld: "Single-line diagram (SLD)",
  cable_schedule: "Cable schedule",
  calculation_report: "Calculation report",
  boq: "Bill of quantities (BOQ)",
  permit_package: "Permit package",
  interconnection_documents: "Interconnection documents",
  as_built: "As-built drawings",
  other: "Other",
};

export const FORMAT_LABELS: Record<DeliverableFormat, string> = {
  pdf: "PDF",
  dwg: "DWG",
  dxf: "DXF",
  xlsx: "Excel",
  docx: "Word",
  other: "Other",
};

export const REVIEW_LABELS: Record<ReviewLevel, string> = {
  internal_check: "Internal check",
  independent_check: "Independent check",
  approving_engineer: "Approving engineer sign-off",
};

export const CATEGORY_LABELS: Record<FileCategory, string> = {
  site_plan: "Site plan",
  roof_plan: "Roof plan",
  site_survey: "Site survey",
  existing_electrical_drawing: "Existing electrical drawing",
  load_profile: "Load profile",
  utility_bill: "Utility bill",
  equipment_datasheet: "Equipment datasheet",
  photo: "Photo",
  notes: "Notes",
  other: "Other",
};

export const ACCEPTED_FILE_TYPES =
  ".pdf,.png,.jpg,.jpeg,.heic,.heif,.tif,.tiff,.dwg,.dxf,.xlsx,.docx,.csv,.txt";

export function options<T extends string>(labels: Record<T, string>) {
  return (Object.keys(labels) as T[]).map((value) => ({ value, label: labels[value] }));
}

export function formatBytes(bytes: number): string {
  if (bytes < 1024) return `${String(bytes)} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
}
