import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it } from "vitest";

import type { Analytics, Dashboard, Workload } from "../api/dashboards";
import type { Member } from "../api/identity";
import { PID, makeProject } from "../test/projectFixture";
import { ORG_ID, json, makeMe, mockApi, renderApp } from "../test/utils";

// SYNTHETIC TEST FIXTURE — not real people, projects or engineering data.
const base = `/api/v1/organizations/${ORG_ID}`;

const health = {
  "GET /api/v1/health": () =>
    json({ status: "ok", service: "x", version: "0", environment: "test", git_commit: "x" }),
  "GET /api/v1/health/ready": () => json({ status: "ok", checks: [] }),
};

const dashboard = (over: Partial<Dashboard> = {}): Dashboard => ({
  today: "2026-12-09",
  timezone: "Asia/Kolkata",
  my_projects: [
    {
      id: PID,
      project_number: "PRJ-0001",
      name: "Synthetic rooftop",
      status: "engineering_in_progress",
      due_date: "2026-12-01",
      overdue: true,
      roles: ["design_engineer"],
    },
  ],
  my_findings: [
    {
      id: "f-1",
      project_id: PID,
      project_number: "PRJ-0001",
      finding_number: 3,
      severity: "major",
      status: "open",
      description: "Synthetic finding text",
      due_date: null,
      overdue: false,
    },
  ],
  qa_queue: [
    {
      review_id: "r-1",
      project_id: PID,
      project_number: "PRJ-0001",
      project_name: "Synthetic rooftop",
      review_number: 1,
      status: "in_check",
      waiting_for: "check",
      submitted_at: "2026-12-08T00:00:00Z",
      waiting_days: "1.5",
      assigned_checker: "Synthetic Checker",
      you_can_act: true,
    },
  ],
  stage_counts: [{ status: "engineering_in_progress", count: 1 }],
  overdue_projects: [
    {
      id: PID,
      project_number: "PRJ-0001",
      name: "Synthetic rooftop",
      status: "engineering_in_progress",
      due_date: "2026-12-01",
      overdue: true,
    },
  ],
  overdue_total: 1,
  recent_activity: [],
  usage: {
    month_start: "2026-12-01",
    projects_created: 2,
    packages_generated: 5,
    credits_used: null,
  },
  ...over,
});

const workload = (capacity: number | null = null): Workload => ({
  today: "2026-12-09",
  members: [
    {
      membership_id: "m-1",
      user_id: "u-1",
      full_name: "Synthetic Designer",
      role: "design_engineer",
      role_label: "Design Engineer",
      skills: capacity === null ? [] : ["Rooftop PV"],
      capacity_active_projects: capacity,
      managing: 0,
      designing: 2,
      checking: 0,
      active_projects: 2,
      open_findings: 1,
      overdue_projects: 0,
      over_capacity: capacity === null ? null : 2 > capacity,
    },
  ],
  unassigned: [
    {
      id: "p-2",
      project_number: "PRJ-0002",
      name: "Synthetic carport",
      status: "intake",
      due_date: null,
      overdue: false,
      missing: ["design_engineer", "qa_checker"],
    },
  ],
  qa_queue: [],
});

const analytics: Analytics = {
  period_start: "2026-10-01",
  period_end: "2026-12-09",
  timezone: "Asia/Kolkata",
  months: [
    {
      month_start: "2026-12-01",
      projects_created: 3,
      projects_delivered: 1,
      revisions_issued: 2,
      qa_rounds_closed: 2,
    },
  ],
  intake_to_delivery: { count: 1, median_days: "10", mean_days: "10", max_days: "10" },
  engineering_to_first_issue: { count: 0, median_days: null, mean_days: null, max_days: null },
  revisions: { issued: 2, reissues: 1, reissue_percent: "50" },
  qa: {
    rounds_closed: 2,
    approved: 1,
    returned: 1,
    first_round_closed: 1,
    first_round_approved: 0,
    first_pass_percent: "0",
    findings_by_severity: { critical: 0, major: 2, minor: 1, observation: 0 },
  },
  credits_used: 3,
  definitions: { intake_to_delivery: "Synthetic definition A", engineering_to_first_issue: "B" },
  not_tracked: ["Engineering hours are not recorded by the platform yet."],
};

