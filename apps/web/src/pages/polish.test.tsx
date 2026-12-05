import { screen } from "@testing-library/react";
import { beforeEach, describe, expect, it } from "vitest";

import { ORG_ID, json, makeMe, mockApi, renderApp } from "../test/utils";

const base = `/api/v1/organizations/${ORG_ID}`;

beforeEach(() => {
  localStorage.clear();
});

describe("Dashboard and audit log wording", () => {
  it("offers shortcuts instead of placeholder text", async () => {
    mockApi({
      "GET /api/v1/auth/me": () => json(makeMe()),
      "GET /api/v1/health": () =>
        json({ status: "ok", service: "x", version: "0", environment: "test", git_commit: "x" }),
      "GET /api/v1/health/ready": () => json({ status: "ok", checks: [] }),
    });
    renderApp("/");
    expect(await screen.findByText("Where to start")).toBeInTheDocument();
    expect(screen.queryByText(/arrive in the next releases/)).toBeNull();
    expect(screen.getByText("Metric", { exact: false })).toBeInTheDocument();
  });

  it("shows audit events as sentences with plain details", async () => {
    // SYNTHETIC TEST FIXTURE
    mockApi({
      "GET /api/v1/auth/me": () => json(makeMe()),
      [`GET ${base}/audit-logs`]: () =>
        json([
          {
            id: "a-1",
            event_type: "member.invited",
            actor_user_id: "u-1",
            actor_email: "asha@example.com",
            actor_name: "Asha Rao",
            summary: "Person invited",
            detail_lines: ["Role: Design Engineer"],
            target_type: "invitation",
            target_id: "i-1",
            details: { role: "design_engineer" },
            created_at: "2026-12-05T00:00:00Z",
          },
        ]),
    });
    renderApp("/audit");
    expect(await screen.findByText("Person invited")).toBeInTheDocument();
    expect(screen.getByText("Role: Design Engineer")).toBeInTheDocument();
    expect(screen.getByText("Asha Rao")).toBeInTheDocument();
    expect(screen.queryByText(/design_engineer/)).toBeNull();
  });
});
