/** Minimal typed fetch wrapper. The API base defaults to the page's own origin (/api). */

const API_BASE_URL = (import.meta.env.VITE_API_BASE_URL ?? "").replace(/\/$/, "");

export class ApiError extends Error {
  constructor(
    message: string,
    readonly status: number | null,
  ) {
    super(message);
    this.name = "ApiError";
  }
}

export interface ApiResponse<T> {
  status: number;
  data: T;
}

/**
 * GET a JSON endpoint. `acceptStatuses` lists non-2xx codes whose body is still a valid
 * typed payload (e.g. readiness returns 503 with per-dependency details).
 */
export async function apiGet<T>(
  path: string,
  options: { signal?: AbortSignal; acceptStatuses?: number[] } = {},
): Promise<ApiResponse<T>> {
  let response: Response;
  try {
    response = await fetch(`${API_BASE_URL}${path}`, {
      headers: { Accept: "application/json" },
      credentials: "same-origin",
      ...(options.signal ? { signal: options.signal } : {}),
    });
  } catch {
    throw new ApiError("Could not reach the API. Check that the API service is running.", null);
  }

  const accepted = response.ok || (options.acceptStatuses ?? []).includes(response.status);
  if (!accepted) {
    throw new ApiError(`API returned HTTP ${String(response.status)}.`, response.status);
  }
  try {
    return { status: response.status, data: (await response.json()) as T };
  } catch {
    throw new ApiError("API returned a response that is not valid JSON.", response.status);
  }
}
