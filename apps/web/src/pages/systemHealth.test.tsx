import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it } from "vitest";

import type { Monitoring } from "../api/monitoring";
import { json, makeMe, mockApi, renderApp } from "../test/utils";

// SYNTHETIC TEST FIXTURE — not real organisations, jobs or errors.
const admin = () => {
  const me = makeMe();
  me.user.is_platform_admin = true;
  return me;
};

const monitoring = (over: Partial<Monitoring> = {}): Monitoring => ({
  generated_at: "2026-12-09T01:00:00Z",
  healthy: false,
  checks: [
    { name: "postgres", status: "ok", latency_ms: 2, detail: null },
    { name: "redis", status: "error", latency_ms: 3000, detail: "TimeoutError" },
  ],
  queue: { backend: "rq", reachable: true, queued: 2, failed: 0, workers: 0 },
  jobs_last_24h: { queued: 1, running: 0, succeeded: 5, failed: 1 },
  stuck_jobs: [],
  failed_jobs: [
    {
      id: "j-1",
      organization_id: "o-1",
      organization_name: "Synthetic EPC",
      job_type: "document_package",
      status: "failed",
      attempts: 3,
      max_attempts: 3,
      error_code: "render_error",
      error_message: "The documents could not be generated.",
      created_at: "2026-12-09T00:00:00Z",
      started_at: null,
      finished_at: "2026-12-09T00:01:00Z",
    },
  ],
  open_errors: [
    {
      id: "e-1",
      source: "api",
      exception_type: "builtins.RuntimeError",
      location: "azra_api.dashboards.router:get_dashboard:29",
      route: "GET /organizations/{org_id}/dashboard",
      occurrences: 2,
      first_seen_at: "2026-12-09T00:00:00Z",
      last_seen_at: "2026-12-09T00:30:00Z",
      last_request_id: "req-1",
      resolved_at: null,
      resolution_note: "",
    },
  ],
  recently_resolved_errors: [],
  problems: [
    { key: "ready:redis", summary: "The redis health check is failing (TimeoutError)." },
    { key: "workers:none", summary: "No background worker is running." },
  ],
  alerts: [],
  alert_recipients: 0,
  thresholds: {
    job_queued_alert_minutes: 15,
    job_running_alert_minutes: 30,
    alert_repeat_minutes: 60,
  },
  ...over,
});

beforeEach(() => {
  localStorage.clear();
});

describe("System health", () => {
  it("shows problems, failed jobs and errors, and resolves an error", async () => {
    const calls = mockApi({
      "GET /api/v1/auth/me": () => json(admin()),
      "GET /api/v1/admin/monitoring": () => json(monitoring()),
      "POST /api/v1/admin/monitoring/errors/e-1/resolve": () => json({}),
      "POST /api/v1/admin/monitoring/run-checks": () =>
        json({
          problems: [{ key: "x", summary: "x" }],
          sent: ["x"],
          cleared: [],
          recipients: 1,
          delivery_failed: false,
        }),
    });
    const user = userEvent.setup();
    renderApp("/admin/system");
    expect(await screen.findByText("2 problem(s) need attention")).toBeInTheDocument();
    expect(screen.getByText("No worker running")).toBeInTheDocument();
    expect(screen.getByText("Not answering (TimeoutError)")).toBeInTheDocument();
    const failed = screen.getByRole("table", { name: "Failed jobs (last 7 days)" });
    expect(within(failed).getByText(/render_error/)).toBeInTheDocument();
    expect(screen.getByText(/No alert recipient is set/)).toBeInTheDocument();

    const form = screen.getByRole("form", {
      name: "Resolve error on GET /organizations/{org_id}/dashboard",
    });
    await user.type(within(form).getByLabelText("What was done"), "Synthetic fix");
    await user.click(within(form).getByRole("button", { name: "Mark resolved" }));
    await waitFor(() => {
      expect(calls.find((c) => c.url.endsWith("/resolve"))?.body).toEqual({
        note: "Synthetic fix",
      });
    });

    await user.click(screen.getByRole("button", { name: "Run checks now" }));
    expect(await screen.findByText("Checked: 1 problem(s), 1 alert(s) sent.")).toBeInTheDocument();
  });

  it("shows a healthy state", async () => {
    mockApi({
      "GET /api/v1/auth/me": () => json(admin()),
      "GET /api/v1/admin/monitoring": () =>
        json(
          monitoring({
            healthy: true,
            problems: [],
            failed_jobs: [],
            open_errors: [],
            alert_recipients: 1,
            queue: { backend: "rq", reachable: true, queued: 0, failed: 0, workers: 1 },
          }),
        ),
    });
    renderApp("/admin/system");
    expect(await screen.findByText("Everything is working. No open problems.")).toBeInTheDocument();
    expect(screen.getByText("No job failed in the last 7 days.")).toBeInTheDocument();
    expect(screen.getByText("No open errors.")).toBeInTheDocument();
  });

  it("is refused for organisation users", async () => {
    mockApi({ "GET /api/v1/auth/me": () => json(makeMe()) });
    renderApp("/admin/system");
    expect(
      await screen.findByText("System health is available to Azra platform admins only."),
    ).toBeInTheDocument();
    expect(screen.queryByRole("link", { name: "System health (Azra)" })).toBeNull();
  });
});
