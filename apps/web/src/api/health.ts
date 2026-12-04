import { apiGet } from "./client";

/** Mirrors apps/api/azra_api/api/v1/health.py. */
export interface LivenessResponse {
  status: "ok";
  service: string;
  version: string;
  environment: string;
  git_commit: string;
}

export interface DependencyStatus {
  name: string;
  status: "ok" | "error";
  latency_ms: number;
  detail: string | null;
}

export interface ReadinessResponse {
  status: "ok" | "unavailable";
  checks: DependencyStatus[];
}

export async function fetchLiveness(signal?: AbortSignal): Promise<LivenessResponse> {
  const { data } = await apiGet<LivenessResponse>("/api/v1/health", signal ? { signal } : {});
  return data;
}

export async function fetchReadiness(signal?: AbortSignal): Promise<ReadinessResponse> {
  const { data } = await apiGet<ReadinessResponse>("/api/v1/health/ready", {
    acceptStatuses: [503],
    ...(signal ? { signal } : {}),
  });
  return data;
}
