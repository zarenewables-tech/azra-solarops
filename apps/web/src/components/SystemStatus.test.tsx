import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";

import { SystemStatus } from "./SystemStatus";

const liveness = {
  status: "ok",
  service: "Azra SolarOps API",
  version: "0.1.0",
  environment: "test",
  git_commit: "abc123def456789",
};

function jsonResponse(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

function mockFetch(routes: Record<string, () => Response | Promise<Response>>) {
  return vi.spyOn(globalThis, "fetch").mockImplementation((input) => {
    const url = typeof input === "string" ? input : input instanceof URL ? input.href : input.url;
    const handler = routes[url];
    if (!handler) throw new Error(`Unexpected fetch: ${url}`);
    return Promise.resolve(handler());
  });
}

function renderStatus() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={client}>
      <SystemStatus />
    </QueryClientProvider>,
  );
}

describe("SystemStatus", () => {
  it("shows loading states before responses arrive", () => {
    vi.spyOn(globalThis, "fetch").mockImplementation(() => new Promise<Response>(() => undefined));
    renderStatus();

    expect(screen.getByText("Checking API…")).toBeInTheDocument();
    expect(screen.getByText("Checking database and cache…")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Checking…" })).toBeDisabled();
  });

  it("shows API metadata and reachable dependencies", async () => {
    mockFetch({
      "/api/v1/health": () => jsonResponse(liveness),
      "/api/v1/health/ready": () =>
        jsonResponse({
          status: "ok",
          checks: [
            { name: "postgres", status: "ok", latency_ms: 1.2, detail: null },
            { name: "redis", status: "ok", latency_ms: 0.4, detail: null },
          ],
        }),
    });
    renderStatus();

    expect(await screen.findByText("Running")).toBeInTheDocument();
    expect(screen.getByText("abc123def456")).toBeInTheDocument();
    expect(await screen.findAllByText("Reachable")).toHaveLength(2);
  });

  it("shows an unreachable dependency when readiness returns 503", async () => {
    mockFetch({
      "/api/v1/health": () => jsonResponse(liveness),
      "/api/v1/health/ready": () =>
        jsonResponse(
          {
            status: "unavailable",
            checks: [
              { name: "postgres", status: "error", latency_ms: 3000, detail: "OperationalError" },
              { name: "redis", status: "ok", latency_ms: 0.4, detail: null },
            ],
          },
          503,
        ),
    });
    renderStatus();

    expect(await screen.findByText("Unreachable")).toBeInTheDocument();
    expect(screen.getByText("OperationalError")).toBeInTheDocument();
  });

  it("shows an error when the API cannot be reached, and retries on demand", async () => {
    const fetchSpy = vi.spyOn(globalThis, "fetch").mockRejectedValue(new TypeError("network"));
    renderStatus();

    expect(await screen.findByText(/API unavailable: Could not reach the API/)).toBeInTheDocument();
    expect(screen.getByText(/Readiness check failed/)).toBeInTheDocument();

    const callsBefore = fetchSpy.mock.calls.length;
    await userEvent.click(screen.getByRole("button", { name: "Check again" }));
    expect(fetchSpy.mock.calls.length).toBeGreaterThan(callsBefore);
  });

  it("treats an unexpected HTTP error as a failure", async () => {
    mockFetch({
      "/api/v1/health": () => jsonResponse({ detail: "boom" }, 500),
      "/api/v1/health/ready": () => jsonResponse({ detail: "boom" }, 500),
    });
    renderStatus();

    expect(await screen.findByText("API unavailable: API returned HTTP 500.")).toBeInTheDocument();
  });
});