beforeEach(() => {
  localStorage.clear();
});

describe("Main dashboard", () => {
  it("shows my work, the QA queue, overdue projects and usage", async () => {
    mockApi({
      "GET /api/v1/auth/me": () => json(makeMe("design_engineer", "Design Engineer")),
      ...health,
      [`GET ${base}/dashboard`]: () => json(dashboard()),
    });
    renderApp("/");
    const mine = await screen.findByRole("list", { name: "My projects" });
    expect(within(mine).getByText(/Design engineer/)).toBeInTheDocument();
    expect(within(mine).getByText(/Overdue/)).toBeInTheDocument();
    const findings = screen.getByRole("list", { name: "QA findings assigned to me" });
    expect(within(findings).getByText("Synthetic finding text")).toBeInTheDocument();
    const queue = screen.getByRole("table", { name: "Design revisions waiting for QA" });
    expect(within(queue).getByText("You can act")).toBeInTheDocument();
    expect(within(queue).getByText("1.5 days")).toBeInTheDocument();
    expect(screen.getByText("Overdue projects (1)")).toBeInTheDocument();
    expect(screen.getByText("Document packages generated")).toBeInTheDocument();
    // Credits are hidden when the member cannot read billing, never shown as zero.
    expect(screen.queryByText("Project credits used")).toBeNull();
    // Designers don't manage workload, so there is no link to it.
    expect(screen.queryByRole("link", { name: "Workload" })).toBeNull();
  });

  it("shows empty states and a visible error", async () => {
    mockApi({
      "GET /api/v1/auth/me": () => json(makeMe()),
      ...health,
      [`GET ${base}/dashboard`]: () =>
        json(
          dashboard({
            my_projects: [],
            my_findings: [],
            qa_queue: [],
            stage_counts: [],
            overdue_projects: [],
            overdue_total: 0,
            usage: { ...dashboard().usage, credits_used: 4 },
          }),
        ),
    });
    renderApp("/");
    expect(
      await screen.findByText("No active projects or open QA findings are assigned to you."),
    ).toBeInTheDocument();
    expect(screen.getByText("No design revisions are waiting for QA.")).toBeInTheDocument();
    expect(screen.getByText("No active project is past its due date.")).toBeInTheDocument();
    expect(screen.getByText("Project credits used")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Workload" })).toBeInTheDocument();
  });

  it("reports a failed load", async () => {
    mockApi({
      "GET /api/v1/auth/me": () => json(makeMe()),
      ...health,
      [`GET ${base}/dashboard`]: () => json({ detail: "Synthetic failure" }, 500),
    });
    renderApp("/");
    expect(await screen.findByText(/Synthetic failure|went wrong/i)).toBeInTheDocument();
  });
});

describe("Team workload", () => {
  it("lists workload and saves skills and capacity", async () => {
    const calls = mockApi({
      "GET /api/v1/auth/me": () => json(makeMe()),
      [`GET ${base}/workload`]: () => json(workload()),
      [`PUT ${base}/workload/members/m-1`]: () => json(workload(1)),
    });
    const user = userEvent.setup();
    renderApp("/workload");
    const table = await screen.findByRole("table", { name: "Team workload" });
    expect(within(table).getByText("Not set")).toBeInTheDocument();
    expect(screen.getByText(/Missing: Design engineer, QA checker/)).toBeInTheDocument();

    await user.click(
      screen.getByRole("button", { name: "Edit skills and capacity for Synthetic Designer" }),
    );
    const form = screen.getByRole("form", { name: "Skills and capacity for Synthetic Designer" });
    await user.type(within(form).getByLabelText("Skills (comma separated)"), "Rooftop PV, ");
    await user.type(
      within(form).getByLabelText("Capacity (active projects, blank for not set)"),
      "1",
    );
    await user.click(within(form).getByRole("button", { name: "Save" }));
    expect(await screen.findByText("Over capacity")).toBeInTheDocument();
    const put = calls.find((c) => c.method === "PUT");
    expect(put?.body).toEqual({ skills: ["Rooftop PV"], capacity_active_projects: 1 });
  });

  it("is refused for engineers", async () => {
    mockApi({ "GET /api/v1/auth/me": () => json(makeMe("design_engineer", "Design Engineer")) });
    renderApp("/workload");
    expect(
      await screen.findByText("Team workload is available to managers only."),
    ).toBeInTheDocument();
  });
});

describe("Analytics", () => {
  it("shows throughput, turnaround and missing data honestly", async () => {
    const calls = mockApi({
      "GET /api/v1/auth/me": () => json(makeMe()),
      [`GET ${base}/analytics`]: () => json(analytics),
    });
    const user = userEvent.setup();
    renderApp("/analytics");
    expect(await screen.findByRole("table", { name: "Monthly throughput" })).toBeInTheDocument();
    expect(screen.getAllByText("10 days").length).toBe(3);
    expect(screen.getAllByText("No data").length).toBeGreaterThanOrEqual(3);
    expect(screen.getByText("50 %")).toBeInTheDocument();
    expect(screen.getByText(/Engineering hours are not recorded/)).toBeInTheDocument();
    expect(screen.getByText(/they are not engineering results/)).toBeInTheDocument();
    await user.selectOptions(screen.getByLabelText("Period"), "12");
    await waitFor(() => {
      expect(calls.some((c) => c.url.endsWith("months=12"))).toBe(true);
    });
  });
});

describe("Project team", () => {
  const members: Member[] = [
    {
      membership_id: "m-1",
      user_id: "u-designer",
      email: "designer@example.com",
      full_name: "Synthetic Designer",
      role: "design_engineer",
      role_label: "Design Engineer",
      status: "active",
      joined_at: null,
    },
    {
      membership_id: "m-2",
      user_id: "u-checker",
      email: "checker@example.com",
      full_name: "Synthetic Checker",
      role: "qa_checker",
      role_label: "QA / Checker Engineer",
      status: "active",
      joined_at: null,
    },
  ];

  it("assigns an engineer and a checker", async () => {
    const calls = mockApi({
      "GET /api/v1/auth/me": () => json(makeMe()),
      [`GET ${base}/projects/${PID}`]: () => json(makeProject()),
      "GET /api/v1/rules/packs": () => json([]),
      [`GET ${base}/projects/${PID}/activity`]: () => json([]),
      [`GET ${base}/projects/${PID}/files`]: () => json([]),
      [`GET ${base}/projects/${PID}/document-packages`]: () => json([]),
      [`GET ${base}/projects/${PID}/quotes`]: () =>
        json({
          quotes: [],
          tax_rates: [],
          credit_balance: 0,
          credits_per_project: 1,
          send_blockers: [],
        }),
      [`GET ${base}/projects/${PID}/client-reviews`]: () =>
        json({
          client: null,
          client_user_count: 0,
          share_blockers: [],
          shareable_revisions: [],
          reviews: [],
          notice: "Shared for client review.",
        }),
      [`GET ${base}/members`]: () => json(members),
      [`PUT ${base}/projects/${PID}/team`]: () =>
        json(
          makeProject({
            design_engineer: { id: "u-designer", full_name: "Synthetic Designer" },
            qa_checker: { id: "u-checker", full_name: "Synthetic Checker" },
          }),
        ),
    });
    const user = userEvent.setup();
    renderApp(`/projects/${PID}`);
    await user.click(await screen.findByRole("button", { name: "Change team" }));
    const form = screen.getByRole("form", { name: "Project team" });
    const engineer = within(form).getByLabelText("Design engineer");
    await waitFor(() => {
      expect(within(engineer).getByRole("option", { name: /Synthetic Designer/ })).toBeTruthy();
    });
    // The checker list offers only checking roles.
    expect(
      within(within(form).getByLabelText("QA checker")).queryByRole("option", {
        name: /Synthetic Designer/,
      }),
    ).toBeNull();
    await user.selectOptions(engineer, "u-designer");
    await user.selectOptions(within(form).getByLabelText("QA checker"), "u-checker");
    await user.click(within(form).getByRole("button", { name: "Save team" }));
    expect(await screen.findByText("Synthetic Checker")).toBeInTheDocument();
    const put = calls.find((c) => c.method === "PUT");
    expect(put?.body).toEqual({
      project_manager_id: null,
      design_engineer_id: "u-designer",
      qa_checker_id: "u-checker",
    });
  });
});
