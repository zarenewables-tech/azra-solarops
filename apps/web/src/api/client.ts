/** Typed fetch wrapper. The API base defaults to the page's own origin (/api). */

const API_BASE_URL = (import.meta.env.VITE_API_BASE_URL ?? "").replace(/\/$/, "");
const CSRF_COOKIE = "azra_csrf";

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

function readCookie(name: string): string | null {
  const match = document.cookie.split("; ").find((part) => part.startsWith(`${name}=`));
  return match ? decodeURIComponent(match.slice(name.length + 1)) : null;
}

interface ValidationIssue {
  loc?: (string | number)[];
  msg?: string;
}

/** Turn FastAPI error bodies into one readable sentence. */
function errorMessage(body: unknown, status: number): string {
  if (body && typeof body === "object" && "detail" in body) {
    const detail = body.detail;
    if (typeof detail === "string") return detail;
    if (detail && typeof detail === "object" && "message" in detail) {
      const { message, missing, problems } = detail as {
        message?: unknown;
        missing?: unknown;
        problems?: unknown;
      };
      const list = Array.isArray(missing) ? ` Missing: ${missing.map(String).join(", ")}.` : "";
      const issues = Array.isArray(problems) ? ` ${problems.map(String).join(" ")}` : "";
      if (typeof message === "string") return message + list + issues;
    }
    if (Array.isArray(detail)) {
      const parts = (detail as ValidationIssue[]).map((issue) => {
        const field = issue.loc?.filter((p) => p !== "body").join(".");
        const msg = (issue.msg ?? "Invalid value").replace(/^Value error, /, "");
        return field ? `${field}: ${msg}` : msg;
      });
      if (parts.length) return parts.join(" ");
    }
  }
  return `Request failed (HTTP ${String(status)}).`;
}

export interface RequestOptions {
  signal?: AbortSignal;
  acceptStatuses?: number[];
}

export async function apiRequest<T>(
  method: "GET" | "POST" | "PUT" | "PATCH" | "DELETE",
  path: string,
  body?: unknown,
  options: RequestOptions = {},
): Promise<ApiResponse<T>> {
  const headers: Record<string, string> = { Accept: "application/json" };
  const isForm = body instanceof FormData;
  if (body !== undefined && !isForm) headers["Content-Type"] = "application/json";
  if (method !== "GET") {
    const csrf = readCookie(CSRF_COOKIE);
    if (csrf) headers["X-CSRF-Token"] = csrf;
  }

  let response: Response;
  try {
    response = await fetch(`${API_BASE_URL}${path}`, {
      method,
      headers,
      credentials: "same-origin",
      ...(body !== undefined ? { body: isForm ? body : JSON.stringify(body) } : {}),
      ...(options.signal ? { signal: options.signal } : {}),
    });
  } catch {
    throw new ApiError("Could not reach the API. Check that the API service is running.", null);
  }

  if (response.status === 204) {
    return { status: 204, data: undefined as T };
  }
  let parsed: unknown = null;
  try {
    parsed = await response.json();
  } catch {
    if (response.ok) {
      throw new ApiError("API returned a response that is not valid JSON.", response.status);
    }
  }
  const accepted = response.ok || (options.acceptStatuses ?? []).includes(response.status);
  if (!accepted) {
    throw new ApiError(
      parsed === null
        ? `API returned HTTP ${String(response.status)}.`
        : errorMessage(parsed, response.status),
      response.status,
    );
  }
  return { status: response.status, data: parsed as T };
}

export function apiGet<T>(path: string, options: RequestOptions = {}): Promise<ApiResponse<T>> {
  return apiRequest<T>("GET", path, undefined, options);
}

export async function apiPost<T>(path: string, body?: unknown): Promise<T> {
  return (await apiRequest<T>("POST", path, body)).data;
}

export async function apiPatch<T>(path: string, body: unknown): Promise<T> {
  return (await apiRequest<T>("PATCH", path, body)).data;
}

export async function apiPut<T>(path: string, body: unknown): Promise<T> {
  return (await apiRequest<T>("PUT", path, body)).data;
}

/** Multipart upload; the browser sets the multipart boundary header itself. */
export async function apiUpload<T>(path: string, form: FormData): Promise<T> {
  return (await apiRequest<T>("POST", path, form)).data;
}

/** Same-origin URL for links that download a file with the session cookie. */
export function apiUrl(path: string): string {
  return `${API_BASE_URL}${path}`;
}

export async function apiDelete(path: string): Promise<void> {
  await apiRequest<undefined>("DELETE", path);
}
