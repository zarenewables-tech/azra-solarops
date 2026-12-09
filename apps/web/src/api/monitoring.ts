import { apiGet, apiPost } from "./client";

/** Mirrors apps/api/azra_api/monitoring/service.py (ADR 0019). Platform admins only. */

export type JobStatus = "queued" | "running" | "succeeded" | "failed";

export interface DependencyStatus {
  name: string;
  status: "ok" | "error";
  latency_ms: number;
  detail: string | null;
}

export interface JobRow {
  id: string;
  organization_id: string;
  organization_name: string;
  job_type: string;
  status: JobStatus;
  attempts: number;
  max_attempts: number;
  error_code: string | null;
  error_message: string | null;
  created_at: string;
  started_at: string | null;
  finished_at: string | null;
}

export interface ErrorGroup {
  id: string;
  source: string;
  exception_type: string;
  location: string;
  route: string;
  occurrences: number;
  first_seen_at: string;
  last_seen_at: string;
  last_request_id: string | null;
  resolved_at: string | null;
  resolution_note: string;
}

export interface Monitoring {
  generated_at: string;
  healthy: boolean;
  checks: DependencyStatus[];
  queue: {
    backend: "rq" | "inline";
    reachable: boolean;
    queued: number | null;
    failed: number | null;
    workers: number | null;
  };
  jobs_last_24h: Record<JobStatus, number>;
  stuck_jobs: JobRow[];
  failed_jobs: JobRow[];
  open_errors: ErrorGroup[];
  recently_resolved_errors: ErrorGroup[];
  problems: { key: string; summary: string }[];
  alerts: {
    alert_key: string;
    summary: string;
    first_sent_at: string;
    last_sent_at: string;
    send_count: number;
    cleared_at: string | null;
  }[];
  alert_recipients: number;
  thresholds: Record<string, number>;
}

export interface AlertRun {
  problems: { key: string; summary: string }[];
  sent: string[];
  cleared: string[];
  recipients: number;
  delivery_failed: boolean;
}

export const monitoringApi = {
  overview: async () => (await apiGet<Monitoring>("/api/v1/admin/monitoring")).data,
  resolve: (id: string, note: string) =>
    apiPost<ErrorGroup>(`/api/v1/admin/monitoring/errors/${id}/resolve`, { note }),
  runChecks: () => apiPost<AlertRun>("/api/v1/admin/monitoring/run-checks"),
};
