import { apiGet, apiPut } from "./client";
import type { Role } from "./identity";
import type { ProjectStatus } from "./projects";
import type { FindingSeverity, ReviewStatus } from "./reviews";

/** Mirrors apps/api/azra_api/dashboards/schemas.py (ADR 0018). Days are decimal strings. */

export type TeamRole = "project_manager" | "design_engineer" | "qa_checker";

export const TEAM_ROLE_LABELS: Record<TeamRole, string> = {
  project_manager: "Project manager",
  design_engineer: "Design engineer",
  qa_checker: "QA checker",
};

export interface ProjectBrief {
  id: string;
  project_number: string;
  name: string;
  status: ProjectStatus;
  due_date: string | null;
  overdue: boolean;
}

export interface MyProject extends ProjectBrief {
  roles: TeamRole[];
}

export interface MyFinding {
  id: string;
  project_id: string;
  project_number: string;
  finding_number: number;
  severity: FindingSeverity;
  status: "open" | "resolved" | "closed";
  description: string;
  due_date: string | null;
  overdue: boolean;
}

export interface QueueItem {
  review_id: string;
  project_id: string;
  project_number: string;
  project_name: string;
  review_number: number;
  status: ReviewStatus;
  waiting_for: "check" | "approval";
  submitted_at: string;
  waiting_days: string;
  assigned_checker: string | null;
  you_can_act: boolean;
}

export interface Dashboard {
  today: string;
  timezone: string;
  my_projects: MyProject[];
  my_findings: MyFinding[];
  qa_queue: QueueItem[];
  stage_counts: { status: ProjectStatus; count: number }[];
  overdue_projects: ProjectBrief[];
  overdue_total: number;
  recent_activity: {
    project_id: string;
    project_number: string;
    summary: string;
    actor: string | null;
    created_at: string;
  }[];
  usage: {
    month_start: string;
    projects_created: number;
    packages_generated: number;
    credits_used: number | null;
  };
}

export interface MemberWorkload {
  membership_id: string;
  user_id: string;
  full_name: string;
  role: Role;
  role_label: string;
  skills: string[];
  capacity_active_projects: number | null;
  managing: number;
  designing: number;
  checking: number;
  active_projects: number;
  open_findings: number;
  overdue_projects: number;
  over_capacity: boolean | null;
}

export interface Workload {
  today: string;
  members: MemberWorkload[];
  unassigned: (ProjectBrief & { missing: TeamRole[] })[];
  qa_queue: QueueItem[];
}

export interface WorkloadInput {
  skills: string[];
  capacity_active_projects: number | null;
}

export interface Duration {
  count: number;
  median_days: string | null;
  mean_days: string | null;
  max_days: string | null;
}

export interface Analytics {
  period_start: string;
  period_end: string;
  timezone: string;
  months: {
    month_start: string;
    projects_created: number;
    projects_delivered: number;
    revisions_issued: number;
    qa_rounds_closed: number;
  }[];
  intake_to_delivery: Duration;
  engineering_to_first_issue: Duration;
  revisions: { issued: number; reissues: number; reissue_percent: string | null };
  qa: {
    rounds_closed: number;
    approved: number;
    returned: number;
    first_round_closed: number;
    first_round_approved: number;
    first_pass_percent: string | null;
    findings_by_severity: Record<FindingSeverity, number>;
  };
  credits_used: number | null;
  definitions: Record<string, string>;
  not_tracked: string[];
}

const org = (orgId: string) => `/api/v1/organizations/${orgId}`;

export const dashboardsApi = {
  dashboard: async (orgId: string) => (await apiGet<Dashboard>(`${org(orgId)}/dashboard`)).data,
  workload: async (orgId: string) => (await apiGet<Workload>(`${org(orgId)}/workload`)).data,
  updateMember: (orgId: string, membershipId: string, body: WorkloadInput) =>
    apiPut<Workload>(`${org(orgId)}/workload/members/${membershipId}`, body),
  analytics: async (orgId: string, months: number) =>
    (await apiGet<Analytics>(`${org(orgId)}/analytics?months=${String(months)}`)).data,
};

export const monthLabel = (isoDate: string) =>
  new Date(`${isoDate}T00:00:00`).toLocaleDateString("en-GB", { month: "short", year: "numeric" });

export const days = (value: string | null) => (value === null ? "No data" : `${value} days`);
